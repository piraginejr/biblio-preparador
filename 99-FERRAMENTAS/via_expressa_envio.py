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
import time
import subprocess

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


# Retentativas de IA não autorizam cadastros. O histórico fica dentro do
# JSON da revisão, de modo que o backup incremental existente o capture.
MAX_TENTATIVAS_IA = 3
MAX_RODADAS_IA = 6
PAUSA_IA = 900
PAUSA_COTA_IA = 3600


def politica_ia(analise, *, agora=None, legado_em=0):
    """Distingue resultado válido, bloqueio e problema transitório de provedor."""
    agora = time.time() if agora is None else agora
    if not analise:
        return {"estado": "nova", "elegivel_agora": True, "tentativas": 0}
    estado = analise.get("estado")
    tipo = analise.get("tipo_falha", "")
    motivo = via.texto(analise.get("motivo")).casefold()
    meta = analise.get("retentativa") or {}
    tentativas = meta.get("tentativas", int(estado == "falha"))
    if type(tentativas) is not int or tentativas < 0:
        return {"estado": "bloqueada", "elegivel_agora": False, "tentativas": 0}
    base = {"tentativas": tentativas, "elegivel_agora": False}
    if analise.get("aprovacao") or estado not in ("falha", "indisponível", "desativado"):
        return {**base, "estado": "analisada"}
    if (estado == "desativado" or tipo == "autenticacao"
            or "cli não instalado" in motivo or "nenhuma página" in motivo
            or "não autorizado" in motivo):
        return {**base, "estado": "bloqueada"}
    transitorio = estado == "falha" or tipo in ("cota", "tempo", "servico", "resposta_invalida") or any(
        t in motivo for t in ("em pausa", "cota", "tentativa recente", "tempo limite", "indisponível"))
    if not transitorio:
        return {**base, "estado": "bloqueada"}
    if tentativas >= MAX_TENTATIVAS_IA:
        return {**base, "estado": "limite"}
    espera = PAUSA_COTA_IA if tipo == "cota" or "cota" in motivo else PAUSA_IA
    proxima = meta.get("proxima_em", legado_em + espera)
    if not isinstance(proxima, (int, float)) or not 0 <= proxima < 10**11:
        return {**base, "estado": "bloqueada"}
    return {**base, "estado": "retentar" if agora >= proxima else "aguardar",
            "elegivel_agora": agora >= proxima, "proxima_em": proxima}


def registrar_resultado_ia(anterior, analise, *, agora=None):
    agora = time.time() if agora is None else agora
    anterior = anterior or {}
    p = politica_ia(anterior, agora=agora)
    atual = dict(analise)
    # "Indisponível" por pausa/cota não é uma nova chamada. Contar falhas
    # efetivas e respostas concluídas, sem gastar tentativas durante pausa.
    tentativas = p["tentativas"] + int(any(t.get("nova_consulta") for t in atual.get("tentativas_modelos",[]))
             or atual.get("estado") not in ("indisponível", "desativado", "preservado"))
    historico = list(anterior.get("historico_tentativas") or [])
    if anterior:
        historico.append({k: v for k, v in anterior.items() if k != "historico_tentativas"})
    espera = PAUSA_COTA_IA if (atual.get("tipo_falha") == "cota" or
                              "cota" in via.texto(atual.get("motivo")).casefold()) else PAUSA_IA
    atual["retentativa"] = {"tentativas": tentativas, "registrada_em": agora,
                           "proxima_em": agora + espera}
    atual["historico_tentativas"] = historico
    return atual


def pendencia_ia_agora(i):
    if not i.get("ia_elegivel") or not i.get("tombo"):
        return False
    return i.get("ia_status", politica_ia(i.get("ia"))).get("elegivel_agora", False)


