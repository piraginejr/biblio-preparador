#!/usr/bin/env python3
"""Instalador/atualizador Mac version-aware. Nunca escreve no acervo.
Só aceita release operacional assinada. Modo automático aguarda app fechado.
"""
import argparse
import fcntl
import hashlib
import json
import os
import platform
import plistlib
import re
import shutil
import stat
import time
import urllib.request
import subprocess
import sys
import tempfile
import uuid
import zipfile
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path

import instalar_candidato_025 as base
from preservar_memorias_biblio import MEMORIAS, preservar_memorias
import runtime_gerenciado as runtime
import ambiente_biblio

APP = "Biblio Preparador.app"
BUNDLE = "br.org.pibcuritiba.biblio-preparador"
VERSION = 2
MAX_BYTES = 4 * 1024**3
PACKAGE = base.PACKAGE


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError("Versão desconhecida")
    return tuple(map(int, value.split(".")))


def app_version(app):
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != BUNDLE:
        raise ValueError("Aplicativo não reconhecido")
    v = info["CFBundleShortVersionString"]
    version(v)
    return v


def guarded(app):
    return plistlib.loads((app/"Contents/Info.plist").read_bytes()).get("BiblioUpdateGateVersion")==1


def runtime_declarado(app):
    return plistlib.loads((app/"Contents/Info.plist").read_bytes()).get("BiblioRuntimeID")


def verificar_auxiliares(app, tools):
    info = plistlib.loads((app/"Contents/Info.plist").read_bytes())
    for name, field in (("vision-ocr", "BiblioVisionOcrSHA256"),
                        ("vision-barcode", "BiblioVisionBarcodeSHA256")):
        path = tools/name
        secure_file(path)
        if not os.access(path, os.X_OK) or sha(path) != info.get(field):
            raise ValueError("Auxiliar nativo divergente: " + name)


def tree_hash(path):
    """Inventário do backup: inclui links como links, não segue destinos."""
    result = {}
    for p in sorted(path.rglob("*")):
        rel = str(p.relative_to(path))
        if p.is_symlink():
            result[rel] = ["link", os.readlink(p)]
        elif p.is_file():
            result[rel] = ["file", sha(p)]
        elif p.is_dir():
            result[rel] = ["dir"]
        else:
            raise ValueError("Objeto não reconhecido no inventário")
    return result


def verify_motor(path, digest):
    data = json.loads((path / "versao-motor.json").read_bytes())
    files = {str(p.relative_to(path)): sha(p) for p in sorted(path.rglob("*"))
             if p.is_file() and "__pycache__" not in p.parts and
             p.name not in set(MEMORIAS) | {"versao-motor.json"} and
             (p.suffix in {".py", ".json", ".swift", ".sh", ".command"} or
              p.name == "SectigoPublicServerAuthenticationCADVR36.pem")}
    actual = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    if not files or data.get("arquivos") != files or data.get("versao") != actual or actual != digest:
        raise ValueError("Manifesto do motor divergente")


