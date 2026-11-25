import json

from crescent.config import AppConfig, Profile, Region
from crescent.ui.overlay_layer import LayerOverlay


def _sent_overlay(**kwargs):
    sent = []
    ov = LayerOverlay(**kwargs) if kwargs else LayerOverlay()
    return ov, sent


def test_overlay_payload_stays_additive(monkeypatch):
    ov = LayerOverlay()
    sent = []
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.show_text("a", "b", "google")
    msg = sent[-1]
    for key in ("src", "dst", "provider", "opacity", "font_pt", "hide",
                "mode", "anchor", "offset_x", "offset_y", "max_width_pct",
                "max_lines", "plate_opacity", "text_opacity", "click_through",
                "show_edges", "monitor", "fade_ms", "region"):
        assert key in msg, key
    for key in ("src_opacity", "show_provider", "text_color", "plate_color",
                "src_color", "edge_color", "font_family", "font_weight",
                "text_align", "radius", "pad_x", "pad_y", "line_height"):
        assert key in msg, key
    json.loads(json.dumps(msg, ensure_ascii=False))


def test_overlay_new_setters_emit(monkeypatch):
    ov = LayerOverlay()
    sent = []
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.show_text("a", "b")
    ov.set_text_color("#ff0000")
    assert sent[-1]["text_color"] == "#ff0000"
    ov.set_plate_color("#00ff00")
    assert sent[-1]["plate_color"] == "#00ff00"
    ov.set_src_color("#0000ff")
    assert sent[-1]["src_color"] == "#0000ff"
    ov.set_font_family("Inter")
    assert sent[-1]["font_family"] == "Inter"
    ov.set_font_weight("bold")
    assert sent[-1]["font_weight"] == "bold"
    ov.set_font_weight("bogus")
    assert sent[-1]["font_weight"] == "medium"
    ov.set_text_align("center")
    assert sent[-1]["text_align"] == "center"
    ov.set_text_align("bogus")
    assert sent[-1]["text_align"] == "left"
    ov.set_show_provider(False)
    assert sent[-1]["show_provider"] is False
    ov.set_src_opacity(0.5)
    assert sent[-1]["src_opacity"] == 0.5
    ov.set_radius(4)
    assert sent[-1]["radius"] == 4
    ov.set_padding(6, 8)
    assert sent[-1]["pad_x"] == 6 and sent[-1]["pad_y"] == 8
    ov.set_line_height(1.5)
    assert sent[-1]["line_height"] == 1.5


def test_config_new_overlay_defaults():
    cfg = AppConfig()
    assert cfg.overlay_src_opacity == 0.85
    assert cfg.overlay_show_provider is False
    assert cfg.overlay_text_color == ""
    assert cfg.overlay_radius == 10
    assert cfg.overlay_pad_x == 14
    assert cfg.overlay_pad_y == 10
    assert cfg.overlay_auto_hide_s == 0.0


def test_profile_overlay_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    p = Profile(name="ov", region=Region(0, 0, 100, 50),
                overlay_mode="bilingual", overlay_font_pt=18,
                overlay_text_color="#ff0000", overlay_show_provider=False,
                overlay_radius=4, overlay_auto_hide_s=3.0)
    p.save()
    q = Profile.load("ov")
    assert q.overlay_mode == "bilingual"
    assert q.overlay_font_pt == 18
    assert q.overlay_text_color == "#ff0000"
    assert q.overlay_show_provider is False
    assert q.overlay_radius == 4
    assert q.overlay_auto_hide_s == 3.0


def test_qt_overlay_has_no_debug_widgets(qapp):
    from crescent.ui.overlay import OverlayWindow
    ov = OverlayWindow()
    ov.show_text("src", "dst", "google")
    assert ov._w is not None
    assert getattr(ov, "history_view", None) is None
    assert getattr(ov, "btn_copy", None) is None
    assert getattr(ov, "opacity_slider", None) is None
    ov.hide()


def test_qt_overlay_provider_toggle(qapp):
    from crescent.ui.overlay import OverlayWindow
    ov = OverlayWindow()
    ov.show_text("src", "dst", "ollama-translategemma:translategemma:4b")
    assert "[ollama-translategemma" not in ov.label_dst.text()
    ov.set_show_provider(True)
    ov.show_text("src", "dst2", "google")
    assert "[google]" in ov.label_dst.text()
    ov.set_show_provider(False)
    assert "[google]" not in ov.label_dst.text()
    ov.hide()


def test_qt_overlay_never_tiles_region_edges_on_wayland(qapp, monkeypatch):
    """Plain toplevels get tiled by niri: giant solid panels over the game."""
    from crescent import session
    from crescent.ui.overlay import OverlayWindow

    ov = OverlayWindow()
    monkeypatch.setattr(session, "is_wayland_session", lambda: True)
    ov.set_capture_regions([{"x": 10, "y": 20, "w": 300, "h": 80}], True,
                           "#cba6f7", 2)
    assert ov._capture_edges == []

    monkeypatch.setattr(session, "is_wayland_session", lambda: False)
    ov.set_capture_regions([{"x": 10, "y": 20, "w": 300, "h": 80}], True,
                           "#cba6f7", 2)
    assert len(ov._capture_edges) == 4
    ov.close()


def test_controller_effective_override(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        ctrl.cfg.overlay_font_pt = 14
        ctrl.profile.overlay_font_pt = 22
        assert ctrl._ov("overlay_font_pt", 14) == 22
        ctrl.profile.overlay_font_pt = None
        assert ctrl._ov("overlay_font_pt", 14) == 14
        ctrl.cfg.overlay_text_color = "#111111"
        ctrl.profile.overlay_text_color = ""
        assert ctrl._ov_str("overlay_text_color", "") == "#111111"
        ctrl.profile.overlay_text_color = "#222222"
        assert ctrl._ov_str("overlay_text_color", "") == "#222222"
    finally:
        ctrl.shutdown()


def test_default_overlays_hide_provider_and_respect_zero_values(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ov = LayerOverlay()
    assert ov._payload()["show_provider"] is False

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        recorded = {}

        class SpyOverlay:
            def __getattr__(self, name):
                if name.startswith("set_"):
                    return lambda *args: recorded.setdefault(name, []).append(args)
                raise AttributeError(name)

        ctrl.overlay = SpyOverlay()
        ctrl.cfg.overlay_plate_opacity = 0.0
        ctrl.cfg.overlay_offset_x = 0
        ctrl.cfg.overlay_offset_y = 0
        ctrl.cfg.overlay_fade_ms = 0
        ctrl.cfg.overlay_radius = 0
        ctrl.cfg.overlay_pad_x = 0
        ctrl.cfg.overlay_pad_y = 0
        ctrl._apply_overlay()

        assert recorded["set_show_provider"][-1] == (False,)
        assert recorded["set_plate_opacity"][-1] == (0.0,)
        assert recorded["set_opacity"][-1] == (0.0,)
        assert recorded["set_offsets"][-1] == (0, 0)
        assert recorded["set_fade"][-1] == (0,)
        assert recorded["set_radius"][-1] == (0,)
        assert recorded["set_padding"][-1] == (0, 0)

        ctrl.profile.overlay_show_provider = True
        ctrl._apply_overlay()
        assert recorded["set_show_provider"][-1] == (True,)
    finally:
        ctrl.shutdown()
