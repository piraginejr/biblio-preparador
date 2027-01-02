import base64
import hashlib
import json
import tempfile
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes
from transacao import install, rollback, read_current, digest, nome_seguro

@contextmanager
def free(root):
    yield

def healthy(slot): return {"completo":True}

class TransactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        q=cls.private.public_key().public_numbers()
        def b(n): return base64.b64encode(n.to_bytes((n.bit_length()+7)//8,"big")).decode()
        cls.key=("<RSAKeyValue><Modulus>"+b(q.n)+"</Modulus><Exponent>"+b(q.e)+"</Exponent></RSAKeyValue>").encode()
        cls.fp=hashlib.sha256(cls.key).hexdigest()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"root"; self.channel=Path(self.tmp.name)/"channel"; self.channel.mkdir()
        self.data=self.root/"dados/livros"; self.data.mkdir(parents=True)
        for n in ("fila.json","revisoes.json","metadados.json","diario.jsonl"):
            (self.data/n).write_bytes(n.encode()+b" preservado")
        self.before={p.name:digest(p) for p in self.data.iterdir()}
    def release(self,versao="0.2.8",origens=(),**fields):
        files={n:("fixture "+versao+" "+n).encode() for n in (
            "runtime/python/python.exe","installer/transacao.py","installer/operacao.py","installer/piloto_local.py","installer/contrato_runtime.py",
            "installer/Biblio.ps1","motor/99-FERRAMENTAS/biblio_app_visual.py","runtime/INVENTARIO.json")}
        z=self.channel/"payload.zip"
        with zipfile.ZipFile(z,"w") as f:
            for n,b in files.items(): f.writestr(n,b)
        m={"formato":"biblio-windows-1","plataforma":"windows","arquitetura":"amd64","canal":"piloto","homologado":False,
            "versao":versao,"origens":list(origens),"primeira_instalacao":True,"atualizador_minimo":1,
            "arquivo":"payload.zip","bytes":z.stat().st_size,"sha256":digest(z),"arquivos":{n:hashlib.sha256(b).hexdigest() for n,b in files.items()}}
        m.update(fields); self.sign(m)
        return m
    def sign(self,m):
        raw=json.dumps(m,sort_keys=True).encode()
        (self.channel/"release.json").write_bytes(raw)
        (self.channel/"release.sig").write_bytes(self.private.sign(raw,padding.PKCS1v15(),hashes.SHA256()))
    def apply(self,**kw):
        args=dict(root=self.root,channel=self.channel,key=self.key,fingerprint=self.fp,pilot=True,lock=free,probe=healthy)
        args.update(kw); return install(**args)
    def tearDown(self):
        self.assertEqual({p.name:digest(p) for p in self.data.iterdir()},self.before)
    def initial(self):
        self.release(); self.apply()
    def test_first_install_update_rollback(self):
        self.initial(); first=read_current(self.root)
        self.release("0.2.9",["0.2.8"]); self.apply()
        self.assertEqual(read_current(self.root)["versao"],"0.2.9")
        rollback(self.root,self.key,self.fp,True,free,healthy)
        self.assertEqual(read_current(self.root),first)
    def test_failed_health_keeps_active(self):
        self.initial(); first=read_current(self.root); self.release("0.2.9",["0.2.8"])
        with self.assertRaises(ValueError): self.apply(probe=lambda s:{"completo":False})
        self.assertEqual(read_current(self.root),first)
    def test_termination_before_commit(self):
        self.initial(); first=read_current(self.root); self.release("0.2.9",["0.2.8"])
        def failure(): raise InterruptedError("queda simulada")
        with self.assertRaises(InterruptedError): self.apply(before_commit=failure)
        self.assertEqual(read_current(self.root),first)
    def test_retry_after_interruption(self):
        self.initial(); self.release("0.2.9",["0.2.8"])
        def failure(): raise InterruptedError("queda")
        with self.assertRaises(InterruptedError): self.apply(before_commit=failure)
        self.apply()
        self.assertEqual(read_current(self.root)["versao"],"0.2.9")
    def test_bad_key(self):
        self.release()
        with self.assertRaises(ValueError): self.apply(fingerprint="0"*64)
        self.assertIsNone(read_current(self.root))
    def test_bad_signature(self):
        self.release(); (self.channel/"release.sig").write_bytes(b"bad")
        with self.assertRaises(Exception): self.apply()
        self.assertIsNone(read_current(self.root))
    def test_bad_zip(self):
        self.release(); (self.channel/"payload.zip").write_bytes(b"bad")
        with self.assertRaises(ValueError): self.apply()
    def test_wrong_channel(self):
        self.release()
        with self.assertRaises(ValueError): self.apply(pilot=False)
    def test_wrong_arch(self):
        self.release(arquitetura="arm64")
        with self.assertRaises(ValueError): self.apply()
    def test_unsupported_origin(self):
        self.initial(); self.release("0.2.9",["0.2.7"])
        with self.assertRaises(ValueError): self.apply()
    def test_downgrade(self):
        self.initial(); self.release("0.2.7",["0.2.8"])
        with self.assertRaises(ValueError): self.apply()
    def test_first_disallowed(self):
        self.release(primeira_instalacao=False)
        with self.assertRaises(ValueError): self.apply()
    def test_idempotent(self):
        self.initial()
        self.assertEqual(self.apply()["estado"],"já instalado")
    def test_lock_busy(self):
        self.release()
        @contextmanager
        def busy(root): raise RuntimeError("ocupado"); yield
        with self.assertRaises(RuntimeError): self.apply(lock=busy)
        self.assertIsNone(read_current(self.root))
    def test_prior_slot_corrupt(self):
        self.initial(); old=read_current(self.root)
        self.release("0.2.9",["0.2.8"]); self.apply()
        (self.root/"versoes"/old["slot"]/"runtime/python/python.exe").write_bytes(b"changed")
        with self.assertRaises(ValueError): rollback(self.root,self.key,self.fp,True,free,healthy)
        self.assertEqual(read_current(self.root)["versao"],"0.2.9")
    def test_safe_paths(self):
        for p in ("../x","x/../y","C:/x","/x","x/CON.txt","x/a:b","x/a. ","x\\y","x//y","AUX","x/NUL","x/COM¹.txt"):
            with self.subTest(p=p),self.assertRaises(ValueError): nome_seguro(p)
    def test_case_collision(self):
        m=self.release(); m["arquivos"]["INSTALLER/Transacao.py"]="0"*64; self.sign(m)
        with self.assertRaises(ValueError): self.apply()
    def test_zip_extra(self):
        m=self.release(); z=self.channel/"payload.zip"
        with zipfile.ZipFile(z,"a") as f: f.writestr("../escape",b"x")
        m["sha256"]=digest(z); m["bytes"]=z.stat().st_size; self.sign(m)
        with self.assertRaises(ValueError): self.apply()
        self.assertFalse((self.root/"escape").exists())

if __name__=="__main__": unittest.main(verbosity=2)
