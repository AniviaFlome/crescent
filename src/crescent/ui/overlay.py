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


def make_overlay(opacity: float = 0.72, font_pt: int = 20):
    """Return a started overlay backend, preferring layer-shell."""
    try:
        from ..session import is_wayland_session
        from .overlay_layer import LayerOverlay, available
        # wlr-layer-shell only exists on Wayland; on X11 the child would die.
        if is_wayland_session() and available():
            ov = LayerOverlay(opacity=opacity, font_pt=font_pt)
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
        self._last_key: tuple[str, str, str] | None = None
        self._last_dst = ""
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
        self._click_through = True
        self._show_edges = False
        self._monitor = "auto"
        self._fade_ms = 120
        self._region = (0, 0, 800, 200)
        self.label_src = None
        self.label_dst = None
        self.history_view = None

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
        self.history_view = None

    def close(self) -> None:
        # Removed, not just hidden: destroy the widget so no surface remains
        # to intercept clicks. Rebuilt on the next show_text.
        self._destroy_widget()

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
        return max(0, min(255, int(round(self._plate_opacity * 255))))

    def _text_alpha(self) -> int:
        return max(0, min(255, int(round(self._text_opacity * 255))))

    def _apply_style(self) -> None:
        plate = f"rgba(17,17,27,{self._alpha()})"
        text = f"rgba(205,214,244,{self._text_alpha()})"
        src = f"rgba(166,173,200,{max(0, self._text_alpha() - 40)})"
        edge = ("border:1px solid rgba(205,214,244,90);"
                if self._show_edges else "border:none;")
        style = (f"color:{text};background:{plate};padding:10px 14px;"
                 f"border-radius:10px;{edge}font-size:{self._font_pt}pt;")
        src_style = (f"color:{src};background:{plate};padding:6px 14px;"
                     f"border-radius:10px;{edge}font-size:{max(9, self._font_pt - 4)}pt;")
        if self.label_src is not None:
            self.label_src.setStyleSheet(src_style)
        if self.label_dst is not None:
            self.label_dst.setStyleSheet(style)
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
                label.setMaximumHeight(fm.lineSpacing() * max(1, self._max_lines) + 8)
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

    def set_font(self, font_pt: int) -> None:
        self._font_pt = int(font_pt)
        self._apply_style()
        self._reposition()

    def set_mode(self, mode: str) -> None:
        self._mode = mode if mode in ("translation", "bilingual", "source") else "translation"
        self._apply_mode()

    def set_anchor(self, anchor: str) -> None:
        self._anchor = anchor if anchor in ("above", "below", "top", "bottom", "manual") else "above"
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
            x = rx + self._offset_x
            if self._anchor == "above":
                y = ry - height - 12 + self._offset_y
            elif self._anchor == "below":
                y = ry + rh + 12 + self._offset_y
            elif self._anchor == "top":
                y = geo.top() + 24 + self._offset_y
            elif self._anchor == "bottom":
                y = geo.bottom() - height - 24 + self._offset_y
            else:
                y = ry + self._offset_y
            x = max(geo.left() + 12, min(x, geo.right() - width - 12))
            y = max(geo.top() + 12, min(y, geo.bottom() - height - 12))
            self._w.move(x, y)
        except Exception:
            pass

    def build(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidget,
                                       QPushButton, QSlider, QSpinBox,
                                       QVBoxLayout, QWidget)

        w = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        w.setAttribute(Qt.WA_TranslucentBackground, True)
        w.setAttribute(Qt.WA_ShowWithoutActivating, True)
        w.setAttribute(Qt.WA_TransparentForMouseEvents, self._click_through)
        w.setWindowFlag(Qt.WindowTransparentForInput, self._click_through)
        w.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)
        w.resize(520, 160)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label_src = QLabel("", w)
        self.label_dst = QLabel("Crescent - pick a region to start", w)
        for lab in (self.label_src, self.label_dst):
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addWidget(lab)
        self._apply_style()

        self.history_view = QListWidget(w)
        self.history_view.setMaximumHeight(100)
        self.history_view.hide()
        layout.addWidget(self.history_view)

        row = QHBoxLayout()
        self.btn_copy = QPushButton("Copy", w)
        self.btn_copy.clicked.connect(self.copy_current)
        row.addWidget(self.btn_copy)
        self.btn_clear_hist = QPushButton("Clear", w)
        self.btn_clear_hist.clicked.connect(lambda: self.history_view.clear())
        row.addWidget(self.btn_clear_hist)
        layout.addLayout(row)

        orow = QHBoxLayout()
        self.opacity_slider = QSlider(Qt.Horizontal, w)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(int(self._plate_opacity * 100))
        self.opacity_slider.valueChanged.connect(lambda v: self.set_plate_opacity(v / 100.0))
        orow.addWidget(self.opacity_slider)
        self.font_spin = QSpinBox(w)
        self.font_spin.setRange(8, 32)
        self.font_spin.setValue(self._font_pt)
        self.font_spin.valueChanged.connect(self.set_font)
        orow.addWidget(self.font_spin)
        layout.addLayout(orow)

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

    def show_text(self, src: str, dst: str, provider: str = "") -> None:
        # Repaint guard: repeated identical updates (e.g. a failing capture
        # poll) must not force a relayout every tick.
        key = (src, dst, provider)
        if key == self._last_key and self._w is not None:
            return
        self._last_key = key
        self._last_dst = dst
        if self._w is None:
            self.build()
        self.label_src.setText(src)
        title = f"[{provider}] " if provider else ""
        self.label_dst.setText(f"{title}{dst}")
        if self.history_view is not None and src and dst:
            self.history_view.addItem(f"{src} => {title}{dst}")
            self.history_view.scrollToBottom()
        self._apply_mode()
        self._reposition()
        self._w.show()

    def show_error(self, src: str, err: str) -> None:
        self.show_text(src, err, "err")

    def widget(self):
        if self._w is None:
            self.build()
        return self._w
