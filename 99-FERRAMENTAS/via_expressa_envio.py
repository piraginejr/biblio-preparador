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


def listar_lotes(base):
    base = normalizar_origem(base)
    if base.startswith("/"):
        return [str(p) for p in sorted(Path(base).iterdir())
                if p.is_dir() and (p / via.MANIFESTO).is_file()]
    entradas = json.loads(via.executar_rclone(
        "lsjson", "--recursive", "--max-depth", "2", "--files-only",
        "--include", f"/*/{via.MANIFESTO}", base, prazo=90))
    lotes = []
    for entrada in entradas:
        nome, barra, arquivo = via.texto(entrada.get("Path")).partition("/")
        if not barra or arquivo != via.MANIFESTO or not re.fullmatch(r"[^/\\:\x00-\x1f]+", nome):
            continue
        if not nome.startswith((".", "_")):
            separador = "" if base.endswith(":") else "/"
            lotes.append(base + separador + nome)
    return sorted(lotes)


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
    aptos = aprovados(relatorio)
    itens_envio = envio.get("itens", {})
    return {
        "lote": relatorio["lote"], "revisao": relatorio["revisao"], "sha": sha,
        "totais": relatorio["totais"], "relatorio": True,
        "motivo_bloqueio": bloqueio(relatorio),
        "pendentes": len(aptos.keys() - itens_envio.keys()),
        "enviados": dict(Counter(r["estado"] for r in itens_envio.values())),
        "ultimo_erro": envio.get("ultimo_erro"),
    }


def aprovados(relatorio):
    return {r["tombo_id"]: r["sha256_pdf"] for r in relatorio["itens"]
            if r["estado"] == "apto"}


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


def cadastrar(item, origem, bruto, raiz, api, preparo, sessao, chave):
    arquivos, hashes = via.referencias(origem, item, False)
    with origem.materializar(arquivos) as pasta:
        try:
            ficha, _ = via.validar_trio(pasta, item, arquivos, hashes, False, api, preparo,
                                        via.revisoes_da_biblioteca(raiz))
        except (ValueError, OSError) as exc:
            return {"estado": "revisar", "motivo": str(exc)}
        criterios = [{"titulo": ficha["titulo"]}]
        if ficha.get("isbn"):
            criterios.insert(0, {"isbn": ficha["isbn"]})
        for criterio in criterios:
            consulta = api.consultar_livro(sessao, chave, exato=True, **criterio)
            if consulta.get("encontrado") is True:
                return {"estado": "correspondencia", "id": consulta.get("id"),
                        "criterio": next(iter(criterio))}
            if consulta.get("encontrado") is not False:
                raise RuntimeError("Consulta prévia inconclusiva")
        if origem.manifesto() != bruto:
            raise RuntimeError("O manifesto mudou. Valide a nova revisão antes de enviar.")
        with tempfile.TemporaryDirectory(prefix=".via-expressa-", dir=raiz) as temp:
            caminho = Path(temp) / "ficha.json"
            caminho.write_text(json.dumps(ficha, ensure_ascii=False), encoding="utf-8")
            r = api.enviar(caminho, realmente=True, chave=chave, sessao=sessao)
        if r.get("estado") == "cadastrado" and r.get("id_remoto"):
            return {"estado": "cadastrado", "id": r["id_remoto"],
                    "datacriacao": r.get("datacriacao"), "http": r.get("http_status")}
        if r.get("http_status") in (400, 413, 422):
            return {"estado": "revisar", "http": r["http_status"],
                    "motivo": (r.get("resposta") or {}).get("mensagem", r["estado"])}
        raise RuntimeError(f"Cadastro não confirmado (HTTP {r.get('http_status')}). Confira o diário.")


def enviar_lote(raiz, origem, sha):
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
    candidatos = [i for i in json.loads(bruto)["itens"] if i["estado"] == "apto"
                  and aptos.get(i["tombo_id"]) == i["pdf"]["sha256"]]
    destino = arquivo_envio(raiz, origem, sha)
    execucao = ler(destino, {"manifesto_sha256": sha, "itens": {}})
    feitos = execucao["itens"]
    candidatos = [i for i in candidatos if i["tombo_id"] not in feitos]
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
                    r = cadastrar(item, lote, bruto, raiz, api, preparo, sessao, chave)
            except Exception as exc:
                execucao["ultimo_erro"] = {"tombo": tombo, "motivo": str(exc)}
                salvar(destino, execucao)
                raise
            feitos[tombo] = {"titulo": titulo, **r}
            execucao.pop("ultimo_erro", None)
            salvar(destino, execucao)
            print(r["estado"] + (f" · ID {r['id']}" if r.get("id") else "")
                  + (f" · {r['motivo']}" if r.get("motivo") else ""), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("acao", choices=("validar", "enviar"))
    parser.add_argument("--raiz", type=Path, required=True)
    parser.add_argument("--origem", required=True)
    parser.add_argument("--sha")
    args = parser.parse_args()
    try:
        origem = normalizar_origem(args.origem)
        local = via.carregar_motor("biblioteca_via_envio", "biblioteca-local.py")
        with local.trava_execucao(args.raiz, "Via Expressa"):
            if args.acao == "validar":
                validar_lote(args.raiz, origem)
            else:
                enviar_lote(args.raiz, origem, args.sha)
    except Exception as exc:
        print(f"Via Expressa interrompida: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
