"""Versioned JSON-lines engine mode over stdio.

This is a hedge seam, not a product feature: the GUI keeps running
in-process today, but this mode proves the controller can be driven
as an engine by any future frontend (webview spike, Slint, anything)
without re-architecting the pipeline. It mirrors the overlay child's
proven framing rules — one JSON object per line, a ``ready``
handshake, exit on stdin EOF (the LSP rule), and a client-PID
watchdog so the engine never outlives its GUI.

Protocol (v1)
-------------
Every message is a single JSON object per line with an envelope:

    {"v": 1, "type": "...", "id": "..."}

Engine -> client on startup::

    {"v":1,"type":"ready","protocol":1,"pid":123,"version":"0.2.0"}

Requests (client -> engine), each carrying a client-chosen ``id``
that is echoed on every response:

    hello    {"pid": 1234}          handshake; engine watchdogs the pid
    ping     {}                      -> pong
    status   {}                      -> snapshot
    ocr_once {}                      -> ack, then a "result" event
    pause / resume / toggle_pause     -> ack, then "state" events
    switch_profile {"name": "..."}   -> ack, or error

Responses/events (engine -> client): pong, snapshot, ack, state,
result, error, bye.

Additive v1 snapshot fields (task 3.1): ``provider_details`` (secret-free
name/type/enabled/model/key_count for configured provider instances) and
``provider_warnings`` (migration/fallback diagnostics). The existing
``providers`` field remains the ordered QStringList of enabled provider
instance names.

Wire rules, enforced in code:

* **No pixel data.** Any request containing a png/frame/image/pixels
  key anywhere is rejected with a protocol error — frames stay in the
  engine; only derived results (text, timings, boxes-as-numbers) cross.
* Unknown types and bad envelopes get an ``error`` response, never a
  crash or silence.
* The engine exits on stdin EOF, on SIGTERM, or when the client pid
  from ``hello`` disappears.

Run standalone:  crescent --engine-stdio
"""
from __future__ import annotations

import json
import os
import sys
import time

from PySide6.QtCore import QObject

from .. import __version__

PROTOCOL_VERSION = 1
_FORBIDDEN_KEYS = ("png", "frame", "image", "pixels", "bitmap", "bg_patch_b64")


def _find_forbidden(value) -> bool:
    if isinstance(value, dict):
        return any(k in _FORBIDDEN_KEYS or _find_forbidden(v)
                   for k, v in value.items())
    if isinstance(value, list):
        return any(_find_forbidden(v) for v in value)
    return False


def _safe_bool_attr(obj, name: str, default: bool = False) -> bool:
    try:
        value = getattr(obj, name)
        if callable(value):
            value = value()
        return bool(value)
    except Exception:
        return default


def _extra_region_is_valid(region) -> bool:
    if isinstance(region, dict):
        w, h = region.get("w", 0), region.get("h", 0)
    else:
        w, h = getattr(region, "w", 0), getattr(region, "h", 0)
    try:
        return int(w or 0) > 10 and int(h or 0) > 10
    except (TypeError, ValueError):
        return False


def _capture_region_available(controller) -> bool:
    """Main region valid OR any valid extra region (matches worker logic)."""
    marker = object()
    value = marker
    try:
        value = controller.captureRegionAvailable
    except Exception:
        value = marker
    if value is not marker:
        try:
            if callable(value):
                value = value()
            return bool(value)
        except Exception:
            pass
    if _safe_bool_attr(controller, "regionValid", False):
        return True
    extras = None
    for name in ("extraRegions", "extra_regions"):
        try:
            extras = getattr(controller, name)
        except Exception:
            extras = None
        if extras is not None:
            break
    if extras is None:
        profile = getattr(controller, "profile", None)
        if profile is not None:
            extras = getattr(profile, "extra_regions", None)
    if extras is None:
        return _safe_bool_attr(controller, "regionValid", True)
    try:
        return any(_extra_region_is_valid(region) for region in extras)
    except Exception:
        return False


def _controller_partial_errors(controller) -> list[str]:
    for name in ("lastPartialErrors", "partialErrors", "_last_partial_errors"):
        try:
            value = getattr(controller, name)
        except Exception:
            continue
        if callable(value):
            try:
                value = value()
            except Exception:
                continue
        if value is None:
            continue
        try:
            return [str(err) for err in value]
        except Exception:
            return []
    return []


