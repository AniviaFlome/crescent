"""QML-friendly editors for AppConfig and Profile.

QML binds ``App.settings.values.theme`` and writes through
``App.settings.setValue("theme", ...)``. A single ``valuesChanged`` signal
re-evaluates the bindings, which keeps the QML side small.
"""
from __future__ import annotations

from dataclasses import asdict, fields

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..config import AppConfig, Profile


class SettingsEditor(QObject):
    valuesChanged = Signal()
    saved = Signal()
    dirtyChanged = Signal()

    def __init__(self, cfg: AppConfig, parent=None):
        super().__init__(parent)
        self._cfg = cfg
        self._values = asdict(cfg)
        self._dirty = False

    @Property("QVariantMap", notify=valuesChanged)
    def values(self):
        return self._values

    @Property(bool, notify=dirtyChanged)
    def dirty(self) -> bool:
        return self._dirty

    def _set_dirty(self, value: bool) -> None:
        if self._dirty != value:
            self._dirty = value
            self.dirtyChanged.emit()

    @Slot(str, "QVariant")
    def setValue(self, key: str, value) -> None:
        if key not in self._values:
            return
        current = getattr(self._cfg, key)
        try:
            if isinstance(current, bool):
                value = bool(value)
            elif isinstance(current, int):
                value = int(value)
            elif isinstance(current, float):
                value = float(value)
            elif isinstance(current, list):
                if isinstance(value, str):
                    value = [s.strip() for s in value.split(",") if s.strip()]
                value = [str(v) for v in value]
            elif isinstance(current, str):
                value = str(value)
        except (TypeError, ValueError):
            return
        setattr(self._cfg, key, value)
        self._values = asdict(self._cfg)
        self._set_dirty(True)
        self.valuesChanged.emit()

    @Slot()
    def save(self) -> None:
        self._cfg.save()
        self._set_dirty(False)
        self.saved.emit()

    @Slot()
    def revert(self) -> None:
        fresh = AppConfig.load()
        for f in fields(AppConfig):
            setattr(self._cfg, f.name, getattr(fresh, f.name))
        self._values = asdict(self._cfg)
        self._set_dirty(False)
        self.valuesChanged.emit()

    def refresh(self) -> None:
        self._values = asdict(self._cfg)
        self.valuesChanged.emit()


class ProfileEditor(QObject):
    valuesChanged = Signal()
    saved = Signal()
    dirtyChanged = Signal()

    _KEYS = (
        "name", "region_x", "region_y", "region_w", "region_h",
        "src_lang", "dst_lang", "interval_ms",
        "overlay_anchor", "overlay_offset_x", "overlay_offset_y",
    )

    def __init__(self, profile: Profile, parent=None):
        super().__init__(parent)
        self._profile = profile
        self._values: dict = {}
        self._dirty = False
        self._rebuild()

    def _rebuild(self) -> None:
        p = self._profile
        self._values = {
            "name": p.name,
            "region_x": p.region.x, "region_y": p.region.y,
            "region_w": p.region.w, "region_h": p.region.h,
            "src_lang": p.src_lang, "dst_lang": p.dst_lang,
            "interval_ms": p.interval_ms,
            "overlay_anchor": p.overlay_anchor,
            "overlay_offset_x": p.overlay_offset_x if p.overlay_offset_x is not None else 0,
            "overlay_offset_y": p.overlay_offset_y if p.overlay_offset_y is not None else 0,
        }

    @Property("QVariantMap", notify=valuesChanged)
    def values(self):
        return self._values

    @Property(bool, notify=dirtyChanged)
    def dirty(self) -> bool:
        return self._dirty

    @Property(bool, notify=valuesChanged)
    def regionValid(self) -> bool:
        return self._profile.region.valid()

    @Property(str, notify=valuesChanged)
    def regionText(self) -> str:
        r = self._profile.region
        return f"{r.x}, {r.y} · {r.w}×{r.h}"

    def _set_dirty(self, value: bool) -> None:
        if self._dirty != value:
            self._dirty = value
            self.dirtyChanged.emit()

    @Slot(str, "QVariant")
    def setValue(self, key: str, value) -> None:
        if key not in self._KEYS:
            return
        p = self._profile
        try:
            if key == "name":
                name = str(value).strip()
                if not name:
                    return
                p.name = name
            elif key == "region_x":
                p.region.x = int(value)
            elif key == "region_y":
                p.region.y = int(value)
            elif key == "region_w":
                p.region.w = max(1, int(value))
            elif key == "region_h":
                p.region.h = max(1, int(value))
            elif key == "src_lang":
                p.src_lang = str(value)
            elif key == "dst_lang":
                p.dst_lang = str(value)
            elif key == "interval_ms":
                p.interval_ms = max(0, int(value))
            elif key == "overlay_anchor":
                p.overlay_anchor = str(value)
            elif key == "overlay_offset_x":
                p.overlay_offset_x = None if value in (None, "") else int(value)
            elif key == "overlay_offset_y":
                p.overlay_offset_y = None if value in (None, "") else int(value)
        except (TypeError, ValueError):
            return
        self._rebuild()
        self._set_dirty(True)
        self.valuesChanged.emit()

    @Slot()
    def save(self) -> None:
        self._profile.save()
        self._set_dirty(False)
        self.saved.emit()

    def reload(self, profile: Profile) -> None:
        self._profile = profile
        self._rebuild()
        self._set_dirty(False)
        self.valuesChanged.emit()
