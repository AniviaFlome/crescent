"""Diagnostics page: portal/PipeWire/GStreamer health, OCR/provider checks, logs."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..components.buttons import AppButton
from ..components.controls import ChipLabel
from ..components.layout import Card, PageHeader


class DiagnosticsPage(QWidget):
    """System health, portal/GStreamer status, and diagnostic report tools."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("diagnosticsPage")
        self.setAccessibleName(self.tr("Diagnostics"))

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        hdr = PageHeader(
            self.tr("Diagnostics"),
            self.tr("Inspect Wayland portal, GStreamer, OCR engine, and provider health."),
        )
        refresh_btn = AppButton(self.tr("Re-check"), icon_name="refresh-cw", variant="primary", compact=True, colors=controller.colors)
        refresh_btn.clicked.connect(self.refresh)
        hdr.add_action(refresh_btn)
        copy_btn = AppButton(self.tr("Copy report"), icon_name="copy", variant="ghost", compact=True, colors=controller.colors)
        copy_btn.clicked.connect(lambda: self._ctrl.copyText(self._report_view.toPlainText()))
        hdr.add_action(copy_btn)
        root.addWidget(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(12)

        portal_card = Card(self.tr("Wayland Portal & Overlay Stack"))
        row = QHBoxLayout()
        self._portal_chip = ChipLabel(self.tr("Checking…"))
        row.addWidget(self._portal_chip)
        self._portal_detail = QLabel("")
        self._portal_detail.setWordWrap(True)
        self._portal_detail.setProperty("role", "mono")
        row.addWidget(self._portal_detail, 1)
        portal_card.add_layout(row)
        col.addWidget(portal_card)

        report_card = Card(self.tr("System Report"))
        self._report_view = QPlainTextEdit()
        self._report_view.setReadOnly(True)
        self._report_view.setMinimumHeight(260)
        report_card.add_widget(self._report_view)
        col.addWidget(report_card, 1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        self.refresh()

    def refresh(self) -> None:
        lines: list[str] = []
        try:
            from ....capture.portal import diagnose

            info = diagnose()
            ok = bool(
                info.get("gi")
                and info.get("gst_init")
                and info.get("pipewiresrc")
                and not info.get("error")
            )
            self._portal_chip.setText(self.tr("Portal ready") if ok else self.tr("Portal unavailable"))
            self._portal_chip.set_tone("success" if ok else "warning")
            err = str(info.get("error") or "")
            summary = (
                f"gi={info.get('gi')} · gst={info.get('gst_init')} · "
                f"pipewiresrc={info.get('pipewiresrc')}"
            )
            self._portal_detail.setText(err if err else summary)
            lines.append("Portal / GStreamer:")
            for k, v in info.items():
                lines.append(f"  {k}: {v}")
        except Exception as exc:
            self._portal_chip.setText(self.tr("Error"))
            self._portal_chip.set_tone("danger")
            self._portal_detail.setText(str(exc))
            lines.append(f"Portal diagnose error: {exc}")

        lines.append("")
        lines.append(f"Active profile: {self._ctrl.activeProfile}")
        lines.append(f"Input mode: {self._ctrl.inputMode}")
        lines.append(f"Theme: {self._ctrl.colors.flavor} ({self._ctrl.colors.accentName})")
        lines.append(f"Overlay visible: {self._ctrl.overlayVisible}")
        lines.append(f"Region valid: {self._ctrl.regionValid} {self._ctrl.regionText}")
        try:
            from ....translate.llamacpp import find_llama_server, get_default_manager
            llama_bin = find_llama_server(str(getattr(self._ctrl.cfg, "llamacpp_binary", "") or ""))
            llama_state = get_default_manager().status()
            lines.append("")
            lines.append("Local AI (llama.cpp):")
            lines.append(f"  binary: {llama_bin or 'not found'}")
            lines.append(f"  running: {llama_state.get('running')} pid={llama_state.get('pid')} endpoint={llama_state.get('endpoint')}")
            if llama_state.get("error"):
                lines.append(f"  error: {llama_state.get('error')}")
        except Exception as exc:
            lines.append(f"llama.cpp diagnose error: {exc}")
        self._report_view.setPlainText("\n".join(lines))
