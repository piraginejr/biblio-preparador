import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import via_expressa_limpeza as limpeza


class LimpezaBackupTest(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.base = Path(pasta.name).resolve()
        self.raiz = self.base / "livros"
        self.catalogo = self.base / "Catalogo"
        self.origem = self.raiz / "30-ARQUIVADOS" / "livro.pdf"
        self.origem.parent.mkdir(parents=True)
        self.origem.write_bytes(b"%PDF-1.7 exemplo")
        self.copia = self.catalogo / "123" / "123_arquivo_digital.pdf"
        self.copia.parent.mkdir(parents=True)
        self.lixeira = self.base / "Lixeira"
        self.local = Mock()
        self.local.liberar_espaco.return_value = {
            "itens": [{"id_remoto": 123, "arquivos": ["30-ARQUIVADOS/livro.pdf"]}]}
        self.local._destino_lixeira.side_effect = lambda pasta, origem, _: pasta / origem.name
        controle = self.raiz / "_controle"
        controle.mkdir()
        (controle / "envios-api.json").write_text(json.dumps({
            "envios": {"hash": {"estado": "cadastrado", "id_remoto": 123}}
        }))

    def simular(self):
        return limpeza.simular(self.raiz, limpeza.CatalogoBackup(self.raiz, str(self.catalogo)),
                               self.local)

    def test_aguarda_backup_diario_e_preserva_copia_autentica(self):
        self.assertFalse(self.simular()["aptos"])
        self.copia.write_bytes(self.origem.read_bytes())
        plano = self.simular()
        self.assertEqual(1, len(plano["aptos"]))
        self.assertTrue(self.origem.is_file())
        limpeza.executar(self.raiz, limpeza.status(self.raiz)["sha"], self.local, self.lixeira)
        self.assertTrue(self.copia.is_file())
        self.assertFalse(self.origem.exists())
        self.assertTrue((self.lixeira / self.origem.name).is_file())

    def test_reconfere_hash_depois_da_previa(self):
        self.copia.write_bytes(self.origem.read_bytes())
        self.simular()
        self.copia.write_bytes(b"alterado")
        limpeza.executar(self.raiz, limpeza.status(self.raiz)["sha"], self.local, self.lixeira)
        self.assertTrue(self.origem.is_file())
        self.assertFalse(self.lixeira.exists())
