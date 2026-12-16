"""TDD regression tests for audit round-2 follow-up core fixes (engine,
controller, worker, pipeline)."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("PySide6.QtCore")

from PySide6.QtCore import QObject, Signal

from crescent.config import AppConfig, Profile, Region
from crescent.ocr.pipeline import OcrResult
from crescent.pipeline import PipelineResult, TranslationPipeline
from crescent.translate.base import TranslateResult
from crescent.translate.chain import ChainResult
from crescent.ui.engine_stdio import PROTOCOL_VERSION, EngineStdio


def _req(kind, **fields):
    body = {"v": PROTOCOL_VERSION, "type": kind}
    body.update(fields)
    return json.dumps(body)


class StubController(QObject):
    """Engine protocol surface for pure engine tests."""

    translationReady = Signal()
    errorRaised = Signal(str, str)
    stateChanged = Signal()
    captureSkipped = Signal(str)

    def __init__(self, *, capture_region=True, parent=None):
        super().__init__(parent)
        self.running = False
        self.busy = False
        self.stage = "idle"
        self.activeProfile = "default"
        self.regionValid = bool(capture_region)
        self.captureRegionAvailable = bool(capture_region)
        self.regionStale = False
        self.regionWindowLocal = False
        self.portalPinned = False
        self.regionText = ""
        self.lastSrc = ""
        self.lastDst = ""
        self.lastProvider = ""
        self.lastLatencyMs = 0
        self.lastConfidence = 0.0
        self.lastSrcLang = ""
        self.lastPartialErrors = []
        self.ocrEngine = ""
        self.profileEditor = type("NS", (), {"values": {}})()
        self.settings = type("NS", (), {"values": {}})()
        self.providers = type("NS", (), {"enabledNames": ["google"]})()
        self.stats = type("NS", (), {
            "reads": 0, "dropped": 0, "errors": 0, "uptimeSeconds": 0,
            "readability": 1.0, "stageStats": {}})()
        self.portalAvailable = False
        self.portalSourceTitle = ""
        self.historyModel = type("NS", (), {"count": 0})()
        self.pause_calls = 0
        self.switch_calls: list[str] = []
        self.ocr_calls = 0

    def requestOcrOnce(self):
        self.ocr_calls += 1
        self.busy = True
        self.stage = "capture"
        self.stateChanged.emit()
        return True

    def triggerCapture(self):
        return self.requestOcrOnce()

    def pause(self):
        self.pause_calls += 1
        self.running = False
        self.busy = False
        self.stage = "idle"
        self.stateChanged.emit()

    def resume(self):
        self.running = True
        self.stateChanged.emit()

    def togglePause(self):
        if self.running:
            self.pause()
        else:
            self.resume()

    def switchProfile(self, name):
        self.switch_calls.append(str(name))
        self.activeProfile = str(name)
        self.stateChanged.emit()
        return True

    def shutdown(self):
        pass


def _engine(controller):
    eng = EngineStdio(controller, wire_io=False)
    eng.emitted = []
    eng._emit = lambda msg: eng.emitted.append(msg)
    return eng


def _events(eng, kind):
    return [m for m in eng.emitted if m["type"] == kind]


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


# ── 1. Engine ocr_once pending never wedges on skip/cancel/timeout ─────────

def test_engine_skip_signal_resolves_pending_and_unblocks_next_ocr_once(qapp):
    ctrl = StubController()
    eng = _engine(ctrl)

    # Unsolicited skip while idle is ignored.
    ctrl.captureSkipped.emit("nothing pending")
    assert _events(eng, "error") == []

    responses = eng.handle_line(_req("ocr_once", id="cap-skip"))
    assert responses[0]["type"] == "ack"
    assert len(eng._pending) == 1

    ctrl.busy = False
    ctrl.stage = "idle"
    ctrl.captureSkipped.emit("no new frame")

    errors = _events(eng, "error")
    assert len(errors) == 1
    assert errors[0]["id"] == "cap-skip"
    assert "no new frame" in errors[0]["message"]
    assert eng._pending == {}

    responses = eng.handle_line(_req("ocr_once", id="cap-next"))
    assert responses[0]["type"] == "ack"
    assert responses[0]["id"] == "cap-next"
    assert len(eng._pending) == 1


def test_engine_pause_with_pending_emits_terminal_error_and_clears(qapp):
    ctrl = StubController()
    ctrl.running = True
    eng = _engine(ctrl)

    assert eng.handle_line(_req("ocr_once", id="cap-pause"))[0]["type"] == "ack"
    before_pause = len(eng.emitted)
    responses = eng.handle_line(_req("pause", id="pause-1"))
    assert responses[0]["type"] == "ack"

    errors = _events(eng, "error")
    assert errors and errors[0]["id"] == "cap-pause"
    assert eng._pending == {}
    assert ctrl.pause_calls == 1

    # Terminal error is emitted before the pause's state notification.
    kinds = [m["type"] for m in eng.emitted[before_pause:]]
    assert kinds.index("error") < kinds.index("state")

    assert eng.handle_line(_req("ocr_once", id="cap-after"))[0]["type"] == "ack"


def test_engine_switch_profile_with_pending_emits_terminal_error_and_clears(qapp):
    ctrl = StubController()
    eng = _engine(ctrl)

    assert eng.handle_line(_req("ocr_once", id="cap-switch"))[0]["type"] == "ack"
    before_switch = len(eng.emitted)
    responses = eng.handle_line(
        _req("switch_profile", id="sp-1", name="game"))
    assert responses[0]["type"] == "ack"
    assert responses[0]["profile"] == "game"

    errors = _events(eng, "error")
    assert errors and errors[0]["id"] == "cap-switch"
    assert eng._pending == {}
    assert ctrl.switch_calls == ["game"]
    kinds = [m["type"] for m in eng.emitted[before_switch:]]
    assert kinds.index("error") < kinds.index("state")

    ctrl.busy = False
    ctrl.stage = "idle"
    assert eng.handle_line(_req("ocr_once", id="cap-after-sp"))[0]["type"] == "ack"


def test_engine_pending_timeout_clears_with_error_and_allows_retry(qapp):
    ctrl = StubController()
    eng = _engine(ctrl)

    assert eng.handle_line(_req("ocr_once", id="cap-timeout"))[0]["type"] == "ack"
    assert eng._pending
    assert eng._pending_timer is not None
    assert eng._pending_timer.isActive()

    eng._on_pending_timeout()

    errors = _events(eng, "error")
    assert errors and errors[0]["id"] == "cap-timeout"
    assert "timed out" in errors[0]["message"].lower()
    assert eng._pending == {}
    assert not eng._pending_timer.isActive()

    ctrl.busy = False
    ctrl.stage = "idle"
    assert eng.handle_line(_req("ocr_once", id="cap-retry"))[0]["type"] == "ack"


def test_engine_stop_clears_pending_with_terminal_error(qapp):
    ctrl = StubController()
    eng = _engine(ctrl)
    assert eng.handle_line(_req("ocr_once", id="cap-stop"))[0]["type"] == "ack"

    eng.stop()

    errors = _events(eng, "error")
    assert errors and errors[0]["id"] == "cap-stop"
    assert eng._pending == {}
    byes = _events(eng, "bye")
    assert byes


def test_controller_skip_and_invalidation_paths_notify_engine(controller, qapp):
    from crescent.config import Region

    controller.profile.region = Region(10, 10, 100, 50)
    eng = _engine(controller)

    # Worker-level skipped signal.
    assert eng.handle_line(_req("ocr_once", id="skip-worker"))[0]["type"] == "ack"
    rid = controller._request_id
    controller._on_skipped(rid)
    assert eng._pending == {}
    assert any(m["id"] == "skip-worker" for m in _events(eng, "error"))

    # Pipeline result skipped (e.g. no text / duplicate frame).
    assert eng.handle_line(_req("ocr_once", id="skip-result"))[0]["type"] == "ack"
    rid = controller._request_id
    controller._on_result(rid, PipelineResult(skipped=True))
    assert eng._pending == {}
    assert any(m["id"] == "skip-result" for m in _events(eng, "error"))

    # Direct pause invalidation.
    assert eng.handle_line(_req("ocr_once", id="cancel-pause"))[0]["type"] == "ack"
    controller.pause()
    assert eng._pending == {}
    assert any(m["id"] == "cancel-pause" for m in _events(eng, "error"))

    # Direct profile switch invalidation (request-id bump via configure).
    controller.createProfile("game")
    controller.profile.region = Region(10, 10, 100, 50)
    assert eng.handle_line(_req("ocr_once", id="cancel-switch"))[0]["type"] == "ack"
    assert controller.switchProfile("default") is True
    assert eng._pending == {}
    assert any(m["id"] == "cancel-switch" for m in _events(eng, "error"))

    # Worker config/region invalidation path.
    assert eng.handle_line(_req("ocr_once", id="cancel-config"))[0]["type"] == "ack"
    controller._configure_worker()
    assert eng._pending == {}
    assert any(m["id"] == "cancel-config" for m in _events(eng, "error"))


# ── 2. Extra-region-only profiles are valid capture targets ────────────────

def test_engine_accepts_extra_region_only_profile(qapp):
    ctrl = StubController(capture_region=True)
    ctrl.regionValid = False
    eng = _engine(ctrl)
    responses = eng.handle_line(_req("ocr_once", id="extra-ok"))
    assert responses[0]["type"] == "ack"
    assert ctrl.ocr_calls == 1


def test_engine_rejects_profile_with_no_regions(qapp):
    ctrl = StubController(capture_region=False)
    ctrl.regionValid = False
    eng = _engine(ctrl)
    responses = eng.handle_line(_req("ocr_once", id="no-region"))
    assert responses[0]["type"] == "error"
    assert "region" in responses[0]["message"].lower()
    assert eng._pending == {}
    assert ctrl.ocr_calls == 0


def test_controller_capture_region_available_and_engine_extra_only(controller, qapp):
    controller.profile.region = Region(0, 0, 0, 0)
    controller.profile.extra_regions = [{"x": 10, "y": 10, "w": 30, "h": 30}]
    assert controller.captureRegionAvailable is True

    eng = _engine(controller)
    responses = eng.handle_line(_req("ocr_once", id="extra-only"))
    assert responses[0]["type"] == "ack"
    controller._on_skipped(controller._request_id)
    assert eng._pending == {}

    controller.profile.extra_regions = []
    assert controller.captureRegionAvailable is False
    responses = eng.handle_line(_req("ocr_once", id="truly-empty"))
    assert responses[0]["type"] == "error"
    assert "region" in responses[0]["message"].lower()
    assert eng._pending == {}


# ── 3 + 9. Partial failures: no dedup commit, UI/telemetry/engine surface ──

class _TextOcr:
    engine_name = "fake"

    def run(self, image):
        text = bytes(image).decode("utf-8")
        lines = [text] if text else []
        return OcrResult(lines, text, "fake", [], 0.9 if text else 0.0, {})


class _FlakyChain:
    def __init__(self, *, fail_text: str = "Beta"):
        self.fail_text = fail_text
        self.calls: list[str] = []
        self.failures_remaining = 1

    def translate(self, text, src="English", dst="Turkish", context=None):
        self.calls.append(text)
        if text == self.fail_text and self.failures_remaining:
            self.failures_remaining -= 1
            return ChainResult(None, ["provider down"], [], total_ms=1)
        return ChainResult(
            TranslateResult(text.upper(), "stub"), [], [], total_ms=1)


class _PartialChain:
    def __init__(self, *, fail_texts=(), errors=("provider down",)):
        self.fail_texts = set(fail_texts)
        self.errors = list(errors)
        self.calls: list[str] = []

    def translate(self, text, src="English", dst="Turkish", context=None):
        self.calls.append(text)
        if text in self.fail_texts:
            return ChainResult(None, list(self.errors), [], total_ms=1)
        return ChainResult(
            TranslateResult(text.upper(), "stub"), [], [], total_ms=1)


def _partial_pipeline(chain):
    cfg = AppConfig(
        src_lang="English", dst_lang="Turkish",
        auto_detect_lang=False, ocr_text_diff=3,
    )
    profile = Profile(name="partial", region=Region(0, 0, 80, 40))
    return TranslationPipeline(cfg, profile, ocr=_TextOcr(), chain=chain)


def test_pipeline_partial_failure_does_not_commit_dedup_and_retries():
    chain = _FlakyChain(fail_text="Beta")
    pipe = _partial_pipeline(chain)

    first = pipe.run_all([b"Alpha", b"Beta"])
    assert first.error == ""
    assert first.partial_errors == ["Region 2: provider down"]
    assert first.dst.split("\n") == ["ALPHA", "Beta"]
    assert pipe._last is None

    second = pipe.run_all([b"Alpha", b"Beta"])
    assert second.skipped is False
    assert second.partial_errors == []
    assert second.error == ""
    assert second.dst == "ALPHA\nBETA"
    assert chain.calls == ["Alpha", "Beta", "Alpha", "Beta"]
    assert pipe._last is not None

    # All-success commits dedup again.
    third = pipe.run_all([b"Alpha", b"Beta"])
    assert third.skipped is True
    assert chain.calls == ["Alpha", "Beta", "Alpha", "Beta"]


def test_pipeline_all_success_partial_errors_empty_unchanged():
    chain = _PartialChain()
    pipe = _partial_pipeline(chain)
    result = pipe.run_all([b"Alpha", b"Beta"])
    assert result.error == ""
    assert result.partial_errors == []
    assert result.src == "Alpha\nBeta"
    assert result.dst == "ALPHA\nBETA"
    assert result.provider == "stub"


def test_pipeline_partial_error_region_number_preserves_ocr_empty_index():
    chain = _PartialChain(fail_texts={"Beta"})
    pipe = _partial_pipeline(chain)
    result = pipe.run_all([b"", b"Beta", b"Gamma"])

    assert result.error == ""
    assert len(result.partial_errors) == 1
    assert "Region 2" in result.partial_errors[0]
    assert "Region 1" not in result.partial_errors[0]
    assert result.src == "Beta\nGamma"
    assert result.dst.split("\n") == ["Beta", "GAMMA"]
    assert chain.calls == ["Beta", "Gamma"]


def test_controller_partial_failure_surfaces_error_toast_and_telemetry(
        controller):
    controller.ocrOnce()
    toasts = []
    controller.toastRequested.connect(toasts.append)

    controller._on_result(
        controller._request_id,
        PipelineResult(
            src="Alpha\nBeta", dst="ALPHA\nBeta", provider="google",
            timings={"total": 42}, confidence=0.9,
            partial_errors=["Region 2: provider down"],
        ),
    )

    assert controller.busy is False
    assert controller.lastSrc == "Alpha\nBeta"
    assert controller.lastDst == "ALPHA\nBeta"
    assert "Region 2" in controller.errorText
    assert "provider down" in controller.errorText
    assert controller.lastPartialErrors == ["Region 2: provider down"]
    assert toasts and "Region 2" in toasts[-1] and "provider down" in toasts[-1]
    assert controller.historyModel.count == 1
    # Valid read retained, failure counted in telemetry.
    assert controller.stats.reads == 1
    assert controller.stats.errors == 1

    # A later all-success result clears the partial error and toast state.
    controller.ocrOnce()
    controller._on_result(
        controller._request_id,
        PipelineResult(
            src="Gamma", dst="GAMMA", provider="google",
            timings={"total": 12}, confidence=0.95,
        ),
    )
    assert controller.errorText == ""
    assert controller.lastPartialErrors == []
    assert controller.stats.reads == 2
    assert controller.stats.errors == 1
    assert controller.historyModel.count == 2
    assert len(toasts) == 1


def test_engine_result_event_includes_additive_partial_errors(qapp):
    ctrl = StubController()
    eng = _engine(ctrl)
    assert eng.handle_line(_req("ocr_once", id="partial-1"))[0]["type"] == "ack"

    ctrl.lastSrc = "Alpha\nBeta"
    ctrl.lastDst = "ALPHA\nBeta"
    ctrl.lastProvider = "google"
    ctrl.lastPartialErrors = ["Region 2: provider down"]
    ctrl.translationReady.emit()

    results = _events(eng, "result")
    assert len(results) == 1
    assert results[0]["id"] == "partial-1"
    assert results[0]["ok"] is True
    assert results[0]["partial_errors"] == ["Region 2: provider down"]
    assert eng._pending == {}


def test_worker_period_retries_identical_frame_after_partial_failure(qapp):
    import io

    from PIL import Image

    from crescent.pipeline import CaptureResult
    from crescent.ui.worker import PipelineWorker

    buf = io.BytesIO()
    Image.new("L", (20, 12), 120).save(buf, format="PNG")
    png = buf.getvalue()

    class Capture:
        def grab_all(self, profile, frame=None):
            return [
                CaptureResult(png, "stub", 20, 12, 0),
                CaptureResult(png, "stub", 20, 12, 0),
            ]

    class Pipeline:
        def __init__(self):
            self.runs = 0

        def run_all(self, images, context=None, **kwargs):
            self.runs += 1
            if self.runs == 1:
                return PipelineResult(
                    src="Alpha\nBeta", dst="ALPHA\nBeta", provider="stub",
                    partial_errors=["Region 2: provider down"])
            return PipelineResult(src="Alpha\nBeta", dst="ALPHA\nBETA",
                                  provider="stub")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 20, 12))
    w.capture = Capture()
    w.pipeline = Pipeline()
    w.gate = None  # periodic mode
    results = []
    w.resultReady.connect(lambda rid, res: results.append(res))

    w.process(1, None, [], False)
    assert len(results) == 1
    assert results[0].partial_errors == ["Region 2: provider down"]
    assert w._last_periodic_hash is None

    # Same frame must retry on the next tick, not be skipped as unchanged.
    w.process(2, None, [], False)
    assert len(results) == 2
    assert w.pipeline.runs == 2
    assert results[1].dst == "ALPHA\nBETA"
