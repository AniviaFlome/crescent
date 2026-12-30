"""LunaTranslator-style left icon sidebar navigation for the Control Window."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QButtonGroup, QToolButton, QVBoxLayout, QWidget

from ..icons import tinted_icon

_NAV_ITEMS = (
    ("activity", "Console"),
    ("layers", "Profiles"),
    ("history", "History"),
    ("settings", "Settings"),
    ("bug", "Diagnostics"),
)


class NavigationSidebar(QWidget):
    """Left vertical navigation rail matching AppController.currentPage (0..4)."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("navigationSidebar")
        self.setProperty("role", "sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(168)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(4)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[QToolButton] = []

        for idx, (icon_name, label) in enumerate(_NAV_ITEMS):
            btn = QToolButton()
            btn.setObjectName(f"navigationPage{idx}")
            btn.setProperty("role", "navItem")
            btn.setText(f"  {self.tr(label)}")
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.setMinimumHeight(34)
            btn.setMaximumWidth(200)
            btn.setSizePolicy(btn.sizePolicy().horizontalPolicy().Expanding, btn.sizePolicy().verticalPolicy().Fixed)
            btn.setAccessibleName(self.tr(label))
            btn.clicked.connect(lambda _checked=False, page=idx: self._ctrl.setCurrentPage(page))
            self._group.addButton(btn, idx)
            self._buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch(1)

        self._ctrl.stateChanged.connect(self.refresh)
        self._ctrl.profileEditor.dirtyChanged.connect(self.refresh)
        self._ctrl.settings.dirtyChanged.connect(self.refresh)
        self._ctrl.colors.changed.connect(self.refresh)
        self.refresh()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        cur = int(self._ctrl.currentPage)
        n = len(self._buttons)
        if key == Qt.Key.Key_Up:
            nxt = (cur - 1) % n
            self._ctrl.setCurrentPage(nxt)
            self._buttons[nxt].setFocus(Qt.FocusReason.TabFocusReason)
            event.accept()
            return
        if key == Qt.Key.Key_Down:
            nxt = (cur + 1) % n
            self._ctrl.setCurrentPage(nxt)
            self._buttons[nxt].setFocus(Qt.FocusReason.TabFocusReason)
            event.accept()
            return
        if key == Qt.Key.Key_Home:
            self._ctrl.setCurrentPage(0)
            self._buttons[0].setFocus(Qt.FocusReason.TabFocusReason)
            event.accept()
            return
        if key == Qt.Key.Key_End:
            self._ctrl.setCurrentPage(n - 1)
            self._buttons[n - 1].setFocus(Qt.FocusReason.TabFocusReason)
            event.accept()
            return
        super().keyPressEvent(event)

    def refresh(self) -> None:
        c = self._ctrl.colors.colors
        cur = int(self._ctrl.currentPage)
        prof_dirty = bool(self._ctrl.profileEditor.dirty)
        set_dirty = bool(self._ctrl.settings.dirty)
        for idx, ((icon_name, label), btn) in enumerate(zip(_NAV_ITEMS, self._buttons, strict=True)):
            selected = idx == cur
            btn.setChecked(selected)
            dirty = (idx == 1 and prof_dirty) or (idx == 3 and set_dirty)
            suffix = " •" if dirty else ""
            btn.setText(f"  {self.tr(label)}{suffix}")
            fg = c["accent"] if selected else c["textSecondary"]
            btn.setIcon(tinted_icon(icon_name, fg, 15, hover_color=c["textPrimary"], active_color=c["accent"]))
            btn.setIconSize(QSize(15, 15))
