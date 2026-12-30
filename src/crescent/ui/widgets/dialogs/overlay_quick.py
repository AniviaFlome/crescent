"""Overlay quick controls dialog for GTK layer-shell font, opacity, and anchor."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

from ..components.buttons import AppButton
from ..components.layout import SettingRow


class OverlayQuickDialog(QDialog):
    """Fast overlay font size, opacity, and anchor adjustment."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("overlayQuickControlsPopup")
        self.setWindowTitle(self.tr("Overlay Quick Controls"))
        self.resize(380, 220)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        self._font_spin = QSpinBox()
        self._font_spin.setRange(8, 64)
        self._font_spin.setSuffix(" pt")
        self._font_spin.valueChanged.connect(lambda v: controller.settings.setValue("overlay_font_pt", int(v)))
        root.addWidget(SettingRow(self.tr("Font size"), self._font_spin))

        self._opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._opacity_slider.setRange(0, 100)
        self._opacity_slider.setFixedWidth(160)
        self._opacity_slider.valueChanged.connect(lambda v: controller.settings.setValue("overlay_plate_opacity", v / 100.0))
        root.addWidget(SettingRow(self.tr("Plate opacity"), self._opacity_slider))

        self._anchor_combo = QComboBox()
        for val, lbl in (("above", "Above"), ("below", "Below"), ("top", "Top"), ("bottom", "Bottom"), ("manual", "Manual"), ("inplace", "In-place")):
            self._anchor_combo.addItem(self.tr(lbl), val)
        self._anchor_combo.activated.connect(lambda i: controller.settings.setValue("overlay_anchor", self._anchor_combo.itemData(i)))
        root.addWidget(SettingRow(self.tr("Anchor"), self._anchor_combo))

        root.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        close_btn = AppButton(self.tr("Close"), variant="primary", compact=True, colors=controller.colors)
        close_btn.clicked.connect(self._close_panel)
        row.addWidget(close_btn)
        root.addLayout(row)

        self.refresh()

    def refresh(self) -> None:
        vals = self._ctrl.settings.values or {}
        self._font_spin.blockSignals(True)
        self._font_spin.setValue(int(vals.get("overlay_font_pt", 14)))
        self._font_spin.blockSignals(False)
        self._opacity_slider.blockSignals(True)
        self._opacity_slider.setValue(round(float(vals.get("overlay_plate_opacity", 0.72)) * 100))
        self._opacity_slider.blockSignals(False)
        idx = self._anchor_combo.findData(str(vals.get("overlay_anchor", "above")))
        if idx >= 0:
            self._anchor_combo.setCurrentIndex(idx)

    def _close_panel(self) -> None:
        fn = getattr(self._ctrl, "closeOverlayQuickControls", None)
        if callable(fn):
            fn()
        self.hide()

    def closeEvent(self, event) -> None:
        fn = getattr(self._ctrl, "closeOverlayQuickControls", None)
        if callable(fn):
            fn()
        super().closeEvent(event)
