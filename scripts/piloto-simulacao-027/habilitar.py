"""Instala somente a proteção do lançador e o agente de ensaio local."""
import fcntl
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
import atualizar_simulacao as u

d = Path(__file__).resolve().parent
src = d / "instalar"
home = Path.home()
base = home / "Library/Application Support/Biblio Preparador/simulacao-026"
label = "br.org.pibcuritiba.biblio.simulacao-piloto-027"
plist = home / "Library/LaunchAgents" / (label + ".plist")
old = base / "abrir.py"
estado = base / "atualizacao-piloto"
if json.loads((d / "recibo-ensaio.json").read_bytes())["estado"] != "ensaio_aprovado":
    raise ValueError("Prova em cópia ainda não aprovada")
if not base.is_dir() or base.is_symlink() or estado.exists() or plist.exists():
    raise ValueError("Estado da estação ou agente não permite primeira habilitação")
if u.sha(old) != "72c5867101845f5866726151425a862bbfe7a78649952a2d60ea418b1c2f7bb8":
    raise ValueError("O launcher local mudou; não sobrescrever")
u.verificar_motor(base / "motor/99-FERRAMENTAS", "0.2.6")
os.umask(0o077)
with (base / "atualizacao.lock").open("a+b") as gate, (base / "simulacao.lock").open("a+b") as session:
    fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
    fcntl.flock(session, fcntl.LOCK_EX | fcntl.LOCK_NB)
    shutil.copytree(src / "atualizacao-piloto", estado)
    shutil.copy2(d / "recibo-ensaio.json", estado)
    shutil.copy2(old, estado / "abrir-026-original.py")
    for name in ("atualizar_simulacao.py", "preservar_memorias_biblio.py"):
        if (base / name).exists() or (base / name).is_symlink():
            raise ValueError("Arquivo já existente: " + name)
        shutil.copy2(src / name, base)
    fd, f = tempfile.mkstemp(prefix=".launcher-", dir=base)
    with os.fdopen(fd, "wb") as out:
        out.write((src / "abrir.py").read_bytes())
        out.flush()
        os.fsync(out.fileno())
    os.replace(f, old)
    u.sync_dir(base)
    config = {"Label": label, "StartInterval": 900, "RunAtLoad": True,
        "ProgramArguments": [str(base / "ambiente/operacional/bin/python3.12"), "-B", str(base / "atualizar_simulacao.py")],
        "EnvironmentVariables": {"PYTHONNOUSERSITE": "1", "PYTHONPYCACHEPREFIX": str(base / "cache")},
        "StandardOutPath": str(estado / "agente.log"), "StandardErrorPath": str(estado / "agente-erros.log")}
    with plist.open("xb") as out:
        plistlib.dump(config, out)
subprocess.run(["/bin/launchctl", "bootstrap", "gui/" + str(os.getuid()), str(plist)], check=True)
