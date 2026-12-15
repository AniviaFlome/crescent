"""Guided first-run onboarding wizard: state, persistence, actions and QML."""
import json
import time
from types import SimpleNamespace

import pytest

from crescent.config import AppConfig


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()
    qapp.processEvents()


def test_config_roundtrip_and_legacy_migration(tmp_path, monkeypatch):
    from crescent import config
    from crescent.logging_setup import _safe_config_summary

    monkeypatch.setattr(config, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path / "profiles")

    cfg = AppConfig(
        onboarding_step=3,
        onboarding_completed=True,
        onboarding_skipped=False,
        onboarding_done=True,
    )
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.onboarding_step == 3
    assert loaded.onboarding_completed is True
    assert loaded.onboarding_skipped is False
    assert loaded.onboarding_done is True
    assert loaded.onboarding_wizard_version == 1

    (tmp_path / "config.json").write_text(
        json.dumps({"onboarding_wizard_version": 1, "onboarding_step": 99}),
        encoding="utf-8")
    assert AppConfig.load().onboarding_step == 4

    (tmp_path / "config.json").write_text(
        json.dumps({"onboarding_wizard_version": 1, "onboarding_step": "bad"}),
        encoding="utf-8")
    assert AppConfig.load().onboarding_step == 0

    # Pre-wizard config on disk: an existing install must not be forced
    # through the wizard, whether or not the old banner was dismissed.
    (tmp_path / "config.json").write_text(
        json.dumps({"theme": "latte", "onboarding_done": False}),
        encoding="utf-8")
    legacy = AppConfig.load()
    assert legacy.theme == "latte"
    assert legacy.onboarding_completed is True
    assert legacy.onboarding_wizard_version == 1

    legacy_done = AppConfig.from_dict({"onboarding_done": True})
    assert legacy_done.onboarding_completed is True

    # Diagnostics summary includes safe onboarding state keys.
    summary = _safe_config_summary(legacy)
    assert summary["onboarding_step"] == 0
    assert summary["onboarding_completed"] is True


def test_first_run_resumes_saved_step_and_clamps_navigation(qapp, tmp_path, monkeypatch):
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        assert ctrl.onboardingVisible is True
        assert ctrl.onboardingStep == 0
        assert ctrl.onboardingStepCount == 5
        assert ctrl.capabilities
        assert ctrl.onboardingCapabilities == ctrl.capabilities

        ctrl.onboardingBack()
        assert ctrl.onboardingStep == 0
        for _ in range(10):
            ctrl.onboardingNext()
        assert ctrl.onboardingStep == 4
        ctrl.onboardingNext()
        assert ctrl.onboardingStep == 4

        ctrl.setOnboardingStep(-5)
        assert ctrl.onboardingStep == 0
        ctrl.setOnboardingStep(99)
        assert ctrl.onboardingStep == 4
        ctrl.setOnboardingStep(2)
        assert ctrl.onboardingStep == 2
        assert ctrl.cfg.onboarding_step == 2
        assert AppConfig.load().onboarding_step == 2
        ctrl.refreshOnboardingCapabilities()
        assert ctrl.capabilities
    finally:
        ctrl.shutdown()
        qapp.processEvents()

    resumed = AppController(headless=True)
    resumed.processRequested.disconnect()
    try:
        assert resumed.onboardingVisible is True
        assert resumed.onboardingStep == 2
        assert resumed.onboardingCompleted is False
        assert resumed.onboardingSkipped is False
    finally:
        resumed.shutdown()
        qapp.processEvents()


def test_skip_and_reopen_persist_state(controller):
    controller.onboardingNext()
    assert controller.onboardingStep == 1

    controller.onboardingSkip()
    assert controller.onboardingVisible is False
    assert controller.onboardingSkipped is True
    assert controller.onboardingCompleted is False
    saved = AppConfig.load()
    assert saved.onboarding_skipped is True
    assert saved.onboarding_done is True
    assert saved.onboarding_completed is False
    assert saved.onboarding_step == 1

    controller.reopenOnboarding()
    assert controller.onboardingVisible is True
    assert controller.onboardingStep == 0
    assert controller.onboardingSkipped is False
    assert controller.onboardingCompleted is False
    reopened = AppConfig.load()
    assert reopened.onboarding_skipped is False
    assert reopened.onboarding_done is False
    assert reopened.onboarding_step == 0


