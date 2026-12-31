"""Test bootstrap.

Qt is forced onto the offscreen platform before any PySide6 import so the
suite runs in CI and inside the nix build sandbox.
The platform is *assigned*, not defaulted: a session that exports
QT_QPA_PLATFORM=wayland must not make tests open real
compositor windows — that makes every geometry assertion nondeterministic.
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")
os.environ.setdefault("CRESCENT_SKIP_WARMUP", "1")

import pytest


@pytest.fixture(scope="session")
def qapp():
    """One QApplication for the whole session."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(autouse=True)
def _drain_qt_events_and_gc():
    yield
    import gc

    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.processEvents()
    except Exception:
        pass
    gc.collect()
