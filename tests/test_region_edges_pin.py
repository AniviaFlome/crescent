"""Region edges + pinned portal source: config, envelope, overlay wiring."""
from crescent.config import AppConfig, Profile, Region
from crescent.ui.overlay_layer import _gtk_css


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
    assert cfg.overlay_region_edge_color == "#cba6f7"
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
        # Window coordinates are window-local; a desktop fallback would
        # point at unrelated pixels, so windows fail closed by default.
        assert env["required"] is True
        ctrl.cfg.portal_pinned_only = True
        assert ctrl._portal_frame()["required"] is True

        class FakeMonitorStream(FakeStream):
            source_type = "monitor"
            position = (1920, 0)
            title = "HDMI-1"
            name = "monitor"

        class FakeMonitorPortal(FakePortal):
            stream = FakeMonitorStream()

        ctrl.portal = FakeMonitorPortal()
        ctrl.cfg.portal_pinned_only = False
        assert ctrl._portal_frame()["required"] is False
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
        ctrl._running = True
        ctrl._apply_overlay()
        assert calls, "set_capture_regions was not called"
        regs, visible, color, width = calls[-1]
        assert visible is True
        assert color == "#ff0000"
        assert width == 3
        assert {"x": 10, "y": 20, "w": 100, "h": 50} in regs
        assert {"x": 0, "y": 0, "w": 30, "h": 30} in regs
        # Paused means off: edges hide with the subtitle.
        ctrl._running = False
        ctrl._apply_overlay()
        assert calls[-1][1] is False
    finally:
        ctrl.shutdown()


def test_region_edges_hidden_when_region_is_window_local(qapp, tmp_path, monkeypatch):
    """A pinned window's region is window-local: no on-screen mapping exists.

    The portal exposes no window position, so drawing those rects as screen
    coordinates puts the edges near the monitor origin. Fail closed instead.
    """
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
        ctrl.cfg.overlay_show_region_edges = True
        ctrl._running = True
        ctrl.profile.region_window_local = True
        ctrl._apply_overlay()
        assert calls, "set_capture_regions was not called"
        assert calls[-1][1] is False, \
            "window-local rects must not be drawn as screen edges"
        # The same state with a screen region still shows them.
        ctrl.profile.region_window_local = False
        ctrl._apply_overlay()
        assert calls[-1][1] is True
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
        # Draft stays isolated until Save.
        assert ctrl._ov("overlay_show_region_edges", False) is False
        ctrl.saveProfile()
        assert ctrl._ov("overlay_show_region_edges", False) is True
        assert ctrl._ov_str("overlay_region_edge_color", "") == "#00ff00"
        assert ctrl._ov("overlay_region_edge_width", 2) == 4
    finally:
        ctrl.shutdown()


def test_image_rect_to_pixels_scales_and_clamps():
    from crescent.ui.selector import image_rect_to_pixels
    # 2x display scale: 100x50 shown for a 200x100 image.
    assert image_rect_to_pixels((10, 5, 20, 10), (100, 50), (200, 100)) == (20, 10, 40, 20)
    # Overflow clamps to the image bounds.
    assert image_rect_to_pixels((90, 40, 50, 30), (100, 50), (200, 100)) == (180, 80, 20, 20)
    # Tiny results and degenerate inputs are rejected.
    assert image_rect_to_pixels((0, 0, 2, 2), (100, 50), (200, 100)) is None
    assert image_rect_to_pixels((0, 0, 10, 10), (0, 0), (200, 100)) is None
    assert image_rect_to_pixels("nope", (100, 50), (200, 100)) is None


def test_region_window_local_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    p = Profile(name="wl", region=Region(5, 6, 120, 40), region_window_local=True)
    p.save()
    assert Profile.load("wl").region_window_local is True
    from crescent.config import Profile as P2
    assert P2.from_dict({"name": "x", "region_window_local": True}).region_window_local is True
    assert P2.from_dict({"name": "x"}).region_window_local is False


