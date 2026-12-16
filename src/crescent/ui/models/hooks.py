"""Qt model for hook thread inspection."""
from __future__ import annotations

import time

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    Qt,
    Signal,
    Slot,
)

from ..coalesce import CoalescedEmitter
from ._helpers import _ROOT, format_history_time


class HookThreadModel(QAbstractListModel):
    ThreadIdRole = Qt.UserRole + 1
    NameRole = Qt.UserRole + 2
    HookCodeRole = Qt.UserRole + 3
    AddressRole = Qt.UserRole + 4
    SignatureRole = Qt.UserRole + 5
    SelectedRole = Qt.UserRole + 6
    LastTextRole = Qt.UserRole + 7
    PreviewRole = Qt.UserRole + 8
    CountRole = Qt.UserRole + 9
    TimeRole = Qt.UserRole + 10
    BackendRole = Qt.UserRole + 11

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all: list = []
        self._filtered: list = []
        self._filter_text = ""
        self._pending_threads: list | None = None
        self._reset_scheduled = False
        self._last_reset = float("-inf")
        self._changed_emitter = CoalescedEmitter(self, "changed", interval_ms=50)
        self._reset_emitter = CoalescedEmitter(
            self, "_resetRequested", interval_ms=50)
        self._resetRequested.connect(self._flush_pending_threads)

    _resetRequested = Signal()

    @staticmethod
    def _snapshot_key(threads) -> list[tuple]:
        return [(
            getattr(t, "thread_id", ""), getattr(t, "pid", 0),
            getattr(t, "name", ""), getattr(t, "hook_code", ""),
            getattr(t, "address", ""), getattr(t, "ctx", 0),
            getattr(t, "ctx2", 0), getattr(t, "selected", False),
            getattr(t, "last_text", ""), getattr(t, "preview", ""),
            int(getattr(t, "count", 0) or 0),
            float(getattr(t, "last_time", 0.0) or 0.0),
            getattr(t, "backend", ""),
        ) for t in (threads or [])]

    def _apply_threads(self, threads: list) -> None:
        self._last_reset = time.monotonic()
        self.beginResetModel()
        self._all = list(threads or [])
        self._apply_filter()
        self.endResetModel()
        self._changed_emitter.emit_now()

    def _flush_pending_threads(self) -> None:
        if self._pending_threads is None:
            return
        threads = self._pending_threads
        self._pending_threads = None
        self._reset_scheduled = False
        self._reset_emitter.cancel()
        self._apply_threads(threads)

    def flush(self) -> None:
        self._flush_pending_threads()
        self._changed_emitter.flush()

    def cancel_pending(self) -> None:
        self._pending_threads = None
        self._reset_scheduled = False
        self._reset_emitter.cancel()
        self._changed_emitter.cancel()

    def rowCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(self._filtered)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._filtered)):
            return None
        t = self._filtered[index.row()]
        if role == self.ThreadIdRole:
            return t.thread_id
        if role == self.NameRole:
            return t.name
        if role == self.HookCodeRole:
            return t.hook_code
        if role == self.AddressRole:
            return t.address
        if role == self.SignatureRole:
            return t.signature
        if role == self.SelectedRole:
            return bool(t.selected)
        if role == self.LastTextRole:
            return t.last_text
        if role == self.PreviewRole:
            return t.preview
        if role == self.CountRole:
            return int(t.count)
        if role == self.TimeRole:
            return format_history_time(t.last_time) if t.last_time else ""
        if role == self.BackendRole:
            return t.backend
        if role == Qt.DisplayRole:
            return f"{t.name}: {t.preview}"
        return None

    def roleNames(self):
        return {
            self.ThreadIdRole: b"threadId",
            self.NameRole: b"name",
            self.HookCodeRole: b"hookCode",
            self.AddressRole: b"address",
            self.SignatureRole: b"signature",
            self.SelectedRole: b"selected",
            self.LastTextRole: b"lastText",
            self.PreviewRole: b"preview",
            self.CountRole: b"count",
            self.TimeRole: b"time",
            self.BackendRole: b"backend",
        }

    def _apply_filter(self) -> None:
        needle = self._filter_text.strip().lower()
        if not needle:
            self._filtered = list(self._all)
            return
        self._filtered = [
            t for t in self._all
            if needle in f"{t.name} {t.hook_code} {t.address} {t.last_text}".lower()
        ]

    def sync(self, threads: list) -> None:
        incoming = list(threads or [])
        if (self._pending_threads is None
                and self._snapshot_key(incoming) == self._snapshot_key(self._all)):
            return
        from PySide6.QtCore import QCoreApplication
        if QCoreApplication.instance() is None:
            self._flush_pending_threads()
            self._apply_threads(incoming)
            return
        now = time.monotonic()
        if self._pending_threads is None and (now - self._last_reset) >= 0.05:
            self._apply_threads(incoming)
            return
        self._pending_threads = incoming
        if not self._reset_scheduled:
            self._reset_scheduled = True
            self._reset_emitter.defer()

    @Slot()
    def clear(self) -> None:
        self._pending_threads = None
        self._reset_scheduled = False
        self._reset_emitter.cancel()
        self.beginResetModel()
        self._all = []
        self._filtered = []
        self.endResetModel()
        self._changed_emitter.emit_now()

    @Property(str, notify=changed)
    def filterText(self) -> str:
        return self._filter_text

    @Slot(str)
    def setFilterText(self, text: str) -> None:
        val = text or ""
        if val == self._filter_text:
            return
        self.beginResetModel()
        self._filter_text = val
        self._apply_filter()
        self.endResetModel()
        self.changed.emit()

    @Property(int, notify=changed)
    def count(self) -> int:
        return len(self._filtered)

    @Property(int, notify=changed)
    def totalCount(self) -> int:
        return len(self._all)
