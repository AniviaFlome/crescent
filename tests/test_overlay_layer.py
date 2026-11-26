import json
import os
import subprocess
import sys

import pytest

from crescent.ui.overlay_layer import LayerOverlay, available


def test_available_is_bool():
    assert isinstance(available(), bool)


def test_layer_overlay_payload_shape(monkeypatch):
    """The child protocol must carry the fields the GTK side reads."""
    sent = []

    ov = LayerOverlay(opacity=0.9, font_pt=15)
    monkeypatch.setattr(ov, "_send", sent.append)

    ov.show_text("異議あり!", "Objection!", "google")
    assert sent, "show_text must send a payload"
    msg = sent[-1]
    assert msg["src"] == "異議あり!"
    assert msg["dst"] == "Objection!"
    assert msg["provider"] == "google"
    assert msg["opacity"] == 0.9
    assert msg["font_pt"] == 15
    assert msg["hide"] is False
    # must be JSON-serialisable (sent as a line)
    json.loads(json.dumps(msg, ensure_ascii=False))


def test_layer_overlay_updates(monkeypatch):
    sent = []
    ov = LayerOverlay(opacity=0.9, font_pt=14)
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.show_text("a", "b", "p")
    ov.set_opacity(0.5)
    assert sent[-1]["opacity"] == 0.5
    ov.set_font(22)
    assert sent[-1]["font_pt"] == 22


def test_layer_overlay_without_process_is_safe():
    ov = LayerOverlay()
    ov.show_text("a", "b")          # no process started: must not raise
    ov.set_opacity(0.4)
    ov.set_font(18)
    ov.close()


def test_hide_before_show_still_emits(monkeypatch):
    """Pause before the first translation must remove the startup surface."""
    sent = []
    ov = LayerOverlay()
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.hide()
    assert sent and sent[-1]["hide"] is True


def test_empty_region_helper_never_raises():
    from crescent.ui.overlay_layer import _empty_region
    # Either an empty region or None (cairo missing) — must not raise.
    _empty_region()


def test_apply_input_shape_uses_offsets(monkeypatch):
    """GDK3 needs (region, 0, 0): the old 1-arg call always raised."""
    from crescent.ui import overlay_layer as layer

    sentinel = object()
    monkeypatch.setattr(layer, "_empty_region", lambda: sentinel)

    calls = []

    class FakeWin:
        def input_shape_combine_region(self, *args):
            calls.append(args)

    assert layer.apply_input_shape(FakeWin(), True) is True
    assert calls == [(sentinel, 0, 0)]


def test_apply_input_shape_clear_uses_offsets():
    from crescent.ui.overlay_layer import apply_input_shape

    calls = []

    class FakeWin:
        def input_shape_combine_region(self, *args):
            calls.append(args)

    assert apply_input_shape(FakeWin(), False) is True
    assert calls == [(None, 0, 0)]


def test_apply_input_shape_no_backend(monkeypatch):
    from crescent.ui import overlay_layer as layer

    monkeypatch.setattr(layer, "_empty_region", lambda: None)

    class FakeWin:
        def input_shape_combine_region(self, *args):
            raise AssertionError("must not be called without a region")

    assert layer.apply_input_shape(FakeWin(), True) is False
    assert layer.apply_input_shape(None, True) is False


def _gtk():
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        return Gtk
    except (ImportError, ValueError) as exc:
        if os.environ.get("CRESCENT_REQUIRE_GTK"):
            pytest.fail(f"GTK parser test requires GI: {exc}")
        pytest.skip(f"GTK3 GI unavailable: {exc}")


@pytest.mark.parametrize("family", ["", "Noto Sans CJK JP", "O'Brien", 'font"; } label {',
                                   "back\\slash\nnew\rline\t\x00"])
def test_real_gtk3_css_parser_without_display(monkeypatch, family):
    # CssProvider parses without Gtk.init(), a display, or a GStreamer typelib.
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    Gtk = _gtk()
    from crescent.ui.overlay_layer import _gtk_css
    state = LayerOverlay()._payload()
    state.update(font_family=family, show_edges=True, font_weight="bold",
                 text_color="#f080ab", plate_color="not CSS", line_height=1.8)
    provider = Gtk.CssProvider()
    errors = []
    provider.connect("parsing-error", lambda _p, _section, error: errors.append(str(error)))
    css = _gtk_css(state)
    assert b"line-height" not in css
    provider.load_from_data(css)
    assert errors == []


