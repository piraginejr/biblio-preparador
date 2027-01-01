import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import ambiente_biblio as a
import runtime_gerenciado as r


class RuntimeGerenciadoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.canal = self.root / "canal"
        self.canal.mkdir()
        self.store = self.root / "gerenciado"
        host = {"sistema": "Darwin", "arquitetura": "arm64"}
        mock = patch.object(r, "plataforma", return_value=host)
        mock.start()
        self.addCleanup(mock.stop)
        self.spec = {"plataforma": host, "formato": 1, "camadas": {}}
        for layer in r.OBRIGATORIAS:
            source = self.root / layer
            for rel in r.EXECUTAVEIS.values():
                if rel.split("/")[0] == layer:
                    app = self.root / rel
                    app.parent.mkdir(parents=True, exist_ok=True)
                    app.write_text("#!/bin/sh\nexit 0\n")
                    app.chmod(0o755)
            inv = a.inventariar(source)
            ident = hashlib.sha256(a.canonical(inv)).hexdigest()
            archive = self.canal / f"backup-ambiente-{layer}-{ident}.tar.gz"
            with tarfile.open(archive, "w:gz") as t:
                for rel in inv:
                    t.add(source / rel, arcname=f"{layer}/{rel}", recursive=False)
                body = a.canonical(inv)
                m = tarfile.TarInfo("MANIFESTO.json")
                m.size = len(body)
                t.addfile(m, io.BytesIO(body))
            self.spec["camadas"][layer] = {
                "arquivo": archive.name, "bytes": archive.stat().st_size, "sha256": a.sha(archive)}

    def install(self, prova=lambda _: None):
        return r.instalar(self.spec, self.canal, self.store, prova=prova)

    def test_reuso_sem_canal_e_sem_configuracao(self):
        root = self.install()
        self.assertEqual(r.inventariar(self.spec, self.store)["ausentes"], [])
        self.assertFalse((root / "configuracoes").exists())
        self.canal.rename(self.root / "indisponivel")
        self.assertEqual(self.install(), root)

    def test_erro_de_prova_preserva_runtime_anterior(self):
        previous = self.store / "anterior"
        previous.mkdir(parents=True)
        def falha(_):
            raise RuntimeError("falha de prova")
        with self.assertRaisesRegex(RuntimeError, "falha de prova"):
            self.install(falha)
        self.assertEqual(list(self.store.iterdir()), [previous])
        self.assertTrue(self.install().is_dir())

    def test_recusa_camadas_adulteradas(self):
        self.spec["camadas"]["cli"]["sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.install()
        self.assertEqual(list(self.store.iterdir()), [])

    def test_recusa_configuracao_ou_arquitetura_estranha(self):
        self.spec["camadas"]["configuracoes"] = {}
        with self.assertRaisesRegex(ValueError, "não autorizada"):
            self.install()
        self.spec["camadas"].pop("configuracoes")
        with self.assertRaisesRegex(ValueError, "arquitetura"):
            r.validar(self.spec, alvo={"sistema": "Windows", "arquitetura": "AMD64"})

    def test_instalado_adulterado_nao_e_sobrescrito(self):
        root = self.install()
        file = root / r.EXECUTAVEIS["rclone"]
        file.write_text("adulterado")
        with self.assertRaisesRegex(ValueError, "integridade"):
            self.install()
        self.assertEqual(file.read_text(), "adulterado")

    def test_limite_de_extracao(self):
        item = self.spec["camadas"]["cli"]
        archive = self.canal / item["arquivo"]
        archive.with_name(archive.name + ".sha256").write_text(f"{item['sha256']}  {archive.name}\n")
        with self.assertRaisesRegex(ValueError, "limites"):
            a.restaurar(archive, self.root/"limite", limite_bytes=1)
        self.assertFalse((self.root/"limite").exists())