def tombos_confirmados_anteriores(pasta, sha):
    confirmados=set()
    for f in pasta.glob("envio-*.json"):
        if f.name=="envio-"+sha+".json":
            continue
        for tombo, item in ler(f,{}).get("itens",{}).items():
            if item.get("estado") in ("cadastrado","vinculado","ja_cadastrado") and item.get("id"):
                confirmados.add(tombo)
    return confirmados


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
    historicos_confirmados = tombos_confirmados_anteriores(pasta, sha)
    ia_path = pasta / ("ia-" + sha + ".json")
    sugestoes = ler(ia_path, {})
    legado_em = ia_path.stat().st_mtime if ia_path.is_file() else 0
    contagem_ia = Counter()
    contagem = Counter()
    por_tipo = {}
    conferencias_tipo = Counter()
    for i in relatorio["itens"]:
        tombo = i.get("tombo_id")
        r = itens_envio.get(tombo, {})
        conferencia = (r.get("conferencia_tipo") or {}).get("estado")
        if conferencia in ("confirmado", "divergente", "pendente"):
            conferencias_tipo[conferencia] += 1
        situacao = i["estado"]
        tipo = i.get("tipo_api") or i.get("tipo_obra") or (
            "livro" if i.get("estado_manifesto") == "apto" else "não classificado")
        contagem_tipo = por_tipo.setdefault(tipo, Counter())
        if situacao == "ja_cadastrado" or r.get("estado") == "cadastrado":
            contagem["cadastrado"] += 1
            contagem_tipo["cadastrado"] += 1
            continue
        if r.get("estado") in ("vinculado", "ja_cadastrado"):
            contagem["cadastrado"] += 1
            contagem_tipo["cadastrado"] += 1
            continue
        if tombo in historicos_confirmados:
            situacao = "revisar"
            r = {**r, "estado":"revisar", "motivo":"Tombo confirmado em revisão anterior; "
                 "conferir atualização e nunca reenviar automaticamente."}
            i = {**i, "arquivo_arquivado":True}
        analise = sugestoes.get(tombo, {})
        if situacao == "revisar" and analise.get("aprovacao"):
            situacao = "apto"
        if r.get("estado") in ("correspondencia", "revisar"):
            situacao = r["estado"]
        contagem[situacao] += 1
        contagem_tipo[situacao] += 1
        if situacao in ("correspondencia", "revisar", "outro_tipo"):
            sugestao = sugestoes.get(tombo)
            elegivel = situacao in ("revisar", "outro_tipo") and bool(tombo and i.get("sha256_pdf")) and not i.get("arquivo_arquivado")
            ia_status = politica_ia(sugestao, legado_em=legado_em) if elegivel else {}
            if elegivel:
                contagem_ia[ia_status["estado"]] += 1
            detalhes.append({
                "tombo": tombo, "titulo": r.get("titulo") or i.get("titulo") or i.get("arquivo"),
                "estado": situacao, "id": r.get("id"), "isbn": i.get("isbn"),
                "tipo": tipo, "motivo_encaminhamento": i.get("motivo_encaminhamento"),
                "ia_elegivel": elegivel, "ia_status": ia_status,
                "motivo": r.get("motivo") or " | ".join(i.get("motivos", [])),
                "destino": i.get("fila_destino"), "proximo_passo": i.get("proximo_passo"),
                "ia": sugestao,
            })
    return {
        "lote": relatorio["lote"], "revisao": relatorio["revisao"], "sha": sha,
        "totais": relatorio["totais"], "relatorio": True,
        "motivo_bloqueio": bloqueio(relatorio), "pendentes": contagem["apto"],
        "correspondencias": contagem["correspondencia"], "andamento": dict(contagem),
        "por_tipo": {k: dict(v) for k, v in sorted(por_tipo.items())},
        "conferencias_tipo": dict(conferencias_tipo),
        "materiais_pendentes": contagem["apto_material"],
        "aprovados_ia": sum(bool(v.get("aprovacao")) for v in sugestoes.values()),
        "relatorio_ia": bool(sugestoes),
        "pendencias": detalhes, "enviados": dict(Counter(r["estado"] for r in itens_envio.values())),
        "ultimo_erro": envio.get("ultimo_erro"),
        "ia_resumo": dict(contagem_ia),
        "total_materiais": sum(contagem.values()),
        "ultimo_ciclo": ler(pasta / ("ciclo-" + sha + ".json"), {}),
        "retentativas_automaticas": ler(pasta / ("retentativa-" + sha + ".json"), {}),
    }


