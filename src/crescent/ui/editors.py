"""QML-friendly editors for AppConfig and Profile.

QML binds ``App.settings.values.theme`` and writes through
``App.settings.setValue``. A single ``valuesChanged`` signal
re-evaluates the bindings, which keeps the QML side small.
"""
from __future__ import annotations

import copy
from dataclasses import asdict, fields
from types import SimpleNamespace

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..config import (
    _PROVIDER_FLAT_FIELDS,
    _PROVIDER_LLAMACPP_TYPES,
    _PROVIDER_OLLAMA_TYPES,
    _PROVIDER_OPENAI_TYPES,
    AppConfig,
    Profile,
    _canon_mode,
    _flat_provider_snapshot,
    _project_flat_from_providers,
    _reconcile_providers_with_flat,
    _select_legacy_targets,
    normalize_provider_instances,
)
from ..i18n import normalize_locale_preference

_PROTECTED_SETTINGS = (
    "active_profile",
    "onboarding_done",
    "onboarding_step",
    "onboarding_completed",
    "onboarding_skipped",
    "onboarding_wizard_version",
    "profile_order",
    "config_version",
)

_SETTING_BOUNDS: dict[str, tuple[float, float]] = {
    "interval_ms": (100, 100000),
    "fast_tick_ms": (100, 2000),
    "image_stability_threshold": (0.0, 1.0),
    "image_consistency_threshold": (0.0, 1.0),
    "ocr_trigger_delay_ms": (0, 10000),
    "ocr_trigger_stable_similarity": (0.0, 1.0),
    "ocr_text_diff": (0, 100000),
    "history_limit": (10, 10000),
    "overlay_offset_x": (-2000, 2000),
    "overlay_offset_y": (-2000, 2000),
    "overlay_font_pt": (8, 64),
    "overlay_max_width_pct": (10, 100),
    "overlay_max_lines": (1, 8),
    "overlay_plate_opacity": (0.0, 1.0),
    "overlay_text_opacity": (0.1, 1.0),
    "overlay_src_opacity": (0.1, 1.0),
    "overlay_fade_ms": (0, 1000),
    "overlay_auto_hide_s": (0.0, 60.0),
    "overlay_radius": (0, 24),
    "overlay_pad_x": (0, 48),
    "overlay_pad_y": (0, 48),
    "overlay_line_height": (1.0, 2.0),
    "overlay_region_edge_width": (1, 20),
    "tts_duck_volume": (10, 90),
    "tts_rate": (80, 300),
    "live_src_pt": (9, 32),
    "live_translation_pt": (10, 40),
    "llamacpp_gpu_layers": (-1, 999),
    "llamacpp_ctx_size": (512, 131072),
    "llamacpp_threads": (0, 256),
    "reader_opacity": (0.0, 1.0),
    "hook_flush_ms": (0, 2000),
    "onboarding_step": (0, 4),
}


def _clamp_setting(key: str, value):
    bounds = _SETTING_BOUNDS.get(key)
    if bounds is None or isinstance(value, bool):
        return value
    lo, hi = bounds
    if isinstance(value, int):
        return max(int(lo), min(int(hi), value))
    if isinstance(value, float):
        return max(float(lo), min(float(hi), value))
    return value


