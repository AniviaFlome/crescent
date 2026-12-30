"""Expanded Control Window hosting HeaderBar, NavigationSidebar, lazy pages, and StatusBar."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .components.toast import ToastHost
from .header_bar import HeaderBar
from .sidebar import NavigationSidebar
from .status_bar import StatusBar


class ControlWindow(QMainWindow):
    """Full 1180x780 control center expanded from the Floating Reader."""

    compactRequested = Signal()
    paletteRequested = Signal()
    hookThreadsRequested = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self._clear_next_focus = False
        self.setObjectName("controlWindow")
        self.resize(1180, 780)
        self.setMinimumSize(960, 640)
        self.setAcceptDrops(True)

        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = HeaderBar(controller, central)
        self.header.compactRequested.connect(self.compactRequested.emit)
        root.addWidget(self.header)

        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)

        self.sidebar = NavigationSidebar(controller, central)
        middle.addWidget(self.sidebar)

        self.stack = QStackedWidget(central)
        self.stack.setObjectName("pageStack")
        self._pages: dict[int, QWidget] = {}
        self._placeholders: list[QWidget] = []
        for _ in range(5):
            ph = QWidget()
            self._placeholders.append(ph)
            self.stack.addWidget(ph)
        middle.addWidget(self.stack, 1)

        root.addLayout(middle, 1)

        self.status_bar = StatusBar(controller, central)
        root.addWidget(self.status_bar)

        self.toast = ToastHost(central)
        self.toast.setGeometry(central.rect())

        self._install_shortcuts()
        self._ctrl.stateChanged.connect(self._sync_page)
        self._ctrl.toastRequested.connect(self.toast.show_message)
        self._sync_page()

    def _create_page(self, idx: int) -> QWidget:
        if idx == 0:
            from .pages.console_page import ConsolePage

            page = ConsolePage(self._ctrl)
            page.hookThreadsRequested.connect(self.hookThreadsRequested.emit)
            return page
        if idx == 1:
            from .pages.profiles_page import ProfilesPage

            return ProfilesPage(self._ctrl)
        if idx == 2:
            from .pages.history_page import HistoryPage

            return HistoryPage(self._ctrl)
        if idx == 3:
            from .pages.settings_page import SettingsPage

            return SettingsPage(self._ctrl)
        from .pages.diagnostics_page import DiagnosticsPage

        return DiagnosticsPage(self._ctrl)

    def ensure_page_loaded(self, idx: int) -> QWidget:
        idx = max(0, min(4, int(idx)))
        if idx not in self._pages:
            widget = self._create_page(idx)
            old = self._placeholders[idx]
            self.stack.removeWidget(old)
            old.deleteLater()
            self.stack.insertWidget(idx, widget)
            self._pages[idx] = widget
        return self._pages[idx]

    def _sync_page(self) -> None:
        idx = max(0, min(4, int(self._ctrl.currentPage)))
        self.ensure_page_loaded(idx)
        self.stack.setCurrentIndex(idx)
        self.setWindowTitle(f"{self.tr('Crescent — ')}{self._ctrl.activeProfile}")

    def _install_shortcuts(self) -> None:
        def bind(seq: str, fn) -> QShortcut:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(fn)
            return sc

        sc_map = self._ctrl.shortcuts or {}
        self._shortcuts = [
            bind(str(sc_map.get("capture") or "F8"), self._ctrl.triggerCapture),
            bind(str(sc_map.get("pause") or "F9"), self._ctrl.togglePause),
            bind(str(sc_map.get("overlay") or "F10"), self._ctrl.toggleOverlay),
            bind(str(sc_map.get("region") or "F7"), self._ctrl.pickRegion),
            bind(str(sc_map.get("palette") or "Ctrl+K"), self.paletteRequested.emit),
            bind(str(sc_map.get("minimize") or "Ctrl+M"), self._ctrl.minimizeWindow),
            bind("Ctrl+Shift+M", self.compactRequested.emit),
        ]

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._clear_next_focus = True
        QTimer.singleShot(0, self._clear_initial_focus)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and self._clear_next_focus
        ):
            self._clear_next_focus = False
            QTimer.singleShot(0, self._clear_initial_focus)

    def _clear_initial_focus(self) -> None:
        fw = self.focusWidget()
        if fw is not None:
            fw.clearFocus()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.centralWidget() is not None:
            self.toast.setGeometry(self.centralWidget().rect())

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if urls:
            self._ctrl.handleDroppedUrls(urls)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def closeEvent(self, event) -> None:
        if getattr(self._ctrl, "closeToTray", False) and getattr(self._ctrl, "trayAvailable", False):
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
        self._ctrl.quitApp()
