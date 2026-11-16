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
                             timeout=timeout_s)
    except Exception:
        return None
    if res.returncode != 0:
        return None
    return parse_slurp(res.stdout)


class RegionDialog:
    """Pick a screen region: slurp on Wayland, Qt rubber band otherwise."""

    def pick(self) -> tuple[int, int, int, int] | None:
        from ..session import is_wayland_session as _is_wayland_session

        if _is_wayland_session() and slurp_available():
            # slurp is available: a non-zero exit means the user cancelled
            # (Esc) or the portal denied it. Do not pop a second picker.
            return pick_with_slurp()
        return self._pick_qt()

    def _pick_qt(self) -> tuple[int, int, int, int] | None:
        from PySide6.QtCore import Qt, QRect, QEventLoop
        from PySide6.QtWidgets import QApplication, QRubberBand, QWidget
        from PySide6.QtGui import QMouseEvent

        result: dict = {}

        class Picker(QWidget):
            def __init__(self, loop: QEventLoop):
                super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
                self._loop = loop
                self.setWindowState(Qt.WindowFullScreen)
                self.setWindowOpacity(0.25)
                self.setStyleSheet("background:black;")
                self.setCursor(Qt.CrossCursor)
                self.band = QRubberBand(QRubberBand.Rectangle, self)
                self.origin = None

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
                result["rect"] = (r.x(), r.y(), r.width(), r.height())
                self.close()
                self._loop.quit()

            def keyPressEvent(self, e):
                from PySide6.QtCore import Qt as _Qt
                if e.key() == _Qt.Key_Escape:
                    self.close()
                    self._loop.quit()

        app = QApplication.instance()
        if app is None:
            import sys
            app = QApplication(sys.argv)
        loop = QEventLoop()
        dlg = Picker(loop)
        dlg.show()
        loop.exec()
        r = result.get("rect")
        if not r or r[2] < 10 or r[3] < 10:
            return None
        return r
