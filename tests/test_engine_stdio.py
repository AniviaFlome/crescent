"""Engine protocol contracts: envelope, handshake, wire rules, events.

Driven against a stub controller so the tests stay pure protocol checks:
no AppController churn (12 real controllers per run corrupt Qt timer
state on some PySide6 builds and segfault the next QML test in the
sandbox), no OCR imports, no worker threads. The real-controller path
is verified standalone: `crescent --engine-stdio` (ready -> pong ->
bye on EOF).
"""
import json
import types

import pytest

pytest.importorskip("PySide6.QtCore")

from PySide6.QtCore import QObject, Signal

from crescent import __version__
from crescent.ui.engine_stdio import PROTOCOL_VERSION, EngineStdio, _find_forbidden

_CHAIN = {
    "capture": {"last": 12, "p50": 20, "p95": 40, "p99": 44, "max": 60, "count": 5},
    "ocr": {"last": 33, "p50": 40, "p95": 58, "p99": 58, "max": 58, "count": 5},
    "translate": {"last": 189, "p50": 227, "p95": 500, "p99": 500, "max": 502, "count": 5},
    "overlay": {"last": 0, "p50": 0, "p95": 0, "p99": 0, "max": 0, "count": 0},
    "total": {"last": 234, "p50": 351, "p95": 500, "p99": 500, "max": 502, "count": 5},
}


class StubController(QObject):
    """The AppController surface the engine touches — nothing else."""

    translationReady = Signal()
    errorRaised = Signal(str, str)
    stateChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running = False
        self.busy = False
        self.stage = "idle"
        self.activeProfile = "default"
        self.regionValid = True
        self.regionText = "800x200 @ 36,782"
        self.lastSrc = ""
        self.lastDst = ""
        self.lastProvider = ""
        self.lastLatencyMs = 0
        self.lastConfidence = 0.0
        self.lastSrcLang = ""
        self.ocrEngine = ""
        self.historyModel = types.SimpleNamespace(count=0)
        self.profileEditor = types.SimpleNamespace(values={})
        self.settings = types.SimpleNamespace(values={})
        self.providers = types.SimpleNamespace(enabledNames=["google"])
        self.portalAvailable = False
        self.portalPinned = False
        self.portalSourceTitle = ""
        self._fake_busy_on_ocr = True
        self.stats = types.SimpleNamespace(
            reads=5, dropped=1, errors=1, uptimeSeconds=63, readability=0.833,
            stageStats=_CHAIN)

    def ocrOnce(self):
        if self._fake_busy_on_ocr:
            self.busy = True
        self.stateChanged.emit()

    # The capture command honors the trigger mode; the fake records it.
    def triggerCapture(self):
        self._triggers = getattr(self, "_triggers", 0) + 1
        self.ocrOnce()

    def pause(self):
        self.running = False
        self.stateChanged.emit()

    def resume(self):
        self.running = True
        self.stateChanged.emit()

    def togglePause(self):
        self.running = not self.running
        self.stateChanged.emit()

    def switchProfile(self, name):
        self.activeProfile = str(name)

    def shutdown(self):
        pass


@pytest.fixture()
def engine(qapp):
    controller = StubController()
    eng = EngineStdio(controller, wire_io=False)
    eng.emitted = []
    eng._emit_real = eng._emit
    eng._emit = lambda msg: eng.emitted.append(msg)
    yield eng
    eng.stop()


def _req(kind, **fields):
    body = {"v": PROTOCOL_VERSION, "type": kind}
    body.update(fields)
    return json.dumps(body)


def test_find_forbidden_rejects_pixel_payloads():
    assert _find_forbidden({"png": "base64..."})
    assert _find_forbidden({"nested": {"frame": [1, 2]}})
    assert _find_forbidden({"list": [{"image": 1}]})
    assert not _find_forbidden({"src": "hello", "deep": {"x": 1}})
    assert not _find_forbidden({"boxes": [{"x": 1, "w": 4}]})


def test_malformed_lines_get_errors_not_crashes(engine):
    for line in ("", "   ", "not json", "[1,2]", '"string"'):
        responses = engine.handle_line(line)
        if not line.strip():
            assert responses == []
            continue
        assert len(responses) == 1
        assert responses[0]["type"] == "error"
        assert responses[0]["v"] == PROTOCOL_VERSION


def test_protocol_version_is_enforced(engine):
    responses = engine.handle_line('{"v": 99, "type": "ping", "id": "a"}')
    assert responses[0]["type"] == "error"
    assert "protocol version" in responses[0]["message"]
    assert responses[0]["id"] == "a"


def test_pixel_data_is_rejected_by_the_wire_rule(engine):
    responses = engine.handle_line(
        '{"v": 1, "type": "ping", "id": "px", "png": "AAAA"}')
    assert responses[0]["type"] == "error"
    assert responses[0]["id"] == "px"
    assert "pixel" in responses[0]["message"]


def test_ping_and_hello_handshake(engine):
    responses = engine.handle_line(_req("ping", id="p1"))
    assert responses == [{"v": PROTOCOL_VERSION, "type": "pong", "id": "p1"}]

    responses = engine.handle_line(_req("hello", id="h1", pid=12345))
    assert responses[0]["type"] == "pong"
    assert responses[0]["protocol"] == PROTOCOL_VERSION
    assert engine._client_pid == 12345


