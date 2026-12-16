"""TDD regression tests for round-2 pipeline audit fixes (BUG-014, BUG-015)."""
from __future__ import annotations

import pytest

from crescent.config import AppConfig, Profile, Region
from crescent.ocr.pipeline import OcrResult
from crescent.pipeline import CaptureService, TranslationPipeline
from crescent.translate.base import TranslateResult
from crescent.translate.chain import ChainResult


# ── BUG-014: grab_all must skip an invalid main region ────────────────────
def _window_envelope(width: int = 80, height: int = 40) -> dict:
    return {
        "frame": (bytes(width * height * 4), width, height),
        "source_type": "window",
        "position": None,
        "required": True,
    }


def test_grab_all_skips_invalid_main_and_captures_only_valid_extra():
    profile = Profile(
        name="test",
        region=Region(0, 0, 0, 0),
        extra_regions=[{"x": 10, "y": 10, "w": 30, "h": 30}],
    )
    caps = CaptureService(wayland=True).grab_all(profile, _window_envelope())
    assert [(c.width, c.height) for c in caps] == [(30, 30)]


def test_grab_all_preserves_valid_main_plus_extra_order_and_profile():
    region = Region(10, 5, 20, 15)
    profile = Profile(
        name="test",
        region=region,
        extra_regions=[{"x": 30, "y": 10, "w": 25, "h": 20}],
    )
    caps = CaptureService(wayland=True).grab_all(profile, _window_envelope())
    assert [(c.width, c.height) for c in caps] == [(20, 15), (25, 20)]
    assert profile.region is region


def test_grab_all_invalid_main_only_is_empty_but_full_capture_stays_unchanged():
    profile = Profile(name="test", region=Region(0, 0, 0, 0))
    service = CaptureService(wayland=True)
    envelope = _window_envelope()

    assert service.grab_all(profile, envelope) == []

    # Explicit full-window behavior is still available through grab/grab_full.
    window_crop = service.grab(profile, envelope)
    assert window_crop is not None
    assert (window_crop.width, window_crop.height) == (80, 40)
    full = service.grab_full(envelope)
    assert full is not None
    assert (full.width, full.height) == (80, 40)


def test_portal_gray_signatures_skip_invalid_main():
    profile = Profile(
        name="test",
        region=Region(0, 0, 0, 0),
        extra_regions=[{"x": 10, "y": 10, "w": 30, "h": 30}],
    )
    service = CaptureService(wayland=True)
    sig = service.portal_gray_signatures(profile, _window_envelope())
    assert sig is not None
    # Only the extra region: a single signature array, not a (main, extra) tuple.
    assert not isinstance(sig, tuple)
    assert getattr(sig, "shape", None) == (48, 48)


# ── BUG-015: partial multi-region failures keep src/dst positions aligned ─
class _TextOcr:
    engine_name = "fake"

    def run(self, image):
        text = bytes(image).decode("utf-8")
        return OcrResult([text], text, "fake", [], 0.9, {})


class _PartialChain:
    def __init__(self, *, fail_texts=(), empty_texts=(), errors=("provider down",)):
        self.fail_texts = set(fail_texts)
        self.empty_texts = set(empty_texts)
        self.errors = list(errors)
        self.calls: list[str] = []

    def translate(self, text, src="English", dst="Turkish", context=None):
        self.calls.append(text)
        if text in self.fail_texts:
            return ChainResult(None, list(self.errors), [], total_ms=1)
        if text in self.empty_texts:
            return ChainResult(TranslateResult("   ", "stub"), [], [], total_ms=1)
        return ChainResult(
            TranslateResult(text.upper(), "stub"), [], [], total_ms=1)


def _partial_pipeline(chain, *, cfg=None):
    cfg = cfg or AppConfig(
        src_lang="English", dst_lang="Turkish",
        auto_detect_lang=False, ocr_text_diff=0,
    )
    profile = Profile(name="partial", region=Region(0, 0, 80, 40))
    return TranslationPipeline(cfg, profile, ocr=_TextOcr(), chain=chain)


@pytest.mark.parametrize(
    "images, failed, expected_dst, region_number",
    [
        ([b"Alpha", b"Beta"], "Beta", ["ALPHA", "Beta"], 2),
        ([b"Beta", b"Alpha"], "Beta", ["Beta", "ALPHA"], 1),
    ],
)
def test_run_all_partial_failure_aligns_src_dst_and_surfaces_error(
        images, failed, expected_dst, region_number):
    chain = _PartialChain(fail_texts={failed}, errors=["provider down"])
    pipe = _partial_pipeline(chain)
    result = pipe.run_all(images)

    assert result.src == "\n".join(bytes(i).decode("utf-8") for i in images)
    assert result.dst.split("\n") == expected_dst
    assert result.error == ""
    assert len(result.partial_errors) == 1
    assert f"Region {region_number}" in result.partial_errors[0]
    assert "provider down" in result.partial_errors[0]
    assert chain.calls == [bytes(i).decode("utf-8") for i in images]


def test_run_all_partial_empty_translation_aligns_and_surfaces_error():
    chain = _PartialChain(empty_texts={"Beta"})
    pipe = _partial_pipeline(chain)
    result = pipe.run_all([b"Alpha", b"Beta"])

    assert result.src == "Alpha\nBeta"
    assert result.dst.split("\n") == ["ALPHA", "Beta"]
    assert result.error == ""
    assert len(result.partial_errors) == 1
    assert "Region 2" in result.partial_errors[0]
    assert "empty result" in result.partial_errors[0].lower()


class _PartialLangConfig(AppConfig):
    def resolve_src_lang(self, profile, text):
        if text == "Beta":
            return "", ""
        return "English", ""


def test_run_all_missing_src_lang_for_one_region_aligns_and_surfaces_error():
    cfg = _PartialLangConfig(
        src_lang="English", dst_lang="Turkish",
        auto_detect_lang=False, ocr_text_diff=0,
    )
    chain = _PartialChain()
    pipe = _partial_pipeline(chain, cfg=cfg)
    result = pipe.run_all([b"Alpha", b"Beta"])

    assert result.src == "Alpha\nBeta"
    assert result.dst.split("\n") == ["ALPHA", "Beta"]
    assert result.error == ""
    assert len(result.partial_errors) == 1
    assert "Region 2" in result.partial_errors[0]
    assert "No source language set" in result.partial_errors[0]
    assert chain.calls == ["Alpha"]


def test_run_all_all_success_unchanged():
    chain = _PartialChain()
    pipe = _partial_pipeline(chain)
    result = pipe.run_all([b"Alpha", b"Beta"])

    assert result.src == "Alpha\nBeta"
    assert result.dst == "ALPHA\nBETA"
    assert result.error == ""
    assert result.partial_errors == []
    assert result.provider == "stub"


def test_run_all_all_fail_keeps_existing_error_semantics():
    chain = _PartialChain(
        fail_texts={"Alpha", "Beta"}, errors=["provider down"])
    pipe = _partial_pipeline(chain)
    result = pipe.run_all([b"Alpha", b"Beta"])

    assert result.src == "Alpha\nBeta"
    assert result.dst == ""
    assert "All translators failed" in result.error
    assert "provider down" in result.error
    assert result.partial_errors == []
