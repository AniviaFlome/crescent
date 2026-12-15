"""Learning UI state: dictionary panel, Anki controls, overlay quick controls."""
import time

import pytest


def _wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert predicate()


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import crescent.pipeline as pipeline_mod
    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


def test_dictionary_panel_source_lookup_guards_and_tokenizer(controller):
    from crescent.config import AppConfig

    requests: list[tuple] = []
    controller.dictLookupRequested.disconnect()
    controller.dictLookupRequested.connect(
        lambda rid, word: requests.append((rid, word)))
    toasts: list[str] = []
    controller.toastRequested.connect(toasts.append)

    assert controller.dictPanelVisible is False
    controller.openDictionaryPanel()
    assert controller.dictPanelVisible is True
    controller.toggleDictionaryPanel()
    assert controller.dictPanelVisible is False
    controller.openDictionaryPanel()
    assert controller.dictPanelVisible is True

    # Source and tokenizer apply immediately (no save step) and configure the
    # worker.
    controller.setDictSource("offline")
    assert controller.dictSource == "offline"
    assert controller.cfg.dict_source == "offline"
    assert controller.settings.values["dict_source"] == "offline"
    assert AppConfig.load().dict_source == "offline"
    _wait_until(lambda: getattr(controller._worker.cfg, "dict_source", "")
                == "offline")
    controller.setDictTokenizerEnabled(False)
    assert controller.dictTokenizerEnabled is False
    assert controller.cfg.dict_tokenizer is False
    assert controller.settings.values["dict_tokenizer"] is False
    assert AppConfig.load().dict_tokenizer is False
    _wait_until(lambda: getattr(controller._worker.cfg, "dict_tokenizer", True)
                is False)
    controller.setDictTokenizerEnabled(True)
    assert controller.dictTokenizerEnabled is True

    controller.lookupWord("日本")
    assert len(requests) == 1
    req_id, word = requests[-1]
    assert word == "日本"
    assert controller.dictQuery == "日本"
    assert controller.dictLookupBusy is True
    assert controller.dictPanelVisible is True
    assert controller.dictLookupError == ""

    # Duplicate in-flight lookup of the same word is guarded.
    controller.lookupWord("日本")
    assert len(requests) == 1
    assert any("already in progress" in t for t in toasts)

    # A different word supersedes the old request; stale results are dropped.
    controller.lookupWord("語")
    assert len(requests) == 2
    new_id, _ = requests[-1]
    assert new_id > req_id
    controller._on_dict_result(
        req_id, "日本", [{"word": "stale"}], "")
    assert controller.dictLookupBusy is True
    assert controller.dictResults == []

    rows = [{
        "word": "語", "reading": "ご", "meanings": ["word", "language"],
        "parts": ["n"], "source": "jmdict", "furigana": "語(ご)",
        "tokens": [{"surface": "語", "reading": "ご"}],
    }]
    controller._on_dict_result(new_id, "語", rows, "")
    assert controller.dictLookupBusy is False
    assert controller.dictResults == rows
    assert controller.dictLookupError == ""

    # Errors are visible via dictLookupError and clearable.
    controller.lookupWord("bad")
    err_id = requests[-1][0]
    controller._on_dict_result(err_id, "bad", [], "network down")
    assert controller.dictLookupError == "Dictionary failed: network down"
    assert controller.dictResults == []
    controller.clearDictError()
    assert controller.dictLookupError == ""

    # Clearing results invalidates in-flight requests.
    controller.lookupWord("late")
    late_id = requests[-1][0]
    controller.clearDictResults()
    assert controller.dictResults == [] and controller.dictQuery == ""
    assert controller.dictLookupBusy is False
    controller._on_dict_result(
        late_id, "late", [{"word": "late"}], "")
    assert controller.dictResults == []

    controller.closeDictionaryPanel()
    assert controller.dictPanelVisible is False


