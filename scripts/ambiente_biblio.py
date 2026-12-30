#!/usr/bin/env python3
"""Cópias privadas do ambiente Biblio, com inventário e configurações sem segredos."""
import argparse
import configparser
import fcntl
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BACKUPS = ROOT / "backups"
CAMADAS = ("python", "poppler", "cli", "agy", "libreoffice", "configuracoes")
HEX = re.compile(r"[0-9a-f]{64}")


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def gravar_json(path, value):
    data = canonical(value)
    if path.is_symlink():
        raise ValueError("link inesperado no inventário")
    if path.is_file() and path.read_bytes() == data:
        return
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".inventario-")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def raiz_runtime(backups=BACKUPS):
    return backups / "ambiente" / "runtime"


def inventariar(pasta):
    """Links relativos internos são preservados; nunca seguir links externos."""
    resultado = {}
    for base, dirs, files in os.walk(pasta, followlinks=False):
        base = Path(base)
        for nome in sorted(dirs + files):
            p = base / nome
            rel = p.relative_to(pasta).as_posix()
            if nome == "__pycache__" or nome.endswith(".pyc"):
                if nome in dirs:
                    dirs.remove(nome)
                continue
            modo = stat.S_IMODE(p.lstat().st_mode)
            if p.is_symlink():
                alvo = os.readlink(p)
                if Path(alvo).is_absolute() or not (p.parent / alvo).resolve().is_relative_to(pasta.resolve()):
                    raise ValueError(f"link externo não autorizado: {rel}")
                resultado[rel] = {"tipo": "link", "alvo": alvo}
            elif p.is_file():
                resultado[rel] = {"tipo": "arquivo", "sha256": sha(p), "modo": modo & 0o777}
            elif p.is_dir():
                resultado[rel] = {"tipo": "diretorio", "modo": modo & 0o777}
            else:
                raise ValueError(f"arquivo especial inesperado: {rel}")
    return resultado


