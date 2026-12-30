"""History page: searchable transcript with copy, edit, TTS, Anki, export, and clear."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..components.buttons import AppButton
from ..components.layout import PageHeader


class HistoryPage(QWidget):
    """Searchable session & persisted translation history view."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("historyPage")
        self.setAccessibleName(self.tr("History"))

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        hdr = PageHeader(
            self.tr("History"),
            self.tr("Review, search, copy, edit, or export translated dialogue lines."),
        )
        export_btn = AppButton(self.tr("Export"), icon_name="download", variant="ghost", compact=True, colors=controller.colors)
        export_btn.clicked.connect(lambda: getattr(self._ctrl, "exportHistoryDialog", lambda: None)())
        hdr.add_action(export_btn)
        clear_btn = AppButton(self.tr("Clear"), icon_name="trash-2", variant="ghost", compact=True, colors=controller.colors)
        clear_btn.clicked.connect(lambda: getattr(self._ctrl, "clearHistory", lambda: None)())
        hdr.add_action(clear_btn)
        root.addWidget(hdr)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self._search = QLineEdit()
        self._search.setObjectName("historySearchField")
        self._search.setPlaceholderText(self.tr("Search source or translation…"))
        self._search.textChanged.connect(self.refresh)
        filter_row.addWidget(self._search, 1)
        self._count_lbl = QLabel("0 entries")
        self._count_lbl.setProperty("role", "mono")
        filter_row.addWidget(self._count_lbl)
        root.addLayout(filter_row)

        self._list = QListWidget()
        self._list.setObjectName("historyListView")
        self._list.setWordWrap(True)
        self._list.itemDoubleClicked.connect(self._copy_item)
        root.addWidget(self._list, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        copy_btn = AppButton(self.tr("Copy"), icon_name="copy", compact=True, colors=controller.colors)
        copy_btn.clicked.connect(self._copy_selected)
        actions.addWidget(copy_btn)
        edit_btn = AppButton(self.tr("Edit"), icon_name="sliders-horizontal", compact=True, colors=controller.colors)
        edit_btn.clicked.connect(self._edit_selected)
        actions.addWidget(edit_btn)
        tts_btn = AppButton(self.tr("Speak"), icon_name="play", compact=True, colors=controller.colors)
        tts_btn.clicked.connect(self._speak_selected)
        actions.addWidget(tts_btn)
        anki_btn = AppButton(self.tr("Send to Anki"), icon_name="plus", compact=True, colors=controller.colors)
        anki_btn.clicked.connect(self._anki_selected)
        actions.addWidget(anki_btn)
        actions.addStretch(1)
        root.addLayout(actions)

        self._hist_model = getattr(self._ctrl, "historyModel", None)
        if self._hist_model is not None and hasattr(self._hist_model, "changed"):
            self._hist_model.changed.connect(self.refresh)
        self._ctrl.historyChanged.connect(self.refresh)
        self.refresh()

    def _selected_entry(self) -> dict | None:
        item = self._list.currentItem()
        if item is None:
            return None
        data = item.data(Qt.ItemDataRole.UserRole)
        return data if isinstance(data, dict) else None

    def _copy_item(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, dict) and data.get("dst"):
            self._ctrl.copyText(str(data["dst"]))

    def _copy_selected(self) -> None:
        e = self._selected_entry()
        if e and e.get("dst"):
            self._ctrl.copyText(str(e["dst"]))

    def _edit_selected(self) -> None:
        e = self._selected_entry()
        if not e:
            return
        new_text, ok = QInputDialog.getText(
            self, self.tr("Edit translation"), self.tr("Translation:"), text=str(e.get("dst") or "")
        )
        if ok and new_text.strip():
            fn = getattr(self._ctrl, "editHistoryEntry", None)
            if callable(fn):
                fn(e.get("index", -1), new_text.strip())

    def _speak_selected(self) -> None:
        e = self._selected_entry()
        if e:
            self._ctrl.speakText(str(e.get("dst") or e.get("src") or ""))

    def _anki_selected(self) -> None:
        e = self._selected_entry()
        if e:
            self._ctrl.sendToAnki(str(e.get("src") or ""), str(e.get("dst") or ""))

    def refresh(self) -> None:
        query = self._search.text().strip().lower()
        model = self._hist_model
        total = int(model.count) if model is not None and hasattr(model, "count") else 0
        self._list.clear()
        shown = 0
        for i in range(total):
            entry = model.entryAt(i)
            if not isinstance(entry, dict):
                continue
            src = str(entry.get("src") or "")
            dst = str(entry.get("dst") or "")
            ts = str(entry.get("time") or "")
            prov = str(entry.get("provider") or "")
            if query and query not in src.lower() and query not in dst.lower():
                continue
            entry_copy = dict(entry)
            entry_copy["index"] = i
            text = f"[{ts}]  {prov}\n{src}\n→ {dst}" if src else f"[{ts}]  {prov}\n{dst}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, entry_copy)
            self._list.addItem(item)
            shown += 1
        self._count_lbl.setText(f"{shown} / {total}")