def secure_file(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("Arquivo necessário inexistente ou link: " + path.name)


def signed_release(channel, key, fingerprint, staging, arch):
    # Cópia local antes de verificar: o canal sincronizado pode mudar no meio.
    for p in (key, channel/"release.json", channel/"release.sig"):
        secure_file(p)
    shutil.copyfile(key,staging/"trusted.pem")
    if sha(staging/"trusted.pem") != fingerprint or not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
        raise ValueError("Chave pública não corresponde à identidade cadastrada")
    for n, limit in (("release.json", 65536), ("release.sig", 16384)):
        if (channel/n).stat().st_size > limit:
            raise ValueError("Manifesto/assinatura muito grande")
        shutil.copyfile(channel/n, staging/n)
    subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", str(staging/"trusted.pem"),
                    "-signature", str(staging/"release.sig"), str(staging/"release.json")],
                   check=True, capture_output=True, timeout=15)
    m = json.loads((staging/"release.json").read_bytes())
    if (m.get("formato") != 1 or m.get("canal") != "operacional" or
            m.get("homologado") is not True or m.get("plataforma") != "macos" or
            not isinstance(m.get("arquiteturas"),list) or arch not in m["arquiteturas"] or
            not isinstance(m.get("min_atualizador"), int) or
            not 1 <= m["min_atualizador"] <= VERSION or
            m.get("estrategia_dados") != "preservar_sem_migracao"):
        raise ValueError("Release não autorizada/compatível")
    version(m["versao"])
    sources=m.get("origens")
    if not isinstance(sources, list) or any(version(s) >= version(m["versao"]) for s in sources):
        raise ValueError("Compatibilidade de versões inválida")
    if not isinstance(m.get("primeira_instalacao"), bool):
        raise ValueError("Compatibilidade de primeira instalação não informada")
    if not re.fullmatch(r"[a-f0-9]{64}", m["motor_sha256"]):
        raise ValueError("Hash de motor inválido")
    # Âncora = referência instalada e confirmada, nunca pacote instalável.
    # Permite ativar o agente sem fingir que há uma release futura aprovada.
    if m.get("tipo")=="ancora":
        if sources or m["primeira_instalacao"] or any(k in m for k in ("arquivo","bytes","sha256")):
            raise ValueError("Âncora não pode conter instalação")
        if not re.fullmatch(r"[a-f0-9]{64}",m["executavel_sha256"]):
            raise ValueError("Hash de executável inválido")
        return m,None
    if "runtime" in m:
        if m["min_atualizador"] < 2:
            raise ValueError("Release com runtime exige atualizador v2")
        runtime.validar(m["runtime"], alvo={"sistema": "Darwin", "arquitetura": arch})
    if m.get("tipo","release")!="release" or not re.fullmatch(r"[a-f0-9]{64}",m["sha256"]):
        raise ValueError("Tipo ou hash de pacote inválido")
    name=m["arquivo"]
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9._-]+\.zip", name):
        raise ValueError("Nome de pacote inválido")
    if not isinstance(m["bytes"],int) or not 0 < m["bytes"] <= MAX_BYTES:
        raise ValueError("Tamanho inválido")
    p=channel/name
    secure_file(p)
    if p.stat().st_size != m["bytes"] or shutil.disk_usage(staging).free < m["bytes"]*3:
        raise ValueError("Pacote incompleto ou espaço insuficiente")
    target=staging/name
    with p.open("rb") as src,target.open("xb") as dst:
        remaining=m["bytes"]
        while remaining:
            block=src.read(min(1024*1024,remaining))
            if not block:
                raise ValueError("Cópia interrompida")
            dst.write(block)
            remaining-=len(block)
        if src.read(1):
            raise ValueError("Pacote mudou durante a cópia")
    if sha(target) != m["sha256"]:
        raise ValueError("SHA-256 do pacote divergente")
    return m,target


def extract(archive, dest):
    dest.mkdir()
    seen=set()
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        total=sum(x.file_size for x in entries)
        if len(entries)>20000 or total>MAX_BYTES or total*2>shutil.disk_usage(dest).free:
            raise ValueError("Pacote supera limites de extração")
        for x in entries:
            parts=x.filename.rstrip("/").split("/")
            if (not parts or parts[0]!=APP or any(p in ("",".","..") or "\\" in p or "\x00" in p for p in parts)):
                raise ValueError("Caminho proibido no pacote")
            fold="/".join(parts).casefold()
            if fold in seen:
                raise ValueError("Caminho duplicado no pacote")
            seen.add(fold)
            mode=x.external_attr>>16
            if stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR):
                raise ValueError("Links e dispositivos não permitidos no pacote")
            target=dest.joinpath(*parts)
            if x.is_dir():
                target.mkdir(parents=True,exist_ok=True)
            else:
                target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(x) as src,target.open("xb") as dst:
                    shutil.copyfileobj(src,dst)
                target.chmod(0o755 if mode & 0o111 else 0o644)
    return dest/APP


