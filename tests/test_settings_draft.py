"""Settings draft semantics, theme preview, unsaved bars, profile cards."""
from pathlib import Path

import pytest

from crescent.config import AppConfig, Profile


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


def test_committed_settings_are_draft_only_until_save(controller):
    controller.settings.setValue("dst_lang", "French")
    controller.settings.setValue("ocr_auto_mode", "period")
    controller.settings.setValue("interval_ms", 1200)
    controller.settings.setValue("overlay_max_lines", 7)
    controller.settings.setValue("game_context_enabled", True)
    controller.settings.setValue("game_context", "Ace Attorney tone")
    controller.settings.setValue("hotkey_capture", "Ctrl+Shift+O")
    controller.addProvider("deepl")
    controller.setNetworkEnabled(True)

    # Draft values are visible in the editor, but nothing committed moves.
    assert controller.settings.dirty is True
    assert controller.settings.values["dst_lang"] == "French"
    assert controller.cfg.dst_lang == ""
    assert controller.cfg.ocr_auto_mode == "analysis"
    assert controller.cfg.interval_ms == 1500
    assert controller.cfg.overlay_max_lines == 4
    assert controller.cfg.game_context_enabled is False
    assert controller.cfg.hotkey_capture == "F8"
    assert controller.cfg.translators == ["google"]
    assert controller.cfg.network_enabled is False
    assert controller._api is None
    assert controller.shortcuts["capture"] == "F8"
    saved = AppConfig.load()
    assert saved.dst_lang == ""
    assert saved.theme == "graphite"
    assert saved.accent == "amber"
    assert saved.translators == ["google"]

    # Saving commits the draft once and applies runtime behavior.
    controller.saveSettings()
    assert controller.settings.dirty is False
    assert controller.cfg.dst_lang == "French"
    assert controller.cfg.ocr_auto_mode == "period"
    assert controller.cfg.interval_ms == 1200
    assert controller.cfg.overlay_max_lines == 7
    assert controller.cfg.game_context_enabled is True
    assert controller.cfg.hotkey_capture == "Ctrl+Shift+O"
    assert controller.cfg.translators == ["google", "deepl"]
    assert controller.shortcuts["capture"] == "Ctrl+Shift+O"
    saved = AppConfig.load()
    assert saved.dst_lang == "French"
    assert saved.ocr_auto_mode == "period"
    assert saved.translators == ["google", "deepl"]


def test_theme_and_accent_preview_live_but_revert_on_discard(controller):
    assert controller.colors.flavor == "graphite"
    assert controller.colors.accentName == "amber"

    controller.setTheme("mocha")
    controller.setAccent("teal")
    assert controller.settings.dirty is True
    assert controller.colors.flavor == "mocha"
    assert controller.colors.accentName == "teal"
    # Preview only: config and disk still hold the baseline.
    assert controller.cfg.theme == "graphite"
    assert controller.cfg.accent == "amber"
    assert AppConfig.load().theme == "graphite"

    # Direct draft edits to theme/accent also live-preview consistently.
    controller.settings.setValue("theme", "latte")
    controller.settings.setValue("accent", "mauve")
    assert controller.colors.flavor == "latte"
    assert controller.colors.accentName == "mauve"

    controller.discardSettings()
    assert controller.settings.dirty is False
    assert controller.settings.values["theme"] == "graphite"
    assert controller.settings.values["accent"] == "amber"
    assert controller.colors.flavor == "graphite"
    assert controller.colors.accentName == "amber"
    assert controller.cfg.theme == "graphite"
    assert controller.cfg.accent == "amber"

    # Save persists the previewed choice; a later preview reverts to it.
    controller.setTheme("frappe")
    controller.setAccent("peach")
    controller.saveSettings()
    assert controller.settings.dirty is False
    assert controller.cfg.theme == "frappe"
    assert controller.cfg.accent == "peach"
    assert controller.colors.flavor == "frappe"
    assert controller.colors.accentName == "peach"
    assert AppConfig.load().theme == "frappe"
    assert AppConfig.load().accent == "peach"

    controller.setTheme("latte")
    assert controller.colors.flavor == "latte"
    controller.revertSettings()
    assert controller.colors.flavor == "frappe"
    assert controller.colors.accentName == "peach"
    assert controller.settings.values["theme"] == "frappe"


