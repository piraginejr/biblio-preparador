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
        "soffice":r/"runtime/libreoffice/program/soffice.com",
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
    for folder in (home/"AppData/Roaming",home/"AppData/Local",home/"Temp"):
        folder.mkdir(parents=True,exist_ok=True)
    env.update({"PATH":os.pathsep.join(bins+[str(Path(sysroot)/"System32"),sysroot]),
                "USERPROFILE":str(home),"HOME":str(home),"APPDATA":str(home/"AppData/Roaming"),
                "LOCALAPPDATA":str(home/"AppData/Local"),"TEMP":str(home/"Temp"),"TMP":str(home/"Temp"),
                "PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1",
                "TESSDATA_PREFIX":str(root/"runtime/tesseract/tessdata"),
                "BIBLIO_RCLONE":str(tools["rclone"]),"BIBLIO_SOFFICE":str(tools["soffice"]),
                "GS_LIB":os.pathsep.join(str(root/"runtime/ghostscript"/n) for n in ("bin","lib","Resource/Init","Resource/Font")),
                "GS_DLL":str(root/"runtime/ghostscript/bin/gsdll64.dll"),
                "BIBLIO_CHROMIUM":str(tools["chromium"]),
                "BIBLIO_RUNTIME_GERENCIADO":"windows","BIBLIO_APPLE":"0","BIBLIO_CLAUDE":"0"})
    return env

def sondar(python, tools, env, *, timeout=20, runner=subprocess.run):
    python=Path(python)
    result={"modulos":{},"ferramentas":{},"ner_modelo":False,"linguas_tesseract":[],"erros_sonda":{}}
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
            if not result["modulos"][mod]: result["erros_sonda"][mod]=(r.stderr[-600:] if r else "sem retorno/timeout")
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
        elif name=="ocrmypdf":
            r=call([python,"-m","ocrmypdf","--version"])
        else:
            r=call([p,*flags]) if p and p.is_file() else None
        result["ferramentas"][name]=bool(r and r.returncode==0)
        if not result["ferramentas"][name]: result["erros_sonda"][name]=(r.stderr[-600:] if r else "ausente/timeout")
    t=tools.get("tesseract")
    if result["ferramentas"].get("tesseract"):
        x=call([t,"--list-langs"])
        if x and x.returncode==0:
            result["linguas_tesseract"]=sorted(set(x.stdout.splitlines())&{"por","eng","spa","fra","osd"})
    if result["modulos"].get("spacy"):
        x=call([python,"-B","-c","import spacy; m=next(n for n in ('pt_core_news_sm','es_core_news_sm','xx_ent_wiki_sm') if spacy.util.is_package(n)); assert len(spacy.load(m)('Curitiba, Brasil.'))>0"])
        result["ner_modelo"]=bool(x and x.returncode==0)
    result["completo"]=all(result["modulos"].values()) and all(result["ferramentas"].values()) and result["ner_modelo"] and {"por","eng","spa","fra","osd"}<=set(result["linguas_tesseract"])
    result["externos_requerem_configuracao"]=EXTERNOS
    return result

def diagnostico_windows(root):
    with tempfile.TemporaryDirectory(prefix="biblio-capacidades-") as d:
        home=Path(d); (home/"Temp").mkdir()
        tools=caminhos_windows(root)
        env=ambiente_windows(root,home)
        result=sondar(tools["python"],tools,env,timeout=45)
        if result["completo"]:
            result["erros_fluxos_locais"]={}
            result["fluxos_locais"]=provar_fluxos_windows(tools,env,home,erros=result["erros_fluxos_locais"])
            result["completo"]=all(result["fluxos_locais"].values())
        else: result["fluxos_locais"]="pendente: capacidades básicas incompletas"
        return result

def provar_fluxos_windows(tools,env,work,*,erros=None):
    """Provas sintéticas, sem credenciais ou remoto. Rodar no caminho final."""
    work=Path(work)
    def run(*args,timeout=120):
        r=subprocess.run([str(a) for a in args],cwd=work,env=env,capture_output=True,timeout=timeout)
        if r.returncode: raise RuntimeError(Path(args[0]).name+" falhou: "+r.stderr.decode(errors="replace")[-800:])
        return r.stdout
    ok={}
    def probe(name,fn):
        try: fn();ok[name]=True
        except (OSError,ValueError,RuntimeError,StopIteration,AssertionError,subprocess.TimeoutExpired) as exc:
            ok[name]=False
            if erros is not None:
                erros[name]=f"{type(exc).__name__}: {exc}"[-1100:]
    (work/"origem.txt").write_text("Biblio Runtime Verification\n",encoding="utf8")
    def rclone():
        run(tools["rclone"],"--config",work/"rclone.conf","copyto",work/"origem.txt",work/"copia.txt")
        assert (work/"copia.txt").read_bytes()==(work/"origem.txt").read_bytes()
    def office():
        (work/"prova.rtf").write_text(r"{\rtf1\ansi\fs48 Biblio Runtime Verification}",encoding="utf8")
        run(tools["soffice"],"-env:UserInstallation="+(work/"lo").as_uri(),"--headless","--convert-to","pdf","--outdir",work,work/"prova.rtf")
        run(tools["pdfinfo"],work/"prova.pdf")
        assert b"Biblio" in run(tools["pdftotext"],work/"prova.pdf","-")
        run(tools["pdftoppm"],"-f","1","-l","1","-r","200","-png",work/"prova.pdf",work/"pagina")
    def ocr():
        img=next(work.glob("pagina-*.png"))
        run(tools["python"],"-B","-c","from PIL import Image; import sys; Image.open(sys.argv[1]).convert('RGB').save(sys.argv[2],resolution=200)",img,work/"imagem.pdf")
        assert b"Biblio" in run(tools["tesseract"],img,"stdout","-l","eng")
        run(tools["python"],"-B","-m","ocrmypdf","-l","eng","--output-type","pdf","--optimize","0",work/"imagem.pdf",work/"ocr.pdf",timeout=180)
        assert b"Biblio" in run(tools["pdftotext"],work/"ocr.pdf","-")
    def neural():
        img=next(work.glob("pagina-*.png"))
        # Negar acesso de rede no Python desta prova: nenhum modelo pode
        # ser baixado no momento de usar o instalador.
        code=("import socket,sys; "
              "def_guard=lambda *a,**k: (_ for _ in ()).throw(OSError('rede bloqueada na prova')); "
              "socket.create_connection=def_guard; socket.socket.connect=def_guard; "
              "socket.socket.connect_ex=def_guard; socket.getaddrinfo=def_guard; "
              "from rapidocr import LangRec,ModelType,OCRVersion,RapidOCR; "
              "m=RapidOCR(params={'Rec.lang_type':LangRec.LATIN,'Rec.ocr_version':OCRVersion.PPOCRV5,'Rec.model_type':ModelType.MOBILE}); "
              "r=m(sys.argv[1]); assert any('biblio' in x.casefold() for x in (r.txts or ())), 'OCR não reconheceu a palavra da fixture'")
        run(tools["python"],"-B","-c",code,img,timeout=180)
    def ebook():
        run(tools["ebook-convert"],work/"origem.txt",work/"origem.epub")
        assert (work/"origem.epub").is_file() and (work/"origem.epub").stat().st_size>0
    for n,f in (("rclone_local",rclone),("libreoffice_poppler",office),("tesseract_ocrmypdf",ocr),("rapidocr_offline",neural),("calibre_epub",ebook)):probe(n,f)
    return ok
