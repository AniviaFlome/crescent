"""Floating overlay.

Two backends:
* LayerOverlay (GTK layer-shell) - renders above fullscreen on niri/Hyprland/
  Sway with no compositor config. Preferred on Wayland.
* OverlayWindow (Qt) - plain always-on-top window, used on X11 or when
  gtk-layer-shell is unavailable.

Wayland note: Qt's `setWindowOpacity` is a no-op there, so opacity is applied
as stylesheet alpha in both backends.
"""
from __future__ import annotations

from html import escape

from .overlay_layer import (
    _capture_edge_rects,
    _css_string,
    _normalize_regions,
    _safe_color,
)


def make_overlay(opacity: float = 0.72, font_pt: int = 20):
    """Return a started overlay backend, preferring layer-shell."""
    try:
        from ..session import is_wayland_session
        from .overlay_layer import LayerOverlay, available
        # wlr-layer-shell only exists on Wayland; on X11 the child would die.
        if is_wayland_session() and available():
            ov = LayerOverlay(opacity=opacity, font_pt=font_pt,
                              async_updates=True)
            if ov.start():
                return ov
    except Exception:
        pass
    ov = OverlayWindow(opacity=opacity, font_pt=font_pt)
    ov.start()
    return ov


class OverlayWindow:
    def __init__(self, opacity: float = 0.72, font_pt: int = 20):
        self._w = None
        self._inplace_w = None
        self._blocks: list[dict] = []
        self._capture_edges = []
        self._capture_edges_sig = None
        self._last_src = ""
        self._last_key: tuple[str, str, str, bool] | None = None
        self._last_dst = ""
        self._last_provider = ""
        self._opacity = opacity
        self._font_pt = font_pt
        self._mode = "translation"
        self._anchor = "above"
        self._offset_x = 0
        self._offset_y = -12
        self._max_lines = 4
        self._max_width_pct = 60
        self._plate_opacity = opacity
        self._text_opacity = 1.0
        self._src_opacity = 0.85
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
        self._region = (0, 0, 800, 200)
        self.label_src = None
        self.label_dst = None

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> bool:
        # Lazily built on first show_text; nothing mapped before that, so a
        # fresh launch can never swallow game clicks. (Previously start()
        # showed a "pick a region" banner until the first translation.)
        return True

    def _destroy_widget(self) -> None:
        try:
            if self._w is not None:
                try:
                    self._w.hide()
                except Exception:
                    pass
                try:
                    self._w.deleteLater()
                except Exception:
                    pass
        except Exception:
            pass
        self._w = None
        self.label_src = None
        self.label_dst = None
        self._destroy_inplace_widget()

    def _destroy_inplace_widget(self) -> None:
        try:
            if self._inplace_w is not None:
                self._inplace_w.hide()
                self._inplace_w.deleteLater()
        except Exception:
            pass
        self._inplace_w = None

    def close(self) -> None:
        # Removed, not just hidden: destroy the widget so no surface remains
        # to intercept clicks. Rebuilt on the next show_text.
        self._destroy_widget()
        self._clear_capture_edges()

    def _clear_capture_edges(self) -> None:
        for window in self._capture_edges:
            window.hide()
            window.deleteLater()
        self._capture_edges.clear()
        self._capture_edges_sig = None

    def set_capture_regions(self, regions: list[dict], visible: bool,
                            color: str = "#cba6f7", width: int = 2) -> None:
        """Screen-space, always click-through edges, independent of subtitles."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QWidget
        norm = _normalize_regions(regions)
        safe_color = _safe_color(color, "#cba6f7")
        safe_width = max(1, min(20, int(width)))
        try:
            from ..session import is_wayland_session
            wayland = bool(is_wayland_session())
        except Exception:
            wayland = False
        sig = (tuple((r["x"], r["y"], r["w"], r["h"]) for r in norm),
               bool(visible), safe_color, safe_width, wayland)
        if sig == self._capture_edges_sig:
            return
        self._clear_capture_edges()
        self._capture_edges_sig = sig
        if not visible or wayland:
            return
        for x, y, w, h in _capture_edge_rects(norm, safe_width):
            edge = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                           Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
            edge.setAttribute(Qt.WA_ShowWithoutActivating, True)
            edge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            edge.setStyleSheet(f"background-color: {safe_color};")
            edge.setGeometry(x, y, w, h)
            self._capture_edges.append(edge)
            edge.show()

    def hide(self) -> None:
        # Removed, not just hidden: see close().
        self._destroy_widget()

    def show(self) -> None:
        try:
            self.widget().show()
        except Exception:
            pass

    # -- styling -----------------------------------------------------------
    def _alpha(self) -> int:
        return max(0, min(255, round(self._plate_opacity * 255)))

    def _text_alpha(self) -> int:
        return max(0, min(255, round(self._text_opacity * 255)))

    def _src_alpha(self) -> int:
        return max(0, min(255, round(self._src_opacity * 255)))

    @staticmethod
    def _hex(value: str, fallback: str) -> str:
        v = str(value or "").strip()
        if len(v) == 7 and v.startswith("#"):
            try:
                int(v[1:], 16)
                return v
            except ValueError:
                pass
        return fallback

    def _apply_style(self) -> None:
        plate_rgb = self._hex(self._plate_color, "#11111b").lstrip("#")
        text_rgb = self._hex(self._text_color, "#cdd6f4").lstrip("#")
        src_rgb = self._hex(self._src_color or self._text_color, "#a6adc8").lstrip("#")
        edge_rgb = self._hex(self._edge_color or self._text_color, "#cdd6f4").lstrip("#")
        pr, pg, pb = int(plate_rgb[0:2], 16), int(plate_rgb[2:4], 16), int(plate_rgb[4:6], 16)
        tr, tg, tb = int(text_rgb[0:2], 16), int(text_rgb[2:4], 16), int(text_rgb[4:6], 16)
        sr, sg, sb = int(src_rgb[0:2], 16), int(src_rgb[2:4], 16), int(src_rgb[4:6], 16)
        er, eg, eb = int(edge_rgb[0:2], 16), int(edge_rgb[2:4], 16), int(edge_rgb[4:6], 16)
        plate = f"rgba({pr},{pg},{pb},{self._plate_opacity:.2f})"
        text = f"rgba({tr},{tg},{tb},{self._text_opacity:.2f})"
        src = f"rgba({sr},{sg},{sb},{self._src_opacity:.2f})"
        edge = (f"border:1px solid rgba({er},{eg},{eb},0.35);"
                if self._show_edges else "border:none;")
        weight = {"regular": 400, "medium": 500, "bold": 700}.get(
            str(self._font_weight or "medium").lower(), 500)
        family = str(self._font_family or "").strip()
        family_css = f"font-family:{_css_string(family)};" if family else ""
        align = "center" if str(self._text_align or "left").lower() == "center" else "left"
        radius = max(0, min(24, int(self._radius)))
        pad = f"{max(0, min(48, int(self._pad_y)))}px {max(0, min(48, int(self._pad_x)))}px"

        style = (f"color:{text};background:{plate};padding:{pad};"
                 f"border-radius:{radius}px;{edge}font-size:{self._font_pt}pt;"
                 f"{family_css}font-weight:{weight};")
        src_style = (f"color:{src};background:{plate};padding:{max(4, int(self._pad_y) - 4)}px {int(self._pad_x)}px;"
                     f"border-radius:{radius}px;{edge}font-size:{max(9, self._font_pt - 4)}pt;"
                     f"{family_css}font-weight:{weight};")
        for lab, st in ((self.label_src, src_style), (self.label_dst, style)):
            if lab is None:
                continue
            lab.setStyleSheet(st)
            try:
                from PySide6.QtCore import Qt
                lab.setAlignment(Qt.AlignCenter if align == "center" else Qt.AlignLeft)
            except Exception:
                pass
        if self.label_src is not None:
            self._set_label_text(self.label_src, self._last_src)
        self._refresh_text()
        self._apply_max_lines()
        self._apply_mode()

    def _apply_mode(self) -> None:
        if self.label_src is not None:
            self.label_src.setVisible(self._mode in ("bilingual", "source"))
        if self.label_dst is not None:
            self.label_dst.setVisible(self._mode in ("translation", "bilingual"))

    def _apply_max_lines(self) -> None:
        try:
            from PySide6.QtGui import QFontMetrics
            for label in (self.label_src, self.label_dst):
                if label is None:
                    continue
                fm = QFontMetrics(label.font())
                label.setMaximumHeight(round(fm.lineSpacing() * self._line_height *
                                             max(1, self._max_lines)) + 2 * self._pad_y)
        except Exception:
            pass

    def set_opacity(self, opacity: float) -> None:
        self.set_plate_opacity(opacity)

    def set_plate_opacity(self, opacity: float) -> None:
        self._plate_opacity = float(opacity)
        self._opacity = self._plate_opacity
        self._apply_style()

    def set_text_opacity(self, opacity: float) -> None:
        self._text_opacity = float(opacity)
        self._apply_style()

    def set_src_opacity(self, opacity: float) -> None:
        self._src_opacity = float(opacity)
        self._apply_style()

    def set_show_provider(self, enabled: bool) -> None:
        self._show_provider = bool(enabled)
        if self._last_dst:
            self._refresh_text()

    def set_text_color(self, value: str) -> None:
        self._text_color = str(value or "").strip()
        self._apply_style()

    def set_plate_color(self, value: str) -> None:
        self._plate_color = str(value or "").strip()
        self._apply_style()

    def set_src_color(self, value: str) -> None:
        self._src_color = str(value or "").strip()
        self._apply_style()

    def set_edge_color(self, value: str) -> None:
        self._edge_color = str(value or "").strip()
        self._apply_style()

    def set_font_family(self, value: str) -> None:
        self._font_family = str(value or "").strip()
        self._apply_style()
        self._reposition()

    def set_font_weight(self, value: str) -> None:
        v = str(value or "medium").lower()
        self._font_weight = v if v in ("regular", "medium", "bold") else "medium"
        self._apply_style()

    def set_text_align(self, value: str) -> None:
        v = str(value or "left").lower()
        self._text_align = v if v in ("left", "center") else "left"
        self._apply_style()

    def set_radius(self, value: int) -> None:
        self._radius = max(0, min(24, int(value)))
        self._apply_style()

    def set_padding(self, x: int, y: int) -> None:
        self._pad_x = max(0, min(48, int(x)))
        self._pad_y = max(0, min(48, int(y)))
        self._apply_style()
        self._reposition()

    def set_line_height(self, value: float) -> None:
        try:
            self._line_height = max(1.0, min(2.0, float(value)))
        except (TypeError, ValueError):
            self._line_height = 1.25
        self._apply_style()

    def set_font(self, font_pt: int) -> None:
        self._font_pt = int(font_pt)
        self._apply_style()
        self._reposition()

    def set_mode(self, mode: str) -> None:
        self._mode = mode if mode in ("translation", "bilingual", "source") else "translation"
        self._apply_mode()

    def set_anchor(self, anchor: str) -> None:
        self._anchor = (
            anchor if anchor in ("above", "below", "top", "bottom", "manual", "inplace") else "above"
        )
        if self._anchor != "inplace":
            self._destroy_inplace_widget()
        self._reposition()

    def set_offsets(self, x: int, y: int) -> None:
        self._offset_x = int(x)
        self._offset_y = int(y)
        self._reposition()

    def set_max_lines(self, lines: int) -> None:
        self._max_lines = max(1, int(lines))
        self._apply_max_lines()

    def set_max_width(self, pct: int) -> None:
        self._max_width_pct = max(10, min(100, int(pct)))
        self._reposition()

    def set_click_through(self, enabled: bool) -> None:
        self._click_through = bool(enabled)
        if self._w is None:
            return
        try:
            from PySide6.QtCore import Qt
            # Preserve visibility: applying the flag re-shows the widget,
            # which must not pop a hidden overlay back onto the screen.
            visible = self._w.isVisible()
            self._w.setWindowFlag(Qt.WindowTransparentForInput, self._click_through)
            self._w.setAttribute(Qt.WA_TransparentForMouseEvents, self._click_through)
            if visible:
                self._w.show()
        except Exception:
            pass

    def set_show_edges(self, enabled: bool) -> None:
        self._show_edges = bool(enabled)
        self._apply_style()

    def set_monitor(self, monitor: str) -> None:
        self._monitor = str(monitor or "auto")
        self._reposition()

    def set_fade(self, ms: int) -> None:
        self._fade_ms = max(0, int(ms))

    def set_region(self, x: int, y: int, w: int, h: int) -> None:
        self._region = (int(x), int(y), int(w), int(h))
        self._reposition()

    @property
    def opacity(self) -> float:
        return self._plate_opacity

    @property
    def font_pt(self) -> int:
        return self._font_pt

    def _reposition(self) -> None:
        if self._w is None:
            return
        try:
            from PySide6.QtCore import QPoint
            from PySide6.QtGui import QGuiApplication
            rx, ry, rw, rh = self._region
            screen = None
            wanted = (self._monitor or "auto").strip()
            if wanted and wanted.lower() != "auto":
                for s in (QGuiApplication.screens() or []):
                    label = f"{s.name() or ''} {s.model() or ''} {s.manufacturer() or ''}".lower()
                    if wanted.lower() in label:
                        screen = s
                        break
            if screen is None:
                screen = QGuiApplication.screenAt(QPoint(rx + rw // 2, ry + rh // 2))
            if screen is None:
                screen = QGuiApplication.primaryScreen()
            if screen is None:
                return
            geo = screen.availableGeometry()
            width = max(320, min(int(geo.width() * self._max_width_pct / 100), 1200))
            self._w.setFixedWidth(width)
            self._w.adjustSize()
            height = self._w.sizeHint().height()
            centered_x = geo.left() + max(0, (geo.width() - width) // 2)
            if self._anchor == "above":
                x = centered_x
                y = ry - height - 12 - self._offset_y
            elif self._anchor == "below":
                x = centered_x
                y = ry + rh + 12 + self._offset_y
            elif self._anchor == "top":
                x = centered_x
                y = geo.top() + 24 + self._offset_y
            elif self._anchor == "bottom":
                x = centered_x
                y = geo.bottom() - height - 24 - self._offset_y
            else:
                x = rx + self._offset_x
                y = ry + self._offset_y
            x = max(geo.left() + 12, min(x, geo.right() - width - 12))
            y = max(geo.top() + 12, min(y, geo.bottom() - height - 12))
            self._w.move(x, y)
        except Exception:
            pass

    def build(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

        w = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        w.setAttribute(Qt.WA_TranslucentBackground, True)
        w.setAttribute(Qt.WA_ShowWithoutActivating, True)
        w.setAttribute(Qt.WA_TransparentForMouseEvents, self._click_through)
        w.setWindowFlag(Qt.WindowTransparentForInput, self._click_through)
        w.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)
        w.resize(520, 120)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.label_src = QLabel("", w)
        self.label_dst = QLabel("", w)
        for lab in (self.label_src, self.label_dst):
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.RichText)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addWidget(lab)
        self._apply_style()

        self._w = w
        self._reposition()
        return w

    def copy_current(self) -> None:
        try:
            from PySide6.QtWidgets import QApplication
            if self._last_dst:
                QApplication.clipboard().setText(self._last_dst)
        except Exception:
            pass

    def _set_label_text(self, label, text: str) -> None:
        # Qt rich text uses paragraph line spacing, not QWidget CSS.
        align = "center" if self._text_align == "center" else "left"
        label.setText(f'<p style="line-height:{self._line_height * 100:.0f}%; '
                      f'text-align:{align}; white-space: pre-wrap;">'
                      f'{escape(text).replace(chr(10), "<br>")}</p>')

    def _refresh_text(self) -> None:
        if self.label_dst is None:
            return
        from .overlay_layer import format_overlay_dst
        self._set_label_text(
            self.label_dst,
            format_overlay_dst(self._last_dst, self._last_provider, self._show_provider),
        )

    def show_text(self, src: str, dst: str, provider: str = "") -> None:
        self._destroy_inplace_widget()
        self._blocks = []
        # Repaint guard: repeated identical updates (e.g. a failing capture
        # poll) must not force a relayout every tick.
        key = (src, dst, provider, bool(self._show_provider))
        if key == self._last_key and self._w is not None:
            return
        self._last_key = key
        self._last_src = src
        self._last_dst = dst
        self._last_provider = provider
        if self._w is None:
            self.build()
        self._set_label_text(self.label_src, src)
        self._refresh_text()
        self._apply_mode()
        self._reposition()
        self._w.show()

    def show_blocks(self, src: str, dst: str, blocks: list[dict], provider: str = "") -> None:
        self._last_src = src
        self._last_dst = dst
        self._last_provider = provider
        self._blocks = list(blocks or [])
        if self._anchor != "inplace" or not self._blocks:
            self.show_text(src, dst, provider)
            return
        if self._w is not None:
            self._w.hide()
        try:
            import base64

            from PySide6.QtCore import QRectF, Qt
            from PySide6.QtGui import (
                QColor,
                QFont,
                QFontMetrics,
                QImage,
                QLinearGradient,
                QPainter,
                QPainterPath,
                QPen,
            )
            from PySide6.QtWidgets import QApplication, QWidget

            from ..inplace import ARCHETYPE_FONTS
        except Exception:
            self.show_text(src, dst, provider)
            return

        screen = self._target_screen() if hasattr(self, "_target_screen") else QApplication.primaryScreen()
        if screen is None:
            screen = QApplication.primaryScreen()
        geo = screen.geometry() if screen is not None else None
        sx = geo.x() if geo is not None else 0
        sy = geo.y() if geo is not None else 0
        sw = geo.width() if geo is not None else 1920
        sh = geo.height() if geo is not None else 1080
        font_override = str(self._font_family or "").strip()

        class _QtInplaceCanvas(QWidget):
            def __init__(self, blks, sx_, sy_, sw_, sh_, font_ov_):
                super().__init__(
                    None,
                    Qt.FramelessWindowHint
                    | Qt.WindowStaysOnTopHint
                    | Qt.Tool
                    | Qt.WindowTransparentForInput
                    | Qt.WindowDoesNotAcceptFocus,
                )
                self.setAttribute(Qt.WA_TranslucentBackground, True)
                self.setAttribute(Qt.WA_ShowWithoutActivating, True)
                self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                self._blks = blks
                self._sx = sx_
                self._sy = sy_
                self._sw = sw_
                self._sh = sh_
                self._font_override = font_ov_

            def paintEvent(self, _event):
                sx = self._sx
                sy = self._sy
                sw = self._sw
                font_override = self._font_override
                p = QPainter(self)
                p.setRenderHint(QPainter.Antialiasing, True)
                p.setRenderHint(QPainter.TextAntialiasing, True)
                for blk in self._blks:
                    text = str(blk.get("dst", "") or "").strip()
                    if not text:
                        continue
                    bx = float(blk.get("x", 0.0)) - sx
                    by = float(blk.get("y", 0.0)) - sy
                    bw = max(8.0, float(blk.get("w", 0.0)))
                    bh = max(8.0, float(blk.get("h", 0.0)))
                    style = blk.get("style") or {}
                    rect = QRectF(bx - 4.0, by - 2.0, bw + 8.0, bh + 4.0)
                    bg_mode = str(style.get("bg_mode", "solid") or "solid")
                    b64 = str(style.get("bg_patch_b64", "") or "")
                    painted_bg = False
                    if bg_mode == "inpaint" and b64:
                        try:
                            img = QImage.fromData(base64.b64decode(b64), "PNG")
                            if not img.isNull():
                                clip_path = QPainterPath()
                                clip_path.addRoundedRect(rect, 4.0, 4.0)
                                p.save()
                                p.setClipPath(clip_path)
                                p.drawImage(rect, img)
                                p.restore()
                                painted_bg = True
                        except Exception:
                            pass
                    if not painted_bg:
                        c1 = QColor(_safe_color(style.get("bg_color", ""), "#11111b"))
                        c1.setAlpha(245)
                        p.setPen(Qt.NoPen)
                        if bg_mode == "gradient" and style.get("bg_color_bottom"):
                            c2 = QColor(_safe_color(style.get("bg_color_bottom", ""), "#11111b"))
                            c2.setAlpha(245)
                            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
                            grad.setColorAt(0.0, c1)
                            grad.setColorAt(1.0, c2)
                            p.setBrush(grad)
                        else:
                            p.setBrush(c1)
                        p.drawRoundedRect(rect, 4.0, 4.0)

                    arch = str(style.get("font_archetype", "sans") or "sans")
                    fam = (font_override or ARCHETYPE_FONTS.get(arch, "Inter")).split(",")[0].strip()
                    orig_px = max(10, min(72, int(style.get("font_px", 18) or 18)))
                    min_px = max(10, int(orig_px * 0.65))
                    weight_num = max(300, min(800, int(style.get("font_weight", 500) or 500)))
                    align_str = str(blk.get("alignment", "left") or "left")
                    qt_align = (
                        Qt.AlignHCenter
                        if align_str == "center"
                        else (Qt.AlignRight if align_str == "right" else Qt.AlignLeft)
                    ) | Qt.AlignVCenter | Qt.TextWordWrap

                    font = QFont(fam)
                    font.setWeight(QFont.Weight(weight_num))
                    text_rect = QRectF(bx, by, min(bw * 1.15, max(bw, sw - bx - 8.0)), bh)
                    px = orig_px
                    while True:
                        font.setPixelSize(px)
                        fm = QFontMetrics(font)
                        br = fm.boundingRect(text_rect.toRect(), int(qt_align), text)
                        if br.height() <= bh * 1.18 or px <= min_px:
                            break
                        px -= 1
                    p.setFont(font)

                    sh_col = str(style.get("shadow_color", "") or "")
                    sh_dx = float(style.get("shadow_dx", 0.0) or 0.0)
                    sh_dy = float(style.get("shadow_dy", 0.0) or 0.0)
                    if sh_col and (sh_dx or sh_dy):
                        sc = QColor(_safe_color(sh_col, "#000000"))
                        sc.setAlpha(185)
                        p.setPen(sc)
                        p.drawText(text_rect.translated(sh_dx, sh_dy), int(qt_align), text)

                    out_col = str(style.get("outline_color", "") or "")
                    out_w = float(style.get("outline_width", 0.0) or 0.0)
                    if out_col and out_w > 0.0:
                        oc = QColor(_safe_color(out_col, "#000000"))
                        oc.setAlpha(240)
                        p.setPen(QPen(oc, max(1.0, out_w)))
                        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            p.drawText(text_rect.translated(ox * out_w, oy * out_w), int(qt_align), text)

                    fc = QColor(_safe_color(style.get("fg_color", ""), "#ffffff"))
                    p.setPen(fc)
                    p.drawText(text_rect, int(qt_align), text)
                p.end()

        if self._inplace_w is None:
            self._inplace_w = _QtInplaceCanvas(self._blocks, sx, sy, sw, sh, font_override)
        else:
            self._inplace_w._blks = self._blocks
            self._inplace_w._sx = sx
            self._inplace_w._sy = sy
            self._inplace_w._sw = sw
            self._inplace_w._sh = sh
            self._inplace_w._font_override = font_override
        self._inplace_w.setGeometry(sx, sy, sw, sh)
        self._inplace_w.show()
        self._inplace_w.update()

    def show_error(self, src: str, err: str) -> None:
        self.show_text(src, err, "err")

    def widget(self):
        if self._w is None:
            self.build()
        return self._w
