"""Conferência do runtime Mac gerenciado (não altera app, acervo ou credenciais).
Recebe caminhos explícitos já extraídos/verificados; não consulta PATH global.
"""
import argparse
import json
import os
import sys
import platform
import tempfile
from pathlib import Path
from contrato_runtime import sondar

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--runtime",type=Path,required=True)
    for n in ("rclone","soffice","chromium","ebook-convert","vision"):
        p.add_argument("--"+n,type=Path)
    a=p.parse_args()
    if sys.platform!="darwin": p.error("Somente macOS")
    r=a.runtime.resolve()
    names=("pdfinfo","pdftotext","pdftoppm","qpdf","tesseract","ocrmypdf")
    tools={n:r/"bin"/n for n in names}
    tools.update({"ghostscript":r/"bin/gs","rclone":a.rclone,"soffice":a.soffice,"chromium":a.chromium,"ebook-convert":a.ebook_convert})
    with tempfile.TemporaryDirectory(prefix="biblio-auditoria-mac-") as d:
        env={"HOME":d,"TMPDIR":d,"PATH":os.pathsep.join(dict.fromkeys([str(r/"bin")]+[str(v.parent) for v in tools.values() if v]+["/usr/bin","/bin"])),
             "PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1","TESSDATA_PREFIX":str(r/"share/tessdata"),"LANG":"en_US.UTF-8"}
        result=sondar(r/"bin/python3.12",tools,env,timeout=30)
        # Existência não comprova Vision: a prova funcional no usuário limpo
        # segue obrigatória e deve produzir recibo independente.
        result["vision_binario"]=bool(a.vision and a.vision.is_file() and os.access(a.vision,os.X_OK))
        result["arquitetura"]=platform.machine()
        result["completo"]=result["completo"] and result["vision_binario"]
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if result["completo"] else 2
if __name__=="__main__": raise SystemExit(main())
