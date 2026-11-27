"""Shared capture -> OCR -> translate pipeline."""
import io

import pytest

from crescent.config import AppConfig, Profile, Region
from crescent.ocr.pipeline import OcrResult
from crescent.pipeline import (
    CaptureService,
    PipelineResult,
    TranslationPipeline,
    _image_size,
    _png_from_bgrx,
)
from crescent.translate.base import TranslateResult
from crescent.translate.chain import ChainResult, TranslationAttempt


def _png(width: int = 8, height: int = 4) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), (12, 34, 56)).save(buf, format="PNG")
    return buf.getvalue()


class FakeOcr:
    def __init__(self, text: str = "異議あり!", boxes=None, confidence: float = 0.87):
        self.text = text
        self.boxes = boxes or [(1.0, 2.0, 30.0, 12.0)]
        self.confidence = confidence

    def run(self, png: bytes) -> OcrResult:
        return OcrResult([self.text], self.text, "fake-ocr",
                         list(self.boxes), self.confidence)


class FakeChain:
    def __init__(self, result=None, errors=None, attempts=None):
        self.result = result
        self.errors = errors or []
        self.attempts = attempts or []
        self.calls = []

    def translate(self, text, src="Japanese", dst="English", context=None):
        self.calls.append((text, src, dst, list(context or [])))
        return ChainResult(self.result, list(self.errors),
                           list(self.attempts), total_ms=1)


def _profile(**kwargs) -> Profile:
    return Profile(name="test", region=Region(0, 0, 320, 120), **kwargs)


def test_png_bgrx_roundtrip():
    raw = bytes([0, 0, 255, 255]) * 6  # 3x2 BGRX pixels
    png = _png_from_bgrx(raw, 3, 2)
    assert _image_size(png) == (3, 2)


def test_image_size_of_garbage_is_zero():
    assert _image_size(b"not a png") == (0, 0)


def test_capture_prefers_portal_frame(monkeypatch):
    raw = bytes([0, 0, 0, 255]) * 16  # 4x4
    service = CaptureService(wayland=True)
    profile = Profile(name="test", region=Region(1, 1, 2, 2))
    result = service.grab(profile, (raw, 4, 4))
    assert result is not None
    assert result.backend == "portal"
    assert _image_size(result.png) == (2, 2)


def test_capture_wayland_backend_order(monkeypatch):
    calls = []
    monkeypatch.setattr("crescent.pipeline.grab_region_grim",
                        lambda *a: calls.append("grim") or None)
    monkeypatch.setattr(CaptureService, "_crop_screenshot",
                        staticmethod(lambda *a: calls.append("screenshot") or None))
    monkeypatch.setattr("crescent.pipeline.grab_region_mss",
                        lambda *a: calls.append("mss") or _png())
    service = CaptureService(wayland=True)
    result = service.grab(_profile())
    assert result is not None
    assert result.backend == "mss"
    assert calls == ["grim", "screenshot", "mss"]


def test_capture_x11_backend_order(monkeypatch):
    calls = []
    monkeypatch.setattr("crescent.pipeline.grab_region_mss",
                        lambda *a: calls.append("mss") or None)
    monkeypatch.setattr(CaptureService, "_crop_screenshot",
                        staticmethod(lambda *a: calls.append("screenshot") or None))
    monkeypatch.setattr("crescent.pipeline.grab_region_grim",
                        lambda *a: calls.append("grim") or _png())
    service = CaptureService(wayland=False)
    result = service.grab(_profile())
    assert result is not None
    assert result.backend == "grim"
    assert calls == ["mss", "screenshot", "grim"]


def test_capture_returns_none_when_all_backends_fail(monkeypatch):
    monkeypatch.setattr("crescent.pipeline.grab_region_grim", lambda *a: None)
    monkeypatch.setattr("crescent.pipeline.grab_region_mss", lambda *a: None)
    monkeypatch.setattr(CaptureService, "_crop_screenshot", staticmethod(lambda *a: None))
    assert CaptureService(wayland=True).grab(_profile()) is None


def test_pipeline_success():
    chain = FakeChain(
        result=TranslateResult("Objection!", "google"),
        attempts=[TranslationAttempt("google", True, 5)],
    )
    pipeline = TranslationPipeline(AppConfig(dst_lang="English"), _profile(), ocr=FakeOcr(), chain=chain)
    stages = []
    result = pipeline.run(_png(), context=["previous line"], on_stage=stages.append)

    assert isinstance(result, PipelineResult)
    assert result.src == "異議あり!"
    assert result.dst == "Objection!"
    assert result.provider == "google"
    assert result.ocr_engine == "fake-ocr"
    assert result.confidence == pytest.approx(0.87)
    assert result.boxes == [(1.0, 2.0, 30.0, 12.0)]
    assert result.error == ""
    assert result.skipped is False
    assert result.capture_width == 8 and result.capture_height == 4
    assert stages == ["ocr", "translate"]
    assert {"ocr", "translate", "total"} <= set(result.timings)
    assert chain.calls[0][0] == "異議あり!"
    assert chain.calls[0][3] == ["previous line"]


