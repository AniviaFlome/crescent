"""OCR fast path: preprocess sizing, array handoff, warmup safety."""
import io

import pytest

from crescent.config import AppConfig, Profile, Region
from crescent.ocr.pipeline import OcrPipeline, OcrResult
from crescent.ocr.preprocess import preprocess_array, preprocess_for_ocr
from crescent.ocr.rapid import RapidOcrEngine


def _png(width: int, height: int) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), (240, 240, 235)).save(buf, format="PNG")
    return buf.getvalue()


def test_preprocess_small_image_keeps_size():
    arr, orig = preprocess_array(_png(800, 200))
    assert orig == (800, 200)
    assert arr is not None and arr.shape == (200, 800, 3)


def test_preprocess_big_image_is_capped():
    arr, orig = preprocess_array(_png(2000, 100))
    assert orig == (2000, 100)
    assert arr is not None
    assert max(arr.shape[0], arr.shape[1]) <= 1280
    assert arr.shape[1] == 1280  # longest side scaled to the cap


def test_preprocess_garbage_returns_none():
    arr, orig = preprocess_array(b"not a png")
    assert arr is None
    assert orig == (0, 0)


def test_preprocess_for_ocr_still_returns_png():
    out = preprocess_for_ocr(_png(800, 200))
    assert out[:8] == b"\x89PNG\r\n\x1a\n"


class _FakeRapid:
    def __init__(self):
        self.shapes: list = []

    def recognize_array(self, arr):
        self.shapes.append(tuple(arr.shape))
        h, w = arr.shape[0], arr.shape[1]
        return ["テスト"], [(10.0, 10.0, w / 2, h / 2)], 0.9, {"det": 1.0, "rec": 2.0}

    def warmup(self):
        return True


def test_ocr_pipeline_uses_array_and_scales_boxes_to_original():
    pipeline = OcrPipeline(mode="rapid", rapid=_FakeRapid())
    res = pipeline.run(_png(2000, 100))
    assert isinstance(res, OcrResult)
    assert res.text == "テスト"
    assert res.engine == "rapid"
    # arr is capped at 1280 wide; boxes must map back to capture coords.
    assert pipeline.rapid.shapes[0] == (64, 1280, 3)
    x, y, w, h = res.boxes[0]
    assert x == pytest.approx(10.0 * 2000 / 1280)
    assert w == pytest.approx(640.0 * 2000 / 1280)
    assert res.stage_ms["det"] == 1.0
    assert res.stage_ms["rec"] == 2.0
    assert res.stage_ms["preprocess"] >= 0


def test_ocr_pipeline_warmup_delegates():
    assert OcrPipeline(mode="rapid", rapid=_FakeRapid()).warmup() is True


def test_ocr_pipeline_warmup_never_raises():
    class _Boom:
        def warmup(self):
            raise RuntimeError("nope")

    assert OcrPipeline(mode="rapid", rapid=_Boom()).warmup() is False


def test_rapid_warmup_false_when_unavailable(monkeypatch):
    eng = RapidOcrEngine()
    monkeypatch.setattr(eng, "available", lambda: False)
    assert eng.warmup() is False


def test_rapid_engine_defaults_skip_classifier():
    eng = RapidOcrEngine()
    assert eng.use_cls is False
    assert eng.intra_op_num_threads >= 1
    assert eng.det_limit_type == "max"
    assert eng.det_limit_side_len == 960


def test_build_ocr_wires_speed_options():
    from crescent.pipeline import TranslationPipeline
    cfg = AppConfig(ocr_det_limit=736, ocr_threads=4, ocr_cls_enabled=True,
                    ocr_rec_model="/tmp/custom_rec.onnx", ocr_max_side=1000)
    pipeline = TranslationPipeline(cfg, Profile(name="t", region=Region(0, 0, 10, 10)))
    assert pipeline.ocr.max_side == 1000
    assert pipeline.ocr.rapid.use_cls is True
    assert pipeline.ocr.rapid.intra_op_num_threads == 4
    assert pipeline.ocr.rapid.det_limit_side_len == 736
    assert pipeline.ocr.rapid.rec_model_path == "/tmp/custom_rec.onnx"