def test_anki_send_test_controls_busy_status_and_errors(controller):
    sends: list[tuple] = []
    tests: list[tuple] = []
    controller.ankiSendRequested.disconnect()
    controller.ankiSendRequested.connect(
        lambda rid, payload: sends.append((rid, payload)))
    controller.ankiTestRequested.disconnect()
    controller.ankiTestRequested.connect(
        lambda rid, payload: tests.append((rid, payload)))
    toasts: list[str] = []
    controller.toastRequested.connect(toasts.append)

    controller.sendLineToAnki("", "translation")
    assert sends == []
    assert controller.ankiSendBusy is False
    assert controller.ankiSendStatus == "Nothing to send yet"
    assert toasts[-1] == "Nothing to send yet"

    controller.sendLineToAnki("line", "translation")
    assert len(sends) == 1
    first_id, payload = sends[-1]
    assert payload["front"] == "line" and payload["back"] == "translation"
    assert controller.ankiSendBusy is True
    assert controller.ankiSendOk is False
    assert "Sending" in controller.ankiSendStatus

    # A newer send supersedes the old one (existing contract); stale results
    # never clear the in-flight state or overwrite status.
    controller.sendLineToAnki("line", "updated")
    new_id, payload2 = sends[-1]
    assert new_id > first_id
    assert payload2["back"] == "updated"
    controller._on_anki_result(first_id, True, "old success")
    assert controller.ankiSendBusy is True
    assert "old success" not in controller.ankiSendStatus

    controller._on_anki_result(
        new_id, False, "AnkiConnect error: duplicate — set Allow")
    assert controller.ankiSendBusy is False
    assert controller.ankiSendOk is False
    assert "duplicate" in controller.ankiSendStatus
    assert toasts[-1] == "AnkiConnect error: duplicate — set Allow"

    controller.sendLineToAnki("line", "translation")
    ok_id = sends[-1][0]
    controller._on_anki_result(ok_id, True, "Sent to Anki")
    assert controller.ankiSendBusy is False
    assert controller.ankiSendOk is True
    assert controller.ankiSendStatus == "Sent to Anki"

    # Test connection states and errors follow the same stale/status rules.
    controller.testAnkiConnection()
    assert len(tests) == 1
    test_id = tests[-1][0]
    assert controller.ankiTestBusy is True
    assert "Testing" in controller.ankiTestStatus
    controller._on_anki_test_result(test_id - 1, True, "stale ok")
    assert controller.ankiTestBusy is True
    controller._on_anki_test_result(
        test_id, False, "Anki test failed: connection refused")
    assert controller.ankiTestBusy is False
    assert controller.ankiTestOk is False
    assert "connection refused" in controller.ankiTestStatus

    controller.testAnki()
    busy_id = tests[-1][0]
    controller.pause()
    assert controller.ankiTestBusy is False
    assert controller.ankiTestStatus == ""
    controller.sendLineToAnki("line", "translation")
    pending_send = sends[-1][0]
    controller.pause()
    assert controller.ankiSendBusy is False
    assert controller.ankiSendStatus == ""
    controller._on_anki_test_result(busy_id, True, "late ok")
    controller._on_anki_result(pending_send, True, "late send")
    assert "late" not in controller.ankiTestStatus
    assert "late send" not in controller.ankiSendStatus


