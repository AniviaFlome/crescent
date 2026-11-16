"""Region edges + pinned portal source: config, envelope, overlay wiring."""
from crescent.config import AppConfig, Profile, Region
from crescent.ui.overlay_layer import LayerOverlay, _gtk_css


def test_gtk_css_has_no_line_height():
    css = _gtk_css({"plate_opacity": 0.7, "text_opacity": 1.0,
                    "src_opacity": 0.85, "font_pt": 14,
                    "show_edges": False}).decode()
    assert "line-height" not in css


def test_qt_overlay_stylesheet_has_no_line_height(qapp):
    from crescent.ui.overlay import OverlayWindow
    ov = OverlayWindow()
    ov.show_text("src", "dst", "google")
    for lab in (ov.label_src, ov.label_dst):
        assert "line-height" not in (lab.styleSheet() or "")
    ov.hide()


def test_region_edge_config_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg = AppConfig()
    assert cfg.overlay_show_region_edges is False
    assert cfg.overlay_region_edge_color == "#89b4fa"
    assert cfg.overlay_region_edge_width == 2
    assert cfg.portal_pinned_only is False
    cfg.overlay_show_region_edges = True
    cfg.portal_pinned_only = True
    cfg.save()
    assert AppConfig.load().overlay_show_region_edges is True
    assert AppConfig.load().portal_pinned_only is True
    p = Profile(name="re", region=Region(1, 2, 100, 50),
                overlay_show_region_edges=True,
                overlay_region_edge_color="#ff0000",
                overlay_region_edge_width=5)
    p.save()
    q = Profile.load("re")
    assert q.overlay_show_region_edges is True
    assert q.overlay_region_edge_color == "#ff0000"
    assert q.overlay_region_edge_width == 5


def test_portal_frame_envelope(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        assert ctrl._portal_frame() is None
        assert ctrl.portalPinned is False
        assert ctrl.portalSourceTitle == ""

        class FakeStream:
            source_type = "window"
            position = None
            title = "Ace Attorney"
            name = "ace"

        class FakePortal:
            stream = FakeStream()
            def frame(self):
                return (b"1234", 1, 1)

        ctrl.portal = FakePortal()
        assert ctrl.portalPinned is True
        assert ctrl.portalSourceTitle == "Ace Attorney"
        env = ctrl._portal_frame()
        assert env["frame"] == (b"1234", 1, 1)
        assert env["source_type"] == "window"
        assert env["position"] is None
        assert env["required"] is False
        ctrl.cfg.portal_pinned_only = True
        assert ctrl._portal_frame()["required"] is True
    finally:
        ctrl.shutdown()


def test_apply_overlay_pushes_region_edges(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        calls = []
        class FakeOverlay:
            def set_capture_regions(self, regs, visible, color="x", width=2):
                calls.append((regs, visible, color, width))
            def __getattr__(self, name):
                if name.startswith("set_"):
                    return lambda *a: None
                raise AttributeError(name)
        ctrl.overlay = FakeOverlay()
        ctrl.profile.region = Region(10, 20, 100, 50)
        ctrl.profile.extra_regions = [{"x": 0, "y": 0, "w": 30, "h": 30}]
        ctrl.cfg.overlay_show_region_edges = True
        ctrl.cfg.overlay_region_edge_color = "#ff0000"
        ctrl.cfg.overlay_region_edge_width = 3
        ctrl._apply_overlay()
        assert calls, "set_capture_regions was not called"
        regs, visible, color, width = calls[-1]
        assert visible is True
        assert color == "#ff0000"
        assert width == 3
        assert {"x": 10, "y": 20, "w": 100, "h": 50} in regs
        assert {"x": 0, "y": 0, "w": 30, "h": 30} in regs
    finally:
        ctrl.shutdown()


def test_profile_editor_region_edges(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        ctrl.profileEditor.setValue("overlay_show_region_edges", True)
        ctrl.profileEditor.setValue("overlay_region_edge_color", "#00ff00")
        ctrl.profileEditor.setValue("overlay_region_edge_width", 4)
        assert ctrl._ov("overlay_show_region_edges", False) is True
        assert ctrl._ov_str("overlay_region_edge_color", "") == "#00ff00"
        assert ctrl._ov("overlay_region_edge_width", 2) == 4
    finally:
        ctrl.shutdown()
