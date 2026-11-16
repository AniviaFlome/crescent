"""Capture state machine: launch-paused, On/Off pause, clear-context view."""
import json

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


def test_clear_context_clears_recent_but_keeps_full_history(controller, tmp_path):
    toasts = []
    controller.toastRequested.connect(toasts.append)
    controller.history_model.add("src1", "dst1", "google", "rapid")
    controller.history_model.add("src2", "dst2", "google", "rapid")
    controller.history.save()
    stored = controller.history.path().read_bytes()
    assert controller.recentHistory.count == 2
    controller._context = ["src1", "src2"]
    controller.clearContext()
    assert controller.contextCount == 0
    assert controller.recentHistory.count == 0
    assert controller.historyModel.count == controller.historyFilter.count == 2
    assert len(controller.history.entries) == 2
    assert controller.history.path().read_bytes() == stored
    assert any("2 lines" in t for t in toasts)

    controller.history_model.add("src3", "dst3", "google", "rapid")
    assert controller.recentHistory.count == 1
    assert controller.recentHistory.entryAt(0)["src"] == "src3"
    assert controller.historyModel.count == controller.historyFilter.count == 3
    exported = tmp_path / "history.json"
    controller._write_history(str(exported), "json")
    assert [entry["src"] for entry in json.loads(exported.read_text())] == ["src1", "src2", "src3"]


def test_loaded_history_is_excluded_from_recent_at_launch(qapp, tmp_path, monkeypatch):
    import time

    from crescent.history import History, HistoryEntry
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    saved = History()
    saved.entries = [HistoryEntry("past", "old", "google", t=time.time() - 100),
                     HistoryEntry("future clock", "old", "deepl", t=time.time() + 100)]
    saved.save()
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        assert ctrl.historyModel.count == ctrl.historyFilter.count == 2
        assert ctrl.recentHistory.sourceModel() is ctrl.historyModel
        assert ctrl.recentHistory.sessionOnly
        assert ctrl.recentHistory.count == 0
        ctrl.history_model.add("current", "new", "google")
        assert ctrl.recentHistory.count == 1
        assert ctrl.recentHistory.entryAt(0)["src"] == "current"
        # Full-history filtering is independent of the Live list.
        ctrl.historyFilter.setSearchText("past")
        assert ctrl.historyFilter.count == 1
        assert ctrl.recentHistory.count == 1
    finally:
        ctrl.shutdown()


def test_recent_count_notifies_on_add_reset_and_full_clear(controller):
    recent = controller.recentHistory
    counts = []
    recent.changed.connect(lambda: counts.append(recent.count))
    controller.history_model.add("one", "ONE", "google")
    assert counts[-1] == 1
    controller.clearContext()
    assert counts[-1] == 0
    controller.history_model.add("two", "TWO", "google")
    assert counts[-1] == 1
    controller.clearHistory()
    assert counts[-1] == 0
    assert controller.historyModel.count == 0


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
