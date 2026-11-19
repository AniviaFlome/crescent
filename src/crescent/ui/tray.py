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
        toggle = menu.addAction("Show / hide window")
        toggle.triggered.connect(lambda: controller.toggleWindow())
        menu.addSeparator()
        menu.addAction("Capture once").triggered.connect(
            lambda: controller.ocrOnce())
        menu.addAction("Pause / resume").triggered.connect(
            lambda: controller.togglePause())
        menu.addAction("Show / hide overlay").triggered.connect(
            lambda: controller.toggleOverlay())
        menu.addSeparator()
        menu.addAction("Quit Crescent").triggered.connect(self._quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_activated)
        tray.show()
        self._tray = tray

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.controller.toggleWindow()

    def _quit(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def hide(self) -> None:
        if self._tray is not None:
            self._tray.hide()
