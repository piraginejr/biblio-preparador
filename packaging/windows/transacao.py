"""Transação de distribuição Windows. Sem migração implícita do acervo.
O bootstrap nativo verifica o ZIP antes de iniciar o Python contido nele.
A transação revalida o mesmo ZIP e usa slots imutáveis e ponteiro atômico.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import uuid
import zipfile
from pathlib import Path
from contextlib import contextmanager
from xml.etree import ElementTree
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes

MAX_BYTES = 12 * 1024**3
MAX_FILES = 100000
HEX = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
SLOT = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+-[0-9a-f]{64}")
RESERVED = re.compile(r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?")

def digest(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def version(v):
    if not isinstance(v,str) or not VERSION.fullmatch(v): raise ValueError("versão inválida")
    return tuple(map(int,v.split(".")))

def nome_seguro(name):
    if not isinstance(name,str) or not name or len(name)>220: raise ValueError("caminho inválido")
    for part in name.split("/"):
        if not part or part in (".","..") or part[-1] in ". " or RESERVED.fullmatch(part) or any(ord(c)<32 or c in '\\:<>"|?*' for c in part):
            raise ValueError("caminho inseguro: "+name)
    return name

def signed_manifest(raw, sig, key, fingerprint, pilot):
    if not HEX.fullmatch(fingerprint) or hashlib.sha256(key).hexdigest()!=fingerprint:
        raise ValueError("chave não ancorada")
    if len(raw)>32*1024**2 or len(key)>10000 or b"<!" in key: raise ValueError("limite de manifesto/chave")
    x=ElementTree.fromstring(key)
    if x.tag!="RSAKeyValue" or [e.tag for e in x] != ["Modulus","Exponent"]: raise ValueError("chave inválida")
    n,e=(int.from_bytes(base64.b64decode(x.findtext(k),validate=True),"big") for k in ("Modulus","Exponent"))
    pub=rsa.RSAPublicNumbers(e,n).public_key()
    if pub.key_size<2048: raise ValueError("chave pequena")
    pub.verify(sig,raw,padding.PKCS1v15(),hashes.SHA256())
    m=json.loads(raw)
    if (m.get("formato"),m.get("plataforma"),m.get("arquitetura"),m.get("canal"),m.get("homologado")) != ("biblio-windows-1","windows","amd64","piloto" if pilot else "operacional",False if pilot else True):
        raise ValueError("canal/plataforma não homologados para este perfil")
    version(m["versao"])
    if m.get("atualizador_minimo")!=1 or not isinstance(m.get("primeira_instalacao"),bool): raise ValueError("contrato incompatível")
    if not isinstance(m["origens"],list): raise ValueError("origens inválidas")
    for v in m["origens"]: version(v)
    if m["arquivo"]!="payload.zip" or not HEX.fullmatch(m["sha256"]) or not 0<m["bytes"]<=MAX_BYTES: raise ValueError("arquivo inválido")
    files=m["arquivos"]
    if not isinstance(files,dict) or not 0<len(files)<=MAX_FILES: raise ValueError("inventário inválido")
    seen=set()
    for p,h in files.items():
        nome_seguro(p)
        if p.casefold() in seen or not HEX.fullmatch(h): raise ValueError("inventário divergente")
        seen.add(p.casefold())
    required={"runtime/python/python.exe","installer/transacao.py","installer/operacao.py","installer/piloto_local.py","installer/contrato_runtime.py","installer/Biblio.ps1","motor/99-FERRAMENTAS/biblio_app_visual.py","runtime/INVENTARIO.json"}
    if not required<=files.keys(): raise ValueError("componentes ausentes")
    return m

def extract_verified(archive, dest, m):
    if archive.stat().st_size!=m["bytes"] or digest(archive)!=m["sha256"]: raise ValueError("ZIP divergente")
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        if len(entries)!=len(m["arquivos"]) or sum(i.file_size for i in entries)>MAX_BYTES: raise ValueError("limite/inventário ZIP")
        names=set()
        for item in entries:
            name=nome_seguro(item.filename)
            mode=item.external_attr>>16
            if item.is_dir() or stat.S_IFMT(mode) not in (0,stat.S_IFREG) or item.flag_bits&1 or name.casefold() in names or name not in m["arquivos"]:
                raise ValueError("entrada ZIP inválida")
            names.add(name.casefold())
            p=dest.joinpath(*name.split("/")); p.parent.mkdir(parents=True,exist_ok=True)
            with z.open(item) as f,p.open("xb") as out: shutil.copyfileobj(f,out)
            if digest(p)!=m["arquivos"][name]: raise ValueError("arquivo divergente: "+name)
    if names!={n.casefold() for n in m["arquivos"]}: raise ValueError("inventário incompleto")

def read_current(root):
    p=root/"current.json"
    if not p.exists(): return None
    s=json.loads(p.read_bytes())
    if not SLOT.fullmatch(s["slot"]) or s["slot"].split("-")[0]!=s["versao"]: raise ValueError("ponteiro inválido")
    d=root/"versoes"/s["slot"]
    if not d.is_dir() or d.is_symlink(): raise ValueError("slot ausente")
    return s

def atomic_json(p,value):
    t=p.with_name(p.name+"."+uuid.uuid4().hex+".tmp")
    with t.open("x",encoding="utf-8") as f:
        json.dump(value,f,ensure_ascii=False,sort_keys=True); f.flush(); os.fsync(f.fileno())
    os.replace(t,p)

def install(root,channel,key,fingerprint,pilot,lock,probe,*,before_commit=lambda:None):
    root,channel=Path(root),Path(channel)
    raw=(channel/"release.json").read_bytes(); sig=(channel/"release.sig").read_bytes()
    m=signed_manifest(raw,sig,key,fingerprint,pilot)
    root.mkdir(parents=True,exist_ok=True)
    with lock(root):
        old=read_current(root)
        if old:
            if version(m["versao"])==version(old["versao"]) and old["slot"]==m["versao"]+"-"+m["sha256"]:
                return {"estado":"já instalado","current":old}
            if version(m["versao"])<=version(old["versao"]) or old["versao"] not in m["origens"]:
                raise ValueError("origem não homologada ou regressão")
        elif not m["primeira_instalacao"]: raise ValueError("primeira instalação não autorizada")
        slots=root/"versoes"; slots.mkdir(exist_ok=True)
        slot=m["versao"]+"-"+m["sha256"]
        dest=slots/slot
        # A cópia privada evita alteração do ZIP sincronizado entre verificação e extração.
        with tempfile.TemporaryDirectory(prefix="biblio-staging-",dir=slots) as temp:
            t=Path(temp); archive=t/"payload.zip"
            shutil.copyfile(channel/"payload.zip",archive)
            stage=t/"slot"; stage.mkdir()
            extract_verified(archive,stage,m)
            (stage/"release.json").write_bytes(raw); (stage/"release.sig").write_bytes(sig)
            # O teste precisa ocorrer no caminho final: componentes podem depender do caminho.
            if dest.exists():
                # Retomada de uma queda: somente reutilizar o slot idêntico,
                # nunca substituir objeto parcialmente alterado.
                if dest.is_symlink() or any(not (dest/n).is_file() or (dest/n).is_symlink() or digest(dest/n)!=h for n,h in m["arquivos"].items()):
                    raise ValueError("slot preexistente divergente: preservar para auditoria")
                if (dest/"release.json").read_bytes()!=raw or (dest/"release.sig").read_bytes()!=sig:
                    raise ValueError("metadados do slot divergentes")
            else:
                os.replace(stage,dest)
            result=probe(dest)
            if not result.get("completo"): raise ValueError("runtime incompleto; slot preservado, versão ativa intacta")
            before_commit()
            state={"versao":m["versao"],"slot":slot,"anterior":old,"runtime":result}
            atomic_json(root/"current.json",state)
            return {"estado":"instalado","current":state}

def rollback(root,key,fingerprint,pilot,lock,probe):
    root=Path(root)
    with lock(root):
        cur=read_current(root)
        if not cur or not cur.get("anterior"): raise ValueError("sem versão anterior")
        old=cur["anterior"]; slot=old["slot"]
        if not SLOT.fullmatch(slot): raise ValueError("ponteiro anterior inválido")
        d=root/"versoes"/slot
        m=signed_manifest((d/"release.json").read_bytes(),(d/"release.sig").read_bytes(),key,fingerprint,pilot)
        if slot!=m["versao"]+"-"+m["sha256"] or any(not (d/p).is_file() or digest(d/p)!=h for p,h in m["arquivos"].items()): raise ValueError("anterior divergente")
        if not probe(d).get("completo"): raise ValueError("anterior sem saúde")
        atomic_json(root/"current.json",old)
        return {"estado":"revertido","current":old}