def test_real_child_without_display_fails_startup_cleanly(monkeypatch):
    _gtk()
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("GDK_BACKEND", "wayland")
    ov = LayerOverlay()
    assert ov.start() is False
    assert ov._proc is None
    assert not ov.is_alive
    assert ov.last_error


def test_pango_line_height_attributes():
    _gtk()
    from gi.repository import Pango

    from crescent.ui.overlay_layer import apply_line_height
    if not hasattr(Pango, "attr_line_height_new"):
        pytest.skip("Pango < 1.50")

    class Label:
        def set_attributes(self, attrs):
            self.attrs = attrs

    labels = [Label(), Label()]
    apply_line_height(labels, 1.75)
    for label in labels:
        attr = label.attrs.get_attributes()[0]
        assert attr.klass.type == Pango.AttrType.LINE_HEIGHT
        assert attr.as_float().value == pytest.approx(1.75)


def _spawn_script(monkeypatch, script):
    from crescent.ui import overlay_layer as layer
    original = subprocess.Popen

    def spawn(_command, **kwargs):
        return original([sys.executable, "-c", script], **kwargs)

    monkeypatch.setattr(layer.subprocess, "Popen", spawn)


def test_child_readiness_and_liveness(monkeypatch):
    _spawn_script(monkeypatch, 'import sys; print(\'{"ready": true}\', flush=True)\n'
                  'for line in sys.stdin: print(\'{"applied": true}\', flush=True)')
    ov = LayerOverlay()
    try:
        assert ov.start()
        proc = ov._proc
        assert ov.is_alive
        assert ov.start() and ov._proc is proc
        ov.show_text("a", "b")
        proc.kill()
        proc.wait(timeout=2)
        assert not ov.is_alive
        with pytest.raises(RuntimeError, match="child exited"):
            ov.show_text("a", "b")
    finally:
        ov.close()
    assert proc.poll() is not None


def test_child_startup_crash_is_not_ready(monkeypatch):
    _spawn_script(monkeypatch, 'raise SystemExit(1)')
    ov = LayerOverlay()
    assert ov.start() is False
    assert not ov.is_alive
    assert "ready" in ov.last_error
    assert ov._proc is None


def test_child_readiness_timeout_cleans_up(monkeypatch):
    from crescent.ui import overlay_layer as layer
    _spawn_script(monkeypatch, 'import time; time.sleep(30)')
    monkeypatch.setattr(layer.select, "select", lambda *_args: ([], [], []))
    ov = LayerOverlay()
    assert not ov.start()
    assert ov._proc is None


def test_dead_child_can_restart(monkeypatch):
    _spawn_script(monkeypatch, 'import sys; print(\'{"ready": true}\', flush=True); sys.stdin.read()')
    ov = LayerOverlay()
    try:
        assert ov.start()
        old = ov._proc
        old.kill()
        old.wait(timeout=2)
        assert ov.start()
        assert ov._proc is not old and ov.is_alive
    finally:
        ov.close()


def test_child_render_failure_raises_instead_of_reporting_success(monkeypatch):
    _spawn_script(monkeypatch, 'import sys; print(\'{"ready": true}\', flush=True); '
                  'sys.stdin.readline(); raise SystemExit(1)')
    ov = LayerOverlay()
    try:
        assert ov.start()
        with pytest.raises(RuntimeError, match="acknowledge"):
            ov.show_text("src", "dst")
        assert not ov.is_alive
        assert ov._proc is None
    finally:
        ov.close()


def test_make_overlay_falls_back_on_startup_failure(monkeypatch):
    from crescent import session
    from crescent.ui import overlay, overlay_layer
    monkeypatch.setattr(session, "is_wayland_session", lambda: True)
    monkeypatch.setattr(overlay_layer, "available", lambda: True)
    monkeypatch.setattr(LayerOverlay, "start", lambda self: False)
    ov = overlay.make_overlay()
    assert isinstance(ov, overlay.OverlayWindow)


