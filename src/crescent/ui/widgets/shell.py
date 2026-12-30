"""UiShell coordinates FloatingReaderWindow, ControlWindow, dialogs, and QSS theme."""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QApplication

from .components.smooth_scroll import SmoothScrollFilter
from .control_window import ControlWindow
from .floating_reader import FloatingReaderWindow
from .stylesheet import build_stylesheet


class UiShell(QObject):
    """Owns the Qt Widgets hybrid shell and reacts to AppController signals."""

    def __init__(self, controller, app: QApplication | None = None, *, gui_mode: bool = True):
        super().__init__(controller)
        self._ctrl = controller
        self._app = app
        self._gui_mode = gui_mode
        self._last_qss = ""
        self._compact_active = bool((controller.settings.values or {}).get("ui_start_compact", True))
        self._smooth_scroll = SmoothScrollFilter(self)
        if self._app is not None:
            self._app.installEventFilter(self._smooth_scroll)

        self.apply_theme()
        controller.colors.changed.connect(self.apply_theme)

        self.reader = FloatingReaderWindow(controller)
        self.control = ControlWindow(controller)

        self.reader.expandRequested.connect(self.show_control)
        self.reader.hookThreadsRequested.connect(self.show_hook_threads)
        self.control.compactRequested.connect(self.show_reader)
        self.control.paletteRequested.connect(self.show_command_palette)
        self.control.hookThreadsRequested.connect(self.show_hook_threads)

        # Shared dialogs (created lazily)
        self._palette_dlg = None
        self._quick_dlg = None
        self._hook_dlg = None
        self._dict_dlg = None
        self._overlay_dlg = None
        self._onboarding_dlg = None

        controller.activateRequested.connect(self.activate_active_window)
        controller.minimizeRequested.connect(self.minimize_active_window)
        controller.toggleWindowRequested.connect(self.toggle_active_window)
        controller.stateChanged.connect(self._sync_dialogs)

        if self._gui_mode:
            if controller.startMinimized:
                if controller.trayAvailable:
                    self.reader.hide()
                    self.control.hide()
                else:
                    self.active_window().showMinimized()
            elif self._compact_active:
                self._ctrl.setOverlaySuppressed(True)
                self.reader.prepare_for_floating_map()
                self.reader.show()
            else:
                self._ctrl.setOverlaySuppressed(False)
                self.control.show()
            if getattr(controller, "onboardingVisible", False):
                self.show_onboarding()

    def apply_theme(self) -> None:
        if self._app is None:
            return
        qss = build_stylesheet(self._ctrl.colors)
        if qss != self._last_qss:
            self._last_qss = qss
            self._app.setStyleSheet(qss)

    def active_window(self):
        return self.reader if self._compact_active else self.control

    def show_reader(self) -> None:
        self._compact_active = True
        self._ctrl.setOverlaySuppressed(True)
        # Show the target window before hiding the previous one so Wayland
        # compositors and Qt's window lifecycle never drop the swap.
        self.reader.prepare_for_floating_map()
        self.reader.showNormal()
        self.reader.raise_()
        self.reader.activateWindow()
        self.reader._toolbar.show()
        self.reader.update()
        self.control.hide()

    def show_control(self, page: int | None = None) -> None:
        self._compact_active = False
        self._ctrl.setOverlaySuppressed(False)
        if page is not None:
            self._ctrl.setCurrentPage(int(page))
        self.control.ensure_page_loaded(int(self._ctrl.currentPage))
        self.control.showNormal()
        self.control.raise_()
        self.control.activateWindow()
        self.reader.hide()

    def activate_active_window(self) -> None:
        win = self.active_window()
        if self._compact_active:
            self._ctrl.setOverlaySuppressed(True)
            if not win.isVisible() or (win.windowState() & Qt.WindowState.WindowMinimized):
                self.reader.prepare_for_floating_map()
        if win.windowState() & Qt.WindowState.WindowMinimized:
            win.showNormal()
        else:
            win.show()
        win.raise_()
        win.activateWindow()

    def minimize_active_window(self) -> None:
        win = self.active_window()
        if self._compact_active:
            self._ctrl.setOverlaySuppressed(False)
        if self._ctrl.trayAvailable:
            win.hide()
        else:
            win.showMinimized()

    def toggle_active_window(self) -> None:
        win = self.active_window()
        if win.isVisible() and not (win.windowState() & Qt.WindowState.WindowMinimized):
            if self._compact_active:
                self._ctrl.setOverlaySuppressed(False)
            win.hide()
        else:
            self.activate_active_window()

    def _sync_dialogs(self) -> None:
        if getattr(self._ctrl, "quickTranslateVisible", False):
            self.show_quick_translate()
        elif self._quick_dlg is not None and self._quick_dlg.isVisible():
            self._quick_dlg.hide()

        if getattr(self._ctrl, "dictionaryPanelVisible", False):
            self.show_dictionary()
        elif self._dict_dlg is not None and self._dict_dlg.isVisible():
            self._dict_dlg.hide()

        if getattr(self._ctrl, "overlayQuickControlsVisible", False):
            self.show_overlay_quick()
        elif self._overlay_dlg is not None and self._overlay_dlg.isVisible():
            self._overlay_dlg.hide()

    def show_command_palette(self) -> None:
        from .dialogs.command_palette import CommandPaletteDialog

        if self._palette_dlg is None:
            self._palette_dlg = CommandPaletteDialog(
                self._ctrl, self.control, on_show_reader=self.show_reader
            )
        self._palette_dlg.refresh()
        self._palette_dlg.show()
        self._palette_dlg.raise_()
        self._palette_dlg.activateWindow()

    def show_quick_translate(self) -> None:
        from .dialogs.quick_translate import QuickTranslateDialog

        if self._quick_dlg is None:
            self._quick_dlg = QuickTranslateDialog(self._ctrl, self.active_window())
        self._quick_dlg.show()
        self._quick_dlg.raise_()
        self._quick_dlg.activateWindow()

    def show_hook_threads(self) -> None:
        from .dialogs.hook_threads import HookThreadDialog

        if self._hook_dlg is None:
            self._hook_dlg = HookThreadDialog(self._ctrl, self.active_window())
        self._hook_dlg.refresh()
        self._hook_dlg.show()
        self._hook_dlg.raise_()
        self._hook_dlg.activateWindow()

    def show_dictionary(self) -> None:
        from .dialogs.dictionary import DictionaryDialog

        if self._dict_dlg is None:
            self._dict_dlg = DictionaryDialog(self._ctrl, self.active_window())
        self._dict_dlg.refresh()
        self._dict_dlg.show()
        self._dict_dlg.raise_()
        self._dict_dlg.activateWindow()

    def show_overlay_quick(self) -> None:
        from .dialogs.overlay_quick import OverlayQuickDialog

        if self._overlay_dlg is None:
            self._overlay_dlg = OverlayQuickDialog(self._ctrl, self.active_window())
        self._overlay_dlg.refresh()
        self._overlay_dlg.show()
        self._overlay_dlg.raise_()
        self._overlay_dlg.activateWindow()

    def show_onboarding(self) -> None:
        from .dialogs.onboarding import OnboardingDialog

        if self._onboarding_dlg is None:
            self._onboarding_dlg = OnboardingDialog(self._ctrl, self.active_window())
        self._onboarding_dlg.refresh()
        self._onboarding_dlg.show()
        self._onboarding_dlg.raise_()
        self._onboarding_dlg.activateWindow()

    def close_all(self) -> None:
        self._smooth_scroll.stop_all()
        if self._app is not None:
            self._app.removeEventFilter(self._smooth_scroll)
        for dlg in (
            self._palette_dlg,
            self._quick_dlg,
            self._hook_dlg,
            self._dict_dlg,
            self._overlay_dlg,
            self._onboarding_dlg,
        ):
            if dlg is not None:
                dlg.close()
        self.reader.close()
        self.control.close()
