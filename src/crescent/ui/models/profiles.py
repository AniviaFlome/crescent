"""Qt model for saved capture/translation profiles."""
from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    Qt,
    Signal,
    Slot,
)

from ...config import Profile
from ._helpers import _ROOT, format_history_time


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

