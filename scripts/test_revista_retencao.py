"""Testes isolados; nunca alteram app, acervo ou destinos reais."""
import json
import plistlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import revista_retencao as r


class RetencaoTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.work = self.root / "backups/retencao"
        self.work.mkdir(parents=True)
        (self.work / "quarentena").mkdir()
        self.now = datetime.now(timezone.utc)
        self.app = self.root / r.APP
        self.app.mkdir()
        (self.app / "exec").write_bytes(b"programa")
        (self.app / "exec").chmod(0o755)
        self.sha = r.tree(self.app)
        self.row = {"caminho": str(self.app), "tipo": "copia_instalador",
                    "versao": "0.1.0", "motor_sha256": "a" * 64,
                    "arvore_sha256": self.sha}

    def test_protecao(self):
        self.assertTrue(r.protected({**self.row, "tipo": "ativo"}, (0, 5, 0), set()))
        self.assertTrue(r.protected({**self.row, "tipo": "dist_protegido"}, (0, 5, 0), set()))
        self.assertTrue(r.protected(self.row, (0, 5, 0), {(0, 1, 0)}))
        self.assertTrue(r.protected({**self.row, "versao": "0.6.0"}, (0, 5, 0), set()))
        self.assertFalse(r.protected(self.row, (0, 5, 0), {(0, 4, 0), (0, 3, 0)}))

    def test_arvore_alterada_e_link(self):
        (self.app / "exec").write_bytes(b"outro")
        self.assertNotEqual(r.tree(self.app), self.sha)
        (self.app / "link").symlink_to("exec")
        with self.assertRaises(ValueError):
            r.tree(self.app)

    def test_homologacao_ausente_e_recente(self):
        docs = self.root / "docs"
        docs.mkdir()
        p = docs / "MOTOR_HOMOLOGADO.json"
        active = [{**self.row, "tipo": "ativo"}]
        support = self.root / "support"
        engine = support / "99-FERRAMENTAS"
        engine.mkdir(parents=True)
        (engine / "versao-motor.json").write_text(json.dumps({"versao": "a"*64}))
        verifier = Mock()
        verifier.manifesto_valido.return_value = True
        d = {"estado": "homologado_para_simulacao_sintetica", "app_versao": "0.1.0",
             "motor_sha256": "a"*64, "commit_fontes_verificado": "b"*40}
        p.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            r.stable(self.root, active, support, verifier, self.now)
        d.update(estado="homologado_operacional", homologacao_operacional={
            "confirmado_em": (self.now-timedelta(days=29)).isoformat(),
            "commit_publicado": "c"*40, "envio_documentos_verificado": True,
            "console_duas_janelas": True})
        p.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            r.stable(self.root, active, support, verifier, self.now)
        d["homologacao_operacional"]["confirmado_em"] = (self.now-timedelta(days=31)).isoformat()
        p.write_text(json.dumps(d))
        self.assertEqual(r.stable(self.root, active, support, verifier, self.now), (0,1,0))

    def test_restauracao_e_quarentena_e_purga_com_backups(self):
        archive, sha = r.archive_for(self.app, self.sha, self.root/"backups", self.work)
        r.verify_zip(archive, self.sha, self.work)
        q = Path(r.quarantine(self.app, self.row, archive, sha, self.work, self.now))
        self.assertFalse(self.app.exists())
        self.assertTrue((q/r.APP).exists())
        verify = Mock()
        self.assertEqual(r.purge(self.root,self.work,(0,5,0),set(),verify,self.now), [])
        verify.assert_not_called()
        later = self.now + timedelta(days=31)
        verify.side_effect = ValueError("Kingston ausente")
        self.assertIn("preservado", r.purge(self.root,self.work,(0,5,0),set(),verify,later)[0])
        self.assertTrue((q/r.APP).exists())
        verify.side_effect = None
        self.assertEqual(r.purge(self.root,self.work,(0,5,0),{(0,1,0)},verify,later), [])
        self.assertTrue((q/r.APP).exists())
        self.assertIn("recuperavel", r.purge(self.root,self.work,(0,5,0),set(),verify,later)[0])
        self.assertFalse((q/r.APP).exists())
        self.assertTrue(archive.exists())
        r.verify_zip(archive,self.sha,self.work)

    def test_copias_sem_nuvem_ou_sem_kingston_nao_autorizam(self):
        archive, sha = r.archive_for(self.app, self.sha, self.root/"backups", self.work)
        drop = self.root/"drop"
        king = self.root/"king"
        for dest in (drop,king):
            dest.mkdir()
            (dest/archive.name).write_bytes(archive.read_bytes())
        with patch.object(r.os.path,"ismount",return_value=False):
            with self.assertRaises(ValueError):
                r.confirm_copies(self.root,archive,sha,drop,king,king)
        with patch.object(r.os.path,"ismount",return_value=True), patch.object(r,"cloud_hash",return_value="b"*64):
            with self.assertRaises(ValueError):
                r.confirm_copies(self.root,archive,sha,drop,king,king)
        with patch.object(r.os.path,"ismount",return_value=True), patch.object(r,"cloud_hash",return_value=sha):
            r.confirm_copies(self.root,archive,sha,drop,king,king)

    def test_sem_homologacao_somente_inventario(self):
        with patch.object(r.b,"carregar_verificador"), patch.object(r,"inventory",return_value=[self.row]), patch.object(r,"stable",side_effect=ValueError("pendente")), patch.object(r,"archive_for") as create:
            report = r.run(self.root, apps=self.root, support=self.root, force=True, now=self.now)
        self.assertEqual(report["estado"],"somente_inventario")
        create.assert_not_called()
        self.assertTrue(self.app.exists())
        self.assertEqual(r.read(self.work/"ultimo.json")["motivo"],"pendente")


if __name__ == "__main__":
    unittest.main()
