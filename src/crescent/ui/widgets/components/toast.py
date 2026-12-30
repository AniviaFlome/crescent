"""Non-blocking toast notification overlay inside a top-level window."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget


class ToastHost(QWidget):
    """Displays transient pill notifications centered near the bottom edge."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._toast = QFrame(self)
        self._toast.setProperty("role", "toast")
        row = QHBoxLayout(self._toast)
        row.setContentsMargins(14, 8, 14, 8)
        self._label = QLabel("")
        self._label.setWordWrap(True)
        row.addWidget(self._label)
        self._toast.hide()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._toast.hide)

    def show_message(self, message: str, duration_ms: int = 2600) -> None:
        text = str(message or "").strip()
        if not text:
            return
        self._label.setText(text)
        self._toast.adjustSize()
        self._reposition()
        self._toast.show()
        self._toast.raise_()
        self._timer.start(max(800, int(duration_ms)))

    def _reposition(self) -> None:
        max_w = max(200, min(460, self.width() - 48))
        self._label.setMaximumWidth(max_w - 28)
        self._toast.adjustSize()
        x = (self.width() - self._toast.width()) // 2
        y = max(12, self.height() - self._toast.height() - 40)
        self._toast.move(x, y)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._toast.isVisible():
            self._reposition()
