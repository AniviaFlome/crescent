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


def test_capture_edges_survive_subtitle_hide_and_close_removes_them(qapp):
    from PySide6.QtCore import Qt
    ov = OverlayWindow()
    ov.set_capture_regions([{"x": -10, "y": 20, "w": 100, "h": 50}], True)
    edges = list(ov._capture_edges)
    assert len(edges) == 4
    assert ov._w is None
    for edge in edges:
        assert edge.isVisible()
        assert edge.windowFlags() & Qt.WindowTransparentForInput
        assert edge.windowFlags() & Qt.WindowDoesNotAcceptFocus
        assert edge.testAttribute(Qt.WA_TransparentForMouseEvents)
    assert [(e.x(), e.y(), e.width(), e.height()) for e in edges] == [
        (-10, 20, 100, 2), (-10, 68, 100, 2), (-10, 20, 2, 50), (88, 20, 2, 50)]
    ov.show_text("src", "dst")
    ov.hide()
    ov.set_show_edges(False)
    ov.set_click_through(False)
    assert all(edge.isVisible() for edge in edges)
    assert ov._w is None
    ov.close()
    assert ov._capture_edges == []
    assert not any(edge.isVisible() for edge in edges)


def test_capture_edges_can_be_disabled_without_hiding_subtitles(qapp):
    ov = OverlayWindow()
    try:
        ov.show_text("src", "dst")
        ov.set_capture_regions([{"x": 10, "y": 20, "w": 100, "h": 50}], True)
        ov.set_capture_regions([], False)
        assert ov._capture_edges == []
        assert ov._w.isVisible()
    finally:
        ov.close()


def test_qt_subtitles_escape_markup_and_use_document_line_height(qapp):
    from PySide6.QtGui import QTextDocument
    ov = OverlayWindow()
    try:
        ov.set_line_height(1.8)
        ov.set_font_family('O\'Brien "Noto"')
        ov.show_text("<b>literal</b>\nsecond", "&translated")
        assert "line-height" not in ov.label_src.styleSheet()
        doc = QTextDocument()
        doc.setHtml(ov.label_src.text())
        assert doc.toPlainText() == "<b>literal</b>\nsecond"
        assert doc.begin().blockFormat().lineHeight() == 180
    finally:
        ov.close()