def test_gtk_capture_edges_are_monitor_local_and_always_click_through(monkeypatch):
    from types import SimpleNamespace as NS

    from crescent.ui import overlay_layer as layer
    windows = []
    shapes = []

    class Window:
        def __init__(self):
            self.visible = False
            self.destroyed = False
            self.anchors = {}
            self.margins = {}
            windows.append(self)

        def set_decorated(self, value):
            assert not value

        def set_accept_focus(self, value):
            assert not value

        def get_style_context(self):
            return NS(add_provider=lambda *_args: None)

        def set_size_request(self, w, h):
            self.size = (w, h)

        def connect(self, *_args):
            pass

        def realize(self):
            pass

        def get_window(self):
            return self

        def show(self):
            self.visible = True

        def destroy(self):
            self.destroyed = True
            self.visible = False

    monitors = [NS(get_geometry=lambda: NS(x=-100, y=0, width=100, height=100)),
                NS(get_geometry=lambda: NS(x=0, y=0, width=100, height=100))]
    shell = NS(
        Edge=NS(LEFT="left", TOP="top"), Layer=NS(OVERLAY="overlay"),
        KeyboardMode=NS(NONE="none"), init_for_window=lambda _w: None,
        set_namespace=lambda _w, name: None,
        set_layer=lambda w, value: setattr(w, "layer", value),
        set_keyboard_mode=lambda w, value: setattr(w, "keyboard", value),
        set_exclusive_zone=lambda w, value: setattr(w, "zone", value),
        set_monitor=lambda w, value: setattr(w, "monitor", value),
        set_anchor=lambda w, edge, value: w.anchors.update({edge: value}),
        set_margin=lambda w, edge, value: w.margins.update({edge: value}),
    )
    repository = NS(
        Gdk=NS(Display=NS(get_default=lambda: NS(
            get_n_monitors=lambda: 2, get_monitor=lambda i: monitors[i]))),
        Gtk=NS(Window=Window, CssProvider=lambda: NS(load_from_data=lambda _data: None),
               STYLE_PROVIDER_PRIORITY_APPLICATION=600), GtkLayerShell=shell)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    monkeypatch.setattr(layer, "apply_input_shape", lambda w, enabled: shapes.append(enabled) or True)
    edges = layer._GtkCaptureEdges()
    state = {"capture_regions": [{"x": -10, "y": 10, "w": 30, "h": 20}],
             "capture_show_edges": True, "hide": True, "click_through": False}
    edges.update(state)
    assert len(windows) == 6  # three strips on each output, no border at the seam
    assert shapes == [True] * 6
    assert all(w.visible and w.layer == "overlay" and w.keyboard == "none" and
               w.zone == -1 for w in windows)
    assert windows[0].margins == {"left": 90, "top": 10}
    assert windows[3].margins == {"left": 0, "top": 10}
    state["hide"] = False
    edges.update(state)
    assert len(windows) == 6  # subtitle visibility does not recreate the edges
    state["capture_show_edges"] = False
    edges.update(state)
    assert all(w.destroyed for w in windows)
    assert not edges.windows


def test_layer_overlay_batch_sends_once(monkeypatch):
    """A profile/settings change must not cost one round-trip per field."""
    sent = []
    ov = LayerOverlay(opacity=0.9, font_pt=14)
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.show_text("a", "b", "p")
    sent.clear()

    with ov.batch():
        ov.set_opacity(0.5)
        ov.set_font(22)
        ov.set_mode("bilingual")
        ov.set_offsets(10, -4)

    assert len(sent) == 1, sent
    msg = sent[0]
    assert msg["opacity"] == 0.5
    assert msg["font_pt"] == 22
    assert msg["mode"] == "bilingual"
    assert (msg["offset_x"], msg["offset_y"]) == (10, -4)
    # The visible line is preserved; only settings changed.
    assert (msg["src"], msg["dst"]) == ("a", "b")
    assert msg["hide"] is False


def test_layer_overlay_batch_skips_unchanged(monkeypatch):
    sent = []
    ov = LayerOverlay()
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.show_text("a", "b", "p")
    sent.clear()

    with ov.batch():
        ov.set_opacity(ov._plate_opacity)
        ov.set_font(ov._font_pt)

    assert sent == []


def test_layer_overlay_batch_flushes_capture_regions_before_first_show(monkeypatch):
    sent = []
    ov = LayerOverlay()
    monkeypatch.setattr(ov, "_send", sent.append)

    with ov.batch():
        ov.set_capture_regions([{"x": 10, "y": 20, "w": 100, "h": 50}], True, "#cba6f7", 2)

    assert len(sent) == 1
    assert sent[0]["hide"] is True
    assert sent[0]["capture_show_edges"] is True
    assert sent[0]["capture_regions"] == [{"x": 10, "y": 20, "w": 100, "h": 50}]


