#!/usr/bin/env python3
"""Backups de entrega imutáveis: valida, copia e reconcilia sem sobrescrever."""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKUPS = ROOT / "backups"
DROPBOX = Path.home() / "Library/CloudStorage/Dropbox/arquivos temporários/revista"
KINGSTON_VOLUME = Path("/Volumes/kingston projetos")
KINGSTON = KINGSTON_VOLUME / "projetos/revista"
HEX64 = re.compile(r"[0-9a-f]{64}")
HEX40 = re.compile(r"[0-9a-f]{40}")


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def marca(archive):
    return archive.with_name(archive.name + ".sha256")


def ler_marca(archive):
    parts = marca(archive).read_text(encoding="utf-8").strip().split(maxsplit=1)
    if len(parts) != 2 or not HEX64.fullmatch(parts[0]) or parts[1] != archive.name:
        raise ValueError("marca SHA-256 inválida")
    return parts[0]


def copiar_verificado(src, dest, esperado):
    """Cria nova cópia; um destino divergente fica intocado."""
    if src.is_symlink() or dest.is_symlink():
        raise ValueError("link simbólico inesperado")
    if digest(src) != esperado:
        raise ValueError("origem divergente")
    if dest.exists():
        if dest.is_file() and digest(dest) == esperado:
            return "já verificado"
        raise FileExistsError("destino existente com conteúdo diferente; preservado")
    if not dest.parent.is_dir():
        raise FileNotFoundError("pasta de destino ausente")

    # O_EXCL impede que uma corrida ou outro operador cause sobrescrita.
    # Nunca copiar sobre um caminho que já exista; conferir o arquivo recém-criado.
    criada = False
    try:
        with dest.open("xb") as out, src.open("rb") as source:
            criada = True
            shutil.copyfileobj(source, out, 1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        if digest(dest) != esperado:
            raise IOError("hash da cópia divergente")
    except Exception:
        if criada:
            dest.unlink(missing_ok=True)
        raise
    return "copiado e verificado"


def sincronizar_arquivo(archive, destino, volume=None):
    if volume is not None and (not volume.is_dir() or not os.path.ismount(volume)):
        return {"estado": "pendente", "motivo": "volume não montado"}
    if not destino.is_dir():
        return {"estado": "pendente", "motivo": "pasta de destino ausente"}
    try:
        sha = ler_marca(archive)
        resultado = copiar_verificado(archive, destino / archive.name, sha)
        copiar_verificado(marca(archive), destino / marca(archive).name, digest(marca(archive)))
        return {"estado": "verificado", "sha256": sha, "resultado": resultado}
    except (OSError, ValueError) as exc:
        return {"estado": "pendente", "motivo": str(exc)}


def sincronizar(backups=BACKUPS, dropbox=DROPBOX, kingston=KINGSTON, volume=KINGSTON_VOLUME):
    """Retentativa idempotente; só considera ZIPs com marca pronta."""
    backups.mkdir(parents=True, exist_ok=True)
    recibos = backups / "recibos"
    recibos.mkdir(exist_ok=True)
    tudo = True
    for archive in sorted(backups.glob("backup-motor-*.zip")):
        if not marca(archive).is_file():
            continue
        r = {
            "arquivo": archive.name,
            "dropbox_pasta_local": sincronizar_arquivo(archive, dropbox),
            "kingston": sincronizar_arquivo(archive, kingston, volume),
        }
        r["dropbox_pasta_local"]["nuvem"] = "conferir sincronização/recibo do Dropbox separadamente"
        tudo &= all(r[d]["estado"] == "verificado" for d in ("dropbox_pasta_local", "kingston"))
        target = recibos / (archive.name + ".json")
        # Substituir somente o recibo próprio, jamais o backup.
        fd, tmp = tempfile.mkstemp(dir=recibos, prefix=".recibo-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump({**r, "conferido_em": datetime.now().astimezone().isoformat()}, out, ensure_ascii=False, indent=2)
                out.write("\n")
            os.replace(tmp, target)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        print(json.dumps(r, ensure_ascii=False))
    return tudo


def carregar_verificador(root):
    spec = importlib.util.spec_from_file_location("verificar_motor", root / "packaging/macos/verificar_motor.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def preparar(root, nome, mac, legado, main):
    """Gera entrega técnica do pacote validado, sem copiar acervo/memórias locais."""
    if not re.fullmatch(r"backup-motor-[A-Za-z0-9._-]+\.zip", nome):
        raise ValueError("nome de backup inválido")
    if not all(HEX40.fullmatch(x) for x in (mac, legado, main)):
        raise ValueError("informar os três hashes remotos previamente conferidos")
    source = root / "99-FERRAMENTAS"
    app = root / "dist/Biblio Preparador.app"
    base = app / "Contents/Resources/pacote-base"
    engine = base / "99-FERRAMENTAS"
    v = carregar_verificador(root)
    if v.inventario(source) != v.inventario(engine) or not v.manifesto_valido(engine):
        raise ValueError("fontes e pacote não correspondem; não gerar entrega")
    if any(p.is_file() or p.is_symlink() for p in (base / "livros").rglob("*")):
        raise ValueError("pacote contém dados na estrutura livros; não arquivar")
    manifest = json.loads((engine / "versao-motor.json").read_text(encoding="utf-8"))
    outdir = root / "backups"
    outdir.mkdir(exist_ok=True)
    archive = outdir / nome
    if archive.exists() or marca(archive).exists():
        raise FileExistsError("backup existente; escolha novo nome, sem sobrescrever")
    selected = {}

    def incluir(path, arc):
        if path.is_symlink():
            raise ValueError(f"link inesperado em {arc}")
        if path.is_file():
            if "__pycache__" in path.parts or path.name == ".DS_Store":
                return
            if path.suffix in {".key", ".pdf", ".pyc"} or path.name.startswith(".env"):
                raise ValueError(f"arquivo não autorizado no pacote: {arc}")
            if path.suffix == ".pem" and path.name != "SectigoPublicServerAuthenticationCADVR36.pem":
                raise ValueError(f"certificado não previsto: {arc}")
            selected[str(arc)] = path

    # O pacote-base contém as memórias versionáveis, não as aprendidas no acervo.
    for p in engine.rglob("*"):
        incluir(p, Path("99-FERRAMENTAS") / p.relative_to(engine))
    for p in app.rglob("*"):
        incluir(p, p.relative_to(root))
    for folder in ("packaging", "scripts"):
        for p in (root / folder).rglob("*"):
            incluir(p, p.relative_to(root))
    for p in (root / "docs").glob("*.md"):
        if p.name != "REVISTA_CONTEXTO_E_CONTINUIDADE.md":
            incluir(p, p.relative_to(root))
    for f in ("AGENTS.md", ".gitignore", "README.md", "versao-motor.json"):
        if (root / f).is_file():
            incluir(root / f, Path(f))
    RECEIPT = {
        "tipo": "backup técnico sem acervo nem conversas privadas",
        "versao_motor": manifest["versao"], "arquivos_manifesto": len(manifest["arquivos"]),
        "refs_confirmadas_informadas": {"codex/app-mac-biblio": mac, "desenvolvimento-biblio": legado, "main": main},
        "gerado_em": datetime.now().astimezone().isoformat(),
    }
    # ZIP exclusivo; a marca SHA-256 só aparece quando o arquivo foi conferido.
    try:
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for arc, p in sorted(selected.items()):
                z.write(p, arc)
            # Preservar a estrutura vazia que o app espera, sem dados do usuário.
            for p in app.rglob("*"):
                if p.is_dir() and not any(p.iterdir()):
                    z.write(p, p.relative_to(root))
            z.writestr("RECIBO-TECNICO.json", json.dumps(RECEIPT, ensure_ascii=False, indent=2) + "\n")
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None:
                raise ValueError("ZIP com membro inválido")
        sha = digest(archive)
        with marca(archive).open("x", encoding="utf-8") as out:
            out.write(f"{sha}  {archive.name}\n")
    except Exception:
        # Sem marcador pronto, a sincronização automática não copiará o ZIP incompleto.
        raise
    print(f"{archive}\nSHA-256: {sha}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    build = sub.add_parser("preparar")
    build.add_argument("--nome", default=datetime.now().strftime("backup-motor-%Y-%m-%d-%H%M%S.zip"))
    build.add_argument("--mac", required=True)
    build.add_argument("--legado", required=True)
    build.add_argument("--main", required=True)
    sub.add_parser("sincronizar")
    args = parser.parse_args()
    if args.cmd == "preparar":
        preparar(ROOT, args.nome, args.mac, args.legado, args.main)
        return 0
    return 0 if sincronizar() else 2


if __name__ == "__main__":
    raise SystemExit(main())
