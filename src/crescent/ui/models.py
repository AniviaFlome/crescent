"""Qt models: history, profiles, provider chain."""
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

from ..config import Profile
from ..history import History

# Shared invalid index for Qt override defaults (B008: a function call in
# a default argument is evaluated at import time — an invalid QModelIndex
# is a stateless value, so sharing the singleton is safe).
_ROOT = QModelIndex()


# English month names: the UI is English, but strftime("%b") follows LC_TIME,
# which PyGObject's gi import sets from the environment (e.g. "Kas" on tr_TR).
_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


def _clock(lt: time.struct_time) -> str:
    return f"{lt.tm_hour:02d}:{lt.tm_min:02d}"


def format_history_time(t: float, now: float | None = None) -> str:
    """HH:MM today, 'Mon DD, HH:MM' this year, else full date."""
    try:
        lt = time.localtime(t)
        now_lt = time.localtime(now) if now is not None else time.localtime()
        if lt.tm_year == now_lt.tm_year and lt.tm_yday == now_lt.tm_yday:
            return _clock(lt)
        if lt.tm_year == now_lt.tm_year:
            return f"{_MONTHS[lt.tm_mon - 1]} {lt.tm_mday:02d}, {_clock(lt)}"
        return f"{lt.tm_year:04d}-{lt.tm_mon:02d}-{lt.tm_mday:02d} {_clock(lt)}"
    except Exception:
        try:
            return _clock(time.localtime(t))
        except Exception:
            return ""


class HistoryModel(QAbstractListModel):
    SrcRole = Qt.UserRole + 1
    DstRole = Qt.UserRole + 2
    ProviderRole = Qt.UserRole + 3
    EngineRole = Qt.UserRole + 4
    TimeRole = Qt.UserRole + 5
    TimestampRole = Qt.UserRole + 6
    IndexRole = Qt.UserRole + 7
    LatencyRole = Qt.UserRole + 8

    changed = Signal()

    def __init__(self, history: History | None = None, parent=None):
        super().__init__(parent)
        self.history = history or History()
        self._entries = list(self.history.entries)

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
        }

    def entryAt(self, row: int):
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def add(self, src: str, dst: str, provider: str, ocr_engine: str = "",
            latency_ms: int = 0) -> bool:
        entry = self.history.add(src, dst, provider, ocr_engine,
                                 latency_ms=latency_ms)
        if entry is None:
            return False
        self._prune_view()
        row = len(self._entries)
        self.beginInsertRows(QModelIndex(), row, row)
        self._entries.append(entry)
        self.endInsertRows()
        self.changed.emit()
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
        self.changed.emit()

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
        self.changed.emit()
        return True

    @Slot()
    def clear(self) -> None:
        self.beginResetModel()
        self.history.clear()
        self._entries = []
        self.endResetModel()
        self.changed.emit()

    def reload(self) -> None:
        self.beginResetModel()
        self._entries = list(self.history.entries)
        self.endResetModel()
        self.changed.emit()

    @Slot()
    def clearView(self) -> None:
        """Clear the visible session list, keeping the stored history file."""
        self.beginResetModel()
        self._entries = []
        self.endResetModel()
        self.changed.emit()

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
        seen: list[str] = []
        for e in self._entries:
            raw = (e.provider or "").strip()
            if not raw:
                continue
            prefix = raw.split(":", 1)[0].strip()
            if prefix and prefix not in seen:
                seen.append(prefix)
        return seen


def _provider_matches(entry_provider: str, wanted: str) -> bool:
    """Match configured chain names (e.g. 'ollama') to stored provider labels."""
    if wanted == "all":
        return True
    ep = (entry_provider or "").lower()
    w = wanted.lower()
    return ep == w or ep.startswith((w + ":", w + "-"))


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