def test_finish_saves_capture_languages_hotkeys_and_returns_to_console(
        controller, monkeypatch):
    import crescent.ui.selector as selector_module
    from crescent.config import Profile

    configured = []
    shortcut_signals = []
    controller.configureRequested.connect(lambda *args: configured.append(args))
    controller.shortcutsChanged.connect(lambda: shortcut_signals.append(True))

    monkeypatch.setattr(
        selector_module.RegionDialog, "pick", lambda self: (12, 34, 420, 160))
    controller.pickRegion()
    assert controller.profile.region.as_tuple() == (12, 34, 420, 160)
    assert controller.regionValid
    assert Profile.load(controller.profile.name).region.as_tuple() == (
        12, 34, 420, 160)

    controller.setOnboardingLanguage("src_lang", "Japanese")
    controller.setOnboardingLanguage("dst_lang", "English")
    assert controller.profile.src_lang == "Japanese"
    assert controller.profile.dst_lang == "English"
    assert controller.cfg.src_lang == "Japanese"
    assert controller.cfg.dst_lang == "English"
    assert configured

    controller.settings.setValue("hotkey_capture", "F6")
    controller.settings.setValue("global_hotkey", False)
    controller.setCurrentPage(3)
    controller.finishOnboarding()

    assert controller.currentPage == 0
    assert controller.onboardingVisible is False
    assert controller.onboardingCompleted is True
    assert controller.onboardingSkipped is False
    assert controller.onboardingStep == 0
    assert controller.cfg.hotkey_capture == "F6"
    assert controller.shortcuts["capture"] == "F6"
    assert shortcut_signals

    saved = AppConfig.load()
    assert saved.hotkey_capture == "F6"
    assert saved.global_hotkey is False
    assert saved.src_lang == "Japanese"
    assert saved.dst_lang == "English"
    assert saved.onboarding_completed is True
    assert saved.onboarding_skipped is False
    assert saved.onboarding_done is True
    assert saved.onboarding_step == 0
    loaded_profile = Profile.load(controller.profile.name)
    assert loaded_profile.src_lang == "Japanese"
    assert loaded_profile.dst_lang == "English"


def test_onboarding_hotkey_apply_status_and_duplicate_error(controller, monkeypatch):
    import crescent.hotkeys as hotkeys_module

    monkeypatch.setattr(hotkeys_module, "portal_available", lambda: False)
    controller.onboardingNext()
    controller.onboardingNext()
    controller.onboardingNext()
    controller.onboardingNext()
    assert controller.onboardingStep == 4

    controller.settings.setValue("hotkey_capture", "F7")
    controller.settings.setValue("hotkey_region", "F7")
    controller.settings.setValue("global_hotkey", True)
    status = controller.applyOnboardingHotkeys()

    assert controller.cfg.hotkey_capture == "F7"
    assert controller.cfg.hotkey_region == "F7"
    assert controller.cfg.global_hotkey is True
    assert "Duplicate binding" in controller.onboardingHotkeyError
    assert "unavailable" in controller.globalHotkeyStatus.lower()
    assert status == controller.onboardingHotkeyError
    saved = AppConfig.load()
    assert saved.hotkey_capture == "F7"
    assert saved.global_hotkey is True


