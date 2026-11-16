"""QML image providers: tinted SVG icons and the live capture preview."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider

_ASSET_DIR = Path(__file__).parent / "assets" / "icons"


class IconProvider(QQuickImageProvider):
    """Serves ``image://icons/<name>`` as a white SVG; QML tints it."""

    def __init__(self):
        super().__init__(QQuickImageProvider.Image)
        self._cache: dict[tuple[str, int, str], QImage] = {}
        self._transparent = QImage(1, 1, QImage.Format_ARGB32_Premultiplied)
        self._transparent.fill(0)

    def requestImage(self, icon_id: str, size: QSize, requested_size: QSize) -> QImage:
        raw = (icon_id or "").strip()
        name, _, query = raw.partition("?")
        name = name.strip()
        color = "#ffffff"
        for part in query.split("&"):
            if part.startswith("color="):
                value = part.split("=", 1)[1].lstrip("#")
                if len(value) >= 6:
                    color = "#" + value[-6:]
        px = 20
        try:
            if requested_size.isValid() and requested_size.width() > 0:
                px = int(requested_size.width())
            elif size.isValid() and size.width() > 0:
                px = int(size.width())
        except Exception:
            pass
        px = max(8, min(128, px))
        key = (name, px, color)
        if key in self._cache:
            return self._cache[key]
        image = self._render(name, px, color)
        self._cache[key] = image
        return image

    def _render(self, name: str, px: int, color: str) -> QImage:
        path = _ASSET_DIR / f"{name}.svg"
        if not path.is_file():
            return self._transparent
        try:
            from PySide6.QtSvg import QSvgRenderer
            svg = path.read_text(encoding="utf-8")
            svg = svg.replace("currentColor", color)
            renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
            image = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
            image.fill(0)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.Antialiasing, True)
            renderer.render(painter)
            painter.end()
            return image
        except Exception:
            return self._transparent


class CaptureImageProvider(QQuickImageProvider):
    """Serves the last captured frame as ``image://capture/last``."""

    def __init__(self, controller):
        super().__init__(QQuickImageProvider.Image)
        self._controller = controller
        self._transparent = QImage(1, 1, QImage.Format_ARGB32_Premultiplied)
        self._transparent.fill(0)

    def requestImage(self, image_id: str, size: QSize, requested_size: QSize) -> QImage:
        try:
            image = self._controller.capture_image()
            if image is not None and not image.isNull():
                return image
        except Exception:
            pass
        return self._transparent