class ProfileListModel(QAbstractListModel):
    NameRole = Qt.UserRole + 1
    RegionRole = Qt.UserRole + 2
    LangRole = Qt.UserRole + 3
    ActiveRole = Qt.UserRole + 4
    LastUsedRole = Qt.UserRole + 5
    ValidRole = Qt.UserRole + 6

    changed = Signal()

    def __init__(self, active: str = "default", parent=None):
        super().__init__(parent)
        self._profiles: list[Profile] = []
        self._active = active
        self.reload()

    def rowCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(self._profiles)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._profiles)):
            return None
        p = self._profiles[index.row()]
        if role == self.NameRole:
            return p.name
        if role == self.RegionRole:
            return f"{p.region.w}×{p.region.h}"
        if role == self.LangRole:
            src = p.src_lang or "auto"
            dst = p.dst_lang or "auto"
            return f"{src} → {dst}"
        if role == self.ActiveRole:
            return p.name == self._active
        if role == self.LastUsedRole:
            if not p.last_used:
                return "never"
            return format_history_time(p.last_used)
        if role == self.ValidRole:
            return p.valid()
        if role == Qt.DisplayRole:
            return p.name
        return None

    def roleNames(self):
        return {
            self.NameRole: b"name",
            self.RegionRole: b"regionText",
            self.LangRole: b"langText",
            self.ActiveRole: b"active",
            self.LastUsedRole: b"lastUsedText",
            self.ValidRole: b"valid",
        }

    def profileAt(self, row: int) -> Profile | None:
        if 0 <= row < len(self._profiles):
            return self._profiles[row]
        return None

    def reload(self, order: list[str] | None = None) -> None:
        self.beginResetModel()
        profiles = [Profile.load(n) for n in Profile.list_names()]
        by_name = {p.name: p for p in profiles}
        if order:
            ordered = [by_name[n] for n in order if n in by_name]
            seen = set(order)
            rest = [p for p in profiles if p.name not in seen]
            rest.sort(key=lambda p: ((p.created_at or 0.0), p.name.lower()))
            profiles = ordered + rest
        else:
            # Creation order: stable, never jumps on switch/save.
            profiles.sort(key=lambda p: ((p.created_at or 0.0), p.name.lower()))
        self._profiles = profiles
        self.endResetModel()
        self.changed.emit()

    @Slot(int, int)
    def move(self, from_row: int, to_row: int) -> None:
        n = len(self._profiles)
        if from_row == to_row or not (0 <= from_row < n and 0 <= to_row < n):
            return
        dest = to_row + (1 if to_row > from_row else 0)
        try:
            self.beginMoveRows(QModelIndex(), from_row, from_row, QModelIndex(), dest)
            item = self._profiles.pop(from_row)
            self._profiles.insert(to_row, item)
            self.endMoveRows()
        except Exception:
            # Fall back to a reset if the move announcement fails.
            try:
                self.endMoveRows()
            except Exception:
                pass
            self.beginResetModel()
            try:
                if item not in self._profiles:
                    self._profiles.insert(max(0, min(to_row, len(self._profiles))), item)
            except Exception:
                pass
            self.endResetModel()
        self.changed.emit()

    @Slot(str)
    def setActive(self, name: str) -> None:
        self._active = name
        if self._profiles:
            top = self.index(0, 0)
            bottom = self.index(len(self._profiles) - 1, 0)
            self.dataChanged.emit(top, bottom, [self.ActiveRole])
        self.changed.emit()

    @Property("QStringList", notify=changed)
    def names(self):
        return [p.name for p in self._profiles]


