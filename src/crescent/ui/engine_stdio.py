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

        controller.translationReady.connect(self._on_translation_ready)
        controller.errorRaised.connect(self._on_error_raised)
        controller.stateChanged.connect(self._on_state_changed)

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
                 "region": {"valid": c.regionValid, "text": c.regionText},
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
        if self._controller.busy:
            return [self._error(message.get("id"), "busy — one capture at a "
                                                      "time")]
        self._next_pending_key += 1
        # Preserve the client id verbatim: a request without one must echo
        # JSON null, not the string "None".
        self._pending[self._next_pending_key] = message.get("id")
        while len(self._pending) > self._MAX_PENDING:
            self._pending.pop(min(self._pending), None)
        # The capture command honors the active trigger mode: in trigger
        # mode a running engine waits for the frame to settle first.
        self._controller.triggerCapture()
        return [self._ack(message)]

    def _req_pause(self, message: dict) -> list[dict]:
        self._controller.pause()
        return [self._ack(message)]

    def _req_resume(self, message: dict) -> list[dict]:
        self._controller.resume()
        return [self._ack(message)]

    def _req_toggle_pause(self, message: dict) -> list[dict]:
        self._controller.togglePause()
        return [self._ack(message)]

    def _req_switch_profile(self, message: dict) -> list[dict]:
        name = str(message.get("name") or "")
        if not name:
            return [self._error(message.get("id"), "switch_profile needs a name")]
        self._controller.switchProfile(name)
        return [self._ack(message, profile=self._controller.activeProfile)]

    # -- engine -> client events -------------------------------------------
    def _event(self, kind: str, **fields) -> None:
        out = {"v": PROTOCOL_VERSION, "type": kind}
        out.update(fields)
        self._emit(out)

    def _drain_pending(self) -> str | None:
        if not self._pending:
            return None
        key = min(self._pending)
        return self._pending.pop(key)

    def _on_translation_ready(self) -> None:
        c = self._controller
        self._event("result", id=self._drain_pending(), ok=True,
                    src=c.lastSrc, dst=c.lastDst, provider=c.lastProvider,
                    latency_ms=c.lastLatencyMs,
                    confidence=c.lastConfidence,
                    detected_lang=c.lastSrcLang,
                    ocr_engine=c.ocrEngine)

    def _on_error_raised(self, title: str, message: str) -> None:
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
