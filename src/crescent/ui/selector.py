"""Region selection.

Wayland: `slurp` draws on the compositor's overlay layer, so it needs no
window and no compositor config (niri would tile a normal toplevel).
X11 / no slurp: fall back to the in-process Qt rubber-band picker.
"""
from __future__ import annotations

import re
import shutil
import subprocess

_SLURP_RE = re.compile(r"\s*(-?\d+),(-?\d+)\s+(\d+)x(\d+)\s*")


def parse_slurp(text: str) -> tuple[int, int, int, int] | None:
    """Parse slurp's `x,y wxh` output into (x, y, w, h)."""
    m = _SLURP_RE.match(text or "")
    if not m:
        return None
    x, y, w, h = (int(g) for g in m.groups())
    if w < 10 or h < 10:
        return None
    return (x, y, w, h)


def slurp_available() -> bool:
    return shutil.which("slurp") is not None


def pick_with_slurp(timeout_s: int = 180) -> tuple[int, int, int, int] | None:
    """Run slurp and return the selected region, or None if cancelled."""
    if not slurp_available():
        return None
    try:
        res = subprocess.run(["slurp"], capture_output=True, text=True,
                             timeout=timeout_s, check=False)
    except Exception:
        return None
    if res.returncode != 0:
        return None
    return parse_slurp(res.stdout)


