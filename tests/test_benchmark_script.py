"""Offline smoke for scripts/benchmark.py.

The benchmark is a dev tool, not a test — this only keeps it from rotting:
bundled model (never downloads), one line set, one run, JSON structure.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.slow, pytest.mark.benchmark]

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "benchmark.py"
SOAK_SCRIPT = ROOT / "scripts" / "soak_test.py"


def test_benchmark_script_offline_smoke(tmp_path):
    out = tmp_path / "bench.json"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT),
         "--models", "bundled", "--sets", "jp", "--runs", "1",
         "--json", str(out)],
        capture_output=True, text=True, timeout=300, cwd=str(ROOT),
        check=False)
    assert proc.returncode == 0, proc.stderr[-800:]
    report = json.loads(out.read_text(encoding="utf-8"))
    quality = report["ocr_quality"]
    speed = report["ocr_speed"]
    assert any(r["model"] == "bundled" and r["set"] == "jp" for r in quality)
    assert quality[0]["style"] in ("darkbox", "aa")
    # Every quality row carries the full per-line reads for inspection.
    for row in quality:
        assert row["reads"], row
        assert 0.0 <= row["sim"] <= 1.0
        assert 0.0 <= row["acc"] <= 1.0
    for row in speed:
        assert row["warm_ms"] >= 0 and row["cold_ms"] > 0
    # A run without --download never fetches: presets not in the cache are
    # skipped, and the report says so via their absence from the rows.
    assert all(r["model"] == "bundled" for r in quality)


def test_benchmark_script_perf_suites_and_budgets(tmp_path):
    out = tmp_path / "perf.json"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT),
         "--suite", "startup,latency,cache,ui",
         "--models", "bundled", "--sets", "en", "--runs", "1",
         "--startup-runs", "1", "--ui-runs", "3",
         "--cache-entries", "20", "--cache-hits", "20",
         "--json", str(out)],
        capture_output=True, text=True, timeout=300, cwd=str(ROOT),
        check=False)
    assert proc.returncode == 0, proc.stderr[-1200:]
    report = json.loads(out.read_text(encoding="utf-8"))
    for key in ("startup", "latency", "cache", "ui", "static_scene",
                "budgets", "ok"):
        assert key in report, key
    assert report["ok"] is True
    assert report["budgets"]["ok"] is True
    assert report["startup"]["ui_smoke_ms"] > 0
    assert report["latency"]["capture_to_ocr_p50_ms"] >= 0
    assert report["static_scene"]["cpu_pct"] >= 0
    assert report["cache"]["memory_hit_p95_ms"] >= 0
    assert report["ui"]["interaction_p95_ms"] >= 0
    assert "FAIL" not in proc.stdout


def test_benchmark_script_budget_failure_exit_code(tmp_path):
    out = tmp_path / "fail.json"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT),
         "--suite", "cache", "--cache-entries", "10", "--cache-hits", "5",
         "--check-budgets", "--budget", "cache.memory_hit_p95_ms=0",
         "--json", str(out)],
        capture_output=True, text=True, timeout=120, cwd=str(ROOT),
        check=False)
    assert proc.returncode == 1, proc.stdout[-800:] + proc.stderr[-400:]
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["budgets"]["ok"] is False
    assert any(f["metric"] == "cache.memory_hit_p95_ms"
               for f in report["budgets"]["failures"])
    assert "FAIL" in proc.stdout


def test_soak_script_short_smoke_and_budget_exit(tmp_path):
    out = tmp_path / "soak.json"
    proc = subprocess.run(
        [sys.executable, str(SOAK_SCRIPT), "--short", "--json", str(out)],
        capture_output=True, text=True, timeout=120, cwd=str(ROOT),
        check=False)
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-800:]
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["cycles"] >= 1
    assert len(report["budget_checks"]) == 3
    assert all(c["ok"] for c in report["budget_checks"])

    fail_out = tmp_path / "soak_fail.json"
    proc2 = subprocess.run(
        [sys.executable, str(SOAK_SCRIPT),
         "--cycles", "2", "--warmup", "0",
         "--rss-budget-mb", "-1", "--json", str(fail_out)],
        capture_output=True, text=True, timeout=120, cwd=str(ROOT),
        check=False)
    assert proc2.returncode == 1, proc2.stdout[-800:] + proc2.stderr[-400:]
    failed = json.loads(fail_out.read_text(encoding="utf-8"))
    assert failed["ok"] is False
    assert any(f["metric"] == "rss_growth_mb" for f in failed["failures"])
