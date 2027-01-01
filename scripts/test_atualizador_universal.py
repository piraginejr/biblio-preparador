import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import atualizador_universal as u
from preservar_memorias_biblio import MEMORIAS, preservar_memorias

class TestUpdater(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)
        cls.private=cls.root/"privada.pem"
        cls.key=cls.root/"publica.pem"
        subprocess.run(["/usr/bin/openssl","genrsa","-out",str(cls.private),"2048"],check=True,capture_output=True)
        subprocess.run(["/usr/bin/openssl","rsa","-in",str(cls.private),"-pubout","-out",str(cls.key)],check=True,capture_output=True)
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(self.t.cleanup)
        self.d=Path(self.t.name)
        self.app=self.d/"Applications"/u.APP
        self.support=self.d/"support"/"revista"
        self.active=self.support/"99-FERRAMENTAS"
        self.livros=self.support/"livros"
        self.state=self.d/"updater"
        self.channel=self.d/"canal"
        self.channel.mkdir()
        self.make_app(self.app,"0.2.2")
        self.active.mkdir(parents=True)
        for n,k in MEMORIAS.items():
            (self.active/n).write_text(json.dumps({"versao":1,k:[{"valor":"aprendido"}],"local":"preservar"}))
        (self.active/"motor.py").write_text("versao_antiga=True")
        ctl=self.livros/"_controle"/"via-expressa"
        ctl.mkdir(parents=True)
        (ctl/"diario.json").write_text('{"id_servidor": 123, "enviado": true}')
        (ctl/"revisao.json").write_text('{"humana":true}')
        (ctl.parent/"processamento.lock").touch()
        (self.livros/"material.pdf").write_bytes(b"%PDF-exemplo")
        self.before=u.tree_hash(self.livros)
        self.new=self.d/"fonte"/u.APP
        self.make_app(self.new,"0.2.7")
        info=self.new/"Contents/Info.plist"; plist=plistlib.loads(info.read_bytes()); plist["BiblioUpdateGateVersion"]=1; info.write_bytes(plistlib.dumps(plist))
        t=self.new/u.PACKAGE; t.mkdir(parents=True)
        (t/"motor.py").write_text("versao_nova=True")
        for n,k in MEMORIAS.items():
            (t/n).write_text(json.dumps({"versao":1,k:[{"valor":"novo"}]}))
        files={"motor.py":u.sha(t/"motor.py")}
        import hashlib
        digest=hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()
        (t/"versao-motor.json").write_text(json.dumps({"versao":digest,"arquivos":files}))
        self.z=self.channel/"release.zip"
        with zipfile.ZipFile(self.z,"w") as z:
            for p in self.new.rglob("*"):
                if p.is_file():
                    z.write(p,p.relative_to(self.new.parent))
        self.m={"formato":1,"canal":"operacional","homologado":True,"plataforma":"macos",
               "arquiteturas":["teste"],"min_atualizador":1,"estrategia_dados":"preservar_sem_migracao",
               "versao":"0.2.7","origens":["0.2.2","0.2.3","0.2.4","0.2.5","0.2.6"],
               "primeira_instalacao":True,"arquivo":self.z.name,"bytes":self.z.stat().st_size,
               "sha256":u.sha(self.z),"motor_sha256":digest}
        self.sign()
    def make_app(self,app,v):
        exe=app/"Contents/MacOS/BiblioPreparador"
        exe.parent.mkdir(parents=True)
        exe.write_text("#!/bin/sh\nexit 0\n")
        exe.chmod(0o755)
        (app/"Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier":u.BUNDLE,"CFBundleShortVersionString":v}))
    def sign(self):
        manifest=self.channel/"release.json"
        manifest.write_text(json.dumps(self.m))
        subprocess.run(["/usr/bin/openssl","dgst","-sha256","-sign",str(self.private),
                        "-out",str(self.channel/"release.sig"),str(manifest)],check=True,capture_output=True)
    def run_update(self,**kwargs):
        opts={"closed":lambda:None,"probe_fn":lambda *a:"motor-fixture","arch":"teste","require_guard":False}
        opts.update(kwargs)
        return u.update(self.channel,self.key,u.sha(self.key),self.app,self.support,self.state,Path(sys.executable),**opts)
    def assert_old(self):
        self.assertEqual(u.app_version(self.app),"0.2.2")
        self.assertEqual(u.tree_hash(self.livros),self.before)
        self.assertIn("antiga",(self.active/"motor.py").read_text())
    def test_migracao_direta_022_preserva_tudo(self):
        r=self.run_update()
        self.assertEqual(r["destino"],"0.2.7")
        self.assertEqual(u.tree_hash(self.livros),self.before)
        for n,k in MEMORIAS.items():
            m=json.loads((self.active/n).read_text())
            self.assertEqual(m[k],[{"valor":"aprendido"},{"valor":"novo"}])
            self.assertEqual(m["local"],"preservar")
        b=Path(r["backup"])
        self.assertEqual((b/"estado-preservado/_controle/via-expressa/diario.json").read_bytes(),
                         (self.livros/"_controle/via-expressa/diario.json").read_bytes())
        self.assertEqual(u.app_version(b/u.APP),"0.2.2")
        self.assertEqual(self.run_update()["estado"],"aguardando_primeira_abertura_verificada")

    def test_runtime_assinado_antecede_troca_e_preserva_dados(self):
        host = {"sistema":"Darwin","arquitetura":"arm64"}
        spec = {"formato":1,"plataforma":host,"camadas":{
            name: {"arquivo":f"backup-ambiente-{name}-{'0'*64}.tar.gz",
                   "bytes":1,"sha256":"0"*64} for name in u.runtime.OBRIGATORIAS}}
        rid = u.runtime.validar(spec, alvo=host)
        path = self.new/"Contents/Info.plist"
        info = plistlib.loads(path.read_bytes())
        info["BiblioRuntimeID"] = rid
        for name, field in (("vision-ocr","BiblioVisionOcrSHA256"),
                            ("vision-barcode","BiblioVisionBarcodeSHA256")):
            program = self.new/u.PACKAGE/name
            program.write_text("#!/bin/sh\nexit 0\n")
            program.chmod(0o755)
            info[field] = u.sha(program)
        path.write_bytes(plistlib.dumps(info))
        with zipfile.ZipFile(self.z,"w") as z:
            for file in self.new.rglob("*"):
                if file.is_file():
                    z.write(file,file.relative_to(self.new.parent))
        self.m.update(runtime=spec, arquiteturas=["arm64"], min_atualizador=2,
                      bytes=self.z.stat().st_size,sha256=u.sha(self.z))
        self.sign()
        def staged(runtime_spec, channel, store):
            self.assert_old()
            self.assertEqual(runtime_spec,spec)
            return store/rid
        def health(candidate, python, root):
            self.assert_old()
            self.assertEqual(python,root/u.runtime.EXECUTAVEIS["python"])
            return "runtime-teste"
        with patch.object(u.runtime, "plataforma", return_value=host), \
                patch.object(u.runtime, "verificar_ferramentas",
                             side_effect=RuntimeError("prova falhou")):
            with self.assertRaisesRegex(RuntimeError,"prova falhou"):
                self.run_update(arch="arm64",runtime_fn=staged,probe_fn=health)
            self.assert_old()
        with patch.object(u.runtime,"plataforma",return_value=host), \
                patch.object(u.runtime,"verificar_ferramentas",return_value={"rapidocr":True}):
            result = self.run_update(arch="arm64",runtime_fn=staged,probe_fn=health)
        self.assertEqual(result["runtime_gerenciado"],rid)
        self.assertEqual(result["runtime_id"],"runtime-teste")
        self.assertEqual(result["provas_runtime"],{"rapidocr":True})
        self.assertEqual(u.tree_hash(self.livros),self.before)
    def test_instalacao_nova(self):
        shutil.rmtree(self.app); shutil.rmtree(self.support)
        r=self.run_update()
        self.assertIsNone(r["origem"])
        self.assertEqual(u.app_version(self.app),"0.2.7")
        self.assertFalse(self.livros.exists())
    def test_so_conferir(self):
        self.assertEqual(self.run_update(apply=False)["estado"],"pacote_verificado_sem_instalacao")
        self.assert_old()
    def test_assinatura_adulterada(self):
        (self.channel/"release.json").write_text("{}")
        with self.assertRaises(subprocess.CalledProcessError): self.run_update()
        self.assert_old()
    def test_zip_adulterado(self):
        with self.z.open("r+b") as f: f.seek(10); f.write(b"X")
        with self.assertRaisesRegex(ValueError,"SHA-256"): self.run_update()
        self.assert_old()
    def test_origem_desconhecida(self):
        self.m["origens"]=["0.2.6"]; self.sign()
        with self.assertRaisesRegex(ValueError,"origem"): self.run_update()
        self.assert_old()
    def test_agente_nao_troca_legado_sem_trava(self):
        self.assertEqual(self.run_update(require_guard=True)["estado"],"migracao_inicial_manual_necessaria")
        self.assert_old()
    def test_app_ativo(self):
        def busy(): raise RuntimeError("ocupado")
        with self.assertRaisesRegex(RuntimeError,"ocupado"): self.run_update(closed=busy)
        self.assert_old()
    def test_trava_ativa(self):
        with u.exclusive(self.livros/"_controle/processamento.lock",False):
            with self.assertRaises(BlockingIOError): self.run_update()
        self.assert_old()
    def test_esquema_incompativel(self):
        p=self.active/"autores-conhecidos.json"; p.write_text('{"versao":99,"autores":[]}')
        with self.assertRaisesRegex(ValueError,"Esquema"): self.run_update()
        self.assert_old()
    def test_rollback_apos_troca(self):
        original=u.verify_motor
        def fail(path,digest):
            if path==self.active: raise ValueError("simulacao falha")
            original(path,digest)
        with patch.object(u,"verify_motor",side_effect=fail):
            with self.assertRaisesRegex(ValueError,"simulacao"): self.run_update()
        self.assert_old()
        self.assertFalse((self.state/"transacao.json").exists())
    def test_recuperar_interrupcao(self):
        self.state.mkdir()
        id="0123456789abcdef"
        old=self.app.with_name(".biblio-anterior-"+id+".app")
        stage=self.app.with_name(".biblio-novo-"+id+".app")
        self.app.rename(old)
        shutil.copytree(self.new,self.app)
        tx={"id":id,"app_old":str(old),"app_stage":str(stage),
            "tools_old":str(self.active.with_name(".ferramentas-anteriores-"+id)),
            "tools_stage":str(self.active.with_name(".ferramentas-novas-"+id)),
            "had_app":True,"had_tools":True}
        u.atomic_json(self.state/"transacao.json",tx)
        self.assertEqual(self.run_update()["estado"],"recuperado_apos_interrupcao")
        self.assert_old()
    def test_traversal_zip(self):
        with zipfile.ZipFile(self.z,"w") as z: z.writestr(u.APP+"/../fora.txt","x")
        self.m.update(bytes=self.z.stat().st_size,sha256=u.sha(self.z)); self.sign()
        with self.assertRaisesRegex(ValueError,"Caminho proibido"): self.run_update()
        self.assert_old()
    def test_config_local_desconhecida_bloqueia(self):
        (self.active/"personalizado.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"Arquivo local"): self.run_update()
        self.assert_old()
    def test_chave_incorreta(self):
        with self.assertRaisesRegex(ValueError,"Chave pública"):
            u.update(self.channel,self.key,"0"*64,self.app,self.support,self.state,Path(sys.executable),
                     arch="teste",closed=lambda:None,probe_fn=lambda *a:None)
        self.assert_old()
    def test_pacote_mais_antigo(self):
        info=self.app/"Contents/Info.plist"
        v=plistlib.loads(info.read_bytes()); v["CFBundleShortVersionString"]="0.2.8"; info.write_bytes(plistlib.dumps(v))
        self.assertEqual(self.run_update()["estado"],"atualizado_ou_mais_novo")
        self.assertEqual(u.tree_hash(self.livros),self.before)
    def set_anchor(self,installed=False):
        if installed:
            shutil.rmtree(self.app); shutil.copytree(self.new,self.app)
            shutil.rmtree(self.active); shutil.copytree(self.new/u.PACKAGE,self.active)
        for k in ("arquivo","bytes","sha256"): self.m.pop(k)
        self.m.update(tipo="ancora",origens=[],primeira_instalacao=False,
                      executavel_sha256=u.sha(self.new/"Contents/MacOS/BiblioPreparador"))
        self.sign()
    def test_ancora_validada_motor_atual(self):
        self.set_anchor(installed=True)
        self.assertEqual(self.run_update()["estado"],"ancora_verificada_sem_atualizacao")
        self.assertEqual(u.tree_hash(self.livros),self.before)
    def test_ancora_nao_instala_motor_antigo(self):
        self.set_anchor()
        self.assertEqual(self.run_update()["estado"],"aguardando_release_operacional")
        self.assert_old()
    def test_ancora_recusa_pacote(self):
        self.set_anchor()
        self.m["arquivo"]="release.zip"; self.sign()
        with self.assertRaisesRegex(ValueError,"Âncora"): self.run_update()
        self.assert_old()
    def test_ancora_recusa_executavel_divergente(self):
        self.set_anchor(installed=True)
        exe=self.app/"Contents/MacOS/BiblioPreparador"; exe.write_text("alterado")
        with self.assertRaisesRegex(ValueError,"Executável atual"): self.run_update()
    def test_configuracao_ancorada_idempotente(self):
        self.set_anchor(installed=True)
        self.m["arquiteturas"]=[__import__("platform").machine()]; self.sign()
        calls=[]
        loaded=False
        def fake_launchctl(args,**kwargs):
            nonlocal loaded
            calls.append(args)
            if args[1]=="bootstrap": loaded=True
            return subprocess.CompletedProcess(args,0 if loaded else 1)
        for _ in range(2):
            r=u.register_agent(self.channel,self.key,u.sha(self.key),self.app,self.support,
                              self.state,Path(sys.executable),self.d/"home",runner=fake_launchctl)
            self.assertEqual(r["estado"],"agente_registrado_confirmado")
        self.assertEqual(sum(a[1]=="bootstrap" for a in calls),1)
        self.assertEqual(u.tree_hash(self.livros),self.before)
    def test_falha_de_saude_isolada(self):
        def fail(*a): raise RuntimeError("saude")
        with self.assertRaisesRegex(RuntimeError,"saude"): self.run_update(probe_fn=fail)
        self.assert_old()

if __name__=="__main__":
    unittest.main()