def test_unknown_type_gets_error_with_id_echo(engine):
    responses = engine.handle_line(_req("teleport", id="t1"))
    assert responses[0]["type"] == "error"
    assert "unknown type" in responses[0]["message"]
    assert responses[0]["id"] == "t1"


def test_status_snapshot_shape(engine):
    responses = engine.handle_line(_req("status", id="s1"))
    snap = responses[0]
    assert snap["type"] == "snapshot"
    assert snap["id"] == "s1"
    assert snap["version"] == __version__
    assert snap["running"] is False
    assert isinstance(snap["region"], dict) and "valid" in snap["region"]
    assert isinstance(snap["languages"], dict)
    assert snap["providers"] == ["google"]
    assert snap["stats"]["reads"] == 5
    for stage in ("capture", "ocr", "translate", "total"):
        assert stage in snap["stats"]["chain"]
    assert snap["stats"]["uptime_s"] == 63
    assert snap["history_lines"] == 0
    # No pixel data ever leaves the engine either.
    assert "png" not in json.dumps(snap)


def test_pause_resume_ack_and_state_event(engine):
    responses = engine.handle_line(_req("resume", id="r1"))
    assert responses[0]["type"] == "ack"
    assert engine._controller.running is True

    responses = engine.handle_line(_req("pause", id="p2"))
    assert responses[0]["type"] == "ack"
    assert engine._controller.running is False

    responses = engine.handle_line(_req("toggle_pause", id="t3"))
    assert responses[0]["type"] == "ack"
    assert engine._controller.running is True

    # Each controller state change surfaced as a protocol event.
    states = [m for m in engine.emitted if m["type"] == "state"]
    assert states and states[-1]["running"] is True


def test_ocr_once_rejects_when_busy(engine):
    engine.handle_line(_req("ocr_once", id="cap-a"))
    assert engine._controller.busy is True
    responses = engine.handle_line(_req("ocr_once", id="cap-b"))
    assert responses[0]["type"] == "error"
    assert "busy" in responses[0]["message"]


def test_ocr_once_flows_a_result_event_with_the_request_id(engine):
    responses = engine.handle_line(_req("ocr_once", id="cap-1"))
    assert responses[0]["type"] == "ack"

    # Deliver a translation the way the controller contract does.
    c = engine._controller
    c.lastSrc = "こんにちは"
    c.lastDst = "Hello"
    c.lastProvider = "google"
    c.lastLatencyMs = 234
    c.lastConfidence = 0.93
    c.ocrEngine = "rapid"
    c.translationReady.emit()

    results = [m for m in engine.emitted if m["type"] == "result"]
    assert len(results) == 1
    event = results[0]
    assert event["id"] == "cap-1"
    assert event["ok"] is True
    assert event["src"] == "こんにちは"
    assert event["dst"] == "Hello"
    assert event["latency_ms"] == 234


def test_error_result_drains_the_pending_id(engine):
    engine.handle_line(_req("ocr_once", id="cap-2"))
    engine._controller.errorRaised.emit("Translation failed", "network down")
    events = [m for m in engine.emitted if m["type"] == "error"]
    assert events and events[0]["id"] == "cap-2"
    assert "network down" in events[0]["message"]


def test_ocr_once_without_id_drains_null_not_string_none(engine):
    # A request with no client id must echo JSON null — not the string
    # "None" — on its result event.
    engine.handle_line(_req("ocr_once"))
    engine._controller.translationReady.emit()
    events = [m for m in engine.emitted if m["type"] == "result"]
    assert events and events[0]["id"] is None


def test_switch_profile_rejects_missing_name(engine):
    responses = engine.handle_line(_req("switch_profile", id="sp1"))
    assert responses[0]["type"] == "error"
    assert "name" in responses[0]["message"]


def test_switch_profile_acks_and_reports(engine):
    responses = engine.handle_line(_req("switch_profile", id="sp2",
                                         name="Elden Ring"))
    assert responses[0]["type"] == "ack"
    assert responses[0]["profile"] == "Elden Ring"


def test_stop_is_idempotent_and_emits_bye(engine):
    engine.stop()
    byes = [m for m in engine.emitted if m["type"] == "bye"]
    assert len(byes) == 1
    engine.stop()
    byes = [m for m in engine.emitted if m["type"] == "bye"]
    assert len(byes) == 1
    assert engine.finished()


def test_stop_invokes_on_stop_once_and_fires_on_eof_and_dead_client(qapp):
    import os

    ctrl = StubController()
    r_fd, w_fd = os.pipe()
    stopped = []
    eng = EngineStdio(ctrl, in_fd=r_fd, out_fd=1, wire_io=True,
                      on_stop=lambda: stopped.append("quit"))
    emitted = []
    eng._emit = lambda msg: emitted.append(msg)
    try:
        # Close write end so _on_readable sees EOF (b"") -> stop + on_stop once.
        os.close(w_fd)
        eng._on_readable()
        assert eng.finished()
        assert stopped == ["quit"]
        assert [m for m in emitted if m["type"] == "bye"]
        eng.stop()
        assert stopped == ["quit"]
    finally:
        try:
            os.close(r_fd)
        except OSError:
            pass

    # Dead client PID triggers _check_client() -> stop + on_stop once.
    ctrl2 = StubController()
    stopped2 = []
    eng2 = EngineStdio(ctrl2, wire_io=False, on_stop=lambda: stopped2.append("quit"))
    eng2._emit = lambda _msg: None
    eng2._client_pid = 999_999_999
    eng2._check_client()
    assert eng2.finished()
    assert stopped2 == ["quit"]