def test_format_overlay_dst_and_compute_layer_geometry():
    from crescent.ui.overlay_layer import (
        compute_layer_geometry,
        format_overlay_dst,
        format_provider_tag,
    )

    assert format_provider_tag("ollama-translategemma:translategemma:4b") == "translategemma:4b"
    assert format_provider_tag("ollama-generic:qwen2.5:7b") == "qwen2.5:7b"
    assert format_provider_tag("google") == "google"
    assert format_overlay_dst("Merhaba", "ollama-translategemma:translategemma:4b", False) == "Merhaba"
    assert format_overlay_dst("Merhaba", "ollama-translategemma:translategemma:4b", True) == (
        "[translategemma:4b] Merhaba"
    )
    assert format_overlay_dst("Merhaba", "google", True) == "[google] Merhaba"
    assert format_overlay_dst("Merhaba", "", True) == "Merhaba"

    manual = compute_layer_geometry(
        {"anchor": "manual", "region": {"x": 2000, "y": 100, "w": 300, "h": 80},
         "offset_x": 120, "offset_y": 250, "max_width_pct": 60},
        mon_x=1920, mon_y=0, mon_w=1920, mon_h=1080,
    )
    assert manual["anchors"] == {"left": True, "top": True}
    assert manual["margins"] == {"left": 200, "top": 350}
    assert manual["box_margin_h"] == 0
    assert manual["wrap_width"] == int(1920 * 0.6)

    above = compute_layer_geometry(
        {"anchor": "above", "region": {"x": 100, "y": 500, "w": 300, "h": 80},
         "offset_x": 0, "offset_y": -12, "max_width_pct": 50},
        mon_x=0, mon_y=0, mon_w=1920, mon_h=1080,
    )
    assert above["anchors"] == {"left": True, "right": True, "bottom": True}
    assert above["box_margin_h"] == 40
    assert above["wrap_width"] == int(1920 * 0.5) - 80


def test_pick_monitor_uses_manual_target_point(monkeypatch):
    from types import SimpleNamespace as NS

    from crescent.ui import overlay_layer as layer

    seen_points = []
    mon = NS(get_geometry=lambda: NS(x=1920, y=0, width=1920, height=1080))
    display = NS(
        get_monitor_at_point=lambda x, y: seen_points.append((x, y)) or mon,
        get_primary_monitor=lambda: mon,
        get_monitor=lambda _i: mon,
    )
    repository = NS(Gdk=NS(Display=NS(get_default=lambda: display)))
    monkeypatch.setitem(sys.modules, "gi.repository", repository)

    layer._pick_monitor({
        "anchor": "manual",
        "monitor": "auto",
        "region": {"x": 10, "y": 20, "w": 100, "h": 50},
        "offset_x": 2000,
        "offset_y": 500,
    })
    assert seen_points[-1] == (2010, 520)

    layer._pick_monitor({
        "anchor": "above",
        "monitor": "auto",
        "region": {"x": 10, "y": 20, "w": 100, "h": 50},
        "offset_x": 2000,
        "offset_y": 500,
    })
    assert seen_points[-1] == (60, 45)


