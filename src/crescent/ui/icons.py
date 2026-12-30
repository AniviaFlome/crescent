"""Cached tinted SVG icon and capture pixmap helpers for Qt Widgets."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap

_ASSET_DIR = Path(__file__).parent / "assets" / "icons"
_PIXMAP_CACHE: dict[tuple[str, int, str], QPixmap] = {}


def icon_path(name: str) -> Path:
    return _ASSET_DIR / f"{(name or '').strip()}.svg"


def render_svg_image(name: str, px: int = 16, color: str = "#ffffff") -> QImage:
    """Render an SVG icon from assets tinted to *color* as a premultiplied QImage."""
    px = max(8, min(128, int(px)))
    path = icon_path(name)
    if not path.is_file():
        img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        return img
    try:
        from PySide6.QtSvg import QSvgRenderer

        svg = path.read_text(encoding="utf-8")
        svg = svg.replace("currentColor", color or "#ffffff")
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        image = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(painter)
        painter.end()
        return image
    except Exception:
        img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        return img


def render_svg_pixmap(name: str, px: int = 16, color: str = "#ffffff") -> QPixmap:
    """Return a cached tinted QPixmap for *name*."""
    px = max(8, min(128, int(px)))
    color = (color or "#ffffff").strip()
    key = ((name or "").strip(), px, color)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached
    pixmap = QPixmap.fromImage(render_svg_image(key[0], px, color))
    _PIXMAP_CACHE[key] = pixmap
    return pixmap


def tinted_icon(
    name: str,
    color: str = "#e8e8ea",
    px: int = 16,
    *,
    hover_color: str | None = None,
    disabled_color: str | None = None,
    active_color: str | None = None,
) -> QIcon:
    """Build a multi-state QIcon tinted from an SVG asset."""
    icon = QIcon()
    normal = render_svg_pixmap(name, px, color)
    if normal.isNull():
        return icon
    icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
    if hover_color:
        icon.addPixmap(render_svg_pixmap(name, px, hover_color), QIcon.Mode.Active, QIcon.State.Off)
    if active_color:
        icon.addPixmap(render_svg_pixmap(name, px, active_color), QIcon.Mode.Normal, QIcon.State.On)
        icon.addPixmap(render_svg_pixmap(name, px, active_color), QIcon.Mode.Active, QIcon.State.On)
    if disabled_color:
        icon.addPixmap(render_svg_pixmap(name, px, disabled_color), QIcon.Mode.Disabled, QIcon.State.Off)
        icon.addPixmap(render_svg_pixmap(name, px, disabled_color), QIcon.Mode.Disabled, QIcon.State.On)
    return icon


def capture_pixmap(controller, max_size: QSize | None = None) -> QPixmap:
    """Return the last captured frame from *controller* as a QPixmap."""
    try:
        image = controller.capture_image()
        if image is None or image.isNull():
            return QPixmap()
        pm = QPixmap.fromImage(image)
        if max_size is not None and max_size.isValid() and not pm.isNull():
            return pm.scaled(
                max_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return pm
    except Exception:
        return QPixmap()


def clear_icon_cache() -> None:
    _PIXMAP_CACHE.clear()
