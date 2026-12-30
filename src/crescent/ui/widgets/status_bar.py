"""Bottom status bar displaying active profile, source, stage, and latency."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .components.controls import StatusDot


class StatusBar(QWidget):
    """Compact 26px operator status strip at the bottom of ControlWindow."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("statusBar")
        self.setProperty("role", "statusBar")
        from PySide6.QtCore import Qt

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(int(controller.colors.metrics.get("statusBarHeight", 26)))

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 0, 14, 0)
        row.setSpacing(10)

        self._dot = StatusDot("idle", size=6, colors=controller.colors)
        row.addWidget(self._dot)

        self._status_lbl = QLabel("")
        self._status_lbl.setProperty("role", "muted")
        row.addWidget(self._status_lbl)

        row.addStretch(1)

        self._mode_lbl = QLabel("")
        self._mode_lbl.setProperty("role", "mono")
        row.addWidget(self._mode_lbl)

        self._region_lbl = QLabel("")
        self._region_lbl.setProperty("role", "mono")
        row.addWidget(self._region_lbl)

        self._latency_lbl = QLabel("")
        self._latency_lbl.setProperty("role", "mono")
        row.addWidget(self._latency_lbl)

        self._ctrl.stateChanged.connect(self.refresh)
        self._ctrl.colors.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        running = bool(self._ctrl.running)
        busy = bool(self._ctrl.busy)
        stage = str(self._ctrl.stage or "idle")
        self._dot.set_state("ok" if running else ("active" if busy else "idle"))
        profile = str(self._ctrl.activeProfile or "default")
        self._status_lbl.setText(f"{profile} · {stage if busy else ('running' if running else 'paused')}")
        self._mode_lbl.setText(str(self._ctrl.inputMode or "ocr").upper())
        if self._ctrl.regionValid:
            self._region_lbl.setText(str(self._ctrl.regionText or ""))
        else:
            self._region_lbl.setText(self.tr("No region"))
        lat = int(getattr(self._ctrl, "lastLatencyMs", 0) or 0)
        self._latency_lbl.setText(f"{lat} ms" if lat else "—")
