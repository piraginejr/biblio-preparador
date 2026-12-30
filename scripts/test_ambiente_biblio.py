import json
from pathlib import Path
import tempfile
import unittest

import ambiente_biblio as a
import revista_backup as b


class AmbienteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.raiz = Path(self.temp.name)
        self.backups = self.raiz / "backups"
        self.runtime = a.raiz_runtime(self.backups)
        (self.runtime / "python").mkdir(parents=True)
        self.home = self.raiz / "home"
        (self.home / ".config/rclone").mkdir(parents=True)
        (self.home / ".config/biblio-claude").mkdir()
        (self.home / ".config/rclone/rclone.conf").write_text(
            "[teste]\ntype = drive\ntoken = SEGREDO-MOCK\npass = SENHA-MOCK\nscope = drive\n")
        (self.home / ".config/biblio-claude/config.json").write_text(
            json.dumps({"ativo": True, "modelo": "modelo-teste", "token": "NAO-COPIAR"}))
        (self.runtime / "python" / "modulo.py").write_text("x = 1\n")

    def test_copia_idempotente_e_versao_nova(self):
        primeiro = a.snapshot(self.backups, self.home)
        self.assertEqual(len(primeiro), 2)
        self.assertEqual(primeiro, a.snapshot(self.backups, self.home))
        (self.runtime / "python" / "modulo.py").write_text("x = 2\n")
        segundo = a.snapshot(self.backups, self.home)
        self.assertNotEqual(primeiro[0], segundo[0])
        self.assertNotEqual(primeiro[1], segundo[1])  # índice do conjunto também muda
        self.assertTrue(primeiro[0].is_file())

    def test_configuracao_nao_exporta_segredo(self):
        a.snapshot(self.backups, self.home)
        texto = (self.runtime / "configuracoes" / "inventario.json").read_text()
        for segredo in ("SEGREDO-MOCK", "SENHA-MOCK", "NAO-COPIAR"):
            self.assertNotIn(segredo, texto)
        self.assertIn("modelo-teste", texto)
        self.assertIn("campos_omitidos", texto)

    def test_restauracao_preserva_hash_modo_e_link(self):
        (self.runtime / "python" / "modulo.py").chmod(0o700)
        (self.runtime / "python" / "link.py").symlink_to("modulo.py")
        arquivos = a.snapshot(self.backups, self.home)
        dest = self.raiz / "restaurado"
        a.restaurar(arquivos[0], dest)
        self.assertEqual(a.inventariar(dest), a.inventariar(self.runtime / "python"))
        with self.assertRaises(FileExistsError):
            a.restaurar(arquivos[0], dest)

    def test_link_externo_bloqueado(self):
        (self.runtime / "python" / "externo").symlink_to(self.raiz / "fora")
        with self.assertRaises(ValueError):
            a.snapshot(self.backups, self.home)

    def test_copia_ambiente_verificada_com_modo_privado(self):
        arquivos = a.snapshot(self.backups, self.home)
        d = self.raiz / "destino"
        d.mkdir()
        r = b.sincronizar_arquivo(arquivos[0], d)
        self.assertEqual(r["estado"], "verificado")
        self.assertEqual((d / arquivos[0].name).stat().st_mode & 0o777, 0o600)

    def test_restauracao_conjunto_exato(self):
        for nome in ("poppler", "cli"):
            (self.runtime / nome).mkdir()
            (self.runtime / nome / "ferramenta").write_text(nome)
        arquivos = a.snapshot(self.backups, self.home)
        dest = self.raiz / "conjunto"
        a.restaurar_conjunto(arquivos[-1], dest)
        for nome in ("python", "poppler", "cli", "configuracoes"):
            self.assertEqual(a.inventariar(dest / nome), a.inventariar(self.runtime / nome))
        with self.assertRaises(FileExistsError):
            a.restaurar_conjunto(arquivos[-1], dest)


if __name__ == "__main__":
    unittest.main()
