"""Dense-console telemetry: rolling per-stage timings and session counters.

The redesigned Console page shows operator-style metrics (signal chain
p50s, a 60 s latency sparkline, readability). This module keeps all of
that in one place so the controller only has to forward pipeline
results into it.

All numbers are in-memory only: nothing here is persisted, and a
session reset (pause) clears them, mirroring the "paused means off"
live-display semantics.
"""
from __future__ import annotations

import time

from PySide6.QtCore import Property, QObject, QTimer, Signal

from .coalesce import CoalescedEmitter

WINDOW_SECONDS = 60.0
# Bounded regardless of poll rate: 4/s for 60 s, plus slack for OCR-once.
MAX_SAMPLES = 300
STAGES = ("capture", "ocr", "translate", "overlay", "total")


class _Ring:
    """Timestamped values trimmed to a rolling time window."""

    __slots__ = ("_samples",)

    def __init__(self) -> None:
        self._samples: list[tuple[float, int]] = []

    def push(self, value: int) -> None:
        now = time.monotonic()
        self._samples.append((now, int(value)))
        self._trim(now)

    def _trim(self, now: float) -> None:
        if self._samples:
            cutoff = now - WINDOW_SECONDS
            while self._samples and self._samples[0][0] < cutoff:
                self._samples.pop(0)
            if len(self._samples) > MAX_SAMPLES:
                del self._samples[:len(self._samples) - MAX_SAMPLES]

    def values(self) -> list[int]:
        self._trim(time.monotonic())
        return [v for _, v in self._samples]

    def percentile(self, p: float) -> int:
        vals = sorted(self.values())
        if not vals:
            return 0
        k = min(len(vals) - 1, max(0, round(p / 100.0 * (len(vals) - 1))))
        return vals[k]

    def last(self) -> int:
        return self._samples[-1][1] if self._samples else 0

    def clear(self) -> None:
        self._samples = []


class StatsTracker(QObject):
    """Rolling stage timings + session counters, exposed to QML."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rings = {stage: _Ring() for stage in STAGES}
        self._reads = 0
        self._dropped = 0
        self._errors = 0
        self._running = False
        self._session_start = 0.0
        # Coalesce bursts of pipeline results (and progress updates) into at
        # most a few QML notifications per second while always publishing the
        # final state promptly.
        self._emit = CoalescedEmitter(self, "changed", interval_ms=50)
        self._stats_cache: dict | None = None
        self._spark_cache: list[int] | None = None

        # Uptime ticks only while a session is running; cheap 1 s heartbeat.
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

    # -- feeding ----------------------------------------------------------
    def set_running(self, running: bool) -> None:
        running = bool(running)
        if self._running == running:
            return
        self._running = running
        if running:
            self._session_start = self._session_start or time.monotonic()
            self._timer.start()
        else:
            self._timer.stop()
        self._emit.cancel()
        self._emit.emit_now()

    def record_result(self, timings: dict, confidence: float = 0.0) -> None:
        """A completed pipeline pass. Unknown/absent stages stay at 0."""
        del confidence
        try:
            total = int(timings.get("total", 0) or 0)
        except Exception:
            total = 0
        if total <= 0:
            # Clipboard/file input has no capture timing story to tell.
            return
        if self._running:
            self._session_start = self._session_start or time.monotonic()
            if not self._timer.isActive():
                self._timer.start()
        self._reads += 1
        for stage in ("capture", "ocr", "translate"):
            self._rings[stage].push(int(timings.get(stage, 0) or 0))
        self._rings["total"].push(total)
        self._stats_cache = None
        self._spark_cache = None
        self._emit.schedule()

    def record_failure(self) -> None:
        """A dispatched pass that produced no line (pipeline/OCR error)."""
        self._dropped += 1
        self._errors += 1
        self._emit.schedule()

    def flush(self) -> None:
        """Publish any pending coalesced telemetry update immediately."""
        self._emit.flush()

    def cancel_pending(self) -> None:
        self._emit.cancel()

    def stop_timer(self) -> None:
        """Stop the uptime heartbeat during controller teardown."""
        self._timer.stop()

    def reset_session(self) -> None:
        """Paused means off: clear rolling stats and session counters."""
        for ring in self._rings.values():
            ring.clear()
        self._reads = 0
        self._dropped = 0
        self._errors = 0
        self._running = False
        self._session_start = 0.0
        self._stats_cache = None
        self._spark_cache = None
        self._timer.stop()
        self._emit.cancel()
        self._emit.emit_now()

    def _tick(self) -> None:
        if self._running and self._session_start:
            self._emit.schedule()

    # -- properties -------------------------------------------------------
    @staticmethod
    def _percentile(sorted_vals: list[int], p: float) -> int:
        if not sorted_vals:
            return 0
        k = min(len(sorted_vals) - 1, max(0, round(p / 100.0 * (len(sorted_vals) - 1))))
        return sorted_vals[k]

    @Property("QVariantMap", notify=changed)
    def stageStats(self) -> dict:
        if self._stats_cache is not None:
            return {stage: dict(vals)
                    for stage, vals in self._stats_cache.items()}
        out = {}
        for stage in STAGES:
            ring = self._rings[stage]
            if stage == "overlay":
                # Overlay timing is vsync-gated on the GTK side; no data yet.
                out[stage] = {"last": 0, "p50": 0, "max": 0, "count": 0}
                continue
            vals = ring.values()
            sorted_vals = sorted(vals)
            out[stage] = {
                "last": vals[-1] if vals else 0,
                "p50": self._percentile(sorted_vals, 50),
                "p95": self._percentile(sorted_vals, 95),
                "p99": self._percentile(sorted_vals, 99),
                "max": sorted_vals[-1] if sorted_vals else 0,
                "count": len(vals),
            }
        self._stats_cache = out
        return {stage: dict(vals) for stage, vals in out.items()}

    @Property("QVariantList", notify=changed)
    def sparkline(self) -> list[int]:
        if self._spark_cache is None:
            self._spark_cache = self._rings["total"].values()
        return list(self._spark_cache)

    @Property(int, notify=changed)
    def reads(self) -> int:
        return self._reads

    @Property(int, notify=changed)
    def dropped(self) -> int:
        return self._dropped

    @Property(int, notify=changed)
    def errors(self) -> int:
        return self._errors

    @Property(float, notify=changed)
    def readability(self) -> float:
        total = self._reads + self._dropped
        if total <= 0:
            return 1.0
        return self._reads / total

    @Property(int, notify=changed)
    def uptimeSeconds(self) -> int:
        if not self._session_start:
            return 0
        return max(0, int(time.monotonic() - self._session_start))
