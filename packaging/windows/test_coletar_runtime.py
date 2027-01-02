import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import coletar_runtime as coleta


class ModeloLatinoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.runtime = self.root / "runtime"
        self.work = self.root / "coleta"
        self.work.mkdir()
        self.models = self.runtime / "python/Lib/site-packages/rapidocr/models"
        self.models.mkdir(parents=True)
        self.registry = self.models.parent / "default_models.yaml"
        self.model = b"fixture de modelo local"
        self.digest = hashlib.sha256(self.model).hexdigest()
        self.registry.write_text(f"{coleta.MODELO_LATINO_URL}\n{self.digest}\n")
        p = patch.object(coleta, "MODELO_LATINO_SHA256", self.digest)
        p.start()
        self.addCleanup(p.stop)

    def test_restauracao_e_reuso_do_modelo(self):
        def fake_download(url, dest, digest):
            self.assertEqual(url, coleta.MODELO_LATINO_URL)
            self.assertEqual(digest, self.digest)
            dest.write_bytes(self.model)
        with patch.object(coleta, "download", side_effect=fake_download) as download:
            primeiro = coleta.rapidocr_models(self.runtime, self.work)
            segundo = coleta.rapidocr_models(self.runtime, self.work)
        self.assertEqual(download.call_count, 1)
        self.assertEqual(primeiro, segundo)
        self.assertEqual((self.models / coleta.MODELO_LATINO).read_bytes(), self.model)
        self.assertEqual(primeiro["artefato_sha256"], self.digest)

    def test_nao_substitui_modelo_divergente(self):
        dest = self.models / coleta.MODELO_LATINO
        dest.write_bytes(b"divergente")
        with self.assertRaisesRegex(ValueError, "não substituir"):
            coleta.rapidocr_models(self.runtime, self.work)
        self.assertEqual(dest.read_bytes(), b"divergente")

    def test_recusa_catalogo_sem_modelo_fixado(self):
        self.registry.write_text("fora do contrato")
        with patch.object(coleta, "download") as download:
            with self.assertRaisesRegex(ValueError, "catálogo"):
                coleta.rapidocr_models(self.runtime, self.work)
        download.assert_not_called()
