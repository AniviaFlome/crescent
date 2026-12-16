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

from ..config import (
    _PROVIDER_OLLAMA_TYPES,
    _PROVIDER_OPENAI_TYPES,
    Profile,
    ProviderConfig,
    _parse_legacy_provider_name,
    normalize_provider_instances,
)
from ..history import History
from .coalesce import CoalescedEmitter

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


class ProfileListModel(QAbstractListModel):
    NameRole = Qt.UserRole + 1
    RegionRole = Qt.UserRole + 2
    LangRole = Qt.UserRole + 3
    ActiveRole = Qt.UserRole + 4
    LastUsedRole = Qt.UserRole + 5
    ValidRole = Qt.UserRole + 6
    DirtyRole = Qt.UserRole + 7

    changed = Signal()

    def __init__(self, active: str = "default", parent=None):
        super().__init__(parent)
        self._profiles: list[Profile] = []
        self._active = active
        self._dirty_active = False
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
            src = p.src_lang or "—"
            dst = p.dst_lang or "—"
            return f"{src} → {dst}"
        if role == self.ActiveRole:
            return p.name == self._active
        if role == self.LastUsedRole:
            if not p.last_used:
                return "never"
            return format_history_time(p.last_used)
        if role == self.ValidRole:
            return p.valid()
        if role == self.DirtyRole:
            return bool(self._dirty_active and p.name == self._active)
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
            self.DirtyRole: b"dirty",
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
        if name != self._active:
            self._dirty_active = False
        self._active = name
        if self._profiles:
            top = self.index(0, 0)
            bottom = self.index(len(self._profiles) - 1, 0)
            self.dataChanged.emit(top, bottom, [self.ActiveRole, self.DirtyRole])
        self.changed.emit()

    @Slot(bool)
    def setDirty(self, dirty: bool) -> None:
        """Mark the active profile row as having unsaved editor changes."""
        value = bool(dirty)
        if self._dirty_active == value:
            return
        self._dirty_active = value
        if self._profiles:
            top = self.index(0, 0)
            bottom = self.index(len(self._profiles) - 1, 0)
            self.dataChanged.emit(top, bottom, [self.DirtyRole])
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
    ProviderTypeRole = Qt.UserRole + 7
    EndpointRole = Qt.UserRole + 8
    ModelNameRole = Qt.UserRole + 9
    KeysRole = Qt.UserRole + 10
    OptionsRole = Qt.UserRole + 11
    KeyCountRole = Qt.UserRole + 12

    _ALL_ROLES = (
        NameRole, EnabledRole, StatusRole, DetailRole, KindRole, DisplayRole,
        ProviderTypeRole, EndpointRole, ModelNameRole, KeysRole, OptionsRole,
        KeyCountRole,
    )
    _INT_OPTIONS = ("num_predict", "max_tokens")
    _FLOAT_OPTIONS = ("temperature", "timeout")
    _BOOL_OPTIONS = ("free", "offline")

    changed = Signal()

    def __init__(self, names: list[str] | None = None, parent=None):
        super().__init__(parent)
        self._rows: list[dict] = []
        self._changed_emitter = CoalescedEmitter(self, "changed", interval_ms=30)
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
        if role == self.ProviderTypeRole:
            return r["type"]
        if role == self.EndpointRole:
            return r["endpoint"]
        if role == self.ModelNameRole:
            return r["model"]
        if role == self.KeysRole:
            return list(r["keys"])
        if role == self.OptionsRole:
            return dict(r["options"])
        if role == self.KeyCountRole:
            return len(r["keys"])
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
            self.ProviderTypeRole: b"providerType",
            self.EndpointRole: b"endpoint",
            self.ModelNameRole: b"modelName",
            self.KeysRole: b"keys",
            self.OptionsRole: b"options",
            self.KeyCountRole: b"keyCount",
        }

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _kind(name: str) -> str:
        nl = (name or "").lower()
        if nl == "ollama" or nl.startswith(("ollama:", "llm:")) or nl == "openai-compat":
            return "ollama"
        if nl in ("deepl", "bing", "mymemory", "lingva", "libre"):
            return nl
        if nl == "google":
            return "google"
        if nl == "argos":
            return "argos"
        if nl.startswith("plugin:"):
            return "plugin"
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
        if nl == "argos":
            return "Argos Translate"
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

    @staticmethod
    def _type_label(ptype: str) -> str:
        low = (ptype or "").strip().lower()
        if low.startswith("ollama:"):
            suffix = ptype.split(":", 1)[1]
            return "Ollama · " + suffix
        if low.startswith(("llm:", "openai-compat:")):
            suffix = ptype.split(":", 1)[1]
            return "LLM · " + suffix
        if low.startswith("plugin:"):
            parts = ptype.split(":")
            if len(parts) >= 3:
                return "Plugin · " + ":".join(parts[2:])
            if len(parts) == 2:
                return "Plugin · " + (parts[1] or "unknown")
            return "Plugin"
        return {
            "google": "Google",
            "deepl": "DeepL",
            "bing": "Bing",
            "mymemory": "MyMemory",
            "lingva": "Lingva",
            "libre": "LibreTranslate",
            "ollama": "Ollama",
            "ollama-generic": "Ollama",
            "ollama-milmmt": "Ollama · milmmt",
            "milmmt": "Ollama · milmmt",
            "ollama-translategemma": "Ollama · TranslateGemma",
            "translategemma": "Ollama · TranslateGemma",
            "openai-compat": "LLM",
            "argos": "Argos Translate",
        }.get(low, ptype or "Provider")

    @classmethod
    def instance_display(cls, name: str, ptype: str, model: str = "") -> str:
        """Human label including instance name/type/model, never secrets."""
        raw_name = str(name or "").strip()
        raw_type = str(ptype or "").strip()
        model_s = str(model or "").strip()
        low_name = raw_name.lower()
        low_type = raw_type.lower()
        if low_name.startswith(("ollama:", "llm:", "openai-compat:")):
            return cls._display(raw_name)
        if low_type.startswith("plugin:"):
            base = cls._type_label(raw_type)
            if raw_name and low_name != low_type:
                base = f"{raw_name} · {base}"
            if model_s and model_s.lower() not in base.lower():
                base = f"{base} · {model_s}"
            return base
        if not low_type or low_name == low_type:
            base = cls._display(raw_name or raw_type)
            if (low_type in _PROVIDER_OLLAMA_TYPES and model_s
                    and model_s.lower() not in base.lower()):
                return f"{base} · {model_s}"
            if low_type in _PROVIDER_OPENAI_TYPES:
                return "LLM · " + (model_s or "openai-compat")
            return base
        label = raw_name
        type_label = cls._type_label(raw_type)
        if type_label and type_label.lower() not in label.lower():
            label += " · " + type_label
        if model_s and model_s.lower() not in label.lower():
            label += " · " + model_s
        return label

    def _row(self, name: str) -> dict:
        name = str(name or "").strip()
        ptype, model, _provided = _parse_legacy_provider_name(name)
        return {
            "name": name,
            "type": ptype,
            "enabled": True,
            "endpoint": "",
            "model": model,
            "keys": [],
            "options": {},
            "extra": {},
            "status": "not tested",
            "detail": "",
            "kind": self._kind(ptype or name),
            "display": self._display(name),
        }

    @classmethod
    def _row_from_instance(cls, instance: ProviderConfig) -> dict:
        return {
            "name": str(instance.name or ""),
            "type": str(instance.type or ""),
            "enabled": bool(instance.enabled),
            "endpoint": str(instance.endpoint or ""),
            "model": str(instance.model or ""),
            "keys": [str(k) for k in (instance.keys or [])],
            "options": dict(instance.options or {}),
            "extra": dict(instance.extra or {}),
            "status": "not tested",
            "detail": "",
            "kind": cls._kind(instance.type or instance.name),
            "display": cls.instance_display(
                instance.name, instance.type, instance.model),
        }

    def _row_to_instance(self, row: dict) -> ProviderConfig:
        return ProviderConfig(
            name=str(row.get("name", "")),
            type=str(row.get("type", "")),
            enabled=bool(row.get("enabled", True)),
            endpoint=str(row.get("endpoint", "")),
            model=str(row.get("model", "")),
            keys=[str(k) for k in (row.get("keys") or [])],
            options=dict(row.get("options") or {}),
            extra=dict(row.get("extra") or {}),
        )

    def _refresh_row_meta(self, r: dict) -> None:
        r["kind"] = self._kind(r.get("type") or r.get("name"))
        r["display"] = self.instance_display(
            r.get("name", ""), r.get("type", ""), r.get("model", ""))

    def _emit_row_changed(self, row: int, roles=None) -> None:
        if not (0 <= row < len(self._rows)):
            return
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx, list(roles or self._ALL_ROLES))
        self._changed_emitter.schedule()

    def flush_changed(self) -> None:
        self._changed_emitter.flush()

    def cancel_pending(self) -> None:
        self._changed_emitter.cancel()

    # -- structural operations --------------------------------------------
    def setProviders(self, names: list[str]) -> None:
        self.beginResetModel()
        self._rows = [self._row(n) for n in names if str(n or "").strip()]
        self.endResetModel()
        self._changed_emitter.emit_now()

    def setInstances(self, providers, *, preserve_status: bool = True) -> None:
        """Replace rows with named provider instances (including disabled)."""
        previous = {
            r["name"]: (r["status"], r["detail"])
            for r in self._rows
        } if preserve_status else {}
        normalized = normalize_provider_instances(providers or [], warnings=[])
        self.beginResetModel()
        self._rows = []
        for inst in normalized:
            row = self._row_from_instance(inst)
            if inst.name in previous:
                row["status"], row["detail"] = previous[inst.name]
            self._rows.append(row)
        self.endResetModel()
        self._changed_emitter.emit_now()

    def addInstance(self, instance: ProviderConfig) -> bool:
        normalized = normalize_provider_instances([instance], warnings=[])
        if not normalized:
            return False
        inst = normalized[0]
        if any(r["name"] == inst.name for r in self._rows):
            return False
        row = len(self._rows)
        self.beginInsertRows(QModelIndex(), row, row)
        self._rows.append(self._row_from_instance(inst))
        self.endInsertRows()
        self._changed_emitter.emit_now()
        return True

    def uniqueName(self, base: str) -> str:
        base = str(base or "").strip() or "provider"
        used = {r["name"].lower() for r in self._rows}
        if base.lower() not in used:
            return base
        n = 2
        while f"{base}-{n}".lower() in used:
            n += 1
        return f"{base}-{n}"

    def instanceAt(self, row: int) -> ProviderConfig | None:
        if not (0 <= row < len(self._rows)):
            return None
        return self._row_to_instance(self._rows[row])

    def toConfigs(self) -> list[ProviderConfig]:
        return [self._row_to_instance(r) for r in self._rows]

    def to_dicts(self) -> list[dict]:
        return [self._row_to_instance(r).to_dict() for r in self._rows]

    @Slot(str)
    def add(self, name: str) -> None:
        name = str(name or "").strip()
        if not name or any(r["name"].lower() == name.lower() for r in self._rows):
            return
        row = len(self._rows)
        self.beginInsertRows(QModelIndex(), row, row)
        self._rows.append(self._row(name))
        self.endInsertRows()
        self._changed_emitter.emit_now()

    @Slot(int)
    def removeAt(self, row: int) -> None:
        if not (0 <= row < len(self._rows)):
            return
        self.beginRemoveRows(QModelIndex(), row, row)
        self._rows.pop(row)
        self.endRemoveRows()
        self._changed_emitter.emit_now()

    @Slot(int)
    def moveUp(self, row: int) -> None:
        if row <= 0 or row >= len(self._rows):
            return
        self.beginMoveRows(QModelIndex(), row, row, QModelIndex(), row - 1)
        self._rows[row - 1], self._rows[row] = self._rows[row], self._rows[row - 1]
        self.endMoveRows()
        self._changed_emitter.emit_now()

    @Slot(int)
    def moveDown(self, row: int) -> None:
        if row < 0 or row >= len(self._rows) - 1:
            return
        self.beginMoveRows(QModelIndex(), row, row, QModelIndex(), row + 2)
        self._rows[row + 1], self._rows[row] = self._rows[row], self._rows[row + 1]
        self.endMoveRows()
        self._changed_emitter.emit_now()

    @Slot(int, bool)
    def setEnabled(self, row: int, enabled: bool) -> None:
        if not (0 <= row < len(self._rows)):
            return
        self._rows[row]["enabled"] = bool(enabled)
        self._emit_row_changed(row, [self.EnabledRole])

    def applyReconciledInstances(self, incoming, reconciled) -> None:
        """Fold flat-field reconciliation results back into matching rows.

        Keeps UI-only blank key placeholders and row statuses, while applying
        instance-field changes produced by mixed legacy-flat edits.
        """
        incoming_list = list(incoming or [])
        rec_by_name = {str(p.name): p for p in (reconciled or [])}
        for idx, original in enumerate(incoming_list):
            if idx >= len(self._rows):
                break
            row = self._rows[idx]
            updated = rec_by_name.get(str(original.name))
            if updated is None:
                continue
            changed_roles = set()
            if str(updated.type or "") != str(original.type or ""):
                row["type"] = str(updated.type or "")
                changed_roles.add(self.ProviderTypeRole)
            if str(updated.endpoint or "") != str(original.endpoint or ""):
                row["endpoint"] = str(updated.endpoint or "")
                changed_roles.add(self.EndpointRole)
            if str(updated.model or "") != str(original.model or ""):
                row["model"] = str(updated.model or "")
                changed_roles.add(self.ModelNameRole)
            if bool(updated.enabled) != bool(original.enabled):
                row["enabled"] = bool(updated.enabled)
                changed_roles.add(self.EnabledRole)
            original_keys = [str(k) for k in (original.keys or []) if str(k)]
            updated_keys = [str(k) for k in (updated.keys or []) if str(k)]
            if updated_keys != original_keys:
                row["keys"] = updated_keys
                changed_roles.update((self.KeysRole, self.KeyCountRole))
            if dict(updated.options or {}) != dict(original.options or {}):
                row["options"] = dict(updated.options or {})
                changed_roles.add(self.OptionsRole)
            if changed_roles:
                self._refresh_row_meta(row)
                self._emit_row_changed(idx, list(changed_roles | {
                    self.KindRole, self.DisplayRole}))

    # -- instance editing --------------------------------------------------
    def setField(self, row: int, field: str, value) -> bool:
        if not (0 <= row < len(self._rows)):
            return False
        field = str(field or "").strip()
        r = self._rows[row]
        if field == "name":
            name = str(value or "").strip()
            if not name:
                return False
            if any(i != row and other["name"].lower() == name.lower()
                   for i, other in enumerate(self._rows)):
                return False
            if r["name"] == name:
                return True
            r["name"] = name
            r["status"] = "not tested"
            r["detail"] = ""
        elif field == "type":
            raw = str(value or "").strip()
            if not raw:
                return False
            ptype, model_override, _provided = _parse_legacy_provider_name(raw)
            new_type = ptype or raw
            if new_type != r.get("type") or (
                    model_override and not r.get("model")):
                r["status"] = "not tested"
                r["detail"] = ""
            r["type"] = new_type
            if model_override and not r.get("model"):
                r["model"] = model_override
        elif field == "endpoint":
            r["endpoint"] = str(value or "").strip()
        elif field == "model":
            r["model"] = str(value or "").strip()
        else:
            return False
        self._refresh_row_meta(r)
        self._emit_row_changed(row)
        return True

    def setKeys(self, row: int, keys) -> bool:
        if not (0 <= row < len(self._rows)):
            return False
        if isinstance(keys, str):
            parsed: list[str] = []
            for line in keys.replace("\r", "\n").split("\n"):
                for part in line.split(","):
                    part = part.strip()
                    if part:
                        parsed.append(part)
            new_keys = parsed
        else:
            try:
                new_keys = [str(k) for k in (keys or [])]
            except TypeError:
                return False
        if self._rows[row].get("keys") == new_keys:
            return True
        self._rows[row]["keys"] = new_keys
        self._emit_row_changed(row, [self.KeysRole, self.KeyCountRole])
        return True

    def setKey(self, row: int, index: int, value) -> bool:
        if not (0 <= row < len(self._rows)):
            return False
        keys = self._rows[row].setdefault("keys", [])
        if not (0 <= index < len(keys)):
            return False
        keys[index] = str(value if value is not None else "")
        self._emit_row_changed(row, [self.KeysRole, self.KeyCountRole])
        return True

    def addKey(self, row: int, value: str = "") -> int:
        if not (0 <= row < len(self._rows)):
            return -1
        keys = self._rows[row].setdefault("keys", [])
        keys.append(str(value or ""))
        self._emit_row_changed(row, [self.KeysRole, self.KeyCountRole])
        return len(keys) - 1

    def removeKey(self, row: int, index: int) -> bool:
        if not (0 <= row < len(self._rows)):
            return False
        keys = self._rows[row].setdefault("keys", [])
        if not (0 <= index < len(keys)):
            return False
        keys.pop(index)
        self._emit_row_changed(row, [self.KeysRole, self.KeyCountRole])
        return True

    def setOption(self, row: int, key: str, value) -> bool:
        if not (0 <= row < len(self._rows)):
            return False
        key = str(key or "").strip()
        if not key:
            return False
        options = dict(self._rows[row].get("options") or {})
        if value is None or (isinstance(value, str) and value.strip() == ""):
            if key not in options:
                return True
            options.pop(key, None)
        else:
            if key in self._INT_OPTIONS:
                try:
                    value = int(float(str(value).strip()))
                except (TypeError, ValueError):
                    return False
            elif key in self._FLOAT_OPTIONS:
                try:
                    value = float(str(value).strip())
                except (TypeError, ValueError):
                    return False
            elif key in self._BOOL_OPTIONS:
                if isinstance(value, str):
                    low = value.strip().lower()
                    if low in ("1", "true", "yes", "on"):
                        value = True
                    elif low in ("0", "false", "no", "off"):
                        value = False
                    else:
                        return False
                else:
                    value = bool(value)
            else:
                value = str(value)
            options[key] = value
        if self._rows[row].get("options") == options:
            return True
        self._rows[row]["options"] = options
        self._emit_row_changed(row, [self.OptionsRole])
        return True

    @Slot(str, str, str, result=bool)
    def setStatus(self, name: str, status: str, detail: str = "") -> bool:
        wanted = str(name or "")
        for i, r in enumerate(self._rows):
            if r["name"] == wanted or r["name"].lower() == wanted.lower():
                if r["status"] == status and r["detail"] == detail:
                    return True
                r["status"] = status
                r["detail"] = detail
                idx = self.index(i, 0)
                self.dataChanged.emit(idx, idx, [self.StatusRole, self.DetailRole])
                self._changed_emitter.schedule()
                return True
        return False

    @Property("QStringList", notify=changed)
    def names(self):
        return [r["name"] for r in self._rows]

    @Property(int, notify=changed)
    def count(self) -> int:
        return len(self._rows)

    @Property("QStringList", notify=changed)
    def enabledNames(self):
        return [r["name"] for r in self._rows if r["enabled"]]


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
