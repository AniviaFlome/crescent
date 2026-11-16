"""Layer-shell overlay (GTK3 + gtk-layer-shell).

Why a separate process: Qt/PySide6 has no layer-shell binding, and a normal
toplevel gets tiled or covered by a tiling compositor (niri). A wlr-layer-shell
surface with `layer=overlay` renders above fullscreen windows with **no
compositor configuration**.

Protocol: JSON lines on stdin, one object per update. Legacy keys
(``src``, ``dst``, ``provider``, ``opacity``, ``font_pt``, ``hide``) are kept
for compatibility; the new keys add mode, anchor, geometry and opacity split.

Run standalone:  python -m crescent.ui.overlay_layer
"""
from __future__ import annotations

import json
import os
import subprocess
import sys


def available() -> bool:
    """True when GTK3 + gtk-layer-shell GI bindings are importable."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gtk, GtkLayerShell  # noqa: F401
        return True
    except Exception:
        return False


class LayerOverlay:
    """Parent-side handle: spawns the GTK helper and feeds it JSON lines."""

    def __init__(self, opacity: float = 0.72, font_pt: int = 20):
        self._plate_opacity = float(opacity)
        self._text_opacity = 1.0
        self._src_opacity = 0.85
        self._font_pt = int(font_pt)
        self._mode = "translation"
        self._anchor = "above"
        self._offset_x = 0
        self._offset_y = -12
        self._max_width_pct = 60
        self._max_lines = 4
        self._click_through = True
        self._show_edges = False
        self._show_provider = True
        self._monitor = "auto"
        self._fade_ms = 120
        self._text_color = ""
        self._plate_color = ""
        self._src_color = ""
        self._edge_color = ""
        self._font_family = ""
        self._font_weight = "medium"
        self._text_align = "left"
        self._radius = 10
        self._pad_x = 14
        self._pad_y = 10
        self._line_height = 1.25
        self._region = {"x": 0, "y": 0, "w": 800, "h": 200}
        self._proc: subprocess.Popen | None = None
        self._last: dict = {}

    def start(self) -> bool:
        if self._proc is not None:
            return True
        try:
            # The nix wrapper injects site-packages via site.addsitedir, not
            # PYTHONPATH, so hand the child the parent's exact import path.
            env = os.environ.copy()
            env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
            self._proc = subprocess.Popen(
                [sys.executable, "-m", "crescent.ui.overlay_layer"],
                stdin=subprocess.PIPE, text=True, bufsize=1, env=env,
            )
        except Exception:
            self._proc = None
            return False
        return True

    def _send(self, payload: dict) -> None:
        if self._proc is None or self._proc.stdin is None:
            return
        try:
            self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()
        except Exception:
            self._proc = None

    def _payload(self, hide: bool = False) -> dict:
        return {
            # legacy keys
            "src": self._last.get("src", ""),
            "dst": self._last.get("dst", ""),
            "provider": self._last.get("provider", ""),
            "opacity": self._plate_opacity,
            "font_pt": self._font_pt,
            "hide": hide,
            # new keys
            "mode": self._mode,
            "anchor": self._anchor,
            "offset_x": self._offset_x,
            "offset_y": self._offset_y,
            "max_width_pct": self._max_width_pct,
            "max_lines": self._max_lines,
            "plate_opacity": self._plate_opacity,
            "text_opacity": self._text_opacity,
            "src_opacity": self._src_opacity,
            "click_through": self._click_through,
            "show_edges": self._show_edges,
            "show_provider": self._show_provider,
            "monitor": self._monitor,
            "fade_ms": self._fade_ms,
            "text_color": self._text_color,
            "plate_color": self._plate_color,
            "src_color": self._src_color,
            "edge_color": self._edge_color,
            "font_family": self._font_family,
            "font_weight": self._font_weight,
            "text_align": self._text_align,
            "radius": self._radius,
            "pad_x": self._pad_x,
            "pad_y": self._pad_y,
            "line_height": self._line_height,
            "region": dict(self._region),
        }

    def _emit(self, hide: bool = False) -> None:
        self._last = self._payload(hide)
        self._send(self._last)

    def show_text(self, src: str, dst: str, provider: str = "") -> None:
        self._last["src"] = src
        self._last["dst"] = dst
        self._last["provider"] = provider
        self._emit(False)

    def show_error(self, src: str, err: str) -> None:
        self.show_text(src, err, "err")

    def set_opacity(self, opacity: float) -> None:
        self.set_plate_opacity(opacity)

    def set_plate_opacity(self, opacity: float) -> None:
        self._plate_opacity = float(opacity)
        if self._last:
            self._emit(False)

    def set_text_opacity(self, opacity: float) -> None:
        self._text_opacity = float(opacity)
        if self._last:
            self._emit(False)

    def set_src_opacity(self, opacity: float) -> None:
        self._src_opacity = float(opacity)
        if self._last:
            self._emit(False)

    def set_font(self, font_pt: int) -> None:
        self._font_pt = int(font_pt)
        if self._last:
            self._emit(False)

    def set_mode(self, mode: str) -> None:
        self._mode = mode if mode in ("translation", "bilingual", "source") else "translation"
        if self._last:
            self._emit(False)

    def set_anchor(self, anchor: str) -> None:
        self._anchor = anchor if anchor in ("above", "below", "top", "bottom", "manual") else "above"
        if self._last:
            self._emit(False)

    def set_offsets(self, x: int, y: int) -> None:
        self._offset_x = int(x)
        self._offset_y = int(y)
        if self._last:
            self._emit(False)

    def set_max_lines(self, lines: int) -> None:
        self._max_lines = max(1, int(lines))
        if self._last:
            self._emit(False)

    def set_max_width(self, pct: int) -> None:
        self._max_width_pct = max(10, min(100, int(pct)))
        if self._last:
            self._emit(False)

    def set_click_through(self, enabled: bool) -> None:
        self._click_through = bool(enabled)
        if self._last:
            self._emit(False)

    def set_show_edges(self, enabled: bool) -> None:
        self._show_edges = bool(enabled)
        if self._last:
            self._emit(False)

    def set_show_provider(self, enabled: bool) -> None:
        self._show_provider = bool(enabled)
        if self._last:
            self._emit(False)

    def set_text_color(self, value: str) -> None:
        self._text_color = str(value or "").strip()
        if self._last:
            self._emit(False)

    def set_plate_color(self, value: str) -> None:
        self._plate_color = str(value or "").strip()
        if self._last:
            self._emit(False)

    def set_src_color(self, value: str) -> None:
        self._src_color = str(value or "").strip()
        if self._last:
            self._emit(False)

    def set_edge_color(self, value: str) -> None:
        self._edge_color = str(value or "").strip()
        if self._last:
            self._emit(False)

    def set_font_family(self, value: str) -> None:
        self._font_family = str(value or "").strip()
        if self._last:
            self._emit(False)

    def set_font_weight(self, value: str) -> None:
        v = str(value or "medium").strip().lower()
        self._font_weight = v if v in ("regular", "medium", "bold") else "medium"
        if self._last:
            self._emit(False)

    def set_text_align(self, value: str) -> None:
        v = str(value or "left").strip().lower()
        self._text_align = v if v in ("left", "center") else "left"
        if self._last:
            self._emit(False)

    def set_radius(self, value: int) -> None:
        self._radius = max(0, min(24, int(value)))
        if self._last:
            self._emit(False)

    def set_padding(self, x: int, y: int) -> None:
        self._pad_x = max(0, min(48, int(x)))
        self._pad_y = max(0, min(48, int(y)))
        if self._last:
            self._emit(False)

    def set_line_height(self, value: float) -> None:
        try:
            v = float(value)
        except (TypeError, ValueError):
            v = 1.25
        self._line_height = max(1.0, min(2.0, v))
        if self._last:
            self._emit(False)

    def set_monitor(self, monitor: str) -> None:
        self._monitor = str(monitor or "auto")
        if self._last:
            self._emit(False)

    def set_fade(self, ms: int) -> None:
        self._fade_ms = max(0, int(ms))
        if self._last:
            self._emit(False)

    def set_region(self, x: int, y: int, w: int, h: int) -> None:
        self._region = {"x": int(x), "y": int(y), "w": int(w), "h": int(h)}
        if self._last:
            self._emit(False)

    def hide(self) -> None:
        # Always emit, even before the first show_text: the GTK child
        # starts hidden now, but older children show a placeholder on
        # startup, and pause() must be able to remove it. "Hidden" means
        # the surface is unmapped (removed), so it can never intercept
        # clicks.
        self._emit(True)

    def show(self) -> None:
        if self._last:
            self._emit(False)

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            self._proc.stdin and self._proc.stdin.close()
        except Exception:
            pass
        try:
            self._proc.terminate()
        except Exception:
            pass
        self._proc = None


# --------------------------------------------------------------------------
# Child process: GTK layer-shell window
# --------------------------------------------------------------------------

def _monitor_geometry():
    """(width, height) of the primary monitor, or a sane fallback."""
    try:
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        geo = monitor.get_geometry()
        return int(geo.width), int(geo.height)
    except Exception:
        return 1280, 720


def _monitor_width() -> int:
    return _monitor_geometry()[0]


def _max_height() -> int:
    """Cap for the overlay surface: at most ~45% of the monitor height."""
    return max(120, int(_monitor_geometry()[1] * 0.45))


def _pick_monitor(state: dict):
    """Return (monitor, geometry) for the configured monitor / region."""
    try:
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display is None:
            return None, None
        region = state.get("region") or {}
        rx = int(region.get("x", 0)) + int(region.get("w", 0)) // 2
        ry = int(region.get("y", 0)) + int(region.get("h", 0)) // 2
        wanted = str(state.get("monitor", "auto") or "auto")
        monitor = None
        if wanted != "auto":
            for i in range(display.get_n_monitors()):
                m = display.get_monitor(i)
                model = (m.get_model() or "") + " " + (m.get_manufacturer() or "")
                if wanted.lower() in model.lower():
                    monitor = m
                    break
        if monitor is None:
            try:
                monitor = display.get_monitor_at_point(rx, ry)
            except Exception:
                monitor = display.get_primary_monitor() or display.get_monitor(0)
        geo = monitor.get_geometry()
        return monitor, geo
    except Exception:
        return None, None


def _empty_region():
    """An empty cairo input region (click-through), or None if unavailable."""
    try:
        import cairo
        return cairo.Region()
    except Exception:
        pass
    try:
        # Gdk can create an empty region without pycairo.
        from gi.repository import Gdk
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = 0, 0, 0, 0
        try:
            return Gdk.cairo_region_create_rectangle(rect)
        except Exception:
            pass
    except Exception:
        pass
    return None


def apply_input_shape(gdk_win, click_through: bool) -> bool:
    """Apply (or clear) the empty input shape on a Gdk window.

    GDK3's ``gdk_window_input_shape_combine_region`` takes
    ``(region, offset_x, offset_y)`` — earlier code passed only the region,
    so every call raised ``takes exactly 4 arguments (2 given)`` and the
    overlay kept swallowing clicks. Returns True on success, False when
    no cairo region backend is available (caller falls back to an
    insensitive window). Never raises.
    """
    try:
        if gdk_win is None:
            return False
        if click_through:
            region = _empty_region()
            if region is None:
                return False
            gdk_win.input_shape_combine_region(region, 0, 0)
        else:
            gdk_win.input_shape_combine_region(None, 0, 0)
        return True
    except Exception:
        return False


def _run_child() -> int:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    gi.require_version("Pango", "1.0")
    from gi.repository import Gdk, Gtk, GtkLayerShell, GLib, Pango

    state = {
        "opacity": 0.72,
        "plate_opacity": 0.72,
        "text_opacity": 1.0,
        "src_opacity": 0.85,
        "font_pt": 20,
        "mode": "translation",
        "anchor": "above",
        "offset_x": 0,
        "offset_y": -12,
        "max_width_pct": 60,
        "max_lines": 4,
        "click_through": True,
        "show_edges": False,
        "show_provider": True,
        "monitor": "auto",
        "fade_ms": 120,
        "text_color": "",
        "plate_color": "",
        "src_color": "",
        "edge_color": "",
        "font_family": "",
        "font_weight": "medium",
        "text_align": "left",
        "radius": 10,
        "pad_x": 14,
        "pad_y": 10,
        "line_height": 1.25,
        "region": {"x": 0, "y": 0, "w": 800, "h": 200},
    }

    win = Gtk.Window()
    win.set_decorated(False)
    win.set_app_paintable(True)
    win.set_skip_taskbar_hint(True)
    win.set_skip_pager_hint(True)

    GtkLayerShell.init_for_window(win)
    GtkLayerShell.set_namespace(win, "crescent")
    GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
    GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    box.set_margin_start(40)
    box.set_margin_end(40)
    # Pin the wrap width. Without this GTK lays the wrapped label out at width
    # 0 before the first configure, so the natural height explodes (~one line
    # per character) and the surface grows to the full screen height.
    wrap = {"width": max(200, _monitor_width() - 80)}
    box.set_size_request(wrap["width"], -1)

    src_label = Gtk.Label(label="")
    dst_label = Gtk.Label(label="Crescent - pick a region to start")
    src_label.set_name("src")
    dst_label.set_name("dst")
    for lab in (src_label, dst_label):
        lab.set_line_wrap(True)
        lab.set_xalign(0.0)
        lab.set_selectable(False)
        lab.set_ellipsize(Pango.EllipsizeMode.END)
        box.pack_start(lab, False, False, 0)

    revealer = Gtk.Revealer()
    revealer.set_transition_type(Gtk.RevealerTransitionType.CROSSFADE)
    revealer.set_transition_duration(int(state["fade_ms"]))
    revealer.add(box)
    win.add(revealer)

    css = Gtk.CssProvider()
    # Register once; reloading the same provider updates the style in place.
    Gtk.StyleContext.add_provider_for_screen(
        win.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _hex_rgb(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
        try:
            v = str(value or "").strip().lstrip("#")
            if len(v) == 6:
                return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
        except Exception:
            pass
        return fallback

    def apply_style() -> None:
        plate = max(0.0, min(1.0, float(state["plate_opacity"])))
        text_a = max(0.0, min(1.0, float(state["text_opacity"])))
        try:
            src_a = max(0.0, min(1.0, float(state.get("src_opacity", 0.85))))
        except Exception:
            src_a = 0.85
        size = int(state["font_pt"])
        src_size = max(9, size - 4)
        tr, tg, tb = _hex_rgb(state.get("text_color", ""), (205, 214, 244))
        pr, pg, pb = _hex_rgb(state.get("plate_color", ""), (17, 17, 27))
        sr, sg, sb = _hex_rgb(state.get("src_color", "") or state.get("text_color", ""),
                              (166, 173, 200))
        er, eg, eb = _hex_rgb(state.get("edge_color", "") or state.get("text_color", ""),
                              (205, 214, 244))
        radius = max(0, min(24, int(state.get("radius", 10))))
        try:
            pad_x = max(0, min(48, int(state.get("pad_x", 14))))
        except Exception:
            pad_x = 14
        try:
            pad_y = max(0, min(48, int(state.get("pad_y", 10))))
        except Exception:
            pad_y = 10
        try:
            lh = max(1.0, min(2.0, float(state.get("line_height", 1.25))))
        except Exception:
            lh = 1.25
        edge = (f"border-width: 1px; border-style: solid; "
                f"border-color: rgba({er}, {eg}, {eb}, 0.35);"
                if state.get("show_edges", False) else "border-width: 0;")
        family = str(state.get("font_family", "") or "").strip()
        family_css = f"font-family: '{family}'; " if family else ""
        weight = str(state.get("font_weight", "medium") or "medium").lower()
        weight_css = {"regular": "400", "medium": "500", "bold": "700"}.get(weight, "500")
        align = str(state.get("text_align", "left") or "left").lower()
        xalign = 0.5 if align == "center" else 0.0
        try:
            src_label.set_xalign(xalign)
            dst_label.set_xalign(xalign)
        except Exception:
            pass
        css.load_from_data(f"""
            window {{ background: transparent; }}
            label {{
                color: rgba({tr}, {tg}, {tb}, {text_a:.2f});
                background-color: rgba({pr}, {pg}, {pb}, {plate:.2f});
                border-radius: {radius}px;
                {edge}
                padding: {pad_y}px {pad_x}px;
                font-size: {size}pt;
                {family_css}font-weight: {weight_css};
                line-height: {lh:.2f};
            }}
            label#src {{
                color: rgba({sr}, {sg}, {sb}, {src_a:.2f});
                font-size: {src_size}pt;
                padding: {max(4, pad_y - 4)}px {pad_x}px;
            }}
        """.encode())

    def apply_mode() -> None:
        mode = state.get("mode", "translation")
        src_label.set_visible(mode in ("bilingual", "source"))
        dst_label.set_visible(mode in ("translation", "bilingual"))

    def apply_max_lines() -> None:
        lines = max(1, int(state.get("max_lines", 4)))
        for lab in (src_label, dst_label):
            lab.set_lines(lines)
            lab.set_ellipsize(Pango.EllipsizeMode.END)

    def clear_anchors() -> None:
        for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT,
                     GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
            GtkLayerShell.set_anchor(win, edge, False)
            GtkLayerShell.set_margin(win, edge, 0)

    def apply_geometry() -> None:
        monitor, geo = _pick_monitor(state)
        if monitor is not None:
            try:
                GtkLayerShell.set_monitor(win, monitor)
            except Exception:
                pass
        clear_anchors()
        anchor = state.get("anchor", "above")
        region = state.get("region") or {}
        rx = int(region.get("x", 0))
        ry = int(region.get("y", 0))
        rw = int(region.get("w", 0))
        rh = int(region.get("h", 0))
        ox = int(state.get("offset_x", 0))
        oy = int(state.get("offset_y", 0))
        mon_x = int(getattr(geo, "x", 0)) if geo is not None else 0
        mon_y = int(getattr(geo, "y", 0)) if geo is not None else 0
        mon_w = int(getattr(geo, "width", _monitor_width())) if geo is not None else _monitor_width()
        mon_h = int(getattr(geo, "height", _monitor_geometry()[1])) if geo is not None else _monitor_geometry()[1]
        pct = max(10, min(100, int(state.get("max_width_pct", 60))))
        target_w = max(320, int(mon_w * pct / 100))
        wrap["width"] = max(200, target_w - 80)
        box.set_size_request(wrap["width"], -1)
        side = max(0, (mon_w - target_w) // 2)
        rel_y = ry - mon_y
        if anchor == "above":
            for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT, GtkLayerShell.Edge.BOTTOM):
                GtkLayerShell.set_anchor(win, edge, True)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.LEFT, side)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.RIGHT, side)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.BOTTOM,
                                     max(12, mon_h - rel_y + 12 + oy))
        elif anchor == "below":
            for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT, GtkLayerShell.Edge.TOP):
                GtkLayerShell.set_anchor(win, edge, True)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.LEFT, side)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.RIGHT, side)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.TOP,
                                     max(12, rel_y + rh + 12 + oy))
        elif anchor == "top":
            for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT, GtkLayerShell.Edge.TOP):
                GtkLayerShell.set_anchor(win, edge, True)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.LEFT, side)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.RIGHT, side)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.TOP, max(12, 24 + oy))
        elif anchor == "bottom":
            for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT, GtkLayerShell.Edge.BOTTOM):
                GtkLayerShell.set_anchor(win, edge, True)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.LEFT, side)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.RIGHT, side)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.BOTTOM, max(12, 24 + oy))
        else:
            GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.LEFT, True)
            GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.TOP, True)
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.LEFT, max(0, rx - mon_x + ox))
            GtkLayerShell.set_margin(win, GtkLayerShell.Edge.TOP, max(0, rel_y + oy))
        relayout()

    _warned: list[bool] = []

    def make_click_through() -> None:
        """Empty input region: the overlay never swallows game clicks."""
        try:
            gdk_win = win.get_window()
            if gdk_win is None:
                return
            if apply_input_shape(gdk_win, bool(state.get("click_through", True))):
                try:
                    win.set_sensitive(True)
                except Exception:
                    pass
                return
            # No cairo region backend: fall back to an insensitive window.
            # Hidden windows never intercept, and visible ones at least
            # don't take focus (keyboard mode NONE is set).
            win.set_sensitive(False)
        except Exception as e:
            if not _warned:
                _warned.append(True)
                try:
                    import sys as _sys
                    _sys.stderr.write(f"crescent overlay: click-through failed: {e}\n")
                except Exception:
                    pass

    win.connect("realize", lambda _w: make_click_through())
    # Some compositors reset the input shape when the surface is
    # (re)mapped; re-apply after every map so click-through sticks.
    win.connect("map-event", lambda _w, _e: (make_click_through(), False)[1])

    def handle_line(line: str) -> bool:
        line = line.strip()
        if not line:
            return True
        try:
            msg = json.loads(line)
        except Exception:
            return True
        if msg.get("hide"):
            # Removed, not just hidden: unmap the surface so it can never
            # intercept clicks, and collapse the revealer so a re-show
            # starts from a clean state.
            try:
                revealer.set_reveal_child(False)
            except Exception:
                pass
            win.hide()
            return True
        if not win.get_visible():
            win.show_all()
        state["opacity"] = float(msg.get("opacity", state["opacity"]))
        state["plate_opacity"] = float(msg.get("plate_opacity", state["opacity"]))
        state["text_opacity"] = float(msg.get("text_opacity", state["text_opacity"]))
        state["src_opacity"] = float(msg.get("src_opacity", state.get("src_opacity", 0.85)))
        state["font_pt"] = int(msg.get("font_pt", state["font_pt"]))
        state["mode"] = str(msg.get("mode", state["mode"]))
        state["anchor"] = str(msg.get("anchor", state["anchor"]))
        state["offset_x"] = int(msg.get("offset_x", state["offset_x"]))
        state["offset_y"] = int(msg.get("offset_y", state["offset_y"]))
        state["max_width_pct"] = int(msg.get("max_width_pct", state["max_width_pct"]))
        state["max_lines"] = int(msg.get("max_lines", state["max_lines"]))
        state["click_through"] = bool(msg.get("click_through", state["click_through"]))
        state["show_edges"] = bool(msg.get("show_edges", state.get("show_edges", False)))
        state["show_provider"] = bool(msg.get("show_provider", state.get("show_provider", True)))
        state["monitor"] = str(msg.get("monitor", state["monitor"]))
        state["fade_ms"] = int(msg.get("fade_ms", state["fade_ms"]))
        for _k in ("text_color", "plate_color", "src_color", "edge_color",
                   "font_family", "font_weight", "text_align"):
            if _k in msg:
                state[_k] = str(msg.get(_k, state.get(_k, "")) or "")
        for _k in ("radius", "pad_x", "pad_y"):
            if _k in msg:
                try:
                    state[_k] = int(msg.get(_k, state.get(_k, 10)))
                except (TypeError, ValueError):
                    pass
        if "line_height" in msg:
            try:
                state["line_height"] = float(msg.get("line_height", state.get("line_height", 1.25)))
            except (TypeError, ValueError):
                pass
        if isinstance(msg.get("region"), dict):
            state["region"] = msg["region"]
        try:
            revealer.set_transition_duration(max(0, state["fade_ms"]))
            revealer.set_reveal_child(True)
        except Exception:
            pass
        apply_style()
        apply_mode()
        apply_max_lines()
        apply_geometry()
        make_click_through()
        src_label.set_text(str(msg.get("src", "")))
        provider = str(msg.get("provider", ""))
        dst = str(msg.get("dst", ""))
        show_prov = bool(state.get("show_provider", True))
        dst_label.set_text(f"[{provider}] {dst}" if (provider and show_prov) else dst)
        relayout()
        # Never re-map here: show_all() on an already mapped layer surface
        # recreates it and drops the anchors (overlay jumps to the top).
        return True

    def relayout() -> None:
        """Size the surface to the wrapped text, capped to the screen.

        gtk-layer-shell has no set_size(); the surface follows the window's
        size request. The height must be computed for the real wrap width,
        because the labels' natural height is a single line (their natural
        width is the whole text).
        """
        _min_h, natural_h = box.get_preferred_height_for_width(wrap["width"])
        win.set_size_request(-1, min(int(natural_h), _max_height()))

    def on_size_allocate(_widget, alloc) -> None:
        """Track the real surface width (multi-monitor) and re-wrap."""
        width = max(200, int(alloc.width) - 80)
        if abs(wrap["width"] - width) > 1:
            wrap["width"] = width
            box.set_size_request(width, -1)
            relayout()

    win.connect("size-allocate", on_size_allocate)

    def on_stdin(_fd, condition):
        try:
            line = sys.stdin.readline()
        except Exception:
            return False
        if not line:
            Gtk.main_quit()
            return False
        handle_line(line)
        return True

    GLib.io_add_watch(sys.stdin.fileno(), GLib.IO_IN, on_stdin)

    # Start hidden: no placeholder surface. The first show_text maps it.
    # (Previously show_all() here left a "pick a region" banner on screen
    # that pause()/hide() could not remove, swallowing game clicks.)
    win.hide()
    apply_style()
    apply_mode()
    apply_max_lines()
    apply_geometry()
    make_click_through()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_child())
