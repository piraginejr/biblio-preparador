#!/usr/bin/env python3
"""Cópias privadas do ambiente Biblio, com inventário e configurações sem segredos."""
import argparse
import configparser
import csv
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
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
BACKUPS = ROOT / "backups"
CAMADAS = ("python", "poppler", "cli", "agy", "libreoffice", "configuracoes")
OPERACIONAL = "operacional"
ESTADO_OPERACIONAL = "ambiente/operacional-automatico.json"
MODELO_LATINO = "lib/python3.12/site-packages/rapidocr/models/latin_PP-OCRv5_rec_mobile.onnx"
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


def inventariar(pasta, ignorar=None):
    """Links relativos internos são preservados; nunca seguir links externos."""
    resultado = {}
    for base, dirs, files in os.walk(pasta, followlinks=False):
        base = Path(base)
        for nome in sorted(dirs + files):
            p = base / nome
            rel = p.relative_to(pasta).as_posix()
            if (nome == "__pycache__" or nome.endswith(".pyc") or nome == ".DS_Store"
                    or (ignorar is not None and ignorar(rel))):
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


def ignorar_operacional(rel):
    return (rel == "var/cache" or rel.startswith("var/cache/")
            or rel in {"conda-meta/history", "conda-meta/state"})


def inventariar_operacional(pasta):
    """Software conda/pip instalado e modelo OCR declarado; nunca dados livres."""
    pasta = pasta.resolve(strict=True)
    meta = pasta / "conda-meta"
    if meta.is_symlink() or not meta.is_dir():
        raise ValueError("runtime operacional sem metadados conda")
    donos = set()
    registros = sorted(meta.glob("*.json"))
    if not registros:
        raise ValueError("runtime operacional sem registros de pacotes")
    for reg in registros:
        if reg.is_symlink():
            raise ValueError("registro conda é link")
        d = json.loads(reg.read_bytes())
        url = urlsplit(d.get("url", ""))
        # Somente o canal público que foi efetivamente inventariado.
        if (url.scheme != "https" or url.netloc != "conda.anaconda.org"
                or not url.path.startswith("/conda-forge/")
                or url.query or url.fragment or "/t/" in url.path
                or d.get("channel") != "conda-forge"):
            raise ValueError("origem conda desconhecida; conferir sem copiar credenciais")
        # Não exportar metadados de autenticação inesperados. O histórico de
        # comandos e variáveis de ambiente está excluído separadamente.
        if any(k in d for k in ("token", "password", "credentials", "auth", "env_vars")):
            raise ValueError("registro conda contém configuração não autorizada")
        for rel in d.get("files", []):
            relpath = Path(rel)
            if relpath.is_absolute() or ".." in relpath.parts:
                raise ValueError("caminho de pacote conda inválido")
            donos.add(relpath.as_posix())
        donos.add(reg.relative_to(pasta).as_posix())
    for site in (pasta / "lib").glob("python*/site-packages"):
        if site.is_symlink() or not site.resolve().is_relative_to(pasta):
            raise ValueError("site-packages fora do runtime")
        for reg in site.glob("*.dist-info/RECORD"):
            if reg.is_symlink() or not reg.resolve().is_relative_to(pasta):
                raise ValueError("RECORD fora do runtime")
            with reg.open(newline="", encoding="utf-8") as f:
                for row in csv.reader(f):
                    if not row:
                        continue
                    p = Path(os.path.abspath(site / row[0]))
                    # Alguns registros conda têm caminhos de build externos.
                    # Eles não constituem autorização para copiar esses arquivos.
                    if p.is_relative_to(pasta):
                        donos.add(p.relative_to(pasta).as_posix())
        for reg in site.glob("*.dist-info/direct_url.json"):
            if reg.is_symlink() or not reg.resolve().is_relative_to(pasta):
                raise ValueError("proveniência pip fora do runtime")
            d = json.loads(reg.read_bytes())
            url = urlsplit(d.get("url", ""))
            if (url.scheme != "file" or url.netloc or url.query or url.fragment):
                raise ValueError("proveniência pip não local; revisar sem copiar segredos")
    info = inventariar(pasta, ignorar_operacional)
    for rel, item in info.items():
        if (item["tipo"] != "diretorio" and rel not in donos
                and rel != MODELO_LATINO):
            raise ValueError(f"arquivo operacional sem origem de pacote autorizada: {rel}")
    return info


