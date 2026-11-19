"""Tray integration: no tray host must degrade instead of failing."""
from PySide6.QtCore import QObject

from crescent.ui.tray import TrayIcon


class _StubController(QObject):
    def __init__(self):
        super().__init__()
        self.available = None
        self.toggles = 0

    def setTrayAvailable(self, value):
        self.available = bool(value)

    def toggleWindow(self):
        self.toggles += 1

    def ocrOnce(self):
        pass

    def togglePause(self):
        pass

    def toggleOverlay(self):
        pass


def test_tray_unavailable_marks_controller_and_is_a_noop(qapp, tmp_path):
    controller = _StubController()
    tray = TrayIcon(controller, tmp_path / "missing.svg", available=False)
    assert controller.available is False
    assert tray.available is False
    assert tray._tray is None
    tray.hide()  # must not raise without a tray icon