def test_pipeline_requires_target_language():
    chain = FakeChain(result=TranslateResult("nope", "google"))
    pipeline = TranslationPipeline(AppConfig(), _profile(), ocr=FakeOcr(), chain=chain)
    result = pipeline.run(_png())
    assert result.dst == ""
    assert "target language" in result.error.lower()
    assert chain.calls == []


def test_pipeline_empty_ocr_skips_translation():
    chain = FakeChain(result=TranslateResult("nope", "google"))
    pipeline = TranslationPipeline(AppConfig(dst_lang="English"), _profile(), ocr=FakeOcr(text=""), chain=chain)
    result = pipeline.run(_png())
    assert result.skipped is True
    assert result.dst == ""
    assert chain.calls == []


def test_pipeline_reports_all_translator_failures():
    chain = FakeChain(errors=["google: timeout", "deepl: 403"])
    pipeline = TranslationPipeline(AppConfig(dst_lang="English"), _profile(), ocr=FakeOcr(), chain=chain)
    result = pipeline.run(_png())
    assert result.dst == ""
    assert "All translators failed" in result.error
    assert "google: timeout" in result.error


def test_pipeline_uses_profile_language_overrides():
    chain = FakeChain(result=TranslateResult("hi", "deepl"))
    cfg = AppConfig(src_lang="Japanese", dst_lang="English", auto_detect_lang=False)
    profile = _profile(src_lang="Korean", dst_lang="French")
    pipeline = TranslationPipeline(cfg, profile, ocr=FakeOcr(), chain=chain)
    pipeline.run(_png())
    assert chain.calls[0][1] == "Korean"
    assert chain.calls[0][2] == "French"


def test_pipeline_auto_detects_language():
    chain = FakeChain(result=TranslateResult("hi", "google"))
    cfg = AppConfig(src_lang="Japanese", dst_lang="French", auto_detect_lang=True)
    pipeline = TranslationPipeline(cfg, _profile(), ocr=FakeOcr(text="Hello there"), chain=chain)
    pipeline.run(_png())
    assert chain.calls[0][1] == "English"


class _MutableOcr:
    def __init__(self, text: str):
        self.text = text

    def run(self, png: bytes) -> OcrResult:
        return OcrResult([self.text], self.text, "fake-ocr", [], 0.9, {"det": 5})


def test_pipeline_skips_near_identical_text_without_retranslating():
    """Luna's ocr_text_diff gate: one-char OCR jitter is not new dialogue."""
    chain = FakeChain(result=TranslateResult("Objection!", "google"))
    ocr = _MutableOcr("今日はいい天気ですね!")
    pipeline = TranslationPipeline(AppConfig(dst_lang="English"), _profile(), ocr=ocr, chain=chain)
    first = pipeline.run(_png())
    assert first.reused is False
    assert first.dst == "Objection!"
    ocr.text = "今日はいい天気ですね。"  # one-char OCR jitter
    second = pipeline.run(_png())
    assert second.skipped is True
    assert len(chain.calls) == 1


def test_pipeline_retranslates_beyond_the_text_gate():
    chain = FakeChain(result=TranslateResult("x", "google"))
    ocr = _MutableOcr("異議あり!")
    pipeline = TranslationPipeline(AppConfig(dst_lang="English"), _profile(), ocr=ocr, chain=chain)
    pipeline.run(_png())
    ocr.text = "完全に別の文章がここにあります"
    second = pipeline.run(_png())
    assert second.skipped is False
    assert len(chain.calls) == 2


def test_pipeline_text_gate_disabled_at_zero_diff():
    cfg = AppConfig(dst_lang="English", ocr_text_diff=0)
    chain = FakeChain(result=TranslateResult("Objection!", "google"))
    ocr = _MutableOcr("異議あり!")
    pipeline = TranslationPipeline(cfg, _profile(), ocr=ocr, chain=chain)
    pipeline.run(_png())
    second = pipeline.run(_png())
    assert second.skipped is False
    assert len(chain.calls) == 2


def test_pipeline_merges_ocr_stage_timings():
    chain = FakeChain(result=TranslateResult("hi", "google"))
    pipeline = TranslationPipeline(AppConfig(dst_lang="English"), _profile(),
                                   ocr=_MutableOcr("hi"), chain=chain)
    result = pipeline.run(_png())
    assert result.timings["ocr_det"] == 5
    assert "ocr" in result.timings
