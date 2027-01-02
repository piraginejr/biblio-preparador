"""Testes da entrega sem tocar no Dropbox ou Kingston reais."""
import json
import plistlib
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import revista_backup as b


class BackupTest(unittest.TestCase):
    def test_entrega_inclui_manifesto_publico_sem_jsons_privados(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            engine = root / "dist/Biblio Preparador.app/Contents/Resources/pacote-base/99-FERRAMENTAS"
            engine.mkdir(parents=True)
            (root / "99-FERRAMENTAS").mkdir()
            (engine / "versao-motor.json").write_text(json.dumps({"versao": "a" * 64, "arquivos": {}}))
            docs = root / "docs"
            docs.mkdir()
            (docs / "MOTOR_HOMOLOGADO.json").write_text('{"versao":"teste"}')
            (docs / "auditoria-privada.json").write_text('{}')
            (docs / b.CONTEXTO_NOME).write_text('contexto privado')
            acervo = root / "backups" / b.ACERVO_VIA_EXPRESSA
            acervo.mkdir(parents=True)
            (acervo / "lote.zip").write_bytes(b"fichas privadas")
            with patch.object(b, "carregar_verificador") as carregar:
                carregar.return_value.inventario.return_value = {}
                carregar.return_value.manifesto_valido.return_value = True
                b.preparar(root, "backup-motor-teste.zip", "a" * 40, "b" * 40, "c" * 40)
            with zipfile.ZipFile(root / "backups/backup-motor-teste.zip") as z:
                self.assertEqual(z.read("docs/MOTOR_HOMOLOGADO.json"), b'{"versao":"teste"}')
                self.assertNotIn("docs/auditoria-privada.json", z.namelist())
                self.assertNotIn("docs/" + b.CONTEXTO_NOME, z.namelist())
                self.assertFalse(any(b.ACERVO_VIA_EXPRESSA in n for n in z.namelist()))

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

    def test_acervo_privado_marcado_retomada_e_conflito(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            acervo = p / b.ACERVO_VIA_EXPRESSA
            acervo.mkdir()
            a = acervo / "lote-exemplo.zip"
            a.write_bytes(b"fichas privadas")
            b.marca(a).write_text(f"{b.digest(a)}  {a.name}\n")
            (acervo / "incompleto.zip").write_bytes(b"sem marcador")
            d, k = p / "dropbox", p / "kingston"
            d.mkdir(); k.mkdir()
            with patch("os.path.ismount", return_value=False):
                self.assertFalse(b.sincronizar(p, d, k, k))
                self.assertFalse((k / b.ACERVO_VIA_EXPRESSA).exists())
            with patch("os.path.ismount", return_value=True):
                self.assertTrue(b.sincronizar(p, d, k, k))
                for dest in (d, k):
                    copia = dest / b.ACERVO_VIA_EXPRESSA / a.name
                    self.assertEqual(b.digest(copia), b.digest(a))
                    self.assertEqual(copia.stat().st_mode & 0o777, 0o600)
                    self.assertFalse((copia.parent / "incompleto.zip").exists())
                    self.assertFalse((dest / a.name).exists())
                copia.write_bytes(b"divergente")
                self.assertFalse(b.sincronizar(p, d, k, k))
                self.assertEqual(copia.read_bytes(), b"divergente")

    def test_acervo_recusa_link_para_outro_destino(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            acervo = p / b.ACERVO_VIA_EXPRESSA
            acervo.mkdir()
            a = acervo / "lote.zip"
            a.write_bytes(b"privado")
            b.marca(a).write_text(f"{b.digest(a)}  {a.name}\n")
            destino, outro = p / "dest", p / "outro"
            destino.mkdir(); outro.mkdir()
            (destino / b.ACERVO_VIA_EXPRESSA).symlink_to(outro)
            self.assertEqual(b.sincronizar_acervo(a, destino)["estado"], "pendente")
            self.assertFalse((outro / a.name).exists())


class AtivadorTest(unittest.TestCase):
    """Exercita só a geração do plist; nunca registra um LaunchAgent de teste."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.plist = self.root / "backup.plist"
        self.python = str(Path(sys.executable).resolve(strict=True))
        shell = Path(__file__).with_name("ATIVAR_BACKUP_AUTOMATICO.command").read_text()
        self.generator = shell.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]

    def gerar(self):
        return subprocess.run(
            [self.python, "-B", "-", str(self.root), str(self.plist),
             "teste.revista.backup", self.python],
            input=self.generator, text=True, capture_output=True,
        )

    def test_configura_executavel_real(self):
        self.assertEqual(self.gerar().returncode, 0)
        config = plistlib.loads(self.plist.read_bytes())
        self.assertEqual(config["ProgramArguments"][0], self.python)
        self.assertEqual(config["StartInterval"], 300)

    def test_aceita_plist_semanticamente_igual_sem_regravar(self):
        self.assertEqual(self.gerar().returncode, 0)
        binary = plistlib.dumps(plistlib.loads(self.plist.read_bytes()), fmt=plistlib.FMT_BINARY)
        self.plist.write_bytes(binary)
        self.assertEqual(self.gerar().returncode, 0)
        self.assertEqual(self.plist.read_bytes(), binary)

    def test_preserva_plist_divergente(self):
        self.assertEqual(self.gerar().returncode, 0)
        config = plistlib.loads(self.plist.read_bytes())
        config["ProgramArguments"][0] = "/outro/python"
        previous = plistlib.dumps(config)
        self.plist.write_bytes(previous)
        self.assertNotEqual(self.gerar().returncode, 0)
        self.assertEqual(self.plist.read_bytes(), previous)


class ContinuidadeTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.p = Path(td.name)
        self.backups = self.p / "backups"
        self.contexto = self.p / b.CONTEXTO_NOME
        self.contexto.write_text("primeira revisão", encoding="utf-8")
        self.d, self.k = self.p / "dropbox", self.p / "kingston"
        self.d.mkdir()
        self.k.mkdir()

    def sync(self, mounted=True):
        with patch("os.path.ismount", return_value=mounted):
            return b.sincronizar(self.backups, self.d, self.k, self.k, self.contexto)

    def atual(self, destino):
        return destino / "continuidade" / b.CONTEXTO_NOME

    def test_primeira_copia_e_repeticao_sem_nova_revisao(self):
        self.assertTrue(self.sync())
        self.assertTrue(self.sync())
        for d in (self.d, self.k):
            self.assertEqual(self.atual(d).read_bytes(), self.contexto.read_bytes())
            self.assertEqual(len(list((d / "continuidade/historico").glob("*.md"))), 1)

    def test_atualiza_preservando_revisao_anterior_e_checkout(self):
        antiga = self.contexto.read_bytes()
        sha = b.digest(self.contexto)
        docs = self.d / "docs"
        docs.mkdir()
        (docs / b.CONTEXTO_NOME).write_bytes(b"checkout anterior")
        self.assertTrue(self.sync())
        self.contexto.write_text("segunda revisão", encoding="utf-8")
        self.assertTrue(self.sync())
        for d in (self.d, self.k):
            self.assertEqual(self.atual(d).read_bytes(), self.contexto.read_bytes())
            self.assertEqual((d / "continuidade/historico" / (sha + ".md")).read_bytes(), antiga)
        self.assertEqual((docs / b.CONTEXTO_NOME).read_bytes(), b"checkout anterior")

    def test_versoes_enquanto_kingston_desmontado(self):
        sha = b.digest(self.contexto)
        self.assertFalse(self.sync(mounted=False))
        self.assertFalse((self.k / "continuidade").exists())
        self.contexto.write_text("segunda revisão", encoding="utf-8")
        self.assertFalse(self.sync(mounted=False))
        self.assertTrue(self.sync())
        self.assertTrue((self.k / "continuidade/historico" / (sha + ".md")).is_file())
        self.assertEqual(self.atual(self.k).read_bytes(), self.contexto.read_bytes())

    def test_preserva_edicao_desconhecida_no_destino(self):
        self.assertTrue(self.sync())
        self.atual(self.d).write_bytes(b"edicao feita pelo operador")
        self.contexto.write_text("segunda revisão", encoding="utf-8")
        self.assertFalse(self.sync())
        self.assertEqual(self.atual(self.d).read_bytes(), b"edicao feita pelo operador")
        self.assertEqual(self.atual(self.k).read_bytes(), self.contexto.read_bytes())

    def test_registro_local_imediato_de_multiplas_revisoes(self):
        a = b.registrar_continuidade(self.backups, self.contexto)
        self.contexto.write_text("segunda revisão", encoding="utf-8")
        c = b.registrar_continuidade(self.backups, self.contexto)
        self.assertNotEqual(a, c)
        self.assertTrue(self.sync())
        self.assertTrue((self.k / "continuidade/historico" / a.name).is_file())

    def test_nao_substitui_documento_quando_origem_falta_ou_vazia(self):
        self.assertTrue(self.sync())
        anterior = self.atual(self.d).read_bytes()
        self.contexto.unlink()
        self.assertFalse(self.sync())
        self.contexto.write_bytes(b"")
        self.assertFalse(self.sync())
        self.assertEqual(self.atual(self.d).read_bytes(), anterior)

    def test_historico_corrompido_nao_e_sobrescrito(self):
        sha = b.digest(self.contexto)
        self.assertTrue(self.sync())
        alvo = self.k / "continuidade/historico" / (sha + ".md")
        alvo.write_bytes(b"divergente")
        self.contexto.write_text("segunda revisão", encoding="utf-8")
        self.assertFalse(self.sync())
        self.assertEqual(alvo.read_bytes(), b"divergente")


    def test_falha_em_historico_antigo_nao_bloqueia_atual_nem_retentativa(self):
        self.assertTrue(self.sync())
        self.contexto.write_text("primeira revisão\nsegunda revisão", encoding="utf-8")
        inter = b.registrar_continuidade(self.backups,self.contexto)
        self.contexto.write_text("primeira revisão\nsegunda revisão\nterceira revisão", encoding="utf-8")
        original = b.copiar_verificado
        def falha(src,dest,esperado,privado=False):
            if dest == (self.d/"continuidade/historico"/inter.name):
                raise OSError(11,"Resource deadlock avoided")
            return original(src,dest,esperado,privado=privado)
        with patch.object(b,"copiar_verificado",side_effect=falha):
            self.assertFalse(self.sync())
        r=json.loads((self.backups/"recibos/continuidade.json").read_text())["dropbox_pasta_local"]
        self.assertEqual(r["estado"],"pendente")
        self.assertEqual(r["copia_atual"]["estado"],"verificado")
        self.assertEqual(r["revisao_atual_historico"],"verificado")
        self.assertEqual(r["historico_pendentes"][0]["sha256"],inter.stem)
        self.assertEqual(self.atual(self.d).read_bytes(),self.contexto.read_bytes())
        self.assertTrue(self.sync())
        self.assertEqual((self.d/"continuidade/historico"/inter.name).read_bytes(),inter.read_bytes())

    def test_falha_em_historico_atual_preserva_copia_estavel(self):
        self.assertTrue(self.sync())
        anterior=self.atual(self.d).read_bytes()
        self.contexto.write_text("primeira revisão\nnovo",encoding="utf-8")
        atual=b.registrar_continuidade(self.backups,self.contexto)
        original=b.copiar_verificado
        def falha(src,dest,esperado,privado=False):
            if dest==self.d/"continuidade/historico"/atual.name:
                raise OSError(11,"Resource deadlock avoided")
            return original(src,dest,esperado,privado=privado)
        with patch.object(b,"copiar_verificado",side_effect=falha):
            self.assertFalse(self.sync())
        r=json.loads((self.backups/"recibos/continuidade.json").read_text())["dropbox_pasta_local"]
        self.assertEqual(r["copia_atual"]["estado"],"pendente")
        self.assertEqual(self.atual(self.d).read_bytes(),anterior)
        self.assertTrue(self.sync())

    def test_estacao_defasada_nao_regride_documento_append_only(self):
        self.assertTrue(self.sync())
        antiga=self.contexto.read_bytes()
        self.contexto.write_bytes(antiga+b"\ncheckpoint da outra estacao")
        self.assertTrue(self.sync())
        nova=self.contexto.read_bytes()
        self.contexto.write_bytes(antiga)
        self.assertFalse(self.sync())
        self.assertEqual(self.atual(self.d).read_bytes(),nova)
        self.assertEqual(self.atual(self.k).read_bytes(),nova)
        r=json.loads((self.backups/"recibos/continuidade.json").read_text())["dropbox_pasta_local"]
        self.assertIn("mais recente",r["copia_atual"]["motivo"])

    def test_conflito_de_copia_estavel_preserva_novo_checkpoint_imutavel(self):
        self.assertTrue(self.sync())
        self.atual(self.d).write_text("edição desconhecida",encoding="utf-8")
        self.contexto.write_text("primeira revisão\ncheckpoint local",encoding="utf-8")
        atual=b.registrar_continuidade(self.backups,self.contexto)
        self.assertFalse(self.sync())
        self.assertEqual(self.atual(self.d).read_text(),"edição desconhecida")
        self.assertEqual((self.d/"continuidade/historico"/atual.name).read_bytes(),self.contexto.read_bytes())


if __name__ == "__main__":
    unittest.main()
