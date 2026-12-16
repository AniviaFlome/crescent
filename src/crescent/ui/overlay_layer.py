"""Layer-shell overlay (GTK3 + gtk-layer-shell).

Why a separate process: Qt/PySide6 has no layer-shell binding, and a normal
toplevel gets tiled or covered by a tiling compositor (niri). A wlr-layer-shell
surface with `layer=overlay` renders above fullscreen windows with **no
compositor configuration**.

Protocol: JSON lines on stdin, one object per update; stdout acknowledges
startup (``ready``) and successful updates (``applied``). Legacy keys
(``src``, ``dst``, ``provider``, ``opacity``, ``font_pt``, ``hide``) are kept
for compatibility; the new keys add mode, anchor, geometry and opacity split.

Run standalone:  python -m crescent.ui.overlay_layer
"""
from __future__ import annotations

import json
import os
import select
import subprocess
import sys
from contextlib import contextmanager


def available() -> bool:
    """True when GTK3 + gtk-layer-shell GI bindings are importable."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gtk, GtkLayerShell  # noqa: F401 — the import IS the probe
        return True
    except Exception:
        return False


class LayerOverlay:
    """Parent-side handle: spawns the GTK helper and feeds it JSON lines."""

    def __init__(self, opacity: float = 0.72, font_pt: int = 20,
                 async_updates: bool = False):
        self._async_updates = bool(async_updates)
        self._reader_thread = None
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
        self._show_provider = False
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
        self._hidden = True
        self._started = False
        self.last_error = ""
        self._capture_regions: list[dict] = []
        self._capture_visible = False
        self._capture_color = "#cba6f7"
        self._capture_width = 2
        self._blocks: list[dict] = []
        self._batch_depth = 0
        self._batch_force_emit = False

    def start(self) -> bool:
        if self.is_alive:
            return True
        self.close()
        self.last_error = ""
        try:
            # The nix wrapper injects site-packages via site.addsitedir, not
            # PYTHONPATH, so hand the child the parent's exact import path.
            env = os.environ.copy()
            env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
            self._proc = subprocess.Popen(
                [sys.executable, "-m", "crescent.ui.overlay_layer"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                text=True, bufsize=1, env=env,
            )
            ready, _, _ = select.select([self._proc.stdout], [], [], 5.0)
            reply = self._proc.stdout.readline().strip() if ready else ""
            if reply != '{"ready": true}' or self._proc.poll() is not None:
                raise RuntimeError("GTK overlay failed to become ready (see stderr)")
            self._started = True
            if self._async_updates:
                import threading
                proc = self._proc

                def _drain():
                    try:
                        stream = proc.stdout
                        if stream is None:
                            return
                        for line in stream:
                            if '"applied"' not in line and line.strip():
                                self.last_error = "GTK overlay update was not acknowledged"
                    except Exception:
                        pass

                t = threading.Thread(target=_drain,
                                     name="crescent-overlay-acks", daemon=True)
                t.start()
                self._reader_thread = t
        except Exception as exc:
            self.last_error = str(exc)
            self.close()
            return False
        return True

    @property
    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _send(self, payload: dict) -> None:
        if self._proc is None and not self._started:
            return  # Preserve the harmless, unstarted handle API.
        if not self.is_alive or self._proc.stdin is None:
            self.last_error = "GTK overlay child exited"
            raise RuntimeError(self.last_error)
        try:
            self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()
            if self._async_updates:
                # The GUI thread never waits for the GTK child's synchronous
                # acknowledgement; a reader thread drains acks/errors.
                if not self.is_alive:
                    raise OSError("child did not acknowledge the overlay update (see stderr)")
                return
            ready, _, _ = select.select([self._proc.stdout], [], [], 2.0)
            reply = self._proc.stdout.readline().strip() if ready else ""
            if reply != '{"applied": true}' or not self.is_alive:
                raise OSError("child did not acknowledge the overlay update (see stderr)")
        except (OSError, ValueError) as exc:
            self.last_error = f"GTK overlay write failed: {exc}"
            self.close()
            raise RuntimeError(self.last_error) from exc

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
            "capture_regions": [dict(r) for r in self._capture_regions],
            "capture_show_edges": self._capture_visible,
            "capture_edge_color": self._capture_color,
            "capture_edge_width": self._capture_width,
            "blocks": list(self._blocks),
        }

    def _emit(self, hide: bool | None = None) -> None:
        if hide is not None:
            self._hidden = hide
        if self._batch_depth:
            return
        self._last = self._payload(self._hidden)
        self._send(self._last)

    @contextmanager
    def batch(self):
        """Apply many setters as one child update.

        The GTK child acknowledges every JSON line, so a per-field update is a
        synchronous round-trip on the GUI thread. Batching is used by the
        controller when a profile/settings change touches many fields.
        """
        self._batch_depth += 1
        try:
            yield
        finally:
            self._batch_depth -= 1
            if self._batch_depth == 0:
                force = self._batch_force_emit
                self._batch_force_emit = False
                if self._last or force:
                    payload = self._payload(self._hidden)
                    if payload != self._last:
                        self._last = payload
                        self._send(payload)

    def show_text(self, src: str, dst: str, provider: str = "") -> None:
        self._last["src"] = src
        self._last["dst"] = dst
        self._last["provider"] = provider
        self._blocks = []
        self._emit(False)

    def show_blocks(self, src: str, dst: str, blocks: list[dict], provider: str = "") -> None:
        self._last["src"] = src
        self._last["dst"] = dst
        self._last["provider"] = provider
        self._blocks = list(blocks or [])
        self._emit(False)

    def show_error(self, src: str, err: str) -> None:
        self.show_text(src, err, "err")

    def set_opacity(self, opacity: float) -> None:
        self.set_plate_opacity(opacity)

    def set_plate_opacity(self, opacity: float) -> None:
        self._plate_opacity = float(opacity)
        if self._last:
            self._emit()

    def set_text_opacity(self, opacity: float) -> None:
        self._text_opacity = float(opacity)
        if self._last:
            self._emit()

    def set_src_opacity(self, opacity: float) -> None:
        self._src_opacity = float(opacity)
        if self._last:
            self._emit()

    def set_font(self, font_pt: int) -> None:
        self._font_pt = int(font_pt)
        if self._last:
            self._emit()

    def set_mode(self, mode: str) -> None:
        self._mode = mode if mode in ("translation", "bilingual", "source") else "translation"
        if self._last:
            self._emit()

    def set_anchor(self, anchor: str) -> None:
        self._anchor = (
            anchor if anchor in ("above", "below", "top", "bottom", "manual", "inplace") else "above"
        )
        if self._last:
            self._emit()

    def set_offsets(self, x: int, y: int) -> None:
        self._offset_x = int(x)
        self._offset_y = int(y)
        if self._last:
            self._emit()

    def set_max_lines(self, lines: int) -> None:
        self._max_lines = max(1, int(lines))
        if self._last:
            self._emit()

    def set_max_width(self, pct: int) -> None:
        self._max_width_pct = max(10, min(100, int(pct)))
        if self._last:
            self._emit()

    def set_click_through(self, enabled: bool) -> None:
        self._click_through = bool(enabled)
        if self._last:
            self._emit()

    def set_show_edges(self, enabled: bool) -> None:
        self._show_edges = bool(enabled)
        if self._last:
            self._emit()

    def set_show_provider(self, enabled: bool) -> None:
        self._show_provider = bool(enabled)
        if self._last:
            self._emit()

    def set_text_color(self, value: str) -> None:
        self._text_color = str(value or "").strip()
        if self._last:
            self._emit()

    def set_plate_color(self, value: str) -> None:
        self._plate_color = str(value or "").strip()
        if self._last:
            self._emit()

    def set_src_color(self, value: str) -> None:
        self._src_color = str(value or "").strip()
        if self._last:
            self._emit()

    def set_edge_color(self, value: str) -> None:
        self._edge_color = str(value or "").strip()
        if self._last:
            self._emit()

    def set_font_family(self, value: str) -> None:
        self._font_family = str(value or "").strip()
        if self._last:
            self._emit()

    def set_font_weight(self, value: str) -> None:
        v = str(value or "medium").strip().lower()
        self._font_weight = v if v in ("regular", "medium", "bold") else "medium"
        if self._last:
            self._emit()

    def set_text_align(self, value: str) -> None:
        v = str(value or "left").strip().lower()
        self._text_align = v if v in ("left", "center") else "left"
        if self._last:
            self._emit()

    def set_radius(self, value: int) -> None:
        self._radius = max(0, min(24, int(value)))
        if self._last:
            self._emit()

    def set_padding(self, x: int, y: int) -> None:
        self._pad_x = max(0, min(48, int(x)))
        self._pad_y = max(0, min(48, int(y)))
        if self._last:
            self._emit()

    def set_line_height(self, value: float) -> None:
        try:
            v = float(value)
        except (TypeError, ValueError):
            v = 1.25
        self._line_height = max(1.0, min(2.0, v))
        if self._last:
            self._emit()

    def set_monitor(self, monitor: str) -> None:
        self._monitor = str(monitor or "auto")
        if self._last:
            self._emit()

    def set_fade(self, ms: int) -> None:
        self._fade_ms = max(0, int(ms))
        if self._last:
            self._emit()

    def set_region(self, x: int, y: int, w: int, h: int) -> None:
        self._region = {"x": int(x), "y": int(y), "w": int(w), "h": int(h)}
        if self._last:
            self._emit()

    def set_capture_regions(self, regions: list[dict], visible: bool,
                            color: str = "#cba6f7", width: int = 2) -> None:
        self._capture_regions = _normalize_regions(regions)
        self._capture_visible = bool(visible)
        self._capture_color = _safe_color(color, "#cba6f7")
        self._capture_width = max(1, min(20, int(width)))
        if self._batch_depth:
            self._batch_force_emit = True
        self._emit()

    def hide(self) -> None:
        # Always emit, even before the first show_text: the GTK child
        # starts hidden now, but older children show a placeholder on
        # startup, and pause() must be able to remove it. "Hidden" means
        # the surface is unmapped (removed), so it can never intercept
        # clicks.
        if self._batch_depth:
            self._batch_force_emit = True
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
            try:
                self._proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=1)
        except OSError:
            pass
        finally:
            if self._proc.stdout is not None:
                self._proc.stdout.close()
        self._proc = None
        self._reader_thread = None
        self._started = False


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


def _max_height(mon_h: int | None = None) -> int:
    """Cap for the overlay surface: at most ~45% of the monitor height."""
    h = int(mon_h) if mon_h is not None else _monitor_geometry()[1]
    return max(120, int(h * 0.45))


def _pick_monitor(state: dict):
    """Return (monitor, geometry) for the configured monitor / region."""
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



def _safe_color(value: str, fallback: str) -> str:
    value = str(value or "").strip()
    if len(value) == 7 and value.startswith("#"):
        try:
            int(value[1:], 16)
            return value
        except ValueError:
            pass
    return fallback


def _hex_rgb(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    color = _safe_color(value, f"#{fallback[0]:02x}{fallback[1]:02x}{fallback[2]:02x}")
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _css_string(value: str) -> str:
    # CSS hex escapes need a terminator so following hex digits stay literal.
    return '"' + "".join(
        f"\\{ord(c):x} " if c in '\\"\'' or ord(c) < 32 or ord(c) == 127 else c
        for c in value
    ) + '"'


def _normalize_regions(regions: list[dict]) -> list[dict]:
    result = []
    for region in regions:
        try:
            rect = {k: int(region[k]) for k in ("x", "y", "w", "h")}
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if rect["w"] > 0 and rect["h"] > 0:
            result.append(rect)
    return result


def _capture_edge_rects(regions: list[dict], width: int, bounds=None):
    """Thin strips, clipped per output without inventing borders at seams."""
    for r in _normalize_regions(regions):
        x, y, w, h = (r[k] for k in ("x", "y", "w", "h"))
        t = min(width, w, h)
        strips = ((x, y, w, t), (x, y + h - t, w, t),
                  (x, y, t, h), (x + w - t, y, t, h))
        for sx, sy, sw, sh in strips:
            if bounds is not None:
                bx, by, bw, bh = bounds
                right, bottom = min(sx + sw, bx + bw), min(sy + sh, by + bh)
                sx, sy = max(sx, bx), max(sy, by)
                sw, sh = right - sx, bottom - sy
            if sw > 0 and sh > 0:
                yield sx, sy, sw, sh


def apply_line_height(labels, value: float) -> None:
    """GTK3 CSS has no line-height; Pango attributes survive label re-layout."""
    from gi.repository import Pango
    factor = max(1.0, min(2.0, float(value)))
    for label in labels:
        attrs = Pango.AttrList()
        if hasattr(Pango, "attr_line_height_new"):
            attrs.insert(Pango.attr_line_height_new(factor))
            label.set_attributes(attrs)
        else:
            # Pango < 1.50: layout spacing is additional inter-line space.
            label.set_attributes(attrs)
            layout = label.get_layout()
            metrics = layout.get_context().get_metrics(label.get_style_context().get_font(0), None)
            layout.set_spacing(round((factor - 1) * (metrics.get_ascent() + metrics.get_descent())))


def _gtk_css(state: dict) -> bytes:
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

    edge = (f"border-width: 1px; border-style: solid; "
            f"border-color: rgba({er}, {eg}, {eb}, 0.35);"
            if state.get("show_edges", False) else "border-width: 0;")
    family = str(state.get("font_family", "") or "").strip()
    family_css = f"font-family: {_css_string(family)}; " if family else ""
    weight = str(state.get("font_weight", "medium") or "medium").lower()
    weight_css = {"regular": "400", "medium": "500", "bold": "700"}.get(weight, "500")
    return f"""
        window {{ background: transparent; }}
        label {{
            color: rgba({tr}, {tg}, {tb}, {text_a:.2f});
            background-color: rgba({pr}, {pg}, {pb}, {plate:.2f});
            border-radius: {radius}px;
            {edge}
            padding: {pad_y}px {pad_x}px;
            font-size: {size}pt;
            {family_css}font-weight: {weight_css};
            text-shadow: 0 1px 2px rgba(0, 0, 0, 0.72);
        }}
        label#src {{
            color: rgba({sr}, {sg}, {sb}, {src_a:.2f});
            font-size: {src_size}pt;
            padding: {max(4, pad_y - 4)}px {pad_x}px;
        }}
    """.encode()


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
                    if not apply_input_shape(window.get_window(), True):
                        # Insensitivity does NOT make a Wayland surface click-through:
                        # drop capture edge windows locally without killing the subtitle child.
                        print("crescent overlay: capture edges click-through unavailable; disabling edges",
                              file=sys.stderr, flush=True)
                        self.close()
                    return False

                win.connect("realize", input_shape)
                win.connect("map-event", input_shape)
                win.realize()
                if not apply_input_shape(win.get_window(), True):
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
                apply_input_shape(w.get_window(), True)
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
        apply_input_shape(self.win.get_window(), True)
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


def format_provider_tag(provider: str) -> str:
    """Compact display tag for an overlay provider prefix.

    Strips redundant ollama backend prefixes like 'ollama-translategemma:' when
    followed by a model name so the badge reads 'translategemma:4b' instead of
    'ollama-translategemma:translategemma:4b'.
    """
    p = str(provider or "").strip()
    for prefix in ("ollama-translategemma:", "ollama-generic:", "ollama-milmmt:"):
        if p.lower().startswith(prefix) and len(p) > len(prefix):
            return p[len(prefix):]
    return p


def format_overlay_dst(dst: str, provider: str = "", show_provider: bool = False) -> str:
    """Format translated overlay line, adding [provider] only when enabled."""
    if provider and show_provider:
        tag = format_provider_tag(provider)
        return f"[{tag}] {dst}" if tag else dst
    return dst


def compute_layer_geometry(state: dict, mon_x: int, mon_y: int,
                           mon_w: int, mon_h: int) -> dict:
    """Compute layer-shell anchors, margins, wrap width, and horizontal box margin."""
    anchor = str(state.get("anchor", "above") or "above")
    region = state.get("region") or {}
    rx = int(region.get("x", 0))
    ry = int(region.get("y", 0))
    rh = int(region.get("h", 0))
    ox = int(state.get("offset_x", 0))
    oy = int(state.get("offset_y", 0))
    pct = max(10, min(100, int(state.get("max_width_pct", 60))))
    target_w = max(320, int(mon_w * pct / 100))
    side = max(0, (mon_w - target_w) // 2)
    rel_y = ry - mon_y
    max_v = max(12, mon_h - 40)
    max_x = max(0, mon_w - 80)
    if anchor == "above":
        return {
            "anchors": {"left": True, "right": True, "bottom": True},
            "margins": {"left": side, "right": side,
                        "bottom": max(12, min(max_v, mon_h - rel_y + 12 + oy))},
            "box_margin_h": 40,
            "wrap_width": max(200, target_w - 80),
        }
    if anchor == "below":
        return {
            "anchors": {"left": True, "right": True, "top": True},
            "margins": {"left": side, "right": side,
                        "top": max(12, min(max_v, rel_y + rh + 12 + oy))},
            "box_margin_h": 40,
            "wrap_width": max(200, target_w - 80),
        }
    if anchor == "top":
        return {
            "anchors": {"left": True, "right": True, "top": True},
            "margins": {"left": side, "right": side,
                        "top": max(12, min(max_v, 24 + oy))},
            "box_margin_h": 40,
            "wrap_width": max(200, target_w - 80),
        }
    if anchor == "bottom":
        return {
            "anchors": {"left": True, "right": True, "bottom": True},
            "margins": {"left": side, "right": side,
                        "bottom": max(12, min(max_v, 24 + oy))},
            "box_margin_h": 40,
            "wrap_width": max(200, target_w - 80),
        }
    return {
        "anchors": {"left": True, "top": True},
        "margins": {"left": max(0, min(max_x, rx - mon_x + ox)),
                    "top": max(0, min(max_v, rel_y + oy))},
        "box_margin_h": 0,
        "wrap_width": max(200, target_w),
    }


def _run_child() -> int:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    gi.require_version("Pango", "1.0")
    from gi.repository import (
        Gdk,  # noqa: F401 — pins/loads the typelib for the nested helpers
        GLib,
        Gtk,
        GtkLayerShell,
        Pango,
    )

    initialized, _ = Gtk.init_check()
    if not initialized or not GtkLayerShell.is_supported():
        raise RuntimeError("GTK layer-shell display is unavailable")
    capture_edges = _GtkCaptureEdges()
    inplace_canvas = _GtkInplaceCanvas()
    failed = []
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
        "show_provider": False,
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
    visual = win.get_screen().get_rgba_visual()
    if visual is not None:
        win.set_visual(visual)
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
    wrap = {"width": max(200, _monitor_width() - 80), "mon_h": _monitor_geometry()[1]}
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

    def apply_style() -> None:
        css.load_from_data(_gtk_css(state))
        apply_line_height((src_label, dst_label), state.get("line_height", 1.25))
        centered = state.get("text_align") == "center"
        for label in (src_label, dst_label):
            label.set_xalign(0.5 if centered else 0.0)
            label.set_justify(Gtk.Justification.CENTER if centered else Gtk.Justification.LEFT)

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
        mon_x = int(getattr(geo, "x", 0)) if geo is not None else 0
        mon_y = int(getattr(geo, "y", 0)) if geo is not None else 0
        mon_w = int(getattr(geo, "width", _monitor_width())) if geo is not None else _monitor_width()
        mon_h = int(getattr(geo, "height", _monitor_geometry()[1])) if geo is not None else _monitor_geometry()[1]
        wrap["mon_h"] = mon_h
        geom = compute_layer_geometry(state, mon_x, mon_y, mon_w, mon_h)
        edge_map = {
            "left": GtkLayerShell.Edge.LEFT,
            "right": GtkLayerShell.Edge.RIGHT,
            "top": GtkLayerShell.Edge.TOP,
            "bottom": GtkLayerShell.Edge.BOTTOM,
        }
        margin_h = int(geom["box_margin_h"])
        box.set_margin_start(margin_h)
        box.set_margin_end(margin_h)
        wrap["width"] = int(geom["wrap_width"])
        box.set_size_request(wrap["width"], -1)
        for edge_name, active in geom["anchors"].items():
            if active:
                GtkLayerShell.set_anchor(win, edge_map[edge_name], True)
        for edge_name, margin in geom["margins"].items():
            GtkLayerShell.set_margin(win, edge_map[edge_name], int(margin))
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
        if not isinstance(msg, dict):
            return True
        for key in ("capture_regions", "capture_show_edges", "capture_edge_color", "capture_edge_width"):
            if key in msg:
                state[key] = msg[key]
        capture_edges.update(state)
        if msg.get("hide"):
            # Removed, not just hidden: unmap the surface so it can never
            # intercept clicks, and collapse the revealer so a re-show
            # starts from a clean state.
            try:
                revealer.set_reveal_child(False)
            except Exception:
                pass
            win.hide()
            inplace_canvas.hide()
            return True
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
        state["show_provider"] = bool(msg.get("show_provider", state.get("show_provider", False)))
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
        blocks = msg.get("blocks")
        if state.get("anchor") == "inplace" and isinstance(blocks, list) and blocks:
            win.hide()
            monitor, geo = _pick_monitor(state)
            inplace_canvas.show_blocks(
                blocks, monitor, geo, font_override=str(state.get("font_family", "") or "")
            )
            return True
        inplace_canvas.hide()
        try:
            revealer.set_transition_duration(max(0, state["fade_ms"]))
            revealer.set_reveal_child(True)
        except Exception:
            pass
        apply_style()
        apply_mode()
        apply_max_lines()
        apply_geometry()
        src_label.set_text(str(msg.get("src", "")))
        provider = str(msg.get("provider", ""))
        dst = str(msg.get("dst", ""))
        show_prov = bool(state.get("show_provider", False))
        dst_label.set_text(format_overlay_dst(dst, provider, show_prov))
        relayout()
        if not win.get_visible():
            win.show_all()
            apply_mode()
            relayout()
        make_click_through()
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
        win.set_size_request(-1, min(int(natural_h), _max_height(wrap["mon_h"])))

    def on_size_allocate(_widget, alloc) -> None:
        """Track the real surface width (multi-monitor) and re-wrap."""
        margin_h = int(box.get_margin_start()) * 2
        width = max(200, int(alloc.width) - margin_h)
        if abs(wrap["width"] - width) > 1:
            wrap["width"] = width
            box.set_size_request(width, -1)
            relayout()

    win.connect("size-allocate", on_size_allocate)

    io_hup = getattr(GLib, "IO_HUP", 0)
    io_err = getattr(GLib, "IO_ERR", 0)

    def on_stdin(_fd, condition):
        if condition is not None and (condition & (io_hup | io_err)) and not (condition & GLib.IO_IN):
            Gtk.main_quit()
            return False
        try:
            line = sys.stdin.readline()
        except Exception:
            Gtk.main_quit()
            return False
        if not line:
            Gtk.main_quit()
            return False
        try:
            handle_line(line)
            print('{"applied": true}', flush=True)
        except Exception as exc:
            print(f"crescent overlay: update failed: {exc}", file=sys.stderr, flush=True)
            failed.append(exc)
            Gtk.main_quit()
            return False
        return True

    GLib.io_add_watch(
        sys.stdin.fileno(),
        GLib.IO_IN | io_hup | io_err,
        on_stdin,
    )

    # Start hidden: no placeholder surface. The first show_text maps it.
    # (Previously show_all() here left a "pick a region" banner on screen
    # that pause()/hide() could not remove, swallowing game clicks.)
    win.hide()
    apply_style()
    apply_mode()
    apply_max_lines()
    apply_geometry()
    make_click_through()
    def ready():
        print('{"ready": true}', flush=True)
        return False

    GLib.idle_add(ready)
    try:
        Gtk.main()
    except KeyboardInterrupt:
        # Plain Ctrl-C shutdown: exit quietly instead of dumping a
        # traceback that looks like a crash.
        pass
    finally:
        capture_edges.close()
        inplace_canvas.close()
        win.destroy()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run_child())
