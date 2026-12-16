"""AppController: state machine, stale-result handling, profiles, settings."""
import pytest

from crescent.pipeline import PipelineResult


def _wait_qt(predicate, timeout_ms: int = 2000) -> bool:
    """Poll Qt events for deferred singleShot(0) dispatches under load."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    waited = 0
    while waited < timeout_ms:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        QTest.qWait(10)
        waited += 10
    return bool(predicate())


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    # No real capture in tests: the worker thread must not run the pipeline.
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


def test_settings_are_drafts_until_save(controller):
    from crescent.config import AppConfig

    controller.settings.setValue("dst_lang", "French")
    controller.setTheme("latte")
    controller.setAccent("teal")
    controller.addProvider("deepl")
    controller.setNetworkEnabled(True)
    assert controller.settings.dirty
    assert controller.settings.values["dst_lang"] == "French"
    assert controller.cfg.dst_lang == ""
    assert controller.cfg.translators == ["google"]
    assert controller.cfg.network_enabled is False
    assert controller.colors.flavor == "latte"  # preview only
    assert controller._api is None

    # These actions persist metadata, not the unfinished settings form.
    controller.createProfile("game")
    controller.skipOnboarding()
    saved = AppConfig.load()
    assert saved.dst_lang == ""
    assert saved.theme == "graphite"
    assert saved.translators == ["google"]
    assert saved.network_enabled is False
    assert saved.active_profile == "game"
    assert controller.settings.values["active_profile"] == "game"
    assert controller.settings.values["dst_lang"] == "French"


def test_shutdown_does_not_save_unfinished_settings(controller):
    from crescent.config import AppConfig

    controller.settings.setValue("dst_lang", "French")
    controller.shutdown()
    assert AppConfig.load().dst_lang == ""


def test_save_settings_preserves_active_profile_metadata(controller):
    from crescent.config import AppConfig

    controller.settings.setValue("dst_lang", "French")
    controller.createProfile("game")
    controller.settings.setValue("active_profile", "default")
    controller.saveSettings()
    saved = AppConfig.load()
    assert saved.active_profile == controller.profile.name == "game"
    assert saved.dst_lang == "French"
    assert not controller.settings.dirty


def test_provider_edits_mark_settings_dirty_without_reconfiguring(controller):
    configured = []
    controller.configureRequested.connect(lambda *args: configured.append(args))
    controller.addProvider("deepl")
    assert controller.settings.dirty
    assert controller.settings.values["translators"] == ["google", "deepl"]
    assert controller.cfg.translators == ["google"]
    assert configured == []
    controller.revertSettings()
    assert controller.providerNames == ["google"]
    assert not controller.settings.dirty


def test_revert_refreshes_provider_bindings_and_runtime(controller):
    controller.settings.setValue("ocr_auto_mode", "period")
    controller.settings.setValue("interval_ms", 1200)
    controller.saveSettings()
    controller.settings.setValue("interval_ms", 2000)
    controller.addProvider("deepl")
    notifications = []
    controller.providersChanged.connect(lambda: notifications.append(True))
    controller._context = ["old language"]
    controller._timer.setInterval(10)
    controller.revertSettings()
    assert controller._timer.interval() == 1200
    assert controller.contextCount == 0
    assert notifications
    assert controller.providerNames == ["google"]


def test_save_profile_applies_interval_and_inheritance(controller):
    controller.cfg.ocr_auto_mode = "period"
    controller.cfg.interval_ms = 900
    controller.profileEditor.setValue("interval_ms", 1700)
    controller.saveProfile()
    assert controller._timer.interval() == 1700
    controller.profileEditor.setValue("interval_ms", 0)
    controller.saveProfile()
    assert controller._timer.interval() == 900


@pytest.mark.parametrize("action", ["settings", "revert", "profile", "switch", "region"])
def test_configuration_changes_drop_inflight_results(controller, monkeypatch, action):
    import crescent.ui.selector as selector_module

    if action == "switch":
        from crescent.config import Profile
        Profile(name="other").save()
    controller.ocrOnce()
    stale_id = controller._request_id
    controller.ocrOnce()  # pending once also belongs to the old configuration
    if action == "settings":
        controller.saveSettings()
    elif action == "revert":
        controller.revertSettings()
    elif action == "profile":
        controller.saveProfile()
    elif action == "switch":
        controller.switchProfile("other")
    else:
        monkeypatch.setattr(selector_module.RegionDialog, "pick",
                            lambda self: (10, 20, 300, 200))
        controller.pickRegion()
    assert not controller._pending_once
    controller._on_result(stale_id, PipelineResult(src="old", dst="stale", provider="google"))
    controller._on_failed(stale_id, "old failure")
    controller._on_skipped(stale_id)
    assert controller.lastSrc == ""
    assert controller.errorText == ""
    assert controller.historyModel.count == 0
    assert controller.contextCount == 0
    # Region pick while paused stores without dispatching (no translate when off).
    assert controller.busy is False


def test_configuration_changes_drop_inflight_comparison(controller):
    controller.compareRequested.disconnect()
    toasts = []
    controller.toastRequested.connect(toasts.append)
    controller._last_src = "test"
    # Unset target language refuses before entering busy state.
    controller.compareAllProviders()
    assert not controller.busy
    assert any("target language" in t.lower() for t in toasts)

    controller.cfg.dst_lang = "English"
    controller.compareAllProviders()
    stale_id = controller._compare_id
    controller.saveSettings()
    controller.ocrOnce()
    controller._on_compare(stale_id, [{"provider": "old", "text": "stale"}])
    assert controller.busy
    assert controller.allTranslations == []


def test_long_profile_name_can_be_duplicated_repeatedly(controller):
    name = "x" * 64
    controller.createProfile(name)
    controller.duplicateProfile(name)
    controller.duplicateProfile(name)
    assert name in controller.profiles.names
    assert name[:59] + "-copy" in controller.profiles.names
    assert name[:57] + "-copy-2" in controller.profiles.names
    assert all(len(n) <= 64 for n in controller.profiles.names)


@pytest.mark.parametrize("name", ["../outside", "missing", "", "/tmp/outside"])
def test_profile_operations_reject_invalid_or_unknown_sources(controller, name):
    before = list(controller.profiles.names)
    controller.switchProfile(name)
    controller.duplicateProfile(name)
    controller.renameProfile(name, "renamed")
    controller.deleteProfile(name)
    assert controller.activeProfile == "default"
    assert controller.profiles.names == before


def test_profile_editor_cannot_bypass_rename_checks(controller):
    controller.profileEditor.setValue("name", "../outside")
    controller.saveProfile()
    assert controller.profile.name == controller.cfg.active_profile == "default"
    assert controller.profileEditor.values["name"] == "default"


def test_rename_active_profile_keeps_settings_and_worker_in_sync(controller):
    controller.createProfile("game")
    configured = []
    controller.configureRequested.connect(lambda cfg, profile: configured.append(profile))
    controller.renameProfile("game", "renamed")
    assert controller.settings.values["active_profile"] == "renamed"
    assert configured[-1]["name"] == "renamed"


def test_history_limit_applies_to_existing_rows_on_save(controller):
    from crescent.history import History

    for i in range(25):
        controller.history_model.add(f"line {i}", "translated", "google")
    controller.settings.setValue("history_limit", 20)
    controller.saveSettings()
    assert controller.historyModel.count == len(controller.history.entries) == 20
    assert controller.history_model.entryAt(0).src == "line 5"
    controller.history_model.save()
    stored = History(limit=20)
    stored.load()
    assert [e.src for e in stored.entries] == [e.src for e in controller.history.entries]


def test_srt_export_uses_relative_timestamps(controller, tmp_path):
    from crescent.history import HistoryEntry

    controller.history.entries = [
        HistoryEntry("one", "ONE", "google", t=1_700_000_000.0),
        HistoryEntry("two", "TWO", "google", t=1_700_000_004.25),
    ]
    path = tmp_path / "history.srt"
    controller._write_history(str(path), "srt")
    exported = path.read_text()
    assert "00:00:00,000 --> 00:00:02,000" in exported
    assert "00:00:04,250 --> 00:00:06,250" in exported


def test_api_toggle_waits_for_save_and_restarts_on_port_change(controller, monkeypatch):
    import crescent.network.server as server_module

    servers = []

    class FakeServer:
        def __init__(self, port, chain_factory):
            self.port = port
            self.running = False
            servers.append(self)

        def start(self):
            self.running = True
            return True

        def stop(self):
            self.running = False

    monkeypatch.setattr(server_module, "ApiServer", FakeServer)
    controller.setNetworkEnabled(True)
    assert servers == []
    controller.saveSettings()
    assert len(servers) == 1 and servers[0].running
    controller.settings.setValue("network_port", 45728)
    controller.saveSettings()
    assert len(servers) == 2
    assert not servers[0].running
    assert servers[1].running and servers[1].port == 45728
    controller.setNetworkEnabled(False)
    controller.revertSettings()
    assert servers[1].running
    assert controller.settings.values["network_enabled"] is True
    controller.setNetworkEnabled(False)
    controller.saveSettings()
    assert not servers[1].running
    assert controller._api is None


def test_setting_same_value_and_restoring_value_clear_dirty(controller):
    controller.settings.setValue("dst_lang", "")
    assert not controller.settings.dirty
    controller.settings.setValue("dst_lang", "French")
    assert controller.settings.dirty
    controller.settings.setValue("dst_lang", "")
    assert not controller.settings.dirty


def test_failed_settings_save_keeps_applied_config_and_dirty_draft(controller, monkeypatch):
    from crescent.config import AppConfig

    controller.settings.setValue("dst_lang", "French")

    def fail_save(self):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(AppConfig, "save", fail_save)
        with pytest.raises(OSError, match="disk full"):
            controller.saveSettings()
    assert controller.cfg.dst_lang == ""
    assert controller.settings.values["dst_lang"] == "French"
    assert controller.settings.dirty


def test_provider_test_uses_draft_settings(controller):
    controller.providerCheckRequested.disconnect()
    requested, messages = [], []
    controller.providerCheckRequested.connect(lambda *a: requested.append(a))
    controller.toastRequested.connect(messages.append)
    controller.settings.setValue("deepl_api_key", "new-key")
    controller.settings.setValue("ollama_host", "http://draft.test:11434")
    controller.settings.setValue("ollama_model", "translategemma:4b")
    controller.testProvider("ollama")
    assert requested
    name, host, model, key = requested[-1]
    assert name == "ollama"
    assert host == "http://draft.test:11434"
    assert model == "translategemma:4b"
    assert key == "new-key"
    assert messages == []          # no "save settings first" refusal
    assert controller.settings.dirty  # testing never saves for you


def test_model_refresh_uses_draft_ollama_host(controller):
    controller.ollamaModelsRequested.disconnect()
    requested = []
    controller.ollamaModelsRequested.connect(requested.append)
    controller.settings.setValue("ollama_host", "http://example.test:11434")
    controller.refreshOllamaModels()
    assert requested == ["http://example.test:11434"]
    assert controller.cfg.ollama_host == "http://127.0.0.1:11434"


def test_cannot_save_all_disabled_providers_as_google_fallback(controller):
    from crescent.config import AppConfig

    requested = []
    messages = []
    controller.configureRequested.connect(lambda *args: requested.append(args))
    controller.toastRequested.connect(messages.append)
    controller.setProviderEnabled(0, False)
    controller.saveSettings()
    assert controller.settings.dirty
    assert controller.providers.enabledNames == []
    assert controller.cfg.translators == AppConfig.load().translators == ["google"]
    assert requested == []
    assert "Enable at least one" in messages[-1]


def test_initial_state(controller):
    assert controller.running is False
    assert controller.busy is False
    assert controller.stage == "idle"
    assert controller.activeProfile == "default"
    assert controller.currentPage == 0
    assert controller.settingsPage == 0
    assert controller.historyModel.count == 0
    assert controller.providerNames == ["google"]


def test_resume_and_pause(controller):
    controller.cfg.ocr_auto_mode = "period"  # timer-driven mode
    controller.resume()
    assert controller.running is True
    assert controller._timer.isActive()
    controller.pause()
    assert controller.running is False
    assert not controller._timer.isActive()
    controller.togglePause()
    assert controller.running is True


def test_dispatch_marks_busy_and_bumps_request_id(controller):
    start = controller._request_id
    controller.ocrOnce()
    assert controller._request_id == start + 1
    assert controller.busy is True
    assert controller.stage == "capture"


def test_stale_result_is_dropped(controller):
    controller.ocrOnce()
    stale_id = controller._request_id
    controller._request_id += 1  # a newer request superseded it
    controller._on_result(stale_id, PipelineResult(src="a", dst="b", provider="google"))
    assert controller.lastSrc == ""
    assert controller.historyModel.count == 0


def test_result_updates_state_and_history(controller):
    controller.ocrOnce()
    result = PipelineResult(
        src="異議あり!", dst="Objection!", provider="google", ocr_engine="rapid",
        confidence=0.91, boxes=[(1, 2, 3, 4)], capture_backend="portal",
        timings={"total": 42}, capture_width=640, capture_height=120,
    )
    controller._on_result(controller._request_id, result)

    assert controller.busy is False
    assert controller.stage == "idle"
    assert controller.lastSrc == "異議あり!"
    assert controller.lastDst == "Objection!"
    assert controller.lastProvider == "google"
    assert controller.lastConfidence == pytest.approx(0.91)
    assert controller.lastLatencyMs == 42
    assert controller.captureBackend == "portal"
    assert controller.ocrEngine == "rapid"
    assert controller.ocrBoxes[0]["w"] == 3
    assert controller.historyModel.count == 1
    assert controller.contextCount == 1


def test_context_is_capped(controller):
    controller.cfg.context_lines = 2
    for i in range(4):
        controller.ocrOnce()
        controller._on_result(controller._request_id, PipelineResult(
            src=f"line {i}", dst=f"translated {i}", provider="google"))
    assert controller.contextCount == 2


def test_failure_sets_error(controller):
    controller.ocrOnce()
    controller._on_failed(controller._request_id, "google: timeout")
    assert controller.busy is False
    assert "timeout" in controller.errorText
    controller.clearError()
    assert controller.errorText == ""


def test_switch_profile(controller, tmp_path):
    controller.createProfile("alpha")
    assert controller.activeProfile == "alpha"
    assert controller.profileEditor.values["name"] == "alpha"
    assert "alpha" in controller.profiles.names

    controller.switchProfile("default")
    assert controller.activeProfile == "default"
    assert (tmp_path / "crescent" / "profiles" / "alpha.json").exists()


def test_rename_and_delete_profile(controller, tmp_path):
    controller.createProfile("beta")
    controller.renameProfile("beta", "gamma")
    assert controller.activeProfile == "gamma"
    assert (tmp_path / "crescent" / "profiles" / "gamma.json").exists()

    controller.deleteProfile("gamma")
    assert controller.activeProfile == "default"
    assert not (tmp_path / "crescent" / "profiles" / "gamma.json").exists()


def test_profile_editor_updates_region(controller):
    orig_w = controller.profile.region.w
    controller.profileEditor.setValue("region_w", 512)
    controller.profileEditor.setValue("region_h", 0)  # clamped to 1
    # Draft isolation: live profile stays untouched until saveProfile().
    assert controller.profile.region.w == orig_w
    assert controller.profileEditor.values["region_w"] == 512
    assert controller.profileEditor.values["region_h"] == 1
    assert controller.profileEditor.regionText == "0, 0 · 512×1"
    controller.saveProfile()
    assert controller.profile.region.w == 512
    assert controller.profile.region.h == 1

    # Discard reverts unsaved edits without touching live profile.
    controller.profileEditor.setValue("region_w", 777)
    assert controller.profileEditor.dirty is True
    controller.discardProfile()
    assert controller.profileEditor.dirty is False
    assert controller.profileEditor.values["region_w"] == 512
    assert controller.profile.region.w == 512


def test_save_settings_applies_theme_and_providers(controller, tmp_path):
    controller.settings.setValue("theme", "latte")
    controller.settings.setValue("accent", "teal")
    controller.addProvider("deepl")
    controller.saveSettings()

    assert controller.cfg.theme == "latte"
    assert controller.colors.flavor == "latte"
    assert controller.colors.accentName == "teal"
    assert controller.cfg.translators == ["google", "deepl"]
    assert (tmp_path / "crescent" / "config.json").exists()


def test_revert_settings_restores_saved_values(controller, tmp_path):
    controller.settings.setValue("theme", "latte")
    controller.settings.save()
    controller.settings.setValue("theme", "frappe")
    controller.revertSettings()
    assert controller.cfg.theme == "latte"
    assert controller.colors.flavor == "latte"


def test_onboarding_toggle(controller):
    # A fresh profile shows the guided setup wizard independent of region.
    controller._ocr_available = True
    controller.profile.region.w = 800
    controller.profile.region.h = 200
    assert controller.onboardingVisible is True
    assert controller.onboardingStep == 0

    controller.skipOnboarding()
    assert controller.onboardingVisible is False
    controller.resetOnboarding()
    assert controller.onboardingVisible is True
    assert controller.onboardingStep == 0


def test_page_navigation(controller):
    controller.setCurrentPage(3)
    assert controller.currentPage == 3
    controller.setSettingsPage(5)
    assert controller.settingsPage == 5


def test_provider_status_updates_model(controller):
    controller._on_provider_status("google", False, "network down")
    index = controller.providers.index(0, 0)
    assert controller.providers.data(index, type(controller.providers).StatusRole) == "down"
    assert controller.providerNames == ["google"]


def test_diagnostics_report_mentions_platform(controller):
    report = controller.diagnosticsReport
    assert "Crescent" in report
    assert "Capabilities:" in report
    assert "Translators: google" in report


class _FakeOverlay:
    def __init__(self):
        self.hidden = 0
        self.shown: list[tuple] = []

    def show_text(self, src, dst, provider=""):
        self.shown.append((src, dst, provider))

    def show_error(self, src, message):
        self.shown.append((src, message, "err"))

    def hide(self):
        self.hidden += 1


def test_pause_hides_overlay(controller):
    controller.overlay = _FakeOverlay()
    controller.resume()
    controller._overlay_text("a", "b", "google")
    assert controller.overlayVisible is True
    controller.pause()
    assert controller.running is False
    # Off means off: pausing removes the overlay surface as well.
    assert controller.overlay.hidden == 1
    assert controller.overlayVisible is False


def test_toggle_overlay_roundtrip(controller):
    controller.overlay = _FakeOverlay()
    controller._overlay_text("a", "b", "google")
    controller.toggleOverlay()
    assert controller.overlay.hidden == 1
    assert controller.overlayVisible is False
    controller.toggleOverlay()
    assert controller.overlayVisible is True
    assert controller.overlay.shown[-1] == ("a", "b", "google")


def test_toggle_overlay_with_nothing_to_show(controller):
    controller.overlay = _FakeOverlay()
    assert controller.overlayVisible is False
    controller.toggleOverlay()  # no last text: stays hidden, no crash
    assert controller.overlayVisible is False
    assert controller.overlay.hidden == 0


def test_pick_region_triggers_capture(controller, monkeypatch):
    import crescent.ui.selector as selector_module
    monkeypatch.setattr(selector_module.RegionDialog, "pick",
                        lambda self: (10, 20, 300, 200))
    controller.resume()
    start = controller._request_id
    dispatched = []
    controller.processRequested.connect(lambda request_id, *args: dispatched.append(request_id))
    controller.pickRegion()
    assert controller.profile.region.as_tuple() == (10, 20, 300, 200)
    # Reconfiguration invalidates old jobs, then immediately dispatches capture.
    assert controller._request_id > start
    assert dispatched == [controller._request_id]
    assert controller.busy is True


def test_pick_region_while_paused_stores_without_translating(controller, monkeypatch):
    import crescent.ui.selector as selector_module
    monkeypatch.setattr(selector_module.RegionDialog, "pick",
                        lambda self: (10, 20, 300, 200))
    assert controller.running is False
    dispatched = []
    controller.processRequested.connect(lambda request_id, *args: dispatched.append(request_id))
    controller.pickRegion()
    assert controller.profile.region.as_tuple() == (10, 20, 300, 200)
    assert dispatched == []
    assert controller.busy is False
    assert controller.lastSrc == ""
    assert controller.overlayVisible is False


def test_portal_available_without_gst(monkeypatch):
    import sys

    import crescent.capture.portal as portal_module
    monkeypatch.setitem(sys.modules, "gi", None)
    assert portal_module.portal_available() is False


def test_portal_diagnose_reports_first_failure(monkeypatch):
    import sys

    import crescent.capture.portal as portal_module
    monkeypatch.setitem(sys.modules, "gi", None)
    info = portal_module.diagnose()
    assert info["gi"] is False
    assert info["gst_namespace"] is False
    assert "gi import failed" in info["error"]
    assert isinstance(info["typelibs"], list)


def test_portal_pipeline_has_no_videorate():
    # videorate aborts the process (SIGABRT) on PTS-less pipewiresrc
    # buffers; the appsink already keeps only the latest frame.
    from crescent.capture.portal import _pipeline_description
    desc = _pipeline_description(fd=42, node_id=7)
    assert "videorate" not in desc
    assert "pipewiresrc fd=42 path=7" in desc
    assert "format=BGRx" in desc
    assert "appsink name=sink" in desc
    assert "max-buffers=1 drop=true" in desc


def test_portal_pause_resume_without_pipeline():
    from crescent.capture.portal import PortalCapture
    cap = PortalCapture()
    cap.pause()  # no pipe yet: must not raise, must not need gi
    cap.resume()
    assert cap.stream is None


def test_controller_pause_resume_drives_portal(controller):
    calls = []

    class FakePortal:
        def pause(self):
            calls.append("pause")

        def resume(self):
            calls.append("resume")

    controller.portal = FakePortal()
    controller.resume()
    controller.pause()
    assert calls == ["resume", "pause"]


# -- OCR trigger mode drives the poll interval ----------------------------

def test_image_update_mode_uses_fast_tick_when_portal_pinned(controller):
    from types import SimpleNamespace

    controller.cfg.ocr_auto_mode = "image_update"
    controller.cfg.fast_tick_ms = 150
    controller.cfg.interval_ms = 600
    controller.profile.ocr_auto_mode = ""
    controller.profile.fast_tick_ms = 0

    # Unpinned desktop capture uses fast settle polling with a 250 ms floor.
    controller.portal = None
    assert controller._poll_interval() == 250

    controller.portal = SimpleNamespace(stream=object())
    assert controller.portalPinned is True
    assert controller._poll_interval() == 150

    # Periodic mode ignores the fast tick even with a pinned source.
    controller.cfg.ocr_auto_mode = "periodic"
    assert controller._poll_interval() == 600


def test_profile_override_wins_for_poll_interval(controller):
    from types import SimpleNamespace

    controller.cfg.ocr_auto_mode = "periodic"
    controller.cfg.fast_tick_ms = 200
    controller.profile.ocr_auto_mode = "image_update"
    controller.profile.fast_tick_ms = 120
    controller.portal = SimpleNamespace(stream=object())
    assert controller._poll_interval() == 120


def test_header_language_picker_persists_to_the_active_profile(controller):
    from crescent.config import Profile

    controller.setActiveLanguage("src_lang", "English")
    assert controller.profile.src_lang == "English"
    assert Profile.load(controller.profile.name).src_lang == "English"
    assert controller.profileEditor.effectiveValues["src_lang"] == "English"

    controller.setActiveLanguage("dst_lang", "French")
    assert Profile.load(controller.profile.name).dst_lang == "French"
    assert controller.profileEditor.effectiveValues["dst_lang"] == "French"

    # Unknown fields are ignored rather than stored.
    controller.setActiveLanguage("nope", "Japanese")
    assert not hasattr(controller.profile, "nope")


def test_apply_overlay_batches_child_updates(controller):
    """One profile switch must not become one overlay round-trip per field."""
    from contextlib import contextmanager

    class Probe:
        def __init__(self):
            self.batches = 0
            self.calls = 0

        @contextmanager
        def batch(self):
            self.batches += 1
            yield

        def set_font(self, *_args):
            self.calls += 1

    probe = Probe()
    controller.overlay = probe
    controller._apply_overlay()
    assert probe.batches == 1
    assert probe.calls == 1


def test_turkish_is_selectable_and_persists(controller):
    assert "Turkish" in controller.languages
    controller.setActiveLanguage("src_lang", "Turkish")
    assert controller.profile.src_lang == "Turkish"
    assert controller.profileEditor.effectiveValues["src_lang"] == "Turkish"


def test_in_app_shortcuts_apply_after_save(controller):
    assert controller.shortcuts["capture"] == "F8"
    controller.settings.setValue("hotkey_capture", "Ctrl+Shift+O")
    # Draft values do not rebind the running window before Save.
    assert controller.shortcuts["capture"] == "F8"

    controller.saveSettings()
    assert controller.shortcuts["capture"] == "Ctrl+Shift+O"

    controller.settings.setValue("hotkey_capture", "Ctrl+Shift+P")
    controller.revertSettings()
    assert controller.shortcuts["capture"] == "Ctrl+Shift+O"


def test_minimize_requests_reach_the_shell(controller):
    seen = []
    controller.minimizeRequested.connect(lambda: seen.append(True))
    controller.minimizeWindow()
    assert seen == [True]


def test_tray_state_and_window_requests(controller):
    seen = []
    changed = []
    controller.toggleWindowRequested.connect(lambda: seen.append("toggle"))
    controller.quitRequested.connect(lambda: seen.append("quit"))
    controller.trayChanged.connect(lambda: changed.append(True))

    assert controller.trayAvailable is False
    controller.setTrayAvailable(True)
    assert controller.trayAvailable is True
    assert changed == [True]
    controller.setTrayAvailable(True)  # no duplicate notification
    assert changed == [True]

    controller.toggleWindow()
    controller.quitApp()
    assert seen == ["toggle", "quit"]


def test_close_to_tray_is_applied_after_save(controller):
    assert controller.closeToTray is False
    controller.settings.setValue("close_to_tray", True)
    # Drafts do not change close behaviour until Save.
    assert controller.closeToTray is False
    controller.saveSettings()
    assert controller.closeToTray is True


def test_resume_resets_the_gate_and_forces_the_first_capture(controller):
    from PySide6.QtTest import QTest

    controller.cfg.ocr_auto_mode = "period"  # the forced first pass is the
    # period-mode contract; trigger mode fires a settle burst instead.
    events = []
    controller.resetStateRequested.connect(lambda: events.append("reset"))
    controller.processRequested.connect(
        lambda _rid, _frame, _context, force: events.append(force))
    controller.resume()
    QTest.qWait(40)
    controller.pause()
    assert events[:2] == ["reset", True], events


def test_resume_in_trigger_mode_runs_a_settle_burst(controller):
    """Luna's trigger method: Start arms the mode and translates once the
    frame settles — no interval timer, no forced pass."""
    from PySide6.QtTest import QTest

    from crescent.pipeline import PipelineResult

    controller.cfg.ocr_auto_mode = "trigger"
    controller.cfg.fast_tick_ms = 100
    events = []
    controller.processRequested.connect(
        lambda _rid, _frame, _context, force: events.append(force))
    resets = []
    controller.triggerResetRequested.connect(lambda: resets.append(True))
    controller.resume()
    assert controller.running is True
    assert not controller._timer.isActive(), "trigger mode never polls on a timer"
    QTest.qWait(220)
    assert resets, "the start burst resets the worker settle memory"
    assert events and events[0] is False, \
        "the burst settles with non-forced polls"
    # A completed result ends the burst; a new trigger restarts it.
    controller._on_result(controller._request_id,
                          PipelineResult(src="s", dst="d", provider="google"))
    assert controller._trigger_active is False
    before = len(events)
    controller.triggerCapture()
    QTest.qWait(220)
    assert len(events) > before, "a new trigger starts another burst"
    controller.pause()
    assert controller._trigger_active is False


def test_trigger_capture_outside_trigger_mode_is_manual(controller):
    """F8 behavior is unchanged in period/analysis modes: one OCR now."""
    controller.cfg.ocr_auto_mode = "period"
    controller._running = False
    dispatched = []
    controller.processRequested.connect(lambda *args: dispatched.append(args))
    controller.triggerCapture()
    assert len(dispatched) == 1 and dispatched[0][3] is True  # forced


def test_running_tick_dispatches_unforced_capture(controller):
    """Start keeps dispatching: every free tick requests a non-forced OCR."""
    events = []
    controller.processRequested.connect(
        lambda _rid, _frame, _context, force: events.append(force))
    controller._running = True
    controller._tick()
    assert events == [False], "a free tick must dispatch a non-forced capture"
    # A tick while busy must not stack a second in-flight request.
    controller._tick()
    assert events == [False]


def test_start_refuses_a_region_from_the_wrong_source(controller):
    from PySide6.QtTest import QTest

    controller.profile.region.x = 10
    controller.profile.region.y = 10
    controller.profile.region.w = 200
    controller.profile.region.h = 100
    controller.profile.region_window_local = True  # no pinned window
    dispatched = []
    controller.processRequested.connect(
        lambda *args: dispatched.append(args))
    controller.resume()
    QTest.qWait(30)
    assert controller.running is False
    assert dispatched == []


def test_region_staleness_tracks_the_coordinate_space(controller):
    controller.profile.region.x = 10
    controller.profile.region.y = 10
    controller.profile.region.w = 200
    controller.profile.region.h = 100

    controller.profile.region_window_local = True
    assert controller.regionStale is True
    controller.profile.region_window_local = False
    assert controller.regionStale is False

    class Stream:
        source_type = "window"
        position = None

    class Portal:
        stream = Stream()

        def frame(self):
            return None

    controller.portal = Portal()
    assert controller.regionStale is True  # global region + window pin
    controller.profile.region_window_local = True
    assert controller.regionStale is False


def test_pinned_window_without_a_frame_keeps_the_source_fail_closed(controller):
    class Stream:
        source_type = "window"
        position = None

    class Portal:
        stream = Stream()

        def frame(self):
            return None

    controller.portal = Portal()
    frame = controller._portal_frame()
    assert frame is not None
    assert frame["frame"] is None
    assert frame["required"] is True


def test_source_change_resets_capture_state(controller):
    resets = []
    controller.resetStateRequested.connect(lambda: resets.append(True))
    controller.clearPortalSource()
    assert resets


def test_own_window_title_detection(controller):
    assert controller._is_own_window_title("Crescent — default")
    assert controller._is_own_window_title("crescent")
    assert controller._is_own_window_title("Crescent - test")
    assert not controller._is_own_window_title("Ace Attorney")
    assert not controller._is_own_window_title("Crescent Bay")


def test_pinned_window_stream_error_stays_fail_closed(controller):
    class Stream:
        source_type = "window"
        position = None

    class Portal:
        stream = Stream()

        def frame(self):
            raise RuntimeError("stream ended")

    controller.portal = Portal()
    frame = controller._portal_frame()
    assert frame is not None
    assert frame["frame"] is None
    assert frame["required"] is True


def test_global_hotkey_binding_routes_the_capture_trigger(
        controller, monkeypatch):
    """Opt-in global_hotkey binds the capture shortcut through the
    GlobalShortcuts portal; its Activated signal marshals to triggerCapture."""
    import time as _time

    import crescent.hotkeys as hot

    toasts = []
    controller.toastRequested.connect(toasts.append)
    dispatched = []
    controller.processRequested.connect(lambda *args: dispatched.append(args))

    class FakePortal:
        def __init__(self, *a, **k):
            self.bound = []
        def bind_many(self, shortcuts, on_activated):
            self.on_activated = on_activated
            self.bound = [s.id for s in shortcuts]
            return self.bound
        def close(self):
            self.bound = []

    fake = FakePortal()
    monkeypatch.setattr(hot, "GlobalShortcutsPortal", lambda *a, **k: fake)
    monkeypatch.setattr(hot, "portal_available", lambda: True)

    controller.cfg.global_hotkey = False
    controller._apply_global_hotkeys()
    assert fake.bound == []

    controller.cfg.global_hotkey = True
    controller.cfg.hotkey_capture = "F8"
    controller._apply_global_hotkeys()
    for _ in range(100):
        if controller._global_portal is fake:
            break
        _time.sleep(0.02)
    assert controller._global_portal is fake
    from PySide6.QtWidgets import QApplication
    for _ in range(100):
        QApplication.processEvents()
        if any("Global trigger bound" in t for t in toasts):
            break
        _time.sleep(0.02)
    assert controller.globalHotkeyBound is True
    assert fake.bound == ["capture"]
    assert any("Global trigger bound" in t for t in toasts), toasts

    # A double bind never rebinds while one session is live.
    controller._apply_global_hotkeys()

    # The portal fires Activated on its pump thread: the handler marshals
    # the trigger to the GUI thread, which (not running) falls back to a
    # plain manual capture.
    controller._on_global_shortcut("capture")
    for _ in range(50):
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        if dispatched:
            break
        _time.sleep(0.01)
    assert dispatched and dispatched[0][3] is True  # forced manual capture

    # Unknown shortcut ids are ignored.
    before = len(dispatched)
    controller._on_global_shortcut("bogus-action")
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()
    assert len(dispatched) == before


def _stub_screen(monkeypatch, x=0, y=0, w=2560, h=1440):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QGuiApplication

    class _Screen:
        def geometry(self):
            return QRect(x, y, w, h)

    stub = _Screen()
    monkeypatch.setattr(QGuiApplication, "screenAt", staticmethod(lambda *a, **k: stub))
    monkeypatch.setattr(QGuiApplication, "primaryScreen", staticmethod(lambda *a, **k: stub))
    return stub


def test_move_overlay_persists_globally_and_reopens_at_saved_position(controller, monkeypatch):
    from crescent.config import AppConfig
    from crescent.ui import selector as sel_mod

    _stub_screen(monkeypatch, 0, 0, 2560, 1440)
    controller.profile.region.x = 100
    controller.profile.region.y = 200
    controller.profile.region.w = 400
    controller.profile.region.h = 120

    recorded = {}

    class SpyOverlay:
        def __getattr__(self, name):
            if name.startswith("set_"):
                return lambda *args: recorded.setdefault(name, []).append(args)
            raise AttributeError(name)

    controller.overlay = SpyOverlay()

    seen_initial = []
    drops = [(500, 700), (620, 760)]

    def fake_pick(initial=None):
        seen_initial.append(initial)
        return drops.pop(0)

    monkeypatch.setattr(sel_mod, "pick_overlay_position", fake_pick)

    controller.pickOverlayPosition()
    assert controller.cfg.overlay_anchor == "manual"
    assert controller.cfg.overlay_offset_x == 400
    assert controller.cfg.overlay_offset_y == 500
    assert controller.settings.values["overlay_anchor"] == "manual"
    assert controller.settings.values["overlay_offset_x"] == 400
    assert controller.settings.values["overlay_offset_y"] == 500
    assert controller.settings.dirty is False

    loaded = AppConfig.load()
    assert loaded.overlay_anchor == "manual"
    assert loaded.overlay_offset_x == 400
    assert loaded.overlay_offset_y == 500

    assert recorded["set_anchor"][-1] == ("manual",)
    assert recorded["set_offsets"][-1] == (400, 500)

    # Opening Move overlay a second time must start at (500, 700), not the top.
    controller.pickOverlayPosition()
    assert len(seen_initial) == 2
    assert seen_initial[1][:2] == (500, 700)
    assert controller.cfg.overlay_offset_x == 520
    assert controller.cfg.overlay_offset_y == 560


def test_move_overlay_preserves_unrelated_unsaved_settings_drafts(controller, monkeypatch):
    from crescent.config import AppConfig
    from crescent.ui import selector as sel_mod

    _stub_screen(monkeypatch)
    controller.profile.region.x = 50
    controller.profile.region.y = 80
    controller.settings.setValue("dst_lang", "French")
    assert controller.settings.dirty is True

    monkeypatch.setattr(sel_mod, "pick_overlay_position", lambda initial=None: (350, 480))
    controller.pickOverlayPosition()

    assert controller.settings.dirty is True
    assert controller.settings.values["dst_lang"] == "French"
    assert controller.cfg.dst_lang == ""
    loaded = AppConfig.load()
    assert loaded.dst_lang == ""
    assert loaded.overlay_anchor == "manual"
    assert loaded.overlay_offset_x == 300
    assert loaded.overlay_offset_y == 400


def test_move_overlay_updates_profile_override_when_profile_overrides_position(controller, monkeypatch):
    from crescent.config import Profile
    from crescent.ui import selector as sel_mod

    _stub_screen(monkeypatch)
    controller.profile.region.x = 100
    controller.profile.region.y = 100
    controller.profile.overlay_anchor = "below"
    controller.profile.overlay_offset_x = 10
    controller.profile.overlay_offset_y = 20
    controller.profile.save()

    seen_initial = []

    def fake_pick(initial=None):
        seen_initial.append(initial)
        return (420, 620)

    monkeypatch.setattr(sel_mod, "pick_overlay_position", fake_pick)
    controller.pickOverlayPosition()

    assert controller.profile.overlay_anchor == "manual"
    assert controller.profile.overlay_offset_x == 320
    assert controller.profile.overlay_offset_y == 520
    reloaded = Profile.load(controller.profile.name)
    assert reloaded.overlay_anchor == "manual"
    assert reloaded.overlay_offset_x == 320
    assert reloaded.overlay_offset_y == 520
    assert controller.profileEditor.values["overlay_anchor"] == "manual"
    assert controller.profileEditor.values["overlay_offset_x"] == 320
    assert controller.profileEditor.values["overlay_offset_y"] == 520

    # Second open uses the new profile override position.
    controller.pickOverlayPosition()
    assert seen_initial[1][:2] == (420, 620)


def test_move_overlay_cancel_leaves_config_and_overlay_untouched(controller, monkeypatch):
    from crescent.ui import selector as sel_mod

    _stub_screen(monkeypatch)
    controller.cfg.overlay_anchor = "above"
    controller.cfg.overlay_offset_x = 12
    controller.cfg.overlay_offset_y = -20
    controller.settings.refresh()

    calls = []

    class SpyOverlay:
        def __getattr__(self, name):
            if name.startswith("set_"):
                return lambda *args: calls.append((name, args))
            raise AttributeError(name)

    controller.overlay = SpyOverlay()
    monkeypatch.setattr(sel_mod, "pick_overlay_position", lambda initial=None: None)
    controller.pickOverlayPosition()

    assert controller.cfg.overlay_anchor == "above"
    assert controller.cfg.overlay_offset_x == 12
    assert controller.cfg.overlay_offset_y == -20
    assert calls == []


def test_move_overlay_uses_draft_coords_and_clamps_picker_rect(controller, monkeypatch):
    from crescent.ui import selector as sel_mod

    _stub_screen(monkeypatch, 0, 0, 1920, 1080)
    controller.profile.region.x = 100
    controller.profile.region.y = 100
    controller.settings.setValue("overlay_anchor", "manual")
    controller.settings.setValue("overlay_offset_x", 250)
    controller.settings.setValue("overlay_offset_y", 350)

    seen_initial = []
    monkeypatch.setattr(sel_mod, "pick_overlay_position",
                        lambda initial=None: seen_initial.append(initial) or None)
    controller.pickOverlayPosition()
    assert seen_initial[0][:2] == (350, 450)

    # Pure clamp helper checks compositor resize shrinking.
    assert sel_mod.clamp_overlay_rect((1700, 900, 500, 200), (0, 0, 1280, 720)) == (780, 520, 500, 200)
    assert sel_mod.clamp_overlay_rect((-50, -20, 400, 300), (0, 0, 300, 200)) == (0, 0, 300, 200)


def test_controller_missed_tick_while_busy_catches_up_immediately(controller):
    dispatched = []
    controller.processRequested.connect(lambda rid, *a: dispatched.append(rid))
    controller.cfg.ocr_auto_mode = "period"
    controller._running = True

    controller._tick()
    assert len(dispatched) == 1
    first_rid = dispatched[0]

    # Timer fires while first request is still busy.
    controller._tick()
    assert len(dispatched) == 1
    assert controller._missed_tick is True

    # Finishing the first request must immediately schedule the missed tick.
    controller._on_result(first_rid, PipelineResult(src="a", dst="b", provider="google"))
    assert _wait_qt(lambda: len(dispatched) == 2)
    assert controller._missed_tick is False


def test_controller_pending_trigger_while_busy_not_dropped_on_completion(controller):
    dispatched = []
    controller.processRequested.connect(lambda rid, *a: dispatched.append(rid))
    controller.cfg.ocr_auto_mode = "trigger"
    controller.cfg.ocr_trigger_delay_ms = 0
    controller.cfg.fast_tick_ms = 100
    controller._running = True

    controller.ocrOnce()
    assert len(dispatched) == 1
    in_flight = dispatched[0]

    # User triggers while the previous capture is still running.
    controller.triggerCapture()
    assert controller._pending_trigger is True

    # Completing the previous capture must start the queued trigger burst.
    controller._on_result(in_flight, PipelineResult(src="old", dst="old", provider="google"))
    assert _wait_qt(lambda: len(dispatched) == 2)
    assert controller._trigger_active is True


def test_settings_reset_all_preserves_profile_order_and_clamps(controller):
    controller.createProfile("alpha")
    controller.moveProfile(1, 0)
    saved_order = list(controller.cfg.profile_order)
    assert saved_order == ["alpha", "default"]

    controller.resetSettingsToDefaults()
    controller.saveSettings()
    assert controller.cfg.profile_order == saved_order

    controller.settings.setValue("overlay_font_pt", 999)
    assert controller.settings.values["overlay_font_pt"] == 64
    controller.settings.setValue("fast_tick_ms", 10)
    assert controller.settings.values["fast_tick_ms"] == 100


def test_create_profile_default_does_not_overwrite_and_keeps_order(controller):
    toasts = []
    controller.toastRequested.connect(toasts.append)
    controller.createProfile("default")
    assert any("already exists" in t for t in toasts)
    assert controller.activeProfile == "default"

    controller.createProfile("game1")
    assert controller.profiles.names[0] == "default"
    assert controller.profiles.names[1] == "game1"


def test_stale_stage_changed_ignored_and_lazy_capture_syncs(controller):
    import io

    from PIL import Image

    controller._request_id = 10
    controller._stage = "idle"
    controller._on_stage(9, "ocr")
    assert controller.stage == "idle"
    controller._on_stage(10, "ocr")
    assert controller.stage == "ocr"

    # Running on page 0 still captures raw png for lazy decode on page 1.
    buf = io.BytesIO()
    Image.new("RGB", (120, 40), (10, 20, 30)).save(buf, format="PNG")
    controller._running = True
    controller.setCurrentPage(0)
    controller._on_result(10, PipelineResult(
        src="hi", dst="yo", provider="google", ocr_engine="rapid",
        confidence=0.9, boxes=[(1, 2, 20, 10)],
        capture_backend="portal", capture_width=120, capture_height=40,
        timings={"total": 25}, png=buf.getvalue(),
    ))
    assert controller._capture_image is None  # not decoded until viewed
    img = controller.capture_image()
    assert img is not None and not img.isNull()
    assert img.width() == 120

    # Switching profile clears preview and boxes.
    controller.createProfile("other")
    assert controller.capture_image() is None
    assert controller.ocrBoxes == []


def test_history_remove_and_provider_list_and_export_filter(controller, tmp_path):
    controller.history_model.add("s1", "d1", "deepl", "rapid", latency_ms=42)
    controller.history_model.add("s2", "d2", "ollama:qwen", "rapid", latency_ms=110)
    assert "deepl" in controller.history_model.providerNames
    assert "ollama" in controller.history_model.providerNames

    # Selected filter appends extension when missing.
    path, fmt = controller._resolve_export_target(str(tmp_path / "out"), "JSON (*.json)")
    assert path.endswith(".json") and fmt == "json"

    csv_path = tmp_path / "out.csv"
    controller._write_history(str(csv_path), "csv")
    csv_text = csv_path.read_text(encoding="utf-8")
    assert "latency_ms" in csv_text and "42" in csv_text

    assert controller.history_filter.removeAt(0) is True
    assert controller.history_model.count == 1


def test_diagnostics_refresh_and_skipped_self_test(controller):
    controller._on_self_test("ocr", False, 0, "__skipped__Capture failed")
    assert controller.selfTest["ocr"]["skipped"] is True
    assert controller.selfTest["ocr"]["detail"] == "Capture failed"
    controller.refreshDiagnostics()
    assert "Active profile:" in controller.diagnosticsReport
    assert "Last self-test:" in controller.diagnosticsReport


def test_analysis_poll_interval_is_fast_even_without_portal_pin(controller):
    controller.cfg.ocr_auto_mode = "analysis"
    controller.cfg.interval_ms = 1500
    controller.cfg.fast_tick_ms = 200
    assert controller.ocrAutoMode == "analysis"
    # Unpinned desktop capture uses fast settle polling (min 250 ms), not 1500 ms.
    assert controller._poll_interval() == 250

    controller.cfg.fast_tick_ms = 350
    assert controller._poll_interval() == 350

    # Periodic mode still honors interval_ms.
    controller.cfg.ocr_auto_mode = "period"
    assert controller.ocrAutoMode == "period"
    assert controller._poll_interval() == 1500

    # Profile override is reflected in ocrAutoMode.
    controller.profile.ocr_auto_mode = "trigger"
    assert controller.ocrAutoMode == "trigger"


def test_controller_persists_migrated_v1_config_on_startup(qapp, tmp_path, monkeypatch):
    import json

    from crescent.config import AppConfig
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "crescent"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.json").write_text(json.dumps({
        "overlay_show_provider": True,
        "ocr_auto_mode": "trigger",
        "global_hotkey": False,
        "image_stability_threshold": 0.98,
        "image_consistency_threshold": 0.97,
    }), encoding="utf-8")

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        assert ctrl.cfg.overlay_show_provider is False
        assert ctrl.cfg.ocr_auto_mode == "analysis"
        assert ctrl.ocrAutoMode == "analysis"
        assert ctrl.settings.values["overlay_show_provider"] is False
        assert ctrl.settings.values["ocr_auto_mode"] == "analysis"

        on_disk = json.loads((cfg_dir / "config.json").read_text(encoding="utf-8"))
        assert on_disk["config_version"] == 2
        assert on_disk["overlay_show_provider"] is False
        assert on_disk["ocr_auto_mode"] == "analysis"
        assert AppConfig.load().ocr_auto_mode == "analysis"
    finally:
        ctrl.shutdown()


def test_hook_mode_latest_wins_queue_and_thread_selection(controller):
    from PySide6.QtTest import QTest

    from crescent.hook.base import HookBackend, HookEvent, HookStatus

    class FakeBackend(HookBackend):
        name = "fakehook"

        def __init__(self):
            self._cb = None
            self._st = HookStatus()
            self.inserted: list[str] = []

        def available(self):
            return True

        def list_processes(self):
            return [{"pid": 99, "name": "vn.exe"}]

        def attach(self, target, on_text):
            self._cb = on_text
            self._st = HookStatus(attached=True, process=str(target), pid=99, backend="fakehook")
            return self._st

        def detach(self):
            self._st = HookStatus()

        @property
        def status(self):
            return self._st

        def insert_hook_code(self, code):
            self.inserted.append(code)
            return True

    fake = FakeBackend()
    controller.inputRequested.disconnect()
    queued = []
    controller.inputRequested.connect(lambda rid, job: queued.append((rid, job["text"], job["engine"])))

    controller.setInputMode("hook")
    assert controller.inputMode == "hook"
    assert controller.onboardingVisible is True  # first-run wizard is not region-gated

    mgr = controller._ensure_hook_manager(backend=fake)
    controller.cfg.hook_flush_ms = 0
    mgr.set_flush_ms(0)
    mgr.start(99)
    controller._sync_hook_threads()

    # Running in hook mode starts without a region and without OCR timer.
    controller.resume()
    assert controller.running is True
    assert not controller._timer.isActive()

    # First line dispatches immediately; lines arriving while busy keep latest-wins.
    fake._cb(HookEvent(text="最初のセリフ", address="0x1", ctx=1, thread_name="Dialogue", pid=99))
    assert len(queued) == 1
    assert queued[0][1] == "最初のセリフ"
    assert controller.busy is True

    fake._cb(HookEvent(text="中間のセリフ", address="0x1", ctx=1, thread_name="Dialogue", pid=99))
    fake._cb(HookEvent(text="最新のセリフ", address="0x1", ctx=1, thread_name="Dialogue", pid=99))
    assert controller._pending_hook_text == "最新のセリフ"

    # Completing first translation immediately flushes the latest queued line.
    controller._on_input_result(queued[0][0], {
        "src": "最初のセリフ", "dst": "First line", "provider": "google",
        "engine": "hook", "src_lang": "Japanese",
    })
    QTest.qWait(30)
    assert len(queued) == 2
    assert queued[1][1] == "最新のセリフ"

    # Save thread selection + addHookCode
    tid = controller.hookThreads.data(controller.hookThreads.index(0, 0), controller.hookThreads.ThreadIdRole)
    assert tid
    controller.selectHookThread(tid, False)
    controller.saveSelectedHookThreads()
    assert len(controller.profile.hook_selected_threads) == 1
    controller.addHookCode("HS4@401000")
    assert "HS4@401000" in controller.profile.hook_codes
    assert fake.inserted == ["HS4@401000"]

    controller.hookDetach()
    assert not controller.hookAttached

