"""Load the real Qt Widgets shell offscreen and exercise reader, pages, dialogs, and goldens."""
from __future__ import annotations

import os
from pathlib import Path


def _golden_dir() -> Path:
    return Path(__file__).parent / "golden"


def _save_or_check_golden(widget, name: str) -> None:
    update = os.environ.get("CRESCENT_UPDATE_GOLDENS") == "1"
    target = _golden_dir() / f"{name}.png"
    pixmap = widget.grab()
    assert pixmap is not None and not pixmap.isNull(), f"Failed to grab {name}"
    if update or not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        assert pixmap.save(str(target)), f"Failed to save golden {target}"
        return
    # Soft geometry & size sanity against committed golden.
    from PySide6.QtGui import QImage

    ref = QImage(str(target))
    assert not ref.isNull(), f"Invalid golden image {target}"
    assert pixmap.size() == ref.size(), f"Size mismatch for {name}: {pixmap.size()} vs {ref.size()}"


def test_qt_widgets_shell_loads_and_switches(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QWidget

    from crescent.ui.controller import AppController
    from crescent.ui.theme import load_fonts
    from crescent.ui.widgets.shell import UiShell

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    load_fonts()

    controller = AppController(headless=True)
    controller.processRequested.disconnect()
    controller.colors.setFlavor("graphite")
    controller.colors.setAccent("amber")
    controller.colors.setFontFamily("Inter")
    controller.colors.setMonoFamily("JetBrains Mono")
    controller.colors.setDisplayFamily("Space Grotesk")

    shell = UiShell(controller, app=qapp, gui_mode=False)
    try:
        # 1. Floating Reader checks
        shell.show_reader()
        qapp.processEvents()
        reader = shell.reader
        from PySide6.QtCore import Qt

        assert reader.isVisible()
        assert reader.windowTitle() == "Crescent Reader"
        assert reader.windowFlags() & Qt.WindowType.Dialog
        assert reader.windowFlags() & Qt.WindowType.FramelessWindowHint
        # Initial map uses fixed size (min == max) so tiling WMs auto-float,
        # then unlocks free resizing shortly after mapping.
        from PySide6.QtCore import QSize

        reader.prepare_for_floating_map()
        assert reader._awaiting_float_map is True
        assert reader.minimumSize() == reader.maximumSize()
        reader._on_surface_painted()
        assert reader._awaiting_float_map is False
        reader._unlock_resize()
        assert reader.minimumSize() == QSize(360, 112)
        assert reader.maximumSize().width() > 10000
        assert reader.findChild(QWidget, "readerToolbar") is not None
        assert reader.findChild(QWidget, "readerStartButton") is not None
        assert reader.findChild(QWidget, "readerCaptureOnceButton") is not None
        assert reader.findChild(QWidget, "readerPickRegionButton") is not None
        assert reader.findChild(QWidget, "readerToggleSourceButton") is not None
        assert reader.findChild(QWidget, "readerLockToolbarButton") is not None
        assert reader.findChild(QWidget, "readerExpandButton") is not None
        assert reader.findChild(QWidget, "readerSourceText") is not None
        assert reader.findChild(QWidget, "readerTranslationText") is not None

        # Source text toggle syncs live_show_source & overlay_mode without
        # rebuilding the toolbar or resetting window flags.
        src_btn = reader.findChild(QWidget, "readerToggleSourceButton")
        orig_flags = reader.windowFlags()
        orig_order_ref = reader._applied_toolbar_order
        src_btn.click()
        qapp.processEvents()
        assert controller.settings.values["live_show_source"] is False
        assert controller.settings.values["overlay_mode"] == "translation"
        assert reader.windowFlags() == orig_flags
        assert reader._applied_toolbar_order is orig_order_ref
        src_btn.click()
        qapp.processEvents()
        assert controller.settings.values["live_show_source"] is True
        assert controller.settings.values["overlay_mode"] == "bilingual"

        # Toolbar auto-hide & lock work without relying on QCursor.pos().
        lock_btn = reader.findChild(QWidget, "readerLockToolbarButton")
        reader._hovered = False
        reader._menu_open = False
        reader._auto_hide_toolbar()
        assert not reader._toolbar.isVisible()
        lock_btn.click()
        qapp.processEvents()
        assert controller.settings.values["reader_toolbar_locked"] is True
        assert reader._toolbar.isVisible()
        reader._hovered = False
        reader._auto_hide_toolbar()
        assert reader._toolbar.isVisible()
        lock_btn.click()
        qapp.processEvents()
        assert controller.settings.values["reader_toolbar_locked"] is False
        assert not reader._toolbar.isVisible()

        # Overlay suppression while reader is open + manual toggle override.
        class _FakeOverlay:
            def __init__(self):
                self.shown = []
                self.hidden = 0

            def show_text(self, src, dst, prov):
                self.shown.append((src, dst, prov))

            def hide(self):
                self.hidden += 1

        fake_ov = _FakeOverlay()
        controller.overlay = fake_ov
        controller._overlay_text("src line", "dst line", "google")
        assert fake_ov.shown == []
        assert controller.overlayVisible is False
        controller.toggleOverlay()
        assert fake_ov.shown == [("src line", "dst line", "google")]
        assert controller.overlayVisible is True
        controller.toggleOverlay()
        assert fake_ov.hidden >= 1
        assert controller.overlayVisible is False
        controller.overlay = None

        reader.resize(620, 180)
        qapp.processEvents()
        _save_or_check_golden(reader, "reader")

        # Round-trip: reader -> Control Window (History) -> back to reader.
        shell.show_control(2)
        qapp.processEvents()
        assert shell.control.isVisible()
        assert not reader.isVisible()
        assert controller._overlay_suppressed_by_reader is False
        shell.show_reader()
        qapp.processEvents()
        assert reader.isVisible()
        assert not shell.control.isVisible()
        assert controller._overlay_suppressed_by_reader is True

        # 2. Onboarding dialog checks
        shell.show_onboarding()
        qapp.processEvents()
        wiz = shell._onboarding_dlg
        assert wiz is not None and wiz.isVisible()
        assert wiz.findChild(QWidget, "onboardingStepLabel") is not None
        assert wiz.findChild(QWidget, "onboardingNextButton") is not None
        assert wiz.findChild(QWidget, "onboardingBackButton") is not None
        assert wiz.findChild(QWidget, "onboardingSkipButton") is not None
        wiz.hide()

        # 3. Control Window pages across sizes
        for width, height in ((960, 640), (1180, 780), (1440, 900)):
            shell.control.resize(width, height)
            for page in range(5):
                shell.show_control(page)
                qapp.processEvents()
                assert controller.currentPage == page

        # 4. Pinned objectNames
        shell.control.resize(1180, 780)
        shell.show_control(0)
        qapp.processEvents()
        ctrl = shell.control
        for obj_name in (
            "navigationPage0",
            "navigationPage1",
            "navigationPage2",
            "navigationPage3",
            "navigationPage4",
            "livePage",
            "startCaptureButton",
            "captureOnceButton",
            "pickRegionButton",
            "liveSourceText",
            "liveTranslationText",
            "ocrBoxLayer",
            "recentLinesList",
        ):
            assert ctrl.findChild(QWidget, obj_name) is not None, f"Missing objectName: {obj_name}"

        # 5. Capture goldens for pages 0..4
        for page in range(5):
            shell.show_control(page)
            qapp.processEvents()
            _save_or_check_golden(ctrl, f"page{page}")

        # Per-setting reset visually updates the Settings control.
        from PySide6.QtWidgets import QSpinBox

        shell.show_control(3)
        controller.setSettingsPage(0)
        qapp.processEvents()
        settings_page = ctrl._pages[3]
        gen_view = settings_page._views[0]
        hist_row = next(r for r in gen_view._rows if r.reset_key == "history_limit")
        hist_spin = hist_row.findChild(QSpinBox)
        assert hist_spin is not None
        controller.settings.setValue("history_limit", 777)
        qapp.processEvents()
        assert hist_spin.value() == 777
        hist_row.reset_btn.click()
        qapp.processEvents()
        assert hist_spin.value() == controller.settings.defaults["history_limit"]

        # 6. Command palette
        shell.show_command_palette()
        qapp.processEvents()
        assert shell._palette_dlg is not None and shell._palette_dlg.objectName() == "commandPalette"
        shell._palette_dlg.hide()

        # 7. Theme flavors
        for flavor in controller.colors.availableFlavors:
            controller.colors.setFlavor(flavor)
            shell.apply_theme()
            qapp.processEvents()
        controller.colors.setFlavor("graphite")
        controller.colors.setAccent("amber")
        shell.apply_theme()
    finally:
        shell.close_all()
        controller.shutdown()
