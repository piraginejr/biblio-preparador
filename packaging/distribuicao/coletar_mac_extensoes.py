"""Ensaio de extensões Mac ARM64 em runner descartável: NER, Chromium,
Calibre. Não toca no runtime de trabalho. Não produz pacote assinado."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from coletar_python import collect, browser, sha

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--saida",required=True,type=Path);a=ap.parse_args()
    if sys.platform!="darwin" or platform.machine()!="arm64" or os.environ.get("BIBLIO_CI_LAB")!="1":
        raise RuntimeError("requer runner efêmero Mac arm64")
    out=a.saida.resolve();out.mkdir(parents=True,exist_ok=False)
    env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"}
    errors={};result={"estado":"descoberta_nao_distribuivel","arquitetura":platform.machine()}
    try:
        subprocess.run([sys.executable,"-m","venv","--copies",str(out/"venv")],check=True,env=env)
        py=out/"venv/bin/python"
        result["wheels"]=collect(py,out/"wheelhouse",extensions=True)
        subprocess.run([py,"-B","-c","import spacy; n=spacy.load('pt_core_news_sm'); assert len(n('Curitiba, Brasil.'))>0"],check=True,env=env,timeout=60)
        result["ner"]=True
        exe=browser(py,out/"browser")
        result["chromium"]={"executavel":str(exe.relative_to(out)),"sha256":sha(exe)}
    except Exception as e: errors["wheels_ner_browser"]=str(e)
    try:
        # Cask Homebrew verifica hash do download; esta é coleta de LAB,
        # não altera aplicativos do operador. Capturar metadados da versão.
        info=json.loads(subprocess.check_output(["brew","info","--json=v2","--cask","calibre"],text=True,timeout=120))
        cask=info["casks"][0]
        if not cask.get("sha256") or cask["sha256"]=="no_check": raise ValueError("cask sem SHA esperado")
        apps=out/"apps";apps.mkdir()
        subprocess.run(["brew","fetch","--cask","calibre"],check=True,timeout=600)
        subprocess.run(["brew","install","--cask","--appdir="+str(apps),"calibre"],check=True,timeout=900)
        candidates=list(apps.rglob("ebook-convert"))
        candidates=[p for p in candidates if p.is_file()]
        if len(candidates)!=1: raise ValueError("ebook-convert dedicado não identificado")
        exe=candidates[0]
        src=out/"origem.txt"; dst=out/"origem.epub";src.write_text("Biblio Preparador: teste local de conversão.",encoding="utf8")
        (out/"perfil").mkdir(exist_ok=True)
        subprocess.run([exe,src,dst],check=True,timeout=120,env={**env,"HOME":str(out/"perfil")})
        if not dst.is_file() or not dst.stat().st_size: raise ValueError("conversão não gerou EPUB")
        result["calibre"]={"versao":cask["version"],"url":cask["url"],"artefato_sha256":cask["sha256"],"conversao":True}
    except Exception as e: errors["calibre"]=str(e)
    result["falhas"]=errors
    result["aviso"]="Ensaio de componentes; falta integrar à camada operacional e testar relocação, licenças, atualizador, Vision e instalação limpa."
    (out/"RELATORIO.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps({"falhas":errors,"ner":result.get("ner"),"calibre":result.get("calibre")},ensure_ascii=False))
    return 2 if errors else 0
if __name__=="__main__": raise SystemExit(main())
