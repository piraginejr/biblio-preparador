"""Regressões de contrato do OCR recuperado, sem modelos/rede/OCR real."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


SPEC = importlib.util.spec_from_file_location(
    "biblio_ocr_neural",
    Path(__file__).resolve().parents[1] / "99-FERRAMENTAS" / "biblio_ocr_neural.py",
)
ocr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ocr)


class OcrNeuralTest(unittest.TestCase):
    def tearDown(self):
        ocr.obter_motor.cache_clear()

    def test_preferir_modelo_latino_e_reutilizar_motor(self):
        box = [(0, 0), (1, 0), (1, 1), (0, 1)]
        motor = Mock(return_value=SimpleNamespace(boxes=[box], txts=["Texto"], scores=[0.9]))
        factory = Mock(return_value=motor)
        provider = SimpleNamespace(
            LangRec=SimpleNamespace(LATIN="latino"),
            ModelType=SimpleNamespace(MOBILE="mobile"),
            OCRVersion=SimpleNamespace(PPOCRV5="v5"),
            RapidOCR=factory,
        )
        with patch.dict("sys.modules", {"rapidocr": provider}):
            self.assertEqual(ocr.reconhecer("imagem.png"), [(box, "Texto", 0.9)])
            self.assertEqual(ocr.reconhecer("outra.png"), [(box, "Texto", 0.9)])
        factory.assert_called_once_with(params={
            "Rec.lang_type": "latino",
            "Rec.ocr_version": "v5",
            "Rec.model_type": "mobile",
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        })

    def test_fallback_para_rapidocr_legado(self):
        esperado = [[[(0, 0)], "texto", 0.8]]
        factory = Mock(return_value=Mock(return_value=(esperado, None)))
        with patch.dict("sys.modules", {"rapidocr": None, "rapidocr_onnxruntime": SimpleNamespace(RapidOCR=factory)}):
            self.assertEqual(ocr.reconhecer("imagem.png"), esperado)
        factory.assert_called_once_with(intra_op_num_threads=2, inter_op_num_threads=1)

    def test_sem_provedor_nao_interrompe_o_fluxo(self):
        with patch.dict("sys.modules", {"rapidocr": None, "rapidocr_onnxruntime": None}):
            self.assertEqual(ocr.reconhecer("imagem.png"), [])

    def test_erro_de_inferencia_nao_inventa_texto(self):
        with patch.object(ocr, "obter_motor", return_value=(Mock(side_effect=RuntimeError("falha")), False)):
            self.assertEqual(ocr.reconhecer("imagem.png"), [])


if __name__ == "__main__":
    unittest.main()
