"""Coleta Windows nativa em runner descartável, sem release nem instalações
na máquina do operador. Usa manifestos Scoop como dados (NUNCA executa
pre_install/post_install/installer remotos), e somente URLs HTTPS verificadas.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import urllib.parse

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"distribuicao"))
from coletar_python import collect, browser, sha
from contrato_runtime import diagnostico_windows

HEADERS={"User-Agent":"Biblio-runtime-laboratorio","Accept":"application/vnd.github+json"}
API="https://api.github.com/repos/"
# Manifestos de ferramentas portáteis: busca somente nestas duas origens.
COMPONENTES={
    "poppler": (("Main","poppler"),"pdfinfo.exe", "bin"),
    "qpdf": (("Main","qpdf"),"qpdf.exe", "bin"),
    "rclone": (("Main","rclone"),"rclone.exe",""),
    "tesseract": (("Main","tesseract"),"tesseract.exe",""),
    "ghostscript": (("Main","ghostscript"),"gswin64c.exe","bin"),
    "libreoffice": (("Extras","libreoffice"),"soffice.exe","program"),
    "calibre": (("Extras","calibre"),"ebook-convert.exe",""),
}
ALTERNATIVOS={"ghostscript": [("Extras","ghostscript")]}
MODELO_LATINO = "latin_PP-OCRv5_rec_mobile.onnx"
MODELO_LATINO_URL = ("https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/"
                    "v3.10.0/onnx/PP-OCRv5/rec/" + MODELO_LATINO)
MODELO_LATINO_SHA256 = "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a"
def get(url):
    if not url.startswith("https://"): raise ValueError("URL não HTTPS")
    with urllib.request.urlopen(urllib.request.Request(url,headers=HEADERS),timeout=60) as f:
        if not f.geturl().startswith("https://"): raise ValueError("redirecionamento inseguro")
        return f.read(32*1024**2+1)
def jget(url):
    b=get(url)
    if len(b)>32*1024**2: raise ValueError("metadados excedem limite")
    return json.loads(b)
def download(url, out, expected):
    url=urllib.parse.urldefrag(url)[0]
    if not url.startswith("https://"): raise ValueError("URL não HTTPS")
    alg,_,h=expected.partition(":")
    if not h: alg,h="sha256",alg
    if alg not in ("sha256","sha512") or not re.fullmatch(r"[a-fA-F0-9]+",h) or len(h)!=hashlib.new(alg).digest_size*2:
        raise ValueError("manifesto sem hash forte conhecido")
    digest=hashlib.new(alg)
    size=0
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":HEADERS["User-Agent"]}),timeout=120) as f,out.open("xb") as o:
        if not f.geturl().startswith("https://"): raise ValueError("redirecionamento inseguro")
        for block in iter(lambda:f.read(1024*1024),b""):
            size+=len(block)
            if size>3*1024**3: raise ValueError("artefato grande demais")
            digest.update(block);o.write(block)
    if digest.hexdigest()!=h.lower(): raise ValueError("hash do fornecedor/manifesto divergente")
    return sha(out)
def run(args,timeout=600):
    subprocess.run([str(x) for x in args],check=True,timeout=timeout)
def unique(root,name):
    found=list(root.rglob(name))
    if len(found)!=1: raise ValueError(f"{name}: {len(found)} caminhos")
    return found[0]
def inventory(root):
    out={}
    for p in sorted(root.rglob("*")):
        if p.is_symlink() or (hasattr(p,"is_junction") and p.is_junction()): raise ValueError("link/reparse no runtime")
        if p.is_file() and p.name!="INVENTARIO.json": out[p.relative_to(root).as_posix()]=sha(p)
    return out
def copytree_clean(source,dest):
    # Não seguir links ou junções. Recusar em vez de copiar fora da árvore.
    for p in source.rglob("*"):
        if p.is_symlink() or (hasattr(p,"is_junction") and p.is_junction()): raise ValueError("link no componente extraído")
    shutil.copytree(source,dest)

def manifest(bucket,name,refs):
    repo="ScoopInstaller/"+bucket
    if bucket not in refs: refs[bucket]=jget(API+repo+"/commits/master")["sha"]
    url=f"https://raw.githubusercontent.com/{repo}/{refs[bucket]}/bucket/{name}.json"
    m=jget(url)
    arch=m.get("architecture",{}).get("64bit",{})
    if m.get("architecture") and not arch: raise ValueError("sem x64")
    urls=arch.get("url",m.get("url")); hashes=arch.get("hash",m.get("hash"))
    if not isinstance(urls,str) or not isinstance(hashes,str): raise ValueError("artefato múltiplo ou sem hash; precisa de receita própria")
    return m,urls,hashes,url
def acquire_native(name,work,runtime,refs):
    primary,exe,sub=COMPONENTES[name]
    if name=="calibre":
        # MSI x64 oficial, hash do manifesto Microsoft WinGet 9.22.0.
        # Fixado para laboratório; não depender do EXE portátil PE.
        m={"version":"9.22.0","homepage":"https://calibre-ebook.com","license":"GPL-3.0","manifesto_blob":"1ff2942ffe2333ccded1416defc7fa2b49a43f43",
           "origem":"https://github.com/microsoft/winget-pkgs/blob/master/manifests/c/calibre/calibre/9.22.0/calibre.calibre.installer.yaml"}
        url="https://download.calibre-ebook.com/9.22.0/calibre-64bit-9.22.0.msi"
        expected="1775dda3d82d04f4280cc71d8b40cc4a1904ed879d6bb654c88d896e7e55bdf6"
        origin=m["origem"]
    else:
        m,url,expected,origin=resolve_scoop(primary, name, refs)
    return extract_native(name,exe,sub,work,runtime,m,url,expected,origin)

def resolve_scoop(primary,name,refs):
    errors=[]
    for bucket,app in [primary,*ALTERNATIVOS.get(name,[])]:
        try: m,url,expected,origin=manifest(bucket,app,refs); break
        except Exception as exc: errors.append(f"{bucket}/{app}:{exc}")
    else: raise ValueError("; ".join(errors))
    return m,url,expected,origin

def extract_native(name,exe,sub,work,runtime,m,url,expected,origin):
    area=work/name;area.mkdir()
    raw_url=urllib.parse.urldefrag(url)[0]
    ext=Path(urllib.parse.urlsplit(raw_url).path).suffix.lower()
    if ext not in (".zip",".7z",".exe",".msi"): raise ValueError("formato não previsto: "+ext)
    archive=area/("source"+ext)
    asset_sha=download(raw_url,archive,expected)
    extracted=area/"extract";extracted.mkdir()
    if ext==".msi":
        # Instalação administrativa apenas em runner efêmero; não instala o produto.
        run(["msiexec.exe","/a",archive,"/qn","TARGETDIR="+str(extracted),"/norestart"],timeout=900)
    else:
        # Não rodar o EXE do fornecedor: extrair recursos com 7zip do runner.
        seven=Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"7-Zip/7z.exe"
        if not seven.is_file(): raise ValueError("7-Zip do builder indisponível")
        run([seven,"x","-y","-o"+str(extracted),archive])
    # O layout é explicitamente definido pelo executável esperado;
    # não escolher arbitrariamente se houver duas cópias.
    p=unique(extracted,exe); source=p.parent
    if sub:
        if source.name.casefold()!=sub: raise ValueError("layout nativo inesperado: "+source.name)
        source=source.parent
    copytree_clean(source,runtime/name)
    (area/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding="utf8")
    return {"nome":name,"versao":m["version"],"fornecedor":m.get("homepage",raw_url),
            "artefato_sha256":asset_sha,"hash_esperado":expected,"licenca":m.get("license",""),
            "origem_manifesto":origin,"url":raw_url}
def python_standalone(work,runtime):
    repo="astral-sh/python-build-standalone"
    # Seleciona 3.12 x64 Windows da release estável atual, congela tag + digest.
    # Se fonte não oferecer hash SHA-256, bloquear (não inventar hash esperado).
    releases=jget(API+repo+"/releases?per_page=8")
    pattern=re.compile(r"cpython-3\.12\.\d+\+\d+-x86_64-pc-windows-msvc-(?:shared-)?install_only\.tar\.gz$")
    results=[]
    for release in releases:
        if release.get("draft") or release.get("prerelease"): continue
        for a in release.get("assets",[]):
            if pattern.fullmatch(a["name"]) and str(a.get("digest","")).startswith("sha256:"):
                results.append((release,a))
        if results: break
    if len(results)!=1: raise ValueError("release Python relocável única/assinada não encontrada")
    release,a=results[0]; area=work/"python";area.mkdir()
    tar=area/"python.tar.gz";asset_sha=download(a["browser_download_url"],tar,a["digest"])
    extract=area/"extract";extract.mkdir()
    with tarfile.open(tar) as z: z.extractall(extract,filter="data")
    candidates=[p for p in extract.rglob("python.exe") if (p.parent/"Lib").is_dir() and (p.parent/"DLLs").is_dir()]
    if len(candidates)!=1: raise ValueError("Python: diretório completo Lib/DLLs não identificado univocamente")
    p=candidates[0]
    # python.exe no diretório de instalação; preservar Lib/DLLs/Scripts/licenças.
    copytree_clean(p.parent,runtime/"python")
    py=runtime/"python/python.exe"
    if subprocess.run([str(py),"-m","pip","--version"],capture_output=True,timeout=30).returncode:
        run([py,"-m","ensurepip","--upgrade"])
    return {"nome":"python","versao":a["name"],"fornecedor":"https://github.com/"+repo,
            "artefato_sha256":asset_sha,"licenca":"PSF e licenças de componentes na distribuição",
            "url":a["browser_download_url"],"release":release["tag_name"]}
def languages(runtime,work):
    repo="tesseract-ocr/tessdata_fast";rev=jget(API+repo+"/commits/main")["sha"]
    tree=jget(API+repo+"/git/trees/"+rev)["tree"]
    files={x["path"]:x["sha"] for x in tree if x["type"]=="blob"}
    td=runtime/"tesseract/tessdata";td.mkdir(exist_ok=True)
    rows=[]
    for lang in ("por","eng","spa","fra","osd"):
        name=lang+".traineddata";url=f"https://raw.githubusercontent.com/{repo}/{rev}/{name}"
        data=get(url)
        blob=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        if blob!=files[name]: raise ValueError("arquivo de idioma divergente")
        (td/name).write_bytes(data)
        rows.append({"nome":"tessdata-"+lang,"versao":rev,"fornecedor":"https://github.com/"+repo,
                     "artefato_sha256":hashlib.sha256(data).hexdigest(),"licenca":"Apache-2.0",
                     "git_blob":blob,"url":url})
    return rows

def rapidocr_models(runtime, work):
    """Instala no runtime auditado o modelo adicional escolhido pelo motor."""
    package = runtime / "python/Lib/site-packages/rapidocr"
    models = package / "models"
    registry = package / "default_models.yaml"
    if (not models.is_dir() or models.is_symlink() or not registry.is_file()
            or registry.is_symlink()):
        raise ValueError("wheel RapidOCR instalada sem catálogo de modelos")
    config = registry.read_text(encoding="utf-8")
    if MODELO_LATINO_URL not in config or MODELO_LATINO_SHA256 not in config:
        raise ValueError("catálogo RapidOCR não corresponde ao modelo latino fixado")
    dest = models / MODELO_LATINO
    if dest.is_symlink() or (dest.exists() and (not dest.is_file() or sha(dest) != MODELO_LATINO_SHA256)):
        raise ValueError("modelo latino existente divergente; não substituir")
    if not dest.exists():
        area = work / "rapidocr-modelo"
        area.mkdir()
        model = area / MODELO_LATINO
        download(MODELO_LATINO_URL, model, MODELO_LATINO_SHA256)
        with model.open("rb") as source, dest.open("xb") as target:
            shutil.copyfileobj(source, target)
    if sha(dest) != MODELO_LATINO_SHA256:
        raise ValueError("instalação do modelo não confere")
    report = {"nome": "rapidocr-onnx-latino", "versao": "v3.10.0/PP-OCRv5 mobile",
              "fornecedor": "RapidAI/RapidOCR", "artefato_sha256": MODELO_LATINO_SHA256,
              "bytes": dest.stat().st_size, "url": MODELO_LATINO_URL,
              "licenca": "revisar licença do modelo e avisos antes da distribuição",
              "origem_manifesto": "https://github.com/RapidAI/RapidOCR/blob/v3.10.0/python/rapidocr/default_models.yaml"}
    area = work / "rapidocr-modelo"
    area.mkdir(exist_ok=True)
    (area / "manifest.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--saida",required=True,type=Path);a=ap.parse_args()
    if os.name!="nt" or platform.machine().lower() not in ("amd64","x86_64") or os.environ.get("BIBLIO_CI_LAB")!="1":
        raise RuntimeError("coleta permitida somente em laboratório Windows x64")
    out=a.saida.resolve();out.mkdir(parents=True,exist_ok=False)
    work=out/"coleta";work.mkdir();runtime=out/"runtime";runtime.mkdir()
    refs={};components=[];failures={}
    def step(name,fn):
        try:
            print("Coletando",name,flush=True)
            r=fn()
            if isinstance(r,list): components.extend(r)
            else: components.append(r)
        except Exception as e:
            failures[name]=str(e);print("Pendente",name,str(e),flush=True)
    step("python",lambda:python_standalone(work,runtime))
    for n in COMPONENTES: step(n,lambda n=n:acquire_native(n,work,runtime,refs))
    if (runtime/"tesseract").is_dir(): step("idiomas",lambda:languages(runtime,work))
    def py_components():
        p=runtime/"python/python.exe"; result=collect(p,work/"wheelhouse",opencv_headless=True)
        return [{**r,"fornecedor":"PyPI/GitHub spacy-models (descoberta, revisão pendente)"} for r in result["wheels"]]
    if (runtime/"python/python.exe").is_file():
        step("wheels",py_components)
        if "wheels" not in failures:
            step("rapidocr_modelo_latino",lambda:rapidocr_models(runtime,work))
        def browser_component():
            p=browser(runtime/"python/python.exe",work/"browser")
            dest=runtime/"browser/chromium";dest.parent.mkdir()
            copytree_clean(p.parent,dest)
            # Hash da árvore coletada, não alegar hash de artefato oficial.
            return {"nome":"chromium","versao":p.parent.parent.name,"fornecedor":"Playwright",
                    "artefato_sha256":None,"licenca":"revisar third-party notices",
                    "inventario_coleta":inventory(dest)}
        step("chromium",browser_component)
    try: health=diagnostico_windows(out)
    except Exception as e: health={"completo":False,"erro":str(e)}
    report={"estado":"descoberta_nao_distribuivel","componentes":components,"falhas":failures,
            "refs_manifestos":refs,"diagnostico":health,"arquivos":inventory(runtime),
            "aviso":"Não é INVENTARIO.json aprovado, não gera payload. Revisar origem, licenças, relocação e hashes antes do build."}
    (out/"RELATORIO.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps({"falhas":failures,"diagnostico":health},ensure_ascii=False))
    return 0 if not failures and health.get("completo") else 2
if __name__=="__main__": raise SystemExit(main())
