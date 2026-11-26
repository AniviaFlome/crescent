"""Offline unit tests for the comprehensive benchmark harness and renderers."""
from __future__ import annotations

import io
import json
from dataclasses import dataclass

import numpy as np
from PIL import Image

from crescent.ocr.pipeline import OcrResult
from crescent.translate.base import TranslateResult
from scripts import benchmark
from tests.vn_frames import (
    ALL_STYLES,
    CLEAN_STYLES,
    COMPLEX_STYLES,
    H,
    W,
    _find_cjk_font,
    _vn_frame,
    _vn_frame_complex,
    text_strip,
)


def _decode(png: bytes) -> np.ndarray:
    with Image.open(io.BytesIO(png)) as img:
        return np.asarray(img.convert("RGB"))


def test_text_strip_all_styles_render_deterministically():
    font = _find_cjk_font()
    sample = "The rain finally stopped."
    outputs = {}
    for style in ALL_STYLES:
        line = "Line one.\nLine two." if style == "multiline" else sample
        a = text_strip(line, style=style, font_path=font)
        b = text_strip(line, style=style, font_path=font)
        assert a == b, f"{style} must be deterministic"
        arr = _decode(a)
        assert arr.shape[2] == 3
        assert arr.shape[0] >= 120 and arr.shape[1] == 1120
        outputs[style] = arr

    # Complex styles must actually have richer visual variance than clean solid plates.
    assert float(outputs["translucent"].std()) > 10.0
    assert float(outputs["busy_bg"].std()) > 20.0
    assert not np.array_equal(outputs["darkbox"], outputs["translucent"])
    assert not np.array_equal(outputs["aa"], outputs["busy_bg"])


def test_vn_frame_complex_is_720p_and_distinct():
    font = _find_cjk_font()
    clean = _vn_frame("Hello world", font_path=font)
    hard = _vn_frame_complex("Hello world", font_path=font)
    arr = _decode(hard)
    assert arr.shape == (H, W, 3)
    assert hard != clean


def test_datasets_have_multiple_diverse_examples():
    for lang, (_name, lines) in benchmark.LINE_SETS.items():
        assert len(lines) >= 10, f"{lang} should have >=10 OCR lines"
    for lang, blocks in benchmark.MULTILINE_SETS.items():
        assert len(blocks) >= 3
        assert all("\n" in b for b in blocks), f"{lang} multiline blocks need newlines"
    for src, dst, pairs in benchmark.TRANSLATION_SETS:
        assert len(pairs) >= 10, f"{src}->{dst} should have >=10 translation pairs"
        cats = {cat for cat, _, _ in pairs}
        assert {"dialogue", "idiom", "rpg_ui", "long"}.issubset(cats)


def test_parse_suites_and_model_resolution():
    assert benchmark.parse_suites("ocr,translate") == {"ocr", "translate"}
    assert benchmark.parse_suites("all") == {"ocr", "pipeline", "translate"}
    assert benchmark.parse_suites("ocr", translate=True) == {"ocr", "translate"}
    assert benchmark.parse_suites("ocr,translate", no_translate=True) == {"ocr"}
    assert benchmark.parse_suites("ocr", full_pipeline=True) == {"ocr", "pipeline"}

    assert benchmark.resolve_model_list(["all"]) == benchmark.ALL_MODELS
    assert benchmark.resolve_model_list(["v5", "v5", "english"]) == ["v5", "english"]


def test_metrics_cer_and_chrf():
    assert benchmark._cer("hello world", "hello world") == 0.0
    assert benchmark._cer("", "abc") == 1.0
    assert 0.0 < benchmark._cer("hello worl", "hello world") < 0.2
    assert benchmark.chrf("The girl smiled quietly.", "The girl smiled quietly.") > 99.0
    assert benchmark.chrf("completely unrelated", "The girl smiled quietly.") < 30.0


def test_run_ocr_summary_and_formatting(capsys):
    class _FakePipe:
        def run(self, png: bytes) -> OcrResult:
            return OcrResult(["stub"], "The rain finally stopped.", "fake",
                             [], 0.95, {"det": 12.0, "rec": 18.0})

    args = benchmark.build_parser().parse_args([
        "--models", "english", "--sets", "en", "--runs", "2",
        "--styles", *CLEAN_STYLES, *COMPLEX_STYLES,
    ])
    report: dict = {}
    benchmark.run_ocr(
        args, _find_cjk_font(), report,
        pipe_builder=lambda _n, _r: _FakePipe(),
        model_resolver=lambda _n, _d: ("", ""),
    )
    out = capsys.readouterr().out
    assert "== OCR Summary" in out
    assert len(report["ocr_summary"]) == 1
    row = report["ocr_summary"][0]
    assert row["set"] == "en" and row["model"] == "english"
    assert row["clean_acc"] is not None and row["complex_acc"] is not None
    assert row["warm_ms"] == 30


def test_run_translation_summary_and_json(tmp_path, capsys):
    @dataclass
    class _EchoTranslator:
        fail: bool = False

        def translate(self, text: str, src: str, dst: str) -> TranslateResult:
            if self.fail:
                raise RuntimeError("offline")
            return TranslateResult(text, "fake")

    args = benchmark.build_parser().parse_args([
        "--suite", "translate", "--verbose",
        "--json", str(tmp_path / "bench.json"),
    ])
    report: dict = {}
    benchmark.run_translation(
        args, report,
        provider_factory=lambda: [
            ("ok_prov", _EchoTranslator()),
            ("bad_prov", _EchoTranslator(fail=True)),
        ],
    )
    out = capsys.readouterr().out
    assert "== Translation Summary" in out
    assert "-- Translation detail (by category) --" in out
    assert "error: offline" in out
    assert len(report["translation_summary"]) == 2
    by_name = {r["provider"]: r for r in report["translation_summary"]}
    assert by_name["ok_prov"]["ok_hit"] == by_name["ok_prov"]["ok_total"] > 0
    assert by_name["bad_prov"]["ok_hit"] == 0

    # Verify JSON serialization works cleanly
    jpath = tmp_path / "bench.json"
    jpath.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    loaded = json.loads(jpath.read_text(encoding="utf-8"))
    assert "translation_summary" in loaded
