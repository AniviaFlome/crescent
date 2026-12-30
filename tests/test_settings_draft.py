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

    # Reset overrides clears the whole draft override set,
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
    from crescent.ui import app as app_module

    wdir = Path(app_module.__file__).parent / "widgets"
    profiles_page = (wdir / "pages" / "profiles_page.py").read_text(encoding="utf-8")
    for marker in ("Profile basics", "Text Hook", "src_lang", "dst_lang", "game_exe", "attachHook", "insertHookCode"):
        assert marker in profiles_page, marker


def test_unsaved_bars_have_clear_labels_actions_and_persist_across_pages():
    from crescent.ui import app as app_module

    wdir = Path(app_module.__file__).parent / "widgets"
    settings_page = (wdir / "pages" / "settings_page.py").read_text(encoding="utf-8")
    profiles_page = (wdir / "pages" / "profiles_page.py").read_text(encoding="utf-8")

    for marker in ("settingsDiscardButton", "settingsSaveButton", "settingsHeaderResetButton", "Unsaved changes", "settings.revert", "settings.save"):
        assert marker in settings_page, marker
    for marker in ("Unsaved profile changes", "profileEditor.discard", "profileEditor.save"):
        assert marker in profiles_page, marker

    # Settings views write via draft setters, never directly to App.cfg.
    settings_code = (wdir / "settings" / "__init__.py").read_text(encoding="utf-8")
    assert "cfg." not in settings_code