class SettingsEditor(QObject):
    valuesChanged = Signal()
    saved = Signal()
    dirtyChanged = Signal()

    def __init__(self, cfg: AppConfig, parent=None):
        super().__init__(parent)
        self._cfg = cfg
        self._values = asdict(cfg)
        self._baseline = asdict(cfg)
        self._defaults = asdict(AppConfig())
        self._last_projected_flat = _flat_provider_snapshot(self._values)
        self._dirty = False

    @Property("QVariantMap", notify=valuesChanged)
    def values(self):
        return self._values

    @Property("QVariantMap", notify=valuesChanged)
    def defaults(self):
        return self._defaults

    @Property(bool, notify=dirtyChanged)
    def dirty(self) -> bool:
        return self._dirty

    def _set_dirty(self, value: bool) -> None:
        if self._dirty != value:
            self._dirty = value
            self.dirtyChanged.emit()

    @Slot(str, result="QVariant")
    def defaultValue(self, key: str):
        return self._defaults.get(key, "")

    @Slot(str, result=bool)
    def isDefault(self, key: str) -> bool:
        if key not in self._values:
            return True
        return self._values.get(key) == self._defaults.get(key)

    @Slot(str)
    def resetValue(self, key: str) -> None:
        if key not in self._values or key in _PROTECTED_SETTINGS:
            return
        default = self._defaults.get(key)
        if self._values.get(key) == default:
            return
        self._values[key] = default
        self._set_dirty(self._values != self._baseline)
        self.valuesChanged.emit()

    @Slot()
    def resetAll(self) -> None:
        changed = False
        for k, v in self._defaults.items():
            if k in _PROTECTED_SETTINGS:
                continue
            if self._values.get(k) != v:
                self._values[k] = copy.deepcopy(v)
                changed = True
        # Translators draft lives in the providers model; keep it in sync.
        self._last_projected_flat = _flat_provider_snapshot(self._values)
        self._set_dirty(self._values != self._baseline)
        if changed:
            self.valuesChanged.emit()

    @staticmethod
    def _coerce(current, value):
        if isinstance(current, bool):
            if isinstance(value, str):
                raw = value.strip().lower()
                if raw in ("", "0", "false", "no", "off"):
                    return False
                if raw in ("1", "true", "yes", "on"):
                    return True
            return bool(value)
        if isinstance(current, int):
            return int(value)
        if isinstance(current, float):
            return float(value)
        if isinstance(current, list):
            if isinstance(value, str):
                value = [s.strip() for s in value.split(",") if s.strip()]
            if (isinstance(value, list)
                    and (any(isinstance(v, dict) for v in value)
                         or any(isinstance(v, dict) for v in current))):
                return [copy.deepcopy(v) if isinstance(v, (dict, list)) else v
                        for v in value]
            return [str(v) for v in value]
        if isinstance(current, str):
            return str(value)
        return value

    @Slot(str, "QVariant")
    def setValue(self, key: str, value) -> None:
        if key not in self._values or key in _PROTECTED_SETTINGS:
            return
        current = getattr(self._cfg, key)
        try:
            value = _clamp_setting(key, self._coerce(current, value))
        except (TypeError, ValueError):
            return
        if key == "locale":
            value = normalize_locale_preference(value)
        if self._values[key] == value:
            return
        self._values[key] = value
        if key == "providers":
            # Direct programmatic provider-list edits are authoritative; any
            # flat values already present are treated as stale projections
            # until the user edits a flat field afterwards.
            self._last_projected_flat = _flat_provider_snapshot(self._values)
        self._set_dirty(self._values != self._baseline)
        self.valuesChanged.emit()

    def commitValues(self, updates: dict) -> None:
        """Apply targeted fields to cfg, baseline, and draft without flushing unrelated edits."""
        changed = False
        for key, raw in (updates or {}).items():
            if key not in self._values or key in _PROTECTED_SETTINGS:
                continue
            current = getattr(self._cfg, key)
            try:
                value = _clamp_setting(key, self._coerce(current, raw))
            except (TypeError, ValueError):
                continue
            if key == "locale":
                value = normalize_locale_preference(value)
            if getattr(self._cfg, key) != value or self._values.get(key) != value:
                changed = True
            stored = copy.deepcopy(value) if isinstance(value, list) else value
            setattr(self._cfg, key, copy.deepcopy(stored) if isinstance(stored, list) else stored)
            self._baseline[key] = copy.deepcopy(stored)
            self._values[key] = copy.deepcopy(stored)
        if updates and any(
                key == "providers" or key in _PROVIDER_FLAT_FIELDS
                for key in (updates or {})):
            self._last_projected_flat = _flat_provider_snapshot(self._values)
        self._set_dirty(self._values != self._baseline)
        if changed:
            self.valuesChanged.emit()

    def _reconcile_draft_flat_into_providers(self, providers):
        """Apply flat-field edits made since the last projection to providers."""
        old_flat = (self._last_projected_flat
                    if self._last_projected_flat is not None
                    else _flat_provider_snapshot(self._baseline))
        new_flat = _flat_provider_snapshot(self._values)
        normalized = normalize_provider_instances(providers or [], warnings=[])
        if old_flat != new_flat:
            normalized = _reconcile_providers_with_flat(
                normalized, old_flat, new_flat, warnings=[])
            normalized = normalize_provider_instances(
                normalized, warnings=[])
        return normalized

    def _clear_missing_provider_flat_projection(self, providers, values) -> None:
        """Neutralize flat projections for provider types with no instance."""
        defaults = self._defaults
        if not _select_legacy_targets(
                providers, _PROVIDER_OLLAMA_TYPES, {"ollama"}, ("ollama:",)):
            for key in ("ollama_host", "ollama_model", "ollama_num_predict"):
                values[key] = copy.deepcopy(defaults.get(key, values.get(key)))
        if not _select_legacy_targets(
                providers, _PROVIDER_LLAMACPP_TYPES, {"llamacpp"}):
            for key in (
                "llamacpp_managed", "llamacpp_binary", "llamacpp_host",
                "llamacpp_model_path", "llamacpp_model", "llamacpp_gpu_layers",
                "llamacpp_ctx_size", "llamacpp_threads",
            ):
                values[key] = copy.deepcopy(defaults.get(key, values.get(key)))
        if not _select_legacy_targets(providers, {"deepl"}, {"deepl"}):
            values["deepl_api_key"] = defaults.get("deepl_api_key", "")
        if not _select_legacy_targets(
                providers, _PROVIDER_OPENAI_TYPES, {"openai-compat"}, ("llm:",)):
            for key in ("openai_endpoint", "openai_api_key", "openai_model"):
                values[key] = copy.deepcopy(defaults.get(key, values.get(key)))
        if not _select_legacy_targets(providers, {"libre"}, {"libre"}):
            values["libre_host"] = defaults.get("libre_host", values.get("libre_host", ""))
        if not _select_legacy_targets(providers, {"lingva"}, {"lingva"}):
            values["lingva_host"] = defaults.get("lingva_host", values.get("lingva_host", ""))

    def setProviderInstances(self, providers) -> None:
        """Update the draft provider list and synchronized flat projections.

        Pending flat-field edits are reconciled into matching instances before
        projecting, so mixed legacy/provider edits never silently cancel each
        other. Deleted provider types also clear their stale flat projection
         so removed credentials are never persisted.
        """
        normalized = self._reconcile_draft_flat_into_providers(providers)
        values = copy.deepcopy(self._values)
        values["providers"] = [p.to_dict() for p in normalized]
        helper = SimpleNamespace(**values)
        _project_flat_from_providers(helper, normalized)
        for key in _PROVIDER_FLAT_FIELDS:
            if key in values:
                self._values[key] = copy.deepcopy(getattr(helper, key, values[key]))
        self._values["providers"] = copy.deepcopy(values["providers"])
        self._clear_missing_provider_flat_projection(normalized, self._values)
        self._last_projected_flat = _flat_provider_snapshot(self._values)
        self._set_dirty(self._values != self._baseline)
        self.valuesChanged.emit()
        return normalized

    def effectiveProviders(self):
        """Draft provider instances including unsaved legacy flat edits."""
        old_flat = (self._last_projected_flat
                    if self._last_projected_flat is not None
                    else _flat_provider_snapshot(self._baseline))
        new_flat = _flat_provider_snapshot(self._values)
        warnings: list[str] = []
        providers = normalize_provider_instances(
            self._values.get("providers") or [], warnings=warnings)
        if old_flat != new_flat:
            # Flat-field edits must update provider instances even when the
            # chain was also edited in the same draft.
            providers = _reconcile_providers_with_flat(
                providers, old_flat, new_flat, warnings=warnings)
            providers = normalize_provider_instances(
                providers, warnings=warnings)
        return providers

    @Slot()
    def save(self) -> None:
        self.refresh()
        old_values = copy.deepcopy(self._values)
        old_flat = _flat_provider_snapshot(self._baseline)
        new_flat = _flat_provider_snapshot(self._values)
        providers = self.effectiveProviders()
        providers_changed = (
            self._values.get("providers") != self._baseline.get("providers"))
        if old_flat != new_flat or providers_changed:
            self._values["providers"] = [p.to_dict() for p in providers]
            self._values["translators"] = [p.name for p in providers if p.enabled]
        if providers_changed:
            self._clear_missing_provider_flat_projection(providers, self._values)
        fresh = AppConfig.from_dict(self._values)
        fresh.save()
        for f in fields(AppConfig):
            setattr(self._cfg, f.name, getattr(fresh, f.name))
        # Keep runtime sync metadata coarse with the freshly saved config so
        # repeated saves never reconcile stale flat fields over new instances.
        self._cfg._legacy_snapshot = copy.deepcopy(
            getattr(fresh, "_legacy_snapshot", _flat_provider_snapshot(self._cfg)))
        self._cfg._provider_diagnostics = list(
            getattr(fresh, "_provider_diagnostics", []) or [])
        if hasattr(fresh, "_migrated"):
            self._cfg._migrated = fresh._migrated  # type: ignore[attr-defined]
        self._baseline = copy.deepcopy(asdict(self._cfg))
        self._values = copy.deepcopy(self._baseline)
        self._last_projected_flat = _flat_provider_snapshot(self._values)
        self._set_dirty(False)
        if old_values != self._values:
            self.valuesChanged.emit()
        self.saved.emit()

    @Slot()
    def revert(self) -> None:
        # Discard restores the last saved/baseline configuration only. Reading
        # from disk could pick up unrelated external edits or a newer metadata
        # save; the draft baseline is the exact state Save committed.
        fresh = AppConfig.from_dict(copy.deepcopy(self._baseline))
        for f in fields(AppConfig):
            if f.name not in _PROTECTED_SETTINGS:
                setattr(self._cfg, f.name, copy.deepcopy(getattr(fresh, f.name)))
        self._values = asdict(self._cfg)
        self._baseline = copy.deepcopy(self._values)
        self._last_projected_flat = _flat_provider_snapshot(self._values)
        self._set_dirty(False)
        self.valuesChanged.emit()

    def refresh(self) -> None:
        # Controller-owned metadata may change while the settings form is open.
        current_flat = _flat_provider_snapshot(self._values)
        flat_edits_pending = (
            self._last_projected_flat is not None
            and current_flat != self._last_projected_flat)
        edits = {k: v for k, v in self._values.items() if v != self._baseline[k]}
        self._baseline = asdict(self._cfg)
        self._values = {**self._baseline, **edits}
        if not flat_edits_pending:
            self._last_projected_flat = _flat_provider_snapshot(self._values)
        self._set_dirty(self._values != self._baseline)
        self.valuesChanged.emit()


