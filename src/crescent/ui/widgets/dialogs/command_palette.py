"""Keyboard-driven Command Palette dialog (Ctrl+K)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)


class CommandPaletteDialog(QDialog):
    """Filterable action launcher preserving objectName='commandPalette'."""

    def __init__(self, controller, parent=None, *, on_show_reader=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("commandPalette")
        self.setWindowTitle(self.tr("Command Palette"))
        self.setModal(True)
        self.resize(460, 340)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        self._search = QLineEdit()
        self._search.setPlaceholderText(self.tr("Type a command…"))
        self._search.textChanged.connect(self.refresh)
        self._search.returnPressed.connect(self._run_current)
        root.addWidget(self._search)

        self._list = QListWidget()
        self._list.itemActivated.connect(self._run_item)
        self._list.itemClicked.connect(self._run_item)
        root.addWidget(self._list, 1)

        self._actions = [
            ("Start / Pause translating", controller.togglePause),
            ("Capture once", controller.ocrOnce),
            ("Pick dialogue region", controller.pickRegion),
            ("Toggle GTK overlay", controller.toggleOverlay),
            ("Translate clipboard", controller.readClipboard),
            ("Quick translate…", controller.openQuickTranslate),
            ("Dictionary lookup…", controller.openDictionaryPanel),
            ("Overlay quick controls…", controller.openOverlayQuickControls),
            ("Go to Console", lambda: controller.setCurrentPage(0)),
            ("Go to Profiles & Hooks", lambda: controller.setCurrentPage(1)),
            ("Go to History", lambda: controller.setCurrentPage(2)),
            ("Go to Settings", lambda: controller.setCurrentPage(3)),
            ("Go to Diagnostics", lambda: controller.setCurrentPage(4)),
            ("Clear session context", controller.clearContext),
            ("Minimize window", controller.minimizeWindow),
        ]
        if callable(on_show_reader):
            self._actions.insert(0, ("Switch to floating reader", on_show_reader))
        self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._search.clear()
        self._search.setFocus()
        self.refresh()

    def refresh(self) -> None:
        q = self._search.text().strip().lower()
        self._list.clear()
        for label, fn in self._actions:
            if q and q not in label.lower():
                continue
            item = QListWidgetItem(self.tr(label))
            item.setData(Qt.ItemDataRole.UserRole, fn)
            self._list.addItem(item)
        if self._list.count() > 0:
            self._list.setCurrentRow(0)

    def _run_current(self) -> None:
        item = self._list.currentItem()
        if item is not None:
            self._run_item(item)

    def _run_item(self, item: QListWidgetItem) -> None:
        fn = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
        if callable(fn):
            fn()