def aprovados(relatorio):
    return {r["tombo_id"]: r["sha256_pdf"] for r in relatorio["itens"]
            if r["estado"] in ("apto", "apto_material")}


def bloqueio(relatorio):
    if relatorio.get("contrato_validacao") != via.CONTRATO_VALIDACAO:
        return "Revalide o lote com o contrato atual da Via Expressa; os cadastros confirmados serão preservados."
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


def preservar_evidencia(raiz, item, bruto, original, validada, payload, hashes):
    """Evidência privada imutável, por revisão/tombo/PDF, antes de qualquer consulta.
    O JSON original completo (até campos sem coluna remota) permanece preservado.
    """
    copia = dict(validada)
    for campo in ("pdf_preparado", "capa"):
        copia[campo] = original.get(campo)
    dados = {
        "formato": 1, "manifesto_sha256": hashlib.sha256(bruto).hexdigest(),
        "tombo": item["tombo_id"], "pdf_sha256": hashes["pdf"],
        "ficha_sha256": hashes["ficha"], "item_manifesto": item,
        "ficha_original": original, "ficha_validada": copia,
        "payload_previsto": payload,
    }
    raw = (json.dumps(dados, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    sha = hashlib.sha256(raw).hexdigest()
    pasta = Path(raiz) / "_controle" / "via-expressa-evidencias"
    if pasta.is_symlink():
        raise ValueError("pasta de evidências é link simbólico")
    pasta.mkdir(parents=True, exist_ok=True, mode=0o700)
    alvo = pasta / (sha + ".json")
    with tempfile.NamedTemporaryFile(dir=pasta, prefix=".evidencia-", delete=False) as arq:
        temp = Path(arq.name)
        try:
            arq.write(raw)
            arq.flush()
            os.fsync(arq.fileno())
            arq.close()
            try:
                os.link(temp, alvo)
            except FileExistsError:
                if alvo.is_symlink() or alvo.read_bytes() != raw:
                    raise ValueError("evidência existente divergente; preservada")
        finally:
            temp.unlink(missing_ok=True)
    return {"arquivo": str(alvo.relative_to(raiz)), "sha256": sha,
            "ficha_sha256": hashes["ficha"], "manifesto_sha256": dados["manifesto_sha256"]}


def conferir_tipo_remoto(api, sessao, chave, id_remoto, tipo_api):
    """Consulta somente leitura; falha nunca reabre um cadastro confirmado."""
    esperado = api.TIPOS_API[tipo_api]
    try:
        r = api.post_consulta_com_espera(sessao, chave, {
            "action": "consultar_livro", "id": int(id_remoto)})
        q = r.json()
        if r.status_code != 200 or not isinstance(q, dict) or q.get("encontrado") is not True:
            return {"estado": "pendente", "tipo_esperado": esperado}
        candidatos = q.get("candidatos")
        if not isinstance(candidatos, list) or len(candidatos) != 1:
            return {"estado": "pendente", "tipo_esperado": esperado}
        c = candidatos[0]
        if (not isinstance(c, dict) or str(c.get("id")) != str(id_remoto)
                or str(c.get("tipo")) not in api.TIPOS_API.values()):
            return {"estado": "pendente", "tipo_esperado": esperado}
        recebido = str(c["tipo"])
        return {"estado": "confirmado" if recebido == esperado else "divergente",
                "tipo_esperado": esperado, "tipo_remoto": recebido}
    except Exception:
        return {"estado": "pendente", "tipo_esperado": esperado}


def cadastrar(item, origem, bruto, raiz, api, preparo, sessao, chave, *, rever=False, correcao=None):
    arquivos, hashes = via.referencias(origem, item, False)
    with origem.materializar(arquivos) as pasta:
        try:
            ficha, _ = via.validar_trio(pasta, item, arquivos, hashes, False, api, preparo,
                                        via.revisoes_da_biblioteca(raiz), correcao=correcao)
        except (ValueError, OSError) as exc:
            return {"estado": "revisar", "motivo": str(exc)}
        tipo_api, _ = via.classificar_material(item)
        ficha_path = via.resolver(pasta, str(arquivos["ficha"]), *via.ANEXOS["ficha"][1:])
        original_bruto = ficha_path.read_bytes()
        if hashlib.sha256(original_bruto).hexdigest() != hashes["ficha"]:
            raise ValueError("ficha original mudou antes de arquivar evidência")
        evidencia = preservar_evidencia(
            raiz, item, bruto, json.loads(original_bruto), ficha,
            api.montar_payload(ficha, tipo_api=tipo_api), hashes)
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
                        "criterio": next(iter(criterio)), "evidencia_metadados": evidencia,
                        "motivo": "Correspondência no catálogo; confira a edição."}
            if consulta.get("encontrado") is not False:
                raise RuntimeError("Consulta prévia inconclusiva")
        if rever:
            try:
                api.verificar_titulo_para_cadastro(sessao, chave, ficha, tipo_api=tipo_api)
            except api.RevisaoHomonimos as exc:
                return {"estado": "correspondencia", "id": id_titulo, "motivo": str(exc),
                        "evidencia_metadados": evidencia}
        if origem.manifesto() != bruto:
            raise RuntimeError("O manifesto mudou. Valide a nova revisão antes de enviar.")
        with tempfile.TemporaryDirectory(prefix=".via-expressa-", dir=raiz) as temp:
            caminho = Path(temp) / "ficha.json"
            caminho.write_text(json.dumps(ficha, ensure_ascii=False), encoding="utf-8")
            r = api.enviar(caminho, realmente=True, chave=chave, sessao=sessao,
                           tipo_api=tipo_api, evidencia_via=evidencia)
        if r.get("estado") == "cadastrado" and r.get("id_remoto"):
            # O diário oficial já confirmou o ID. Esta consulta não altera
            # o cadastro nem transforma falha de leitura em novo envio.
            conferencia = conferir_tipo_remoto(api, sessao, chave, r["id_remoto"], tipo_api)
            return {"estado": "cadastrado", "id": r["id_remoto"],
                    "datacriacao": r.get("datacriacao"), "http": r.get("http_status"),
                    "tipo_api": tipo_api, "evidencia_metadados": evidencia,
                    "conferencia_tipo": conferencia}
        if r.get("http_status") in (400, 413, 422):
            return {"estado": "revisar", "http": r["http_status"], "tipo_api": tipo_api,
                    "evidencia_metadados": evidencia,
                    "motivo": (r.get("resposta") or {}).get("mensagem", r["estado"])}
        raise RuntimeError(f"Cadastro não confirmado (HTTP {r.get('http_status')}). Confira o diário.")


def enviar_lote(raiz, origem, sha, *, rever=False, escopo="todos"):
    if escopo not in ("todos", "documentos", "livros"):
        raise ValueError("Escopo de envio inválido.")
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
    # O filtro usa a classificação aprovada pelo próprio motor, nunca o título
    # nem a extensão. Uma correção editorial da IA só pode promover livro.
    bloqueados = tombos_confirmados_anteriores(controle_lote(raiz, origem), sha)
    bloqueados.update(r["tombo_id"] for r in relatorio["itens"] if r.get("arquivo_arquivado"))
    candidatos = [i for i in candidatos if i["tombo_id"] not in bloqueados]
    materiais = {r["tombo_id"] for r in relatorio["itens"] if r["estado"] == "apto_material"}
    if escopo != "todos":
        candidatos = [i for i in candidatos
                      if (i["tombo_id"] in materiais) == (escopo == "documentos")]
    destino = arquivo_envio(raiz, origem, sha)
    execucao = ler(destino, {"manifesto_sha256": sha, "itens": {}})
    feitos = execucao["itens"]
    candidatos = [i for i in candidatos
                  if (feitos.get(i["tombo_id"], {}).get("estado") == "correspondencia"
                      if rever else i["tombo_id"] not in feitos)]
    if not candidatos:
        print("Nenhum material apto pendente de envio.", flush=True)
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


def paginas_amostra(prep, pdf):
    """Preserva numeração real e acrescenta créditos finais, sem enviar o PDF."""
    paginas = prep.paginas_pdftotext(str(pdf), ate=40)
    try:
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True,
                              check=True, timeout=25)
        m = re.search(r"^Pages:\s+(\d+)", info.stdout, re.M)
        total = int(m.group(1)) if m else 0
        # Limita memória e páginas extraídas. As páginas intermediárias não
        # lidas são lacunas, e nunca são tratadas como evidência.
        if len(paginas) < total <= 5000:
            inicio = max(len(paginas) + 1, total - 3)
            fim = subprocess.run(["pdftotext", "-layout", "-f", str(inicio), "-l",
                                  str(total), str(pdf), "-"], capture_output=True,
                                 text=True, check=True, timeout=30)
            ultimas = fim.stdout.split("\f")
            if ultimas and not ultimas[-1].strip():
                ultimas.pop()
            if len(ultimas) == total - inicio + 1:
                paginas = paginas + [""] * (inicio - len(paginas) - 1) + ultimas
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return paginas


