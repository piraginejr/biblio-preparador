import json
from pathlib import Path
import tempfile
import tarfile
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

    def operacional(self):
        p = self.raiz / "conda"
        (p / "conda-meta").mkdir(parents=True)
        (p / "bin").mkdir()
        (p / "bin/python").write_bytes(b"Python de teste")
        (p / "bin/python").chmod(0o755)
        (p / "bin/python3").symlink_to("python")
        (p / a.MODELO_LATINO).parent.mkdir(parents=True)
        (p / a.MODELO_LATINO).write_bytes(b"modelo OCR aprovado")
        (p / "conda-meta/python.json").write_text(json.dumps({
            "name": "python", "version": "3.12.16",
            "channel": "conda-forge",
            "url": "https://conda.anaconda.org/conda-forge/osx-arm64/python.conda",
            "files": ["bin/python", "bin/python3"]
        }))
        (p / "conda-meta/history").write_text("comando privado")
        (p / "conda-meta/state").write_text("variáveis privadas")
        (p / "var/cache").mkdir(parents=True)
        (p / "var/cache/cache").write_text("cache privado")
        return p

    def test_backup_operacional_privado_e_restauracao(self):
        p = self.operacional()
        arq = a.capturar_operacional(p, self.backups)
        self.assertEqual(arq, a.capturar_operacional(p, self.backups))
        with tarfile.open(arq) as t:
            nomes = t.getnames()
            self.assertIn("operacional/" + a.MODELO_LATINO, nomes)
            self.assertNotIn("operacional/conda-meta/history", nomes)
            self.assertNotIn("operacional/conda-meta/state", nomes)
            self.assertFalse(any("/var/cache" in n for n in nomes))
        destino = self.raiz / "restaurado-operacional"
        a.restaurar(arq, destino)
        self.assertEqual(a.inventariar(destino), a.inventariar_operacional(p))
        self.assertEqual((destino / "bin/python").stat().st_mode & 0o777, 0o755)
        self.assertTrue((destino / "bin/python3").is_symlink())
        self.assertEqual(arq.stat().st_mode & 0o777, 0o600)
        (p / "bin/python").write_bytes("atualização".encode())
        self.assertNotEqual(arq, a.capturar_operacional(p, self.backups))

    def test_operacional_recusa_arquivo_livre_e_origem_com_token(self):
        p = self.operacional()
        (p / "bin/config-privada").write_text("não copiar")
        with self.assertRaises(ValueError):
            a.capturar_operacional(p, self.backups)
        (p / "bin/config-privada").unlink()
        reg = p / "conda-meta/python.json"
        d = json.loads(reg.read_text())
        d["url"] += "?token=segredo"
        reg.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            a.capturar_operacional(p, self.backups)
        self.assertFalse(list(self.backups.glob("backup-ambiente-operacional-*")))

    def test_automatico_opt_in_caches_e_nova_revisao(self):
        p = self.operacional()
        ativo = self.home / "Applications/.biblio-ocr"
        ativo.parent.mkdir()
        p.rename(ativo)
        self.assertIsNone(a.operacional_automatico(self.backups, self.home))
        primeiro = a.operacional_automatico(self.backups, self.home, ativar=True)
        (ativo / "var/cache/cache").write_text("cache alterado")
        self.assertEqual(a.operacional_automatico(self.backups, self.home), primeiro)
        (ativo / "bin/python").write_bytes(b"nova versao")
        segundo = a.operacional_automatico(self.backups, self.home)
        self.assertNotEqual(primeiro, segundo)
        self.assertTrue(primeiro.exists())
        estado = self.backups / a.ESTADO_OPERACIONAL
        antes = estado.read_bytes()
        (ativo / "bin/config-privada").write_text("nao copiar")
        with self.assertRaises(ValueError):
            a.operacional_automatico(self.backups, self.home)
        self.assertEqual(estado.read_bytes(), antes)


if __name__ == "__main__":
    unittest.main()
