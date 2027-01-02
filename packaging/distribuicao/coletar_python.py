"""Coleta nativa de wheels para laboratório, nunca no Python global do operador.

A primeira resolução é descoberta; locks e licenças precisam ser aceitos
antes da distribuição. Instalação final de wheels usa --no-index e hashes.
"""
import argparse
import email
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

# Versões verificadas na camada Mac em 02/01/2027; NER e tzdata
# são resolução nova no laboratório, registradas no lock resultante.
BASE = [
    "requests==2.34.2", "pillow==13.0.0", "cryptography==51.0.0",
    "rapidocr==3.10.0", "onnxruntime==1.32.0", "opencv-python==5.1.0.95",
    "numpy==2.5.5", "ocrmypdf==17.13.0", "playwright==1.60.0",
    "spacy>=3.8,<3.9", "tzdata",
    "https://github.com/explosion/spacy-models/releases/download/pt_core_news_sm-3.8.0/pt_core_news_sm-3.8.0-py3-none-any.whl",
]
EXTENSOES = BASE[8:]

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def run(*args,env=None,timeout=900):
    return subprocess.run([str(x) for x in args],check=True,env=env,timeout=timeout)

def wheel_inventory(folder):
    rows=[]
    for path in sorted(folder.glob("*.whl")):
        with zipfile.ZipFile(path) as z:
            names=[n for n in z.namelist() if n.endswith(".dist-info/METADATA") and n.count("/")==1]
            if len(names)!=1: raise ValueError("wheel inválido: "+path.name)
            m=email.message_from_bytes(z.read(names[0]))
            licenses=[n for n in z.namelist() if "/licenses/" in n or Path(n).name.upper().startswith(("LICENSE","COPYING","NOTICE"))]
        rows.append({"nome":m["Name"],"versao":m["Version"],"arquivo":path.name,
                     "artefato_sha256":sha(path),
                     "licenca":m.get("License-Expression") or m.get("License") or m.get_all("Classifier",[]),
                     "arquivos_licenca":licenses})
    if not rows or len({r["nome"].lower().replace("_","-") for r in rows})!=len(rows):
        raise ValueError("wheelhouse vazio/duplicado")
    return rows

def collect(python, dest, *, extensions=False, opencv_headless=False):
    """Recebe Python nativo de laboratório que já está em pasta isolada."""
    if extensions and opencv_headless:
        raise ValueError("variante OpenCV destina-se ao runtime completo")
    dest=Path(dest); dest.mkdir(parents=True,exist_ok=False)
    wheels=dest/"wheels"; wheels.mkdir()
    requirements=EXTENSOES if extensions else BASE
    if opencv_headless:
        # RapidOCR 3.10 já exige headless. A interface do Biblio não usa
        # HighGUI; duas wheels seriam proprietárias dos mesmos arquivos cv2.
        requirements=[r.replace("opencv-python==", "opencv-python-headless==", 1)
                      if r.startswith("opencv-python==") else r for r in requirements]
    env={**os.environ,"PIP_DISABLE_PIP_VERSION_CHECK":"1","PYTHONDONTWRITEBYTECODE":"1"}
    # Descoberta em ambiente CI: resolução só de wheels (sem compilar fontes).
    run(python,"-m","pip","download","--only-binary=:all:","--dest",wheels,*requirements,env=env)
    rows=wheel_inventory(wheels)
    if opencv_headless:
        variants = {r["nome"].casefold().replace("_","-") for r in rows} & {
            "opencv-python", "opencv-python-headless", "opencv-contrib-python", "opencv-contrib-python-headless"}
        if variants != {"opencv-python-headless"}:
            raise ValueError("runtime Windows requer exatamente uma wheel OpenCV: headless")
    lock=dest/"requirements-lock.txt"
    lock.write_text("".join(f'{r["nome"]}=={r["versao"]} --hash=sha256:{r["artefato_sha256"]}\n' for r in rows),encoding="utf8")
    proof={"estado":"descoberta_nao_homologada","wheels":rows,"resolucao":requirements,
           "python":str(python),"observacao":"Hashes congelados para replay offline; licenças e origem dos downloads precisam de revisão antes de distribuição."}
    (dest/"WHEELS.json").write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding="utf8")
    run(python,"-m","pip","install","--no-index","--find-links",wheels,"--require-hashes","--only-binary=:all:","-r",lock,env=env)
    run(python,"-m","pip","check",env=env)
    return proof

def browser(python, dest):
    dest=Path(dest); dest.mkdir(parents=True,exist_ok=False)
    env={**os.environ,"PLAYWRIGHT_BROWSERS_PATH":str(dest),"PYTHONDONTWRITEBYTECODE":"1"}
    run(python,"-m","playwright","install","chromium",env=env)
    s=subprocess.check_output([str(python),"-B","-c",
        "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); print(p.chromium.executable_path); p.stop()"],env=env,text=True).strip()
    exe=Path(s)
    if not exe.is_file() or not exe.resolve().is_relative_to(dest.resolve()): raise ValueError("Chromium fora da camada dedicada")
    run(python,"-B","-c","from playwright.sync_api import sync_playwright; import sys; p=sync_playwright().start(); b=p.chromium.launch(executable_path=sys.argv[1],headless=True); page=b.new_page(); page.set_content('<title>Biblio local</title>'); assert page.title()=='Biblio local'; b.close(); p.stop()",exe,env=env)
    return exe

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--python",required=True,type=Path)
    ap.add_argument("--saida",required=True,type=Path)
    ap.add_argument("--extensoes",action="store_true")
    a=ap.parse_args()
    if not a.python.is_file(): ap.error("Python de laboratório inexistente")
    if os.environ.get("BIBLIO_CI_LAB")!="1": ap.error("somente laboratório dedicado")
    collect(a.python,a.saida,extensions=a.extensoes)
    exe=browser(a.python,a.saida/"browser")
    print(json.dumps({"estado":"wheels_e_chromium_verificados","chromium":str(exe)},ensure_ascii=False))
if __name__=="__main__": main()
