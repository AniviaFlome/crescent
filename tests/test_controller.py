"""AppController: state machine, stale-result handling, profiles, settings."""
import pytest

from crescent.pipeline import PipelineResult


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    # No real capture in tests: the worker thread must not run the pipeline.
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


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
    controller.profileEditor.setValue("region_w", 512)
    controller.profileEditor.setValue("region_h", 0)  # clamped to 1
    assert controller.profile.region.w == 512
    assert controller.profile.region.h == 1
    assert controller.profileEditor.regionText == "0, 0 · 512×1"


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
    controller._ocr_available = True
    controller.profile.region.w = 800
    controller.profile.region.h = 200
    assert controller.onboardingVisible is False

    controller.profile.region.w = 0  # no region yet -> checklist appears
    assert controller.onboardingVisible is True
    controller.skipOnboarding()
    assert controller.onboardingVisible is False
    controller.resetOnboarding()
    assert controller.onboardingVisible is True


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


def test_pause_keeps_overlay_visible(controller):
    controller.overlay = _FakeOverlay()
    controller.resume()
    controller._overlay_text("a", "b", "google")
    assert controller.overlayVisible is True
    controller.pause()
    assert controller.running is False
    # Pause only stops polling; overlay visibility is an independent on/off.
    assert controller.overlay.hidden == 0
    assert controller.overlayVisible is True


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
    start = controller._request_id
    controller.pickRegion()
    assert controller.profile.region.as_tuple() == (10, 20, 300, 200)
    # An immediate capture was dispatched so the preview is not left blank.
    assert controller._request_id == start + 1
    assert controller.busy is True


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
