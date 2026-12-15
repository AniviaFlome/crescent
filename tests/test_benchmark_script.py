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
