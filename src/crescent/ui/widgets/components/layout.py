"""Layout helper widgets: Card, PageHeader, SectionLabel, SettingRow, Banner, EmptyState."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .buttons import ResetButton


class Divider(QFrame):
    """Hairline horizontal or vertical separator."""

    def __init__(self, orientation: str = "h", parent=None):
        super().__init__(parent)
        self.setProperty("divider", orientation)
        if orientation == "h":
            self.setFixedHeight(1)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            self.setFixedWidth(1)
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)


class Card(QFrame):
    """Bordered surface container with optional title and subtitle."""

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        *,
        surface: str = "",
        padding: int = 14,
        spacing: int = 10,
        parent=None,
    ):
        super().__init__(parent)
        self.setProperty("card", True)
        if surface:
            self.setProperty("surface", surface)
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(padding, padding, padding, padding)
        self._root_layout.setSpacing(spacing)

        if title or subtitle:
            hdr = QVBoxLayout()
            hdr.setSpacing(2)
            if title:
                t = QLabel(title)
                t.setProperty("role", "cardTitle")
                hdr.addWidget(t)
            if subtitle:
                s = QLabel(subtitle)
                s.setProperty("role", "muted")
                s.setWordWrap(True)
                hdr.addWidget(s)
            self._root_layout.addLayout(hdr)

    def body_layout(self) -> QVBoxLayout:
        return self._root_layout

    def add_widget(self, widget: QWidget, stretch: int = 0) -> None:
        self._root_layout.addWidget(widget, stretch)

    def add_layout(self, layout, stretch: int = 0) -> None:
        self._root_layout.addLayout(layout, stretch)


class SectionLabel(QLabel):
    """Small uppercase/semibold section heading inside panels."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setProperty("role", "sectionLabel")


class PageHeader(QWidget):
    """Consistent page title + subtitle + trailing action row."""

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setProperty("role", "pageTitle")
        text_col.addWidget(self.title_label)
        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setProperty("role", "muted")
            text_col.addWidget(self.subtitle_label)
        else:
            self.subtitle_label = None
        row.addLayout(text_col, 1)

        self._actions = QHBoxLayout()
        self._actions.setSpacing(8)
        row.addLayout(self._actions)

    def add_action(self, widget: QWidget) -> None:
        self._actions.addWidget(widget)


class SettingRow(QWidget):
    """Label + optional description + right-aligned control + optional reset button."""

    def __init__(
        self,
        label: str,
        control: QWidget,
        *,
        description: str = "",
        reset_key: str = "",
        keywords: str = "",
        on_reset=None,
        colors=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setting_label = label
        self.setting_description = description
        self.reset_key = reset_key
        self.keywords = keywords

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(2)
        lbl = QLabel(label)
        left.addWidget(lbl)
        if description:
            desc = QLabel(description)
            desc.setProperty("role", "muted")
            desc.setWordWrap(True)
            left.addWidget(desc)
        row.addLayout(left, 1)

        row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)

        self.reset_btn = None
        if on_reset is not None:
            self.reset_btn = ResetButton(colors=colors)
            self.reset_btn.clicked.connect(on_reset)
            row.addWidget(self.reset_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    def matches(self, query: str) -> bool:
        q = (query or "").strip().lower()
        if not q:
            return True
        hay = f"{self.setting_label} {self.setting_description} {self.reset_key} {self.keywords}".lower()
        return q in hay


class Banner(QFrame):
    """Inline semantic alert banner (info | warning | danger | success)."""

    def __init__(self, text: str = "", *, tone: str = "info", parent=None):
        super().__init__(parent)
        self.setProperty("role", "banner")
        self.setProperty("tone", tone)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(12, 8, 12, 8)
        self._layout.setSpacing(10)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self._layout.addWidget(self.label, 1)

    def add_action(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)


class EmptyState(QWidget):
    """Centered helpful empty-state message with optional primary action."""

    def __init__(self, title: str, description: str = "", *, action: QWidget | None = None, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.setSpacing(6)
        t = QLabel(title)
        t.setProperty("role", "cardTitle")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(t)
        if description:
            d = QLabel(description)
            d.setProperty("role", "muted")
            d.setWordWrap(True)
            d.setMaximumWidth(360)
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(d)
        if action is not None:
            v.addWidget(action, 0, Qt.AlignmentFlag.AlignCenter)
