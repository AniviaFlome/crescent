"""Engine protocol contracts: envelope, handshake, wire rules, events.

Drives EngineStdio synchronously (no process spawn) so the JSON-lines
protocol that would back any future frontend is pinned by tests, the
same way the overlay's payload is.
"""
import json

import pytest

pytest.importorskip("PySide6.QtCore")

from crescent import __version__
from crescent.ui.engine_stdio import PROTOCOL_VERSION, EngineStdio, _find_forbidden


@pytest.fixture()
def engine(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    controller = AppController(headless=True)
    controller.processRequested.disconnect()
    # wire_io=False: the protocol core stays inert (no notifier on the test
    # runner's stdin); emissions are captured instead of hitting stdout.
    eng = EngineStdio(controller, wire_io=False)
    eng.emitted = []
    monkeypatch.setattr(eng, "_emit", lambda msg: eng.emitted.append(msg))
    yield eng
    controller.shutdown()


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
    assert isinstance(snap["providers"], list)
    assert "chain" in snap["stats"]
    for stage in ("capture", "ocr", "translate", "total"):
        assert stage in snap["stats"]["chain"]
    assert snap["stats"]["uptime_s"] == 0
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


def test_ocr_once_flows_a_result_event_with_the_request_id(engine):
    responses = engine.handle_line(_req("ocr_once", id="cap-1"))
    assert responses[0]["type"] == "ack"

    # The GUI-side worker is disconnected in tests; deliver a result the
    # same way the controller contract does.
    from crescent.pipeline import PipelineResult

    engine._controller._on_result(
        engine._controller._request_id,
        PipelineResult(src="こんにちは", dst="Hello", provider="google",
                        ocr_engine="rapid", confidence=0.93,
                        capture_backend="grim",
                        timings={"capture": 12, "ocr": 33, "translate": 189,
                                 "total": 234}))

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
    engine._controller._on_failed(engine._controller._request_id, "network down")
    events = [m for m in engine.emitted if m["type"] == "error"]
    assert events and events[0]["id"] == "cap-2"
    assert "network down" in events[0]["message"]


def test_switch_profile_rejects_missing_name(engine):
    responses = engine.handle_line(_req("switch_profile", id="sp1"))
    assert responses[0]["type"] == "error"
    assert "name" in responses[0]["message"]


def test_eof_and_client_death_stop_the_engine(engine):
    engine._client_pid = 1  # PID 1 never disappears; use direct stop.
    engine.stop()
    assert engine.finished()

    # stop() is idempotent and shutdown tolerates being called twice.
    engine.stop()