def atomic_json(path,value):
    fd,temp=tempfile.mkstemp(dir=path.parent,prefix=".registro-")
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(value,f,ensure_ascii=False,indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp,path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def sync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def exclusive(p, create=True):
    if p.is_symlink():
        raise ValueError("Trava é link")
    with p.open("a+b" if create else "rb") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def data_inventory(livros):
    # PDFs e outros arquivos intactos: registrar nome e tamanho; conteúdo de
    # metadados/diários integralmente conferido. Nenhuma gravação em livros.
    result={}
    if livros.exists():
        for p in sorted(livros.rglob("*")):
            key=str(p.relative_to(livros))
            if p.is_symlink():
                result[key]=["link",os.readlink(p)]
            elif p.is_file():
                result[key]=[p.stat().st_size,sha(p) if p.suffix.lower() in
                             {".json",".jsonl",".csv",".tsv",".md",".txt",".sqlite",".db",".yaml",".yml",".xml"} else None]
    return result


def confirm_closed():
    if not base.process_closed():
        raise RuntimeError("Aguardando fechamento normal do Biblio; nada alterado")


def probe(candidate, python, runtime_root=None):
    # Servidor descartável, sem credenciais, filas, acervo ou monitor de IA.
    # Usa as rotas reais do servidor, sem chamar main/monitorar_retentativas.
    with tempfile.TemporaryDirectory(prefix="biblio-probe-") as td:
        env={"HOME":td,"PATH":"/usr/bin:/bin:/usr/sbin:/sbin",
             "PYTHONNOUSERSITE":"1","PYTHONDONTWRITEBYTECODE":"1",
             "PYTHONPYCACHEPREFIX":td+"/cache","BIBLIO_CLAUDE":"0","BIBLIO_APPLE":"0"}
        if runtime_root is not None:
            env.update(runtime.ambiente_execucao(runtime_root, Path(td)))
        code=(
            "import pathlib,sys; import biblio_app_visual as m; "
            "m.Handler.raiz=pathlib.Path(sys.argv[1]); "
            "m.svc.inicializar_biblioteca(m.Handler.raiz); "
            "s=m.ThreadingHTTPServer(('127.0.0.1',0),m.Handler); "
            "print(s.server_address[1],flush=True); s.serve_forever()"
        )
        import select
        with tempfile.TemporaryFile() as err:
            proc=subprocess.Popen([str(python),"-B","-c",code,td+"/livros"],
                    cwd=candidate/PACKAGE,env=env,stdout=subprocess.PIPE,stderr=err,text=True)
            try:
                if not select.select([proc.stdout],[],[],30)[0]:
                    raise RuntimeError("Servidor isolado sem resposta")
                # inicialização pode imprimir mensagens; PORTA é a última linha numérica.
                deadline=time.monotonic()+30
                while time.monotonic()<deadline:
                    line=proc.stdout.readline().strip()
                    if line.isdigit():
                        port=int(line)
                        break
                    if proc.poll() is not None or not line:
                        raise RuntimeError("Falha de inicialização isolada")
                else:
                    raise RuntimeError("Porta do teste isolado não identificada")
                with urllib.request.urlopen("http://127.0.0.1:"+str(port)+"/api/health",timeout=5) as resp:
                    h=json.load(resp)
                if h.get("versao_app")!=app_version(candidate) or h.get("ocupado") or h.get("app")!="biblio-preparador-visual":
                    raise RuntimeError("Saúde isolada divergente")
                return h["versao_motor"]
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.wait()


def safe_dir(p):
    if p.is_symlink() or (p.exists() and not p.is_dir()):
        raise ValueError("Diretório não reconhecido: "+p.name)


def restore(tx,app,active):
    # Recupera somente código. NUNCA restaura/retrocede livros e cadastros.
    id=tx["id"]
    if not re.fullmatch(r"[a-f0-9]{16}",id):
        raise ValueError("ID de transação inválido")
    expected={"app_old":app.with_name(".biblio-anterior-"+id+".app"),
              "app_stage":app.with_name(".biblio-novo-"+id+".app"),
              "tools_old":active.with_name(".ferramentas-anteriores-"+id),
              "tools_stage":active.with_name(".ferramentas-novas-"+id)}
    if any(Path(tx[k])!=v or v.is_symlink() for k,v in expected.items()):
        raise ValueError("Caminho de recuperação inválido")
    for dest,old,stage,had in ((active,Path(tx["tools_old"]),Path(tx["tools_stage"]),tx["had_tools"]),
                              (app,Path(tx["app_old"]),Path(tx["app_stage"]),tx["had_app"])):
        if old.exists():
            if dest.exists():
                if stage.exists():
                    raise RuntimeError("Conflito na recuperação; preservar todas as cópias")
                dest.rename(stage)
            old.rename(dest)
            sync_dir(dest.parent)
        elif not had and dest.exists() and not stage.exists():
            dest.rename(stage)
            sync_dir(dest.parent)
        elif had and not dest.exists():
            raise RuntimeError("Cópia anterior ausente; intervenção necessária")


def update(channel,key,fingerprint,app,support,state,python,*,apply=True,require_guard=True,
           closed=confirm_closed,probe_fn=probe,arch=None,runtime_fn=runtime.instalar):
    if arch is None:
        if platform.system()!="Darwin":
            raise RuntimeError("Adaptador Windows ainda não homologado")
        arch=platform.machine()
    active=support/"99-FERRAMENTAS"
    livros=support/"livros"
    for p in (app,support,active,livros,state):
        safe_dir(p)
    state.mkdir(mode=0o700,parents=True,exist_ok=True)
    with exclusive(state/"atualizador.lock"):
        journal=state/"transacao.json"
        if journal.exists():
            tx=json.loads(journal.read_bytes())
            closed()
            lock=livros/"_controle/processamento.lock"
            with (exclusive(lock,False) if lock.exists() else nullcontext()):
                closed()
                restore(tx,app,active)
                journal.unlink()
                sync_dir(state)
            return {"estado":"recuperado_apos_interrupcao","transacao":tx["id"]}
        old=app_version(app) if app.exists() else None
        for receipt_path in sorted(state.glob("preservado-*/recibo.json")):
            r=json.loads(receipt_path.read_bytes())
            if r.get("estado")=="instalado_saude_real_pendente" and r.get("destino")==old:
                h=base.health() if arch==platform.machine() else {}
                if (r.get("runtime_id") and h.get("versao_app")==old
                        and h.get("versao_motor")==r["runtime_id"]):
                    verify_motor(active,r["motor_sha256"])
                    verify_motor(app/PACKAGE,r["motor_sha256"])
                    r["estado"]="instalado_saude_real_confirmada"
                    atomic_json(receipt_path,r)
                else:
                    return {"estado":"aguardando_primeira_abertura_verificada","versao":old}
        if bool(old)!=active.exists() or (old is None and livros.exists() and any(livros.iterdir())):
            raise ValueError("Instalação parcial/estado órfão; não sobrescrever")
        with tempfile.TemporaryDirectory(dir=state,prefix="download-") as td:
            staging=Path(td)
            m,archive=signed_release(channel,key,fingerprint,staging,arch)
            if m.get("tipo")=="ancora":
                if old==m["versao"]:
                    verify_motor(app/PACKAGE,m["motor_sha256"])
                    verify_motor(active,m["motor_sha256"])
                    if sha(app/"Contents/MacOS/BiblioPreparador")!=m["executavel_sha256"]:
                        raise ValueError("Executável atual divergente da âncora")
                    return {"estado":"ancora_verificada_sem_atualizacao","versao":old}
                return {"estado":"aguardando_release_operacional","versao":old,"ancora":m["versao"]}
            if old and version(old)>=version(m["versao"]):
                return {"estado":"atualizado_ou_mais_novo","versao":old}
            if (old is None and not m["primeira_instalacao"]) or (old and old not in m["origens"]):
                raise ValueError("Versão de origem não homologada para esta release")
            candidate=extract(archive,staging/"extraido")
            if app_version(candidate)!=m["versao"] or not os.access(candidate/"Contents/MacOS/BiblioPreparador",os.X_OK):
                raise ValueError("Bundle inválido")
            verify_motor(candidate/PACKAGE,m["motor_sha256"])
            runtime_spec = m.get("runtime")
            expected_runtime = runtime.validar(runtime_spec) if runtime_spec is not None else None
            if runtime_declarado(candidate) != expected_runtime:
                raise ValueError("Runtime assinado não corresponde ao launcher")
            if apply and require_guard and old and not guarded(app):
                return {"estado":"migracao_inicial_manual_necessaria","origem":old,"destino":m["versao"]}
            if apply and not guarded(candidate):
                raise ValueError("Release sem trava de abertura compartilhada")
            if apply:
                closed()
            provas_runtime = None
            if runtime_spec is not None:
                verificar_auxiliares(candidate, candidate/PACKAGE)
                store = support.parent/"runtime-gerenciado" if apply else staging/"runtime-prova"
                runtime_root = runtime_fn(runtime_spec, channel, store)
                provas_runtime = runtime.verificar_ferramentas(runtime_root, candidate/PACKAGE)
                runtime_id = probe_fn(candidate, runtime_root/runtime.EXECUTAVEIS["python"], runtime_root)
            else:
                runtime_id = probe_fn(candidate,python)
            if not apply:
                return {"estado":"pacote_verificado_sem_instalacao","origem":old,"destino":m["versao"],
                        "runtime_gerenciado":expected_runtime,"provas_runtime":provas_runtime}
            closed()
            # No legacy lock: only proceed after confirmed closed. Never create
            # a lock within the existing collection merely to update.
            lock=livros/"_controle/processamento.lock"
            if lock.is_symlink():
                raise ValueError("Trava operacional é link")
            with (exclusive(lock,False) if lock.exists() else nullcontext()):
                closed()
                app.parent.mkdir(parents=True,exist_ok=True)
                support.mkdir(parents=True,exist_ok=True)
                id=uuid.uuid4().hex[:16]
                backup=state/("preservado-"+id)
                backup.mkdir(mode=0o700)
                before=data_inventory(livros)
                # No unknown actively-used data silently discarded. Old
                # source files, generated OCR and cache remain in full backup.
                if old:
                    for p in active.rglob("*"):
                        if p.is_file() and not (candidate/PACKAGE/p.relative_to(active)).exists():
                            if (p.name!="vision-ocr" and "__pycache__" not in p.parts and
                                p.suffix not in {".py",".swift",".sh",".command",".md"}):
                                raise ValueError("Arquivo local não migrado; intervenção necessária: "+p.name)
                    for src,dst in ((app,backup/APP),(active,backup/"99-FERRAMENTAS")):
                        shutil.copytree(src,dst,symlinks=True)
                        if tree_hash(src)!=tree_hash(dst):
                            raise RuntimeError("Backup de código divergente")
                atomic_json(backup/"acervo-inventario.json",before)
                for rel,info in before.items():
                    if isinstance(info[0],int) and info[1]:
                        target=backup/"estado-preservado"/rel
                        target.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copy2(livros/rel,target)
                        if sha(target)!=info[1]:
                            raise RuntimeError("Backup de metadados divergente")
                ap=app.with_name(".biblio-novo-"+id+".app")
                ao=app.with_name(".biblio-anterior-"+id+".app")
                tp=active.with_name(".ferramentas-novas-"+id)
                to=active.with_name(".ferramentas-anteriores-"+id)
                tx={"id":id,"app_old":str(ao),"app_stage":str(ap),
                    "tools_old":str(to),"tools_stage":str(tp),"had_app":bool(old),
                    "had_tools":bool(old),"origem":old,"destino":m["versao"],"backup":str(backup)}
                # Stage in same filesystem; journal before any active rename.
                shutil.copytree(candidate,ap,symlinks=False)
                shutil.copytree(candidate/PACKAGE,tp)
                memories=preservar_memorias(active,tp) if old else {}
                verify_motor(ap/PACKAGE,m["motor_sha256"])
                verify_motor(tp,m["motor_sha256"])
                atomic_json(journal,tx)
                try:
                    closed()
                    if old:
                        app.rename(ao)
                        sync_dir(app.parent)
                    ap.rename(app)
                    sync_dir(app.parent)
                    if old:
                        active.rename(to)
                        sync_dir(active.parent)
                    tp.rename(active)
                    sync_dir(active.parent)
                    verify_motor(active,m["motor_sha256"])
                    verify_motor(app/PACKAGE,m["motor_sha256"])
                    if expected_runtime is not None:
                        verificar_auxiliares(app, active)
                    if data_inventory(livros)!=before:
                        raise RuntimeError("Acervo mudou durante a troca")
                    closed()
                    receipt={"estado":"instalado_saude_real_pendente","origem":old,
                             "destino":m["versao"],"motor_sha256":m["motor_sha256"],"runtime_id":runtime_id,
                             "runtime_gerenciado":expected_runtime,
                             "provas_runtime":provas_runtime,
                             "memorias":memories,"arquivos_estado":len(before),"backup":str(backup),
                             "data":datetime.now().astimezone().isoformat()}
                    atomic_json(backup/"recibo.json",receipt)
                except BaseException:
                    closed()
                    restore(tx,app,active)
                    journal.unlink()
                    sync_dir(state)
                    raise
                # Transaction completed; old raw directories retained as
                # additional safety copies until retention/health confirmation.
                journal.unlink()
                sync_dir(state)
                return receipt


def register_agent(channel,key,fingerprint,app,support,state,python,home,*,runner=subprocess.run):
    # Valida assinatura e âncora/release; nunca instala durante cadastro.
    result=update(channel,key,fingerprint,app,support,state,python,apply=False)
    if result["estado"] not in ("pacote_verificado_sem_instalacao","ancora_verificada_sem_atualizacao",
                               "aguardando_release_operacional","atualizado_ou_mais_novo"):
        raise RuntimeError("Canal não validado para cadastro: "+result["estado"])
    agent_dir=home/"Library/LaunchAgents"
    agent_dir.mkdir(parents=True,exist_ok=True)
    entry=agent_dir/"br.org.pibcuritiba.biblio.atualizador.plist"
    state.mkdir(mode=0o700,parents=True,exist_ok=True)
    enrolled=state/"chave-publica.pem"
    args=[str(python),"-B",str(state/Path(__file__).name),"automatico","--canal",
          str(channel.resolve()),"--chave",str(enrolled),"--fingerprint",fingerprint,
          "--python",str(python)]
    label="br.org.pibcuritiba.biblio.atualizador"
    plist={"Label":label,"ProgramArguments":args,"StartInterval":900,"RunAtLoad":True,
           "StandardOutPath":str(state/"atualizador.log"),
           "StandardErrorPath":str(state/"atualizador-erros.log")}
    if entry.exists() and (entry.is_symlink() or plistlib.loads(entry.read_bytes())!=plist):
        raise RuntimeError("Agente existente divergente; não substituir")
    # Reexecução idempotente após falha de bootstrap; chave fixada nunca muda.
    pairs=[(Path(__file__),state/Path(__file__).name),
           (Path(base.__file__),state/Path(base.__file__).name),
           (Path(runtime.__file__),state/Path(runtime.__file__).name),
           (Path(ambiente_biblio.__file__),state/Path(ambiente_biblio.__file__).name),
           (Path(__file__).with_name("preservar_memorias_biblio.py"),state/"preservar_memorias_biblio.py"),
           (key,enrolled)]
    with exclusive(state/"atualizador.lock"):
        for src,dst in pairs:
            if dst.exists():
                if dst.is_symlink() or sha(src)!=sha(dst):
                    raise RuntimeError("Componente cadastrado divergente: "+dst.name)
            else:
                with dst.open("xb") as out,src.open("rb") as inp:
                    shutil.copyfileobj(inp,out)
                dst.chmod(0o600)
        if sha(enrolled)!=fingerprint:
            raise RuntimeError("Chave cadastrada não confere")
        if not entry.exists():
            with entry.open("xb") as f: plistlib.dump(plist,f)
            entry.chmod(0o600)
    target="gui/"+str(os.getuid())+"/"+label
    if runner(["/bin/launchctl","print",target],capture_output=True).returncode!=0:
        runner(["/bin/launchctl","bootstrap","gui/"+str(os.getuid()),str(entry)],check=True)
    runner(["/bin/launchctl","print",target],check=True,capture_output=True)
    report={"estado":"agente_registrado_confirmado","canal":str(channel.resolve()),
            "fingerprint_chave_publica":fingerprint,"intervalo_segundos":900,
            "verificacao":result,"data":datetime.now().astimezone().isoformat()}
    atomic_json(state/"ativacao.json",report)
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("acao",choices=["inventariar","conferir","instalar","automatico","recuperar","configurar"])
    ap.add_argument("--canal",type=Path)
    ap.add_argument("--chave",type=Path)
    ap.add_argument("--fingerprint")
    ap.add_argument("--python",type=Path,default=Path(sys.executable))
    a=ap.parse_args()
    home=Path.home()
    app=home/"Applications"/APP
    support=home/"Library/Application Support/Biblio Preparador/revista"
    state=support.parent/"atualizador"
    if platform.system()!="Darwin":
        raise RuntimeError("Windows: adaptador e runtime ainda não homologados")
    if a.acao=="inventariar":
        try:
            fechado=base.process_closed()
        except (OSError,RuntimeError):
            fechado=None
        print(json.dumps({"versao":app_version(app) if app.exists() else None,
                          "app":str(app),"suporte":str(support),"arquitetura":platform.machine(),
                          "python":str(a.python),"motor_fechado":fechado},ensure_ascii=False))
        return
    if a.acao=="recuperar":
        with exclusive(state/"atualizador.lock"):
            confirm_closed()
            p=state/"transacao.json"
            tx=json.loads(p.read_bytes())
            lock=support/"livros/_controle/processamento.lock"
            with (exclusive(lock,False) if lock.exists() else nullcontext()):
                confirm_closed()
                restore(tx,app,support/"99-FERRAMENTAS")
                p.unlink()
                sync_dir(state)
            print("Código anterior recuperado; acervo intocado.")
        return
    if a.acao=="configurar":
        if not all((a.canal,a.chave,a.fingerprint)):
            ap.error("Informe canal operacional, chave pública e fingerprint confirmado")
        result=register_agent(a.canal,a.chave,a.fingerprint,app,support,state,a.python,home)
        print(json.dumps(result,ensure_ascii=False))
        return
    if not all((a.canal,a.chave,a.fingerprint)):
        ap.error("Informe canal operacional, chave pública e fingerprint confirmado")
    if a.acao=="instalar":
        # Consentimento para fechar o legado e não o abrir durante a troca.
        if input("Feche o Biblio e não o abra até a conclusão. Digite INSTALAR: ").strip()!="INSTALAR":
            raise RuntimeError("Migração cancelada")
    print(json.dumps(update(a.canal,a.chave,a.fingerprint,app,support,state,a.python,
                            apply=a.acao in ("automatico","instalar"),
                            require_guard=a.acao!="instalar"),ensure_ascii=False))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("ATENÇÃO:",str(exc),file=sys.stderr)
        sys.exit(2)
