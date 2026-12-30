"""Interactive Qt Widgets controls: ToggleSwitch, HotkeyEdit, SecretLineEdit, chips, dots."""
from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from ...icons import tinted_icon
from .buttons import IconButton, repolish


class ToggleSwitch(QWidget):
    """Accessible pill toggle switch honoring Colors.reducedMotion."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, *, colors=None, parent=None):
        super().__init__(parent)
        self._colors = colors
        self._checked = bool(checked)
        self._pos = 1.0 if self._checked else 0.0
        self._anim = QPropertyAnimation(self, b"thumbPos", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setFixedSize(36, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if colors is not None:
            colors.changed.connect(self.update)

    def _get_pos(self) -> float:
        return self._pos

    def _set_pos(self, val: float) -> None:
        self._pos = float(val)
        self.update()

    thumbPos = Property(float, _get_pos, _set_pos)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, *, emit: bool = False) -> None:
        checked = bool(checked)
        if self._checked == checked:
            return
        self._checked = checked
        dur = 0 if (self._colors is not None and self._colors.reducedMotion) else 120
        self._anim.stop()
        if dur == 0:
            self._pos = 1.0 if checked else 0.0
            self.update()
        else:
            self._anim.setDuration(dur)
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(1.0 if checked else 0.0)
            self._anim.start()
        if emit:
            self.toggled.emit(self._checked)

    def toggle(self) -> None:
        self.setChecked(not self._checked, emit=True)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.toggle()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.isEnabled():
            self.toggle()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._colors is not None:
            c = self._colors.colors
            on_col = QColor(c["accent"])
            off_col = QColor(c["surface2"])
            border_col = QColor(c["accent"] if self.hasFocus() else c["borderStrong"])
            thumb_col = QColor(c["onAccent"] if self._checked else c["textSecondary"])
        else:
            on_col = QColor("#e9a13b")
            off_col = QColor("#26262c")
            border_col = QColor("#e9a13b" if self.hasFocus() else "#1e1e23")
            thumb_col = QColor("#080809" if self._checked else "#a8a8b0")

        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        bg = on_col if self._checked else off_col
        if not self.isEnabled():
            bg.setAlpha(120)
            thumb_col.setAlpha(140)
        painter.setBrush(bg)
        painter.setPen(QPen(border_col, 2.0 if self.hasFocus() else 1.0))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)

        d = self.height() - 6
        x = 3.0 + (self.width() - d - 6.0) * self._pos
        painter.setBrush(thumb_col)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(x, 3.0, d, d))
        painter.end()


class HotkeyEdit(QWidget):
    """Interactive shortcut capture button matching HotkeyField.qml behavior."""

    shortcutChanged = Signal(str)
    capturingChanged = Signal(bool)

    def __init__(self, shortcut: str = "", *, colors=None, parent=None):
        super().__init__(parent)
        self._colors = colors
        self._shortcut = shortcut
        self._capturing = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._btn = QPushButton(self._label_text())
        self._btn.setMinimumWidth(140)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._btn.setAccessibleName(self.tr("Shortcut key"))
        self._btn.clicked.connect(self.toggle_capture)
        layout.addWidget(self._btn, 1)

        self._clear_btn = IconButton("x", tooltip=self.tr("Clear shortcut"), size=26, icon_size=13, colors=colors)
        self._clear_btn.clicked.connect(lambda: self.set_shortcut("", emit=True))
        layout.addWidget(self._clear_btn)

    def _label_text(self) -> str:
        if self._capturing:
            return self.tr("Press keys… (Esc cancels)")
        return self._shortcut or self.tr("Unbound")

    def shortcut(self) -> str:
        return self._shortcut

    def set_shortcut(self, value: str, *, emit: bool = False) -> None:
        self._shortcut = str(value or "").strip()
        self._set_capturing(False)
        self._btn.setText(self._label_text())
        if emit:
            self.shortcutChanged.emit(self._shortcut)

    def _set_capturing(self, active: bool) -> None:
        if self._capturing == active:
            return
        self._capturing = active
        self._btn.setText(self._label_text())
        self._btn.setProperty("variant", "primary" if active else "secondary")
        repolish(self._btn)
        self.capturingChanged.emit(active)
        if active:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def toggle_capture(self) -> None:
        self._set_capturing(not self._capturing)

    def keyPressEvent(self, event) -> None:
        if not self._capturing:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._set_capturing(False)
            event.accept()
            return
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            event.accept()
            return
        mods = event.modifiers()
        combo = key | mods.value
        seq = QKeySequence(combo).toString(QKeySequence.SequenceFormat.PortableText)
        if seq:
            self.set_shortcut(seq, emit=True)
        else:
            self._set_capturing(False)
        event.accept()

    def focusOutEvent(self, event) -> None:
        if self._capturing:
            self._set_capturing(False)
        super().focusOutEvent(event)


class SecretLineEdit(QWidget):
    """Password/API-key field with a show/hide eye toggle."""

    textChanged = Signal(str)
    editingFinished = Signal()

    def __init__(self, text: str = "", *, placeholder: str = "", colors=None, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._edit = QLineEdit(text)
        self._edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._edit.setPlaceholderText(placeholder)
        self._edit.textChanged.connect(self.textChanged.emit)
        self._edit.editingFinished.connect(self.editingFinished.emit)
        layout.addWidget(self._edit, 1)

        self._toggle = IconButton("eye", tooltip=self.tr("Show or hide secret"), size=28, icon_size=14, checkable=True, colors=colors)
        self._toggle.toggled.connect(self._on_toggle)
        layout.addWidget(self._toggle)

    def _on_toggle(self, shown: bool) -> None:
        self._edit.setEchoMode(QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password)
        self._toggle.set_icon_name("eye-off" if shown else "eye")

    def text(self) -> str:
        return self._edit.text()

    def setText(self, text: str) -> None:
        self._edit.setText(text)

    def lineEdit(self) -> QLineEdit:
        return self._edit


class ColorSwatchButton(QPushButton):
    """Hex color swatch button opening a QColorDialog."""

    colorChanged = Signal(str)

    def __init__(self, color: str = "", *, parent=None):
        super().__init__(parent)
        self._color = str(color or "")
        self.setFixedSize(28, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.clicked.connect(self._pick)
        self._apply_style()

    def color(self) -> str:
        return self._color

    def set_color(self, color: str) -> None:
        self._color = str(color or "")
        self._apply_style()

    def _apply_style(self) -> None:
        bg = self._color if self._color else "#1e1e23"
        self.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; border: 1px solid #585b70; border-radius: 4px; }}"
        )
        self.setToolTip(self._color or self.tr("Theme default"))

    def _pick(self) -> None:
        initial = QColor(self._color) if self._color else QColor("#e9a13b")
        chosen = QColorDialog.getColor(initial, self, self.tr("Choose color"))
        if chosen.isValid():
            self._color = chosen.name()
            self._apply_style()
            self.colorChanged.emit(self._color)


class ChipLabel(QLabel):
    """Compact semantic pill/chip label."""

    def __init__(self, text: str = "", *, tone: str = "neutral", mono: bool = False, parent=None):
        super().__init__(text, parent)
        self.setProperty("role", "chip")
        self.setProperty("tone", tone)
        if mono:
            self.setStyleSheet("font-family: 'JetBrains Mono', monospace;")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_tone(self, tone: str) -> None:
        self.setProperty("tone", tone)
        repolish(self)


class Badge(ChipLabel):
    """Semantic alias for ChipLabel."""


class StatusDot(QWidget):
    """6-8px colored status dot (idle | active | ok | warning | danger)."""

    def __init__(self, state: str = "idle", *, size: int = 8, colors=None, parent=None):
        super().__init__(parent)
        self._state = state
        self._colors = colors
        self.setFixedSize(size + 2, size + 2)
        if colors is not None:
            colors.changed.connect(self.update)

    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        if self._state != state:
            self._state = state
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._colors is not None:
            c = self._colors.colors
            mapping = {
                "ok": c["success"],
                "active": c["accent"],
                "warning": c["warning"],
                "danger": c["danger"],
                "idle": c["overlay1"],
            }
            color = QColor(mapping.get(self._state, c["overlay1"]))
        else:
            color = QColor("#7fc98c" if self._state == "ok" else "#e9a13b" if self._state == "active" else "#75757e")
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        r = min(self.width(), self.height()) - 2
        painter.drawEllipse(QRectF(1, 1, r, r))
        painter.end()


class LanguageChipButton(QPushButton):
    """Interactive header chip (e.g. 'JA -> EN') opening a compact language picker popup."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("languageChip")
        self.setProperty("variant", "ghost")
        self.setProperty("compact", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(self.tr("Languages"))
        self.setAccessibleDescription(self.tr("Change source and target languages"))
        self.clicked.connect(self._open_menu)
        self._ctrl.profileEditor.valuesChanged.connect(self.refresh)
        self._ctrl.stateChanged.connect(self.refresh)
        self._ctrl.colors.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        eff = self._ctrl.profileEditor.effectiveValues or {}
        src = str(eff.get("src_lang") or "")
        dst = str(eff.get("dst_lang") or "")
        if not src and not dst:
            self.setText(self.tr("SET LANGUAGES"))
        else:
            s_lbl = src.upper() if src else self.tr("NOT SET")
            d_lbl = dst.upper() if dst else self.tr("NOT SET")
            self.setText(f"{s_lbl} → {d_lbl}")
        c = self._ctrl.colors.colors
        self.setIcon(tinted_icon("languages", c["accent"], 14))
        self.setIconSize(QSize(14, 14))

    def _open_menu(self) -> None:
        menu = QMenu(self)
        panel = QFrame()
        panel.setMinimumWidth(250)
        v = QVBoxLayout(panel)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)

        title = QLabel(self.tr("Languages"))
        title.setProperty("role", "cardTitle")
        v.addWidget(title)

        eff = self._ctrl.profileEditor.effectiveValues or {}
        cur_src = str(eff.get("src_lang") or "")
        cur_dst = str(eff.get("dst_lang") or "")

        v.addWidget(QLabel(self.tr("Source")))
        src_combo = QComboBox()
        src_items = [self.tr("Not set"), self.tr("Auto")] + list(self._ctrl.languages)
        if cur_src and cur_src.lower() != "auto" and cur_src not in src_items:
            src_items.append(cur_src)
        src_combo.addItems(src_items)
        if not cur_src:
            src_combo.setCurrentIndex(0)
        elif cur_src.lower() == "auto":
            src_combo.setCurrentIndex(1)
        else:
            src_combo.setCurrentText(cur_src)
        src_combo.activated.connect(
            lambda idx: self._ctrl.setActiveLanguage(
                "src_lang", "" if idx == 0 else ("auto" if idx == 1 else src_combo.itemText(idx))
            )
        )
        v.addWidget(src_combo)

        v.addWidget(QLabel(self.tr("Target")))
        dst_combo = QComboBox()
        dst_items = [self.tr("Not set")] + list(self._ctrl.languages)
        if cur_dst and cur_dst not in dst_items:
            dst_items.append(cur_dst)
        dst_combo.addItems(dst_items)
        dst_combo.setCurrentIndex(0 if not cur_dst else dst_items.index(cur_dst))
        dst_combo.activated.connect(
            lambda idx: self._ctrl.setActiveLanguage(
                "dst_lang", "" if idx == 0 else dst_combo.itemText(idx)
            )
        )
        v.addWidget(dst_combo)

        note = QLabel(self.tr("Applies to ") + str(self._ctrl.activeProfile))
        note.setProperty("role", "muted")
        v.addWidget(note)

        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        menu.exec(self.mapToGlobal(self.rect().bottomLeft()))
