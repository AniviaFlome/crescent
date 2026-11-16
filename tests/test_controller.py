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
