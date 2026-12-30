"""Live capture preview widget with scaled OCR bounding-box overlay."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ...icons import capture_pixmap


class CapturePreviewWidget(QWidget):
    """Displays the latest captured frame and optional OCR box layer."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("ocrBoxLayer")
        self.setMinimumHeight(130)
        self.setMaximumHeight(200)
        self._ctrl.captureImageChanged.connect(self.update)
        self._ctrl.stateChanged.connect(self.update)
        self._ctrl.colors.changed.connect(self.update)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = self._ctrl.colors.colors
        painter.fillRect(self.rect(), QColor(c["crust"]))
        painter.setPen(QPen(QColor(c["border"]), 1.0))
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 6, 6)

        pm = capture_pixmap(self._ctrl)
        if pm.isNull():
            painter.setPen(QColor(c["textMuted"]))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.tr("No capture yet"))
            painter.end()
            return

        scaled = pm.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        ox = (self.width() - scaled.width()) / 2.0
        oy = (self.height() - scaled.height()) / 2.0
        painter.drawPixmap(int(ox), int(oy), scaled)

        # Draw OCR bounding boxes when enabled.
        show_boxes = bool(self._ctrl.settings.values.get("show_ocr_boxes", True))
        boxes = getattr(self._ctrl, "ocrBoxes", None) or []
        if show_boxes and boxes and pm.width() > 0 and pm.height() > 0:
            sx = scaled.width() / float(pm.width())
            sy = scaled.height() / float(pm.height())
            accent = QColor(c["accent"])
            fill = QColor(accent)
            fill.setAlpha(45)
            painter.setPen(QPen(accent, 1.4))
            painter.setBrush(fill)
            for box in boxes:
                try:
                    if isinstance(box, dict):
                        x, y = float(box.get("x", 0)), float(box.get("y", 0))
                        w, h = float(box.get("w", 0)), float(box.get("h", 0))
                        # Normalized coordinates (0..1) or pixel coordinates.
                        if w <= 1.0 and h <= 1.0 and x <= 1.0 and y <= 1.0:
                            r = QRectF(ox + x * scaled.width(), oy + y * scaled.height(),
                                       w * scaled.width(), h * scaled.height())
                        else:
                            r = QRectF(ox + x * sx, oy + y * sy, w * sx, h * sy)
                        painter.drawRect(r)
                except Exception:
                    continue
        painter.end()