def _pinned_window_controller(ctrl, title="Ace Attorney"):
    class FakeStream:
        source_type = "window"
        position = None
        title = ""
        name = "ace"
    FakeStream.title = title

    class FakePortal:
        stream = FakeStream()
        def frame(self):
            return (b"1" * 16, 2, 2)
    ctrl.portal = FakePortal()
    return ctrl


def test_pick_region_routes_to_window_when_pinned(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        _pinned_window_controller(ctrl)
        called = []
        monkeypatch.setattr(ctrl, "pickWindowRegion", lambda: called.append(True))
        ctrl.pickRegion()
        assert called == [True]
        assert ctrl.profile.region_window_local is False  # unchanged by routing
    finally:
        ctrl.shutdown()


def test_pick_window_region_stores_window_local(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import crescent.ui.controller as ctrl_mod
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        _pinned_window_controller(ctrl)

        class FakeCap:
            png = b"fakepng"

        class FakeService:
            def __init__(self, *a):
                pass
            def grab_full(self, frame):
                assert isinstance(frame, dict) and frame["source_type"] == "window"
                return FakeCap()

        monkeypatch.setattr(ctrl_mod, "CaptureService", FakeService)
        import crescent.ui.selector as sel_mod
        monkeypatch.setattr(sel_mod.RegionDialog, "pick_from_image",
                            lambda self, png, title="": (10, 20, 100, 50))
        ctrl.pickWindowRegion()
        assert ctrl.profile.region.as_tuple() == (10, 20, 100, 50)
        assert ctrl.profile.region_window_local is True
        assert ctrl.regionWindowLocal is True
    finally:
        ctrl.shutdown()


def test_pick_window_region_needs_pin(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        notes = []
        ctrl.toastRequested.connect(notes.append)
        ctrl.pickWindowRegion()
        assert notes and "Pin a window first" in notes[0]
        assert ctrl.profile.region_window_local is False
    finally:
        ctrl.shutdown()


def test_auto_detect_sets_window_local_flag(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import crescent.ui.controller as ctrl_mod
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        _pinned_window_controller(ctrl)

        class FakeService:
            def __init__(self, *a):
                pass
            def detect(self, profile, frame):
                assert isinstance(frame, dict) and frame["source_type"] == "window"
                return (7, 8, 60, 30)

        monkeypatch.setattr(ctrl_mod, "CaptureService", FakeService)
        ctrl.autoDetectRegion()
        assert ctrl.profile.region.as_tuple() == (7, 8, 60, 30)
        assert ctrl.profile.region_window_local is True
    finally:
        ctrl.shutdown()


def test_window_local_store_toasts_about_region_edges(qapp, tmp_path, monkeypatch):
    """Enabling region edges + picking a window part explains the hide."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import crescent.ui.controller as ctrl_mod
    import crescent.ui.selector as sel_mod
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        _pinned_window_controller(ctrl)

        class FakeCap:
            png = b"fakepng"

        class FakeService:
            def __init__(self, *a):
                pass
            def grab_full(self, frame):
                return FakeCap()

        monkeypatch.setattr(ctrl_mod, "CaptureService", FakeService)
        monkeypatch.setattr(sel_mod.RegionDialog, "pick_from_image",
                            lambda self, png, title="": (10, 20, 100, 50))
        toasts = []
        ctrl.toastRequested.connect(toasts.append)
        ctrl.cfg.overlay_show_region_edges = True
        ctrl.pickWindowRegion()
        assert ctrl.profile.region_window_local is True
        assert any("Region edges" in t for t in toasts), toasts

        # Screen-space picks never carry the note.
        toasts.clear()
        ctrl.profile.region_window_local = False
        ctrl._store_region((1, 2, 30, 30), False, "Region updated — capturing…")
        assert not any("Region edges" in t for t in toasts), toasts
    finally:
        ctrl.shutdown()
