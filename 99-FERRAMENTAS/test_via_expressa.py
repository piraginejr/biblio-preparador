import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import via_expressa
import via_expressa_envio as envio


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

    def test_folheto_apto_usa_tipo_documento_e_remove_so_motivo_de_rota(self):
        tipo = "folheto_ou_livreto_igreja"
        destino = "folhetos_e_livretos"
        self.item.update(estado="outro_tipo", fila_destino=destino)
        self.item["evidencias"]["tipo_obra"] = tipo
        self.ficha.update(tipo_documento=tipo, situacao="outro_tipo",
                          nmAutor0="Igreja Exemplo",
                          pendencias=f"Fora da fila de livros ({tipo}); encaminhar para {destino}.")
        self.gravar_ficha()
        self.item["ficha"] = self.ref(self.json)
        resultado, amostra = self.simular()
        self.assertEqual(1, resultado["totais"]["apto_material"])
        self.assertEqual("documento", resultado["itens"][0]["tipo_api"])
        amostra.assert_called_once()
        self.ficha["pendencias"] = "autoria não comprovada"
        self.gravar_ficha()
        self.item["ficha"] = self.ref(self.json)
        resultado, amostra = self.simular()
        self.assertEqual("outro_tipo", resultado["itens"][0]["estado"])
        self.assertIn("pendências além", " ".join(resultado["itens"][0]["motivos"]))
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

    def test_cadastrado_permanece_confirmado_sem_pdf_na_origem(self):
        raiz = self.lote.parent / "livros"
        diario = raiz / "_controle" / "envios-api.json"
        envio.salvar(diario, {"envios": {self.item["pdf"]["sha256"]: {
            "estado": "cadastrado", "id_remoto": 321}}})
        self.pdf.unlink()
        resultado, amostra = self.simular(raiz)
        self.assertEqual(1, resultado["totais"]["ja_cadastrado"])
        self.assertEqual(0, resultado["totais"]["revisar"])
        self.assertEqual([], resultado["arquivos_sem_referencia"])
        amostra.assert_not_called()

    def test_correspondencia_tem_retomada_propria(self):
        raiz, origem, sha = self._configurar_envio()
        destino = envio.arquivo_envio(raiz, origem, sha)
        envio.salvar(destino, {"itens": {"NOVO-1": {"estado": "correspondencia", "id": 321}}})
        self.assertEqual(0, envio.estado(raiz, origem)["pendentes"])
        self.assertEqual(1, envio.estado(raiz, origem)["correspondencias"])
        api = unittest.mock.MagicMock()
        with patch("via_expressa.carregar_motor", return_value=api), patch.object(
                envio, "cadastrar", return_value={"estado": "cadastrado", "id": 456}) as cadastrar:
            envio.enviar_lote(raiz, origem, sha, rever=True)
            self.assertTrue(cadastrar.call_args.kwargs["rever"])
        self.assertEqual(0, envio.estado(raiz, origem)["correspondencias"])
        self.assertEqual(1, envio.estado(raiz, origem)["andamento"]["cadastrado"])

    def test_pasta_sem_manifesto_aparece_no_inventario(self):
        sem_manifesto = self.lote.parent / "Lote_03 (7)"
        sem_manifesto.mkdir()
        self.simular()
        lotes = envio.inventario_lotes(str(self.lote.parent))
        self.assertIn({"origem": str(sem_manifesto.resolve()), "pronto": False}, lotes)
        self.assertIn({"origem": str(self.lote.resolve()), "pronto": True}, lotes)

    def test_ia_aprova_apenas_imprenta_conferida_na_edicao(self):
        item = {**self.item, "motivos": ["cidade_edicao_ausente_no_pdf"]}
        ficha = {**self.ficha, "lugar": "", "editora": "Editora Exemplo", "data": "2023",
                 "nmAutor0": "Silva, Ana", "pendencias": "cidade_edicao_ausente_no_pdf"}
        sha = self.item["pdf"]["sha256"]
        trecho = "Curitiba: Editora Exemplo, 2023."
        analise = {"hash_pdf": sha, "sugestoes": [
            {"campo": "lugar", "valor": "Curitiba", "evidencias": [
                {"pagina": 1, "trecho": trecho}]}]}
        paginas = ["CIP\n" + trecho]
        aprovada = envio.correcao_editorial(item, ficha, paginas, analise, sha)
        self.assertEqual("Curitiba", aprovada["campos"]["lugar"])
        for edicao in ("edicao_17", "edicao_18"):
            for campo in ("bibliografia", "nota_completa", "autor_data"):
                self.assertIn("Curitiba", aprovada["campos"]["chicago"][edicao][campo])
        self.assertIsNone(envio.correcao_editorial(item, ficha, [trecho], analise, sha))
        self.assertIsNone(envio.correcao_editorial(item, ficha, ["CIP\nOutro trecho"], analise, sha))
        item["motivos"].append("prova_editorial")
        self.assertIsNone(envio.correcao_editorial(item, ficha, paginas, analise, sha))

    def _configurar_envio(self):
        raiz = self.lote.parent / "livros"
        relatorio, _ = self.simular(raiz)
        self.assertEqual(relatorio["totais"]["aptos"], 1)
        envio.salvar(envio.controle_lote(raiz, str(self.lote)) / "validacao.json", relatorio)
        return raiz, str(self.lote), relatorio["manifesto_sha256"]

    def test_envio_bloqueia_revisao_alterada(self):
        raiz, origem, sha = self._configurar_envio()
        (self.lote / via_expressa.MANIFESTO).write_text("{}", encoding="utf-8")
        with patch("via_expressa.carregar_motor") as motor:
            with self.assertRaisesRegex(ValueError, "manifesto mudou"):
                envio.enviar_lote(raiz, origem, sha)
            motor.assert_not_called()

    def test_retoma_sem_repetir_envio_e_preserva_revisao(self):
        raiz, origem, sha = self._configurar_envio()
        api = Mock()
        sessao = Mock()
        api.criar_sessao_api.return_value = unittest.mock.MagicMock()
        api.criar_sessao_api.return_value.__enter__.return_value = sessao
        with patch("via_expressa.carregar_motor", return_value=api), patch.object(
                envio, "cadastrar", return_value={"estado": "cadastrado", "id": 123}) as cadastrar:
            envio.enviar_lote(raiz, origem, sha)
            envio.enviar_lote(raiz, origem, sha)
            cadastrar.assert_called_once()
        estado = envio.estado(raiz, origem)
        self.assertEqual(0, estado["pendentes"])
        self.assertEqual({"cadastrado": 1}, estado["enviados"])

    def test_diario_oficial_impede_novo_cadastro_apos_validacao(self):
        raiz, origem, sha = self._configurar_envio()
        digest = self.ficha["hash_pdf_preparado"]
        envio.salvar(raiz / "_controle" / "envios-api.json",
                     {"envios": {digest: {"estado": "cadastrado", "id_remoto": 111}}})
        api = unittest.mock.MagicMock()
        with patch("via_expressa.carregar_motor", return_value=api), patch.object(
                envio, "cadastrar") as cadastrar:
            envio.enviar_lote(raiz, origem, sha)
            cadastrar.assert_not_called()
        self.assertEqual({"ja_cadastrado": 1}, envio.estado(raiz, origem)["enviados"])

    def test_cadastro_oficial_recebe_ficha_validada_e_checa_duplicidade(self):
        self.simular()
        raiz = self.lote.parent / "livros"
        raiz.mkdir()
        via = via_expressa.OrigemLocal(self.lote)
        api = via_expressa.carregar_motor("api_teste_via", "enviar-livro-api.py")
        sessao = Mock()
        with patch("validacao_bibliografica.auditar", return_value=[]), patch.object(
                via_expressa, "amostrar_pdf", return_value={"paginas": 42}), patch.object(
                api, "consultar_livro", return_value={"encontrado": False}), patch.object(
                api, "enviar", return_value={"estado": "cadastrado", "id_remoto": 200,
                                            "datacriacao": "2026-12-29"}) as enviar:
            r = envio.cadastrar(self.item, via, via.manifesto(), raiz, api, None, sessao, "teste")
            self.assertEqual(200, r["id"])
            self.assertTrue(enviar.call_args.kwargs["realmente"])
            self.assertFalse(enviar.call_args.args[0].exists())


if __name__ == "__main__":
    unittest.main()
