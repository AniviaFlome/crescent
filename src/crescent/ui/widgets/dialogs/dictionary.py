"""Dictionary lookup popout dialog."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)

from ..components.buttons import AppButton


class DictionaryDialog(QDialog):
    """Offline/online dictionary lookup popout."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("dictionaryPanel")
        self.setWindowTitle(self.tr("Dictionary"))
        self.resize(440, 360)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        row = QHBoxLayout()
        self._query = QLineEdit()
        self._query.setPlaceholderText(self.tr("Search word or phrase…"))
        self._query.returnPressed.connect(self._lookup)
        row.addWidget(self._query, 1)
        go = AppButton(self.tr("Look up"), variant="primary", compact=True, colors=controller.colors)
        go.clicked.connect(self._lookup)
        row.addWidget(go)
        root.addLayout(row)

        self._output = QPlainTextEdit()
        self._output.setReadOnly(True)
        root.addWidget(self._output, 1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = AppButton(self.tr("Close"), variant="ghost", compact=True, colors=controller.colors)
        close_btn.clicked.connect(self._close_panel)
        close_row.addWidget(close_btn)
        root.addLayout(close_row)

        controller.stateChanged.connect(self.refresh)

    def _lookup(self) -> None:
        word = self._query.text().strip()
        fn = getattr(self._ctrl, "lookupWord", None)
        if callable(fn) and word:
            fn(word)

    def refresh(self) -> None:
        res = getattr(self._ctrl, "dictionaryResults", None) or ""
        if isinstance(res, list):
            lines = [str(item) for item in res]
            self._output.setPlainText("\n\n".join(lines))
        elif res:
            self._output.setPlainText(str(res))

    def _close_panel(self) -> None:
        fn = getattr(self._ctrl, "closeDictionaryPanel", None)
        if callable(fn):
            fn()
        self.hide()

    def closeEvent(self, event) -> None:
        fn = getattr(self._ctrl, "closeDictionaryPanel", None)
        if callable(fn):
            fn()
        super().closeEvent(event)
