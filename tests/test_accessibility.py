"""Accessibility contracts for the interactive QML surface.

These tests pin the structural pieces of the task 5.5 audit (roles, names,
focusability, focus rings, keyboard handlers, dialog escape/enter behavior)
and exercise the keyboard + reduced-motion wiring against the real QML tree.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest


def _qml_dir() -> Path:
    from crescent.ui import app as app_module

    return Path(app_module.__file__).parent / "qml"


ENUMERATED_FILES = (
    "Main.qml",
    "components/AppButton.qml",
    "components/AppCheckBox.qml",
    "components/AppComboBox.qml",
    "components/AppMenu.qml",
    "components/AppMenuItem.qml",
    "components/AppSlider.qml",
    "components/AppSpinBox.qml",
    "components/AppSwitch.qml",
    "components/AppTabBar.qml",
    "components/AppTextArea.qml",
    "components/AppTextField.qml",
    "components/CommandPalette.qml",
    "components/HeaderBar.qml",
    "components/HotkeyField.qml",
    "components/IconButton.qml",
    "components/NavItem.qml",
    "components/OnboardingWizard.qml",
    "components/QuickTranslatePanel.qml",
    "components/ToastHost.qml",
    "pages/ConsolePage.qml",
    "pages/DiagnosticsPage.qml",
    "pages/HistoryPage.qml",
    "pages/ProfilesPage.qml",
    "pages/SettingsPage.qml",
    "settings/AboutSettings.qml",
    "settings/AdvancedSettings.qml",
    "settings/CaptureSettings.qml",
    "settings/GeneralSettings.qml",
    "settings/HotkeySettings.qml",
    "settings/OcrSettings.qml",
    "settings/OverlaySettings.qml",
    "settings/TranslationSettings.qml",
)

INTERACTIVE_COMPONENTS = (
    "AppButton.qml",
    "AppCheckBox.qml",
    "AppComboBox.qml",
    "AppMenuItem.qml",
    "AppSlider.qml",
    "AppSpinBox.qml",
    "AppSwitch.qml",
    "AppTabBar.qml",
    "AppTextArea.qml",
    "AppTextField.qml",
    "HotkeyField.qml",
    "IconButton.qml",
    "NavItem.qml",
)

# Controls with custom activation paths need explicit Enter/Return handlers;
# Qt Quick Controls buttons already handle Space, but not Enter.
CUSTOM_ENTER_COMPONENTS = (
    "AppButton.qml",
    "AppCheckBox.qml",
    "AppSwitch.qml",
    "AppTabBar.qml",
    "HotkeyField.qml",
    "IconButton.qml",
    "NavItem.qml",
)

FOCUS_RING_COMPONENTS = (
    "AppButton.qml",
    "AppCheckBox.qml",
    "AppComboBox.qml",
    "AppMenuItem.qml",
    "AppSlider.qml",
    "AppSpinBox.qml",
    "AppSwitch.qml",
    "AppTabBar.qml",
    "AppTextArea.qml",
    "AppTextField.qml",
    "HotkeyField.qml",
    "IconButton.qml",
    "NavItem.qml",
)


def _text(rel: str) -> str:
    path = _qml_dir() / rel
    assert path.is_file(), f"missing QML file: {rel}"
    source = path.read_text(encoding="utf-8")
    # Accessible copy is localized with qsTr(); inventory checks target the
    # English source strings, which remain the literal argument.
    return re.sub(r'qsTr\(("(?:\\.|[^"\\])*")\)', r"\1", source)


def test_enumerated_qml_files_exist_and_shell_is_wired():
    qml = _qml_dir()
    for rel in ENUMERATED_FILES:
        assert (qml / rel).is_file(), rel

    main = _text("Main.qml")
    for component in (
        "HeaderBar", "AppTabBar", "ConsolePage", "ProfilesPage", "HistoryPage",
        "SettingsPage", "DiagnosticsPage", "OnboardingWizard",
        "QuickTranslatePanel", "ToastHost", "CommandPalette",
    ):
        assert component in main, component
    # Logical shell order: header -> tabs -> pages -> status bar.
    positions = [main.index(token) for token in (
        "HeaderBar {", "AppTabBar {", "StackLayout {", "StatusBar {")]
    assert positions == sorted(positions)


@pytest.mark.parametrize("filename", INTERACTIVE_COMPONENTS)
def test_interactive_components_expose_a11y_roles_names_focus_and_tab_order(filename):
    source = _text(f"components/{filename}")
    assert "activeFocusOnTab: true" in source, filename
    assert "Accessible.role:" in source, filename
    assert "Accessible.name:" in source, filename
    assert "Accessible.focusable: true" in source, filename
    # Focus ring must be visible via a theme token, not a hard-coded color.
    assert "Colors.colors.accent" in source, filename
    assert ("visualFocus" in source or "activeFocus" in source), filename


@pytest.mark.parametrize("filename", CUSTOM_ENTER_COMPONENTS)
def test_custom_controls_handle_enter_without_relying_on_space_only(filename):
    source = _text(f"components/{filename}")
    if filename == "HotkeyField.qml":
        # Return/Enter are bindable key names in a hotkey recorder, not activations.
        assert "Keys.onPressed" in source
        assert "Qt.Key_Tab" in source and "Qt.Key_Backtab" in source
        return
    assert "Keys.onReturnPressed" in source, filename
    assert "Keys.onEnterPressed" in source, filename


@pytest.mark.parametrize("filename", FOCUS_RING_COMPONENTS)
def test_focus_rings_use_theme_accent_and_do_not_show_at_rest(filename):
    source = _text(f"components/{filename}")
    # Focus-only borders are conditioned on visualFocus/activeFocus so the
    # unfocused default look (and goldens) stays unchanged.
    assert re.search(r"visualFocus|activeFocus", source), filename
    assert re.search(r"border\.(width|color)[^\n]*(visualFocus|activeFocus)", source) \
        or re.search(r"border\.color:[^\n]*\n?[^\n]*visualFocus", source), filename


def test_text_area_tab_handling_avoids_keyboard_trap():
    source = _text("components/AppTextArea.qml")
    assert "Keys.onTabPressed" in source
    assert "Keys.onBacktabPressed" in source
    assert "nextItemInFocusChain(true)" in source
    assert "nextItemInFocusChain(false)" in source
    assert "Accessible.role: Accessible.EditableText" in source

    # Multiline editors must not swallow Tab inside dialogs/panels either.
    for rel in ("components/QuickTranslatePanel.qml", "pages/HistoryPage.qml"):
        assert "AppTextArea" in _text(rel), rel


def test_component_accessibility_inventory():
    expectations = {
        "components/AppButton.qml": ["Accessible.role: Accessible.Button",
                                     "Accessible.name: text"],
        "components/IconButton.qml": ["Accessible.role: Accessible.Button",
                                      "Accessible.name: tooltip"],
        "components/NavItem.qml": ["Accessible.role: Accessible.PageTab",
                                   "Accessible.checked: active"],
        "components/AppTabBar.qml": ["Accessible.role: Accessible.PageTabList",
                                     "Accessible.role: Accessible.PageTab",
                                     "Accessible.checked: tab.checked"],
        "components/AppCheckBox.qml": ["Accessible.role: Accessible.CheckBox",
                                       "Accessible.checkable: true",
                                       "Accessible.checked: root.checked"],
        # QAccessible::Role only gained Switch in Qt 6.12; use the portable
        # checkable role so stable Qt/Flatpak runs emit no QML warnings.
        "components/AppSwitch.qml": ["Accessible.role: Accessible.CheckBox",
                                     "Accessible.checkable: true",
                                     "Accessible.checked: root.checked"],
        "components/AppComboBox.qml": ["Accessible.role: Accessible.ComboBox",
                                       "closePolicy: Popup.CloseOnEscape"],
        "components/AppMenu.qml": ["delegate: AppMenuItem",
                                    "closePolicy: Popup.CloseOnEscape"],
        "components/AppMenuItem.qml": ["Accessible.role: Accessible.MenuItem",
                                        "Accessible.focusable: true"],
        "components/HotkeyField.qml": ["Accessible.role: Accessible.HotkeyField",
                                       "Key_Escape", "Key_Backtab"],
        "components/CommandPalette.qml": ["Accessible.role: Accessible.Dialog",
                                           "Key_Escape", "Key_Return",
                                           "handleNavigationKey"],
        "components/QuickTranslatePanel.qml": [
            "Accessible.role: Accessible.Dialog", "Keys.onEscapePressed",
            "Ctrl+Enter", "quickTranslateResultSrc",
            "quickTranslateResultDst", "Accessible.name: \"Result source text\"",
            "Accessible.name: \"Translation result\"",
        ],
        "components/OnboardingWizard.qml": [
            "Accessible.role: Accessible.Dialog", "Keys.onEscapePressed",
            "Accessible.name: \"Setup wizard\"",
            "onboardingCloseButton.forceActiveFocus",
        ],
        "components/HeaderBar.qml": [
            "Active profile", "Change source and target languages",
            "Accessible.role: Accessible.Dialog",
            "statusPill.visualFocus", "Popup.CloseOnEscape",
        ],
        "components/ToastHost.qml": [
            "Accessible.role: Accessible.AlertMessage", "Accessible.name: lastMessage",
        ],
    }
    for rel, tokens in expectations.items():
        source = _text(rel)
        for token in tokens:
            assert token in source, (rel, token)


def test_page_dialog_escape_and_keyboard_surface_contracts():
    contracts = {
        "pages/ConsolePage.qml": [
            "Keys.onReturnPressed", "Keys.onEnterPressed", "Keys.onSpacePressed",
            "Accessible.role: Accessible.List", "Accessible.role: Accessible.RadioButton",
            "Popup.CloseOnEscape", "Accessible.role: Accessible.Dialog",
            "overlayQuickCloseButton.forceActiveFocus",
        ],
        "pages/HistoryPage.qml": [
            "Keys.onEscapePressed", "Keys.onReturnPressed", "Keys.onEnterPressed",
            "Keys.onSpacePressed", "Accessible.role: Accessible.List",
            "Accessible.role: Accessible.Dialog", "Dialog.Cancel",
            "historyTranslationEdit", "Accessible.name: \"Edit translation\"",
        ],
        "pages/ProfilesPage.qml": [
            "Keys.onReturnPressed", "Keys.onEnterPressed", "Keys.onSpacePressed",
            "Keys.onLeftPressed", "Keys.onRightPressed", "Key_Up", "Key_Down",
            "Accessible.role: Accessible.PageTab", "Accessible.role: Accessible.Dialog",
            "Dialog.Cancel", "Accessible.name: \"Profile name\"",
        ],
        "pages/SettingsPage.qml": [
            "Keys.onEscapePressed", "Keys.onReturnPressed", "Keys.onEnterPressed",
            "Keys.onSpacePressed", "Accessible.role: Accessible.Button",
            "Accessible.onPressAction", "Accessible.role: Accessible.Dialog",
            "resetCancelButton.forceActiveFocus", "Key_Home", "Key_End",
        ],
        "pages/DiagnosticsPage.qml": [
            "Accessible.name: \"Diagnostics report\"",
            "Accessible.role: Accessible.EditableText",
            "activeFocusOnTab: true",
        ],
    }
    for rel, tokens in contracts.items():
        source = _text(rel)
        for token in tokens:
            assert token in source, (rel, token)


def test_settings_files_label_controls_and_reduce_motion_setting():
    expectations = {
        "settings/GeneralSettings.qml": [
            "configKey: \"reduce_motion\"", "objectName: \"reduceMotionSwitch\"",
            "Accessible.name: \"Reduce motion\"",
            "Accessible.name: \"Anki host\"", "Accessible.name: \"Anki deck\"",
            "Accessible.name: \"Anki note type\"", "Accessible.name: \"TTS voice\"",
            "Accessible.name: \"Local dictionary path\"",
            "Accessible.role: Accessible.RadioButton",
        ],
        "settings/AdvancedSettings.qml": [
            "Accessible.name: \"LunaHook directory\"",
            "Accessible.name: \"Textractor directory\"",
            "Accessible.name: \"WebSocket hook URL\"",
        ],
        "settings/CaptureSettings.qml": [
            "Accessible.description: \"Pin a game window with the desktop portal\"",
            "Accessible.description: \"Remove the pinned window or monitor\"",
        ],
        "settings/HotkeySettings.qml": [
            "Accessible.name: \"Compositor shortcut snippet\"",
            "accessibleLabel: modelData.label", "label: accessibleLabel",
        ],
        "settings/OcrSettings.qml": [
            "Accessible.name: \"Pre-translation replace rules\"",
            "label: \"OCR.space API key\"", "label: \"Google Cloud Vision key\"",
        ],
        "settings/OverlaySettings.qml": [
            "Accessible.name: \"Overlay text color\"",
            "Accessible.name: \"Overlay source color\"",
            "Accessible.name: \"Overlay plate color\"",
            "Accessible.name: \"Overlay edge color\"",
            "Accessible.name: \"Region edge color\"",
        ],
        "settings/TranslationSettings.qml": [
            "Accessible.name: \"Provider type\"", "Accessible.name: \"Provider name\"",
            "Accessible.name: \"Global game context\"",
            "Accessible.name: \"Global glossary\"",
            "Accessible.name: \"LLM system prompt\"",
        ],
    }
    for rel, tokens in expectations.items():
        source = _text(rel)
        for token in tokens:
            assert token in source, (rel, token)

    # All enumerated settings files must at least be valid, present surfaces
    # (settings controls inherit AppButton/AppSwitch/AppComboBox roles).
    for rel in ENUMERATED_FILES:
        if rel.startswith("settings/"):
            assert "Accessible" in _text(rel) or "AppButton" in _text(rel), rel


def test_reduced_motion_is_wired_through_every_animation():
    qml = _qml_dir()
    raw_duration = re.compile(r"duration\s*:\s*\d")
    animated: list[Path] = []
    for path in qml.rglob("*.qml"):
        source = path.read_text(encoding="utf-8")
        assert not raw_duration.search(source), (
            f"raw animation duration in {path.relative_to(qml)}; "
            "use Colors.motionDuration(...)")
        if re.search(r"\b(Behavior\s+on|ColorAnimation|NumberAnimation)\b", source):
            animated.append(path)
            assert "Colors.motionDuration(" in source, (
                f"{path.relative_to(qml)} animates without reduced-motion helper")
    assert animated

    main = _text("Main.qml")
    assert "Colors.setReducedMotion(!!App.settings.values.reduce_motion)" in main
    assert "target: App.settings" in main
    general = _text("settings/GeneralSettings.qml")
    assert 'configKey: "reduce_motion"' in general

    # Pulsing indicators stop when reduced motion is on.
    for rel in ("components/StatusDot.qml", "components/SignalChainCard.qml"):
        assert "Colors.reducedMotion" in _text(rel), rel


def test_reduced_motion_theme_toggle_env_and_config_roundtrip(
        qapp, tmp_path, monkeypatch):
    from crescent import config as config_module
    from crescent.config import AppConfig
    from crescent.ui.theme import Colors

    monkeypatch.delenv("CRESCENT_REDUCE_MOTION", raising=False)
    colors = Colors()
    assert colors.reducedMotion is False
    assert colors.envReducedMotion is False
    assert colors.motionDuration(120) == 120
    changes = []
    colors.changed.connect(lambda: changes.append(True))
    colors.setReducedMotion(True)
    assert colors.reducedMotion is True
    assert colors.motionDuration(120) == 0
    assert colors.motionDuration(0) == 0
    assert changes
    colors.setReducedMotion(False)
    assert colors.reducedMotion is False
    assert colors.motionDuration(120) == 120

    for truthy in ("1", "true", "TRUE", "yes", "on"):
        monkeypatch.setenv("CRESCENT_REDUCE_MOTION", truthy)
        env_colors = Colors()
        assert env_colors.reducedMotion is True, truthy
        assert env_colors.envReducedMotion is True, truthy
        assert env_colors.motionDuration(160) == 0
        # A user turn-off cannot override the explicit environment request.
        env_colors.setReducedMotion(False)
        assert env_colors.reducedMotion is True

    for falsy in ("", "0", "false", "off"):
        monkeypatch.setenv("CRESCENT_REDUCE_MOTION", falsy)
        assert Colors().reducedMotion is False, falsy

    monkeypatch.setattr(config_module, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config_module, "profiles_dir", lambda: tmp_path / "profiles")
    assert AppConfig().reduce_motion is False
    cfg = AppConfig(reduce_motion=True)
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.reduce_motion is True
    assert AppConfig.from_dict({"reduce_motion": True}).reduce_motion is True


def test_reduce_motion_setting_flows_through_settings_draft(
        qapp, tmp_path, monkeypatch):
    from crescent.config import AppConfig
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("CRESCENT_REDUCE_MOTION", raising=False)
    controller = AppController(headless=True)
    controller.processRequested.disconnect()
    try:
        assert controller.settings.values["reduce_motion"] is False
        assert controller.settings.defaults["reduce_motion"] is False
        controller.settings.setValue("reduce_motion", True)
        assert controller.settings.values["reduce_motion"] is True
        assert controller.settings.dirty
        controller.saveSettings()
        assert AppConfig.load().reduce_motion is True
        controller.revertSettings()
        assert controller.settings.values["reduce_motion"] is True
        controller.settings.resetValue("reduce_motion")
        assert controller.settings.values["reduce_motion"] is False
    finally:
        controller.shutdown()
        qapp.processEvents()


