"""Test bootstrap.

Qt is forced onto the offscreen platform before any PySide6 import so the
suite runs in CI and inside the nix build sandbox (no display, no Wayland).
The platform is *assigned*, not defaulted: a session that exports
QT_QPA_PLATFORM=wayland must not make tests open (and get tiled by) real
compositor windows — that makes every geometry assertion nondeterministic.
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    """One QApplication for the whole session (Qt allows only one)."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app
