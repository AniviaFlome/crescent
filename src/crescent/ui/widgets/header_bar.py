"""Top utility strip for the expanded Control Window."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ..icons import render_svg_pixmap, tinted_icon
from .components.buttons import AppButton
from .components.controls import LanguageChipButton
from .components.layout import Divider


class HeaderBar(QWidget):
    """Crescent wordmark, profile selector, language chip, and compact reader toggle."""

    compactRequested = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("headerBar")
        self.setProperty("role", "headerBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(int(controller.colors.metrics.get("appHeaderHeight", 42)))

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 14, 0)
        row.setSpacing(0)

        brand = QWidget()
        brand.setFixedWidth(167)
        brand_row = QHBoxLayout(brand)
        brand_row.setContentsMargins(14, 0, 10, 0)
        brand_row.setSpacing(10)

        self._mark = QLabel()
        self._mark.setFixedSize(18, 18)
        brand_row.addWidget(self._mark)

        wordmark = QLabel(self.tr("CRESCENT"))
        wordmark.setProperty("role", "wordmark")
        brand_row.addWidget(wordmark)
        brand_row.addStretch(1)
        row.addWidget(brand)

        div = Divider("v")
        div.setFixedHeight(self.height())
        row.addWidget(div)

        row.addSpacing(14)

        self._profile_combo = QComboBox()
        self._profile_combo.setObjectName("liveProfileSelector")
        self._profile_combo.setMinimumWidth(150)
        self._profile_combo.setMaximumWidth(200)
        self._profile_combo.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._profile_combo.setAccessibleName(self.tr("Active profile"))
        self._profile_combo.activated.connect(self._on_profile_selected)
        row.addWidget(self._profile_combo)

        row.addSpacing(10)

        self._lang_chip = LanguageChipButton(controller)
        row.addWidget(self._lang_chip)

        row.addStretch(1)

        self._compact_btn = AppButton(
            self.tr("Floating reader"),
            icon_name="layers",
            variant="secondary",
            compact=True,
            colors=controller.colors,
        )
        self._compact_btn.setObjectName("compactReaderButton")
        self._compact_btn.setToolTip(self.tr("Switch back to the floating reader (Ctrl+Shift+M)"))
        self._compact_btn.clicked.connect(self.compactRequested.emit)
        row.addWidget(self._compact_btn)

        self._ctrl.stateChanged.connect(self.refresh)
        self._ctrl.profiles.changed.connect(self.refresh)
        self._ctrl.colors.changed.connect(self.refresh)
        self.refresh()

    def _on_profile_selected(self, idx: int) -> None:
        name = self._profile_combo.itemText(idx)
        if name:
            self._ctrl.switchProfile(name)

    def refresh(self) -> None:
        c = self._ctrl.colors.colors
        self._mark.setPixmap(render_svg_pixmap("crescent-mark", 18, c["accent"]))

        names = list(self._ctrl.profiles.names or [])
        self._profile_combo.blockSignals(True)
        if [self._profile_combo.itemText(i) for i in range(self._profile_combo.count())] != names:
            self._profile_combo.clear()
            self._profile_combo.addItems(names)
        active = str(self._ctrl.activeProfile or "")
        idx = self._profile_combo.findText(active)
        if idx >= 0:
            self._profile_combo.setCurrentIndex(idx)
        self._profile_combo.blockSignals(False)

        self._compact_btn.setIcon(tinted_icon("layers", c["textSecondary"], 14))
        self._compact_btn.setIconSize(QSize(14, 14))