def test_onboarding_test_translation_success_error_empty_and_stale(controller):
    controller.onboardingTestRequested.disconnect()
    queued = []
    controller.onboardingTestRequested.connect(
        lambda request_id, job: queued.append((request_id, job)))

    # Language draft from the language step is respected even before Finish.
    controller.settings.setValue("dst_lang", "English")
    controller.testOnboardingTranslation("  Hello  ")
    assert controller.onboardingTestRunning is True
    assert controller.busy is False  # onboarding test does not lock the GUI pipeline
    assert len(queued) == 1
    request_id, job = queued[0]
    assert request_id < 0
    assert job["text"] == "Hello"
    assert job["engine"] == "text"
    assert job["onboarding_test"] is True
    assert job["cfg"]["dst_lang"] == "English"
    assert controller.profile.dst_lang == "English"

    # A second click while running is ignored.
    controller.testOnboardingTranslation("Again")
    assert len(queued) == 1

    controller._on_input_result(request_id, {
        "src": "Hello", "dst": "Bonjour", "provider": "google",
        "engine": "text", "src_lang": "English", "dst_lang": "English",
    })
    assert controller.onboardingTestRunning is False
    assert controller.onboardingTestDst == "Bonjour"
    assert controller.onboardingTestProvider == "google"
    assert controller.onboardingTestError == ""
    assert controller.historyModel.count == 0

    controller.testOnboardingTranslation("Bad")
    bad_id, _ = queued[-1]
    controller._on_input_result(
        bad_id, {"error": "All translators failed", "title": "Translation failed"})
    assert controller.onboardingTestRunning is False
    assert "All translators failed" in controller.onboardingTestError
    assert controller.onboardingTestDst == ""

    controller.testOnboardingTranslation("   ")
    assert controller.onboardingTestRunning is False
    assert controller.onboardingTestError == "Enter some text to translate"

    # Cancelling via a configuration change invalidates the in-flight result,
    # so a stale result cannot overwrite a newer request.
    controller.testOnboardingTranslation("Old")
    old_id, _ = queued[-1]
    controller.setOnboardingLanguage("dst_lang", "French")
    assert controller.onboardingTestRunning is False
    controller.testOnboardingTranslation("New")
    new_id, _ = queued[-1]
    assert new_id != old_id
    controller._on_input_result(old_id, {
        "src": "Old", "dst": "STALE", "provider": "x", "engine": "text",
    })
    assert controller.onboardingTestRunning is True
    assert controller.onboardingTestDst == ""
    controller._on_input_result(new_id, {"error": "new failure"})
    assert controller.onboardingTestRunning is False
    assert "new failure" in controller.onboardingTestError


def test_onboarding_test_translation_runs_on_worker_headless(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QThread
    from PySide6.QtTest import QTest

    import crescent.ui.worker as worker_module
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    calls = []

    class FakeChain:
        def translate(self, text, src, dst, context):
            calls.append((text, src, dst, QThread.currentThread()))
            return SimpleNamespace(
                result=SimpleNamespace(text="Bonjour", provider="fake"),
                errors=[])

    class FakePipeline:
        def __init__(self, cfg, profile):
            self.chain = FakeChain()

        def warmup(self):
            pass

        def run(self, *args, **kwargs):
            pytest.fail("Onboarding test translation must not capture or OCR")

    monkeypatch.setattr(worker_module, "TranslationPipeline", FakePipeline)
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        ctrl.cfg.src_lang = "English"
        ctrl.cfg.dst_lang = "English"
        gui_thread = QThread.currentThread()
        ctrl.testOnboardingTranslation("Hello")
        assert ctrl.onboardingTestRunning is True
        deadline = time.monotonic() + 3.0
        while ctrl.onboardingTestRunning and time.monotonic() < deadline:
            QTest.qWait(10)
        assert ctrl.onboardingTestRunning is False
        assert ctrl.onboardingTestDst == "Bonjour"
        assert ctrl.onboardingTestProvider == "fake"
        assert ctrl.onboardingTestError == ""
        assert calls and calls[0][0] == "Hello"
        assert calls[0][1:3] == ("English", "English")
        assert calls[0][3] is ctrl._thread
        assert calls[0][3] is not gui_thread
        assert ctrl.historyModel.count == 0
    finally:
        ctrl.shutdown()
        qapp.processEvents()


def test_legacy_controller_not_forced_through_wizard(qapp, tmp_path, monkeypatch):
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "crescent"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.json").write_text(
        json.dumps({"onboarding_done": True, "theme": "latte"}),
        encoding="utf-8")

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        assert ctrl.onboardingVisible is False
        assert ctrl.onboardingCompleted is True
        assert ctrl.cfg.theme == "latte"
    finally:
        ctrl.shutdown()
        qapp.processEvents()

    # Existing install that never dismissed the old banner still must not be
    # forced through the new wizard after upgrade.
    (cfg_dir / "config.json").write_text(
        json.dumps({"onboarding_done": False, "dst_lang": "English"}),
        encoding="utf-8")
    upgraded = AppController(headless=True)
    upgraded.processRequested.disconnect()
    try:
        assert upgraded.onboardingVisible is False
        assert upgraded.onboardingCompleted is True
        assert upgraded.cfg.dst_lang == "English"
    finally:
        upgraded.shutdown()
        qapp.processEvents()