def analisar_pendencia(raiz, origem, sha, tombo):
    import consultar_claude

    pasta, registro, lote, item = contexto_revisao(raiz, origem, sha, tombo)
    # O estado operacional pode incluir rejeições posteriores à validação.
    # A lista de pendências atual é a autoridade; nunca analisar confirmados.
    relatorio = ler(pasta / "validacao.json", {})
    if motivo := bloqueio(relatorio):
        raise ValueError(motivo)
    atual = estado(raiz, origem)
    if not any(i["tombo"] == tombo and i.get("ia_elegivel") for i in atual["pendencias"]):
        raise ValueError("Material não está pendente de revisão; o cadastro confirmado é preservado.")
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
        paginas = paginas_amostra(prep, pdf)
        ficha_path = via.resolver(local, str(arquivos["ficha"]), *via.ANEXOS["ficha"][1:])
        if api.sha256(ficha_path) != hashes["ficha"]:
            raise ValueError("A ficha é diferente do manifesto.")
        ficha = ler(ficha_path)
        analise = consultar_claude.analisar(pdf, paginas, contexto=ficha)
        analise.pop("aprovacao", None)
        # Para documentos não presumir a identidade de um livro nem usar
        # a correção editorial de cidade/ano de edição traduzida.
        # A IA registra evidências e hipóteses auditáveis, sem reclassificar,
        # inventar campos, mexer na ficha original ou liberar um fragmento.
        correcao = (correcao_editorial(item, ficha, paginas, analise, hashes["pdf"])
                    if item.get("estado") != "outro_tipo" else None)
        if item.get("estado") == "outro_tipo":
            analise["rota_material"] = via.classificar_material(item)[0] or "sem rota comprovada"
            analise["motivo_aprovacao"] = ("Sugestões documentais registradas. Revalidar com "
                                           "evidência bibliográfica; revisão humana apenas se necessário.")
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
    sugestoes[tombo] = registrar_resultado_ia(sugestoes.get(tombo), analise)
    salvar(caminho, sugestoes)
    print(f"{tombo}: {analise.get('estado', 'analisado')} · {analise.get('motivo', '')}", flush=True)


