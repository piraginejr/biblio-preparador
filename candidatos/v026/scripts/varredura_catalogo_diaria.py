"""Agente local da conferência incremental às 06:00. Nunca remove/cadastra.
Com o aplicativo aberto, deixa o JobManager operacional executar a mesma fila.
Com o Mac em repouso, retoma em uma próxima verificação de quinze minutos.
"""
import json
import os
import pathlib
import subprocess
import sys
from datetime import datetime,timedelta

ROOT=pathlib.Path(__file__).resolve().parent.parent
SUPPORT=pathlib.Path.home()/"Library/Application Support/Biblio Preparador/revista"

def ler(p,default=None):
    try:return json.loads(p.read_bytes())
    except (OSError,ValueError):return default

def due(cfg,auditoria,mtime,agora):
    if not cfg.get("limpeza_incremental") or agora.timestamp()<cfg.get("limpeza_proxima_em",0):return False
    corte=agora.replace(hour=6,minute=0,second=0,microsecond=0)
    if agora<corte:corte-=timedelta(days=1)
    ultimo=auditoria.get("quando",0)
    if ultimo>=corte.timestamp():return False
    # Nenhum novo cadastro nem espera por backup: não tocar o Drive.
    pendentes=any(r.get("pendentes",0)>0 or r.get("estado")=="erro" for r in auditoria.get("lotes",[]))
    return not ultimo or mtime>ultimo or pendentes

def executar(root=ROOT,support=SUPPORT):
    ferramentas=support/"99-FERRAMENTAS"
    raiz=support/"livros"
    controle=raiz/"_controle/via-expressa"
    cfg=ler(controle/"origem.json",{})
    auditoria=ler(controle/"limpeza-auditoria-incremental.json",{})
    diario=raiz/"_controle/envios-api.json"
    if not due(cfg,auditoria,diario.stat().st_mtime if diario.is_file() else 0,datetime.now().astimezone()):return 0
    # Não executar se a app está aberta; o monitor do servidor cuida da fila.
    proc=subprocess.run(["/usr/bin/pgrep","-x","BiblioPreparador"],capture_output=True)
    if proc.returncode!=1:return 0
    if ler(ferramentas/"app-versao.json",{}).get("versao_app")!="0.2.6":return 0
    v=root/"packaging/macos/verificar_motor.py"
    comp=subprocess.run([sys.executable,"-B",str(v),str(ferramentas),"--comparar",str(ferramentas)],
                        capture_output=True,timeout=60)
    if comp.returncode:return 2
    runtime=root/"backups/ambiente/runtime"
    env=dict(os.environ,PYTHONPYCACHEPREFIX="/private/tmp/biblio-pycache",
        PYTHONNOUSERSITE="1",
        PYTHONPATH=str(runtime/"python/site-packages"),
        PATH=str(runtime/"poppler/distribuicao/bin")+":"+str(runtime/"cli")+":"+str(pathlib.Path.home()/".local/bin")+":/usr/bin:/bin:/usr/sbin:/sbin",
        BIBLIO_RCLONE=str(runtime/"cli/rclone"),
        DYLD_FALLBACK_LIBRARY_PATH=str(runtime/"poppler/distribuicao/lib"))
    # A CLI usa a mesma trava operacional da app. O LaunchAgent só executa
    # uma instância por vez. Se surgir trabalho concorrente, aguarda o próximo tick.
    return subprocess.run([sys.executable,"-B",str(ferramentas/"via_expressa_limpeza.py"),
        "conferir_todos_lotes","--raiz",str(raiz),"--origem",cfg["limpeza_base"],
        "--catalogo",cfg["limpeza_catalogo"]],env=env,cwd=ferramentas).returncode

if __name__=="__main__":
    try:sys.exit(executar())
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        print("Conferência diária pendente; tente na próxima janela:",str(exc)[:200],flush=True)
        sys.exit(2)
