#!/usr/bin/env python3
"""Homologação isolada da Via Expressa: testes unitários e PDF sintético real."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime

MODULOS = (
    "test_via_expressa", "test_via_expressa_limpeza",
    "test_validacao_bibliografica", "test_enviar_livro_api",
    "test_duplicado_historico", "test_bancada_falhas_envio",
    "test_autores_api_compostos",
)
TEXTO = (
    "Uma leitura cuidadosa permite que cada pessoa conheca melhor as palavras.",
    "Para compreender uma obra, pesquisamos cada documento com bastante cuidado.",
    "A biblioteca preserva uma memoria coletiva dos leitores nas comunidades.",
    "Os materiais foram organizados com uma metodologia de pesquisa documental.",
    "Cada pessoa pode descobrir novas ideias para uma sociedade mais justa.",
    "Uma colecao bem documentada torna possivel verificar os dados das obras.",
    "Para isso, conservamos as fontes e comparamos uma ficha com o exemplar.",
    "Os resultados das pesquisas foram preparados para consulta dos estudantes.",
)


def pdf_sintetico(caminho):
    """PDF com texto próprio, uma página, fonte padrão e xref verificável."""
    linhas = ["Memoria das bibliotecas", "Ana Silva", "Curitiba: Editora Exemplo, 2023.", *TEXTO]
    # Linhas intencionalmente curtas e exclusivamente ASCII para a fonte padrão.
    stream = ("BT /F1 11 Tf 15 TL 40 750 Td\n" +
              "\n".join(f"({linha}) Tj T*" for linha in linhas) + "\nET\n").encode("ascii")
    objetos = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
    )
    dados = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for numero, objeto in enumerate(objetos, 1):
        offsets.append(len(dados))
        dados.extend(f"{numero} 0 obj\n".encode() + objeto + b"\nendobj\n")
    xref = len(dados)
    dados.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        dados.extend(f"{offset:010d} 00000 n \n".encode())
    dados.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    caminho.write_bytes(dados)


class IntegracaoLocal(unittest.TestCase):
    @unittest.skipUnless(shutil.which("pdfinfo") and shutil.which("pdftotext"),
                         "Poppler (pdfinfo/pdftotext) não disponível")
    def test_trio_real_com_pdf_jpeg_e_manifesto(self):
        import via_expressa as via
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            lote = Path(td) / "lote_teste_sintetico"
            (lote / "_capas").mkdir(parents=True)
            (lote / "_metadados").mkdir()
            pdf = lote / "amostra.pdf"
            capa = lote / "_capas/amostra.jpg"
            ficha = lote / "_metadados/amostra.json"
            manifesto = lote / via.MANIFESTO
            pdf_sintetico(pdf)
            Image.new("RGB", (120, 160), (30, 60, 90)).save(capa, "JPEG")

            def ref(p):
                dados = p.read_bytes()
                return {"caminho_relativo": p.relative_to(lote).as_posix(),
                        "tamanho_bytes": len(dados), "sha256": hashlib.sha256(dados).hexdigest()}

            bloco = {
                "bibliografia": "Silva, Ana. Memoria das bibliotecas. Curitiba: Editora Exemplo, 2023.",
                "nota_completa": "Ana Silva, Memoria das bibliotecas (Curitiba: Editora Exemplo, 2023).",
                "autor_data": "Silva, Ana. 2023. Memoria das bibliotecas. Curitiba: Editora Exemplo.",
                "nota_curta": "Silva, Memoria das bibliotecas.",
            }
            dados = {
                "contrato_pacote": via.CONTRATO, "tombo_id": "SINTETICO-01",
                "titulo": "Memoria das bibliotecas", "nmAutor0": "Silva, Ana",
                "lugar": "Curitiba", "editora": "Editora Exemplo", "data": "2023",
                "idioma": "por", "nPaginas": 1,
                "status_ocr": "OCR aprovado", "situacao": "pronto para cadastro",
                "tipo_documento": "livro", "pdf_preparado": "amostra.pdf",
                "capa": "_capas/amostra.jpg", "hash_pdf_preparado": ref(pdf)["sha256"],
                "chicago": {**bloco, "edicao_17": dict(bloco), "edicao_18": dict(bloco)},
            }
            item = {
                "tombo_id": "SINTETICO-01", "estado": "apto", "arquivo": "amostra.pdf",
                "pdf": ref(pdf), "capa": ref(capa),
                "evidencias": {"idioma": {"atual": "por"},
                               "edicao_cidade": {"lugar": "Curitiba", "confirmada": True},
                               "ocr_legibilidade": {"legivel": True}, "tipo_obra": "livro"},
            }

            def publicar():
                ficha.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
                item["ficha"] = ref(ficha)
                manifesto.write_text(json.dumps({"contrato_pacote": via.CONTRATO,
                    "lote_id": lote.name, "revisao_lote": "teste", "itens": [item]},
                    ensure_ascii=False), encoding="utf-8")

            publicar()
            antes = {p: p.read_bytes() for p in (pdf, capa, ficha, manifesto)}
            resultado = via.simular(lote)
            self.assertEqual(resultado["totais"], {"itens": 1, "aptos": 1,
                             "revisar": 0, "cadastros": 0}, resultado["itens"])
            self.assertTrue(resultado["revisao_confirmada"])
            self.assertEqual(resultado["itens"][0]["amostra_pdf"]["paginas"], 1)
            self.assertEqual({p: p.read_bytes() for p in antes}, antes)

            dados["nPaginas"] = 2
            publicar()
            resultado = via.simular(lote)
            self.assertEqual(resultado["totais"]["aptos"], 0)
            self.assertTrue(any("quantidade de páginas" in m for m in resultado["itens"][0]["motivos"]))
            self.assertEqual(resultado["totais"]["cadastros"], 0)


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--motor", type=Path, required=True)
    parser.add_argument("--relatorio", type=Path, required=True)
    args = parser.parse_args()
    motor = args.motor.resolve(strict=True)
    if not (motor / "via_expressa.py").is_file():
        raise SystemExit("Cópia isolada do motor não encontrada.")
    import sys
    import PIL
    import requests
    sys.path.insert(0, str(motor))
    os.chdir(motor)

    # Nenhum teste deve poder alcançar catálogo, provedor de IA ou Drive.
    with patch("socket.socket.connect", side_effect=AssertionError("rede bloqueada na homologação")), \
         patch("socket.socket.connect_ex", side_effect=AssertionError("rede bloqueada na homologação")), \
         patch("socket.create_connection", side_effect=AssertionError("rede bloqueada na homologação")):
        suite = unittest.defaultTestLoader.loadTestsFromNames(MODULOS)
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(IntegracaoLocal))
        resultado = unittest.TextTestRunner(verbosity=2).run(suite)

    relatorio = {
        "data": datetime.now().astimezone().isoformat(),
        "python": sys.version.split()[0], "pillow": PIL.__version__,
        "requests": requests.__version__,
        "poppler": {p: bool(shutil.which(p)) for p in ("pdfinfo", "pdftotext")},
        "testes_executados": resultado.testsRun,
        "aprovados": resultado.testsRun - len(resultado.failures) - len(resultado.errors) - len(resultado.skipped),
        "falhas": [str(t) for t, _ in resultado.failures],
        "erros": [str(t) for t, _ in resultado.errors],
        "ignorados": [{"teste": str(t), "motivo": m} for t, m in resultado.skipped],
        "escopo": "Lote sintético isolado e testes com mocks; nenhum cadastro ou acervo real.",
        "integracao_local_homologada": resultado.wasSuccessful() and not resultado.skipped,
    }
    with args.relatorio.open("x", encoding="utf-8") as f:
        json.dump(relatorio, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    return 0 if relatorio["integracao_local_homologada"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