def analisar_pendencias(raiz, origem, sha, *, somente_retentativas=False):
    import consultar_claude

    atual = estado(raiz, origem)
    if atual.get("sha") != via.digest(sha):
        raise ValueError("Valide a revisão atual do lote.")
    if not consultar_claude.status()["ativo"]:
        print("IA não autorizada. Pendências preservadas; aptos independentes continuam disponíveis.", flush=True)
        return
    tombos = [i["tombo"] for i in atual["pendencias"]
              if pendencia_ia_agora(i) and (not somente_retentativas or i.get("ia"))]
    print(f"IA: {len(tombos)} pendências novas ou com retentativa liberada nesta revisão.", flush=True)
    for n, tombo in enumerate(tombos, 1):
        print(f"IA {n}/{len(tombos)} · {tombo}", flush=True)
        try:
            analisar_pendencia(raiz, origem, sha, tombo)
        except (ValueError, OSError) as exc:
            print(f"{tombo} continua em revisão · {exc}", flush=True)


def agendar_retentativas(raiz, origem, atual, *, agora=None):
    """Somente o ciclo autorizado registra uma fila de IA; nunca de envio."""
    agora = time.time() if agora is None else agora
    pendencias = [i for i in atual.get("pendencias", [])
                  if i.get("ia_elegivel") and i.get("ia_status", {}).get("estado") in ("retentar", "aguardar")]
    if not pendencias or not atual.get("sha"):
        return
    sha = via.digest(atual["sha"])
    caminho = controle_lote(raiz, origem) / ("retentativa-" + sha + ".json")
    anterior = ler(caminho, {})
    # Não reiniciar contadores ao repetir o botão na mesma revisão.
    rodadas = anterior.get("rodadas", 0)
    salvar(caminho, {"origem": origem, "sha": sha, "rodadas": rodadas,
           "nao_antes": max(anterior.get("nao_antes", 0), agora + PAUSA_IA),
           "somente_ia": True, "estado": "aguardando" if rodadas < MAX_RODADAS_IA else "limite"})