def copiar_arvore(origem, destino):
    if not origem.is_dir():
        raise FileNotFoundError(str(origem))
    shutil.copytree(origem, destino, symlinks=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    inventariar(destino)


def recuperar(backups, site, poppler, cli, agy=None, libreoffice=None):
    """Captura somente as distribuições e executáveis explicitamente selecionados."""
    base = backups / "ambiente"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    destino = raiz_runtime(backups)
    if destino.exists() or destino.is_symlink():
        raise FileExistsError("runtime já existe; preservar e reconciliar antes de nova cópia")
    temp = Path(tempfile.mkdtemp(dir=base, prefix=".recuperando-"))
    try:
        for camada in ("python", "poppler", "cli", "configuracoes"):
            (temp / camada).mkdir(mode=0o700)
        copiar_arvore(site, temp / "python" / "site-packages")
        pacotes = sorted({(d.metadata["Name"], d.version)
                          for d in importlib.metadata.distributions(path=[str(site)])})
        gravar_json(temp / "python" / "origem.json", {
            "site_packages": str(site), "python": "3.9.6", "arquitetura": "arm64",
            "distribuicoes": dict(pacotes),
            "observacao": "Camada portátil para CPython 3.9 arm64; não é venv nem inclui o Python do macOS."
        })
        copiar_arvore(poppler, temp / "poppler" / "distribuicao")
        gravar_json(temp / "poppler" / "origem.json", {
            "caminho": str(poppler), "versao": "26.11.0", "arquitetura": "arm64"})
        for nome in ("rclone", "book_cover_render", "book_pdf_extract",
                     "book_cover_render.swift", "book_pdf_extract.swift"):
            p = cli / nome
            if p.is_file() and not p.is_symlink():
                shutil.copy2(p, temp / "cli" / nome)
        gravar_json(temp / "cli" / "origem.json", {"caminho": str(cli), "rclone": "1.76.1"})
        if agy and agy.is_file():
            (temp / "agy").mkdir()
            shutil.copy2(agy, temp / "agy" / "agy")
            gravar_json(temp / "agy" / "origem.json", {
                "caminho": str(agy), "estado": "binário encontrado; autenticação não incluída"})
        if libreoffice and libreoffice.is_dir():
            (temp / "libreoffice").mkdir()
            copiar_arvore(libreoffice, temp / "libreoffice" / "distribuicao")
            gravar_json(temp / "libreoffice" / "origem.json", {
                "caminho": str(libreoffice), "estado": "distribuição encontrada; conversão ainda não homologada"})
        # Toda a árvore é nova; não substituir ambiente anterior.
        os.rename(temp, destino)
    finally:
        if temp.exists():
            # Só a área temporária que esta função acaba de criar.
            shutil.rmtree(temp)
    return destino


def inventario_config(home, runtime):
    """Somente campos previamente permitidos. Tokens, senhas e chaves nunca entram."""
    rclone = home / ".config/rclone/rclone.conf"
    claude = home / ".config/biblio-claude/config.json"
    agente = home / "Library/LaunchAgents/br.org.pibcuritiba.revista.backup.plist"
    reg = {"rclone": {"caminho": str(rclone), "presente": rclone.is_file()},
           "preferencias_ia": {"caminho": str(claude), "presente": claude.is_file()},
           "launchagent": {"caminho": str(agente), "presente": agente.is_file()},
           "credenciais": "Não copiadas; recuperar por Keychain/login ou backup separado criptografado.",
           "python_sistema": "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/bin/python3.9",
           "python_codex": str(home / ".cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"),
           "venv_ner": {"caminho": str(home / ".biblio-venv"), "presente": (home / ".biblio-venv/bin/python").is_file()}}
    if rclone.is_file() and not rclone.is_symlink():
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(rclone, encoding="utf-8")
            permitidos = ("type", "scope", "drive_type", "shell_type", "port")
            # Somente valores enumerados ou numéricos; campos livres e credenciais ficam omitidos.
            remotos = []
            for sec in cp.sections():
                op = cp[sec]
                valores = {k: op[k] for k in permitidos if k in op and
                           re.fullmatch(r"[A-Za-z0-9._-]{1,40}", op[k])}
                remotos.append({"nome": sec, "configuracao_nao_secreta": valores,
                                "campos_omitidos": sorted(k for k in op if k not in valores)})
            reg["rclone"]["remotos"] = remotos
        except (OSError, ValueError, configparser.Error):
            reg["rclone"]["estado"] = "configuração ilegível ou criptografada; preservada na origem"
    if claude.is_file() and not claude.is_symlink():
        try:
            d = json.loads(claude.read_bytes())
            reg["preferencias_ia"]["configuracao_nao_secreta"] = {
                k: d[k] for k in ("ativo", "modelo", "consentimento_paginas_nuvem_em")
                if k in d and (k == "ativo" and type(d[k]) is bool
                    or k == "modelo" and isinstance(d[k], str) and re.fullmatch(r"[A-Za-z0-9._ -]{1,80}", d[k])
                    or k == "consentimento_paginas_nuvem_em" and type(d[k]) in (int, float))}
        except (OSError, ValueError, TypeError):
            reg["preferencias_ia"]["estado"] = "configuração ilegível"
    if agente.is_file() and not agente.is_symlink():
        try:
            d = plistlib.loads(agente.read_bytes())
            reg["launchagent"]["configuracao_nao_secreta"] = {
                k: d[k] for k in ("Label", "StartInterval", "RunAtLoad", "ProcessType")
                if k in d and isinstance(d[k], (str, int, bool))}
        except (OSError, ValueError):
            reg["launchagent"]["estado"] = "configuração ilegível"
    caminhos = {
        "pdfinfo": runtime / "poppler/distribuicao/bin/pdfinfo",
        "pdftotext": runtime / "poppler/distribuicao/bin/pdftotext",
        "pdftoppm": runtime / "poppler/distribuicao/bin/pdftoppm",
        "rclone": runtime / "cli/rclone", "agy": runtime / "agy/agy",
        "soffice": runtime / "libreoffice/distribuicao/libreoffice/LibreOfficeDev.app/Contents/MacOS/soffice",
        "book_pdf_extract": runtime / "cli/book_pdf_extract",
        "book_cover_render": runtime / "cli/book_cover_render",
        "vision-ocr": home / "Library/Application Support/Biblio Preparador/revista/99-FERRAMENTAS/vision-ocr",
    }
    reg["ferramentas"] = {}
    for nome, caminho in caminhos.items():
        reg["ferramentas"][nome] = {"caminho": str(caminho), "presente": caminho.is_file()}
    for nome in ("tesseract", "ocrmypdf", "zbarimg", "qpdf", "gs", "ebook-convert"):
        caminho = shutil.which(nome, path=os.pathsep.join(
            (str(home / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin")))
        reg["ferramentas"][nome] = {"caminho": caminho, "presente": bool(caminho)}
    return reg


def snapshot(backups=BACKUPS, home=None):
    """Um arquivo imutável por camada e hash; só mudanças geram novo backup."""
    runtime = raiz_runtime(backups)
    if not runtime.is_dir():
        return []
    home = home or Path.home()
    resultados = []
    with (runtime.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config = runtime / "configuracoes"
        if config.is_symlink():
            raise ValueError("caminho de configuração inválido")
        config.mkdir(exist_ok=True, mode=0o700)
        gravar_json(config / "inventario.json", inventario_config(home, runtime))
        for camada in CAMADAS:
            pasta = runtime / camada
            if not pasta.is_dir() or pasta.is_symlink():
                continue
            if camada == "configuracoes":
                # Índice imutável do conjunto exato para instalação/restauração,
                # sem escolher arquivos de camadas por datas aproximadas.
                indice = []
                for anterior in resultados:
                    partes = anterior.with_name(anterior.name + ".sha256").read_text().strip().split(maxsplit=1)
                    if len(partes) != 2 or not HEX.fullmatch(partes[0]) or partes[1] != anterior.name:
                        raise ValueError("marca de camada inválida")
                    indice.append({"arquivo": anterior.name, "sha256": partes[0]})
                gravar_json(config / "camadas.json", {"formato": 1, "camadas": indice})
            info = inventariar(pasta)
            h = hashlib.sha256(canonical(info)).hexdigest()
            alvo = backups / f"backup-ambiente-{camada}-{h}.tar.gz"
            marca = alvo.with_name(alvo.name + ".sha256")
            if alvo.exists() or marca.exists():
                if not alvo.is_file() or not marca.is_file():
                    raise ValueError(f"arquivo ou marca incompleta: {alvo.name}")
                # O sincronizador confere o SHA-256 de cada cópia.
                resultados.append(alvo)
                continue
            fd, tmp = tempfile.mkstemp(dir=backups, prefix=".ambiente-")
            os.close(fd)
            try:
                with tarfile.open(tmp, "w:gz", compresslevel=1) as t:
                    # Não usar add recursivo: apenas membros previamente inventariados.
                    for rel in sorted(info):
                        t.add(pasta / rel, arcname=f"{camada}/{rel}", recursive=False)
                    import io
                    dados = canonical(info)
                    membro = tarfile.TarInfo("MANIFESTO.json")
                    membro.size = len(dados)
                    t.addfile(membro, io.BytesIO(dados))
                if inventariar(pasta) != info:
                    raise ValueError("camada mudou durante a criação do backup; repetir")
                digest = sha(Path(tmp))
                os.link(tmp, alvo)  # nunca substituir um arquivo existente
                with marca.open("x", encoding="utf-8") as f:
                    f.write(f"{digest}  {alvo.name}\n")
                resultados.append(alvo)
            finally:
                Path(tmp).unlink(missing_ok=True)
    return resultados


def restaurar(arquivo, destino):
    """Restaura somente arquivo conhecido e verificado para pasta nova."""
    marca = arquivo.with_name(arquivo.name + ".sha256")
    partes = marca.read_text(encoding="utf-8").strip().split(maxsplit=1)
    if len(partes) != 2 or not HEX.fullmatch(partes[0]) or partes[1] != arquivo.name or sha(arquivo) != partes[0]:
        raise ValueError("arquivo de ambiente sem marca SHA-256 válida")
    if destino.exists() or destino.is_symlink():
        raise FileExistsError("destino já existe; não sobrescrever")
    destino.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(dir=destino.parent, prefix=".restaurando-"))
    try:
        with tarfile.open(arquivo, "r:gz") as t:
            membros = t.getmembers()
            if len({m.name for m in membros}) != len(membros):
                raise ValueError("nomes duplicados")
            manifesto = json.load(t.extractfile("MANIFESTO.json"))
            camadas = {Path(m.name).parts[0] for m in membros if m.name != "MANIFESTO.json"}
            if len(camadas) != 1 or not camadas <= set(CAMADAS):
                raise ValueError("camada desconhecida")
            camada = next(iter(camadas))
            raiz = temp / camada
            raiz.mkdir()
            links = []
            nomes = set()
            for m in membros:
                if m.name == "MANIFESTO.json":
                    continue
                partes = Path(m.name).parts
                if len(partes) < 2 or partes[0] != camada or ".." in partes or Path(m.name).is_absolute():
                    raise ValueError("caminho inseguro")
                rel = Path(*partes[1:]).as_posix()
                if rel not in manifesto:
                    raise ValueError("membro não declarado")
                nomes.add(rel)
                p = raiz / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                if m.issym():
                    alvo = Path(m.linkname)
                    if alvo.is_absolute() or not (p.parent / alvo).resolve().is_relative_to(raiz.resolve()):
                        raise ValueError("link externo")
                    links.append((p, m.linkname))
                elif m.isdir():
                    p.mkdir(exist_ok=True)
                    p.chmod(m.mode & 0o777)
                elif m.isfile():
                    with p.open("xb") as out, t.extractfile(m) as src:
                        shutil.copyfileobj(src, out)
                    p.chmod(m.mode & 0o777)
                else:
                    raise ValueError("tipo de membro não autorizado")
            if nomes != set(manifesto):
                raise ValueError("manifesto incompleto")
            for p, alvo in links:
                p.symlink_to(alvo)
            if inventariar(raiz) != manifesto:
                raise ValueError("restauração diverge do manifesto")
            os.rename(raiz, destino)
    finally:
        shutil.rmtree(temp)


def restaurar_conjunto(indice, destino):
    """Restaura um conjunto coerente, em pasta nova, sem alterar o app existente."""
    if destino.exists() or destino.is_symlink():
        raise FileExistsError("ambiente de destino existente; não sobrescrever")
    destino.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(dir=destino.parent, prefix=".conjunto-"))
    try:
        restaurar(indice, temp / "configuracoes")
        dados = json.loads((temp / "configuracoes/camadas.json").read_bytes())
        if dados.get("formato") != 1 or not isinstance(dados.get("camadas"), list):
            raise ValueError("índice inválido")
        vistos = set()
        for item in dados["camadas"]:
            nome = item["arquivo"]
            match = re.fullmatch(r"backup-ambiente-([a-z]+)-([0-9a-f]{64})\.tar\.gz", nome)
            if not match or match[1] not in CAMADAS[:-1] or match[1] in vistos:
                raise ValueError("camada inválida ou repetida")
            arq = indice.parent / nome
            if sha(arq) != item["sha256"]:
                raise ValueError("camada diverge do índice")
            restaurar(arq, temp / match[1])
            vistos.add(match[1])
        if not {"python", "poppler", "cli"} <= vistos:
            raise ValueError("conjunto sem camadas essenciais")
        os.rename(temp, destino)
    finally:
        if temp.exists():
            shutil.rmtree(temp)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="acao", required=True)
    p = sub.add_parser("recuperar")
    p.add_argument("--site", type=Path, required=True)
    p.add_argument("--poppler", type=Path, required=True)
    p.add_argument("--cli", type=Path, required=True)
    p.add_argument("--agy", type=Path)
    p.add_argument("--libreoffice", type=Path)
    sub.add_parser("snapshot")
    p = sub.add_parser("restaurar")
    p.add_argument("arquivo", type=Path)
    p.add_argument("destino", type=Path)
    p = sub.add_parser("restaurar-conjunto")
    p.add_argument("indice", type=Path)
    p.add_argument("destino", type=Path)
    args = ap.parse_args()
    if args.acao == "recuperar":
        print(recuperar(BACKUPS, args.site, args.poppler, args.cli, args.agy, args.libreoffice))
    elif args.acao == "snapshot":
        for p in snapshot():
            print(p)
    elif args.acao == "restaurar":
        restaurar(args.arquivo, args.destino)
    else:
        restaurar_conjunto(args.indice, args.destino)


if __name__ == "__main__":
    main()
