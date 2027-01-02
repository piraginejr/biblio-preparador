"""Entrada interna do runtime Windows. Não utiliza Python global."""
import argparse
import json
import os
import platform
import runpy
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from transacao import install, rollback, read_current, digest, signed_manifest, atomic_json
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"distribuicao"))
from contrato_runtime import diagnostico_windows, ambiente_windows

def roots(pilot):
    if os.name!="nt" or platform.machine().lower() not in ("amd64","x86_64"):
        raise RuntimeError("Esta distribuição exige Windows x64 nativo")
    return Path(os.environ["LOCALAPPDATA"])/("Biblio Preparador Piloto" if pilot else "Biblio Preparador")

@contextmanager
def gate(root):
    import msvcrt
    root.mkdir(parents=True,exist_ok=True)
    # Byte zero: exclusão mútua entre atualizador e servidor. Mantido até sair.
    with (root/"update.lock").open("a+b") as f:
        f.seek(0,2)
        if f.tell()==0: f.write(b"0"); f.flush()
        f.seek(0)
        try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: raise RuntimeError("Motor em uso ou atualização em execução; tente depois")
        try: yield
        finally:
            f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def settings(root):
    d=json.loads((root/"distribuicao.json").read_bytes())
    key=(root/"ancora.xml").read_bytes()
    return d, key

def start(root,pilot,*,abrir_browser=True):
    with gate(root):
        d,key=settings(root)
        state=read_current(root)
        if not state: raise ValueError("sem versão ativa")
        slot=root/"versoes"/state["slot"]
        if Path(__file__).resolve().parent.parent != slot.resolve():
            raise RuntimeError("A versão mudou antes de abrir. Reabra o motor pelo atalho.")
        m=signed_manifest((slot/"release.json").read_bytes(),(slot/"release.sig").read_bytes(),key,d["fingerprint"],pilot)
        if slot.name!=m["versao"]+"-"+m["sha256"]: raise ValueError("slot divergente")
        motor=slot/"motor/99-FERRAMENTAS"
        # Código e runtime verificados integralmente na instalação; verificar novamente
        # o código antes de lançar. Arquivos de dados não ficam no slot.
        for p,h in m["arquivos"].items():
            if p.startswith(("motor/","installer/")) and digest(slot/p)!=h: raise ValueError("código divergente")
        home=Path(os.environ["USERPROFILE"])
        env=ambiente_windows(slot,home)
        for name in ("APPDATA","LOCALAPPDATA","TEMP","TMP","USERDOMAIN","USERNAME"):
            if name in os.environ: env[name]=os.environ[name]
        if pilot:
            safe=root/"perfil-teste"; (safe/"Temp").mkdir(parents=True,exist_ok=True)
            env=ambiente_windows(slot,safe)
            # Perfil piloto próprio e servidor somente leitura, sem monitor.
            data=root/"dados/livros"; data.mkdir(parents=True,exist_ok=True)
            memories=root/"dados/memorias"; memories.mkdir(exist_ok=True)
            env["BIBLIO_MEMORIAS_DIR"]=str(memories)
            env["BIBLIO_PILOTO_SEM_REDE"]="1"
            os.environ.clear();os.environ.update(env)
            sys.dont_write_bytecode=True
            from piloto_local import abrir
            return abrir(motor,data,abrir_browser=abrir_browser)
        data=root/"dados/livros"; data.mkdir(parents=True,exist_ok=True)
        memories=root/"dados/memorias"; memories.mkdir(exist_ok=True)
        env["BIBLIO_MEMORIAS_DIR"]=str(memories)
        os.environ.clear(); os.environ.update(env)
        sys.dont_write_bytecode=True; sys.path.insert(0,str(motor))
        sys.argv=[str(motor/"biblio_app_visual.py"),"--raiz",str(data),"--abrir"]
        runpy.run_path(sys.argv[0],run_name="__main__")
        return {"estado":"encerrado"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("acao",choices=["instalar","atualizar","reverter","abrir","diagnostico"])
    p.add_argument("--ensaio",action="store_true")
    p.add_argument("--sem-abrir",action="store_true")
    p.add_argument("--canal",type=Path); p.add_argument("--chave",type=Path); p.add_argument("--fingerprint")
    a=p.parse_args(); root=roots(a.ensaio)
    if a.acao=="instalar":
        if not (a.canal and a.chave and a.fingerprint): p.error("canal, chave e fingerprint obrigatórios")
        key=a.chave.read_bytes()
        if (root/"distribuicao.json").exists():
            d,old=settings(root)
            if old!=key or d["fingerprint"]!=a.fingerprint or Path(d["canal"]).resolve()!=a.canal.resolve(): raise ValueError("âncora/canal existente não pode ser alterado pelo instalador")
        result=install(root,a.canal,key,a.fingerprint,a.ensaio,gate,diagnostico_windows)
        # A falha neste estágio não altera dados, mas exige repetir o bootstrap.
        root.mkdir(parents=True,exist_ok=True)
        (root/"ancora.xml").write_bytes(key)
        atomic_json(root/"distribuicao.json",{"canal":str(a.canal.resolve()),"fingerprint":a.fingerprint,"ensaio":a.ensaio})
    elif a.acao in ("atualizar","reverter"):
        d,key=settings(root)
        result=(install(root,Path(d["canal"]),key,d["fingerprint"],a.ensaio,gate,diagnostico_windows)
                if a.acao=="atualizar" else rollback(root,key,d["fingerprint"],a.ensaio,gate,diagnostico_windows))
    elif a.acao=="abrir": result=start(root,a.ensaio,abrir_browser=not a.sem_abrir)
    else:
        st=read_current(root)
        result=diagnostico_windows(root/"versoes"/st["slot"])
    print(json.dumps(result,ensure_ascii=False))
    return 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as e:
        print("ATENÇÃO: "+str(e),file=sys.stderr); raise SystemExit(2)
