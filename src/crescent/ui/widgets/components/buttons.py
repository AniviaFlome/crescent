"""Styled button primitives: AppButton, IconButton, ResetButton."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QPushButton, QToolButton

from ...icons import tinted_icon


def repolish(widget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


class AppButton(QPushButton):
    """Consistent QSS-styled button supporting primary/secondary/danger/ghost variants."""

    def __init__(
        self,
        text: str = "",
        *,
        icon_name: str = "",
        variant: str = "secondary",
        compact: bool = False,
        colors=None,
        parent=None,
    ):
        super().__init__(text, parent)
        self._colors = colors
        self._icon_name = icon_name
        self._variant = variant
        self.setProperty("variant", variant)
        self.setProperty("compact", compact)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if text:
            self.setAccessibleName(text)
        if colors is not None:
            colors.changed.connect(self._refresh_icon)
        self._refresh_icon()

    def set_variant(self, variant: str) -> None:
        if self._variant == variant:
            return
        self._variant = variant
        self.setProperty("variant", variant)
        repolish(self)
        self._refresh_icon()

    def set_icon_name(self, name: str) -> None:
        self._icon_name = name
        self._refresh_icon()

    def _refresh_icon(self) -> None:
        if not self._icon_name:
            return
        if self._colors is not None:
            c = self._colors.colors
            if self._variant == "primary":
                fg = c["onAccent"]
            elif self._variant == "danger":
                fg = c["onDanger"]
            elif self._variant == "ghost":
                fg = c["textSecondary"]
            else:
                fg = c["textPrimary"]
            dis = c["textMuted"]
        else:
            fg = "#e8e8ea"
            dis = "#75757e"
        px = 14 if self.property("compact") else 15
        self.setIcon(tinted_icon(self._icon_name, fg, px, disabled_color=dis))
        self.setIconSize(QSize(px, px))

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.animateClick()
            event.accept()
            return
        super().keyPressEvent(event)


class IconButton(QToolButton):
    """Compact square SVG icon button with accessible name and tooltip."""

    def __init__(
        self,
        icon_name: str,
        *,
        tooltip: str = "",
        size: int = 28,
        icon_size: int = 15,
        checkable: bool = False,
        colors=None,
        color_key: str = "textSecondary",
        parent=None,
    ):
        super().__init__(parent)
        self._colors = colors
        self._icon_name = icon_name
        self._icon_px = icon_size
        self._color_key = color_key
        self.setFixedSize(size, size)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if tooltip:
            self.setToolTip(tooltip)
            self.setAccessibleName(tooltip)
        if colors is not None:
            colors.changed.connect(self._refresh_icon)
        self._refresh_icon()

    def set_icon_name(self, name: str) -> None:
        if self._icon_name != name:
            self._icon_name = name
            self._refresh_icon()

    def set_tooltip_text(self, text: str) -> None:
        self.setToolTip(text)
        self.setAccessibleName(text)

    def _refresh_icon(self) -> None:
        if self._colors is not None:
            c = self._colors.colors
            fg = c.get(self._color_key, c["textSecondary"])
            hover = c["textPrimary"]
            active = c["accent"]
            dis = c["textMuted"]
        else:
            fg, hover, active, dis = "#a8a8b0", "#e8e8ea", "#e9a13b", "#62626a"
        self.setIcon(
            tinted_icon(
                self._icon_name,
                fg,
                self._icon_px,
                hover_color=hover,
                active_color=active,
                disabled_color=dis,
            )
        )

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.animateClick()
            event.accept()
            return
        super().keyPressEvent(event)


class ResetButton(IconButton):
    """Subtle per-setting reset-to-default icon button."""

    def __init__(self, *, tooltip: str = "Reset to default", colors=None, parent=None):
        super().__init__(
            "refresh-cw",
            tooltip=tooltip,
            size=24,
            icon_size=12,
            colors=colors,
            color_key="textMuted",
            parent=parent,
        )