class ProfileEditor(QObject):
    valuesChanged = Signal()
    saved = Signal()
    dirtyChanged = Signal()

    _KEYS = (
        "name", "region_x", "region_y", "region_w", "region_h",
        "src_lang", "dst_lang", "interval_ms",
        "ocr_auto_mode", "fast_tick_ms",
        "image_stability_threshold", "image_consistency_threshold",
        "ocr_trigger_delay_ms", "ocr_trigger_stable_similarity",
        "ocr_text_diff",
        "overlay_anchor", "overlay_offset_x", "overlay_offset_y",
        "overlay_mode", "overlay_font_pt", "overlay_max_width_pct",
        "overlay_max_lines", "overlay_plate_opacity", "overlay_text_opacity",
        "overlay_src_opacity", "overlay_show_edges", "overlay_show_provider",
        "overlay_fade_ms", "overlay_auto_hide_s",
        "overlay_text_color", "overlay_plate_color", "overlay_src_color",
        "overlay_edge_color", "overlay_font_family", "overlay_font_weight",
        "overlay_text_align", "overlay_radius", "overlay_pad_x",
        "overlay_pad_y", "overlay_line_height",
        "overlay_show_region_edges", "overlay_region_edge_color",
        "overlay_region_edge_width",
        "ocr_color_mode", "ocr_vertical_text",
        "game_context_enabled", "game_context", "glossary_text",
        "input_mode", "hook_backend", "hook_flush_ms", "wine_prefix",
    )

    _INHERIT_SENTINEL = "__inherit__"
    # These store 0 instead of ""/None when they follow the global value.
    _ZERO_INHERIT_KEYS = ("interval_ms", "fast_tick_ms")

    _EDITOR_ATTRS = tuple(
        k for k in _KEYS if k != "name" and not k.startswith("region_")
    )

    def __init__(self, profile: Profile, cfg: AppConfig | None = None, parent=None):
        super().__init__(parent)
        self._live_profile = profile
        self._profile = copy.deepcopy(profile)
        self._cfg = cfg or AppConfig()
        self._values: dict = {}
        self._baseline: dict = {}
        self._dirty = False
        self._rebuild()
        self._baseline = dict(self._values)

    def _eff(self, name: str, empty: str | float | None = ""):
        return getattr(self._profile, name, empty)

    def _rebuild(self) -> None:
        p = self._profile
        self._values = {
            "name": p.name,
            "region_x": p.region.x, "region_y": p.region.y,
            "region_w": p.region.w, "region_h": p.region.h,
            "src_lang": p.src_lang, "dst_lang": p.dst_lang,
            "interval_ms": p.interval_ms,
            "ocr_auto_mode": p.ocr_auto_mode or self._INHERIT_SENTINEL,
            "fast_tick_ms": p.fast_tick_ms,
            "image_stability_threshold": (p.image_stability_threshold
                                          if p.image_stability_threshold is not None else ""),
            "image_consistency_threshold": (p.image_consistency_threshold
                                            if p.image_consistency_threshold is not None else ""),
            "ocr_trigger_delay_ms": (p.ocr_trigger_delay_ms
                                     if p.ocr_trigger_delay_ms is not None else ""),
            "ocr_trigger_stable_similarity": (p.ocr_trigger_stable_similarity
                                              if p.ocr_trigger_stable_similarity is not None else ""),
            "ocr_text_diff": (p.ocr_text_diff
                              if p.ocr_text_diff is not None else ""),
            "overlay_anchor": p.overlay_anchor,
            "overlay_offset_x": p.overlay_offset_x if p.overlay_offset_x is not None else "",
            "overlay_offset_y": p.overlay_offset_y if p.overlay_offset_y is not None else "",
            "overlay_mode": p.overlay_mode or self._INHERIT_SENTINEL,
            "overlay_font_pt": p.overlay_font_pt if p.overlay_font_pt is not None else "",
            "overlay_max_width_pct": p.overlay_max_width_pct if p.overlay_max_width_pct is not None else "",
            "overlay_max_lines": p.overlay_max_lines if p.overlay_max_lines is not None else "",
            "overlay_plate_opacity": p.overlay_plate_opacity if p.overlay_plate_opacity is not None else "",
            "overlay_text_opacity": p.overlay_text_opacity if p.overlay_text_opacity is not None else "",
            "overlay_src_opacity": p.overlay_src_opacity if p.overlay_src_opacity is not None else "",
            "overlay_show_edges": p.overlay_show_edges if p.overlay_show_edges is not None else "",
            "overlay_show_provider": p.overlay_show_provider if p.overlay_show_provider is not None else "",
            "overlay_fade_ms": p.overlay_fade_ms if p.overlay_fade_ms is not None else "",
            "overlay_auto_hide_s": p.overlay_auto_hide_s if p.overlay_auto_hide_s is not None else "",
            "overlay_text_color": p.overlay_text_color or "",
            "overlay_plate_color": p.overlay_plate_color or "",
            "overlay_src_color": p.overlay_src_color or "",
            "overlay_edge_color": p.overlay_edge_color or "",
            "overlay_font_family": p.overlay_font_family or "",
            "overlay_font_weight": p.overlay_font_weight or self._INHERIT_SENTINEL,
            "overlay_text_align": p.overlay_text_align or self._INHERIT_SENTINEL,
            "overlay_radius": p.overlay_radius if p.overlay_radius is not None else "",
            "overlay_pad_x": p.overlay_pad_x if p.overlay_pad_x is not None else "",
            "overlay_pad_y": p.overlay_pad_y if p.overlay_pad_y is not None else "",
            "overlay_line_height": p.overlay_line_height if p.overlay_line_height is not None else "",
            "overlay_show_region_edges": p.overlay_show_region_edges if p.overlay_show_region_edges is not None else "",
            "overlay_region_edge_color": p.overlay_region_edge_color or "",
            "overlay_region_edge_width": p.overlay_region_edge_width if p.overlay_region_edge_width is not None else "",
            "ocr_color_mode": p.ocr_color_mode or self._INHERIT_SENTINEL,
            "ocr_vertical_text": p.ocr_vertical_text if p.ocr_vertical_text is not None else "",
            "game_context_enabled": p.game_context_enabled if p.game_context_enabled is not None else "",
            "game_context": p.game_context or "",
            "glossary_text": p.glossary_text or "",
            "input_mode": p.input_mode or self._INHERIT_SENTINEL,
            "hook_backend": p.hook_backend or self._INHERIT_SENTINEL,
            "hook_flush_ms": p.hook_flush_ms if p.hook_flush_ms is not None else "",
            "wine_prefix": p.wine_prefix or "",
        }

    @Property("QVariantMap", notify=valuesChanged)
    def values(self):
        return self._values

    def _inherited(self, key: str) -> bool:
        """True when this profile field follows the global/default value."""
        v = self._values.get(key, "")
        if key in self._ZERO_INHERIT_KEYS:
            try:
                return int(v or 0) == 0
            except (TypeError, ValueError):
                return True
        if isinstance(v, str):
            return v in ("", self._INHERIT_SENTINEL)
        return v is None

    @Property("QVariantMap", notify=valuesChanged)
    def effectiveValues(self):
        """Applied value per field: the override, else the current global."""
        cfg = self._cfg
        out = {}
        for key in self._KEYS:
            if key == "name" or key.startswith("region_"):
                continue
            out[key] = (getattr(cfg, key, self._values.get(key, ""))
                        if self._inherited(key) else self._values.get(key))
        return out

    @Property("QVariantMap", notify=valuesChanged)
    def overrides(self):
        """Field -> True when the profile stores an override."""
        return {key: not self._inherited(key)
                for key in self._KEYS
                if key != "name" and not key.startswith("region_")}

    @Slot()
    def refreshGlobals(self) -> None:
        # The global Settings were saved/reverted: effectiveValues changed
        # even though the profile itself did not.
        self.valuesChanged.emit()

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

    def _apply_value_to_profile(self, p: Profile, key: str, value) -> bool:
        """Coerce *value* and write one editor field to profile *p*."""
        try:
            if key == "region_x":
                p.region.x = int(float(value))
            elif key == "region_y":
                p.region.y = int(float(value))
            elif key == "region_w":
                p.region.w = max(1, int(float(value)))
            elif key == "region_h":
                p.region.h = max(1, int(float(value)))
            elif key == "src_lang":
                p.src_lang = str(value)
            elif key == "dst_lang":
                p.dst_lang = str(value)
            elif key == "interval_ms":
                # 0 keeps "inherit global"; anything else stays inside
                # Luna's 0.1..100 s execution-period contract.
                v = int(float(value))
                p.interval_ms = 0 if v <= 0 else max(100, min(100000, v))
            elif key == "ocr_auto_mode":
                v = _canon_mode(str(value or ""))
                p.ocr_auto_mode = "" if v in ("", self._INHERIT_SENTINEL, "inherit") else v
            elif key == "fast_tick_ms":
                p.fast_tick_ms = max(0, min(2000, int(float(value))))
            elif key == "image_stability_threshold":
                p.image_stability_threshold = (None if value in (None, "")
                                               else max(0.0, min(1.0, float(value))))
            elif key == "image_consistency_threshold":
                p.image_consistency_threshold = (None if value in (None, "")
                                                 else max(0.0, min(1.0, float(value))))
            elif key == "ocr_trigger_delay_ms":
                p.ocr_trigger_delay_ms = (None if value in (None, "")
                                          else max(0, min(10000, int(float(value)))))
            elif key == "ocr_trigger_stable_similarity":
                p.ocr_trigger_stable_similarity = (None if value in (None, "")
                                                   else max(0.0, min(1.0, float(value))))
            elif key == "ocr_text_diff":
                p.ocr_text_diff = (None if value in (None, "")
                                   else max(0, int(float(value))))
            elif key == "overlay_anchor":
                v = str(value or "").strip()
                p.overlay_anchor = "" if v in ("", self._INHERIT_SENTINEL, "inherit") else v
            elif key == "overlay_offset_x":
                p.overlay_offset_x = None if value in (None, "") else int(float(value))
            elif key == "overlay_offset_y":
                p.overlay_offset_y = None if value in (None, "") else int(float(value))
            elif key == "overlay_mode":
                v = str(value or "").strip()
                p.overlay_mode = "" if v in ("", self._INHERIT_SENTINEL, "inherit") else v
            elif key == "overlay_font_pt":
                p.overlay_font_pt = None if value in (None, "") else max(8, min(64, int(float(value))))
            elif key == "overlay_max_width_pct":
                p.overlay_max_width_pct = None if value in (None, "") else max(10, min(100, int(float(value))))
            elif key == "overlay_max_lines":
                p.overlay_max_lines = None if value in (None, "") else max(1, min(8, int(float(value))))
            elif key == "overlay_plate_opacity":
                p.overlay_plate_opacity = None if value in (None, "") else max(0.0, min(1.0, float(value)))
            elif key == "overlay_text_opacity":
                p.overlay_text_opacity = None if value in (None, "") else max(0.1, min(1.0, float(value)))
            elif key == "overlay_src_opacity":
                p.overlay_src_opacity = None if value in (None, "") else max(0.1, min(1.0, float(value)))
            elif key == "overlay_show_edges":
                p.overlay_show_edges = _tri_bool(value)
            elif key == "overlay_show_provider":
                p.overlay_show_provider = _tri_bool(value)
            elif key == "overlay_fade_ms":
                p.overlay_fade_ms = None if value in (None, "") else max(0, min(1000, int(float(value))))
            elif key == "overlay_auto_hide_s":
                p.overlay_auto_hide_s = None if value in (None, "") else max(0.0, float(value))
            elif key in ("overlay_text_color", "overlay_plate_color",
                         "overlay_src_color", "overlay_edge_color",
                         "overlay_font_family"):
                p.__setattr__(key, "" if value in (None, "") else str(value).strip())
            elif key == "overlay_font_weight":
                v = str(value or "").strip().lower()
                p.overlay_font_weight = "" if v in ("", self._INHERIT_SENTINEL, "inherit") else v
            elif key == "overlay_text_align":
                v = str(value or "").strip().lower()
                p.overlay_text_align = "" if v in ("", self._INHERIT_SENTINEL, "inherit") else v
            elif key == "overlay_radius":
                p.overlay_radius = None if value in (None, "") else max(0, min(24, int(float(value))))
            elif key == "overlay_pad_x":
                p.overlay_pad_x = None if value in (None, "") else max(0, min(48, int(float(value))))
            elif key == "overlay_pad_y":
                p.overlay_pad_y = None if value in (None, "") else max(0, min(48, int(float(value))))
            elif key == "overlay_line_height":
                p.overlay_line_height = None if value in (None, "") else max(1.0, min(2.0, float(value)))
            elif key == "overlay_show_region_edges":
                p.overlay_show_region_edges = _tri_bool(value)
            elif key == "overlay_region_edge_color":
                p.overlay_region_edge_color = "" if value in (None, "") else str(value).strip()
            elif key == "overlay_region_edge_width":
                p.overlay_region_edge_width = None if value in (None, "") else max(1, min(20, int(float(value))))
            elif key == "ocr_color_mode":
                v = str(value or "").strip().lower()
                p.ocr_color_mode = "" if v in ("", self._INHERIT_SENTINEL, "inherit") else v
            elif key == "ocr_vertical_text":
                p.ocr_vertical_text = _tri_bool(value)
            elif key == "game_context_enabled":
                p.game_context_enabled = _tri_bool(value)
            elif key in ("game_context", "glossary_text"):
                p.__setattr__(key, "" if value is None else str(value))
            elif key == "input_mode":
                v = str(value or "").strip().lower()
                p.input_mode = "" if v in ("", self._INHERIT_SENTINEL, "inherit") else v
            elif key == "hook_backend":
                v = str(value or "").strip().lower()
                p.hook_backend = "" if v in ("", self._INHERIT_SENTINEL, "inherit") else v
            elif key == "hook_flush_ms":
                p.hook_flush_ms = None if value in (None, "") else max(0, min(2000, int(float(value))))
            elif key == "wine_prefix":
                p.wine_prefix = "" if value is None else str(value).strip()
            else:
                return False
        except (TypeError, ValueError):
            return False
        return True

    @Slot(str, "QVariant")
    def setValue(self, key: str, value) -> None:
        # Identity changes must go through the controller's rename workflow.
        if key not in self._KEYS or key == "name":
            return
        if not self._apply_value_to_profile(self._profile, key, value):
            return
        self._rebuild()
        self._set_dirty(self._values != self._baseline)
        self.valuesChanged.emit()

    def commitValues(self, updates: dict) -> None:
        """Apply targeted updates to live profile, draft, and baseline.

        Unrelated unsaved draft edits stay untouched and dirty; only the
        specified fields move across live profile, draft, values, and
        baseline.
        """
        if not isinstance(updates, dict) or not updates:
            return
        applied: list[str] = []
        for key, raw in updates.items():
            if key not in self._KEYS or key == "name":
                continue
            if not self._apply_value_to_profile(self._profile, key, raw):
                continue
            if key.startswith("region_"):
                attr = key[len("region_"):]
                setattr(self._live_profile.region, attr,
                        getattr(self._profile.region, attr))
            else:
                setattr(self._live_profile, key,
                        copy.deepcopy(getattr(self._profile, key)))
            applied.append(key)
        if not applied:
            return
        self._rebuild()
        for key in applied:
            if key in self._values:
                self._baseline[key] = copy.deepcopy(self._values[key])
        self._set_dirty(self._values != self._baseline)
        self.valuesChanged.emit()

    def commitField(self, key: str, value) -> None:
        """Apply one field to both live profile and draft without flushing unrelated drafts."""
        if key == "name":
            self._live_profile.name = str(value)
            self._profile.name = str(value)
        elif key in self._EDITOR_ATTRS:
            setattr(self._live_profile, key, value)
            setattr(self._profile, key, value)
        elif key == "region":
            self._live_profile.region = copy.deepcopy(value)
            self._profile.region = copy.deepcopy(value)
        else:
            return
        self._rebuild()
        if key == "region":
            for rk in ("region_x", "region_y", "region_w", "region_h"):
                self._baseline[rk] = self._values[rk]
        elif key in self._values:
            self._baseline[key] = self._values[key]
        self._set_dirty(self._values != self._baseline)
        self.valuesChanged.emit()

    @Slot()
    def save(self) -> None:
        live = self._live_profile
        draft = self._profile
        live.region.x = draft.region.x
        live.region.y = draft.region.y
        live.region.w = draft.region.w
        live.region.h = draft.region.h
        for attr in self._EDITOR_ATTRS:
            setattr(live, attr, copy.deepcopy(getattr(draft, attr)))
        live.save()
        self._profile = copy.deepcopy(live)
        self._rebuild()
        self._baseline = dict(self._values)
        self._set_dirty(False)
        self.valuesChanged.emit()
        self.saved.emit()

    @Slot()
    def discard(self) -> None:
        self._profile = copy.deepcopy(self._live_profile)
        self._rebuild()
        self._baseline = dict(self._values)
        self._set_dirty(False)
        self.valuesChanged.emit()

    @Slot()
    def resetAllOverrides(self) -> None:
        """Reset every per-profile override to inherit-global in the draft.

        Name and region are preserved. The draft
        stays dirty until Save, and Discard restores the saved profile.
        """
        for key in self._KEYS:
            if key == "name" or key.startswith("region_"):
                continue
            self.resetValue(key)
        self._set_dirty(self._values != self._baseline)
        self.valuesChanged.emit()

    @Slot(str, result=bool)
    def isInherited(self, key: str) -> bool:
        return self._inherited(key)

    @Slot(str)
    def resetValue(self, key: str) -> None:
        if key not in self._KEYS or key in ("name", "region_x", "region_y", "region_w", "region_h"):
            return
        # Inherit-global is the default for every override.
        if key in self._ZERO_INHERIT_KEYS:
            self.setValue(key, 0)
        elif key in ("overlay_anchor", "overlay_mode", "overlay_font_weight", "overlay_text_align",
                     "ocr_auto_mode", "ocr_color_mode", "input_mode", "hook_backend"):
            self.setValue(key, self._INHERIT_SENTINEL)
        else:
            self.setValue(key, "")

    def reload(self, profile: Profile) -> None:
        self._live_profile = profile
        self._profile = copy.deepcopy(profile)
        self._rebuild()
        self._baseline = dict(self._values)
        self._set_dirty(False)
        self.valuesChanged.emit()


def _tri_bool(value) -> bool | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    s = str(value).strip().lower()
    if s in ("1", "true", "yes", "on", "show", "enabled"):
        return True
    if s in ("0", "false", "no", "off", "hide", "disabled"):
        return False
    if s in ("inherit", "__inherit__"):
        return None
    return None
