#!/usr/bin/env python
"""Long-running soak test for capture/translate/history/overlay/config cycles.

The soak driver exercises the real pure components on a small synthetic frame
each cycle:

* capture: ``CaptureService`` raw-frame portal crop with a changing frame
* translate: ``TranslationPipeline`` with deterministic stub OCR/translator
  plus the real two-layer ``TranslationCache``
* history: ``History`` add/update/save/load (bounded LRU)
* overlay: real ``LayerOverlay`` payload building with a no-op child sink
* config: ``AppConfig`` + ``Profile`` save/load in an isolated temp config dir

Resource usage (RSS, open FDs, live threads) is sampled from /proc. The run
baseline is taken after warmup so one-time allocator/schema growth is not
counted as a leak. Exit code is 0 on success, 1 on a budget failure or a
cycle/setup exception. All temp files, sqlite handles, overlay handles and
environment overrides are cleaned up in ``finally`` even when a cycle fails.

Examples:

    python scripts/soak_test.py --short
    python scripts/soak_test.py --duration 3600 --json soak.json
    python scripts/soak_test.py --cycles 100 --json - --no-check-budgets
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Self

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Keep in sync with docs/performance.md (1-hour soak thresholds).
DEFAULT_BUDGETS: dict[str, float] = {
    "rss_growth_mb": 64.0,
    "fd_growth": 8.0,
    "thread_growth": 2.0,
}
SOAK_BUDGETS = DEFAULT_BUDGETS


def read_rss_mb() -> float:
    """Current process resident set size in MiB (Linux /proc, fallback rusage)."""
    try:
        pages = int(Path("/proc/self/statm").read_text(encoding="utf-8").split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") / (1024.0 * 1024.0)
    except Exception:
        try:
            import resource
            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
        except Exception:
            return 0.0


def read_fd_count() -> int:
    for path in ("/proc/self/fd",):
        try:
            return len(os.listdir(path))
        except OSError:
            continue
    return 0


def read_thread_count() -> int:
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("Threads:"):
                return int(line.split()[1])
    except Exception:
        pass
    return int(threading.active_count())


def sample_resources() -> dict:
    return {
        "rss_mb": round(read_rss_mb(), 3),
        "fds": int(read_fd_count()),
        "threads": int(read_thread_count()),
    }


def _apply_budget_overrides(budgets: dict[str, float],
                            overrides: list[str] | None) -> dict[str, float]:
    out = {str(k): float(v) for k, v in (budgets or {}).items()}
    for item in overrides or []:
        if "=" not in item:
            raise SystemExit(f"invalid --budget {item!r}; expected KEY=VALUE")
        key, raw = item.split("=", 1)
        key = key.strip()
        if key not in out:
            raise SystemExit(
                f"unknown soak budget: {key!r} "
                f"(choose from {', '.join(sorted(out))})")
        try:
            value = float(raw)
        except ValueError:
            raise SystemExit(f"invalid budget value for {key}: {raw!r}") from None
        if not math.isfinite(value):
            raise SystemExit(f"invalid budget value for {key}: {raw!r}")
        out[key] = value
    return out


def evaluate_soak_budgets(result: dict,
                          budgets: dict[str, float] | None = None) -> dict:
    """Compare soak growth metrics against thresholds (pure function)."""
    thresholds = {str(k): float(v)
                  for k, v in (DEFAULT_BUDGETS if budgets is None else budgets).items()}
    checks = []
    failures = []
    for metric in sorted(thresholds):
        threshold = thresholds[metric]
        raw = result.get(metric)
        value = None if raw is None else float(raw)
        ok = value is not None and math.isfinite(value) and value <= threshold
        check = {
            "name": metric,
            "metric": metric,
            "value": value,
            "actual": value,
            "threshold": threshold,
            "ok": bool(ok),
        }
        checks.append(check)
        if not ok:
            failures.append(check)
    return {
        "ok": not failures,
        "passed": not failures,
        "checks": checks,
        "failures": failures,
        "thresholds": thresholds,
    }


class _SoakOcr:
    """Deterministic OCR stub that yields a new line every cycle."""

    def __init__(self) -> None:
        self.calls = 0

    def run(self, _image):
        from crescent.ocr.pipeline import OcrResult
        self.calls += 1
        text = f"soak dialogue line {self.calls}"
        return OcrResult([text], text, "soak", [], 0.99,
                         {"det": 0.1, "rec": 0.1})


class _SoakChain:
    """Deterministic translator chain stub (no network, no model load)."""

    def translate(self, text, src="Japanese", dst="English", context=None):
        from crescent.translate.base import TranslateResult
        from crescent.translate.chain import ChainResult
        return ChainResult(
            TranslateResult(f"translated: {text}", "soak"),
            [], [], total_ms=0)


class SoakSession:
    """Owns the temp environment and real components for one soak run."""

    FRAME_W = 160
    FRAME_H = 90

    def __init__(self, *, workdir: Path | None = None,
                 keep_temp: bool = False) -> None:
        self.workdir_arg = Path(workdir) if workdir is not None else None
        self.keep_temp = bool(keep_temp)
        self.temp_dir: Path | None = None
        self._owns_temp = False
        self._old_xdg: str | None = None
        self._saved_xdg = False
        self.closed = False
        self.setup_done = False
        self.cycles = 0
        self.cache = None
        self.history = None
        self.overlay = None
        self.capture = None
        self.pipeline = None
        self.cfg = None
        self.profile = None
        self._ocr: _SoakOcr | None = None
        self._raw_base: bytes | None = None

    def setup(self) -> SoakSession:
        if self.setup_done:
            return self
        if self.workdir_arg is not None:
            self.temp_dir = self.workdir_arg
            self.temp_dir.mkdir(parents=True, exist_ok=True)
            self._owns_temp = False
        else:
            self.temp_dir = Path(tempfile.mkdtemp(prefix="crescent-soak-"))
            self._owns_temp = True
        self._old_xdg = os.environ.get("XDG_CONFIG_HOME")
        self._saved_xdg = True
        os.environ["XDG_CONFIG_HOME"] = str(self.temp_dir)

        from crescent.config import AppConfig, Profile, Region
        from crescent.history import History
        from crescent.pipeline import CaptureService, TranslationPipeline
        from crescent.translate.cache import TranslationCache
        from crescent.ui.overlay_layer import LayerOverlay

        self.cfg = AppConfig(
            src_lang="Japanese", dst_lang="English",
            auto_detect_lang=False, ocr_rec_model="bundled")
        self.profile = Profile(
            name="soak", region=Region(20, 30, 120, 40))
        self.cfg.save()
        self.profile.save()
        self._raw_base = bytes((24, 20, 16, 255)) * (self.FRAME_W * self.FRAME_H)

        self.capture = CaptureService(wayland=True, backend="portal")
        self._ocr = _SoakOcr()
        self.pipeline = TranslationPipeline(
            self.cfg, self.profile, ocr=self._ocr, chain=_SoakChain())
        self.cache = TranslationCache(self.temp_dir / "cache")
        self.history = History(limit=200)
        self.overlay = LayerOverlay()
        # Never spawn the GTK child in a soak: keep only payload construction.
        self.overlay._send = lambda _payload: None
        self.setup_done = True
        return self

    def run_cycle(self, index: int) -> dict:
        if self.closed or not self.setup_done:
            raise RuntimeError("soak session is not open")
        from crescent.capture.region import RawFrame
        from crescent.config import AppConfig, Profile

        self.cycles += 1
        i = int(index)
        data = bytearray(self._raw_base)
        pixel = (i * 17) % (self.FRAME_W * self.FRAME_H)
        data[pixel * 4] = (data[pixel * 4] + 31) & 0xFF
        raw = RawFrame(bytes(data), self.FRAME_W, self.FRAME_H, "BGRx")
        envelope = {
            "frame": (raw.data, raw.width, raw.height),
            "source_type": "window",
            "position": None,
        }
        cap = self.capture.grab(self.profile, envelope)
        if cap is None:
            raise RuntimeError("soak capture failed")
        image = cap.raw_frame if cap.raw_frame is not None else cap.png
        if image is None or image == b"":
            raise RuntimeError("soak capture produced no image")

        # Bounded key pool exercises cache hits without unbounded disk growth.
        key = f"soak-line-{i % 500}"
        cached = self.cache.get("soak", "Japanese", "English", key)
        if cached is None:
            self.cache.put("soak", "Japanese", "English", key,
                           f"translated-{i}")
        res = self.pipeline.run(image)
        if res.error:
            raise RuntimeError(f"soak pipeline error: {res.error}")

        if self.history.add(
                res.src, res.dst or f"dst-{i}", res.provider or "soak",
                res.ocr_engine, latency_ms=res.timings.get("total", 0),
                src_lang="Japanese", dst_lang="English") is None:
            raise RuntimeError("soak history rejected the pipeline result")
        if i % 10 == 0 and self.history.entries:
            self.history.update(len(self.history.entries) - 1,
                                dst=f"edited-{i}")
            self.history.save()
        elif i % 50 == 49:
            self.history.load()

        self.overlay.show_text(res.src, res.dst, "soak")
        self.overlay.set_opacity(0.5 + (i % 5) * 0.1)
        self.overlay.set_font(16 + (i % 4))
        self.overlay.set_mode(("translation", "bilingual", "source")[i % 3])
        self.overlay.set_anchor(("above", "below", "top", "bottom")[i % 4])
        if i % 2 == 0:
            self.overlay.hide()
            self.overlay.show()
        if i % 7 == 0:
            with self.overlay.batch():
                self.overlay.set_region(20, 30, 120, 40)
                self.overlay.set_max_lines(1 + (i % 4))
                self.overlay.set_show_provider(bool(i % 2))

        if i % 10 == 0:
            self.cfg.interval_ms = 100 + (i % 500)
            self.cfg.save()
            loaded = AppConfig.load()
            if not getattr(loaded, "src_lang", ""):
                raise RuntimeError("soak config reload lost src_lang")
            self.profile.interval_ms = 100 + (i % 500)
            self.profile.save()
            Profile.load("soak")

        return {
            "cycle": i,
            "src": str(res.src)[:80],
            "dst_len": len(res.dst or ""),
            "cache_hit": cached is not None,
        }

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            close = getattr(self.overlay, "close", None)
            if callable(close):
                close()
        except Exception:
            pass
        try:
            close = getattr(self.cache, "close", None)
            if callable(close):
                close()
        except Exception:
            pass
        self.overlay = None
        self.cache = None
        self.history = None
        self.pipeline = None
        self.capture = None
        if self._saved_xdg:
            try:
                if self._old_xdg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = self._old_xdg
            except Exception:
                pass
            self._saved_xdg = False
        if self._owns_temp and not self.keep_temp and self.temp_dir is not None:
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def __enter__(self) -> Self:
        return self.setup()

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self.close()


def run_soak(*, duration: float = 0.0, cycles: int = 0,
             warmup: int = 0, sample_every: int = 10,
             budgets: dict[str, float] | None = None,
             workdir: Path | None = None, keep_temp: bool = False,
             session_factory=None, resource_sampler=None,
             clock=time.monotonic) -> dict:
    """Run simulated long-lived cycles and measure resource growth.

    Stops when ``cycles`` measured cycles complete or when ``duration``
    seconds elapse (whichever comes first; at least one cycle always runs).
    """
    duration = max(0.0, float(duration or 0.0))
    cycles = max(0, int(cycles or 0))
    warmup = max(0, int(warmup or 0))
    if duration <= 0.0 and cycles <= 0:
        raise ValueError("run_soak needs duration > 0 or cycles > 0")
    sampler = resource_sampler or sample_resources
    factory = session_factory or SoakSession

    try:
        session = factory(workdir=workdir, keep_temp=keep_temp)
    except TypeError:
        session = factory()
    try:
        session.setup()
        for i in range(warmup):
            session.run_cycle(i)

        baseline = dict(sampler())
        start = clock()
        samples = [{"t_s": 0.0, **baseline}]
        peak = {
            "rss_mb": float(baseline.get("rss_mb", 0.0)),
            "fds": int(baseline.get("fds", 0)),
            "threads": int(baseline.get("threads", 0)),
        }
        completed = 0
        while True:
            if cycles > 0 and completed >= cycles:
                break
            if duration > 0.0 and completed > 0 and (clock() - start) >= duration:
                break
            session.run_cycle(warmup + completed)
            completed += 1
            if sample_every > 0 and completed % sample_every == 0:
                snap = sampler()
                samples.append({
                    "t_s": round(clock() - start, 4),
                    "rss_mb": round(float(snap.get("rss_mb", 0.0)), 3),
                    "fds": int(snap.get("fds", 0)),
                    "threads": int(snap.get("threads", 0)),
                })
                peak["rss_mb"] = max(peak["rss_mb"], float(snap.get("rss_mb", 0.0)))
                peak["fds"] = max(peak["fds"], int(snap.get("fds", 0)))
                peak["threads"] = max(peak["threads"], int(snap.get("threads", 0)))
            if duration > 0.0 and (clock() - start) >= duration:
                break

        final = dict(sampler())
        elapsed = clock() - start
        final_norm = {
            "rss_mb": round(float(final.get("rss_mb", 0.0)), 3),
            "fds": int(final.get("fds", 0)),
            "threads": int(final.get("threads", 0)),
        }
        if not samples or samples[-1].get("t_s") != round(elapsed, 4):
            samples.append({"t_s": round(elapsed, 4), **final_norm})
        peak["rss_mb"] = max(peak["rss_mb"], final_norm["rss_mb"])
        peak["fds"] = max(peak["fds"], final_norm["fds"])
        peak["threads"] = max(peak["threads"], final_norm["threads"])

        base_rss = float(baseline.get("rss_mb", 0.0))
        base_fds = int(baseline.get("fds", 0))
        base_threads = int(baseline.get("threads", 0))
        result = {
            "schema": 1,
            "timestamp": time.time(),
            "elapsed_s": round(elapsed, 4),
            "cycles": completed,
            "warmup_cycles": warmup,
            "baseline": {
                "rss_mb": round(base_rss, 3),
                "fds": base_fds,
                "threads": base_threads,
            },
            "final": final_norm,
            "peak": {
                "rss_mb": round(peak["rss_mb"], 3),
                "fds": peak["fds"],
                "threads": peak["threads"],
            },
            "rss_growth_mb": round(final_norm["rss_mb"] - base_rss, 3),
            "fd_growth": final_norm["fds"] - base_fds,
            "thread_growth": final_norm["threads"] - base_threads,
            "rss_peak_growth_mb": round(max(0.0, peak["rss_mb"] - base_rss), 3),
            "fd_peak_growth": max(0, peak["fds"] - base_fds),
            "thread_peak_growth": max(0, peak["threads"] - base_threads),
            "samples": samples,
        }
        budget_result = evaluate_soak_budgets(result, budgets)
        result["budgets"] = budget_result
        result["budget_checks"] = budget_result["checks"]
        result["failures"] = budget_result["failures"]
        result["ok"] = bool(budget_result["ok"])
        return result
    finally:
        try:
            session.close()
        except Exception:
            pass


def format_soak_summary(result: dict) -> str:
    base = result.get("baseline", {})
    final = result.get("final", {})
    lines = [
        "\n== Soak Summary ==",
        (f"  cycles={result.get('cycles')} elapsed={result.get('elapsed_s')}s "
         f"ok={result.get('ok')}"),
        (f"  RSS:     {base.get('rss_mb')} -> {final.get('rss_mb')} MiB "
         f"(growth {result.get('rss_growth_mb')} MiB)"),
        (f"  FDs:     {base.get('fds')} -> {final.get('fds')} "
         f"(growth {result.get('fd_growth')})"),
        (f"  Threads: {base.get('threads')} -> {final.get('threads')} "
         f"(growth {result.get('thread_growth')})"),
    ]
    for check in result.get("budget_checks", []):
        lines.append(
            f"  budget {check['metric']}: {check['value']} <= "
            f"{check['threshold']} -> {'PASS' if check['ok'] else 'FAIL'}"
        )
    if result.get("failures"):
        lines.append("  budget failures: " + ", ".join(
            f["metric"] for f in result["failures"]))
    return "\n".join(lines)


def _write_json(path: str, payload: dict) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if path == "-":
        print(text)
    else:
        Path(path).write_text(text + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--duration", type=float, default=3600.0,
        help="soak duration in seconds (default 3600 = 1 hour)")
    ap.add_argument(
        "--cycles", type=int, default=0,
        help="maximum measured cycles (0 = run for --duration)")
    ap.add_argument(
        "--warmup", type=int, default=5,
        help="warmup cycles excluded from the resource baseline (default 5)")
    ap.add_argument(
        "--sample-every", type=int, default=10,
        help="record a resource sample every N cycles (default 10)")
    ap.add_argument(
        "--short", action="store_true",
        help="short CI smoke preset (duration=2s, max 20 cycles)")
    ap.add_argument(
        "--keep-temp", action="store_true",
        help="keep the isolated temp directory for debugging")
    ap.add_argument(
        "--json", default="",
        help="write machine-readable JSON result (use '-' for stdout)")
    ap.add_argument(
        "--check-budgets", action=argparse.BooleanOptionalAction, default=True,
        help="exit non-zero when a resource budget fails (default: enabled)")
    ap.add_argument(
        "--budget", action="append", default=[], metavar="KEY=VALUE",
        help="override a soak budget threshold (repeatable)")
    ap.add_argument(
        "--rss-budget-mb", "--max-rss-growth-mb", type=float, default=None,
        dest="rss_budget_mb",
        help="override rss_growth_mb budget")
    ap.add_argument(
        "--fd-budget", "--max-fd-growth", type=int, default=None,
        dest="fd_budget",
        help="override fd_growth budget")
    ap.add_argument(
        "--thread-budget", "--max-thread-growth", type=int, default=None,
        dest="thread_budget",
        help="override thread_growth budget")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    budgets = _apply_budget_overrides(DEFAULT_BUDGETS, args.budget)
    if args.rss_budget_mb is not None:
        budgets["rss_growth_mb"] = float(args.rss_budget_mb)
    if args.fd_budget is not None:
        budgets["fd_growth"] = float(args.fd_budget)
    if args.thread_budget is not None:
        budgets["thread_growth"] = float(args.thread_budget)

    duration = float(args.duration)
    cycles = int(args.cycles)
    warmup = int(args.warmup)
    if args.short:
        duration = 2.0
        cycles = cycles or 20
        warmup = min(warmup, max(0, cycles - 1))

    try:
        result = run_soak(
            duration=duration, cycles=cycles, warmup=warmup,
            sample_every=max(1, int(args.sample_every)),
            budgets=budgets, keep_temp=bool(args.keep_temp))
    except Exception as exc:
        error_result = {
            "schema": 1,
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
        }
        if args.json:
            try:
                _write_json(args.json, error_result)
            except Exception:
                pass
        print(f"soak test failed: {error_result['error']}", file=sys.stderr)
        return 1

    if args.json:
        _write_json(args.json, result)
    if args.json != "-":
        print(format_soak_summary(result))
    else:
        print(format_soak_summary(result), file=sys.stderr)
    if args.check_budgets and not result.get("ok", False):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