def proxima_retentativa(raiz, *, agora=None):
    """Apenas leitura, chamada pelo servidor ocioso; não acessa Drive/API."""
    agora = time.time() if agora is None else agora
    pasta = pasta_controle(raiz)
    if pasta.is_symlink():
        return None
    for p in sorted(pasta.glob("*/retentativa-*.json")):
        try:
            if p.is_symlink() or p.parent.is_symlink():
                continue
            fila = ler(p, {})
            origem, sha = fila["origem"], via.digest(fila["sha"])
            if (fila.get("somente_ia") is not True or fila.get("estado") != "aguardando"
                    or fila.get("rodadas", MAX_RODADAS_IA) >= MAX_RODADAS_IA
                    or agora < fila.get("nao_antes", float("inf"))
                    or p != controle_lote(raiz, origem) / ("retentativa-" + sha + ".json")):
                continue
            atual = estado(raiz, origem)
            if atual.get("sha") != sha or atual.get("motivo_bloqueio"):
                continue
            if any(i.get("ia") and pendencia_ia_agora(i) for i in atual["pendencias"]):
                return origem, sha
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return None


def retomar_ia(raiz, origem, sha):
    atual = estado(raiz, origem)
    p = controle_lote(raiz, origem) / ("retentativa-" + via.digest(sha) + ".json")
    fila = ler(p, {})
    if (fila.get("somente_ia") is not True or fila.get("origem") != origem
            or fila.get("sha") != sha or fila.get("estado") != "aguardando"
            or atual.get("sha") != sha or atual.get("motivo_bloqueio")
            or fila.get("rodadas", MAX_RODADAS_IA) >= MAX_RODADAS_IA
            or time.time() < fila.get("nao_antes", float("inf"))):
        raise ValueError("Retentativa não autorizada ou revisão alterada.")
    # Registrar antes de consultar a IA: uma interrupção não dispara loops.
    fila["rodadas"] += 1
    fila["nao_antes"] = time.time() + PAUSA_IA
    if fila["rodadas"] >= MAX_RODADAS_IA:
        fila["estado"] = "limite"
    salvar(p, fila)
    analisar_pendencias(raiz, origem, sha, somente_retentativas=True)
    atual = estado(raiz, origem)
    if not any(i.get("ia_status", {}).get("estado") in ("retentar", "aguardar")
               for i in atual.get("pendencias", [])):
        salvar(p, {**fila, "estado": "concluida"})
    print("Retentativa de IA concluída; nenhum cadastro realizado em segundo plano.", flush=True)


