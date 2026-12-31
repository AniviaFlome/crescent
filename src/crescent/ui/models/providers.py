"""Qt model for the translation provider chain and instance editing."""
from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    Qt,
    Signal,
    Slot,
)

from ...config import (
    _PROVIDER_OLLAMA_TYPES,
    _PROVIDER_OPENAI_TYPES,
    ProviderConfig,
    _parse_legacy_provider_name,
    normalize_provider_instances,
)
from ..coalesce import CoalescedEmitter
from ._helpers import _ROOT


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
    _INT_OPTIONS = ("num_predict", "max_tokens", "gpu_layers", "ctx_size", "threads")
    _FLOAT_OPTIONS = ("temperature", "timeout")
    _BOOL_OPTIONS = ("free", "offline", "managed")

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
        if nl == "llamacpp":
            return "llamacpp"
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
            return "Google"
        if nl == "deepl":
            return "DeepL"
        if nl == "bing":
            return "Bing"
        if nl == "mymemory":
            return "MyMemory"
        if nl == "lingva":
            return "Lingva"
        if nl == "libre":
            return "LibreTranslate"
        if nl == "argos":
            return "Argos Translate"
        if nl == "ollama":
            return "Ollama"
        if nl == "llamacpp":
            return "llama.cpp"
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
            "llamacpp": "llama.cpp",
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
        """Replace rows with named provider instances."""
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