def test_gtk_child_handle_line_sets_geometry_before_show_and_hides_provider(monkeypatch):
    import io
    from types import ModuleType
    from types import SimpleNamespace as NS

    from crescent.ui import overlay_layer as layer

    events = []
    watches = []

    class FakeWindow:
        def __init__(self):
            self.visible = False
            self.anchors = {}
            self.margins = {}

        def set_decorated(self, *_a): pass
        def set_app_paintable(self, *_a): pass
        def get_screen(self): return NS(get_rgba_visual=lambda: None)
        def set_skip_taskbar_hint(self, *_a): pass
        def set_skip_pager_hint(self, *_a): pass
        def set_sensitive(self, *_a): pass
        def get_window(self): return object()
        def connect(self, *_a): pass
        def add(self, *_a): pass
        def set_size_request(self, w, h): events.append(("win_size", w, h))
        def get_visible(self): return self.visible
        def show_all(self):
            self.visible = True
            events.append(("show_all", dict(self.anchors), dict(self.margins)))
        def hide(self):
            self.visible = False
            events.append(("hide",))
        def destroy(self): pass

    class FakeBox:
        def __init__(self, **_kw):
            self.margin_start = 0
        def set_margin_start(self, v):
            self.margin_start = v
            events.append(("box_margin_start", v))
        def set_margin_end(self, v):
            events.append(("box_margin_end", v))
        def get_margin_start(self): return self.margin_start
        def set_size_request(self, *_a): pass
        def pack_start(self, *_a): pass
        def get_preferred_height_for_width(self, _w): return (20, 40)

    class FakeLabel:
        def __init__(self, label=""):
            self.text = label
            self.visible = True
            self.lines = 0
        def set_name(self, name): self.name = name
        def set_line_wrap(self, *_a): pass
        def set_xalign(self, *_a): pass
        def set_justify(self, *_a): pass
        def set_selectable(self, *_a): pass
        def set_ellipsize(self, *_a): pass
        def set_attributes(self, *_a): pass
        def set_lines(self, n): self.lines = n
        def set_visible(self, v): self.visible = bool(v)
        def set_text(self, t):
            self.text = t
            events.append(("label_text", getattr(self, "name", ""), t))

    class FakeRevealer:
        def set_transition_type(self, *_a): pass
        def set_transition_duration(self, *_a): pass
        def add(self, *_a): pass
        def set_reveal_child(self, *_a): pass

    labels = []

    def make_label(label=""):
        lab = FakeLabel(label)
        labels.append(lab)
        return lab

    def main_loop():
        assert watches
        cb = watches[-1]
        while cb(0, None):
            pass

    shell = NS(
        is_supported=lambda: True,
        Edge=NS(LEFT="left", RIGHT="right", TOP="top", BOTTOM="bottom"),
        Layer=NS(OVERLAY="overlay"),
        KeyboardMode=NS(NONE="none"),
        init_for_window=lambda _w: None,
        set_namespace=lambda _w, _n: None,
        set_layer=lambda _w, _l: None,
        set_keyboard_mode=lambda _w, _m: None,
        set_monitor=lambda _w, _m: None,
        set_anchor=lambda w, e, v: w.anchors.__setitem__(e, v),
        set_margin=lambda w, e, v: w.margins.__setitem__(e, v),
    )
    mon = NS(get_geometry=lambda: NS(x=0, y=0, width=1920, height=1080))
    gdk = NS(Display=NS(get_default=lambda: NS(
        get_n_monitors=lambda: 1, get_monitor=lambda _i: mon,
        get_primary_monitor=lambda: mon, get_monitor_at_point=lambda _x, _y: mon)))
    gtk = NS(
        init_check=lambda: (True, []),
        Window=FakeWindow, Box=FakeBox, Label=make_label, Revealer=FakeRevealer,
        Orientation=NS(VERTICAL=1), Justification=NS(CENTER=1, LEFT=0),
        RevealerTransitionType=NS(CROSSFADE=1),
        CssProvider=lambda: NS(load_from_data=lambda _d: None),
        StyleContext=NS(add_provider_for_screen=lambda *_a: None),
        STYLE_PROVIDER_PRIORITY_APPLICATION=600,
        main=main_loop, main_quit=lambda: None,
    )
    glib = NS(
        IO_IN=1,
        io_add_watch=lambda _fd, _cond, cb: watches.append(cb) or 1,
        idle_add=lambda cb: cb(),
    )
    pango = NS(EllipsizeMode=NS(END=1), AttrList=lambda: NS(insert=lambda _a: None),
               attr_line_height_new=lambda v: v)

    gi_mod = ModuleType("gi")
    gi_mod.require_version = lambda *_a: None
    repo = ModuleType("gi.repository")
    repo.Gdk = gdk
    repo.GLib = glib
    repo.Gtk = gtk
    repo.GtkLayerShell = shell
    repo.Pango = pango
    monkeypatch.setitem(sys.modules, "gi", gi_mod)
    monkeypatch.setitem(sys.modules, "gi.repository", repo)
    monkeypatch.setattr(layer, "apply_input_shape", lambda *_a: True)

    payloads = [
        json.dumps({
            "src": "Hello", "dst": "Merhaba",
            "provider": "ollama-translategemma:translategemma:4b",
            "show_provider": False, "anchor": "manual", "max_lines": 2,
            "region": {"x": 100, "y": 150, "w": 200, "h": 50},
            "offset_x": 300, "offset_y": 400, "hide": False,
        }),
        json.dumps({
            "src": "Hello 2", "dst": "Merhaba 2",
            "provider": "ollama-translategemma:translategemma:4b",
            "show_provider": False, "anchor": "manual", "max_lines": 2,
            "region": {"x": 100, "y": 150, "w": 200, "h": 50},
            "offset_x": 300, "offset_y": 400, "hide": False,
        }),
    ]
    fake_stdin = io.StringIO("\n".join(payloads) + "\n")
    fake_stdin.fileno = lambda: 0
    monkeypatch.setattr(sys, "stdin", fake_stdin)

    assert layer._run_child() == 0
    show_events = [e for e in events if e[0] == "show_all"]
    assert len(show_events) == 1, "must show once, never re-map while visible"
    _tag, anchors, margins = show_events[0]
    assert anchors.get("left") is True and anchors.get("top") is True
    assert margins.get("left") == 400 and margins.get("top") == 550
    show_idx = next(i for i, e in enumerate(events) if e[0] == "show_all")
    text_idx = next(i for i, e in enumerate(events) if e[:2] == ("label_text", "dst"))
    assert text_idx < show_idx
    assert ("box_margin_start", 0) in events
    dst_lab = next(l for l in labels if getattr(l, "name", "") == "dst")
    src_lab = next(l for l in labels if getattr(l, "name", "") == "src")
    assert dst_lab.text == "Merhaba 2"
    assert src_lab.visible is False
    assert dst_lab.visible is True
    assert dst_lab.lines == 2


