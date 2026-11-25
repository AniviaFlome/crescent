"""System tray (StatusNotifierItem) integration.

Wayland has no portable minimize request: ``QWindow.showMinimized()`` is
a hint some tiling compositors ignore. Minimize-to-tray works the way
Vesktop does it — hide the window and keep a tray item — and does not
involve the compositor at all. It only needs a StatusNotifierWatcher
(waybar/quickshell/KDE/GNOME AppIndicator). When none exists the QML
shell falls back to ``showMinimized()``.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon


class TrayIcon(QObject):
    def __init__(self, controller, icon_path: Path,
                 available: bool | None = None, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.available = (QSystemTrayIcon.isSystemTrayAvailable()
                          if available is None else bool(available))
        self._tray: QSystemTrayIcon | None = None
        self._menu: QMenu | None = None
        # QML reads App.trayAvailable to choose hide() vs showMinimized().
        controller.setTrayAvailable(self.available)
        if not self.available:
            return

        icon = QIcon(str(icon_path))
        if icon.isNull():
            icon = QIcon.fromTheme("applications-utilities")
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("Crescent — OCR translator")

        menu = QMenu()
        self._menu = menu
        self._status_action = menu.addAction("Crescent")
        self._status_action.setEnabled(False)
        menu.addSeparator()
        toggle = menu.addAction("Show / hide window")
        toggle.triggered.connect(lambda: controller.toggleWindow())
        menu.addSeparator()
        menu.addAction("Capture once").triggered.connect(
            lambda: controller.ocrOnce())
        self._pause_action = menu.addAction("Start translating")
        self._pause_action.triggered.connect(lambda: controller.togglePause())
        self._overlay_action = menu.addAction("Show overlay")
        self._overlay_action.triggered.connect(lambda: controller.toggleOverlay())
        menu.addSeparator()
        menu.addAction("Quit Crescent").triggered.connect(self._quit)

        menu.aboutToShow.connect(self._sync_menu)
        try:
            controller.stateChanged.connect(self._sync_menu)
        except Exception:
            pass

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_activated)
        self._tray = tray
        self._sync_menu()
        tray.show()

    def _sync_menu(self) -> None:
        ctrl = self.controller
        try:
            running = bool(ctrl.running)
            profile = str(getattr(ctrl, "activeProfile", "default") or "default")
            state_str = "Running" if running else "Paused"
            self._status_action.setText(f"Profile: {profile} · {state_str}")
            self._pause_action.setText("Pause" if running else "Start translating")
            ov_vis = bool(getattr(ctrl, "overlayVisible", False))
            has_line = bool(getattr(ctrl, "lastDst", "") or getattr(ctrl, "lastSrc", ""))
            self._overlay_action.setText("Hide overlay" if ov_vis else "Show overlay")
            self._overlay_action.setEnabled(ov_vis or has_line)
            if self._tray is not None:
                self._tray.setToolTip(f"Crescent — {profile} ({state_str})")
        except Exception:
            pass

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.controller.toggleWindow()

    def _quit(self) -> None:
        if hasattr(self.controller, "quitApp"):
            self.controller.quitApp()
            return
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def hide(self) -> None:
        if self._tray is not None:
            self._tray.hide()
