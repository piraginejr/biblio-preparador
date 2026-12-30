#!/usr/bin/env python3
"""Cadastro em lote de uma revisão aprovada pelo simulador da Via Expressa."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import via_expressa as via


def normalizar_origem(origem):
    origem = via.texto(origem)
    if origem.startswith(("/", "~/")):
        return str(Path(origem).expanduser().resolve())
    via.validar_remoto(origem)
    return origem.rstrip("/")


def inventario_lotes(base):
    base = normalizar_origem(base)
    if base.startswith("/"):
        return [{"origem": str(p), "pronto": (p / via.MANIFESTO).is_file()}
                for p in sorted(Path(base).iterdir())
                if p.is_dir() and not p.name.startswith((".", "_"))]
    arquivos = json.loads(via.executar_rclone(
        "lsjson", "--recursive", "--max-depth", "2", "--files-only",
        "--include", f"/*/{via.MANIFESTO}", base, prazo=90))
    pastas = json.loads(via.executar_rclone("lsjson", "--dirs-only", base, prazo=90))
    presentes = {e["Path"] for e in arquivos}
    lotes = []
    for entrada in pastas:
        nome = via.texto(entrada.get("Path"))
        if not re.fullmatch(r"[^/\\:\x00-\x1f]+", nome) or nome.startswith((".", "_")):
            continue
        separador = "" if base.endswith(":") else "/"
        lotes.append({"origem": base + separador + nome,
                      "pronto": f"{nome}/{via.MANIFESTO}" in presentes})
    return sorted(lotes, key=lambda lote: lote["origem"])


def listar_lotes(base):
    return [i["origem"] for i in inventario_lotes(base) if i["pronto"]]


def pasta_controle(raiz):
    return Path(raiz) / "_controle" / "via-expressa"


def controle_lote(raiz, origem):
    chave = hashlib.sha256(normalizar_origem(origem).encode()).hexdigest()
    return pasta_controle(raiz) / chave


def ler(caminho, padrao=None):
    try:
        return json.loads(caminho.read_bytes())
    except FileNotFoundError:
        return padrao


def salvar(caminho, dados):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=caminho.parent, encoding="utf-8",
                                     delete=False) as arquivo:
        temporario = Path(arquivo.name)
        try:
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
            arquivo.close()
            temporario.replace(caminho)
        finally:
            temporario.unlink(missing_ok=True)


def arquivo_envio(raiz, origem, sha):
    return controle_lote(raiz, origem) / ("envio-" + via.digest(sha) + ".json")


def estado(raiz, origem):
    if not origem:
        return {}
    pasta = controle_lote(raiz, origem)
    relatorio = ler(pasta / "validacao.json")
    if not relatorio:
        return {}
    sha = relatorio["manifesto_sha256"]
    envio = ler(arquivo_envio(raiz, origem, sha), {})
    itens_envio = envio.get("itens", {})
    detalhes = []
    sugestoes = ler(pasta / ("ia-" + sha + ".json"), {})
    contagem = Counter()
    for i in relatorio["itens"]:
        tombo = i.get("tombo_id")
        r = itens_envio.get(tombo, {})
        situacao = i["estado"]
        if situacao == "ja_cadastrado" or r.get("estado") == "cadastrado":
            contagem["cadastrado"] += 1
            continue
        if r.get("estado") in ("vinculado", "ja_cadastrado"):
            contagem["cadastrado"] += 1
            continue
        analise = sugestoes.get(tombo, {})
        if situacao == "revisar" and analise.get("aprovacao"):
            situacao = "apto"
        if r.get("estado") in ("correspondencia", "revisar"):
            situacao = r["estado"]
        contagem[situacao] += 1
        if situacao in ("correspondencia", "revisar", "outro_tipo"):
            sugestao = sugestoes.get(tombo)
            detalhes.append({
                "tombo": tombo, "titulo": r.get("titulo") or i.get("titulo") or i.get("arquivo"),
                "estado": situacao, "id": r.get("id"), "isbn": i.get("isbn"),
                "motivo": r.get("motivo") or " | ".join(i.get("motivos", [])),
                "destino": i.get("fila_destino"), "proximo_passo": i.get("proximo_passo"),
                "ia": sugestao,
            })
    return {
        "lote": relatorio["lote"], "revisao": relatorio["revisao"], "sha": sha,
        "totais": relatorio["totais"], "relatorio": True,
        "motivo_bloqueio": bloqueio(relatorio), "pendentes": contagem["apto"],
        "correspondencias": contagem["correspondencia"], "andamento": dict(contagem),
        "materiais_pendentes": contagem["apto_material"],
        "aprovados_ia": sum(bool(v.get("aprovacao")) for v in sugestoes.values()),
        "relatorio_ia": bool(sugestoes),
        "pendencias": detalhes, "enviados": dict(Counter(r["estado"] for r in itens_envio.values())),
        "ultimo_erro": envio.get("ultimo_erro"),
    }


def aprovados(relatorio):
    return {r["tombo_id"]: r["sha256_pdf"] for r in relatorio["itens"]
            if r["estado"] in ("apto", "apto_material")}


def bloqueio(relatorio):
    if not relatorio["revisao_confirmada"]:
        return "A revisão não foi confirmada. Valide o lote novamente."
    if relatorio["manifesto_legado"]:
        return "Solicite a versão atual do manifesto para habilitar o envio."
    if relatorio["arquivos_sem_referencia"]:
        return "Há arquivos sem referência no manifesto. Confira o relatório."
    return ""


def validar_lote(raiz, origem):
    def progresso(n, total, tombo):
        print(f"Validando {n}/{total} · {tombo}", flush=True)

    local = origem.startswith("/")
    relatorio = via.simular(Path(origem) if local else None, raiz, progresso,
                            origem_rclone=None if local else origem)
    salvar(controle_lote(raiz, origem) / "validacao.json", relatorio)
    print(json.dumps(relatorio["totais"], ensure_ascii=False), flush=True)


def cadastrar(item, origem, bruto, raiz, api, preparo, sessao, chave, *, rever=False, correcao=None):
    arquivos, hashes = via.referencias(origem, item, False)
    with origem.materializar(arquivos) as pasta:
        try:
            ficha, _ = via.validar_trio(pasta, item, arquivos, hashes, False, api, preparo,
                                        via.revisoes_da_biblioteca(raiz), correcao=correcao)
        except (ValueError, OSError) as exc:
            return {"estado": "revisar", "motivo": str(exc)}
        criterios = [{"titulo": ficha["titulo"]}]
        if ficha.get("isbn"):
            criterios.insert(0, {"isbn": ficha["isbn"]})
        id_titulo = None
        for criterio in criterios:
            consulta = api.consultar_livro(sessao, chave, exato=True, **criterio)
            if consulta.get("encontrado") is True:
                if "titulo" in criterio and rever:
                    id_titulo = consulta.get("id")
                    continue
                return {"estado": "correspondencia", "id": consulta.get("id"),
                        "criterio": next(iter(criterio)),
                        "motivo": "Correspondência no catálogo; confira a edição."}
            if consulta.get("encontrado") is not False:
                raise RuntimeError("Consulta prévia inconclusiva")
        if rever:
            try:
                api.verificar_titulo_para_cadastro(sessao, chave, ficha)
            except api.RevisaoHomonimos as exc:
                return {"estado": "correspondencia", "id": id_titulo, "motivo": str(exc)}
        if origem.manifesto() != bruto:
            raise RuntimeError("O manifesto mudou. Valide a nova revisão antes de enviar.")
        with tempfile.TemporaryDirectory(prefix=".via-expressa-", dir=raiz) as temp:
            caminho = Path(temp) / "ficha.json"
            caminho.write_text(json.dumps(ficha, ensure_ascii=False), encoding="utf-8")
            tipo_api, _ = via.classificar_material(item)
            r = api.enviar(caminho, realmente=True, chave=chave, sessao=sessao, tipo_api=tipo_api)
        if r.get("estado") == "cadastrado" and r.get("id_remoto"):
            return {"estado": "cadastrado", "id": r["id_remoto"],
                    "datacriacao": r.get("datacriacao"), "http": r.get("http_status")}
        if r.get("http_status") in (400, 413, 422):
            return {"estado": "revisar", "http": r["http_status"],
                    "motivo": (r.get("resposta") or {}).get("mensagem", r["estado"])}
        raise RuntimeError(f"Cadastro não confirmado (HTTP {r.get('http_status')}). Confira o diário.")


def enviar_lote(raiz, origem, sha, *, rever=False):
    relatorio = ler(controle_lote(raiz, origem) / "validacao.json")
    if not relatorio or relatorio["manifesto_sha256"] != via.digest(sha):
        raise ValueError("Valide a revisão selecionada antes de enviar.")
    if motivo := bloqueio(relatorio):
        raise ValueError(motivo)
    lote = via.OrigemLocal(origem) if origem.startswith("/") else via.OrigemRclone(origem)
    bruto = lote.manifesto()
    if hashlib.sha256(bruto).hexdigest() != sha:
        raise ValueError("O manifesto mudou. Valide o lote novamente.")
    aptos = aprovados(relatorio)
    sugestoes = ler(controle_lote(raiz, origem) / ("ia-" + sha + ".json"), {})
    correcoes = {tombo: analise["aprovacao"] for tombo, analise in sugestoes.items()
                 if analise.get("aprovacao")}
    candidatos = [i for i in json.loads(bruto)["itens"]
                  if (i["estado"] in ("apto", "outro_tipo") and aptos.get(i["tombo_id"]) == i["pdf"]["sha256"])
                  or (i["estado"] == "revisar" and
                      correcoes.get(i["tombo_id"], {}).get("pdf_sha256") == i["pdf"]["sha256"])]
    destino = arquivo_envio(raiz, origem, sha)
    execucao = ler(destino, {"manifesto_sha256": sha, "itens": {}})
    feitos = execucao["itens"]
    candidatos = [i for i in candidatos
                  if (feitos.get(i["tombo_id"], {}).get("estado") == "correspondencia"
                      if rever else i["tombo_id"] not in feitos)]
    if not candidatos:
        print("Nenhum livro apto pendente de envio.", flush=True)
        return
    api = via.carregar_motor("api_via_envio", "enviar-livro-api.py")
    preparo = via.carregar_motor("preparo_via_envio", "preparar-livros.py")
    chave = api.ler_chave_chaves() or os.environ.get("BIBLIO_API_KEY")
    if not chave:
        raise ValueError("Configure a chave da API no Biblio Preparador.")
    controle = Path(raiz) / "_controle" / "envios-api.json"
    with api.criar_sessao_api() as sessao:
        sessao.max_redirects = 0
        for n, item in enumerate(candidatos, 1):
            tombo = item["tombo_id"]
            titulo = via.texto(item.get("titulo"))
            print(f"{n}/{len(candidatos)} · {tombo} · {titulo}", flush=True)
            anterior = ler(controle, {"envios": {}})["envios"].get(item["pdf"]["sha256"])
            try:
                if anterior and anterior.get("estado") == "cadastrado":
                    r = {"estado": "ja_cadastrado", "id": anterior.get("id_remoto")}
                elif anterior:
                    r = {"estado": "revisar", "motivo": "Conferir tentativa no diário oficial",
                         "estado_diario": anterior.get("estado")}
                else:
                    opcoes = {"rever": True} if rever else {}
                    if tombo in correcoes:
                        opcoes["correcao"] = correcoes[tombo]
                    r = cadastrar(item, lote, bruto, raiz, api, preparo, sessao, chave, **opcoes)
            except Exception as exc:
                execucao["ultimo_erro"] = {"tombo": tombo, "motivo": str(exc)}
                salvar(destino, execucao)
                raise
            if tombo in feitos:
                execucao.setdefault("historico", {}).setdefault(tombo, []).append(feitos[tombo])
            feitos[tombo] = {"titulo": titulo, **r}
            execucao.pop("ultimo_erro", None)
            salvar(destino, execucao)
            print(r["estado"] + (f" · ID {r['id']}" if r.get("id") else "")
                  + (f" · {r['motivo']}" if r.get("motivo") else ""), flush=True)


def contexto_revisao(raiz, origem, sha, tombo):
    pasta = controle_lote(raiz, origem)
    relatorio = ler(pasta / "validacao.json", {})
    if relatorio.get("manifesto_sha256") != via.digest(sha) or not relatorio.get("revisao_confirmada"):
        raise ValueError("Valide a revisão atual do lote.")
    registro = next((i for i in relatorio["itens"] if i.get("tombo_id") == tombo), None)
    if not registro:
        raise ValueError("Tombo não consta da revisão validada.")
    lote = via.OrigemLocal(origem) if origem.startswith("/") else via.OrigemRclone(origem)
    bruto = lote.manifesto()
    if hashlib.sha256(bruto).hexdigest() != sha:
        raise ValueError("O manifesto mudou. Valide novamente.")
    item = next(i for i in json.loads(bruto)["itens"] if i.get("tombo_id") == tombo)
    return pasta, registro, lote, item


def vincular(raiz, origem, sha, tombo, id_remoto, motivo):
    _, _, _, item = contexto_revisao(raiz, origem, sha, tombo)
    arquivo = arquivo_envio(raiz, origem, sha)
    execucao = ler(arquivo, {})
    anterior = execucao.get("itens", {}).get(tombo, {})
    if anterior.get("estado") != "correspondencia":
        raise ValueError("Este tombo não tem correspondência aberta para vincular.")
    if not re.fullmatch(r"[1-9][0-9]*", id_remoto or "") or not via.texto(motivo):
        raise ValueError("Informe o ID conferido e a evidência de que é a mesma edição.")
    api = via.carregar_motor("api_via_vinculo", "enviar-livro-api.py")
    chave = api.ler_chave_chaves() or os.environ.get("BIBLIO_API_KEY")
    if not chave:
        raise ValueError("Configure a chave da API.")
    with api.criar_sessao_api() as sessao:
        sessao.max_redirects = 0
        r = api.post_consulta_com_espera(sessao, chave, {
            "action": "consultar_livro", "id": int(id_remoto)})
        q = r.json()
    if r.status_code != 200 or q.get("encontrado") is not True or str(q.get("id")) != id_remoto:
        raise ValueError("O catálogo não confirmou o ID informado.")
    isbn_lote = api.normalizar_isbn_consulta(item.get("isbn"))
    isbn_catalogo = api.normalizar_isbn_consulta(q.get("isbn"))
    if isbn_lote and isbn_catalogo and isbn_lote != isbn_catalogo:
        raise ValueError("O ISBN do registro é diferente. Confira como nova edição.")
    execucao.setdefault("historico", {}).setdefault(tombo, []).append(anterior)
    execucao["itens"][tombo] = {"estado": "vinculado", "id": int(id_remoto),
                                "titulo": q.get("titulo"), "motivo": motivo,
                                "isbn": isbn_catalogo, "confirmado_em": api.agora()}
    salvar(arquivo, execucao)
    print(f"{tombo} vinculado ao ID {id_remoto}.", flush=True)


def correcao_editorial(item, ficha, paginas, analise, pdf_sha256):
    """Aprova lacunas explícitas de cidade/ano com imprenta comprovada no PDF."""
    permitidos = {"cidade_edicao_ausente_no_pdf", "ano_edicao_traduzida_ausente_no_pdf"}
    motivos = set(item.get("motivos", []))
    if not motivos or not motivos <= permitidos or ficha.get("conflitos"):
        return None
    if ficha.get("revisao_manual_aprovada") or ficha.get("id_remoto"):
        return None
    if analise.get("hash_pdf") != pdf_sha256:
        return None
    pendencias = ficha.get("pendencias") or ""
    if not isinstance(pendencias, str) or any(
        p.strip() not in motivos for p in pendencias.split("|") if p.strip()
    ):
        return None
    propostas = {s["campo"]: s for s in analise.get("sugestoes", [])}
    cidade = via.texto(propostas.get("lugar", {}).get("valor"))
    ano = str(ficha.get("data") or "").strip()
    ano_proposto = via.texto(propostas.get("data", {}).get("valor"))
    if "ano_edicao_traduzida_ausente_no_pdf" in motivos:
        ano = ano_proposto
    if not re.fullmatch(r"(1[5-9]|20)[0-9]{2}", ano):
        return None
    editora = via.texto(ficha.get("editora"))
    autor = via.texto(ficha.get("nmAutor0"))
    titulo = via.texto(ficha.get("titulo"))
    if not all((cidade, editora, autor, titulo)) or len(cidade) > 110:
        return None
    anterior = via.texto(ficha.get("lugar"))
    if anterior and via.bibliografia.normalizar(anterior) != via.bibliografia.normalizar(cidade):
        return None
    if ano_proposto and ano_proposto != ano:
        return None
    norm = via.bibliografia.normalizar
    imprint = norm(f"{cidade} {editora} {ano}")
    for e in propostas.get("lugar", {}).get("evidencias", []):
        n = e.get("pagina")
        citacao = via.texto(e.get("trecho"))
        if (type(n) is int and 1 <= n <= min(12, len(paginas))
                and norm(citacao) in norm(paginas[n - 1])
                and f" {imprint} " in f" {norm(citacao)} "
                and re.search(r"\bcip\b|cataloga[cç][aã]o na publica[cç][aã]o|cataloging.in.publication",
                              paginas[n - 1], re.I)):
            break
    else:
        return None
    if analise.get("fonte_primaria", {}).get("alerta_data"):
        return None
    # Reutiliza os campos confirmados da edição e refaz somente as referências afetadas.
    titulo_completo = titulo + (": " + ficha["subTitulo"] if ficha.get("subTitulo") else "")
    edicao = via.texto(ficha.get("edicao"))
    tradutor = via.texto(ficha.get("tradutor"))
    detalhe = " ".join(p for p in (f"Trad. {tradutor}." if tradutor else "", edicao) if p)
    detalhe = " " + detalhe + " " if detalhe else " "
    ref = {
        "bibliografia": f"{autor}. *{titulo_completo}*.{detalhe}{cidade}: {editora}, {ano}.",
        "nota_completa": f"{autor}, *{titulo_completo}*,{detalhe}({cidade}: {editora}, {ano}).",
        "nota_curta": f"{autor.split(',')[0]}, *{titulo}*.",
        "autor_data": f"{autor}. {ano}. *{titulo_completo}*.{detalhe}{cidade}: {editora}.",
    }
    campos = {"lugar": cidade, "data": ano, "situacao": "pronto para cadastro",
              "situacao_metadados": "pronto para cadastro", "pendencias": "",
              "estado_via_expressa": "apto",
              "chicago": {**ref, "edicao_17": dict(ref), "edicao_18": dict(ref)}}
    prova = {"lugar": cidade, "editora": editora, "data": ano, "confirmada": True,
             "pagina_evidencia": n, "trecho_evidencia": citacao,
             "fonte_decisao": "CIP da edição conferida pelo motor no PDF"}
    return {"pdf_sha256": pdf_sha256, "campos": campos, "prova_edicao": prova}


def analisar_pendencia(raiz, origem, sha, tombo):
    import consultar_claude

    pasta, registro, lote, item = contexto_revisao(raiz, origem, sha, tombo)
    if registro["estado"] != "revisar":
        raise ValueError("Selecione um item que precisa de revisão bibliográfica.")
    if not consultar_claude.status()["ativo"]:
        raise ValueError("Ative a IA no Biblio e autorize a análise das páginas selecionadas.")
    arquivos, hashes = via.referencias(lote, item, False)
    prep = via.carregar_motor("preparo_via_ia", "preparar-livros.py")
    api = via.carregar_motor("api_via_ia", "enviar-livro-api.py")
    with lote.materializar(arquivos) as local:
        pdf = via.resolver(local, str(arquivos["pdf"]), *via.ANEXOS["pdf"][1:])
        if api.sha256(pdf) != hashes["pdf"]:
            raise ValueError("O PDF é diferente do manifesto.")
        # A IA pode sugerir evidências. A promoção depende de nova revisão do lote.
        paginas = prep.paginas_pdftotext(str(pdf), ate=40)
        ficha_path = via.resolver(local, str(arquivos["ficha"]), *via.ANEXOS["ficha"][1:])
        if api.sha256(ficha_path) != hashes["ficha"]:
            raise ValueError("A ficha é diferente do manifesto.")
        ficha = ler(ficha_path)
        analise = consultar_claude.analisar(pdf, paginas, contexto=ficha)
        correcao = correcao_editorial(item, ficha, paginas, analise, hashes["pdf"])
        if correcao:
            try:
                via.validar_trio(local, item, arquivos, hashes, False, api, prep,
                                 via.revisoes_da_biblioteca(raiz), correcao=correcao)
            except (ValueError, OSError) as exc:
                analise["motivo_aprovacao"] = str(exc)
            else:
                analise["aprovacao"] = correcao
                analise["estado"] = "apto após conferência da evidência"
    caminho = pasta / ("ia-" + sha + ".json")
    sugestoes = ler(caminho, {})
    sugestoes[tombo] = analise
    salvar(caminho, sugestoes)
    print(f"{tombo}: {analise.get('estado', 'analisado')} · {analise.get('motivo', '')}", flush=True)


def analisar_pendencias(raiz, origem, sha):
    import consultar_claude

    if not consultar_claude.status()["ativo"]:
        raise ValueError("Ative a IA no Biblio e autorize a análise das páginas selecionadas.")
    atual = estado(raiz, origem)
    if atual.get("sha") != via.digest(sha):
        raise ValueError("Valide a revisão atual do lote.")
    tombos = [i["tombo"] for i in atual["pendencias"]
              if i["estado"] == "revisar" and i["tombo"] and not i.get("ia")]
    for tombo in tombos:
        try:
            analisar_pendencia(raiz, origem, sha, tombo)
        except (ValueError, OSError) as exc:
            print(f"{tombo} continua em revisão · {exc}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("acao", choices=("validar", "enviar", "rever", "vincular", "ia", "ia_lote"))
    parser.add_argument("--raiz", type=Path, required=True)
    parser.add_argument("--origem", required=True)
    parser.add_argument("--sha")
    parser.add_argument("--tombo")
    parser.add_argument("--id-remoto")
    parser.add_argument("--motivo")
    args = parser.parse_args()
    try:
        origem = normalizar_origem(args.origem)
        local = via.carregar_motor("biblioteca_via_envio", "biblioteca-local.py")
        with local.trava_execucao(args.raiz, "Via Expressa"):
            if args.acao == "validar":
                validar_lote(args.raiz, origem)
            elif args.acao == "vincular":
                vincular(args.raiz, origem, args.sha, args.tombo, args.id_remoto, args.motivo)
            elif args.acao == "ia":
                analisar_pendencia(args.raiz, origem, args.sha, args.tombo)
            elif args.acao == "ia_lote":
                analisar_pendencias(args.raiz, origem, args.sha)
            else:
                enviar_lote(args.raiz, origem, args.sha, rever=args.acao == "rever")
    except Exception as exc:
        print(f"Via Expressa interrompida: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