def test_overlay_quick_controls_update_persist_and_keep_payload(
        controller, monkeypatch):
    from crescent.config import AppConfig, Profile
    from crescent.ui.overlay_layer import LayerOverlay

    ov = LayerOverlay()
    sent: list[dict] = []
    monkeypatch.setattr(ov, "_send", sent.append)
    controller.overlay = ov
    ov.show_text("src", "dst", "google")
    assert sent
    pinned_keys = (
        "src", "dst", "provider", "opacity", "font_pt", "hide", "mode",
        "anchor", "offset_x", "offset_y", "max_width_pct", "max_lines",
        "plate_opacity", "text_opacity", "click_through", "show_edges",
        "monitor", "fade_ms", "region",
    )

    assert controller.overlayQuickControlsVisible is False
    controller.openOverlayQuickControls()
    assert controller.overlayQuickControlsVisible is True
    controller.closeOverlayQuickControls()
    assert controller.overlayQuickControlsVisible is False

    # Font adjustment applies immediately, persists, keeps the settings draft
    # clean and emits an additive overlay payload.
    controller.cfg.overlay_font_pt = 14
    controller.settings.refresh()
    controller.stateChanged.emit()
    assert controller.adjustOverlayFont(2) == 16
    assert controller.overlayFontPt == 16
    assert controller.cfg.overlay_font_pt == 16
    assert controller.settings.values["overlay_font_pt"] == 16
    assert controller.settings.dirty is False
    assert AppConfig.load().overlay_font_pt == 16
    assert sent[-1]["font_pt"] == 16
    for key in pinned_keys:
        assert key in sent[-1], key
    assert controller.adjustOverlayFont(-100) == 8
    assert controller.adjustOverlayFont(100) == 64

    # Position preset persists immediately without flushing unrelated drafts.
    controller.settings.setValue("dst_lang", "French")
    assert controller.settings.dirty is True
    assert controller.setOverlayAnchor("below")
    assert controller.cfg.overlay_anchor == "below"
    assert controller.overlayAnchor == "below"
    assert controller.settings.values["overlay_anchor"] == "below"
    assert controller.settings.values["dst_lang"] == "French"
    assert controller.cfg.dst_lang == ""
    assert controller.settings.dirty is True
    assert AppConfig.load().overlay_anchor == "below"
    assert sent[-1]["anchor"] == "below"
    for key in pinned_keys:
        assert key in sent[-1], key

    # Nudging from a centered anchor switches to manual at the same visual
    # position, then keeps accumulating offsets.
    assert controller.nudgeOverlay(16, -8)
    assert controller.cfg.overlay_anchor == "manual"
    ox = controller.cfg.overlay_offset_x
    oy = controller.cfg.overlay_offset_y
    assert sent[-1]["anchor"] == "manual"
    assert sent[-1]["offset_x"] == ox and sent[-1]["offset_y"] == oy
    assert controller.nudgeOverlay(4, 4)
    assert controller.cfg.overlay_offset_x == ox + 4
    assert controller.cfg.overlay_offset_y == oy + 4
    assert AppConfig.load().overlay_offset_x == ox + 4
    assert AppConfig.load().overlay_offset_y == oy + 4

    # Unknown anchors are rejected with a visible error toast.
    toasts: list[str] = []
    controller.toastRequested.connect(toasts.append)
    assert controller.setOverlayAnchor("sideways") is False
    assert toasts[-1] == "Unknown overlay position"

    # Profile font override is edited in place instead of global config.
    controller.cfg.overlay_font_pt = 16
    controller.profile.overlay_font_pt = 22
    controller.profile.save()
    assert controller.setOverlayFontPt(20) == 20
    assert controller.profile.overlay_font_pt == 20
    assert Profile.load(controller.profile.name).overlay_font_pt == 20
    assert controller.cfg.overlay_font_pt == 16

    # Profile position overrides route quick controls to the active profile.
    controller.profile.overlay_anchor = "above"
    controller.profile.overlay_offset_x = 10
    controller.profile.overlay_offset_y = 20
    controller.profile.save()
    assert controller.setOverlayAnchor("top")
    assert controller.profile.overlay_anchor == "top"
    assert controller.profileEditor.values["overlay_anchor"] == "top"
    assert Profile.load(controller.profile.name).overlay_anchor == "top"
    assert controller.cfg.overlay_anchor == "manual"

    controller.openOverlayQuickControls()
    controller.setCurrentPage(1)
    assert controller.overlayQuickControlsVisible is False
