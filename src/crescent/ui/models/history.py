"""Qt models for translation history and filtered history views."""
from __future__ import annotations

import time

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
    Slot,
)

from ...history import History
from ..coalesce import CoalescedEmitter
from ._helpers import _ROOT, _provider_matches, format_history_time


class HistoryModel(QAbstractListModel):
    SrcRole = Qt.UserRole + 1
    DstRole = Qt.UserRole + 2
    ProviderRole = Qt.UserRole + 3
    EngineRole = Qt.UserRole + 4
    TimeRole = Qt.UserRole + 5
    TimestampRole = Qt.UserRole + 6
    IndexRole = Qt.UserRole + 7
    LatencyRole = Qt.UserRole + 8
    EditedRole = Qt.UserRole + 9

    changed = Signal()

    def __init__(self, history: History | None = None, parent=None):
        super().__init__(parent)
        self.history = history or History()
        self._entries = list(self.history.entries)
        self._changed_emitter = CoalescedEmitter(self, "changed", interval_ms=30)
        self._provider_names_cache: list[str] | None = None

    def _invalidate_provider_names(self) -> None:
        self._provider_names_cache = None

    def flush_changed(self) -> None:
        self._changed_emitter.flush()

    def cancel_pending(self) -> None:
        self._changed_emitter.cancel()

    def rowCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(self._entries)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._entries)):
            return None
        e = self._entries[index.row()]
        if role == self.SrcRole:
            return e.src
        if role == self.DstRole:
            return e.dst
        if role == self.ProviderRole:
            return e.provider
        if role == self.EngineRole:
            return e.ocr_engine
        if role == self.TimeRole:
            return format_history_time(e.t)
        if role == self.TimestampRole:
            return e.t
        if role == self.IndexRole:
            return index.row()
        if role == self.LatencyRole:
            return e.latency_ms
        if role == self.EditedRole:
            return bool(getattr(e, "edited", False))
        if role == Qt.DisplayRole:
            return f"{e.src} => {e.dst}"
        return None

    def roleNames(self):
        return {
            self.SrcRole: b"src",
            self.DstRole: b"dst",
            self.ProviderRole: b"provider",
            self.EngineRole: b"engine",
            self.TimeRole: b"time",
            self.TimestampRole: b"timestamp",
            self.IndexRole: b"index",
            self.LatencyRole: b"latency",
            self.EditedRole: b"edited",
        }

    def entryAt(self, row: int):
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def add(self, src: str, dst: str, provider: str, ocr_engine: str = "",
            latency_ms: int = 0, src_lang: str = "",
            dst_lang: str = "", edited: bool = False) -> bool:
        entry = self.history.add(src, dst, provider, ocr_engine,
                                 latency_ms=latency_ms, src_lang=src_lang,
                                 dst_lang=dst_lang, edited=edited)
        if entry is None:
            return False
        self._prune_view()
        row = len(self._entries)
        self.beginInsertRows(QModelIndex(), row, row)
        self._entries.append(entry)
        self.endInsertRows()
        self._invalidate_provider_names()
        self._changed_emitter.schedule()
        return True

    def updateEntry(self, row: int, dst: str | None = None, **kwargs) -> bool:
        if not (0 <= row < len(self._entries)):
            return False
        entry = self._entries[row]
        updated = self.history.update(entry, dst, **kwargs)
        if updated is None:
            return False
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [])
        self._invalidate_provider_names()
        self._changed_emitter.schedule()
        return True

    def setOverride(self, row: int, dst: str, memory,
                    **kwargs) -> bool:
        if not (0 <= row < len(self._entries)):
            return False
        entry = self._entries[row]
        updated = self.history.set_override(entry, dst, memory, **kwargs)
        if updated is None:
            return False
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [])
        self._invalidate_provider_names()
        self._changed_emitter.schedule()
        return True

    def _prune_view(self) -> None:
        retained = {id(e) for e in self.history.entries}
        removed = 0
        for entry in self._entries:
            if id(entry) in retained:
                break
            removed += 1
        if removed:
            self.beginRemoveRows(QModelIndex(), 0, removed - 1)
            del self._entries[:removed]
            self.endRemoveRows()

    def setLimit(self, limit: int) -> None:
        self.history.limit = max(1, int(limit))
        self.history.entries = self.history.entries[-self.history.limit:]
        self._prune_view()
        self._invalidate_provider_names()
        self._changed_emitter.emit_now()

    @Slot(int)
    def removeAt(self, row: int) -> bool:
        if not (0 <= row < len(self._entries)):
            return False
        entry = self._entries[row]
        self.beginRemoveRows(QModelIndex(), row, row)
        self._entries.pop(row)
        self.endRemoveRows()
        try:
            self.history.entries.remove(entry)
        except ValueError:
            pass
        try:
            self.history.save()
        except Exception:
            pass
        self._invalidate_provider_names()
        self._changed_emitter.emit_now()
        return True

    @Slot()
    def clear(self) -> None:
        self.beginResetModel()
        self.history.clear()
        self._entries = []
        self.endResetModel()
        self._invalidate_provider_names()
        self._changed_emitter.emit_now()

    def reload(self) -> None:
        self.beginResetModel()
        self._entries = list(self.history.entries)
        self.endResetModel()
        self._invalidate_provider_names()
        self._changed_emitter.emit_now()

    @Slot()
    def clearView(self) -> None:
        """Clear the visible session list, keeping the stored history file."""
        self.beginResetModel()
        self._entries = []
        self.endResetModel()
        self._invalidate_provider_names()
        self._changed_emitter.emit_now()

    def save(self) -> None:
        self.history.save()

    def load(self) -> None:
        self.history.load()
        self.reload()

    @Property(int, notify=changed)
    def count(self) -> int:
        return len(self._entries)

    @Property("QStringList", notify=changed)
    def providerNames(self) -> list[str]:
        if self._provider_names_cache is not None:
            return list(self._provider_names_cache)
        seen: list[str] = []
        for e in self._entries:
            raw = (e.provider or "").strip()
            if not raw:
                continue
            prefix = raw.split(":", 1)[0].strip()
            if prefix and prefix not in seen:
                seen.append(prefix)
        self._provider_names_cache = seen
        return list(seen)



