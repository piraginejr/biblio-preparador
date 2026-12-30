"""Reconhecimento local por RapidOCR/ONNX, compartilhado entre capas e PDFs."""

from functools import lru_cache


@lru_cache(maxsize=1)
def obter_motor():
    try:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

        return RapidOCR(params={
            "Rec.lang_type": LangRec.LATIN,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE,
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }), False
    except Exception:
        try:
            from rapidocr_onnxruntime import RapidOCR

            return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1), True
        except Exception:
            return None, False


def reconhecer(imagem):
    motor, legado = obter_motor()
    if motor is None:
        return []
    try:
        resultado = motor(str(imagem))
        if legado:
            return resultado[0] or []
        if resultado.boxes is not None and resultado.txts and resultado.scores is not None:
            return list(zip(resultado.boxes, resultado.txts, resultado.scores))
    except Exception:
        pass
    return []