def test_reset_settings_draft_previews_defaults_and_discard_restores_saved(controller):
    controller.createProfile("game")
    controller.moveProfile(1, 0)
    saved_order = list(controller.cfg.profile_order)
    assert saved_order == ["game", "default"]

    controller.settings.setValue("dst_lang", "French")
    controller.setTheme("latte")
    controller.setAccent("teal")
    controller.addProvider("deepl")
    controller.saveSettings()
    assert controller.cfg.dst_lang == "French"
    assert controller.cfg.theme == "latte"
    assert controller.cfg.accent == "teal"
    assert controller.providerNames == ["google", "deepl"]

    controller.resetSettingsToDefaults()
    # Draft and preview move to defaults, but nothing committed changes yet.
    assert controller.settings.dirty is True
    assert controller.settings.values["dst_lang"] == ""
    assert controller.settings.values["theme"] == "graphite"
    assert controller.settings.values["accent"] == "amber"
    assert controller.colors.flavor == "graphite"
    assert controller.colors.accentName == "amber"
    assert controller.cfg.dst_lang == "French"
    assert controller.cfg.theme == "latte"
    assert controller.cfg.accent == "teal"
    assert controller.settings.values["active_profile"] == "game"
    assert controller.settings.values["profile_order"] == saved_order
    assert controller.settings.values["config_version"] == controller.cfg.config_version
    assert controller.providerNames == ["google"]

    # Discard restores the saved baseline including previewed theme/accent.
    controller.discardSettings()
    assert controller.settings.dirty is False
    assert controller.settings.values["dst_lang"] == "French"
    assert controller.settings.values["theme"] == "latte"
    assert controller.settings.values["accent"] == "teal"
    assert controller.colors.flavor == "latte"
    assert controller.colors.accentName == "teal"
    assert controller.providerNames == ["google", "deepl"]
    assert controller.settings.values["profile_order"] == saved_order

    # Reset + Save applies defaults while protecting profile metadata.
    controller.resetSettingsToDefaults()
    controller.saveSettings()
    assert controller.cfg.dst_lang == ""
    assert controller.cfg.theme == "graphite"
    assert controller.cfg.accent == "amber"
    assert controller.cfg.profile_order == saved_order
    assert controller.cfg.active_profile == "game"
    assert controller.providerNames == ["google"]
    saved = AppConfig.load()
    assert saved.theme == "graphite"
    assert saved.accent == "amber"
    assert saved.dst_lang == ""
    assert saved.profile_order == saved_order
    assert saved.active_profile == "game"


