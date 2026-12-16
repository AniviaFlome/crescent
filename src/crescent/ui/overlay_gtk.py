"""GTK child-process rendering helpers: monitors, capture edges, in-place canvas."""
from __future__ import annotations

import sys

from .overlay_geometry import _capture_edge_rects
from .overlay_style import _hex_rgb, _safe_color


def _apply_input_shape(gdk_win, click_through: bool) -> bool:
    """Resolve through the facade so monkeypatches on overlay_layer apply."""
    from . import overlay_layer
    return overlay_layer.apply_input_shape(gdk_win, click_through)


def _monitor_geometry():
    """ of the primary monitor, or a sane fallback."""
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


def _max_height(mon_h: int | None = None) -> int:
    """Cap for the overlay surface: at most ~45% of the monitor height."""
    h = int(mon_h) if mon_h is not None else _monitor_geometry()[1]
    return max(120, int(h * 0.45))


def _pick_monitor(state: dict):
    """Return for the configured monitor / region."""
    try:
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display is None:
            return None, None
        region = state.get("region") or {}
        if str(state.get("anchor", "above") or "above") == "manual":
            rx = int(region.get("x", 0)) + int(state.get("offset_x", 0))
            ry = int(region.get("y", 0)) + int(state.get("offset_y", 0))
        else:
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
    """An empty cairo input region, or None if unavailable."""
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


class _GtkCaptureEdges:
    def __init__(self):
        self.windows = []
        self.signature = None

    def update(self, state: dict) -> None:
        from gi.repository import Gdk, Gtk, GtkLayerShell
        regions = state.get("capture_regions", [])
        color = _safe_color(state.get("capture_edge_color"), "#cba6f7")
        width = max(1, min(20, int(state.get("capture_edge_width", 2))))
        display = Gdk.Display.get_default()
        monitors = [display.get_monitor(i) for i in range(display.get_n_monitors())]
        signature = (repr(regions), state.get("capture_show_edges", False), color, width,
                     tuple((m.get_geometry().x, m.get_geometry().y,
                            m.get_geometry().width, m.get_geometry().height) for m in monitors))
        if signature == self.signature:
            return
        self.close()
        self.signature = signature
        if not state.get("capture_show_edges", False):
            return
        css = Gtk.CssProvider()
        css.load_from_data(f"window {{ background-color: {color}; }}".encode())
        for monitor in monitors:
            geo = monitor.get_geometry()
            for x, y, w, h in _capture_edge_rects(
                    regions, width, (geo.x, geo.y, geo.width, geo.height)):
                win = Gtk.Window()
                self.windows.append(win)
                win.set_decorated(False)
                win.set_accept_focus(False)
                win.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
                GtkLayerShell.init_for_window(win)
                GtkLayerShell.set_namespace(win, "crescent-capture-edges")
                GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
                GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
                GtkLayerShell.set_exclusive_zone(win, -1)
                GtkLayerShell.set_monitor(win, monitor)
                for edge, margin in ((GtkLayerShell.Edge.LEFT, x - geo.x),
                                     (GtkLayerShell.Edge.TOP, y - geo.y)):
                    GtkLayerShell.set_anchor(win, edge, True)
                    GtkLayerShell.set_margin(win, edge, margin)
                win.set_size_request(w, h)

                def input_shape(window, *_args):
                    if not _apply_input_shape(window.get_window(), True):
                        # Insensitivity does NOT make a Wayland surface click-through:
                        # drop capture edge windows locally without killing the subtitle child.
                        print("crescent overlay: capture edges click-through unavailable; disabling edges",
                              file=sys.stderr, flush=True)
                        self.close()
                    return False

                win.connect("realize", input_shape)
                win.connect("map-event", input_shape)
                win.realize()
                if not _apply_input_shape(win.get_window(), True):
                    print("crescent overlay: capture edges click-through unavailable; disabling edges",
                          file=sys.stderr, flush=True)
                    self.close()
                    return
                win.show()

    def close(self) -> None:
        for window in self.windows:
            window.destroy()
        self.windows.clear()
        self.signature = None


