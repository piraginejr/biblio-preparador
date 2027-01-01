"""Runtime relocável, por conteúdo. Nenhuma operação usa credenciais locais."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

import ambiente_biblio as ambiente

OBRIGATORIAS = {"operacional", "cli", "poppler", "libreoffice"}
OPCIONAIS = {"agy"}
MAX_COMPACTADO = 4 * 1024**3
MAX_EXPANDIDO = 8 * 1024**3
EXECUTAVEIS = {
    "python": "operacional/bin/python3.12",
    "tesseract": "operacional/bin/tesseract",
    "qpdf": "operacional/bin/qpdf",
    "gs": "operacional/bin/gs",
    "rclone": "cli/rclone",
    "pdfinfo": "poppler/distribuicao/bin/pdfinfo",
    "pdftotext": "poppler/distribuicao/bin/pdftotext",
    "pdftoppm": "poppler/distribuicao/bin/pdftoppm",
    "soffice": "libreoffice/distribuicao/libreoffice/LibreOfficeDev.app/Contents/MacOS/soffice",
}
SHIM = '#!/bin/sh\nexec "$(dirname -- "$0")/../operacional/bin/python3.12" -m ocrmypdf "$@"\n'


def plataforma():
    return {"sistema": platform.system(), "arquitetura": platform.machine()}


def validar(especificacao, *, alvo=None):
    alvo = alvo or plataforma()
    if (alvo != {"sistema": "Darwin", "arquitetura": "arm64"} or
            especificacao.get("plataforma") != alvo or especificacao.get("formato") != 1):
        raise ValueError("runtime não homologado para este sistema e arquitetura")
    layers = especificacao.get("camadas")
    if not isinstance(layers, dict) or not OBRIGATORIAS <= layers.keys() <= OBRIGATORIAS | OPCIONAIS:
        raise ValueError("camadas obrigatórias ausentes ou camada não autorizada")
    for name, item in layers.items():
        if (not isinstance(item, dict) or set(item) != {"arquivo", "bytes", "sha256"} or
                not re.fullmatch(rf"backup-ambiente-{name}-[a-f0-9]{{64}}\.tar\.gz", item["arquivo"]) or
                not ambiente.HEX.fullmatch(item["sha256"]) or
                type(item["bytes"]) is not int or not 0 < item["bytes"] <= MAX_COMPACTADO):
            raise ValueError("camada inválida: " + name)
    if sum(item["bytes"] for item in layers.values()) > MAX_COMPACTADO:
        raise ValueError("runtime ultrapassa o limite compactado")
    return hashlib.sha256(ambiente.canonical(especificacao)).hexdigest()


def inventariar(especificacao, store):
    rid = validar(especificacao)
    root = store / rid
    return {**plataforma(), "runtime": rid,
            "ausentes": [name for name, rel in EXECUTAVEIS.items() if not os.access(root / rel, os.X_OK)],
            "ocrmypdf": (root / "bin/ocrmypdf").is_file(),
            "agy_opcional": (root / "agy/agy").is_file()}


def verificar(root, especificacao):
    rid = validar(especificacao)
    receipt = root / "runtime.json"
    if root.is_symlink() or receipt.is_symlink() or json.loads(receipt.read_bytes()) != especificacao:
        raise ValueError("recibo do runtime divergente")
    for name, item in especificacao["camadas"].items():
        folder = root / name
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("camada instalada ausente: " + name)
        actual = hashlib.sha256(ambiente.canonical(ambiente.inventariar(folder))).hexdigest()
        if item["arquivo"] != f"backup-ambiente-{name}-{actual}.tar.gz":
            raise ValueError("integridade da camada instalada divergente: " + name)
    for name, rel in EXECUTAVEIS.items():
        p = root / rel
        if not p.is_file() or not os.access(p, os.X_OK) or not p.resolve().is_relative_to(root.resolve()):
            raise ValueError("dependência sem executável: " + name)
    shim = root / "bin/ocrmypdf"
    if shim.is_symlink() or shim.read_text() != SHIM or not os.access(shim, os.X_OK):
        raise ValueError("atalho OCR divergente")
    return rid


def instalar(especificacao, canal, store, *, prova=None):
    """Recebe especificação já autenticada pelo atualizador. Não ativa nada."""
    rid = validar(especificacao)
    if store.is_symlink():
        raise ValueError("pasta runtime é um link")
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    if prova is None:
        prova = verificar_ferramentas
    final = store / rid
    if final.exists() or final.is_symlink():
        verificar(final, especificacao)
        prova(final)
        return final
    total = sum(item["bytes"] for item in especificacao["camadas"].values())
    if shutil.disk_usage(store).free < 3 * total:
        raise ValueError("espaço insuficiente para preparar runtime")
    with tempfile.TemporaryDirectory(dir=store, prefix=".staging-") as td:
        temp = Path(td)
        root = temp / "runtime"
        root.mkdir(mode=0o700)
        expanded = 0
        for name, item in especificacao["camadas"].items():
            src = canal / item["arquivo"]
            if not src.is_file() or src.is_symlink() or src.stat().st_size != item["bytes"]:
                raise ValueError("camada ausente ou incompleta: " + name)
            archive = temp / item["arquivo"]
            h = hashlib.sha256()
            with src.open("rb") as inp, archive.open("xb") as out:
                remaining = item["bytes"]
                while remaining:
                    block = inp.read(min(remaining, 1024**2))
                    if not block:
                        raise ValueError("camada mudou durante a cópia: " + name)
                    out.write(block)
                    h.update(block)
                    remaining -= len(block)
                if inp.read(1) or h.hexdigest() != item["sha256"]:
                    raise ValueError("SHA-256 da camada divergente: " + name)
            archive.with_name(archive.name + ".sha256").write_text(f'{item["sha256"]}  {archive.name}\n')
            ambiente.restaurar(archive, root / name, limite_bytes=MAX_EXPANDIDO - expanded)
            expanded += sum(p.stat().st_size for p in (root / name).rglob("*")
                            if not p.is_symlink() and p.is_file())
        (root / "bin").mkdir()
        shim = root / "bin/ocrmypdf"
        shim.write_text(SHIM)
        shim.chmod(0o755)
        ambiente.gravar_json(root / "runtime.json", especificacao)
        verificar(root, especificacao)
        # Serializado por atualizador.lock. O nome final nunca substitui
        # runtime anterior e o bundle antigo mantém o próprio caminho.
        if final.exists() or final.is_symlink():
            raise FileExistsError("runtime já preparado por outra execução")
        root.rename(final)
        try:
            prova(final)
        except BaseException:
            # Só a cópia que esta chamada acabou de instalar é recolhida.
            final.rename(root)
            raise
    return final


def ambiente_execucao(root, home):
    path = [root / p for p in ("bin", "poppler/distribuicao/bin", "operacional/bin", "cli",
                              str(Path(EXECUTAVEIS["soffice"]).parent))]
    env = {"HOME": str(home), "TMPDIR": str(home),
           "PATH": ":".join(map(str, path)) + ":/usr/bin:/bin:/usr/sbin:/sbin",
           "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
           "BIBLIO_RCLONE": str(root / EXECUTAVEIS["rclone"]),
           "BIBLIO_SOFFICE": str(root / EXECUTAVEIS["soffice"]),
           "TESSDATA_PREFIX": str(root / "operacional/share/tessdata"),
           "PYTHONTZPATH": str(root / "operacional/share/zoneinfo"),
           "BIBLIO_CLAUDE": "0", "BIBLIO_APPLE": "0"}
    return env


def verificar_ferramentas(root, tools=None):
    """Provas locais. Não abre configuração rclone da pessoa nem acessa Google."""
    with tempfile.TemporaryDirectory(prefix="biblio-prova-runtime-") as td:
        work = Path(td)
        env = ambiente_execucao(root, work)

        def run(*args, timeout=60):
            result = subprocess.run(args, cwd=work, env=env, capture_output=True, timeout=timeout)
            if result.returncode:
                # Ambiente descartável, sem conteúdo ou segredo do operador.
                raise RuntimeError(f"prova de {Path(args[0]).name} falhou: "
                                   + result.stderr.decode(errors="replace")[-1400:])
            return result.stdout

        python = str(root / EXECUTAVEIS["python"])
        run(python, "-B", "-c", "import PIL, requests, rapidocr, cv2, numpy, onnxruntime, ocrmypdf; "
            "from zoneinfo import ZoneInfo; ZoneInfo('America/Sao_Paulo')")
        (work / "origem.txt").write_text("Biblio Runtime Verification\n")
        rclone = env["BIBLIO_RCLONE"]
        languages = run("tesseract", "--list-langs").splitlines()
        if not {b"eng", b"por", b"osd"} <= set(languages):
            raise RuntimeError("Tesseract sem os idiomas necessários: eng, por e osd")
        run(rclone, "version")
        run(rclone, "--config", str(work / "rclone.conf"), "copyto",
            str(work / "origem.txt"), str(work / "copia.txt"))
        if (work / "copia.txt").read_bytes() != (work / "origem.txt").read_bytes():
            raise RuntimeError("rclone local divergiu")
        (work / "prova.rtf").write_text(r"{\rtf1\ansi\fs48 Biblio Runtime Verification}")
        run(env["BIBLIO_SOFFICE"], f"-env:UserInstallation={(work / 'lo').as_uri()}",
            "--headless", "--convert-to", "pdf", "--outdir", td, str(work / "prova.rtf"))
        run("pdfinfo", "prova.pdf")
        if b"Biblio" not in run("pdftotext", "prova.pdf", "-"):
            raise RuntimeError("texto da conversão LibreOffice não encontrado")
        run("pdftoppm", "-f", "1", "-l", "1", "-r", "200", "-png", "prova.pdf", "pagina")
        run(python, "-B", "-c",
            "from PIL import Image; from pathlib import Path; "
            "Image.open(next(Path('.').glob('pagina-*.png'))).convert('RGB').save('imagem.pdf', resolution=200)")
        run(str(root / "bin/ocrmypdf"), "-l", "eng", "--output-type", "pdf", "--optimize", "0",
            "imagem.pdf", "ocr.pdf", timeout=120)
        if b"Biblio" not in run("pdftotext", "ocr.pdf", "-"):
            raise RuntimeError("OCR não recuperou o texto esperado")
        report = {"rclone_local": True, "poppler": True, "ocr": True, "libreoffice": True}
        if tools is not None:
            imagem = next(work.glob("pagina-*.png"))
            try:
                vision = json.loads(run(str(tools / "vision-ocr"), str(imagem), "--json"))
                report["vision"] = any("Biblio" in item.get("texto", "") for item in vision)
            except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                # A sessão isolada pode não ter o contexto gráfico do
                # operador. Registrar separadamente, sem alegar aprovação.
                report["vision"] = False
            run(python, "-B", "-c",
                "import sys; sys.path.insert(0, sys.argv[1]); from biblio_ocr_neural import reconhecer; "
                "assert any('biblio' in texto.casefold() for _, texto, _ in reconhecer(sys.argv[2]))",
                str(tools), str(imagem))
            run(str(root / "bin/ocrmypdf"), "--plugin", str(tools / "apple-vision-ocr-plugin.py"),
                "-l", "eng", "--output-type", "pdf", "--optimize", "0", "imagem.pdf", "neural.pdf",
                timeout=120)
            if b"Biblio" not in run("pdftotext", "neural.pdf", "-"):
                raise RuntimeError("plugin OCR do motor não gerou texto pesquisável")
            report.update(rapidocr=True, plugin_motor=True)
        return report
