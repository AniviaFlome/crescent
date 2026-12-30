"""LunaTranslator-style quick Hook Threads popout dialog."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from ..components.buttons import AppButton
from ..components.controls import ChipLabel


class HookThreadDialog(QDialog):
    """Compact floating popout to attach processes, pick dialogue threads, and add H-codes."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("hookThreadDialog")
        self.setWindowTitle(self.tr("Hook Threads"))
        self.resize(480, 420)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        top = QHBoxLayout()
        self._status = ChipLabel(self.tr("Detached"))
        top.addWidget(self._status)
        self._proc_lbl = QLabel("")
        self._proc_lbl.setProperty("role", "mono")
        top.addWidget(self._proc_lbl, 1)
        attach_btn = AppButton(self.tr("Attach…"), icon_name="terminal", variant="primary", compact=True, colors=controller.colors)
        attach_btn.clicked.connect(self._attach_prompt)
        top.addWidget(attach_btn)
        detach_btn = AppButton(self.tr("Detach"), variant="ghost", compact=True, colors=controller.colors)
        detach_btn.clicked.connect(lambda: getattr(self._ctrl, "detachHook", lambda: None)())
        top.addWidget(detach_btn)
        root.addLayout(top)

        hint = QLabel(self.tr("Select the text thread that outputs clean game dialogue:"))
        hint.setProperty("role", "muted")
        root.addWidget(hint)

        self._threads = QListWidget()
        self._threads.itemClicked.connect(self._select_thread)
        root.addWidget(self._threads, 1)

        hc = QHBoxLayout()
        self._hcode = QLineEdit()
        self._hcode.setPlaceholderText(self.tr("Insert H-code (optional)…"))
        hc.addWidget(self._hcode, 1)
        add_hc = AppButton(self.tr("Insert"), compact=True, colors=controller.colors)
        add_hc.clicked.connect(self._insert_hcode)
        hc.addWidget(add_hc)
        root.addLayout(hc)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = AppButton(self.tr("Close"), variant="ghost", compact=True, colors=controller.colors)
        close_btn.clicked.connect(self.hide)
        close_row.addWidget(close_btn)
        root.addLayout(close_row)

        self._ctrl.stateChanged.connect(self.refresh)
        self.refresh()

    def _attach_prompt(self) -> None:
        pid_text, ok = QInputDialog.getText(self, self.tr("Attach process"), self.tr("PID or process name:"))
        if ok and pid_text.strip():
            fn = getattr(self._ctrl, "attachHook", None)
            if callable(fn):
                fn(pid_text.strip())
            self.refresh()

    def _select_thread(self, item: QListWidgetItem) -> None:
        tid = item.data(Qt.ItemDataRole.UserRole)
        fn = getattr(self._ctrl, "selectHookThread", None)
        if callable(fn) and tid is not None:
            fn(tid)

    def _insert_hcode(self) -> None:
        code = self._hcode.text().strip()
        fn = getattr(self._ctrl, "insertHookCode", None)
        if callable(fn) and code:
            fn(code)
            self._hcode.clear()

    def refresh(self) -> None:
        attached = bool(getattr(self._ctrl, "hookAttached", False))
        self._status.setText(self.tr("Attached") if attached else self.tr("Detached"))
        self._status.set_tone("success" if attached else "neutral")
        self._proc_lbl.setText(str(getattr(self._ctrl, "hookStatusText", "") or ""))

        self._threads.clear()
        model = getattr(self._ctrl, "hookThreads", None)
        if model is not None and hasattr(model, "count"):
            for i in range(int(model.count)):
                entry = model.entryAt(i) if hasattr(model, "entryAt") else None
                if isinstance(entry, dict):
                    label = f"{entry.get('name') or entry.get('id')}: {entry.get('sample') or ''}"
                    item = QListWidgetItem(label)
                    item.setData(Qt.ItemDataRole.UserRole, entry.get("id"))
                    self._threads.addItem(item)