class ProviderModel(QAbstractListModel):
    NameRole = Qt.UserRole + 1
    EnabledRole = Qt.UserRole + 2
    StatusRole = Qt.UserRole + 3
    DetailRole = Qt.UserRole + 4
    KindRole = Qt.UserRole + 5
    DisplayRole = Qt.UserRole + 6

    changed = Signal()

    def __init__(self, names: list[str] | None = None, parent=None):
        super().__init__(parent)
        self._rows: list[dict] = []
        self.setProviders(["google"] if names is None else names)

    # -- model -------------------------------------------------------------
    def rowCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        r = self._rows[index.row()]
        if role == self.NameRole:
            return r["name"]
        if role == self.EnabledRole:
            return r["enabled"]
        if role == self.StatusRole:
            return r["status"]
        if role == self.DetailRole:
            return r["detail"]
        if role == self.KindRole:
            return r["kind"]
        if role == self.DisplayRole:
            return r["display"]
        if role == Qt.DisplayRole:
            return r["display"]
        return None

    def roleNames(self):
        return {
            self.NameRole: b"name",
            self.EnabledRole: b"enabled",
            self.StatusRole: b"status",
            self.DetailRole: b"detail",
            self.KindRole: b"kind",
            self.DisplayRole: b"display",
        }

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _kind(name: str) -> str:
        nl = name.lower()
        if nl == "ollama" or nl.startswith(("ollama:", "llm:")) or nl == "openai-compat":
            return "ollama"
        if nl in ("deepl", "bing", "mymemory", "lingva", "libre"):
            return nl
        if nl == "google":
            return "google"
        return "custom"

    @staticmethod
    def _display(name: str) -> str:
        nl = name.lower()
        if nl == "google":
            return "Google (free)"
        if nl == "deepl":
            return "DeepL"
        if nl == "bing":
            return "Bing (free)"
        if nl == "mymemory":
            return "MyMemory (free)"
        if nl == "lingva":
            return "Lingva (free)"
        if nl == "libre":
            return "LibreTranslate"
        if nl == "ollama":
            return "Ollama"
        if nl in ("ollama-milmmt", "milmmt"):
            return "Ollama · milmmt"
        if nl == "ollama-generic":
            return "Ollama · generic"
        if nl.startswith("ollama:"):
            return "Ollama · " + name.split(":", 1)[1]
        if nl == "openai-compat" or nl.startswith("llm:"):
            return "LLM · " + (name.split(":", 1)[1] if ":" in name else "openai-compat")
        return name

    def _row(self, name: str) -> dict:
        return {
            "name": name,
            "enabled": True,
            "status": "not tested",
            "detail": "",
            "kind": self._kind(name),
            "display": self._display(name),
        }

    def setProviders(self, names: list[str]) -> None:
        self.beginResetModel()
        self._rows = [self._row(n) for n in names if n.strip()]
        self.endResetModel()
        self.changed.emit()

    def setStatus(self, name: str, status: str, detail: str = "") -> None:
        for i, r in enumerate(self._rows):
            if r["name"] == name:
                r["status"] = status
                r["detail"] = detail
                idx = self.index(i, 0)
                self.dataChanged.emit(idx, idx, [self.StatusRole, self.DetailRole])
                self.changed.emit()
                return

    @Property("QStringList", notify=changed)
    def names(self):
        return [r["name"] for r in self._rows]

    @Property(int, notify=changed)
    def count(self) -> int:
        return len(self._rows)

    @Property("QStringList", notify=changed)
    def enabledNames(self):
        return [r["name"] for r in self._rows if r["enabled"]]

    @Slot(str)
    def add(self, name: str) -> None:
        name = (name or "").strip()
        if not name or any(r["name"] == name for r in self._rows):
            return
        row = len(self._rows)
        self.beginInsertRows(QModelIndex(), row, row)
        self._rows.append(self._row(name))
        self.endInsertRows()
        self.changed.emit()

    @Slot(int)
    def removeAt(self, row: int) -> None:
        if not (0 <= row < len(self._rows)):
            return
        self.beginRemoveRows(QModelIndex(), row, row)
        self._rows.pop(row)
        self.endRemoveRows()
        self.changed.emit()

    @Slot(int)
    def moveUp(self, row: int) -> None:
        if row <= 0 or row >= len(self._rows):
            return
        self.beginMoveRows(QModelIndex(), row, row, QModelIndex(), row - 1)
        self._rows[row - 1], self._rows[row] = self._rows[row], self._rows[row - 1]
        self.endMoveRows()
        self.changed.emit()

    @Slot(int)
    def moveDown(self, row: int) -> None:
        if row < 0 or row >= len(self._rows) - 1:
            return
        self.beginMoveRows(QModelIndex(), row, row, QModelIndex(), row + 2)
        self._rows[row + 1], self._rows[row] = self._rows[row], self._rows[row + 1]
        self.endMoveRows()
        self.changed.emit()

    @Slot(int, bool)
    def setEnabled(self, row: int, enabled: bool) -> None:
        if not (0 <= row < len(self._rows)):
            return
        self._rows[row]["enabled"] = bool(enabled)
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, [self.EnabledRole])
        self.changed.emit()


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
        self.beginResetModel()
        self._all = list(threads or [])
        self._apply_filter()
        self.endResetModel()
        self.changed.emit()

    @Slot()
    def clear(self) -> None:
        self.beginResetModel()
        self._all = []
        self._filtered = []
        self.endResetModel()
        self.changed.emit()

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