def capturar_operacional(pasta, backups=BACKUPS):
    """Snapshot separado do ambiente de testes; não mexe no runtime ativo."""
    if pasta.is_symlink():
        raise ValueError("raiz operacional é link")
    pasta = pasta.resolve(strict=True)
    backups.mkdir(parents=True, exist_ok=True)
    with (backups / ".operacional.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        info = inventariar_operacional(pasta)
        h = hashlib.sha256(canonical(info)).hexdigest()
        alvo = backups / f"backup-ambiente-{OPERACIONAL}-{h}.tar.gz"
        marca = alvo.with_name(alvo.name + ".sha256")
        if alvo.exists() or marca.exists():
            if (alvo.is_symlink() or marca.is_symlink() or not alvo.is_file()
                    or not marca.is_file()
                    or marca.read_text().strip() != f"{sha(alvo)}  {alvo.name}"):
                raise ValueError("snapshot operacional existente/divergente; preservar")
            return alvo
        fd, tmp = tempfile.mkstemp(dir=backups, prefix=".operacional-")
        os.close(fd)
        try:
            with tarfile.open(tmp, "w:gz", compresslevel=1, dereference=False) as t:
                for rel in sorted(info):
                    # Materializar hardlinks como arquivos normais: o conda
                    # reutiliza inodes, inclusive de caches fora do ambiente.
                    t.inodes.clear()
                    t.add(pasta / rel, arcname=f"{OPERACIONAL}/{rel}", recursive=False)
                import io
                dados = canonical(info)
                membro = tarfile.TarInfo("MANIFESTO.json")
                membro.size = len(dados)
                t.addfile(membro, io.BytesIO(dados))
            if inventariar_operacional(pasta) != info:
                raise ValueError("runtime mudou durante captura; repetir sem interromper o app")
            digest = sha(Path(tmp))
            os.link(tmp, alvo)
            with marca.open("x", encoding="utf-8") as f:
                f.write(f"{digest}  {alvo.name}\n")
            marca.chmod(0o600)
            return alvo
        finally:
            Path(tmp).unlink(missing_ok=True)


def sinal_operacional(pasta):
    """Detecta mudança de arquivos sem reler todos os binários a cada 5 min."""
    if pasta.is_symlink() or not pasta.is_dir():
        raise ValueError("runtime operacional inacessível ou link")
    h = hashlib.sha256()
    for base, dirs, files in os.walk(pasta, followlinks=False):
        base = Path(base)
        for nome in sorted(dirs + files):
            p = base / nome
            rel = p.relative_to(pasta).as_posix()
            if (nome in {"__pycache__", ".DS_Store"} or nome.endswith(".pyc")
                    or ignorar_operacional(rel)):
                if nome in dirs:
                    dirs.remove(nome)
                continue
            st = p.lstat()
            dados = [rel, st.st_mode]
            if not stat.S_ISDIR(st.st_mode):
                dados.extend([st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino])
            if stat.S_ISLNK(st.st_mode):
                dados.append(os.readlink(p))
            h.update(canonical(dados))
        dirs.sort()
    return h.hexdigest()


def operacional_automatico(backups=BACKUPS, home=None, ativar=False):
    """Opt-in por estado privado; nova captura somente se o runtime mudar."""
    estado = backups / ESTADO_OPERACIONAL
    if estado.is_symlink():
        raise ValueError("estado operacional é link")
    if not estado.is_file() and not ativar:
        return None
    runtime = (home or Path.home()) / "Applications/.biblio-ocr"
    antes = sinal_operacional(runtime)
    anterior = json.loads(estado.read_bytes()) if estado.is_file() else {}
    if not isinstance(anterior, dict):
        raise ValueError("estado de captura operacional inválido")
    if anterior and anterior.get("origem") != str(runtime):
        raise ValueError("origem de captura mudou; conferir antes de habilitar")
    nome = anterior.get("arquivo", "")
    if (anterior.get("sinal") == antes
            and re.fullmatch(r"backup-ambiente-operacional-[0-9a-f]{64}\.tar\.gz", nome)):
        arq = backups / nome
        marca = arq.with_name(arq.name + ".sha256")
        if arq.is_file() and marca.is_file() and not arq.is_symlink() and not marca.is_symlink():
            # A sincronização existente recalcula e confere o SHA de cada cópia.
            return arq
    arq = capturar_operacional(runtime, backups)
    if sinal_operacional(runtime) != antes:
        raise ValueError("runtime mudou durante a captura; tentar novamente")
    estado.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    gravar_json(estado, {"formato": 1, "origem": str(runtime), "sinal": antes, "arquivo": arq.name})
    return arq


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


def restaurar(arquivo, destino, *, limite_bytes=8 * 1024**3, limite_membros=150_000):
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
            membros = []
            total = 0
            for membro in t:
                total += membro.size
                if len(membros) >= limite_membros or total > limite_bytes:
                    raise ValueError("camada excede limites de extração")
                membros.append(membro)
            if total > shutil.disk_usage(temp).free:
                raise ValueError("espaço insuficiente para restaurar camada")
            if len({m.name for m in membros}) != len(membros):
                raise ValueError("nomes duplicados")
            manifesto = json.load(t.extractfile("MANIFESTO.json"))
            camadas = {Path(m.name).parts[0] for m in membros if m.name != "MANIFESTO.json"}
            if len(camadas) != 1 or not camadas <= {*CAMADAS, OPERACIONAL}:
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
    p = sub.add_parser("capturar-operacional")
    p.add_argument("runtime", type=Path)
    sub.add_parser("ativar-operacional")
    args = ap.parse_args()
    if args.acao == "recuperar":
        print(recuperar(BACKUPS, args.site, args.poppler, args.cli, args.agy, args.libreoffice))
    elif args.acao == "snapshot":
        for p in snapshot():
            print(p)
    elif args.acao == "restaurar":
        restaurar(args.arquivo, args.destino)
    elif args.acao == "capturar-operacional":
        print(capturar_operacional(args.runtime))
    elif args.acao == "ativar-operacional":
        print(operacional_automatico(ativar=True))
    else:
        restaurar_conjunto(args.indice, args.destino)


if __name__ == "__main__":
    main()
