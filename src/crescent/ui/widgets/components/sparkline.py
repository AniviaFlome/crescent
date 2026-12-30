"""QPainter rolling latency sparkline for Console telemetry."""
from __future__ import annotations

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


class SparklineWidget(QWidget):
    """Minimal monochrome/accent sparkline plot of numeric samples."""

    def __init__(self, *, colors=None, parent=None):
        super().__init__(parent)
        self._colors = colors
        self._values: list[float] = []
        self.setMinimumHeight(34)
        self.setMaximumHeight(44)
        if colors is not None:
            colors.changed.connect(self.update)

    def set_values(self, values) -> None:
        self._values = [float(v) for v in (values or []) if v is not None]
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._colors is not None:
            c = self._colors.colors
            line_col = QColor(c["accent"])
            grid_col = QColor(c["divider"])
        else:
            line_col = QColor("#e9a13b")
            grid_col = QColor("#26262c")

        w = float(self.width())
        h = float(self.height())
        painter.setPen(QPen(grid_col, 1.0))
        painter.drawLine(QPointF(0, h - 1), QPointF(w, h - 1))

        vals = self._values
        if len(vals) >= 2:
            lo = min(vals)
            hi = max(vals)
            span = max(1.0, hi - lo)
            step = (w - 4.0) / (len(vals) - 1)
            path = QPainterPath()
            for i, v in enumerate(vals):
                x = 2.0 + i * step
                y = (h - 4.0) - ((v - lo) / span) * (h - 8.0)
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            painter.setPen(QPen(line_col, 1.6))
            painter.drawPath(path)
        painter.end()
