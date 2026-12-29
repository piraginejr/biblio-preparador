#!/usr/bin/env python3
"""Libera PDFs locais somente com cadastro e cópia idêntica no backup."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tempfile

import via_expressa as via
import via_expressa_envio as fluxo


def hash_arquivo(caminho, algoritmo="sha256"):
    h = hashlib.new(algoritmo, usedforsecurity=(algoritmo != "md5"))
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def plano_path(raiz):
    return fluxo.pasta_controle(raiz) / "limpeza-previa.json"


def fonte_local(raiz, caminho):
    rel = PurePosixPath(caminho)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError("Caminho local inválido na prévia.")
    if rel.parts[0] in ("_controle", "_metadados"):
        raise ValueError("Arquivo de controle fora do escopo da limpeza.")
    arquivo = raiz / rel
    if arquivo.resolve() != arquivo or arquivo.suffix.lower() != ".pdf":
        raise ValueError("A limpeza age somente sobre PDFs locais regulares.")
    return arquivo


class CatalogoBackup:
    def __init__(self, raiz, origem):
        self.origem = fluxo.normalizar_origem(origem)
        self.local = Path(self.origem) if self.origem.startswith("/") else None
        if self.local and (self.local.is_relative_to(raiz) or raiz.is_relative_to(self.local)):
            raise ValueError("Selecione a cópia do Catálogo fora da biblioteca de trabalho.")

    def candidatos(self, id_remoto, pdf):
        if not id_remoto.isascii() or not id_remoto.isdigit():
            return []
        tamanho = pdf.stat().st_size
        if self.local:
            pasta = self.local / id_remoto
            if not pasta.is_dir() or pasta.resolve() != pasta:
                return []
            return [str(p.relative_to(self.local)) for p in sorted(pasta.iterdir())
                    if p.is_file() and p.resolve() == p and p.suffix.lower() == ".pdf"
                    and p.stat().st_size == tamanho]
        separador = "" if self.origem.endswith(":") else "/"
        entradas = json.loads(via.executar_rclone(
            "lsjson", "--files-only", "--hash", "--hash-type", "MD5",
            self.origem + separador + id_remoto, prazo=45))
        mesma_medida = [e for e in entradas if e["Size"] == tamanho
                        and PurePosixPath(e["Path"]).suffix.lower() == ".pdf"]
        md5 = hash_arquivo(pdf, "md5") if mesma_medida else ""
        return [f"{id_remoto}/{e['Path']}" for e in mesma_medida
                if via.texto((e.get("Hashes") or {}).get("MD5")).lower() in ("", md5)]

    def sha256(self, rel):
        p = PurePosixPath(rel)
        if p.is_absolute() or ".." in p.parts or ":" in rel or "\\" in rel:
            raise ValueError("Caminho inválido no backup.")
        if self.local:
            arquivo = self.local / p
            if arquivo.resolve() != arquivo or not arquivo.is_file():
                raise ValueError("Arquivo indisponível no backup.")
            return hash_arquivo(arquivo)
        with tempfile.TemporaryDirectory(prefix="biblio-prova-backup-") as pasta:
            copia = Path(pasta) / "backup.pdf"
            separador = "" if self.origem.endswith(":") else "/"
            via.executar_rclone("copyto", self.origem + separador + str(p), str(copia), prazo=300)
            return hash_arquivo(copia)


def cadastrados(raiz):
    arquivo = raiz / "_controle" / "envios-api.json"
    diario = fluxo.ler(arquivo, {"envios": {}})["envios"]
    return {str(r["id_remoto"]) for r in diario.values()
            if r.get("estado") == "cadastrado" and r.get("id_remoto")}


def simular(raiz, catalogo, local):
    resolvidos = cadastrados(raiz)
    candidatos = {}
    if resolvidos:
        previa = local.liberar_espaco(raiz, exibir=False)
        for item in previa["itens"]:
            id_remoto = str(item.get("id_remoto") or "")
            if id_remoto not in resolvidos:
                continue
            for caminho in item["arquivos"]:
                if Path(caminho).suffix.lower() == ".pdf":
                    candidatos[caminho] = id_remoto
    aptos, pendentes = [], []
    for caminho, id_remoto in sorted(candidatos.items()):
        print(f"Conferindo backup · {id_remoto} · {Path(caminho).name}", flush=True)
        try:
            pdf = fonte_local(raiz, caminho)
            tamanho = pdf.stat().st_size
            opcoes = catalogo.candidatos(id_remoto, pdf)
            sha = hash_arquivo(pdf) if opcoes else ""
            copia = next((p for p in opcoes if catalogo.sha256(p) == sha), None)
            if copia:
                aptos.append({"arquivo": caminho, "id_remoto": id_remoto,
                              "sha256": sha, "bytes": tamanho, "copia": copia})
                continue
            motivo = "Cópia idêntica ainda não localizada no Catálogo"
        except (OSError, ValueError) as exc:
            motivo = str(exc)
        pendentes.append({"arquivo": caminho, "id_remoto": id_remoto, "motivo": motivo})
    plano = {"catalogo": catalogo.origem, "aptos": aptos, "pendentes": pendentes,
             "bytes": sum(item["bytes"] for item in aptos)}
    fluxo.salvar(plano_path(raiz), plano)
    print(f"Prévia: {len(aptos)} PDFs com backup idêntico e {len(pendentes)} mantidos.", flush=True)
    return plano


def executar(raiz, revisao, local, lixeira=None):
    arquivo_plano = plano_path(raiz)
    bruto = arquivo_plano.read_bytes()
    if hashlib.sha256(bruto).hexdigest() != via.digest(revisao):
        raise ValueError("Gere uma nova prévia da limpeza.")
    plano = json.loads(bruto)
    catalogo = CatalogoBackup(raiz, plano["catalogo"])
    ids = cadastrados(raiz)
    historico_path = fluxo.pasta_controle(raiz) / ("limpeza-" + revisao + ".json")
    historico = fluxo.ler(historico_path, {"movimentos": {}})
    movimentos = historico["movimentos"]
    lixeira = lixeira or Path.home() / ".Trash"
    for item in plano["aptos"]:
        rel = item["arquivo"]
        anterior = movimentos.get(rel, {})
        if anterior.get("estado") == "movido":
            continue
        try:
            pdf = fonte_local(raiz, rel)
            if not pdf.exists() and anterior.get("destino"):
                destino = lixeira / Path(anterior["destino"]).name
                if destino.is_file() and hash_arquivo(destino) == item["sha256"]:
                    movimentos[rel] = {**anterior, "estado": "movido"}
                    fluxo.salvar(historico_path, historico)
                    continue
            if (item["id_remoto"] not in ids or hash_arquivo(pdf) != item["sha256"]
                    or catalogo.sha256(item["copia"]) != item["sha256"]):
                raise ValueError("A prova de cadastro ou de backup mudou após a prévia.")
        except (ValueError, OSError) as exc:
            movimentos[rel] = {"estado": "mantido", "motivo": str(exc)}
            fluxo.salvar(historico_path, historico)
            continue
        lixeira.mkdir(parents=True, exist_ok=True)
        destino = local._destino_lixeira(lixeira, pdf, item["id_remoto"])
        movimentos[rel] = {**item, "estado": "movendo", "destino": destino.name}
        fluxo.salvar(historico_path, historico)
        shutil.move(str(pdf), str(destino))
        movimentos[rel]["estado"] = "movido"
        fluxo.salvar(historico_path, historico)
        print(f"Movido para a Lixeira · {pdf.name}", flush=True)
    print(f"{sum(i['estado'] == 'movido' for i in movimentos.values())} PDFs liberados.", flush=True)


def status(raiz):
    caminho = plano_path(raiz)
    try:
        bruto = caminho.read_bytes()
    except FileNotFoundError:
        return {}
    plano = json.loads(bruto)
    sha = hashlib.sha256(bruto).hexdigest()
    historico = fluxo.ler(fluxo.pasta_controle(raiz) / ("limpeza-" + sha + ".json"), {})
    movidos = sum(i["estado"] == "movido" for i in historico.get("movimentos", {}).values())
    return {"sha": sha, "aptos": len(plano["aptos"]), "pendentes": len(plano["pendentes"]),
            "bytes": plano["bytes"], "movidos": movidos, "catalogo": plano["catalogo"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("acao", choices=("simular", "executar"))
    parser.add_argument("--raiz", type=Path, required=True)
    parser.add_argument("--catalogo")
    parser.add_argument("--sha")
    args = parser.parse_args()
    try:
        raiz = args.raiz.resolve()
        local = via.carregar_motor("biblioteca_via_limpeza", "biblioteca-local.py")
        with local.trava_execucao(raiz, "Limpeza com backup conferido"):
            if args.acao == "simular":
                simular(raiz, CatalogoBackup(raiz, args.catalogo), local)
            else:
                executar(raiz, args.sha, local)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"Limpeza interrompida: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