def image_rect_to_pixels(display_rect: tuple[int, int, int, int],
                         display_size: tuple[int, int],
                         image_size: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """Map a rubber-band rect in scaled-display coords to image pixels.

    Pure helper so the scale math is unit-testable without a QApplication.
    Returns None for degenerate inputs or tiny (<10px) results.
    """
    try:
        dx, dy, dw, dh = (int(v) for v in display_rect)
        vw, vh = (int(v) for v in display_size)
        iw, ih = (int(v) for v in image_size)
    except (TypeError, ValueError):
        return None
    if vw <= 0 or vh <= 0 or iw <= 0 or ih <= 0 or dw <= 0 or dh <= 0:
        return None
    x = round(dx * iw / vw)
    y = round(dy * ih / vh)
    w = round(dw * iw / vw)
    h = round(dh * ih / vh)
    x = max(0, min(x, iw - 1))
    y = max(0, min(y, ih - 1))
    w = max(0, min(w, iw - x))
    h = max(0, min(h, ih - y))
    if w < 10 or h < 10:
        return None
    return (x, y, w, h)


def clamp_overlay_rect(rect: tuple[int, int, int, int],
                       bounds: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Clamp an overlay plate rect inside container bounds (x, y, w, h)."""
    rx, ry, rw, rh = (int(v) for v in rect)
    bx, by, bw, bh = (int(v) for v in bounds)
    bw = max(1, bw)
    bh = max(1, bh)
    w = max(1, min(rw, bw))
    h = max(1, min(rh, bh))
    x = max(bx, min(rx, bx + bw - w))
    y = max(by, min(ry, by + bh - h))
    return (x, y, w, h)


def pick_overlay_position(initial: tuple[int, int, int, int] | None = None) -> tuple[int, int] | None:
    """Drag the whole overlay rect on screen; return new top-left, or None.

    Fullscreen picker showing a movable rectangle sized like the estimated
    subtitle plate. Press inside and drag to move the whole rect, release to
    accept. Esc cancels. Coordinates are global screen pixels.
    """
    from PySide6.QtCore import QEventLoop, QPoint, QRect, Qt
    from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen
    from PySide6.QtWidgets import QApplication, QWidget

    app = QApplication.instance()
    if app is None:
        import sys
        app = QApplication(sys.argv)

    try:
        from PySide6.QtGui import QGuiApplication
        screens = QGuiApplication.screens() or []
        if screens:
            geos = [s.geometry() for s in screens]
            vx = min(g.x() for g in geos)
            vy = min(g.y() for g in geos)
            vr = max(g.x() + g.width() for g in geos)
            vb = max(g.y() + g.height() for g in geos)
            vw, vh = vr - vx, vb - vy
        else:
            vx, vy, vw, vh = 0, 0, 1280, 720
    except Exception:
        vx, vy, vw, vh = 0, 0, 1280, 720

    if initial and len(initial) == 4:
        try:
            ix, iy, iw, ih = (int(v) for v in initial)
        except (TypeError, ValueError):
            ix, iy, iw, ih = vx + vw // 2 - 200, vy + vh // 2 - 60, 400, 120
    else:
        ix, iy, iw, ih = vx + vw // 2 - 200, vy + vh // 2 - 60, 400, 120
    iw = max(200, min(iw, vw))
    ih = max(60, min(ih, vh))
    ix = max(vx, min(ix, vx + vw - iw))
    iy = max(vy, min(iy, vy + vh - ih))

    result: dict = {}

    class OverlayPicker(QWidget):
        def __init__(self, loop: QEventLoop):
            super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
            self._loop = loop
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setGeometry(vx, vy, vw, vh)
            self.setWindowState(Qt.WindowFullScreen)
            self.setCursor(Qt.OpenHandCursor)
            self.setWindowOpacity(1.0)
            self._plate_rect = QRect(ix - vx, iy - vy, iw, ih)
            self._drag_off: QPoint | None = None
            self.setMouseTracking(True)

        def paintEvent(self, _e):
            p = QPainter(self)
            p.fillRect(self.rect().adjusted(0, 0, 0, 0), QColor(0, 0, 0, 140))
            # Cut out the moving plate area.
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(self._plate_rect, QColor(0, 0, 0, 0))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setPen(QPen(QColor(137, 180, 250), 2))
            p.setBrush(QColor(17, 17, 27, 160))
            p.drawRoundedRect(self._plate_rect, 10, 10)
            p.setPen(QColor(205, 214, 244))
            gx = int(self._plate_rect.x() + vx)
            gy = int(self._plate_rect.y() + vy)
            p.drawText(self._plate_rect.adjusted(12, 8, -12, -8),
                       Qt.AlignCenter | Qt.TextWordWrap,
                       f"Drag to move the overlay — release to place · Esc cancels\n({gx}, {gy})")
            p.end()

        def mousePressEvent(self, e: QMouseEvent):
            if e.button() == Qt.LeftButton and self._plate_rect.contains(e.pos()):
                self._drag_off = e.pos() - self._plate_rect.topLeft()
                self.setCursor(Qt.ClosedHandCursor)
            elif e.button() == Qt.LeftButton:
                # Click outside jumps the whole rect there (centered), clamped on-screen.
                self._plate_rect.moveCenter(e.pos())
                cx, cy, cw, ch = clamp_overlay_rect(
                    (self._plate_rect.x(), self._plate_rect.y(),
                     self._plate_rect.width(), self._plate_rect.height()),
                    (0, 0, self.width(), self.height()),
                )
                self._plate_rect = QRect(cx, cy, cw, ch)
                self._drag_off = QPoint(self._plate_rect.width() // 2, self._plate_rect.height() // 2)
                self.setCursor(Qt.ClosedHandCursor)
                self.update()

        def mouseMoveEvent(self, e: QMouseEvent):
            if self._drag_off is not None:
                top = e.pos() - self._drag_off
                top.setX(max(0, min(top.x(), self.width() - self._plate_rect.width())))
                top.setY(max(0, min(top.y(), self.height() - self._plate_rect.height())))
                self._plate_rect.moveTopLeft(top)
                self.update()

        def mouseReleaseEvent(self, e: QMouseEvent):
            if e.button() == Qt.LeftButton and self._drag_off is not None:
                self._drag_off = None
                self.setCursor(Qt.OpenHandCursor)
                tl = self._plate_rect.topLeft()
                result["pos"] = (int(tl.x() + vx), int(tl.y() + vy))
                self.close()
                self._loop.quit()

        def keyPressEvent(self, e):
            from PySide6.QtCore import Qt as _Qt
            if e.key() == _Qt.Key_Escape:
                self.close()
                self._loop.quit()

        def closeEvent(self, e):
            self._loop.quit()
            e.accept()

        def resizeEvent(self, e):
            super().resizeEvent(e)
            cx, cy, cw, ch = clamp_overlay_rect(
                (self._plate_rect.x(), self._plate_rect.y(),
                 self._plate_rect.width(), self._plate_rect.height()),
                (0, 0, self.width(), self.height()),
            )
            self._plate_rect = QRect(cx, cy, cw, ch)
            self.update()

    loop = QEventLoop()
    dlg = OverlayPicker(loop)
    dlg.show()
    try:
        dlg.activateWindow()
        dlg.raise_()
    except Exception:
        pass
    loop.exec()
    pos = result.get("pos")
    if not pos:
        return None
    return pos


class RegionDialog:
    """Pick a screen region: slurp on Wayland, Qt rubber band otherwise."""

    def pick(self) -> tuple[int, int, int, int] | None:
        from ..session import is_wayland_session as _is_wayland_session

        if _is_wayland_session() and slurp_available():
            # slurp is available: a non-zero exit means the user cancelled
            # (Esc) or the portal denied it. Do not pop a second picker.
            return pick_with_slurp()
        return self._pick_qt()

    def pick_from_image(self, png: bytes, title: str = "Drag a box over the text area — Esc cancels",
                        ) -> tuple[int, int, int, int] | None:
        """Pick a sub-rect of a captured frame (window-local coordinates).

        Used after pinning a portal window: screen-space slurp boxes cannot
        be mapped onto window buffers (no window position on Wayland), so
        the user draws directly on the window's own pixels. Returns the box
        in original image pixels, or None if cancelled/tiny.
        """
        from PySide6.QtCore import QRect, Qt
        from PySide6.QtGui import QImage, QPixmap
        from PySide6.QtWidgets import (
            QApplication,
            QDialog,
            QLabel,
            QRubberBand,
            QVBoxLayout,
        )

        image = QImage.fromData(bytes(png or b""))
        if image.isNull():
            return None
        iw, ih = image.width(), image.height()

        app = QApplication.instance()
        if app is None:
            import sys
            app = QApplication(sys.argv)

        dlg = QDialog()
        dlg.setWindowTitle(title)
        dlg.setModal(True)
        hint_bar = QLabel("Drag a box over the dialogue text · Esc cancels", dlg)
        hint_bar.setAlignment(Qt.AlignCenter)
        hint_bar.setStyleSheet(
            "padding: 6px 10px; background: #181825; color: #cdd6f4; "
            "font-size: 12px; border-radius: 4px;"
        )
        label = QLabel(dlg)
        band = QRubberBand(QRubberBand.Rectangle, label)
        origin: dict = {}

        # Fit large window captures on screen; coordinates map back via
        # image_rect_to_pixels using the displayed pixmap size.
        try:
            from PySide6.QtGui import QGuiApplication
            avail = QGuiApplication.primaryScreen().availableGeometry() \
                if QGuiApplication.primaryScreen() is not None else None
            max_w = max(640, (avail.width() - 80) if avail is not None else 1100)
            max_h = max(480, (avail.height() - 160) if avail is not None else 750)
        except Exception:
            max_w, max_h = 1100, 750
        shown = QPixmap.fromImage(image).scaled(
            min(max_w, iw * 2), min(max_h, ih * 2),
            Qt.KeepAspectRatio, Qt.SmoothTransformation)
        vw, vh = shown.width(), shown.height()
        label.setPixmap(shown)
        label.setFixedSize(shown.size())
        label.setCursor(Qt.CrossCursor)

        def press(e):
            origin["pos"] = e.pos()
            band.setGeometry(QRect(e.pos(), e.pos()))
            band.show()

        def move(e):
            if "pos" in origin:
                band.setGeometry(QRect(origin["pos"], e.pos()).normalized())

        def release(e):
            if "pos" not in origin:
                return
            r = QRect(origin["pos"], e.pos()).normalized()
            mapped = image_rect_to_pixels(
                (r.x(), r.y(), r.width(), r.height()), (vw, vh), (iw, ih))
            if mapped is not None:
                dlg.done(1)
                dlg._picked = mapped
            else:
                origin.clear()
                band.hide()
                hint_bar.setText("Selection too small (<10 px) — drag a larger box · Esc cancels")

        label.mousePressEvent = press
        label.mouseMoveEvent = move
        label.mouseReleaseEvent = release

        layout = QVBoxLayout(dlg)
        layout.addWidget(hint_bar)
        layout.addWidget(label)
        dlg._picked = None
        rc = dlg.exec()
        if rc != 1 or dlg._picked is None:
            return None
        return dlg._picked

    def _pick_qt(self) -> tuple[int, int, int, int] | None:
        from PySide6.QtCore import QEventLoop, QRect, Qt
        from PySide6.QtGui import QColor, QGuiApplication, QMouseEvent, QPainter
        from PySide6.QtWidgets import QApplication, QRubberBand, QWidget

        app = QApplication.instance()
        if app is None:
            import sys
            app = QApplication(sys.argv)

        try:
            screens = QGuiApplication.screens() or []
            if screens:
                geos = [s.geometry() for s in screens]
                vx = min(g.x() for g in geos)
                vy = min(g.y() for g in geos)
                vr = max(g.x() + g.width() for g in geos)
                vb = max(g.y() + g.height() for g in geos)
                vw, vh = vr - vx, vb - vy
            else:
                vx, vy, vw, vh = 0, 0, 1280, 720
        except Exception:
            vx, vy, vw, vh = 0, 0, 1280, 720

        result: dict = {}

        class Picker(QWidget):
            def __init__(self, loop: QEventLoop):
                super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
                self._loop = loop
                self.setAttribute(Qt.WA_TranslucentBackground, True)
                self.setGeometry(vx, vy, vw, vh)
                self.setWindowState(Qt.WindowFullScreen)
                self.setCursor(Qt.CrossCursor)
                self.band = QRubberBand(QRubberBand.Rectangle, self)
                self.origin = None

            def paintEvent(self, _e):
                p = QPainter(self)
                p.fillRect(self.rect(), QColor(0, 0, 0, 90))
                p.end()

            def mousePressEvent(self, e: QMouseEvent):
                self.origin = e.pos()
                self.band.setGeometry(QRect(self.origin, self.origin))
                self.band.show()

            def mouseMoveEvent(self, e: QMouseEvent):
                if self.origin is not None:
                    self.band.setGeometry(QRect(self.origin, e.pos()).normalized())

            def mouseReleaseEvent(self, e: QMouseEvent):
                if self.origin is None:
                    self.close()
                    self._loop.quit()
                    return
                r = QRect(self.origin, e.pos()).normalized()
                result["rect"] = (r.x() + vx, r.y() + vy, r.width(), r.height())
                self.close()
                self._loop.quit()

            def keyPressEvent(self, e):
                from PySide6.QtCore import Qt as _Qt
                if e.key() == _Qt.Key_Escape:
                    self.close()
                    self._loop.quit()

            def closeEvent(self, e):
                self._loop.quit()
                e.accept()

        loop = QEventLoop()
        dlg = Picker(loop)
        dlg.show()
        loop.exec()
        r = result.get("rect")
        if not r or r[2] < 10 or r[3] < 10:
            return None
        return r
