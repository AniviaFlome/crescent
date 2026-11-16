"""Capture state machine: launch-paused, On/Off pause, clear-context view."""
import pytest

from crescent.pipeline import PipelineResult


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


def test_pause_hides_overlay_and_drops_inflight(controller):
    from crescent.ui.controller import AppController  # noqa: F401

    hidden = []
    controller.overlay = type("Ov", (), {"hide": lambda self: hidden.append(True),
                                         "show_text": lambda self, *a: None})()
    controller.resume()
    assert controller.running is True
    controller.ocrOnce()
    in_flight = controller._request_id
    controller.pause()
    assert controller.running is False
    assert hidden == [True]
    assert controller.busy is False
    # The in-flight result arrives late: dropped, overlay stays hidden.
    controller._on_result(
        in_flight, PipelineResult(src="a", dst="b", provider="google"))
    assert controller.lastSrc == ""
    assert controller.historyModel.count == 0


def test_clear_context_clears_view_but_keeps_file(controller, tmp_path):
    toasts = []
    controller.toastRequested.connect(toasts.append)
    controller.history_model.add("src1", "dst1", "google", "rapid")
    controller.history_model.add("src2", "dst2", "google", "rapid")
    controller.history.save()
    controller._context = ["src1", "src2"]
    controller.clearContext()
    assert controller.contextCount == 0
    assert controller.historyModel.count == 0
    # Stored entries survive for the History page / export.
    assert len(controller.history.entries) == 2
    assert any("2 lines" in t for t in toasts)


def test_clear_context_empty_toast(controller):
    toasts = []
    controller.toastRequested.connect(toasts.append)
    controller.clearContext()
    assert any("already empty" in t for t in toasts)


def test_reset_translation_state_slot(qapp):
    from crescent.ui.worker import PipelineWorker

    w = PipelineWorker()

    class Pipe:
        _last = ("a", "b", "c")

    w.pipeline = Pipe()
    w.resetTranslationState()
    assert w.pipeline._last is None


def test_history_clear_view_keeps_store(qapp):
    from crescent.history import History
    from crescent.ui.models import HistoryModel

    h = History(limit=10)
    m = HistoryModel(h)
    m.add("a", "b", "google", "rapid")
    assert m.count == 1
    m.clearView()
    assert m.count == 0
    assert len(h.entries) == 1
    m.add("c", "d", "google", "rapid")
    assert m.count == 1
    assert len(h.entries) == 2