def _capture_state(controller) -> tuple[bool, str, bool]:
    try:
        stage = str(getattr(controller, "stage", "") or "")
    except Exception:
        stage = ""
    return (
        _safe_bool_attr(controller, "busy", False),
        stage,
        _safe_bool_attr(controller, "_trigger_active", False),
    )


def _capture_started(before, after) -> bool:
    before_busy, before_stage, before_trigger = before
    busy, stage, trigger = after
    if busy and not before_busy:
        return True
    if trigger and not before_trigger:
        return True
    return bool(stage != before_stage and stage not in ("", "idle"))


class EngineStdio(QObject):
    """Drives an AppController from newline-delimited JSON on stdin.

    ``in_fd``/``out_fd`` are injectable so tests can pump a socketpair
    without spawning a process.
    """

    def __init__(self, controller, in_fd: int = 0, out_fd: int = 1,
                 wire_io: bool = False, on_stop=None, parent=None):
        from PySide6.QtCore import QSocketNotifier, QTimer

        super().__init__(parent)
        self._controller = controller
        self._in_fd = int(in_fd)
        self._out_fd = int(out_fd)
        self._on_stop = on_stop
        self._buffer = b""
        self._client_pid = 0
        self._pending: dict[int, str] = {}
        self._next_pending_key = 0
        self._pending_deadline = 0.0
        self._pending_timer = None

        controller.translationReady.connect(self._on_translation_ready)
        controller.errorRaised.connect(self._on_error_raised)
        controller.stateChanged.connect(self._on_state_changed)
        # Controllers expose captureSkipped (new contract); also accept the
        # translationSkipped alias from lightweight stubs/frontends.
        for signal_name in ("captureSkipped", "translationSkipped"):
            skip_signal = getattr(controller, signal_name, None)
            if skip_signal is not None:
                try:
                    skip_signal.connect(self._on_capture_skipped)
                except Exception:
                    pass

        # Stdio plumbing is opt-in: the protocol core stays inert (no
        # notifier, no watchdog, no fd mode changes) so tests can drive it
        # without a QSocketNotifier watching the *test runner's* stdin —
        # which, at sandbox EOF, fired mid-suite and took the process down.
        self._notifier = None
        self._watchdog = None
        if not wire_io:
            return

        # Non-blocking stdin under the Qt loop; EOF falls out as a read
        # returning b"", which is the shutdown signal.
        os.set_blocking(self._in_fd, False)
        self._notifier = QSocketNotifier(
            self._in_fd, QSocketNotifier.Type.Read, self)
        self._notifier.activated.connect(self._on_readable)

        self._watchdog = QTimer(self)
        self._watchdog.setInterval(2000)
        self._watchdog.timeout.connect(self._check_client)
        self._watchdog.start()

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self._emit({"v": PROTOCOL_VERSION, "type": "ready",
                    "protocol": PROTOCOL_VERSION, "pid": os.getpid(),
                    "version": __version__})

    def stop(self) -> None:
        """Idempotent graceful stop: bye event, controller shutdown."""
        first_stop = not hasattr(self, "_stopped")
        if first_stop:
            self._fail_pending(
                "engine stopped before capture completed",
                title="Capture cancelled")
            self._stop_pending_timeout()
            self._emit({"v": PROTOCOL_VERSION, "type": "bye"})
            self._stopped = True
        try:
            if self._watchdog is not None:
                self._watchdog.stop()
            if self._notifier is not None:
                self._notifier.setEnabled(False)
        except Exception:
            pass
        try:
            self._controller.shutdown()
        except Exception:
            pass
        if first_stop and self._on_stop is not None:
            try:
                self._on_stop()
            except Exception:
                pass

    def finished(self) -> bool:
        return hasattr(self, "_stopped")

    # -- io ----------------------------------------------------------------
    def _emit(self, message: dict) -> None:
        try:
            self._out_fd_write((json.dumps(message, ensure_ascii=False) + "\n")
                               .encode("utf-8"))
        except Exception as exc:  # pragma: no cover
            print(f"crescent-engine: write failed: {exc}", file=sys.stderr)

    _MAX_BUFFER_BYTES = 1024 * 1024
    _MAX_PENDING = 64
    PENDING_TIMEOUT_MS = 30_000

    def _out_fd_write(self, payload: bytes) -> None:
        import select

        view = memoryview(payload)
        while view:
            try:
                n = os.write(self._out_fd, view)
            except BlockingIOError:
                _, ready, _ = select.select([], [self._out_fd], [], 2.0)
                if not ready:
                    raise TimeoutError("engine stdout write timed out") from None
                continue
            if n <= 0:
                raise OSError("short write to engine stdout")
            view = view[n:]

    def _on_readable(self) -> None:
        try:
            chunk = os.read(self._in_fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            chunk = b""
        if not chunk:
            # stdin EOF: the GUI died. LSP rule — never linger.
            self._notifier.setEnabled(False)
            self.stop()
            return
        self._buffer += chunk
        if len(self._buffer) > self._MAX_BUFFER_BYTES and b"\n" not in self._buffer:
            self._buffer = b""
            self._emit(self._error(None, "input line exceeds 1 MiB limit"))
            return
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            for response in self.handle_line(line.decode("utf-8", "replace")):
                self._emit(response)

    def _check_client(self) -> None:
        if not self._client_pid:
            return
        try:
            os.kill(self._client_pid, 0)
        except OSError:
            self.stop()

    # -- protocol ----------------------------------------------------------
    def handle_line(self, line: str) -> list[dict]:
        """Parse and dispatch one request line; return the responses.

        Synchronous and side-effect-light so the protocol contract can
        be unit-tested without an event loop.
        """
        line = line.strip()
        if not line:
            return []
        self._expire_pending_if_due()
        try:
            message = json.loads(line)
        except ValueError:
            return [self._error(None, "malformed JSON line")]
        if not isinstance(message, dict):
            return [self._error(None, "envelope must be a JSON object")]
        if message.get("v") != PROTOCOL_VERSION:
            return [self._error(message.get("id"),
                                f"unsupported protocol version "
                                f"{message.get('v')!r} (engine speaks "
                                f"{PROTOCOL_VERSION})")]
        kind = str(message.get("type") or "")
        if _find_forbidden(message):
            return [self._error(
                message.get("id"),
                "pixel data must not cross the wire — frames stay in the "
                "engine; send commands, receive derived results")]

        handler = getattr(self, f"_req_{kind}", None)
        if handler is None:
            return [self._error(message.get("id"), f"unknown type {kind!r}")]
        return handler(message) or []

    def _ack(self, message: dict, **extra) -> dict:
        out = {"v": PROTOCOL_VERSION, "type": "ack", "id": message.get("id")}
        out.update(extra)
        return out

    def _error(self, request_id, text: str) -> dict:
        return {"v": PROTOCOL_VERSION, "type": "error",
                "id": request_id, "message": text}

    # -- requests ----------------------------------------------------------
    def _req_hello(self, message: dict) -> list[dict]:
        try:
            pid = int(message.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        self._client_pid = max(0, pid)
        return [{"v": PROTOCOL_VERSION, "type": "pong", "id": message.get("id"),
                 "protocol": PROTOCOL_VERSION, "engine_pid": os.getpid()}]

    def _req_ping(self, message: dict) -> list[dict]:
        return [{"v": PROTOCOL_VERSION, "type": "pong", "id": message.get("id")}]

    @staticmethod
    def _provider_details(controller) -> tuple[list[dict], list[str]]:
        """Additive, secret-free provider info for v1 snapshot consumers."""
        cfg = getattr(controller, "cfg", None)
        if cfg is None:
            return [], []
        providers = []
        effective = getattr(cfg, "effective_providers", None)
        try:
            if callable(effective):
                providers = list(effective() or [])
            else:
                raw = getattr(cfg, "providers", None) or []
                providers = list(raw) if isinstance(raw, (list, tuple)) else []
        except Exception:
            providers = []
        details = []
        for p in providers[:50]:
            if isinstance(p, dict):
                keys = p.get("keys") if isinstance(p.get("keys"), list) else []
                details.append({
                    "name": str(p.get("name", "")),
                    "type": str(p.get("type", "")),
                    "enabled": bool(p.get("enabled", True)),
                    "model": str(p.get("model", "")),
                    "key_count": len(keys),
                })
            else:
                keys = getattr(p, "keys", None) or []
                details.append({
                    "name": str(getattr(p, "name", "") or ""),
                    "type": str(getattr(p, "type", "") or ""),
                    "enabled": bool(getattr(p, "enabled", True)),
                    "model": str(getattr(p, "model", "") or ""),
                    "key_count": len(keys) if isinstance(keys, (list, tuple)) else 0,
                })
        try:
            warnings = [str(w) for w in (getattr(cfg, "provider_diagnostics", None) or [])]
        except Exception:
            warnings = []
        return details, warnings[:30]

    def _req_status(self, message: dict) -> list[dict]:
        c = self._controller
        stats = c.stats
        chain = stats.stageStats
        profile_vals = c.profileEditor.values or {}
        setting_vals = c.settings.values or {}
        provider_details, provider_warnings = self._provider_details(c)
        return [{"v": PROTOCOL_VERSION, "type": "snapshot",
                 "id": message.get("id"),
                 "version": __version__,
                 "running": c.running,
                 "busy": c.busy,
                 "stage": c.stage,
                 "profile": c.activeProfile,
                 "region": {"valid": c.regionValid,
                            "available": _capture_region_available(c),
                            "text": c.regionText},
                 "languages": {
                     "src": (profile_vals.get("src_lang")
                             or setting_vals.get("src_lang") or ""),
                     "dst": (profile_vals.get("dst_lang")
                             or setting_vals.get("dst_lang") or "")},
                 "providers": c.providers.enabledNames,
                 "provider_details": provider_details,
                 "provider_warnings": provider_warnings,
                 "stats": {"reads": stats.reads, "dropped": stats.dropped,
                           "errors": stats.errors,
                           "uptime_s": stats.uptimeSeconds,
                           "readability": round(stats.readability, 4),
                           "chain": chain},
                 "history_lines": c.historyModel.count,
                 "portal": {"available": c.portalAvailable,
                            "pinned": c.portalPinned,
                            "title": c.portalSourceTitle}}]

    def _req_ocr_once(self, message: dict) -> list[dict]:
        c = self._controller
        if _safe_bool_attr(c, "busy", False):
            return [self._error(message.get("id"), "busy — one capture at a "
                                                      "time")]
        if self._pending:
            return [self._error(message.get("id"), "busy — a capture is "
                                                      "already pending")]
        if not _capture_region_available(c):
            return [self._error(message.get("id"), "no valid capture region — "
                                                      "pick a region first")]
        stale = _safe_bool_attr(c, "regionStale", False)
        if (not stale
                and _safe_bool_attr(c, "regionWindowLocal", False)
                and not _safe_bool_attr(c, "portalPinned", False)):
            stale = True
        if stale:
            return [self._error(message.get("id"), "region does not match "
                                                      "the capture source — pick it again")]
        self._next_pending_key += 1
        key = self._next_pending_key
        # Preserve the client id verbatim: a request without one must echo
        # JSON null, not the string "None".
        self._pending[key] = message.get("id")
        while len(self._pending) > self._MAX_PENDING:
            self._pending.pop(min(self._pending), None)
        self._arm_pending_timeout()
        before = _capture_state(c)
        try:
            requester = getattr(c, "requestOcrOnce", None)
            # The capture command honors the active trigger mode: in trigger
            # mode a running engine waits for the frame to settle first.
            result = (requester() if callable(requester)
                      else c.triggerCapture())
        except Exception as exc:
            self._pending.pop(key, None)
            if not self._pending:
                self._stop_pending_timeout()
            return [self._error(message.get("id"),
                                f"capture failed: {exc}")]
        if result is None:
            accepted = _capture_started(before, _capture_state(c))
        else:
            accepted = bool(result)
        if not accepted:
            self._pending.pop(key, None)
            if not self._pending:
                self._stop_pending_timeout()
            return [self._error(message.get("id"), "capture was not started — "
                                                      "no valid region or region mismatch")]
        if not self._pending:
            self._stop_pending_timeout()
        return [self._ack(message)]

    def _req_pause(self, message: dict) -> list[dict]:
        self._fail_pending("capture cancelled — paused",
                           title="Capture cancelled")
        self._controller.pause()
        return [self._ack(message)]

    def _req_resume(self, message: dict) -> list[dict]:
        self._controller.resume()
        return [self._ack(message)]

    def _req_toggle_pause(self, message: dict) -> list[dict]:
        if self._pending and _safe_bool_attr(self._controller, "running", False):
            self._fail_pending("capture cancelled — paused",
                               title="Capture cancelled")
        self._controller.togglePause()
        return [self._ack(message)]

    def _req_switch_profile(self, message: dict) -> list[dict]:
        name = str(message.get("name") or "")
        if not name:
            return [self._error(message.get("id"), "switch_profile needs a name")]
        if self._pending:
            self._fail_pending("capture cancelled — profile switched",
                               title="Capture cancelled")
        controller = self._controller
        try:
            result = controller.switchProfile(name)
        except Exception as exc:
            return [self._error(message.get("id"),
                                f"switch_profile failed: {exc}")]
        active = getattr(controller, "activeProfile", None)
        if result is False or active != name:
            return [self._error(message.get("id"),
                                f"profile {name!r} not found or invalid")]
        return [self._ack(message, profile=active)]

    # -- engine -> client events -------------------------------------------
    def _event(self, kind: str, **fields) -> None:
        out = {"v": PROTOCOL_VERSION, "type": kind}
        out.update(fields)
        self._emit(out)

    # -- pending capture timeout -------------------------------------------
    def _arm_pending_timeout(self) -> None:
        timeout_ms = max(1, int(getattr(self, "PENDING_TIMEOUT_MS", 30_000)))
        self._pending_deadline = time.monotonic() + timeout_ms / 1000.0
        if self._pending_timer is None:
            try:
                from PySide6.QtCore import QCoreApplication, QTimer
                if QCoreApplication.instance() is None:
                    return
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(self._on_pending_timeout)
                self._pending_timer = timer
            except Exception:
                return
        try:
            self._pending_timer.start(timeout_ms)
        except Exception:
            pass

    def _stop_pending_timeout(self) -> None:
        self._pending_deadline = 0.0
        if self._pending_timer is not None:
            try:
                self._pending_timer.stop()
            except Exception:
                pass

    def _expire_pending_if_due(self) -> None:
        if (self._pending and self._pending_deadline
                and time.monotonic() >= self._pending_deadline):
            self._fail_pending("capture timed out waiting for result",
                               title="Capture timed out")

    def _on_pending_timeout(self) -> None:
        if not self._pending:
            return
        self._fail_pending("capture timed out waiting for result",
                           title="Capture timed out")

    def _drain_pending(self) -> str | None:
        if not self._pending:
            return None
        key = min(self._pending)
        request_id = self._pending.pop(key)
        if not self._pending:
            stop = getattr(self, "_stop_pending_timeout", None)
            if callable(stop):
                stop()
        return request_id

    def _fail_pending(self, message: str, *,
                      title: str = "Capture cancelled") -> None:
        if not self._pending:
            return
        while self._pending:
            request_id = self._drain_pending()
            self._event("error", id=request_id, title=title,
                        message=message)

    def _on_capture_skipped(self, detail: str = "") -> None:
        if not self._pending:
            return
        message = str(detail or "capture skipped before producing a result")
        self._fail_pending(message, title="Capture skipped")

    def _on_translation_ready(self) -> None:
        if not self._pending:
            return
        c = self._controller
        partial_errors = _controller_partial_errors(c)
        self._event("result", id=self._drain_pending(), ok=True,
                    src=c.lastSrc, dst=c.lastDst, provider=c.lastProvider,
                    latency_ms=c.lastLatencyMs,
                    confidence=c.lastConfidence,
                    detected_lang=c.lastSrcLang,
                    ocr_engine=c.ocrEngine,
                    partial_errors=partial_errors)

    def _on_error_raised(self, title: str, message: str) -> None:
        if not self._pending:
            return
        self._event("error", id=self._drain_pending(), title=title,
                    message=message)

    def _on_state_changed(self) -> None:
        c = self._controller
        self._event("state", running=c.running, busy=c.busy, stage=c.stage,
                    profile=c.activeProfile)


def run_engine(in_fd: int = 0, out_fd: int = 1) -> int:
    """Standalone entry: crescent --engine-stdio."""
    import signal

    from PySide6.QtCore import QCoreApplication

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QCoreApplication.instance() or QCoreApplication(sys.argv)

    from .controller import AppController

    controller = AppController(headless=True)
    engine = EngineStdio(controller, in_fd=in_fd, out_fd=out_fd,
                         wire_io=True, on_stop=app.quit)
    engine.start()

    def quit(*_args):
        engine.stop()
        app.quit()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_a: quit())
        except (OSError, ValueError):
            pass

    rc = app.exec()
    controller.shutdown()
    return rc or 0
