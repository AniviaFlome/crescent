"""Offline unit tests for the comprehensive benchmark harness and renderers."""
from __future__ import annotations

import io
import json
import os
from dataclasses import dataclass

import numpy as np
import pytest
from PIL import Image

from crescent.capture.region import RawFrame
from crescent.config import Profile, Region
from crescent.ocr.pipeline import OcrResult
from crescent.translate.base import TranslateResult
from scripts import benchmark, soak_test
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
    assert benchmark.parse_suites("all") == set(benchmark.VALID_SUITES)
    assert benchmark.parse_suites("perf") == {"startup", "latency", "cache", "ui"}
    assert benchmark.parse_suites("startup,cache") == {"startup", "cache"}
    assert benchmark.parse_suites("ocr", translate=True) == {"ocr", "translate"}
    assert benchmark.parse_suites("ocr,translate", no_translate=True) == {"ocr"}
    assert benchmark.parse_suites("ocr", full_pipeline=True) == {"ocr", "pipeline"}
    assert benchmark.parse_suites("all", no_translate=True) == (
        set(benchmark.VALID_SUITES) - {"translate"})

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


# -- performance suites, budgets, and soak ----------------------------------

def test_budget_overrides_and_pass_fail_evaluation():
    budgets = benchmark.apply_budget_overrides(
        benchmark.DEFAULT_BUDGETS,
        ["cache.memory_hit_p95_ms=0.5", "startup.ui_smoke_ms=9000"])
    assert budgets["cache.memory_hit_p95_ms"] == 0.5
    assert budgets["startup.ui_smoke_ms"] == 9000.0
    with pytest.raises(SystemExit):
        benchmark.apply_budget_overrides(benchmark.DEFAULT_BUDGETS, ["nope"])
    with pytest.raises(SystemExit):
        benchmark.apply_budget_overrides(
            benchmark.DEFAULT_BUDGETS, ["cache.memory_hit_p95_ms=abc"])

    report = {
        "cache": {"memory_hit_p95_ms": 0.25, "disk_hit_p95_ms": 30.0},
        "startup": {"ui_smoke_ms": 1000.0},
    }
    result = benchmark.evaluate_budgets(report)
    by_metric = {c["metric"]: c for c in result["checks"]}
    assert by_metric["cache.memory_hit_p95_ms"]["ok"] is True
    assert by_metric["cache.disk_hit_p95_ms"]["ok"] is False
    assert by_metric["startup.ui_smoke_ms"]["ok"] is True
    assert result["ok"] is False
    assert [f["metric"] for f in result["failures"]] == ["cache.disk_hit_p95_ms"]
    assert "latency.capture_to_ocr_p50_ms" in result["missing"]

    passed = benchmark.evaluate_budgets(report, {
        "cache.memory_hit_p95_ms": 1.0,
        "cache.disk_hit_p95_ms": 100.0,
    })
    assert passed["ok"] is True and not passed["failures"]
    assert len(passed["checks"]) == 2
    assert "Performance Budgets" in benchmark.format_budget_summary(result)
    assert "FAIL" in benchmark.format_budget_summary(result)


def test_measure_startup_injected_probe_and_report(capsys):
    seen = {}

    def probe(*, runs):
        seen["runs"] = runs
        return {
            "import_ms": 120.5,
            "config_load_ms": 0.4,
            "profile_load_ms": 0.2,
            "controller_init_ms": 700.0,
            "ui_smoke_ms": 1500.0,
            "ui_smoke_p95_ms": 1600.0,
        }

    data = benchmark.measure_startup(runs=2, probe=probe)
    assert seen["runs"] == 2
    assert data["runs"] == 2
    assert data["import_ms"] == 120.5
    assert data["ui_smoke_ms"] == 1500.0
    assert data["ui_smoke_p95_ms"] == 1600.0

    args = benchmark.build_parser().parse_args([
        "--suite", "startup", "--startup-runs", "3"])
    report: dict = {}
    benchmark.run_startup(args, report, probe=probe)
    assert seen["runs"] == 3
    assert report["startup"]["controller_init_ms"] == 700.0
    assert "== Startup" in capsys.readouterr().out


