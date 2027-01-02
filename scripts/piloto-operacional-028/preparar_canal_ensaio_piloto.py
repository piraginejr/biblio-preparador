#!/usr/bin/env python3
"""Prepara somente canal efêmero de PRIMEIRA instalação, em usuário Mac dedicado.
Não instala, não registra agente, não consulta API/Drive e não publica release.
Uso: python3 -B preparar_canal_ensaio_piloto.py PACOTE_PILOTO BACKUPS_CAMADAS
"""
import json
import os
from pathlib import Path
import platform
import pwd
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile

import atualizador_universal as u

MOTOR = "6a95ed791f045767adc79f253bcdaa08f866c6873b27106e97e583a14df9f85d"
EXECUTAVEL = "a5bffd781e0c7b128a1f29df012c844ea2c37011b0a018c59806fc42e9fb3410"
RUNTIME = "84c6aacffa5af529bb2e118c969041c4b5d6859eafe642654c5501fbb23b67ca"

def verificar_usuario(home, *, porta=True):
    if home != Path(pwd.getpwuid(os.getuid()).pw_dir).resolve() or os.getuid() == 0:
        raise ValueError("HOME não corresponde a usuário macOS dedicado")
    for p in (home/"Applications"/u.APP, home/"Library/Application Support/Biblio Preparador"):
        if p.exists() or p.is_symlink():
            raise ValueError("Instalação ou suporte anterior neste usuário; não sobrescrever")
    if porta:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", 65087))
            except OSError as e:
                raise ValueError("Porta do motor ocupada; não abrir piloto") from e

def main():
    if len(sys.argv)!=3 or platform.system()!="Darwin" or platform.machine()!="arm64":
        raise ValueError("Usar somente em Apple Silicon dedicado: PACOTE_PILOTO BACKUPS_CAMADAS")
    pilot,layers=map(lambda x:Path(x).resolve(),sys.argv[1:])
    home=Path.home().resolve()
    verificar_usuario(home)
    app=pilot/"build-verificado"/u.APP
    spec=json.loads(next(pilot.glob("piloto2/*/runtime.json")).read_bytes())
    if u.app_version(app)!="0.2.8" or not u.guarded(app) or u.runtime.validar(spec)!=RUNTIME or u.runtime_declarado(app)!=RUNTIME:
        raise ValueError("Candidato/runtime/guarda incorretos")
    u.verify_motor(app/u.PACKAGE,MOTOR)
    u.verificar_auxiliares(app,app/u.PACKAGE)
    if u.sha(app/"Contents/MacOS/BiblioPreparador")!=EXECUTAVEL:
        raise ValueError("Launcher divergente")
    if any(p.is_file() or p.is_symlink() for p in (app/u.PACKAGE.parent/"livros").rglob("*")):
        raise ValueError("Pacote contém dados: abortado")
    # Confirmar as camadas antes de criar o canal. Não copiar credenciais.
    for v in spec["camadas"].values():
        p=layers/v["arquivo"]
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=v["bytes"] or u.sha(p)!=v["sha256"]:
            raise ValueError("Camada ausente ou divergente: "+v["arquivo"])
    if shutil.disk_usage("/private/tmp").free < 10*1024**3:
        raise ValueError("Menos de 10 GiB livres para o ensaio")
    work=Path(tempfile.mkdtemp(prefix="biblio-piloto-ensaio-",dir="/private/tmp"))
    work.chmod(0o700)
    try:
        canal=work/"canal-local"; canal.mkdir(mode=0o700)
        key=work/"publica.pem"; private=work/"privada-descartavel.pem"
        subprocess.run(["/usr/bin/openssl","genrsa","-out",str(private),"2048"],check=True,capture_output=True)
        subprocess.run(["/usr/bin/openssl","rsa","-in",str(private),"-pubout","-out",str(key)],check=True,capture_output=True)
        for v in spec["camadas"].values():
            src=layers/v["arquivo"]; dst=canal/src.name
            shutil.copyfile(src,dst)
            if u.sha(dst)!=v["sha256"]:
                raise ValueError("Cópia de camada divergente")
        archive=canal/"piloto-028.zip"
        with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED) as z:
            for p in sorted(app.rglob("*")):
                if p.is_symlink():
                    raise ValueError("Link inesperado no bundle")
                if p.is_file():
                    z.write(p,p.relative_to(app.parent))
        # O protocolo v2 exige estes campos para exercitar a verificação.
        # Esta assinatura local efêmera NÃO representa homologação.
        m={"formato":1,"canal":"operacional","homologado":True,"teste_local":True,
           "plataforma":"macos","arquiteturas":["arm64"],"min_atualizador":2,
           "estrategia_dados":"preservar_sem_migracao","versao":"0.2.8","origens":[],
           "primeira_instalacao":True,"arquivo":archive.name,"bytes":archive.stat().st_size,
           "sha256":u.sha(archive),"motor_sha256":MOTOR,"runtime":spec}
        (canal/"release.json").write_text(json.dumps(m))
        subprocess.run(["/usr/bin/openssl","dgst","-sha256","-sign",str(private),
                        "-out",str(canal/"release.sig"),str(canal/"release.json")],check=True,capture_output=True)
        private.unlink()
        verificar_usuario(home)
        report={"estado":"canal_efemero_de_teste_preparado","canal":str(canal),"chave_publica":str(key),
                "fingerprint":u.sha(key),"primeira_instalacao_apenas":True,"homologacao":False,
                "motor_sha256":MOTOR,"runtime":RUNTIME}
        print(json.dumps(report,ensure_ascii=False,indent=2))
    except BaseException:
        shutil.rmtree(work)
        raise

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("ATENÇÃO:",str(exc),file=sys.stderr); sys.exit(2)
