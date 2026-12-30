"""LunaTranslator-inspired frameless, translucent Floating Reader window."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from .components.buttons import IconButton, repolish
from .components.controls import StatusDot

DEFAULT_TOOLBAR_ACTIONS = [
    "toggle_run",
    "capture_once",
    "pick_region",
    "input_mode",
    "hook_threads",
    "quick_translate",
    "toggle_source",
    "toggle_overlay",
    "opacity",
    "lock_toolbar",
    "history",
    "settings",
    "expand",
    "minimize",
]

TOOLBAR_ACTION_LABELS = {
    "toggle_run": "Start / Pause",
    "capture_once": "Capture once",
    "pick_region": "Pick region",
    "input_mode": "Input mode (OCR/Hook/Clip)",
    "hook_threads": "Hook threads",
    "quick_translate": "Quick translate",
    "toggle_source": "Show / hide source text",
    "toggle_overlay": "Toggle GTK overlay",
    "opacity": "Background opacity",
    "lock_toolbar": "Lock toolbar",
    "history": "History",
    "settings": "Settings",
    "expand": "Expand control window",
    "minimize": "Minimize to tray",
}

_EDGE_MARGIN = 6


class _ReaderSurface(QWidget):
    """Painted rounded translucent surface so alpha opacity stays crisp."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        vals = self._ctrl.settings.values or {}
        transparent = bool(vals.get("reader_bg_transparent", False))
        opacity = float(vals.get("reader_opacity", 0.88))
        opacity = max(0.0, min(1.0, opacity))
        alpha = 0 if transparent else round(opacity * 255)

        c = self._ctrl.colors.colors
        bg = QColor(c["readerBg"])
        bg.setAlpha(alpha)
        border = QColor(c["readerBorder"])
        border.setAlpha(60 if transparent else max(80, min(220, alpha)))

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.fillRect(rect, bg)
        if not transparent or self.underMouse():
            painter.setPen(QPen(border, 1.0))
            painter.drawRect(rect)
        painter.end()
        parent = self.parentWidget()
        if parent is not None and hasattr(parent, "_on_surface_painted"):
            parent._on_surface_painted()


