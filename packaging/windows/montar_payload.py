"""Build nativo, offline, de candidato piloto Windows x64.
Exige runtime já coletado de fornecedores e auditado pelo responsável.
Nunca cria release operacional/assinatura ou inclui dados e credenciais.
"""
import argparse
import json
import os
import platform
import shutil
import tempfile
import sys
import zipfile
from pathlib import Path
from transacao import digest, nome_seguro, version, MAX_BYTES, MAX_FILES
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"distribuicao"))
from contrato_runtime import diagnostico_windows

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--runtime",required=True,type=Path,help="pasta runtime auditada")
    ap.add_argument("--motor",required=True,type=Path,help="99-FERRAMENTAS do candidato")
    ap.add_argument("--saida",required=True,type=Path)
    ap.add_argument("--versao",required=True)
    ap.add_argument("--origem",action="append",default=[])
    a=ap.parse_args()
    if os.name!="nt" or platform.machine().lower() not in ("amd64","x86_64"):
        raise RuntimeError("Build bloqueado: exige Windows x64 nativo e componentes x64")
    version(a.versao)
    for v in a.origem: version(v)
    here=Path(__file__).resolve().parent
    inventory=json.loads((a.runtime/"INVENTARIO.json").read_bytes())
    # Inventário deve enumerar todos os arquivos, inclusive DLLs e licenças,
    # e todos os fornecedores/versões/hash dos artefatos originais.
    actual={p.relative_to(a.runtime).as_posix():digest(p) for p in a.runtime.rglob("*") if p.is_file() and p.name!="INVENTARIO.json"}
    if inventory["arquivos"]!=actual or not inventory.get("componentes"): raise ValueError("inventário runtime divergente")
    if any(not all(c.get(k) for k in ("nome","versao","fornecedor","artefato_sha256","licenca")) for c in inventory["componentes"]): raise ValueError("proveniência incompleta")
    if any(p.is_symlink() for p in a.runtime.rglob("*")): raise ValueError("runtime contém links")
    manifest=json.loads((a.motor/"versao-motor.json").read_bytes())
    # Não copiar memórias, filas, livros, arquivos de configuração ou testes
    # não incluídos no manifesto exato aprovado.
    for n,h in manifest["arquivos"].items():
        nome_seguro(n)
        if (a.motor/n).is_symlink() or digest(a.motor/n)!=h: raise ValueError("motor divergente")
    if json.loads((a.motor/"app-versao.json").read_bytes()).get("versao_app")!=a.versao:
        raise ValueError("versão do motor não corresponde")
    a.saida.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="biblio-build-") as t:
        root=Path(t)
        shutil.copytree(a.runtime,root/"runtime")
        installer=root/"installer"; installer.mkdir()
        for n in ("Biblio.ps1","operacao.py","transacao.py","piloto_local.py"):
            shutil.copyfile(here/n,installer/n)
        shutil.copyfile(here.parent/"distribuicao/contrato_runtime.py",installer/"contrato_runtime.py")
        motor=root/"motor/99-FERRAMENTAS"; motor.mkdir(parents=True)
        for n in (*manifest["arquivos"],"versao-motor.json"):
            p=motor/n; p.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(a.motor/n,p)
        health=diagnostico_windows(root)
        (a.saida/"diagnostico.json").write_text(json.dumps(health,ensure_ascii=False,indent=2),encoding="utf8")
        if not health.get("completo"): raise ValueError("runtime incompleto; nenhum pacote produzido")
        files={p.relative_to(root).as_posix():digest(p) for p in root.rglob("*") if p.is_file()}
        if len(files)>MAX_FILES: raise ValueError("limite de arquivos")
        for n in files: nome_seguro(n)
        archive=a.saida/"payload.zip"
        with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for n in sorted(files): z.write(root/n,n)
        if archive.stat().st_size>MAX_BYTES: raise ValueError("limite do pacote")
        m={"formato":"biblio-windows-1","plataforma":"windows","arquitetura":"amd64","canal":"piloto",
           "homologado":False,"versao":a.versao,"origens":a.origem,"primeira_instalacao":True,
           "atualizador_minimo":1,"arquivo":"payload.zip","bytes":archive.stat().st_size,"sha256":digest(archive),"arquivos":files}
        (a.saida/"release.json").write_text(json.dumps(m,ensure_ascii=False,sort_keys=True,indent=2),encoding="utf8")
        shutil.copyfile(here/"Biblio.ps1",a.saida/"Biblio.ps1")
        print("Candidato piloto NÃO assinado. Nenhuma publicação.")
if __name__=="__main__": main()