def _rounded_rect_path(cr, x: float, y: float, w: float, h: float, r: float) -> None:
    import math
    r = max(0.0, min(r, w * 0.5, h * 0.5))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi * 0.5, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi * 0.5)
    cr.arc(x + r, y + h - r, r, math.pi * 0.5, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


class _GtkInplaceCanvas:
    """Full-monitor transparent click-through Cairo/PangoCairo canvas for in-place blocks."""

    def __init__(self):
        self.win = None
        self.area = None
        self.blocks: list[dict] = []
        self.mon_x = 0
        self.mon_y = 0
        self.mon_w = 1920
        self.mon_h = 1080
        self.font_override = ""
        self._patch_cache: dict[str, object] = {}

    def _ensure_window(self, monitor):
        from gi.repository import Gtk, GtkLayerShell

        if self.win is None:
            win = Gtk.Window()
            win.set_decorated(False)
            win.set_app_paintable(True)
            win.set_accept_focus(False)
            win.set_skip_taskbar_hint(True)
            win.set_skip_pager_hint(True)
            visual = win.get_screen().get_rgba_visual()
            if visual is not None:
                win.set_visual(visual)
            GtkLayerShell.init_for_window(win)
            GtkLayerShell.set_namespace(win, "crescent-inplace")
            GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
            GtkLayerShell.set_exclusive_zone(win, -1)
            for edge in (
                GtkLayerShell.Edge.LEFT,
                GtkLayerShell.Edge.RIGHT,
                GtkLayerShell.Edge.TOP,
                GtkLayerShell.Edge.BOTTOM,
            ):
                GtkLayerShell.set_anchor(win, edge, True)
                GtkLayerShell.set_margin(win, edge, 0)

            area = Gtk.DrawingArea()
            area.connect("draw", self._on_draw)
            win.add(area)

            def _click_through(w, *_args):
                _apply_input_shape(w.get_window(), True)
                return False

            win.connect("realize", _click_through)
            win.connect("map-event", _click_through)
            self.win = win
            self.area = area

        if monitor is not None:
            try:
                GtkLayerShell.set_monitor(self.win, monitor)
            except Exception:
                pass

    def _decode_patch(self, b64: str):
        if not b64:
            return None
        if b64 in self._patch_cache:
            return self._patch_cache[b64]
        try:
            import base64
            import io

            import cairo

            raw = base64.b64decode(b64)
            surf = cairo.ImageSurface.create_from_png(io.BytesIO(raw))
            if len(self._patch_cache) > 64:
                self._patch_cache.clear()
            self._patch_cache[b64] = surf
            return surf
        except Exception:
            return None

    def _on_draw(self, _widget, cr) -> bool:
        try:
            import cairo
            import gi
            gi.require_version("PangoCairo", "1.0")
            from gi.repository import Pango, PangoCairo
        except Exception:
            return False

        from ..inplace import ARCHETYPE_FONTS

        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        for blk in self.blocks:
            dst = str(blk.get("dst", "") or "").strip()
            if not dst:
                continue
            bx = float(blk.get("x", 0.0)) - self.mon_x
            by = float(blk.get("y", 0.0)) - self.mon_y
            bw = max(8.0, float(blk.get("w", 0.0)))
            bh = max(8.0, float(blk.get("h", 0.0)))
            style = blk.get("style") or {}

            # 1. Background erasure / blend
            pad_x, pad_y = 4.0, 2.0
            rx, ry, rw, rh = bx - pad_x, by - pad_y, bw + pad_x * 2.0, bh + pad_y * 2.0
            bg_mode = str(style.get("bg_mode", "solid") or "solid")
            patch_surf = self._decode_patch(str(style.get("bg_patch_b64", "") or "")) if bg_mode == "inpaint" else None
            if patch_surf is not None:
                cr.save()
                _rounded_rect_path(cr, rx, ry, rw, rh, 4.0)
                cr.clip()
                sx = rw / max(1.0, float(patch_surf.get_width()))
                sy = rh / max(1.0, float(patch_surf.get_height()))
                cr.translate(rx, ry)
                cr.scale(sx, sy)
                cr.set_source_surface(patch_surf, 0.0, 0.0)
                cr.paint()
                cr.restore()
            else:
                br, bg, bb = _hex_rgb(style.get("bg_color", ""), (17, 17, 27))
                _rounded_rect_path(cr, rx, ry, rw, rh, 4.0)
                if bg_mode == "gradient" and style.get("bg_color_bottom"):
                    br2, bg2, bb2 = _hex_rgb(style.get("bg_color_bottom", ""), (br, bg, bb))
                    pat = cairo.LinearGradient(rx, ry, rx, ry + rh)
                    pat.add_color_stop_rgba(0.0, br / 255.0, bg / 255.0, bb / 255.0, 0.96)
                    pat.add_color_stop_rgba(1.0, br2 / 255.0, bg2 / 255.0, bb2 / 255.0, 0.96)
                    cr.set_source(pat)
                else:
                    cr.set_source_rgba(br / 255.0, bg / 255.0, bb / 255.0, 0.96)
                cr.fill()

            # 2. Auto-fit PangoCairo layout
            archetype = str(style.get("font_archetype", "sans") or "sans")
            family = self.font_override or ARCHETYPE_FONTS.get(archetype, "Inter, Sans")
            orig_px = max(10, min(72, int(style.get("font_px", 18) or 18)))
            min_px = max(10, int(orig_px * 0.65))
            weight_num = max(300, min(800, int(style.get("font_weight", 500) or 500)))
            align_str = str(blk.get("alignment", "left") or "left")
            pango_align = {
                "center": Pango.Alignment.CENTER,
                "right": Pango.Alignment.RIGHT,
            }.get(align_str, Pango.Alignment.LEFT)

            max_w = min(bw * 1.15, max(bw, self.mon_w - bx - 8.0))
            layout = PangoCairo.create_layout(cr)
            layout.set_text(dst, -1)
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)
            layout.set_alignment(pango_align)
            layout.set_width(int(max_w * Pango.SCALE))

            font_px = orig_px
            while True:
                desc = Pango.FontDescription.from_string(f"{family} {font_px}px")
                try:
                    desc.set_weight(Pango.Weight(weight_num))
                except Exception:
                    pass
                layout.set_font_description(desc)
                _ink, logical = layout.get_pixel_extents()
                if logical.height <= bh * 1.18 or font_px <= min_px:
                    break
                font_px -= 1

            _ink, logical = layout.get_pixel_extents()
            tx = bx
            ty = by + max(0.0, (bh - logical.height) * 0.5)

            # 3. Drop shadow
            sh_col = str(style.get("shadow_color", "") or "")
            sh_dx = float(style.get("shadow_dx", 0.0) or 0.0)
            sh_dy = float(style.get("shadow_dy", 0.0) or 0.0)
            if sh_col and (sh_dx or sh_dy):
                sr, sg, sb = _hex_rgb(sh_col, (0, 0, 0))
                cr.save()
                cr.move_to(tx + sh_dx, ty + sh_dy)
                cr.set_source_rgba(sr / 255.0, sg / 255.0, sb / 255.0, 0.72)
                PangoCairo.show_layout(cr, layout)
                cr.restore()

            # 4. Outline stroke + foreground fill
            fr, fg, fb = _hex_rgb(style.get("fg_color", ""), (255, 255, 255))
            out_col = str(style.get("outline_color", "") or "")
            out_w = float(style.get("outline_width", 0.0) or 0.0)
            cr.save()
            cr.move_to(tx, ty)
            if out_col and out_w > 0.0:
                or_, og, ob = _hex_rgb(out_col, (0, 0, 0))
                PangoCairo.layout_path(cr, layout)
                cr.set_source_rgba(or_ / 255.0, og / 255.0, ob / 255.0, 0.95)
                cr.set_line_width(out_w * 2.0)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.stroke_preserve()
                cr.set_source_rgba(fr / 255.0, fg / 255.0, fb / 255.0, 1.0)
                cr.fill()
            else:
                cr.set_source_rgba(fr / 255.0, fg / 255.0, fb / 255.0, 1.0)
                PangoCairo.show_layout(cr, layout)
            cr.restore()

        return False

    def show_blocks(self, blocks: list[dict], monitor, geo, font_override: str = "") -> None:
        self.blocks = list(blocks or [])
        self.font_override = str(font_override or "").strip()
        self.mon_x = int(getattr(geo, "x", 0)) if geo is not None else 0
        self.mon_y = int(getattr(geo, "y", 0)) if geo is not None else 0
        self.mon_w = int(getattr(geo, "width", 1920)) if geo is not None else 1920
        self.mon_h = int(getattr(geo, "height", 1080)) if geo is not None else 1080
        self._ensure_window(monitor)
        if not self.win.get_visible():
            self.win.show_all()
        _apply_input_shape(self.win.get_window(), True)
        if self.area is not None:
            self.area.queue_draw()

    def hide(self) -> None:
        self.blocks = []
        if self.win is not None:
            self.win.hide()

    def close(self) -> None:
        self.blocks = []
        self._patch_cache.clear()
        if self.win is not None:
            self.win.destroy()
            self.win = None
            self.area = None
