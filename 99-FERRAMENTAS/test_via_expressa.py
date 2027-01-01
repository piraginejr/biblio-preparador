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

    def preparar_material(self, subtipo, **campos):
        self.item.update(estado="outro_tipo", fila_destino="materiais")
        self.item["evidencias"]["tipo_obra"] = subtipo
        self.ficha.update(tipo_documento=subtipo, situacao="outro_tipo",
                          nmAutor0="Silva, Ana", pendencias="", **campos)
        self.gravar_ficha()
        self.item["ficha"] = self.ref(self.json)

    def test_tese_e_dissertacao_sem_inventar_edicao(self):
        self.preparar_material("tese_ou_dissertacao", universidade="Universidade Exemplo",
                               tipo_tese="Dissertação", doi="10.0000/teste")
        resultado, _ = self.simular()
        self.assertEqual("apto_material", resultado["itens"][0]["estado"])
        self.assertEqual("documento", resultado["itens"][0]["tipo_api"])
        self.assertEqual("tese_ou_dissertacao", self.ficha["tipo_documento"])

    def test_artigo_usa_campos_documentados_e_nao_sobrescreve_serie(self):
        self.preparar_material("artigo_de_jornal", titulo_publicacao="Jornal Exemplo",
                               ano="2024", series="Série especial", issn="0000-0000")
        resultado, _ = self.simular()
        self.assertEqual("apto_material", resultado["itens"][0]["estado"])
        self.assertEqual("artigo de jornal", resultado["itens"][0]["tipo_api"])
        via = via_expressa.OrigemLocal(self.lote)
        arquivos, hashes = via_expressa.referencias(via, self.item, False)
        locais = {k: via_expressa.resolver(via.raiz, str(v), *via_expressa.ANEXOS[k][1:])
                  for k, v in arquivos.items()}
        ficha = via_expressa.conferir_ficha(via.raiz, self.item, locais, hashes, False)
        self.assertEqual("Série especial", ficha["series"])
        self.assertEqual("2024", ficha["data"])
        self.ficha["periodico"] = "Outro jornal"
        self.gravar_ficha(); self.item["ficha"] = self.ref(self.json)
        resultado, _ = self.simular()
        self.assertEqual("outro_tipo", resultado["itens"][0]["estado"])
        self.assertIn("divergentes", " ".join(resultado["itens"][0]["motivos"]))

    def test_documento_anonimo_sem_pendencia_mas_fragmento_nao_e_documento(self):
        self.preparar_material("documento")
        self.ficha.pop("nmAutor0")
        self.gravar_ficha(); self.item["ficha"] = self.ref(self.json)
        resultado, _ = self.simular()
        self.assertEqual("apto_material", resultado["itens"][0]["estado"])
        self.item["evidencias"]["tipo_obra"] = "obra_fracionada_capitulos"
        self.ficha["tipo_documento"] = "obra_fracionada_capitulos"
        self.gravar_ficha(); self.item["ficha"] = self.ref(self.json)
        resultado, amostra = self.simular()
        self.assertEqual("outro_tipo", resultado["itens"][0]["estado"])
        self.assertIn("sem rota", resultado["itens"][0]["motivo_encaminhamento"])
        amostra.assert_not_called()

    def test_outro_tipo_pendente_passa_pela_ia_antes_da_bancada(self):
        self.preparar_material("tese")
        self.ficha["pendencias"] = "autoria não comprovada"
        self.gravar_ficha(); self.item["ficha"] = self.ref(self.json)
        raiz = self.lote.parent / "livros"; raiz.mkdir()
        rel, _ = self.simular(raiz)
        origem = str(self.lote)
        envio.salvar(envio.controle_lote(raiz, origem) / "validacao.json", rel)
        st = envio.estado(raiz, origem)
        self.assertTrue(st["pendencias"][0]["ia_elegivel"])
        self.assertEqual("outro_tipo", st["pendencias"][0]["estado"])
        with patch("consultar_claude.status", return_value={"ativo": True}), patch.object(
                envio, "analisar_pendencia") as analisar:
            envio.analisar_pendencias(raiz, origem, rel["manifesto_sha256"])
            analisar.assert_called_once_with(raiz, origem, rel["manifesto_sha256"], self.item["tombo_id"])

    def test_ia_documental_nao_libera_cadastro_ou_muda_ficha(self):
        self.preparar_material("tese")
        self.ficha["pendencias"] = "autoria não comprovada"
        self.gravar_ficha(); self.item["ficha"] = self.ref(self.json)
        raiz = self.lote.parent / "livros"; raiz.mkdir()
        rel, _ = self.simular(raiz)
        origem = str(self.lote); sha = rel["manifesto_sha256"]
        pasta = envio.controle_lote(raiz, origem)
        envio.salvar(pasta/"validacao.json", rel)
        original = self.json.read_bytes()
        prep = Mock(); prep.paginas_pdftotext.return_value = ["Tese de exemplo"]
        api = via_expressa.carregar_motor("api_ia_teste", "enviar-livro-api.py")
        with patch("consultar_claude.status", return_value={"ativo": True}), patch(
                "consultar_claude.analisar", return_value={"estado": "analisado", "aprovacao": {"indevida": True}}), patch.object(
                via_expressa, "carregar_motor", side_effect=[prep, api]):
            envio.analisar_pendencia(raiz, origem, sha, self.item["tombo_id"])
        resultado = envio.ler(pasta/("ia-"+sha+".json"))[self.item["tombo_id"]]
        self.assertEqual("documento", resultado["rota_material"])
        self.assertNotIn("aprovacao", resultado)
        self.assertEqual(original, self.json.read_bytes())

    def test_revalidacao_obrigatoria_sem_apagar_estado_confirmado(self):
        r, _ = self.simular()
        self.assertIsNone(envio.bloqueio(r) or None)
        r.pop("contrato_validacao")
        self.assertIn("Revalide", envio.bloqueio(r))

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

    def test_ciclo_sem_envio_processa_uma_vez_todas_as_pendencias(self):
        raiz, origem, sha = self._configurar_envio()
        inicial = dict(sha=sha, motivo_bloqueio="", pendencias=[
            {"ia_elegivel": True, "tombo": "A", "ia": None},
            {"ia_elegivel": True, "tombo": "B", "ia": {"estado": "analisado"}}])
        final = dict(inicial, andamento={"apto": 1}, pendentes=1,
                     materiais_pendentes=0, correspondencias=0, aprovados_ia=1)
        with patch.object(envio, "validar_lote") as validar, patch.object(
                envio, "estado", side_effect=[inicial, final]), patch.object(
                envio, "analisar_pendencias") as ia, patch.object(envio, "enviar_lote") as enviar:
            envio.processar_lote(raiz, origem)
        validar.assert_called_once_with(raiz, origem)
        ia.assert_called_once_with(raiz, origem, sha)
        enviar.assert_not_called()

    def test_ciclo_envio_limitado_ao_escopo_e_revisao(self):
        raiz, origem, sha = self._configurar_envio()
        estado = dict(sha=sha, motivo_bloqueio="", pendencias=[], andamento={},
                      pendentes=1, materiais_pendentes=2, correspondencias=0, aprovados_ia=0)
        with patch.object(envio, "validar_lote"), patch.object(
                envio, "estado", return_value=estado), patch.object(
                envio, "analisar_pendencias") as ia, patch.object(envio, "enviar_lote") as enviar:
            envio.processar_lote(raiz, origem, escopo="documentos")
        ia.assert_not_called()
        enviar.assert_called_once_with(raiz, origem, sha, escopo="documentos")

    def test_ciclo_revisao_mudou_impede_envio(self):
        raiz, origem, sha = self._configurar_envio()
        estado = dict(sha=sha, motivo_bloqueio="", pendencias=[])
        with patch.object(envio, "validar_lote"), patch.object(
                envio, "estado", side_effect=[estado, dict(estado, sha="outro")]), patch.object(
                envio, "enviar_lote") as enviar:
            with self.assertRaisesRegex(ValueError, "revisão mudou"):
                envio.processar_lote(raiz, origem, escopo="todos")
        enviar.assert_not_called()

    def test_escopo_documentos_exclui_livro_mesmo_apto(self):
        raiz, origem, sha = self._configurar_envio()
        with patch.object(envio, "cadastrar") as cadastrar:
            envio.enviar_lote(raiz, origem, sha, escopo="documentos")
        cadastrar.assert_not_called()
        self.assertEqual(1, envio.estado(raiz, origem)["pendentes"])

    def test_escopo_documentos_inclui_tese_e_preserva_livros(self):
        self.preparar_material("tese_ou_dissertacao", universidade="Universidade Exemplo",
                               tipo_tese="Dissertação")
        raiz = self.lote.parent / "livros"
        raiz.mkdir()
        rel, _ = self.simular(raiz)
        self.assertEqual(1, rel["totais"]["apto_material"])
        origem, sha = str(self.lote), rel["manifesto_sha256"]
        envio.salvar(envio.controle_lote(raiz, origem) / "validacao.json", rel)
        api = unittest.mock.MagicMock()
        with patch("via_expressa.carregar_motor", return_value=api), patch.object(
                envio, "cadastrar", return_value={"estado": "cadastrado", "id": 123}) as cadastrar:
            envio.enviar_lote(raiz, origem, sha, escopo="livros")
            cadastrar.assert_not_called()
            envio.enviar_lote(raiz, origem, sha, escopo="documentos")
            envio.enviar_lote(raiz, origem, sha, escopo="documentos")
            cadastrar.assert_called_once()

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

    def test_evidencia_preserva_ficha_original_campos_nao_mapeados_e_payload(self):
        self.ficha.update(doi="10.0000/teste", paginas_impressas="34–45",
                          volume="2", metadado_futuro={"valor": "preservar"})
        self.gravar_ficha(); self.item["ficha"] = self.ref(self.json)
        self.simular()
        raiz = self.lote.parent / "livros"
        origem = via_expressa.OrigemLocal(self.lote)
        api = via_expressa.carregar_motor("api_evidencia", "enviar-livro-api.py")
        sessao = Mock()
        with patch("validacao_bibliografica.auditar", return_value=[]), patch.object(
                via_expressa, "amostrar_pdf", return_value={"paginas": 42}), patch.object(
                api, "consultar_livro", return_value={"encontrado": True, "id": 900}):
            r = envio.cadastrar(self.item, origem, origem.manifesto(), raiz, api, None, sessao, "teste")
            r2 = envio.cadastrar(self.item, origem, origem.manifesto(), raiz, api, None, sessao, "teste")
            sessao.post.assert_not_called()
        self.assertEqual("correspondencia", r["estado"])
        ref = r["evidencia_metadados"]
        self.assertEqual(ref, r2["evidencia_metadados"])
        arquivo = raiz / ref["arquivo"]
        self.assertEqual(ref["sha256"], hashlib.sha256(arquivo.read_bytes()).hexdigest())
        evidencia = json.loads(arquivo.read_bytes())
        self.assertEqual(self.ficha, evidencia["ficha_original"])
        self.assertEqual("34–45", evidencia["ficha_original"]["paginas_impressas"])
        self.assertEqual("10.0000/teste", evidencia["payload_previsto"]["doi"])
        self.assertNotIn("paginas_impressas", evidencia["payload_previsto"])

    def test_conferencia_tipo_por_id_nao_cadastra_nem_altera(self):
        api = via_expressa.carregar_motor("api_confere_tipo", "enviar-livro-api.py")
        sessao = Mock()
        r = Mock(status_code=200)
        r.json.return_value = {"encontrado": True, "candidatos": [{"id": 900, "tipo": 5}]}
        with patch.object(api, "post_consulta_com_espera", return_value=r) as consultar:
            self.assertEqual("confirmado", envio.conferir_tipo_remoto(api, sessao, "teste", 900, "documento")["estado"])
            self.assertEqual({"action": "consultar_livro", "id": 900}, consultar.call_args.args[2])
            self.assertEqual("divergente", envio.conferir_tipo_remoto(api, sessao, "teste", 900, "livro")["estado"])
        with patch.object(api, "post_consulta_com_espera", side_effect=OSError):
            self.assertEqual("pendente", envio.conferir_tipo_remoto(api, sessao, "teste", 900, "documento")["estado"])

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
                                            "datacriacao": "2026-12-29"}) as enviar, patch.object(
                envio, "conferir_tipo_remoto", return_value={"estado": "pendente", "tipo_esperado": "1"}) as conferir:
            r = envio.cadastrar(self.item, via, via.manifesto(), raiz, api, None, sessao, "teste")
            self.assertEqual(200, r["id"])
            self.assertEqual("cadastrado", r["estado"])
            self.assertEqual("pendente", r["conferencia_tipo"]["estado"])
            self.assertEqual("livro", r["tipo_api"])
            self.assertEqual(enviar.call_args.kwargs["evidencia_via"], r["evidencia_metadados"])
            conferir.assert_called_once_with(api, sessao, "teste", 200, "livro")
            self.assertTrue(enviar.call_args.kwargs["realmente"])
            self.assertFalse(enviar.call_args.args[0].exists())


if __name__ == "__main__":
    unittest.main()