class FloatingReaderWindow(QWidget):
    """Compact frameless translation window with auto-hiding customizable toolbar."""

    expandRequested = Signal(int)
    hookThreadsRequested = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self._clear_next_focus = False
        self.setObjectName("floatingReaderWindow")
        self.setWindowTitle("Crescent Reader")
        self.setWindowRole("crescent-reader")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setMinimumSize(360, 112)
        self.resize(620, 180)
        self._preferred_size = QSize(620, 180)
        self._awaiting_float_map = False
        self._always_on_top: bool | None = None
        self._applied_toolbar_order: list[str] | None = None
        self._hovered = False
        self._menu_open = False
        self._has_text_shadow = False
        self._unlock_resize_timer = QTimer(self)
        self._unlock_resize_timer.setSingleShot(True)
        self._unlock_resize_timer.timeout.connect(self._unlock_resize)
        self._editing = False
        self._drag_pos: QPoint | None = None
        self._toolbar = None
        self._apply_window_flags(initial=True)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._auto_hide_toolbar)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._surface = _ReaderSurface(controller, self)
        self._surface.setMouseTracking(True)
        self._surface.installEventFilter(self)
        outer.addWidget(self._surface)

        root = QVBoxLayout(self._surface)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # -- Auto-hiding / lockable slim icon toolbar ----------------------
        self._toolbar = QFrame(self._surface)
        self._toolbar.setObjectName("readerToolbar")
        self._toolbar.setProperty("role", "readerToolbar")
        self._toolbar.setFixedHeight(32)
        self._toolbar.setMouseTracking(True)
        self._toolbar.installEventFilter(self)

        self._tb_layout = QHBoxLayout(self._toolbar)
        self._tb_layout.setContentsMargins(8, 2, 8, 2)
        self._tb_layout.setSpacing(3)

        self._status_dot = StatusDot("idle", size=7, colors=controller.colors)
        self._tb_layout.addWidget(self._status_dot)

        self._action_widgets: dict[str, QWidget] = {}
        self._build_action_widgets()
        self._apply_toolbar_actions()

        root.addWidget(self._toolbar)

        # -- Reading area --------------------------------------------------
        self._scroll = QScrollArea(self._surface)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._scroll.setStyleSheet("background: transparent; border: none;")

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 10, 16, 12)
        body_layout.setSpacing(6)

        self._src_label = QLabel("")
        self._src_label.setObjectName("readerSourceText")
        self._src_label.setWordWrap(True)
        self._src_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._src_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        body_layout.addWidget(self._src_label)

        self._dst_label = QLabel("")
        self._dst_label.setObjectName("readerTranslationText")
        self._dst_label.setWordWrap(True)
        self._dst_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._dst_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        body_layout.addWidget(self._dst_label)

        # Inline edit row (hidden unless editing)
        self._edit_row = QWidget()
        er = QHBoxLayout(self._edit_row)
        er.setContentsMargins(0, 2, 0, 0)
        er.setSpacing(6)
        self._edit_input = QLineEdit()
        self._edit_input.setPlaceholderText(self.tr("Edit translation override…"))
        self._edit_input.returnPressed.connect(self._save_edit)
        er.addWidget(self._edit_input, 1)
        self._edit_save_btn = IconButton("check", tooltip=self.tr("Save edit"), size=24, icon_size=13, colors=controller.colors)
        self._edit_save_btn.clicked.connect(self._save_edit)
        er.addWidget(self._edit_save_btn)
        self._edit_cancel_btn = IconButton("x", tooltip=self.tr("Cancel edit"), size=24, icon_size=13, colors=controller.colors)
        self._edit_cancel_btn.clicked.connect(self._cancel_edit)
        er.addWidget(self._edit_cancel_btn)
        self._edit_row.hide()
        body_layout.addWidget(self._edit_row)

        # Quick text-action strip (shown on hover)
        self._text_actions = QWidget()
        ta = QHBoxLayout(self._text_actions)
        ta.setContentsMargins(0, 2, 0, 0)
        ta.setSpacing(4)
        self._stage_label = QLabel("")
        self._stage_label.setProperty("role", "muted")
        ta.addWidget(self._stage_label)
        ta.addStretch(1)
        self._btn_copy = IconButton("copy", tooltip=self.tr("Copy translation"), size=22, icon_size=12, colors=controller.colors)
        self._btn_copy.clicked.connect(lambda: self._ctrl.copyText(self._ctrl.lastDst))
        ta.addWidget(self._btn_copy)
        self._btn_edit = IconButton("sliders-horizontal", tooltip=self.tr("Edit translation"), size=22, icon_size=12, colors=controller.colors)
        self._btn_edit.clicked.connect(self._begin_edit)
        ta.addWidget(self._btn_edit)
        self._btn_tts = IconButton("play", tooltip=self.tr("Speak line (TTS)"), size=22, icon_size=12, colors=controller.colors)
        self._btn_tts.clicked.connect(lambda: self._ctrl.speakText(self._ctrl.lastDst or self._ctrl.lastSrc))
        ta.addWidget(self._btn_tts)
        self._btn_dict = IconButton("search", tooltip=self.tr("Lookup dictionary"), size=22, icon_size=12, colors=controller.colors)
        self._btn_dict.clicked.connect(lambda: self._ctrl.openDictionaryPanel())
        ta.addWidget(self._btn_dict)
        self._text_actions.hide()
        body_layout.addWidget(self._text_actions)

        body_layout.addStretch(1)
        self._scroll.setWidget(body)
        root.addWidget(self._scroll, 1)

        # Wire signals
        self._ctrl.stateChanged.connect(self.refresh)
        self._ctrl.translationReady.connect(self.refresh)
        self._ctrl.settings.valuesChanged.connect(self._on_settings_changed)
        self._ctrl.colors.changed.connect(self.refresh)

        self.refresh()
        self._sync_toolbar_visibility(force_show=True)

    # -- window flags / Wayland drag & resize ------------------------------
    def _apply_window_flags(self, *, initial: bool = False) -> None:
        on_top = bool((self._ctrl.settings.values or {}).get("reader_always_on_top", True))
        if not initial and on_top == self._always_on_top:
            return
        self._always_on_top = on_top
        # Dialog window type advertises floating intent on X11 (_NET_WM_WINDOW_TYPE_DIALOG)
        # and Wayland tiling compositors while keeping native move/resize.
        flags = Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
        if on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        was_vis = self.isVisible()
        self.setWindowFlags(flags)
        if was_vis:
            self.prepare_for_floating_map()
            self.show()

    def prepare_for_floating_map(self) -> None:
        """Lock min_size == max_size for the initial map so tiling WMs auto-float."""
        w = max(360, self._preferred_size.width())
        h = max(112, self._preferred_size.height())
        self._unlock_resize_timer.stop()
        self._awaiting_float_map = True
        self.setFixedSize(w, h)

    def _on_surface_painted(self) -> None:
        """Unlock resizing only after the compositor has configured and painted the window."""
        if self._awaiting_float_map:
            self._awaiting_float_map = False
            self._unlock_resize_timer.start(250)

    def _unlock_resize(self) -> None:
        """Restore free resizing after the compositor has mapped the window as floating."""
        self.setMinimumSize(360, 112)
        self.setMaximumSize(16777215, 16777215)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if (self.minimumSize() != self.maximumSize()
                and self.width() >= 360
                and self.height() >= 112):
            self._preferred_size = self.size()

    def _edge_at(self, pos: QPoint):
        edges = Qt.Edge(0)
        if pos.x() <= _EDGE_MARGIN:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - _EDGE_MARGIN:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= _EDGE_MARGIN:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= self.height() - _EDGE_MARGIN:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _update_cursor_for_edge(self, edges) -> None:
        if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            edges = self._edge_at(pos)
            win = self.windowHandle()
            if edges and win is not None and win.startSystemResize(edges):
                event.accept()
                return
            if win is not None and win.startSystemMove():
                event.accept()
                return
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
            return
        self._update_cursor_for_edge(self._edge_at(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def eventFilter(self, obj, event) -> bool:
        if (
            self._toolbar is not None
            and obj is self._toolbar
            and event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            win = self.windowHandle()
            if win is not None and win.startSystemMove():
                return True
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        return super().eventFilter(obj, event)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._hide_timer.stop()
        self._toolbar.show()
        self._text_actions.show()
        self._surface.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        locked = bool((self._ctrl.settings.values or {}).get("reader_toolbar_locked", False))
        if not locked and not self._menu_open:
            delay = 0 if self._ctrl.colors.reducedMotion else 250
            self._hide_timer.start(delay)
        self._text_actions.hide()
        self._surface.update()
        super().leaveEvent(event)

    def _auto_hide_toolbar(self) -> None:
        locked = bool((self._ctrl.settings.values or {}).get("reader_toolbar_locked", False))
        if locked or self._hovered or self._menu_open:
            return
        self._toolbar.hide()

    def _sync_toolbar_visibility(self, *, force_show: bool = False) -> None:
        locked = bool((self._ctrl.settings.values or {}).get("reader_toolbar_locked", False))
        if locked or force_show or self._hovered or self._menu_open:
            self._toolbar.show()
        else:
            self._toolbar.hide()

    # -- customizable toolbar actions --------------------------------------
    def _build_action_widgets(self) -> None:
        c = self._ctrl.colors

        btn_run = IconButton("play", tooltip=self.tr("Start translating"), size=24, icon_size=13, colors=c)
        btn_run.setObjectName("readerStartButton")
        btn_run.clicked.connect(self._ctrl.togglePause)
        self._action_widgets["toggle_run"] = btn_run

        btn_once = IconButton("scan", tooltip=self.tr("Capture once"), size=24, icon_size=13, colors=c)
        btn_once.setObjectName("readerCaptureOnceButton")
        btn_once.clicked.connect(self._ctrl.ocrOnce)
        self._action_widgets["capture_once"] = btn_once

        btn_region = IconButton("crop", tooltip=self.tr("Pick region"), size=24, icon_size=13, colors=c)
        btn_region.setObjectName("readerPickRegionButton")
        btn_region.clicked.connect(self._ctrl.pickRegion)
        self._action_widgets["pick_region"] = btn_region

        btn_mode = IconButton("layers", tooltip=self.tr("Cycle input mode (OCR / Hook / Clipboard)"), size=24, icon_size=13, colors=c)
        btn_mode.clicked.connect(self._cycle_input_mode)
        self._action_widgets["input_mode"] = btn_mode

        btn_hook = IconButton("terminal", tooltip=self.tr("Hook threads…"), size=24, icon_size=13, colors=c)
        btn_hook.clicked.connect(self.hookThreadsRequested.emit)
        self._action_widgets["hook_threads"] = btn_hook

        btn_qt = IconButton("globe", tooltip=self.tr("Quick translate…"), size=24, icon_size=13, colors=c)
        btn_qt.clicked.connect(self._ctrl.openQuickTranslate)
        self._action_widgets["quick_translate"] = btn_qt

        btn_src = IconButton("captions", tooltip=self.tr("Show / hide source text"), size=24, icon_size=13, checkable=True, colors=c)
        btn_src.setObjectName("readerToggleSourceButton")
        btn_src.clicked.connect(self._toggle_source)
        self._action_widgets["toggle_source"] = btn_src

        btn_overlay = IconButton("eye", tooltip=self.tr("Toggle GTK overlay"), size=24, icon_size=13, checkable=True, colors=c)
        btn_overlay.clicked.connect(self._ctrl.toggleOverlay)
        self._action_widgets["toggle_overlay"] = btn_overlay

        btn_opacity = IconButton("palette", tooltip=self.tr("Background opacity / transparent toggle"), size=24, icon_size=13, colors=c)
        btn_opacity.clicked.connect(self._open_opacity_menu)
        self._action_widgets["opacity"] = btn_opacity

        btn_lock = IconButton("check", tooltip=self.tr("Auto-hide toolbar (click to lock visible)"), size=24, icon_size=13, checkable=True, colors=c)
        btn_lock.setObjectName("readerLockToolbarButton")
        btn_lock.clicked.connect(self._toggle_lock)
        self._action_widgets["lock_toolbar"] = btn_lock

        btn_hist = IconButton("history", tooltip=self.tr("Open History"), size=24, icon_size=13, colors=c)
        btn_hist.clicked.connect(lambda: self.expandRequested.emit(2))
        self._action_widgets["history"] = btn_hist

        btn_set = IconButton("settings", tooltip=self.tr("Open Settings"), size=24, icon_size=13, colors=c)
        btn_set.clicked.connect(lambda: self.expandRequested.emit(3))
        self._action_widgets["settings"] = btn_set

        btn_expand = IconButton("external-link", tooltip=self.tr("Expand control window"), size=24, icon_size=13, colors=c)
        btn_expand.setObjectName("readerExpandButton")
        btn_expand.clicked.connect(lambda: self.expandRequested.emit(0))
        self._action_widgets["expand"] = btn_expand

        btn_min = IconButton("power", tooltip=self.tr("Hide / minimize"), size=24, icon_size=13, colors=c)
        btn_min.clicked.connect(self._ctrl.minimizeWindow)
        self._action_widgets["minimize"] = btn_min

        # Keep Tab focus for keyboard users, without leaving a stuck accent
        # focus ring after mouse clicks that mimics the :checked state.
        for widget in self._action_widgets.values():
            widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def _apply_toolbar_actions(self) -> None:
        raw = (self._ctrl.settings.values or {}).get("reader_toolbar_actions")
        order = list(raw) if isinstance(raw, list) and raw else list(DEFAULT_TOOLBAR_ACTIONS)
        if order == self._applied_toolbar_order:
            return
        self._applied_toolbar_order = order

        # Remove existing action widgets + stretch from layout without deleting them.
        while self._tb_layout.count() > 1:
            item = self._tb_layout.takeAt(1)
            w = item.widget()
            if w is not None:
                w.setParent(self._toolbar)
                w.hide()

        left_ids = {"toggle_run", "capture_once", "pick_region", "input_mode", "hook_threads"}
        added_stretch = False
        for key in order:
            w = self._action_widgets.get(key)
            if w is None:
                continue
            if key not in left_ids and not added_stretch:
                self._tb_layout.addStretch(1)
                added_stretch = True
            self._tb_layout.addWidget(w)
            w.show()
        if not added_stretch:
            self._tb_layout.addStretch(1)

    def _cycle_input_mode(self) -> None:
        modes = ("ocr", "hook", "clipboard")
        cur = str(self._ctrl.inputMode or "ocr")
        nxt = modes[(modes.index(cur) + 1) % len(modes)] if cur in modes else "ocr"
        self._ctrl.setInputMode(nxt)

    def _toggle_source(self, checked: bool) -> None:
        show = bool(checked)
        self._ctrl.settings.setValue("live_show_source", show)
        self._ctrl.settings.setValue("overlay_mode", "bilingual" if show else "translation")
        self._ctrl.settings.save()
        self.refresh()

    def _toggle_lock(self, checked: bool) -> None:
        locked = bool(checked)
        self._ctrl.settings.setValue("reader_toolbar_locked", locked)
        self._ctrl.settings.save()
        if locked:
            self._hide_timer.stop()
            self._toolbar.show()
        elif not self._hovered and not self._menu_open:
            self._toolbar.hide()
        self.refresh()

    def _open_opacity_menu(self) -> None:
        menu = QMenu(self)
        panel = QFrame()
        panel.setMinimumWidth(220)
        v = QVBoxLayout(panel)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)

        vals = self._ctrl.settings.values or {}
        lbl = QLabel(self.tr("Reader background opacity"))
        lbl.setProperty("role", "muted")
        v.addWidget(lbl)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(round(float(vals.get("reader_opacity", 0.88)) * 100))
        slider.valueChanged.connect(lambda val: self._set_opacity(val / 100.0))
        v.addWidget(slider)

        act_panel = QWidgetAction(menu)
        act_panel.setDefaultWidget(panel)
        menu.addAction(act_panel)
        menu.addSeparator()
        is_trans = bool(vals.get("reader_bg_transparent", False))
        toggle_act = menu.addAction(
            self.tr("Restore background") if is_trans else self.tr("Transparent background")
        )
        toggle_act.triggered.connect(self._toggle_transparent)
        btn = self._action_widgets.get("opacity")
        pos = btn.mapToGlobal(btn.rect().bottomLeft()) if btn else QCursor.pos()
        self._menu_open = True
        try:
            menu.exec(pos)
        finally:
            self._menu_open = False

    def _set_opacity(self, value: float) -> None:
        self._ctrl.settings.setValue("reader_bg_transparent", False)
        self._ctrl.settings.setValue("reader_opacity", max(0.0, min(1.0, float(value))))
        self._surface.update()
        self._apply_text_shadow()

    def _toggle_transparent(self) -> None:
        cur = bool((self._ctrl.settings.values or {}).get("reader_bg_transparent", False))
        self._ctrl.settings.setValue("reader_bg_transparent", not cur)
        self._ctrl.settings.save()
        self._surface.update()
        self._apply_text_shadow()

    def _apply_text_shadow(self) -> None:
        vals = self._ctrl.settings.values or {}
        needs_shadow = bool(vals.get("reader_bg_transparent", False)) or float(vals.get("reader_opacity", 0.88)) < 0.45
        if needs_shadow == self._has_text_shadow:
            return
        self._has_text_shadow = needs_shadow
        for lbl in (self._src_label, self._dst_label):
            if needs_shadow:
                eff = QGraphicsDropShadowEffect(lbl)
                eff.setBlurRadius(6)
                eff.setOffset(0, 1)
                eff.setColor(QColor(0, 0, 0, 230))
                lbl.setGraphicsEffect(eff)
            else:
                lbl.setGraphicsEffect(None)

    # -- inline edit -------------------------------------------------------
    def _begin_edit(self) -> None:
        if not self._ctrl.lastDst:
            return
        self._editing = True
        self._edit_input.setText(self._ctrl.lastDst)
        self._edit_row.show()
        self._edit_input.setFocus()

    def _cancel_edit(self) -> None:
        self._editing = False
        self._edit_row.hide()

    def _save_edit(self) -> None:
        clean = self._edit_input.text().strip()
        if clean:
            self._ctrl.editLastTranslation(clean)
        self._cancel_edit()

    def _on_settings_changed(self) -> None:
        self._apply_window_flags()
        self._apply_toolbar_actions()
        self._sync_toolbar_visibility()
        self._apply_text_shadow()
        self._surface.update()
        self.refresh()

    def refresh(self) -> None:
        c = self._ctrl.colors.colors
        vals = self._ctrl.settings.values or {}

        running = bool(self._ctrl.running)
        busy = bool(self._ctrl.busy)
        self._status_dot.set_state("ok" if running else ("active" if busy else "idle"))

        btn_run = self._action_widgets.get("toggle_run")
        if isinstance(btn_run, IconButton):
            btn_run.set_icon_name("pause" if running else "play")
            btn_run.set_tooltip_text(self.tr("Pause translation") if running else self.tr("Start translating"))

        btn_mode = self._action_widgets.get("input_mode")
        if isinstance(btn_mode, IconButton):
            mode = str(self._ctrl.inputMode or "ocr").upper()
            btn_mode.set_tooltip_text(self.tr("Input mode: ") + mode + self.tr(" (click to cycle)"))

        btn_src = self._action_widgets.get("toggle_source")
        show_src = bool(vals.get("live_show_source", True))
        if isinstance(btn_src, IconButton):
            if btn_src.isChecked() != show_src:
                btn_src.blockSignals(True)
                btn_src.setChecked(show_src)
                btn_src.blockSignals(False)
                repolish(btn_src)
            btn_src.set_tooltip_text(self.tr("Hide source text") if show_src else self.tr("Show source text"))

        btn_overlay = self._action_widgets.get("toggle_overlay")
        if isinstance(btn_overlay, IconButton):
            vis = bool(self._ctrl.overlayVisible)
            if btn_overlay.isChecked() != vis:
                btn_overlay.blockSignals(True)
                btn_overlay.setChecked(vis)
                btn_overlay.blockSignals(False)
                repolish(btn_overlay)
            btn_overlay.set_icon_name("eye" if vis else "eye-off")

        btn_lock = self._action_widgets.get("lock_toolbar")
        if isinstance(btn_lock, IconButton):
            locked = bool(vals.get("reader_toolbar_locked", False))
            if btn_lock.isChecked() != locked:
                btn_lock.blockSignals(True)
                btn_lock.setChecked(locked)
                btn_lock.blockSignals(False)
                repolish(btn_lock)
            btn_lock.set_tooltip_text(
                self.tr("Toolbar locked (click to auto-hide)")
                if locked
                else self.tr("Auto-hide toolbar (click to lock visible)")
            )

        src_text = str(self._ctrl.lastSrc or "")
        dst_text = str(self._ctrl.lastDst or "")
        src_pt = int(vals.get("live_src_pt", 13))
        dst_pt = int(vals.get("live_translation_pt", 18))

        self._src_label.setVisible(show_src and bool(src_text))
        self._src_label.setText(src_text)
        f_src = QFont(self._ctrl.colors.fontFamily)
        f_src.setPixelSize(max(10, min(28, src_pt)))
        self._src_label.setFont(f_src)
        src_ss = f"color: {c['textSecondary']}; background: transparent;"
        if self._src_label.styleSheet() != src_ss:
            self._src_label.setStyleSheet(src_ss)

        f_dst = QFont(self._ctrl.colors.fontFamily)
        f_dst.setPixelSize(max(12, min(38, dst_pt)))
        f_dst.setWeight(QFont.Weight.Medium)
        self._dst_label.setFont(f_dst)
        if dst_text:
            self._dst_label.setText(dst_text)
            dst_ss = f"color: {c['textPrimary']}; background: transparent;"
        else:
            hint = self.tr("Ready — capture a line, attach a hook, or start translating.")
            self._dst_label.setText(hint)
            dst_ss = f"color: {c['textMuted']}; background: transparent;"
        if self._dst_label.styleSheet() != dst_ss:
            self._dst_label.setStyleSheet(dst_ss)

        stage = str(self._ctrl.stage or "idle")
        if busy and stage != "idle":
            self._stage_label.setText(f"{self.tr('Working')} · {stage}")
        else:
            self._stage_label.setText(str(self._ctrl.inputMode or "ocr").upper())
        self._apply_text_shadow()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._clear_next_focus = True
        QTimer.singleShot(0, self._clear_initial_focus)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and self._clear_next_focus
        ):
            self._clear_next_focus = False
            QTimer.singleShot(0, self._clear_initial_focus)

    def _clear_initial_focus(self) -> None:
        fw = self.focusWidget()
        if fw is not None:
            fw.clearFocus()
