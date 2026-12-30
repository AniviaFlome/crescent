"""Accessibility contracts for the Qt Widgets + QSS frontend."""
from __future__ import annotations

from pathlib import Path


def _widgets_dir() -> Path:
    from crescent.ui import app as app_module

    return Path(app_module.__file__).parent / "widgets"


def test_widgets_tree_exists():
    wdir = _widgets_dir()
    for rel in (
        "__init__.py",
        "stylesheet.py",
        "floating_reader.py",
        "header_bar.py",
        "sidebar.py",
        "status_bar.py",
        "control_window.py",
        "shell.py",
        "components/buttons.py",
        "components/controls.py",
        "components/layout.py",
        "components/toast.py",
        "components/sparkline.py",
        "components/capture_preview.py",
        "pages/console_page.py",
        "pages/profiles_page.py",
        "pages/history_page.py",
        "pages/settings_page.py",
        "pages/diagnostics_page.py",
        "settings/__init__.py",
        "dialogs/hook_threads.py",
        "dialogs/quick_translate.py",
        "dialogs/command_palette.py",
        "dialogs/dictionary.py",
        "dialogs/onboarding.py",
        "dialogs/overlay_quick.py",
    ):
        assert (wdir / rel).is_file(), f"Missing widget module: {rel}"


def test_qss_defines_focus_rings_and_states():
    from crescent.ui.theme import Colors
    from crescent.ui.widgets.stylesheet import build_stylesheet

    colors = Colors()
    qss = build_stylesheet(colors)
    assert "focusRing" not in qss  # interpolated hex, not literal key
    assert colors.colors["focusRing"] in qss
    for selector in (
        "QPushButton:hover",
        "QPushButton:focus",
        "QPushButton:pressed",
        "QPushButton:disabled",
        "QToolButton:focus",
        "QLineEdit:focus",
        "QComboBox:focus",
        "QCheckBox:focus",
        "QListView:focus",
    ):
        assert selector in qss, f"Missing QSS state selector: {selector}"


def test_interactive_buttons_and_controls_a11y(qapp):
    from PySide6.QtCore import Qt

    from crescent.ui.theme import Colors
    from crescent.ui.widgets.components import AppButton, IconButton, ToggleSwitch

    colors = Colors()
    btn = AppButton("Start translating", icon_name="play", variant="primary", colors=colors)
    assert btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert btn.accessibleName() == "Start translating"

    ib = IconButton("crop", tooltip="Pick region", colors=colors)
    assert ib.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert ib.accessibleName() == "Pick region"
    assert ib.toolTip() == "Pick region"

    sw = ToggleSwitch(False, colors=colors)
    assert sw.focusPolicy() == Qt.FocusPolicy.StrongFocus
    sw.toggle()
    assert sw.isChecked() is True


def test_reduced_motion_honored_by_colors_and_toggle(qapp):
    from crescent.ui.theme import Colors
    from crescent.ui.widgets.components import ToggleSwitch

    colors = Colors()
    colors.setReducedMotion(True)
    assert colors.reducedMotion is True
    assert colors.motionDuration(150) == 0

    sw = ToggleSwitch(False, colors=colors)
    sw.setChecked(True, emit=True)
    assert sw.isChecked() is True
    assert sw._pos == 1.0  # instant snap with reduced motion


def test_floating_reader_and_sidebar_have_accessible_names(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QToolButton

    from crescent.ui.controller import AppController
    from crescent.ui.widgets.shell import UiShell

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    shell = UiShell(ctrl, app=qapp, gui_mode=False)
    try:
        for obj_name in (
            "readerStartButton",
            "readerCaptureOnceButton",
            "readerPickRegionButton",
            "readerLockToolbarButton",
            "readerExpandButton",
        ):
            w = shell.reader.findChild(QToolButton, obj_name)
            assert w is not None, obj_name
            assert w.accessibleName(), f"Missing accessibleName on {obj_name}"

        for idx in range(5):
            nav = shell.control.findChild(QToolButton, f"navigationPage{idx}")
            assert nav is not None, f"navigationPage{idx}"
            assert nav.accessibleName(), f"Missing accessibleName on navigationPage{idx}"
    finally:
        shell.close_all()
        ctrl.shutdown()
