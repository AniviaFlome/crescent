"""Console page: session controls, live translation, session log, and companion rail."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..components.buttons import AppButton, IconButton
from ..components.capture_preview import CapturePreviewWidget
from ..components.controls import ChipLabel, StatusDot
from ..components.layout import Banner, Card, Divider, SectionLabel
from ..components.sparkline import SparklineWidget


class ConsolePage(QWidget):
    """Primary expanded translation console matching AppController live state."""

    hookThreadsRequested = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("livePage")
        self.setAccessibleName(self.tr("Console"))
        self._editing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # -- Session control bar -------------------------------------------
        session_bar = QWidget()
        session_bar.setProperty("role", "sessionBar")
        session_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        session_bar.setFixedHeight(int(controller.colors.metrics.get("sessionBarHeight", 44)))
        sb = QHBoxLayout(session_bar)
        sb.setContentsMargins(16, 0, 16, 0)
        sb.setSpacing(8)

        self._dot = StatusDot("idle", size=8, colors=controller.colors)
        sb.addWidget(self._dot)

        self._start_btn = AppButton(
            self.tr("Start translating"),
            icon_name="play",
            variant="primary",
            compact=True,
            colors=controller.colors,
        )
        self._start_btn.setObjectName("startCaptureButton")
        self._start_btn.clicked.connect(self._ctrl.togglePause)
        sb.addWidget(self._start_btn)

        self._once_btn = AppButton(
            self.tr("Capture once"),
            icon_name="scan",
            compact=True,
            colors=controller.colors,
        )
        self._once_btn.setObjectName("captureOnceButton")
        self._once_btn.clicked.connect(self._ctrl.ocrOnce)
        sb.addWidget(self._once_btn)

        self._region_btn = AppButton(
            self.tr("Pick region"),
            icon_name="crop",
            variant="ghost",
            compact=True,
            colors=controller.colors,
        )
        self._region_btn.setObjectName("pickRegionButton")
        self._region_btn.clicked.connect(self._ctrl.pickRegion)
        sb.addWidget(self._region_btn)

        self._more_btn = IconButton(
            "ellipsis",
            tooltip=self.tr("More translation actions"),
            size=28,
            icon_size=15,
            colors=controller.colors,
        )
        self._more_btn.setObjectName("moreActionsButton")
        self._more_btn.clicked.connect(self._open_more_menu)
        sb.addWidget(self._more_btn)

        div = Divider("v")
        div.setFixedHeight(18)
        sb.addWidget(div)

        # Input mode segmented control
        seg_wrap = QWidget()
        seg_wrap.setProperty("role", "segmentedGroup")
        seg_wrap.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        seg_wrap.setFixedHeight(28)
        seg_layout = QHBoxLayout(seg_wrap)
        seg_layout.setContentsMargins(2, 2, 2, 2)
        seg_layout.setSpacing(2)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_buttons: dict[str, QToolButton] = {}
        for mode_id, mode_label in (("ocr", "OCR"), ("hook", "Hook"), ("clipboard", "Clipboard")):
            btn = QToolButton()
            btn.setProperty("role", "segmented")
            btn.setText(self.tr(mode_label))
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.clicked.connect(lambda _c=False, m=mode_id: self._ctrl.setInputMode(m))
            self._mode_group.addButton(btn)
            self._mode_buttons[mode_id] = btn
            seg_layout.addWidget(btn)
        sb.addWidget(seg_wrap)

        sb.addStretch(1)

        self._hook_btn = AppButton(
            self.tr("Hook threads"),
            icon_name="terminal",
            variant="ghost",
            compact=True,
            colors=controller.colors,
        )
        self._hook_btn.clicked.connect(self.hookThreadsRequested.emit)
        sb.addWidget(self._hook_btn)

        self._overlay_btn = AppButton(
            self.tr("Show overlay"),
            icon_name="eye",
            variant="ghost",
            compact=True,
            colors=controller.colors,
        )
        self._overlay_btn.clicked.connect(self._ctrl.toggleOverlay)
        sb.addWidget(self._overlay_btn)

        self._telemetry_btn = IconButton(
            "activity",
            tooltip=self.tr("Toggle telemetry rail"),
            size=28,
            icon_size=15,
            checkable=True,
            colors=controller.colors,
        )
        self._telemetry_btn.clicked.connect(
            lambda checked: self._ctrl.settings.setValue("live_show_pipeline", bool(checked))
        )
        sb.addWidget(self._telemetry_btn)

        root.addWidget(session_bar)

        # -- Error / Stale Region Alert ------------------------------------
        self._alert = Banner("", tone="warning")
        self._alert_action = AppButton(
            self.tr("Pick region"), compact=True, variant="primary", colors=controller.colors
        )
        self._alert_action.clicked.connect(self._ctrl.pickRegion)
        self._alert.add_action(self._alert_action)
        self._alert.hide()
        alert_wrap = QHBoxLayout()
        alert_wrap.setContentsMargins(16, 10, 16, 0)
        alert_wrap.addWidget(self._alert)
        root.addLayout(alert_wrap)

        # -- Workspace -----------------------------------------------------
        body = QHBoxLayout()
        body.setContentsMargins(16, 14, 16, 14)
        body.setSpacing(14)

        # Left column: Live translation card + session log
        left = QVBoxLayout()
        left.setSpacing(12)

        trans_card = Card(surface="mantle", padding=16, spacing=10)
        trans_card.setObjectName("translationCard")

        tc_hdr = QHBoxLayout()
        tc_hdr.setSpacing(8)
        self._tc_dot = StatusDot("idle", size=7, colors=controller.colors)
        tc_hdr.addWidget(self._tc_dot)
        self._tc_title = QLabel(self.tr("Live translation"))
        self._tc_title.setProperty("role", "sectionLabel")
        tc_hdr.addWidget(self._tc_title, 1)
        self._tc_mode_chip = ChipLabel("", tone="success", mono=True)
        tc_hdr.addWidget(self._tc_mode_chip)
        trans_card.add_layout(tc_hdr)

        self._src_label = QLabel("")
        self._src_label.setObjectName("liveSourceText")
        self._src_label.setWordWrap(True)
        self._src_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        trans_card.add_widget(self._src_label)

        self._dst_label = QLabel("")
        self._dst_label.setObjectName("liveTranslationText")
        self._dst_label.setWordWrap(True)
        self._dst_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._dst_label.setMinimumHeight(44)
        trans_card.add_widget(self._dst_label)

        # Inline edit row
        self._edit_row = QWidget()
        er = QHBoxLayout(self._edit_row)
        er.setContentsMargins(0, 0, 0, 0)
        er.setSpacing(6)
        self._edit_input = QLineEdit()
        self._edit_input.returnPressed.connect(self._save_edit)
        er.addWidget(self._edit_input, 1)
        btn_save = AppButton(self.tr("Save"), variant="primary", compact=True, colors=controller.colors)
        btn_save.clicked.connect(self._save_edit)
        er.addWidget(btn_save)
        btn_cancel = AppButton(self.tr("Cancel"), variant="ghost", compact=True, colors=controller.colors)
        btn_cancel.clicked.connect(self._cancel_edit)
        er.addWidget(btn_cancel)
        self._edit_row.hide()
        trans_card.add_widget(self._edit_row)

        # Action row
        tc_actions = QHBoxLayout()
        tc_actions.setSpacing(6)
        self._provider_lbl = QLabel("")
        self._provider_lbl.setProperty("role", "muted")
        tc_actions.addWidget(self._provider_lbl)
        tc_actions.addStretch(1)
        copy_btn = AppButton(self.tr("Copy"), icon_name="copy", variant="ghost", compact=True, colors=controller.colors)
        copy_btn.clicked.connect(lambda: self._ctrl.copyText(self._ctrl.lastDst))
        tc_actions.addWidget(copy_btn)
        edit_btn = AppButton(self.tr("Edit"), icon_name="sliders-horizontal", variant="ghost", compact=True, colors=controller.colors)
        edit_btn.clicked.connect(self._begin_edit)
        tc_actions.addWidget(edit_btn)
        tts_btn = AppButton(self.tr("Speak"), icon_name="play", variant="ghost", compact=True, colors=controller.colors)
        tts_btn.clicked.connect(lambda: self._ctrl.speakText(self._ctrl.lastDst or self._ctrl.lastSrc))
        tc_actions.addWidget(tts_btn)
        anki_btn = AppButton(self.tr("Anki"), icon_name="plus", variant="ghost", compact=True, colors=controller.colors)
        anki_btn.clicked.connect(lambda: self._ctrl.sendToAnki(self._ctrl.lastSrc, self._ctrl.lastDst))
        tc_actions.addWidget(anki_btn)
        trans_card.add_layout(tc_actions)

        left.addWidget(trans_card)

        # Session Log
        log_hdr = QHBoxLayout()
        log_hdr.addWidget(SectionLabel(self.tr("SESSION LOG")))
        self._log_count = QLabel("0 lines")
        self._log_count.setProperty("role", "mono")
        log_hdr.addWidget(self._log_count)
        log_hdr.addStretch(1)
        hist_btn = AppButton(self.tr("History"), icon_name="history", variant="ghost", compact=True, colors=controller.colors)
        hist_btn.clicked.connect(lambda: self._ctrl.setCurrentPage(2))
        log_hdr.addWidget(hist_btn)
        clear_btn = AppButton(self.tr("Clear"), variant="ghost", compact=True, colors=controller.colors)
        clear_btn.clicked.connect(self._ctrl.clearContext)
        log_hdr.addWidget(clear_btn)
        left.addLayout(log_hdr)

        self._recent_list = QListWidget()
        self._recent_list.setObjectName("recentLinesList")
        self._recent_list.setAccessibleName(self.tr("Session log"))
        self._recent_list.itemActivated.connect(self._copy_recent_item)
        self._recent_list.itemClicked.connect(self._copy_recent_item)
        left.addWidget(self._recent_list, 1)

        self._recent_empty = QLabel(
            self.tr("Translated dialogue collects here. Your full transcript is saved in History.")
        )
        self._recent_empty.setProperty("role", "muted")
        self._recent_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._recent_empty.setWordWrap(True)
        empty_layout = QVBoxLayout(self._recent_list)
        empty_layout.addWidget(self._recent_empty)

        body.addLayout(left, 1)

        # Right companion rail
        self._rail = QWidget()
        self._rail.setObjectName("consoleCompanionRail")
        self._rail.setFixedWidth(320)
        rail_l = QVBoxLayout(self._rail)
        rail_l.setContentsMargins(0, 0, 0, 0)
        rail_l.setSpacing(12)

        src_card = Card(self.tr("Capture source"), padding=12, spacing=8)
        self._preview = CapturePreviewWidget(controller)
        src_card.add_widget(self._preview)
        self._region_meta = QLabel("")
        self._region_meta.setProperty("role", "mono")
        src_card.add_widget(self._region_meta)
        rail_l.addWidget(src_card)

        chain_card = Card(self.tr("Active chain"), padding=12, spacing=6)
        self._chain_lbl = QLabel("")
        self._chain_lbl.setWordWrap(True)
        self._chain_lbl.setProperty("role", "mono")
        chain_card.add_widget(self._chain_lbl)
        rail_l.addWidget(chain_card)

        self._telemetry_card = Card(self.tr("Telemetry"), padding=12, spacing=6)
        self._lat_lbl = QLabel("—")
        self._lat_lbl.setProperty("role", "metricValue")
        self._telemetry_card.add_widget(self._lat_lbl)
        self._sparkline = SparklineWidget(colors=controller.colors)
        self._telemetry_card.add_widget(self._sparkline)
        self._stats_meta = QLabel("")
        self._stats_meta.setProperty("role", "muted")
        self._telemetry_card.add_widget(self._stats_meta)
        rail_l.addWidget(self._telemetry_card)

        rail_l.addStretch(1)
        body.addWidget(self._rail)

        root.addLayout(body, 1)

        # Wire controller updates
        self._ctrl.stateChanged.connect(self.refresh)
        self._ctrl.translationReady.connect(self.refresh)
        self._ctrl.settings.valuesChanged.connect(self.refresh)
        self._ctrl.colors.changed.connect(self.refresh)
        self._ctrl.recentHistory.changed.connect(self._refresh_recent_log)
        self.refresh()
        self._refresh_recent_log()

    def _open_more_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction(self.tr("Quick translate…"), self._ctrl.openQuickTranslate)
        menu.addSeparator()
        menu.addAction(self.tr("Translate clipboard"), self._ctrl.readClipboard)
        menu.addAction(self.tr("Translate file…"), self._ctrl.translateFileDialog)
        menu.addAction(self.tr("Open image…"), self._ctrl.translateImageDialog)
        menu.addAction(self.tr("Translate screen area…"), self._ctrl.translateRegionDialog)
        menu.addSeparator()
        menu.addAction(self.tr("Auto-detect text region"), self._ctrl.autoDetectRegion)
        menu.addAction(self.tr("Pin window…"), self._ctrl.selectPortalWindow)
        menu.addAction(self.tr("Pin monitor…"), self._ctrl.selectPortalMonitor)
        unpin = menu.addAction(self.tr("Unpin portal"), self._ctrl.clearPortalSource)
        unpin.setEnabled(bool(self._ctrl.portalPinned))
        menu.addSeparator()
        menu.addAction(self.tr("Dictionary & offline…"), self._ctrl.openDictionaryPanel)
        menu.addAction(self.tr("Overlay font & position…"), self._ctrl.openOverlayQuickControls)
        menu.addAction(self.tr("Add capture region…"), self._ctrl.addExtraRegion)
        clr = menu.addAction(
            f"{self.tr('Clear extra regions: ')}{self._ctrl.extraRegionCount}",
            self._ctrl.clearExtraRegions,
        )
        clr.setEnabled(int(self._ctrl.extraRegionCount) > 0)
        menu.exec(self._more_btn.mapToGlobal(self._more_btn.rect().bottomLeft()))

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

    def _copy_recent_item(self, item: QListWidgetItem) -> None:
        dst = item.data(Qt.ItemDataRole.UserRole)
        if dst:
            self._ctrl.copyText(str(dst))

    def _refresh_recent_log(self) -> None:
        model = self._ctrl.recentHistory
        count = int(model.count)
        self._log_count.setText(f"{count} lines")
        self._recent_empty.setVisible(count == 0)
        self._recent_list.clear()
        for i in range(count):
            entry = model.entryAt(i)
            if not isinstance(entry, dict):
                continue
            ts = str(entry.get("time") or "")
            dst = str(entry.get("dst") or "")
            src = str(entry.get("src") or "")
            lat = int(entry.get("latency") or 0)
            suffix = f"   {lat} ms" if lat > 0 else ""
            item = QListWidgetItem(f"{ts}   {dst}{suffix}")
            item.setData(Qt.ItemDataRole.UserRole, dst)
            if src:
                item.setToolTip(f"{src}\n{dst}\nClick to copy")
            else:
                item.setToolTip(f"{dst}\nClick to copy")
            self._recent_list.addItem(item)
        if count > 0:
            self._recent_list.scrollToBottom()

    def refresh(self) -> None:
        c = self._ctrl.colors.colors
        vals = self._ctrl.settings.values or {}
        running = bool(self._ctrl.running)
        busy = bool(self._ctrl.busy)
        stage = str(self._ctrl.stage or "idle")
        active_work = busy and stage in ("ocr", "translate", "settling")

        self._dot.set_state("ok" if running else ("active" if busy else "idle"))
        self._start_btn.setText(self.tr("Pause") if running else self.tr("Start translating"))
        self._start_btn.set_icon_name("pause" if running else "play")
        self._start_btn.set_variant("danger" if running else "primary")
        self._region_btn.setText(
            self.tr("Pick window part")
            if (self._ctrl.portalPinned and self._ctrl.portalSourceType == "window")
            else self.tr("Pick region")
        )

        cur_mode = str(self._ctrl.inputMode or "ocr")
        for mid, btn in self._mode_buttons.items():
            btn.setChecked(mid == cur_mode)

        ov_vis = bool(self._ctrl.overlayVisible)
        self._overlay_btn.setText(self.tr("Hide overlay") if ov_vis else self.tr("Show overlay"))
        self._overlay_btn.set_icon_name("eye-off" if ov_vis else "eye")

        show_pipe = bool(vals.get("live_show_pipeline", True))
        self._telemetry_btn.setChecked(show_pipe)
        self._telemetry_card.setVisible(show_pipe)

        # Alerts
        err_txt = str(getattr(self._ctrl, "errorText", "") or "")
        if err_txt:
            self._alert.label.setText(err_txt)
            self._alert.setProperty("tone", "danger")
            self._alert_action.hide()
            self._alert.show()
        elif getattr(self._ctrl, "regionStale", False):
            self._alert.label.setText(self.tr("Capture source changed — re-pick the dialogue region."))
            self._alert.setProperty("tone", "warning")
            self._alert_action.show()
            self._alert.show()
        else:
            self._alert.hide()

        # Translation card
        self._tc_dot.set_state("active" if active_work else ("ok" if (running or self._ctrl.lastDst) else "idle"))
        self._tc_title.setText(
            f"{self.tr('Working · ')}{stage}" if active_work else self.tr("Live translation")
        )
        self._tc_mode_chip.setVisible(running)
        auto_mode = str(getattr(self._ctrl, "ocrAutoMode", "analysis"))
        self._tc_mode_chip.setText(
            "Manual" if auto_mode == "trigger" else ("Auto · Periodic" if auto_mode == "period" else "Auto · Analysis")
        )

        show_src = bool(vals.get("live_show_source", True))
        src_text = str(self._ctrl.lastSrc or "")
        dst_text = str(self._ctrl.lastDst or "")
        self._src_label.setVisible(show_src and bool(src_text))
        self._src_label.setText(src_text)
        f_src = QFont(self._ctrl.colors.fontFamily)
        f_src.setPixelSize(max(10, min(28, int(vals.get("live_src_pt", 15)))))
        self._src_label.setFont(f_src)
        src_ss = f"color: {c['textSecondary']};"
        if self._src_label.styleSheet() != src_ss:
            self._src_label.setStyleSheet(src_ss)

        f_dst = QFont(self._ctrl.colors.fontFamily)
        f_dst.setPixelSize(max(12, min(38, int(vals.get("live_translation_pt", 22)))))
        f_dst.setWeight(QFont.Weight.DemiBold)
        self._dst_label.setFont(f_dst)
        if dst_text:
            self._dst_label.setText(dst_text)
            dst_ss = f"color: {c['textPrimary']};"
        else:
            self._dst_label.setText(
                self.tr("Ready when you are — press Capture once or Start translating.")
                if self._ctrl.regionValid
                else self.tr("Pick the dialogue region on your screen, then capture a line.")
            )
            dst_ss = f"color: {c['textMuted']};"
        if self._dst_label.styleSheet() != dst_ss:
            self._dst_label.setStyleSheet(dst_ss)

        prov = str(getattr(self._ctrl, "lastProvider", "") or "")
        self._provider_lbl.setText(prov if prov else "")

        # Right rail
        if self._ctrl.regionValid:
            src_kind = str(self._ctrl.portalSourceTitle or self._ctrl.portalSourceType or "screen")
            self._region_meta.setText(f"{src_kind} · {self._ctrl.regionText}")
        else:
            self._region_meta.setText(self.tr("No capture region selected"))

        translators = vals.get("translators") or []
        self._chain_lbl.setText(" → ".join(str(t) for t in translators) if translators else self.tr("None"))

        stats = getattr(self._ctrl, "stats", None) or {}
        if isinstance(stats, dict):
            p50 = stats.get("total_p50") or 0
            p95 = stats.get("total_p95") or 0
            self._lat_lbl.setText(f"{int(p50)} ms" if p50 else "—")
            self._stats_meta.setText(f"p95: {int(p95)} ms · lines: {int(stats.get('count') or 0)}")
            self._sparkline.set_values(stats.get("sparkline") or [])
        else:
            lat = int(getattr(self._ctrl, "lastLatencyMs", 0) or 0)
            self._lat_lbl.setText(f"{lat} ms" if lat else "—")
            self._stats_meta.setText("")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rail.setVisible(self.width() >= 920)