def processar_lote(raiz, origem, *, escopo="nenhum"):
    """Validar, tentar IA e enviar aptos no escopo explicitamente autorizado."""
    if escopo not in ("nenhum", "todos", "documentos", "livros"):
        raise ValueError("Escopo de processamento inválido.")
    print("Etapa 1/3 · Validação", flush=True)
    validar_lote(raiz, origem)
    atual = estado(raiz, origem)
    sha = atual["sha"]
    if motivo := atual.get("motivo_bloqueio"):
        raise ValueError(motivo)
    antes = ler(arquivo_envio(raiz, origem, sha), {}).get("itens", {})
    print("Etapa 2/3 · IA e conferência das evidências", flush=True)
    # Compatibilidade de testes/resultados legados sem política no estado.
    if any((pendencia_ia_agora(i) if i.get("tombo") else
            i.get("ia_elegivel") and not i.get("ia")) for i in atual["pendencias"]):
        analisar_pendencias(raiz, origem, sha)
    atual = estado(raiz, origem)
    if atual["sha"] != sha or atual.get("motivo_bloqueio"):
        raise ValueError("A revisão mudou ou está bloqueada. Nenhum envio automático.")
    agendar_retentativas(raiz, origem, atual)
    print("Etapa 3/3 · Aptos e exceções", flush=True)
    if escopo != "nenhum":
        enviar_lote(raiz, origem, sha, escopo=escopo)
        atual = estado(raiz, origem)
    depois = ler(arquivo_envio(raiz, origem, sha), {}).get("itens", {})
    novos = sum(i.get("estado") == "cadastrado" and antes.get(t, {}).get("estado") != "cadastrado"
                for t, i in depois.items())
    resumo = {k: atual[k] for k in ("andamento", "pendentes", "materiais_pendentes",
                                      "correspondencias", "aprovados_ia")}
    salvar(controle_lote(raiz, origem) / ("ciclo-" + sha + ".json"),
           {"escopo": escopo, "estado": "concluido", "novos_cadastros": novos,
            "ia": atual.get("ia_resumo", {}), "concluido_em": time.time(), **resumo})
    print(f"Ciclo concluído · {novos} novos cadastros · escopo {escopo}. Pendências preservadas.", flush=True)
    print(json.dumps(resumo, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("acao", choices=("validar", "enviar", "rever", "vincular", "ia", "ia_lote", "ia_retomar", "processar"))
    parser.add_argument("--raiz", type=Path, required=True)
    parser.add_argument("--origem", required=True)
    parser.add_argument("--sha")
    parser.add_argument("--escopo", choices=("nenhum", "todos", "documentos", "livros"))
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
            elif args.acao == "processar":
                processar_lote(args.raiz, origem, escopo=args.escopo or "nenhum")
            elif args.acao == "vincular":
                vincular(args.raiz, origem, args.sha, args.tombo, args.id_remoto, args.motivo)
            elif args.acao == "ia":
                analisar_pendencia(args.raiz, origem, args.sha, args.tombo)
            elif args.acao == "ia_lote":
                analisar_pendencias(args.raiz, origem, args.sha)
                agendar_retentativas(args.raiz, origem, estado(args.raiz, origem))
            elif args.acao == "ia_retomar":
                retomar_ia(args.raiz, origem, args.sha)
            elif args.acao in ("enviar", "rever"):
                enviar_lote(args.raiz, origem, args.sha, rever=args.acao == "rever",
                            escopo=args.escopo or "todos")
    except Exception as exc:
        print(f"Via Expressa interrompida: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