def test_measure_cache_latency_and_report(tmp_path, capsys):
    cache_dir = tmp_path / "cache"
    data = benchmark.measure_cache_latency(
        entries=12, hits=5, cache_dir=cache_dir)
    assert data["entries"] == 12
    assert data["hits"] == 5
    assert data["stats"]["disk_entries"] == 12
    for key in ("put_p50_ms", "put_p95_ms", "memory_hit_p50_ms",
                "memory_hit_p95_ms", "disk_hit_p50_ms", "disk_hit_p95_ms",
                "miss_p50_ms", "miss_p95_ms"):
        assert data[key] >= 0.0, key
        if key.endswith("_p95_ms"):
            stem = key[:-len("_p95_ms")]
            assert data[key] >= data[f"{stem}_p50_ms"]

    args = benchmark.build_parser().parse_args([
        "--suite", "cache", "--cache-entries", "12", "--cache-hits", "5"])
    report: dict = {}
    benchmark.run_cache(args, report, cache_dir=tmp_path / "cache2")
    assert report["cache"]["entries"] == 12
    assert "== Translation Cache latency" in capsys.readouterr().out


def _tiny_frame(width: int = 32, height: int = 16) -> RawFrame:
    return RawFrame(bytes((12, 24, 36, 255)) * (width * height),
                    width, height, "BGRx")


def test_measure_capture_to_ocr_and_static_scene_cpu(capsys):
    profile = Profile(name="tiny", region=Region(0, 0, 32, 16))
    frame = _tiny_frame()

    class FakeCap:
        raw_frame = frame
        png = b""

    class FakeCapture:
        def grab(self, _profile, _envelope):
            return FakeCap()

    class FakeResult:
        ocr_engine = "fake"

        def __init__(self):
            self.timings = {"ocr": 1}

    class FakePipeline:
        def run(self, _image):
            return FakeResult()

    static = benchmark.measure_static_scene_cpu(
        ticks=5, frame=frame, profile=profile)
    assert static["ticks"] == 5
    assert static["cpu_ms_per_tick"] >= 0.0
    assert static["cpu_pct"] >= 0.0
    assert static["frame_width"] == 32 and static["frame_height"] == 16

    data = benchmark.measure_capture_to_ocr(
        runs=3, profile=profile, frames=[frame],
        capture_service=FakeCapture(), pipeline=FakePipeline(),
        static_ticks=5)
    assert data["runs"] == 3
    assert len(data["samples"]) == 3
    assert data["capture_to_ocr_p95_ms"] >= data["capture_to_ocr_p50_ms"]
    assert data["static_scene"]["ticks"] == 5
    assert data["static_scene_cpu_pct"] == data["static_scene"]["cpu_pct"]

    args = benchmark.build_parser().parse_args([
        "--suite", "latency", "--runs", "3"])
    report: dict = {}
    benchmark.run_capture_to_ocr(
        args, None, report,
        measure=lambda *, runs, font: data)
    assert report["latency"] is data
    assert report["static_scene"] is data["static_scene"]
    out = capsys.readouterr().out
    assert "== Capture -> OCR latency" in out
    assert "static-scene CPU" in out


def test_measure_ui_interactions_injected_and_report(capsys):
    def probe(*, runs):
        return {
            "runs": runs,
            "history_add_p50_ms": 0.1,
            "history_add_p95_ms": 0.2,
            "overlay_update_p95_ms": 0.35,
        }

    data = benchmark.measure_ui_interactions(runs=3, probe=probe)
    assert data["runs"] == 3
    assert data["interaction_p95_ms"] == 0.35

    args = benchmark.build_parser().parse_args([
        "--suite", "ui", "--ui-runs", "3"])
    report: dict = {}
    benchmark.run_ui(args, report, probe=probe)
    assert report["ui"]["overlay_update_p95_ms"] == 0.35
    out = capsys.readouterr().out
    assert "== UI interaction latency" in out
    assert "interaction p95" in out