def test_gtk_capture_edges_input_shape_failure_is_non_fatal(monkeypatch):
    from types import SimpleNamespace as NS

    from crescent.ui import overlay_layer as layer

    destroyed = []

    class Window:
        def set_decorated(self, *_a): pass
        def set_accept_focus(self, *_a): pass
        def get_style_context(self): return NS(add_provider=lambda *_a: None)
        def set_size_request(self, *_a): pass
        def connect(self, *_a): pass
        def realize(self): pass
        def get_window(self): return self
        def show(self): raise AssertionError("must not show non-click-through edge")
        def destroy(self): destroyed.append(self)

    mon = NS(get_geometry=lambda: NS(x=0, y=0, width=100, height=100))
    shell = NS(
        Edge=NS(LEFT="left", TOP="top"), Layer=NS(OVERLAY="overlay"),
        KeyboardMode=NS(NONE="none"), init_for_window=lambda _w: None,
        set_namespace=lambda _w, _n: None, set_layer=lambda *_a: None,
        set_keyboard_mode=lambda *_a: None, set_exclusive_zone=lambda *_a: None,
        set_monitor=lambda *_a: None, set_anchor=lambda *_a: None,
        set_margin=lambda *_a: None,
    )
    repo = NS(
        Gdk=NS(Display=NS(get_default=lambda: NS(get_n_monitors=lambda: 1, get_monitor=lambda _i: mon))),
        Gtk=NS(Window=Window, CssProvider=lambda: NS(load_from_data=lambda _d: None),
               STYLE_PROVIDER_PRIORITY_APPLICATION=600),
        GtkLayerShell=shell,
    )
    monkeypatch.setitem(sys.modules, "gi.repository", repo)
    monkeypatch.setattr(layer, "apply_input_shape", lambda *_a: False)

    edges = layer._GtkCaptureEdges()
    edges.update({"capture_regions": [{"x": 10, "y": 10, "w": 40, "h": 20}], "capture_show_edges": True})
    assert destroyed and not edges.windows


def test_layer_overlay_close_resets_started(monkeypatch):
    _spawn_script(monkeypatch, 'import sys; print(\'{"ready": true}\', flush=True); sys.stdin.read()')
    ov = LayerOverlay()
    assert ov.start()
    assert ov._started is True
    ov.close()
    assert ov._started is False


def test_compute_layer_geometry_clamps_to_monitor():
    from crescent.ui.overlay_layer import compute_layer_geometry

    clamped = compute_layer_geometry(
        {"anchor": "manual", "region": {"x": 0, "y": 0, "w": 100, "h": 50},
         "offset_x": 5000, "offset_y": 5000, "max_width_pct": 50},
        mon_x=0, mon_y=0, mon_w=1920, mon_h=1080,
    )
    assert clamped["margins"]["left"] <= 1920 - 80
    assert clamped["margins"]["top"] <= 1080 - 40