class HistoryFilterModel(QSortFilterProxyModel):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._search = ""
        self._provider = "all"
        self._session_only = False
        self._session_start = time.time()
        self._session_excluded: dict[int, object] = {}
        self._newest_first = False
        self.setSortRole(HistoryModel.TimestampRole)
        self.setDynamicSortFilter(True)
        self.rowsInserted.connect(self._notify_count)
        self.rowsRemoved.connect(self._notify_count)
        self.modelReset.connect(self._notify_count)

    @Slot()
    def _notify_count(self) -> None:
        self.changed.emit()

    @Property(int, notify=changed)
    def count(self) -> int:
        return self.rowCount()

    def sourceModel(self) -> HistoryModel:
        return super().sourceModel()  # type: ignore[return-value]

    def filterAcceptsRow(self, source_row: int, source_parent) -> bool:
        model = self.sourceModel()
        entry = model.entryAt(source_row) if model is not None else None
        if entry is None:
            return False
        if self._session_only and (
                entry.t < self._session_start or id(entry) in self._session_excluded):
            return False
        if not _provider_matches(entry.provider, self._provider):
            return False
        if self._search:
            needle = self._search.lower()
            hay = f"{entry.src} {entry.dst} {entry.provider} {entry.ocr_engine}".lower()
            if needle not in hay:
                return False
        return True

    def lessThan(self, left, right) -> bool:
        try:
            model = self.sourceModel()
            a = model.entryAt(left.row()) if model is not None else None
            b = model.entryAt(right.row()) if model is not None else None
            if a is None or b is None:
                return left.row() < right.row()
            if a.t != b.t:
                return a.t < b.t
            return left.row() < right.row()
        except Exception:
            return False

    @Property(bool, notify=changed)
    def newestFirst(self) -> bool:
        return self._newest_first

    def _refresh_filter(self) -> None:
        if hasattr(self, "beginFilterChange") and hasattr(self, "endFilterChange"):
            direction = getattr(getattr(QSortFilterProxyModel, "Direction", None), "Rows", None)
            self.beginFilterChange()
            if direction is not None:
                self.endFilterChange(direction)
            else:
                self.endFilterChange()
        else:
            self.invalidateFilter()

    @Slot(bool)
    def setNewestFirst(self, value: bool) -> None:
        newest = bool(value)
        if newest == self._newest_first:
            return
        self._newest_first = newest
        try:
            from PySide6.QtCore import Qt as _Qt
            self.sort(0, _Qt.DescendingOrder if newest else _Qt.AscendingOrder)
        except Exception:
            self._refresh_filter()
        self.changed.emit()

    def data(self, index, role=Qt.DisplayRole):
        # QML delegates use the exposed "index" role for selection. It must
        # address the filtered list, not the row in the source history.
        if role == HistoryModel.IndexRole:
            return index.row() if index.isValid() else None
        return super().data(index, role)

    @Property(str, notify=changed)
    def searchText(self) -> str:
        return self._search

    @Slot(str)
    def setSearchText(self, text: str) -> None:
        self._search = text or ""
        self._refresh_filter()
        self.changed.emit()

    @Property(str, notify=changed)
    def providerFilter(self) -> str:
        return self._provider

    @Slot(str)
    def setProviderFilter(self, provider: str) -> None:
        self._provider = provider or "all"
        self._refresh_filter()
        self.changed.emit()

    @Property(bool, notify=changed)
    def sessionOnly(self) -> bool:
        return self._session_only

    @Slot(bool)
    def setSessionOnly(self, value: bool) -> None:
        self._session_only = bool(value)
        self._refresh_filter()
        self.changed.emit()

    @Slot()
    def resetSession(self) -> None:
        self._session_start = time.time()
        model = self.sourceModel()
        # Retain existing identities so equal/future timestamps cannot leak
        # pre-reset rows into Recent, or reuse their ids after history eviction.
        self._session_excluded = {
            id(entry): entry for row in range(model.rowCount())
            if (entry := model.entryAt(row)) is not None
        } if model is not None else {}
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        self._refresh_filter()
        self.changed.emit()

    @Slot(int, result="QVariantMap")
    def entryAt(self, row: int):
        if row < 0:
            return {}
        idx = self.index(row, 0)
        if not idx.isValid():
            return {}
        src_idx = self.mapToSource(idx)
        entry = self.sourceModel().entryAt(src_idx.row()) if self.sourceModel() else None
        if entry is None:
            return {}
        return {
            "src": entry.src,
            "dst": entry.dst,
            "provider": entry.provider,
            "engine": entry.ocr_engine,
            "latency": entry.latency_ms,
            "time": format_history_time(entry.t),
            "timestamp": entry.t,
            "src_lang": entry.src_lang,
            "dst_lang": entry.dst_lang,
            "edited": bool(getattr(entry, "edited", False)),
            "sourceRow": int(src_idx.row()),
        }

    @Slot(float, str, result=int)
    def findEntry(self, timestamp: float, src: str) -> int:
        model = self.sourceModel()
        if model is None:
            return -1
        for row in range(self.rowCount()):
            src_idx = self.mapToSource(self.index(row, 0))
            entry = model.entryAt(src_idx.row())
            if entry is not None and entry.t == timestamp and entry.src == src:
                return row
        return -1

    @Slot(int, result=bool)
    def removeAt(self, row: int) -> bool:
        if row < 0 or row >= self.rowCount():
            return False
        idx = self.index(row, 0)
        if not idx.isValid():
            return False
        src_idx = self.mapToSource(idx)
        model = self.sourceModel()
        if model is None:
            return False
        return model.removeAt(src_idx.row())

    def filteredEntries(self) -> list:
        model = self.sourceModel()
        if model is None:
            return []
        out = []
        for row in range(self.rowCount()):
            src_idx = self.mapToSource(self.index(row, 0))
            entry = model.entryAt(src_idx.row())
            if entry is not None:
                out.append(entry)
        return list(reversed(out)) if self._newest_first else out

