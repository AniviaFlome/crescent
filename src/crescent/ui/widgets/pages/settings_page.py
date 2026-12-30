"""Settings page with LunaTranslator-style inner category rail, search, and Save/Discard bar."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...icons import tinted_icon
from ..components.buttons import AppButton
from ..components.layout import PageHeader

_CATEGORIES = (
    ("sliders-horizontal", "General"),
    ("monitor", "Capture"),
    ("scan", "OCR"),
    ("languages", "Translation"),
    ("captions", "Overlay"),
    ("keyboard", "Hotkeys"),
    ("terminal", "Advanced"),
    ("info", "About"),
)


class SettingsPage(QWidget):
    """Structured settings view with live search and draft Save/Discard footer."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("settingsPage")
        self.setAccessibleName(self.tr("Settings"))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header
        hdr_wrap = QWidget()
        hdr_l = QVBoxLayout(hdr_wrap)
        hdr_l.setContentsMargins(16, 16, 16, 12)
        hdr = PageHeader(
            self.tr("Settings"),
            self.tr("Configure floating reader, capture, OCR, translation, overlay, and hotkeys."),
        )
        reset_btn = AppButton(
            self.tr("Reset defaults"),
            icon_name="refresh-cw",
            variant="ghost",
            compact=True,
            colors=controller.colors,
        )
        reset_btn.setObjectName("settingsHeaderResetButton")
        reset_btn.clicked.connect(self._ctrl.settings.resetAll)
        hdr.add_action(reset_btn)
        hdr_l.addWidget(hdr)
        root.addWidget(hdr_wrap)

        # Body: inner rail + stack
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        rail = QWidget()
        rail.setProperty("role", "settingsRail")
        rail.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rail.setFixedWidth(188)
        rail_l = QVBoxLayout(rail)
        rail_l.setContentsMargins(10, 8, 10, 10)
        rail_l.setSpacing(4)

        self._search = QLineEdit()
        self._search.setObjectName("settingsSearchField")
        self._search.setPlaceholderText(self.tr("Search settings…"))
        self._search.textChanged.connect(self._apply_filter)
        rail_l.addWidget(self._search)
        rail_l.addSpacing(4)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._cat_buttons: list[QToolButton] = []
        for idx, (icon_name, label) in enumerate(_CATEGORIES):
            btn = QToolButton()
            btn.setObjectName(f"settingsCategory{idx}")
            btn.setProperty("role", "navItem")
            btn.setText(f"  {self.tr(label)}")
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.setMinimumHeight(32)
            btn.setSizePolicy(btn.sizePolicy().horizontalPolicy().Expanding, btn.sizePolicy().verticalPolicy().Fixed)
            btn.clicked.connect(lambda _c=False, i=idx: self._ctrl.setSettingsPage(i))
            self._group.addButton(btn, idx)
            self._cat_buttons.append(btn)
            rail_l.addWidget(btn)
        rail_l.addStretch(1)
        body.addWidget(rail)

        self._stack = QStackedWidget()
        self._views: list[QWidget] = []
        from ..settings import (
            AboutSettingsView,
            AdvancedSettingsView,
            CaptureSettingsView,
            GeneralSettingsView,
            HotkeySettingsView,
            OcrSettingsView,
            OverlaySettingsView,
            TranslationSettingsView,
        )

        for cls in (
            GeneralSettingsView,
            CaptureSettingsView,
            OcrSettingsView,
            TranslationSettingsView,
            OverlaySettingsView,
            HotkeySettingsView,
            AdvancedSettingsView,
            AboutSettingsView,
        ):
            view = cls(controller)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(view)
            self._views.append(view)
            self._stack.addWidget(scroll)
        body.addWidget(self._stack, 1)

        root.addLayout(body, 1)

        # Save / Discard footer
        footer = QWidget()
        footer.setProperty("role", "footerBar")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 8, 16, 8)
        fl.setSpacing(8)
        self._dirty_lbl = QLabel("")
        self._dirty_lbl.setProperty("role", "warning")
        fl.addWidget(self._dirty_lbl)
        fl.addStretch(1)
        self._discard_btn = AppButton(self.tr("Discard"), variant="ghost", compact=True, colors=controller.colors)
        self._discard_btn.setObjectName("settingsDiscardButton")
        self._discard_btn.clicked.connect(self._ctrl.settings.revert)
        fl.addWidget(self._discard_btn)
        self._save_btn = AppButton(self.tr("Save settings"), variant="primary", compact=True, colors=controller.colors)
        self._save_btn.setObjectName("settingsSaveButton")
        self._save_btn.clicked.connect(self._save)
        fl.addWidget(self._save_btn)
        root.addWidget(footer)

        # Ctrl+F focuses search
        find_sc = QShortcut(QKeySequence.StandardKey.Find, self)
        find_sc.activated.connect(self._focus_search)

        self._ctrl.stateChanged.connect(self.refresh)
        self._ctrl.settings.dirtyChanged.connect(self.refresh)
        self._ctrl.colors.changed.connect(self.refresh)
        self.refresh()

    def _focus_search(self) -> None:
        self._search.setFocus()
        self._search.selectAll()

    def _save(self) -> None:
        self._ctrl.settings.save()
        self._ctrl.toastRequested.emit(self.tr("Settings saved"))

    def _apply_filter(self, query: str) -> None:
        q = (query or "").strip().lower()
        for idx, (_icon, label) in enumerate(_CATEGORIES):
            btn = self._cat_buttons[idx]
            view = self._views[idx]
            if not q:
                btn.setVisible(True)
                continue
            matched = q in label.lower() or (hasattr(view, "matches_filter") and view.matches_filter(q))
            btn.setVisible(bool(matched))

    def refresh(self) -> None:
        c = self._ctrl.colors.colors
        cur = max(0, min(len(_CATEGORIES) - 1, int(getattr(self._ctrl, "settingsPage", 0))))
        self._stack.setCurrentIndex(cur)
        for idx, ((icon_name, _label), btn) in enumerate(zip(_CATEGORIES, self._cat_buttons, strict=True)):
            sel = idx == cur
            btn.setChecked(sel)
            fg = c["accent"] if sel else c["textSecondary"]
            btn.setIcon(tinted_icon(icon_name, fg, 14, hover_color=c["textPrimary"], active_color=c["accent"]))
            btn.setIconSize(QSize(14, 14))

        dirty = bool(self._ctrl.settings.dirty)
        self._dirty_lbl.setText(self.tr("Unsaved changes") if dirty else "")
        self._save_btn.setEnabled(dirty)
        self._discard_btn.setEnabled(dirty)