def test_main_budget_pass_fail_exit_and_machine_json(tmp_path, capsys):
    out = tmp_path / "fail.json"
    rc = benchmark.main([
        "--suite", "cache", "--cache-entries", "10", "--cache-hits", "5",
        "--check-budgets", "--budget", "cache.memory_hit_p95_ms=0",
        "--json", str(out),
    ])
    assert rc == 1
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["budgets"]["ok"] is False
    assert any(f["metric"] == "cache.memory_hit_p95_ms"
               for f in report["budgets"]["failures"])
    assert "FAIL" in capsys.readouterr().out

    out2 = tmp_path / "pass.json"
    rc = benchmark.main([
        "--suite", "cache", "--cache-entries", "10", "--cache-hits", "5",
        "--check-budgets", "--budget", "cache.memory_hit_p95_ms=1000",
        "--json", str(out2),
    ])
    assert rc == 0
    report2 = json.loads(out2.read_text(encoding="utf-8"))
    assert report2["ok"] is True
    assert report2["budgets"]["passed"] is True


def test_soak_short_cycles_emit_resource_result():
    result = soak_test.run_soak(cycles=4, warmup=1, sample_every=2)
    assert result["ok"] is True
    assert result["cycles"] == 4
    assert result["warmup_cycles"] == 1
    assert len(result["samples"]) >= 2
    assert len(result["budget_checks"]) == 3
    assert {c["metric"] for c in result["budget_checks"]} == {
        "rss_growth_mb", "fd_growth", "thread_growth"}
    assert all(c["ok"] for c in result["budget_checks"])
    assert "rss_growth_mb" in result
    assert "fd_growth" in result and "thread_growth" in result
    json.dumps(result)
    assert "Soak Summary" in soak_test.format_soak_summary(result)


def test_soak_budget_failure_with_injected_sampler():
    snaps = [
        {"rss_mb": 10.0, "fds": 5, "threads": 1},
        {"rss_mb": 250.0, "fds": 5, "threads": 1},
    ]
    idx = {"n": 0}

    def sampler():
        i = min(idx["n"], len(snaps) - 1)
        idx["n"] += 1
        return snaps[i]

    result = soak_test.run_soak(
        cycles=2, warmup=0, sample_every=1,
        resource_sampler=sampler)
    assert result["ok"] is False
    assert result["budgets"]["ok"] is False
    assert result["rss_growth_mb"] == 240.0
    assert [f["metric"] for f in result["failures"]] == ["rss_growth_mb"]

    assert soak_test.evaluate_soak_budgets({
        "rss_growth_mb": 10.0, "fd_growth": 1, "thread_growth": 0,
    })["ok"] is True
    assert soak_test.evaluate_soak_budgets({
        "rss_growth_mb": 10.0, "fd_growth": 20, "thread_growth": 0,
        "budgets": soak_test.DEFAULT_BUDGETS,
    }, {"rss_growth_mb": 64, "fd_growth": 8, "thread_growth": 2})["ok"] is False


def test_soak_failure_cleans_temp_env_handles(tmp_path, monkeypatch):
    original_xdg = str(tmp_path / "original-config")
    monkeypatch.setenv("XDG_CONFIG_HOME", original_xdg)
    created = {}

    class FailingSession(soak_test.SoakSession):
        def run_cycle(self, index):
            if index >= 2:
                raise RuntimeError("boom in soak cycle")
            return super().run_cycle(index)

    def factory(**kwargs):
        session = FailingSession(**kwargs)
        created["session"] = session
        return session

    with pytest.raises(RuntimeError, match="boom in soak cycle"):
        soak_test.run_soak(
            cycles=5, warmup=0, sample_every=1, session_factory=factory)

    session = created["session"]
    assert session.closed is True
    assert session.temp_dir is not None
    assert not session.temp_dir.exists()
    assert session.cache is None and session.overlay is None
    assert os.environ["XDG_CONFIG_HOME"] == original_xdg


def test_soak_main_budget_failure_exit_and_json(tmp_path):
    out = tmp_path / "soak_fail.json"
    rc = soak_test.main([
        "--cycles", "2", "--warmup", "0",
        "--rss-budget-mb", "-1", "--json", str(out),
    ])
    assert rc == 1
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert any(f["metric"] == "rss_growth_mb"
               for f in report["failures"])

    out2 = tmp_path / "soak_pass.json"
    rc = soak_test.main([
        "--short", "--json", str(out2),
    ])
    assert rc == 0
    report2 = json.loads(out2.read_text(encoding="utf-8"))
    assert report2["ok"] is True
    assert report2["cycles"] >= 1
