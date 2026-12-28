import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import via_expressa


class ViaExpressaTest(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.lote = Path(pasta.name) / "Lote_01"
        for nome in ("_capas", "_metadados"):
            (self.lote / nome).mkdir(parents=True, exist_ok=True)
        self.pdf = self.lote / "livro.pdf"
        self.pdf.write_bytes(b"%PDF-1.7\n PDF de teste")
        self.capa = self.lote / "_capas/capa.jpg"
        Image.new("RGB", (12, 16)).save(self.capa)
        self.json = self.lote / "_metadados/ficha.json"
        chicago = {"bibliografia": "Porto Alegre: Editora, 2026.",
                   "nota_completa": "(Porto Alegre: Editora, 2026).",
                   "autor_data": "2026. Porto Alegre: Editora.",
                   "nota_curta": "Autor, Livro."}
        self.ficha = {
            "contrato_pacote": via_expressa.CONTRATO, "tombo_id": "NOVO-1",
            "titulo": "Livro", "lugar": "Porto Alegre", "idioma": "por",
            "status_ocr": "OCR aprovado", "situacao": "pronto para cadastro",
            "tipo_documento": "livro", "pdf_preparado": "livro.pdf", "capa": "_capas/capa.jpg",
            "hash_pdf_preparado": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
            "chicago": {"edicao_17": dict(chicago), "edicao_18": dict(chicago), **chicago},
        }
        self.gravar_ficha()
        self.item = {
            "tombo_id": "NOVO-1", "estado": "apto", "arquivo": "livro.pdf",
            "pdf": self.ref(self.pdf), "capa": self.ref(self.capa), "ficha": self.ref(self.json),
            "evidencias": {
                "idioma": {"atual": "por"},
                "edicao_cidade": {"lugar": "Porto Alegre", "confirmada": True},
                "ocr_legibilidade": {"legivel": True}, "tipo_obra": "livro",
            },
        }
        self.dados = {"contrato_pacote": via_expressa.CONTRATO, "lote_id": self.lote.name,
                      "revisao_lote": "2026-12-27", "itens": [self.item]}

    def ref(self, arquivo):
        return {"caminho_relativo": str(arquivo.relative_to(self.lote)),
                "tamanho_bytes": arquivo.stat().st_size,
                "sha256": hashlib.sha256(arquivo.read_bytes()).hexdigest()}

    def gravar_ficha(self):
        self.json.write_text(json.dumps(self.ficha), encoding="utf-8")

    def simular(self, raiz=None):
        (self.lote / via_expressa.MANIFESTO).write_text(json.dumps(self.dados), encoding="utf-8")
        with patch("via_expressa.shutil.which", return_value="/bin/true"), patch(
            "via_expressa.amostrar_pdf", return_value={"paginas": 42}
        ) as amostra, patch("requests.sessions.Session.request",
                             side_effect=AssertionError("chamada de rede na simulação")):
            resultado = via_expressa.simular(self.lote, raiz)
        return resultado, amostra

    def test_manifesto_estruturado_e_auditoria_local(self):
        self.ficha.update(revisao_manual_aprovada=True, origem_decisao_revisao="humana")
        self.gravar_ficha()
        self.item["ficha"] = self.ref(self.json)
        with patch("validacao_bibliografica.auditar", return_value=[]) as auditar:
            resultado, amostra = self.simular()
        self.assertEqual(resultado["totais"], {"itens": 1, "aptos": 1, "revisar": 0, "cadastros": 0})
        self.assertNotIn("revisao_manual_aprovada", auditar.call_args.args[0])
        amostra.assert_called_once()

    def test_estado_revisar_preserva_motivo_sem_amostrar_pdf(self):
        self.item.update(estado="revisar", motivos=["indicativo_secao_de_resenhas"])
        resultado, amostra = self.simular()
        self.assertEqual(resultado["itens"][0]["motivos"], ["indicativo_secao_de_resenhas"])
        amostra.assert_not_called()

    def test_outro_tipo_preserva_destino_e_referencias_sem_validar_como_livro(self):
        self.item.update(estado="outro_tipo", motivos=["outro_tipo:resenha"],
                         fila_destino="artigos", proximo_passo="conferir autoria")
        resultado, amostra = self.simular()
        self.assertEqual(resultado["totais"], {"itens": 1, "aptos": 0, "revisar": 0,
                                                "outro_tipo": 1, "cadastros": 0})
        self.assertEqual(resultado["itens"][0]["fila_destino"], "artigos")
        self.assertEqual(resultado["itens"][0]["motivos"], ["outro_tipo:resenha"])
        self.assertFalse(resultado["arquivos_sem_referencia"])
        amostra.assert_not_called()

    def test_hash_diferente_bloqueia(self):
        self.pdf.write_bytes(self.pdf.read_bytes().replace(b"teste", b"troca"))
        resultado, amostra = self.simular()
        self.assertIn("copia de envio mudou", resultado["itens"][0]["motivos"][0])
        amostra.assert_not_called()

    def test_cidade_na_edicao_18_e_obrigatoria(self):
        self.ficha["chicago"]["edicao_18"]["autor_data"] = "2026. Editora."
        self.gravar_ficha()
        self.item["ficha"] = self.ref(self.json)
        resultado, _ = self.simular()
        self.assertIn("cidade ausente", resultado["itens"][0]["motivos"][0])

    def test_caminho_externo_bloqueado_e_orfao_visivel(self):
        self.item["pdf"]["caminho_relativo"] = "../livro.pdf"
        resultado, _ = self.simular()
        self.assertIn("fora do lote", resultado["itens"][0]["motivos"][0])
        self.assertIn("livro.pdf", resultado["arquivos_sem_referencia"])

    def test_le_manifesto_legado_preservando_os_desviados(self):
        self.dados = {"lote": self.lote.name, "contrato_pacote": via_expressa.CONTRATO,
                      "desviados_para_esteira_normal": [{"motivo": "OCR"}],
                      "itens": [{"tombo_id": "NOVO-1", "arquivo": "livro.pdf",
                                 "pdf_remoto": "Drive/Lote_01/livro.pdf",
                                 "capa_remota": "Drive/Lote_01/_capas/capa.jpg",
                                 "metadados_remoto": "Drive/Lote_01/_metadados/ficha.json",
                                 "hash_sha256": self.ficha["hash_pdf_preparado"]}]}
        resultado, _ = self.simular()
        self.assertEqual(resultado["totais"]["aptos"], 1)
        self.assertEqual(resultado["desviados_manifesto_legado"], [{"motivo": "OCR"}])

    def test_diario_prevalece_sem_ser_regravado(self):
        raiz = self.lote.parent / "livros"
        controle = raiz / "_controle"
        controle.mkdir(parents=True)
        diario = controle / "envios-api.json"
        diario.write_text(json.dumps({"envios": {self.ficha["hash_pdf_preparado"]: {
            "estado": "resultado incerto - nao reenviar sem conferencia"}}}), encoding="utf-8")
        antes = diario.read_bytes()
        resultado, amostra = self.simular(raiz)
        self.assertIn("já consta no diário", resultado["itens"][0]["motivos"][0])
        self.assertEqual(diario.read_bytes(), antes)
        amostra.assert_not_called()

    def test_rclone_confere_ids_e_remove_temporario(self):
        tabela = []
        for papel in via_expressa.ANEXOS:
            ref = self.item[papel]
            ref["drive_id"] = f"id-{papel}"
            tabela.append({"Path": ref["caminho_relativo"], "Size": ref["tamanho_bytes"],
                           "ID": ref["drive_id"]})
        manifesto = json.dumps(self.dados).encode()
        destinos = []

        def executar(_origem, acao, *args, prazo):
            if acao == "lsjson":
                return json.dumps(tabela).encode()
            if acao == "cat":
                return manifesto
            self.assertEqual(acao, "copy")
            destino = Path(args[-1])
            destinos.append(destino)
            lista = Path(args[args.index("--files-from-raw") + 1]).read_text().splitlines()
            self.assertEqual(len(lista), 3)
            for rel in lista:
                arquivo = destino / rel
                arquivo.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.lote / rel, arquivo)
            return b""

        with patch.object(via_expressa.OrigemRclone, "executar", autospec=True,
                          side_effect=executar), patch(
            "via_expressa.shutil.which", return_value="/bin/true"
        ), patch("via_expressa.amostrar_pdf", return_value={"paginas": 42}):
            resultado = via_expressa.simular(None, origem_rclone="drive:Expressa/Lote_01")
            self.assertEqual(resultado["totais"]["aptos"], 1)
            self.assertFalse(destinos[0].parent.exists())
            tabela[0]["ID"] = "id-de-outra-versao"
            resultado = via_expressa.simular(None, origem_rclone="drive:Expressa/Lote_01")
            self.assertIn("ID do arquivo diverge", resultado["itens"][0]["motivos"][0])
            self.assertEqual(len(destinos), 1)

    def test_relatorio_da_revisao_lida_quando_manifesto_muda(self):
        manifesto = self.lote / via_expressa.MANIFESTO
        manifesto.write_text(json.dumps(self.dados), encoding="utf-8")
        with patch("via_expressa.shutil.which", return_value="/bin/true"), patch(
            "via_expressa.amostrar_pdf", return_value={"paginas": 42}
        ):
            resultado = via_expressa.simular(
                self.lote, progresso=lambda *_: manifesto.write_text("{}", encoding="utf-8")
            )
        self.assertFalse(resultado["revisao_confirmada"])
        self.assertEqual(resultado["totais"]["cadastros"], 0)


if __name__ == "__main__":
    unittest.main()