def test_onboarding_wizard_qml_contract_and_wiring():
    """Static QML contract; full load/no-warning checks live in the QML smoke test.

    Loading a second QQmlApplicationEngine in this file would leave pending
    engine teardown before tests/test_qml_smoke.py in the same process.
    """
    from pathlib import Path

    qml_dir = Path(__file__).resolve().parents[1] / "src" / "crescent" / "ui" / "qml"
    wizard = (qml_dir / "components" / "OnboardingWizard.qml").read_text(
        encoding="utf-8")
    main = (qml_dir / "Main.qml").read_text(encoding="utf-8")
    console = (qml_dir / "pages" / "ConsolePage.qml").read_text(encoding="utf-8")
    advanced = (qml_dir / "settings" / "AdvancedSettings.qml").read_text(
        encoding="utf-8")
    palette = (qml_dir / "components" / "CommandPalette.qml").read_text(
        encoding="utf-8")

    for name in (
        "onboardingWizard", "onboardingWizardDialog", "onboardingStepStack",
        "onboardingStepLabel", "onboardingBackButton", "onboardingNextButton",
        "onboardingSkipButton", "onboardingFinishButton",
        "onboardingCapabilityStep", "onboardingCaptureStep",
        "onboardingLanguageStep", "onboardingTestStep", "onboardingHotkeyStep",
        "onboardingPickRegionButton", "onboardingAutoDetectButton",
        "onboardingPinWindowButton", "onboardingPinMonitorButton",
        "onboardingClearSourceButton", "onboardingSrcLanguageCombo",
        "onboardingDstLanguageCombo", "onboardingTestInput",
        "onboardingTestButton", "onboardingTestError", "onboardingTestResult",
        "onboardingGlobalHotkeySwitch", "onboardingApplyHotkeysButton",
        "onboardingHotkeyDuplicate", "onboardingHotkeyStatus",
    ):
        assert f'objectName: "{name}"' in wizard, name

    for call in (
        "App.onboardingNext()", "App.onboardingBack()",
        "App.onboardingSkip()", "App.onboardingFinish()",
        "App.setOnboardingLanguage(", "App.testOnboardingTranslation(",
        "App.pickRegion()", "App.autoDetectRegion()",
        "App.selectPortalWindow()", "App.selectPortalMonitor()",
        "App.clearPortalSource()", "App.applyOnboardingHotkeys()",
        "App.refreshOnboardingCapabilities()",
        "App.onboardingCapabilities", "App.onboardingStep",
    ):
        assert call in wizard, call

    assert "OnboardingWizard {" in main
    assert "OnboardingCard" not in console
    assert "App.onboardingVisible" not in console
    assert not (qml_dir / "components" / "OnboardingCard.qml").exists()
    assert "App.resetOnboarding()" in advanced
    assert "Open setup wizard" in palette
    assert "App.resetOnboarding()" in palette
