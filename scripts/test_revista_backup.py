"""Testes da entrega sem tocar no Dropbox ou Kingston reais."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import revista_backup as b


class BackupTest(unittest.TestCase):
    def test_copia_verificada_e_idempotente(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            a, d = p / "a.zip", p / "b.zip"
            a.write_bytes(b"arquivo")
            self.assertEqual(b.copiar_verificado(a, d, b.digest(a)), "copiado e verificado")
            self.assertEqual(b.copiar_verificado(a, d, b.digest(a)), "já verificado")

    def test_conflito_preservado(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            a, d = p / "a.zip", p / "b.zip"
            a.write_bytes(b"novo")
            d.write_bytes(b"antigo")
            with self.assertRaises(FileExistsError):
                b.copiar_verificado(a, d, b.digest(a))
            self.assertEqual(d.read_bytes(), b"antigo")

    def test_origem_invalida_nao_copia(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            a, d = p / "a.zip", p / "b.zip"
            a.write_bytes(b"arquivo")
            with self.assertRaises(ValueError):
                b.copiar_verificado(a, d, "0" * 64)
            self.assertFalse(d.exists())

    def test_volume_desmontado_nao_cria_destino(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            volume, dest = p / "volume", p / "volume/destino"
            volume.mkdir()
            self.assertEqual(b.sincronizar_arquivo(p / "a.zip", dest, volume)["estado"], "pendente")
            self.assertFalse(dest.exists())

    def test_marca_invalida_nao_copia(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            a = p / "backup-motor-test.zip"
            a.write_bytes(b"arquivo")
            b.marca(a).write_text("inválida")
            d = p / "dest"
            d.mkdir()
            self.assertEqual(b.sincronizar_arquivo(a, d)["estado"], "pendente")
            self.assertFalse((d / a.name).exists())

    def test_retoma_quando_volume_volta(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            a = p / "backup-motor-test.zip"
            a.write_bytes(b"arquivo")
            b.marca(a).write_text(f"{b.digest(a)}  {a.name}\n")
            d, k = p / "dropbox", p / "kingston"
            d.mkdir(); k.mkdir()
            with patch("os.path.ismount", return_value=False):
                self.assertFalse(b.sincronizar(p, d, k, k))
                self.assertFalse((k / a.name).exists())
            with patch("os.path.ismount", return_value=True):
                self.assertTrue(b.sincronizar(p, d, k, k))
                self.assertEqual(b.digest(a), b.digest(k / a.name))


if __name__ == "__main__":
    unittest.main()
