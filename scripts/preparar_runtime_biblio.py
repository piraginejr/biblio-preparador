#!/usr/bin/env python3
"""Conferência local de camadas recuperadas, sem chave ou canal operacional."""
import argparse
import json
from pathlib import Path

import ambiente_biblio as ambiente
import runtime_gerenciado as runtime


def especificar(arquivos):
    camadas = {}
    for arquivo in arquivos:
        nome = arquivo.name.split("-")[2]
        if nome in camadas:
            raise ValueError("camada repetida: " + nome)
        if not arquivo.is_file() or arquivo.is_symlink():
            raise ValueError("camada indisponível: " + nome)
        marca = arquivo.with_name(arquivo.name + ".sha256")
        hash_sha, filename = marca.read_text().strip().split(maxsplit=1)
        if filename != arquivo.name:
            raise ValueError("marca não corresponde à camada: " + nome)
        camadas[nome] = {"arquivo": arquivo.name, "bytes": arquivo.stat().st_size, "sha256": hash_sha}
    spec = {"formato": 1, "plataforma": runtime.plataforma(), "camadas": camadas}
    runtime.validar(spec)
    return spec


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--piloto", type=Path, required=True)
    parser.add_argument("arquivos", nargs="+", type=Path)
    args = parser.parse_args()
    if len({f.parent.resolve() for f in args.arquivos}) != 1:
        parser.error("as camadas precisam estar em uma mesma pasta")
    spec = especificar(args.arquivos)
    resultado = runtime.instalar(spec, args.arquivos[0].parent, args.piloto)
    print(json.dumps({"estado": "provas_locais_passaram", "pasta": str(resultado),
                      **runtime.inventariar(spec, args.piloto)}, ensure_ascii=False))