def test_settings_editor_coercion_protected_fields_and_baseline_revert(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.editors import SettingsEditor

    cfg = AppConfig(dst_lang="French", interval_ms=1500)
    cfg.save()
    editor = SettingsEditor(cfg)
    assert editor.dirty is False

    assert editor.setValue("active_profile", "elsewhere") is None
    assert editor.values["active_profile"] == cfg.active_profile
    editor.setValue("onboarding_done", True)
    assert editor.values["onboarding_done"] == cfg.onboarding_done
    assert editor.dirty is False

    editor.setValue("interval_ms", 10)          # clamped to lower bound
    editor.setValue("overlay_font_pt", 999)     # clamped to upper bound
    editor.setValue("show_ocr_boxes", "false")  # coerced bool
    assert editor.values["interval_ms"] == 100
    assert editor.values["overlay_font_pt"] == 64
    assert editor.values["show_ocr_boxes"] is False
    assert editor.dirty is True
    # Draft only: live cfg untouched.
    assert cfg.interval_ms == 1500
    assert cfg.overlay_font_pt == 14
    assert cfg.show_ocr_boxes is True

    # Returning to baseline clears dirty tracking.
    editor.setValue("interval_ms", 1500)
    editor.setValue("overlay_font_pt", 14)
    editor.setValue("show_ocr_boxes", True)
    assert editor.dirty is False

    # ResetAll preserves protected fields in both draft and config.
    cfg.onboarding_step = 2
    cfg.profile_order = ["default"]
    editor.refresh()
    editor.setValue("theme", "latte")
    editor.setValue("dst_lang", "German")
    editor.resetAll()
    assert editor.values["theme"] == "graphite"
    assert editor.values["dst_lang"] == ""
    assert editor.values["active_profile"] == cfg.active_profile
    assert editor.values["profile_order"] == ["default"]
    assert editor.values["config_version"] == cfg.config_version
    assert cfg.theme == "graphite"

    # Discard restores the in-memory baseline, not unrelated disk edits.
    editor.revert()
    assert editor.values["dst_lang"] == "French"
    assert editor.dirty is False
    AppConfig(dst_lang="Spanish").save()
    editor.setValue("dst_lang", "German")
    editor.revert()
    assert cfg.dst_lang == "French"
    assert editor.values["dst_lang"] == "French"
    assert editor.dirty is False


def test_profile_dirty_indicators_track_save_discard_reset_and_switch(controller):
    from crescent.ui.models import ProfileListModel

    def dirty_row(name):
        names = list(controller.profiles.names)
        index = controller.profiles.index(names.index(name), 0)
        return bool(controller.profiles.data(index, ProfileListModel.DirtyRole))

    assert not dirty_row("default")
    assert controller.profiles.roleNames()[ProfileListModel.DirtyRole] == b"dirty"

    controller.profileEditor.setValue("dst_lang", "French")
    assert controller.profileEditor.dirty
    assert dirty_row("default")

    controller.saveProfile()
    assert not controller.profileEditor.dirty
    assert not dirty_row("default")
    assert controller.profile.dst_lang == "French"

    controller.profileEditor.setValue("dst_lang", "German")
    assert dirty_row("default")
    controller.discardProfile()
    assert not controller.profileEditor.dirty
    assert not dirty_row("default")
    assert controller.profileEditor.values["dst_lang"] == "French"

    # Reset overrides clears the whole draft override set (keeping identity),
    # marks dirty relative to the saved profile, and can be saved/discarded.
    controller.profileEditor.setValue("overlay_max_lines", 6)
    controller.profileEditor.setValue("game_context", "saved context")
    controller.saveProfile()
    assert controller.profile.overlay_max_lines == 6
    controller.profileEditor.resetAllOverrides()
    assert controller.profileEditor.dirty
    assert dirty_row("default")
    assert not controller.profileEditor.overrides["dst_lang"]
    assert not controller.profileEditor.overrides["overlay_max_lines"]
    assert controller.profileEditor.effectiveValues["dst_lang"] == controller.cfg.dst_lang
    assert controller.profileEditor.values["name"] == "default"
    controller.discardProfile()
    assert not controller.profileEditor.dirty
    assert controller.profile.dst_lang == "French"
    assert controller.profileEditor.values["game_context"] == "saved context"
    controller.resetProfileOverrides()
    assert controller.profileEditor.dirty
    controller.saveProfile()
    assert not controller.profileEditor.dirty
    assert Profile.load("default").dst_lang == ""
    assert Profile.load("default").overlay_max_lines is None

    # Switching profiles clears the old dirty indicator and loads clean state.
    controller.createProfile("other")
    controller.profileEditor.setValue("dst_lang", "Spanish")
    assert controller.profileEditor.dirty
    assert dirty_row("other")
    controller.switchProfile("default")
    assert not controller.profileEditor.dirty
    assert not dirty_row("default")
    assert not dirty_row("other")


def _qml_dir() -> Path:
    from crescent.ui import app as app_module

    return Path(app_module.__file__).parent / "qml"


def test_profiles_split_into_focused_cards_preserving_functionality():
    qml_dir = _qml_dir()
    components = qml_dir / "components"
    pages = qml_dir / "pages"

    expected_cards = {
        "ProfileBasicsCard.qml": (
            "profileBasicsCard", "region_x", "src_lang", "dst_lang",
            "ocr_auto_mode", "fast_tick_ms", "ocr_text_diff",
            "duplicateProfile", "deleteRequested",
        ),
        "ProfileOverlayCard.qml": (
            "profileOverlayCard", "overlay_anchor", "overlay_mode",
            "overlay_plate_opacity", "overlay_show_edges",
            "overlay_font_family",
        ),
        "ProfileLearningCard.qml": (
            "profileLearningCard", "ocr_color_mode", "ocr_vertical_text",
            "game_context_enabled", "game_context", "glossary_text",
            "applyContextPreset",
        ),
        "ProfileHookCard.qml": (
            "profileHookCard", "input_mode", "hook_backend", "hook_flush_ms",
            "wine_prefix", "hookThreads", "hookCodesField",
            "hookSetupRefreshButton", "hookSetupInstallBridgeButton",
            "hookSetupFlatpakBanner", "hookSetupLunaMissing",
            "hookSetupTextractorMissing", "profileAutoSwitchToggle",
            "refreshHookSetup", "installBundledHookBridge",
            "setProfileAutoSwitch",
        ),
    }
    for filename, markers in expected_cards.items():
        path = components / filename
        assert path.is_file(), path
        text = path.read_text(encoding="utf-8")
        for marker in markers:
            assert marker in text, (filename, marker)

    profiles_page = (pages / "ProfilesPage.qml").read_text(encoding="utf-8")
    for card in ("ProfileBasicsCard", "ProfileOverlayCard",
                 "ProfileLearningCard", "ProfileHookCard"):
        assert f"{card} {{" in profiles_page, card
    assert "component NumericOverride" not in profiles_page
    # The old monolithic cards now live in their focused files.
    assert 'title: "Overlay overrides"' not in profiles_page
    assert 'title: "Context, glossary & OCR overrides"' not in profiles_page
    assert 'title: "Game & hooks"' not in profiles_page


def test_unsaved_bars_have_clear_labels_actions_and_persist_across_pages():
    qml_dir = _qml_dir()
    settings_page = (qml_dir / "pages" / "SettingsPage.qml").read_text(
        encoding="utf-8")
    profiles_page = (qml_dir / "pages" / "ProfilesPage.qml").read_text(
        encoding="utf-8")

    # Settings: the sticky bar sits outside the per-category StackLayout so it
    # remains visible on every settings page and while scrolling.
    assert settings_page.index('id: settingsStack') < settings_page.index(
        'objectName: "settingsUnsavedBar"')
    for marker in (
        'objectName: "settingsUnsavedBar"',
        'objectName: "settingsUnsavedBadge"',
        'objectName: "settingsUnsavedLabel"',
        'objectName: "settingsResetButton"',
        'objectName: "settingsDiscardButton"',
        'objectName: "settingsSaveButton"',
        'text: qsTr("Unsaved")',
        "Discard to revert",
        "Save settings to apply",
        'text: qsTr("Reset defaults")',
        'text: qsTr("Discard")',
        'text: qsTr("Save settings")',
        "resetDialog.open()",
        "App.discardSettings()",
        "App.saveSettings()",
    ):
        assert marker in settings_page, marker
    assert "visible: App.settings.dirty" in settings_page
    # Reset is confirmed and explicitly draft-only.
    assert "onAccepted: App.resetSettingsToDefaults()" in settings_page
    assert "Reset every setting and the provider chain to their defaults" in settings_page
    assert "Discard restores your saved settings" in settings_page

    # Profiles: the bar persists across the four profile sub-tabs and keeps
    # dirty indicators both on the bar and in the profile list.
    assert profiles_page.index('id: detailScroll') < profiles_page.index(
        'objectName: "profileUnsavedBar"')
    for marker in (
        'objectName: "profileUnsavedBar"',
        'objectName: "profileUnsavedBadge"',
        'objectName: "profileUnsavedLabel"',
        'objectName: "profileResetButton"',
        'objectName: "profileDiscardButton"',
        'objectName: "profileSaveButton"',
        'objectName: "profileDirtyBadge"',
        'visible: !!model.dirty',
        'text: qsTr("Unsaved")',
        "Discard to revert",
        "Save profile to apply",
        'text: qsTr("Reset overrides")',
        'text: qsTr("Discard")',
        'text: qsTr("Save profile")',
        "App.resetProfileOverrides()",
        "App.discardProfile()",
        "App.saveProfile()",
    ):
        assert marker in profiles_page, marker
    assert "visible: App.profileEditor.dirty" in profiles_page

    # No committed settings page writes directly to applied config; only
    # draft setters and the dedicated theme/accent preview slots are used.
    for path in sorted((qml_dir / "settings").glob("*.qml")):
        text = path.read_text(encoding="utf-8")
        assert "App.cfg" not in text, path.name
        assert "controller.cfg" not in text, path.name
    general = (qml_dir / "settings" / "GeneralSettings.qml").read_text(
        encoding="utf-8")
    assert "App.setTheme(" in general
    assert "App.setAccent(" in general
