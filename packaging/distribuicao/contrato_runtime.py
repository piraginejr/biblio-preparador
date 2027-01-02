"""Contrato de capacidades locais. Usado no build, não instala nem autentica.
A sondagem de imports é feita no Python realmente fornecido; nunca no global.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile

# Fluxos separados: primeira instalação básica não equivale ao runtime completo.
MODULOS = {
    "base": ("PIL", "requests", "cryptography", "zoneinfo"),
    "ocr": ("rapidocr", "onnxruntime", "cv2", "numpy", "ocrmypdf"),
    "pesquisa_web": ("playwright",),
    "ner": ("spacy",),
}
FERRAMENTAS = {
    "pdf": ("pdfinfo", "pdftotext", "pdftoppm", "qpdf"),
    "ocr": ("tesseract", "ghostscript", "ocrmypdf"),
    "via_expressa": ("rclone",),
    "documentos": ("soffice",),
    "ebooks": ("ebook-convert",),
    "pesquisa_web": ("chromium",),
}
# Credenciais, GROBID/VPN e serviços de IA são externos: não empacotar logins
# nem tokens. Ausência deve aparecer como fluxo não configurado.
EXTERNOS = ["API Biblio", "Rclone remoto (configuração local)", "GROBID/VPN", "IA/CLI autenticada", "VOICE"]

def caminhos_windows(root):
    r=Path(root)
    return {
        "python":r/"runtime/python/python.exe",
        "pdfinfo":r/"runtime/poppler/bin/pdfinfo.exe",
        "pdftotext":r/"runtime/poppler/bin/pdftotext.exe",
        "pdftoppm":r/"runtime/poppler/bin/pdftoppm.exe",
        "qpdf":r/"runtime/qpdf/bin/qpdf.exe",
        "tesseract":r/"runtime/tesseract/tesseract.exe",
        "ghostscript":r/"runtime/ghostscript/bin/gswin64c.exe",
        "ocrmypdf":r/"runtime/python/Scripts/ocrmypdf.exe",
        "rclone":r/"runtime/rclone/rclone.exe",
        "soffice":r/"runtime/libreoffice/program/soffice.exe",
        "ebook-convert":r/"runtime/calibre/ebook-convert.exe",
        "chromium":r/"runtime/browser/chromium/chrome.exe",
    }

def ambiente_windows(root, home):
    root,home=Path(root),Path(home)
    tools=caminhos_windows(root)
    # Não usar PATH global de terceiros.
    sysroot=os.environ.get("SystemRoot",r"C:\Windows")
    bins=list(dict.fromkeys(str(p.parent) for p in tools.values()))
    env={k:v for k,v in os.environ.items() if k.upper() in
         {"SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS","SYSTEMDRIVE"}}
    env.update({"PATH":os.pathsep.join(bins+[str(Path(sysroot)/"System32"),sysroot]),
                "USERPROFILE":str(home),"HOME":str(home),"APPDATA":str(home/"AppData/Roaming"),
                "LOCALAPPDATA":str(home/"AppData/Local"),"TEMP":str(home/"Temp"),"TMP":str(home/"Temp"),
                "PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1",
                "TESSDATA_PREFIX":str(root/"runtime/tesseract/tessdata"),
                "BIBLIO_RCLONE":str(tools["rclone"]),"BIBLIO_SOFFICE":str(tools["soffice"]),
                "BIBLIO_CHROMIUM":str(tools["chromium"]),
                "BIBLIO_RUNTIME_GERENCIADO":"windows","BIBLIO_APPLE":"0","BIBLIO_CLAUDE":"0"})
    return env

def sondar(python, tools, env, *, timeout=20, runner=subprocess.run):
    python=Path(python)
    result={"modulos":{},"ferramentas":{},"ner_modelo":False,"linguas_tesseract":[]}
    if not python.is_file():
        result["erro"]="Python dedicado ausente"
        result["completo"]=False
        return result
    def call(command):
        try:
            return runner([str(x) for x in command],env=env,capture_output=True,text=True,timeout=timeout)
        except (OSError,subprocess.TimeoutExpired):
            return None
    for flow,mods in MODULOS.items():
        for mod in mods:
            r=call([python,"-B","-c","import "+mod])
            result["modulos"][mod]=bool(r and r.returncode==0)
    # Comandos conhecidos e fixos, não executar instruções do manifesto.
    args={"pdfinfo":["-v"],"pdftotext":["-v"],"pdftoppm":["-v"],"qpdf":["--version"],
          "tesseract":["--version"],"ghostscript":["--version"],"ocrmypdf":["--version"],
          "rclone":["version"],"soffice":["--version"],"ebook-convert":["--version"],
          "chromium":None}
    for name,flags in args.items():
        p=Path(tools[name]) if name in tools and tools[name] else None
        if name=="chromium":
            r=call([python,"-B","-c",
                    "from playwright.sync_api import sync_playwright; import sys; "
                    "p=sync_playwright().start(); b=p.chromium.launch(executable_path=sys.argv[1],headless=True); "
                    "page=b.new_page(); page.set_content('<title>Biblio</title>'); "
                    "assert page.title()=='Biblio'; b.close(); p.stop()",p]) if p and p.is_file() and result["modulos"].get("playwright") else None
        else:
            r=call([p,*flags]) if p and p.is_file() else None
        result["ferramentas"][name]=bool(r and r.returncode==0)
    t=tools.get("tesseract")
    if result["ferramentas"].get("tesseract"):
        x=call([t,"--list-langs"])
        if x and x.returncode==0:
            result["linguas_tesseract"]=sorted(set(x.stdout.splitlines())&{"por","eng","spa","fra","osd"})
    if result["modulos"].get("spacy"):
        x=call([python,"-B","-c","import spacy; assert any(spacy.util.is_package(n) for n in ('pt_core_news_sm','es_core_news_sm','xx_ent_wiki_sm'))"])
        result["ner_modelo"]=bool(x and x.returncode==0)
    result["completo"]=all(result["modulos"].values()) and all(result["ferramentas"].values()) and result["ner_modelo"] and {"por","eng","spa","fra","osd"}<=set(result["linguas_tesseract"])
    result["externos_requerem_configuracao"]=EXTERNOS
    return result

def diagnostico_windows(root):
    with tempfile.TemporaryDirectory(prefix="biblio-capacidades-") as d:
        home=Path(d); (home/"Temp").mkdir()
        tools=caminhos_windows(root)
        return sondar(tools["python"],tools,ambiente_windows(root,home))
