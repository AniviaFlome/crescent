"""Qt overlay fallback: hidden means removed, never an input blocker."""
from crescent.ui.overlay import OverlayWindow


def test_qt_overlay_starts_hidden(qapp):
    ov = OverlayWindow()
    assert ov.start() is True
    assert ov._w is None  # no placeholder surface on launch


def test_qt_overlay_hide_removes_widget(qapp):
    ov = OverlayWindow()
    ov.start()
    ov.show_text("src", "dst", "google")
    assert ov._w is not None and ov._w.isVisible()
    ov.hide()
    assert ov._w is None  # removed: cannot intercept clicks
    ov.show_text("src", "dst", "google")
    assert ov._w is not None and ov._w.isVisible()


def test_qt_overlay_click_through_preserves_hidden(qapp):
    ov = OverlayWindow()
    ov.start()
    ov.set_click_through(False)  # no widget yet: must not map one
    assert ov._w is None
    ov.show_text("a", "b")
    assert ov._w.isVisible()
    ov.hide()
    ov.set_click_through(True)
    assert ov._w is None
