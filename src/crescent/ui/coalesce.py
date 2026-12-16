"""Small, deterministic throttle/coalescer for high-frequency Qt signals.

The first update in a quiet period is emitted immediately (so the UI reacts
without a frame of latency); any further updates inside the window are
collapsed into a single trailing emission carrying the final state.  When no
Qt event loop is available (plain unit tests), updates fall back to immediate
emission.  ``flush()`` makes the final state observable deterministically in
tests and during teardown.

All emitters share one application-lifetime timer instead of owning a QTimer
per model/controller: rapid controller creation/deletion (tests, profile
switches) must not churn Qt's timer list, which is fragile in PySide6 builds.
"""
from __future__ import annotations

import time
import weakref

from PySide6.QtCore import QCoreApplication, QObject, QTimer


class _SharedScheduler:
    __slots__ = ("_emitters", "_started", "_timer")

    def __init__(self):
        self._timer: QTimer | None = None
        self._emitters: dict[int, weakref.ReferenceType] = {}
        self._started = False

    def _ensure_timer(self) -> QTimer:
        if self._timer is None:
            timer = QTimer()
            timer.setInterval(10)
            timer.timeout.connect(self._tick)
            self._timer = timer
        return self._timer

    def add(self, emitter: CoalescedEmitter) -> None:
        if QCoreApplication.instance() is None:
            return
        self._emitters[id(emitter)] = weakref.ref(emitter)
        timer = self._ensure_timer()
        if not timer.isActive():
            timer.start()

    def _tick(self) -> None:
        now = time.monotonic()
        for key, ref in list(self._emitters.items()):
            emitter = ref()
            if emitter is None:
                self._emitters.pop(key, None)
                continue
            try:
                emitter._poll(now)
            except Exception:
                self._emitters.pop(key, None)
            if emitter is not None and not emitter.pending:
                self._emitters.pop(key, None)
        if not self._emitters and self._timer is not None:
            self._timer.stop()


_scheduler = _SharedScheduler()


class CoalescedEmitter:
    """Throttle a Qt signal with a guaranteed trailing final emission."""

    def __init__(self, owner, signal, interval_ms: int = 40):
        try:
            self._owner_ref = weakref.ref(owner)
        except Exception:
            self._owner_ref = None
        # Prefer a signal name so we never retain a bound SignalInstance (and
        # its owner) in a cycle; accepting a signal object keeps the helper
        # usable for standalone callers/tests.
        self._signal_name = signal if isinstance(signal, str) else ""
        self._signal = None if self._signal_name else signal
        self._interval = max(1, int(interval_ms)) / 1000.0
        self._pending = False
        self._deadline = 0.0
        self._last_emit = float("-inf")

    def _live_owner(self):
        if self._owner_ref is None:
            return None
        owner = self._owner_ref()
        if owner is None:
            return None
        if isinstance(owner, QObject):
            try:
                import shiboken6
                if not shiboken6.isValid(owner):
                    return None
            except Exception:
                pass
        return owner

    def _emit_signal(self) -> None:
        owner = self._live_owner()
        if self._owner_ref is not None and owner is None:
            return
        try:
            if self._signal_name:
                signal = getattr(owner, self._signal_name)
            else:
                signal = self._signal
            signal.emit()
        except (AttributeError, RuntimeError):
            pass

    def _on_timeout(self) -> None:
        if not self._pending:
            return
        self._pending = False
        self._last_emit = time.monotonic()
        self._emit_signal()

    def _poll(self, now: float) -> None:
        if self._pending and now >= self._deadline:
            self._on_timeout()

    def emit_now(self) -> None:
        """Emit immediately, dropping any pending trailing emission."""
        self._pending = False
        self._last_emit = time.monotonic()
        self._emit_signal()

    def cancel(self) -> None:
        """Drop a pending trailing emission (the caller emitted final state)."""
        self._pending = False

    def defer(self) -> None:
        """Coalesce into a trailing emission even in a quiet period."""
        if QCoreApplication.instance() is None:
            self.emit_now()
            return
        now = time.monotonic()
        self._pending = True
        self._deadline = now + self._interval
        _scheduler.add(self)

    def schedule(self) -> None:
        if QCoreApplication.instance() is None:
            self.emit_now()
            return
        now = time.monotonic()
        if not self._pending and (now - self._last_emit) >= self._interval:
            self.emit_now()
            return
        self._pending = True
        if self._deadline < now:
            self._deadline = now + self._interval
        _scheduler.add(self)

    def flush(self) -> bool:
        """Emit a pending trailing update now; return True when one was sent."""
        if not self._pending:
            return False
        self._pending = False
        self._last_emit = time.monotonic()
        self._emit_signal()
        return True

    @property
    def pending(self) -> bool:
        return self._pending
