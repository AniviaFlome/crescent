"""Provider instance schema, normalization and legacy projections."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

from .coercion import _opt_bool
from .secrets import _strip_provider_secrets

# Provider-instance schema. Instances are ordered and named; the
# legacy flat provider fields below remain synchronized projections so older
# UI paths and hand-edited configs keep working.
PROVIDER_FIELDS = ("name", "type", "enabled", "endpoint", "model",
                   "keys", "options", "extra")
_PROVIDER_KNOWN_TYPES = {
    "google", "bing", "mymemory", "deepl", "libre", "lingva",
    "ollama", "ollama-generic", "ollama-milmmt", "milmmt",
    "ollama-translategemma", "translategemma", "openai-compat", "argos",
    "llamacpp",
}
_PROVIDER_OLLAMA_TYPES = {
    "ollama", "ollama-generic", "ollama-milmmt", "milmmt",
    "ollama-translategemma", "translategemma",
}
_PROVIDER_LLAMACPP_TYPES = {"llamacpp"}
_PROVIDER_OPENAI_TYPES = {"openai-compat"}
_PLUGIN_PROVIDER_PREFIX = "plugin:"
_PROVIDER_SECRET_OPTION_NAMES = {
    "key", "keys", "api_key", "api-key", "apikey", "api_keys",
    "token", "access_token", "secret", "password", "authorization",
    "bearer", "credentials",
}
_PROVIDER_FLAT_FIELDS = (
    "translators", "ollama_host", "ollama_model", "ollama_num_predict",
    "llamacpp_managed", "llamacpp_binary", "llamacpp_host",
    "llamacpp_model_path", "llamacpp_model", "llamacpp_gpu_layers",
    "llamacpp_ctx_size", "llamacpp_threads",
    "deepl_api_key", "openai_endpoint", "openai_api_key", "openai_model",
    "libre_host", "lingva_host", "llm_system_prompt",
)


def _is_plugin_provider_type(provider_type) -> bool:
    """True for opt-in plugin provider types."""
    return str(provider_type or "").strip().lower().startswith(_PLUGIN_PROVIDER_PREFIX)


def _is_known_provider_type(provider_type) -> bool:
    low = str(provider_type or "").strip().lower()
    return low in _PROVIDER_KNOWN_TYPES or low.startswith(_PLUGIN_PROVIDER_PREFIX)


def _normalize_enabled_plugin_ids(raw) -> list[str]:
    """Return a clean, ordered, deduplicated opt-in plugin id list."""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [s.strip() for s in raw.split(",") if s.strip()]
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[str] = []
    for item in raw:
        if item is None:
            continue
        text = str(item).strip()
        if text and text not in out:
            out.append(text)
    return out


def _json_safe(value, depth: int = 0):
    """Best-effort JSON-safe copy for provider options/extra values."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if depth >= 12:
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v, depth + 1) for v in value]
    return str(value)


@dataclass
class ProviderConfig:
    """One named, ordered translation provider instance.

    ``name`` is the stable identity used for ordering, cache scoping and
    display in status snapshots. ``type`` selects a built-in backend.
    ``keys`` holds zero or more credentials. ``options`` carries backend
    options such as ``system_prompt``, ``num_predict``, ``prompt_template``,
    ``temperature``, ``max_tokens`` and ``timeout``. Unrecognized instance
    fields are preserved under ``extra`` and reported as migration fallbacks.
    """
    name: str = ""
    type: str = ""
    enabled: bool = True
    endpoint: str = ""
    model: str = ""
    keys: list[str] = field(default_factory=list, repr=False)
    options: dict = field(default_factory=dict, repr=False)
    extra: dict = field(default_factory=dict, repr=False)

    @property
    def id(self) -> str:
        return self.name

    @property
    def api_key(self) -> str:
        return str(self.keys[0]) if self.keys else ""

    @property
    def provider_type(self) -> str:
        return self.type

    def clone(self) -> ProviderConfig:
        return ProviderConfig(
            name=self.name,
            type=self.type,
            enabled=bool(self.enabled),
            endpoint=self.endpoint,
            model=self.model,
            keys=[str(k) for k in (self.keys or [])],
            options=copy.deepcopy(self.options or {}),
            extra=copy.deepcopy(self.extra or {}),
        )

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "type": self.type,
            "enabled": bool(self.enabled),
            "endpoint": self.endpoint,
            "model": self.model,
            "keys": list(self.keys or []),
            "options": copy.deepcopy(self.options or {}),
            "extra": copy.deepcopy(self.extra or {}),
        }

    def safe_dict(self) -> dict:
        """Serialize for diagnostics/status without credential values."""
        return {
            "name": self.name,
            "type": self.type,
            "enabled": bool(self.enabled),
            "endpoint": self.endpoint,
            "model": self.model,
            "key_count": len(self.keys or []),
            "options": _strip_provider_secrets(self.options or {}),
        }

    def __repr__(self) -> str:
        # Never leak keys or option secrets through logs/tracebacks.
        return (f"ProviderConfig(name={self.name!r}, type={self.type!r}, "
                f"enabled={self.enabled!r}, endpoint={self.endpoint!r}, "
                f"model={self.model!r}, keys={len(self.keys or [])}x, "
                f"options={sorted(str(k) for k in (self.options or {}))})")


# Backwards-friendly alias for callers that prefer the word "instance".
ProviderInstance = ProviderConfig


def _collapse_legacy_provider_name(name: str) -> str:
    """Collapse legacy ollama aliases the same way _migrate_providers does."""
    raw = str(name or "").strip()
    nl = raw.lower()
    if nl in ("ollama-milmmt", "milmmt", "ollama-generic") or nl.startswith("ollama:"):
        return "ollama"
    return raw


def _parse_legacy_provider_name(name: str) -> tuple[str, str, str]:
    """Return for a legacy name."""
    raw = str(name or "").strip()
    low = raw.lower()
    if low.startswith("ollama:"):
        suffix = raw.split(":", 1)[1].strip()
        return "ollama", suffix, "ollama"
    if low.startswith(("llm:", "openai-compat:")):
        suffix = raw.split(":", 1)[1].strip()
        return "openai-compat", suffix, "openai-compat"
    if low in ("milmmt",):
        return "ollama-milmmt", "", "milmmt"
    if low in ("translategemma",):
        return "ollama-translategemma", "", "translategemma"
    if low in ("llama.cpp", "llama-cpp", "llama_cpp"):
        return "llamacpp", "", "llamacpp"
    if low in _PROVIDER_KNOWN_TYPES:
        return low, "", low
    return raw, "", raw


def _collect_provider_keys(raw_keys, raw_single, raw_multi,
                           warnings: list[str] | None = None) -> list[str]:
    """Parse a provider's keys from list/string fields without losing order."""
    out: list[str] = []

    def add(value):
        if value is None:
            return
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return
            # Allow newline/comma-separated convenience lists while keeping
            # ordinary single keys intact.
            parts = [p.strip() for p in text.replace("\r", "\n").split("\n") if p.strip()]
            for part in parts:
                if "," in part:
                    for sub in part.split(","):
                        sub = sub.strip()
                        if sub and sub not in out:
                            out.append(sub)
                elif part not in out:
                    out.append(part)
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                if isinstance(item, str):
                    text = item.strip()
                    if text and text not in out:
                        out.append(text)
                elif item is None:
                    continue
                elif isinstance(item, (int, float, bool)):
                    text = str(item).strip()
                    if text and text not in out:
                        out.append(text)
                elif warnings is not None:
                    warnings.append(
                        "provider instance: ignored malformed key entry")
            return
        if warnings is not None:
            warnings.append("provider instance: ignored non-list keys value")

    add(raw_keys)
    add(raw_single)
    add(raw_multi)
    return out


def normalize_provider_instances(raw, *, warnings: list[str] | None = None) -> list[ProviderConfig]:
    """Validate and normalize provider instances, preserving unknown data.

    Accepts ProviderConfig objects or plain dicts. Unknown dict fields are kept
    under ``extra`` and reported in ``warnings``; duplicate names are made
    unique deterministically; unknown types are preserved so the chain can
    report an actionable per-instance error instead of dropping configuration.
    """
    warnings = warnings if warnings is not None else []
    if raw is None:
        return []
    if isinstance(raw, (ProviderConfig, dict)):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        warnings.append("providers: expected a list; ignoring malformed value")
        return []

    out: list[ProviderConfig] = []
    used: set[str] = set()
    for index, item in enumerate(raw):
        if isinstance(item, ProviderConfig):
            data = item.to_dict()
        elif isinstance(item, dict):
            data = copy.deepcopy(item)
        else:
            warnings.append(
                f"providers[{index}]: unsupported entry type {type(item).__name__}; ignored")
            continue

        name = data.get("name")
        if name in (None, ""):
            name = data.get("id")
        type_raw = data.get("type")
        if type_raw in (None, ""):
            type_raw = data.get("provider")
        if name in (None, ""):
            name = type_raw
        if type_raw in (None, ""):
            type_raw = name
        name = str(name or "").strip()
        type_raw = str(type_raw or "").strip()
        disp_name = name or f"providers[{index}]"

        known = {"name", "id", "type", "provider", "enabled", "endpoint",
                 "host", "base_url", "model", "keys", "api_key",
                 "api_keys", "options", "extra"}
        unknown = sorted(k for k in data if k not in known)
        extra: dict = {}
        if "extra" in data:
            raw_extra = data.get("extra")
            if isinstance(raw_extra, dict):
                extra = copy.deepcopy(raw_extra)
                for extra_key in sorted(extra):
                    if str(extra_key) == "legacy_options":
                        warnings.append(
                            f"provider instance {disp_name!r}: preserved malformed options "
                            "in extra.legacy_options fallback")
                    elif str(extra_key) == "legacy_extra":
                        warnings.append(
                            f"provider instance {disp_name!r}: preserved malformed extra "
                            "in extra.legacy_extra fallback")
                    else:
                        warnings.append(
                            f"provider instance {disp_name!r}: preserved legacy/unknown field "
                            f"{str(extra_key)!r} in extra fallback")
            else:
                extra["legacy_extra"] = copy.deepcopy(raw_extra)
                warnings.append(
                    f"provider instance {disp_name!r}: extra is not an object; "
                    "preserved raw value in extra.legacy_extra fallback")
        for key in unknown:
            extra[str(key)] = copy.deepcopy(data.get(key))
        if unknown:
            warnings.append(
                f"provider instance {disp_name!r}: unknown field(s) "
                + ", ".join(repr(str(k)) for k in unknown)
                + " preserved in extra fallback")

        endpoint = data.get("endpoint")
        if endpoint in (None, ""):
            endpoint = data.get("host")
        if endpoint in (None, ""):
            endpoint = data.get("base_url")
        endpoint = str(endpoint or "").strip()
        model = str(data.get("model") or "").strip()

        enabled_raw = data.get("enabled", True)
        enabled = _opt_bool(enabled_raw)
        if enabled is None:
            warnings.append(
                f"provider instance {disp_name!r}: invalid enabled value; defaulting to enabled")
            enabled = True

        keys = _collect_provider_keys(
            data.get("keys"), data.get("api_key"), data.get("api_keys"),
            warnings)

        options_raw = data.get("options", {})
        options: dict = {}
        if isinstance(options_raw, dict):
            options = _json_safe(options_raw)
        elif "options" in data:
            warnings.append(
                f"provider instance {disp_name!r}: options is not an object; "
                "preserved in extra.legacy_options fallback")
            extra.setdefault("legacy_options", _json_safe(options_raw))

        # Canonicalize legacy type aliases while preserving the model suffix.
        low = type_raw.lower()
        if low.startswith("ollama:"):
            suffix = type_raw.split(":", 1)[1].strip()
            if suffix and not model:
                model = suffix
            ptype = "ollama"
        elif low.startswith(("llm:", "openai-compat:")):
            suffix = type_raw.split(":", 1)[1].strip()
            if suffix and not model:
                model = suffix
            ptype = "openai-compat"
        elif low in ("llama.cpp", "llama-cpp", "llama_cpp"):
            ptype = "llamacpp"
        elif low in _PROVIDER_KNOWN_TYPES:
            ptype = low
        elif low.startswith(_PLUGIN_PROVIDER_PREFIX):
            # Plugin types are resolved lazily by plugins.py; preserve the
            # plugin/translator ids exactly for case-sensitive filenames.
            ptype = type_raw.strip()
        elif not type_raw:
            ptype = ""
        else:
            ptype = type_raw

        if not name:
            base_name = ptype or f"provider-{index + 1}"
            name = base_name
            warnings.append(
                f"providers[{index}]: missing name; using {name!r}")
        if not ptype:
            warnings.append(
                f"provider instance {name!r}: missing type; legacy fallback will report it as unsupported")

        base = name
        n = 2
        while name in used:
            name = f"{base}-{n}"
            n += 1
        if name != base:
            warnings.append(
                f"provider instance: duplicate name {base!r}; renamed to {name!r} without dropping data")
        used.add(name)

        if ptype and not _is_known_provider_type(ptype):
            # "ollama:*" / "llm:*" were canonicalized above, so only truly
            # unknown types land here.
            warnings.append(
                f"provider instance {name!r}: unknown provider type {ptype!r}; "
                "preserved as a legacy fallback that reports an actionable error when used")

        out.append(ProviderConfig(
            name=name,
            type=ptype,
            enabled=bool(enabled),
            endpoint=endpoint,
            model=model,
            keys=keys,
            options=options,
            extra=extra,
        ))
    return out


def _flat_get(source, key: str, default=None):
    if isinstance(source, dict):
        return source.get(key, default)
    return getattr(source, key, default)


def _flat_provider_snapshot(source) -> dict:
    """Capture legacy flat provider fields for edit detection/coherence."""
    translators_raw = _flat_get(source, "translators", []) or []
    if isinstance(translators_raw, str):
        translators = [s.strip() for s in translators_raw.split(",") if s.strip()]
    else:
        translators = [str(n).strip() for n in translators_raw if str(n).strip()]
    try:
        num_predict = int(_flat_get(source, "ollama_num_predict", 512) or 512)
    except (TypeError, ValueError):
        num_predict = 512
    try:
        raw_ngl = _flat_get(source, "llamacpp_gpu_layers", -1)
        gpu_layers = -1 if raw_ngl in (None, "") else int(raw_ngl)
    except (TypeError, ValueError):
        gpu_layers = -1
    try:
        ctx_size = int(_flat_get(source, "llamacpp_ctx_size", 4096) or 4096)
    except (TypeError, ValueError):
        ctx_size = 4096
    try:
        threads = int(_flat_get(source, "llamacpp_threads", 0) or 0)
    except (TypeError, ValueError):
        threads = 0
    managed_raw = _opt_bool(_flat_get(source, "llamacpp_managed", True))
    return {
        "translators": translators,
        "ollama_host": str(_flat_get(source, "ollama_host", "") or ""),
        "ollama_model": str(_flat_get(source, "ollama_model", "") or ""),
        "ollama_num_predict": num_predict,
        "llamacpp_managed": True if managed_raw is None else bool(managed_raw),
        "llamacpp_binary": str(_flat_get(source, "llamacpp_binary", "") or ""),
        "llamacpp_host": str(_flat_get(source, "llamacpp_host", "") or ""),
        "llamacpp_model_path": str(_flat_get(source, "llamacpp_model_path", "") or ""),
        "llamacpp_model": str(_flat_get(source, "llamacpp_model", "") or ""),
        "llamacpp_gpu_layers": gpu_layers,
        "llamacpp_ctx_size": ctx_size,
        "llamacpp_threads": threads,
        "deepl_api_key": str(_flat_get(source, "deepl_api_key", "") or ""),
        "openai_endpoint": str(_flat_get(source, "openai_endpoint", "") or ""),
        "openai_api_key": str(_flat_get(source, "openai_api_key", "") or ""),
        "openai_model": str(_flat_get(source, "openai_model", "") or ""),
        "libre_host": str(_flat_get(source, "libre_host", "") or ""),
        "lingva_host": str(_flat_get(source, "lingva_host", "") or ""),
        "llm_system_prompt": str(_flat_get(source, "llm_system_prompt", "") or ""),
    }


def _legacy_provider_instance_for_name(
    collapsed_name: str,
    raw_names: list[str] | None,
    flat,
    warnings: list[str] | None = None,
) -> ProviderConfig:
    """Build one provider instance from legacy flat fields and a name list."""
    name = str(collapsed_name or "").strip()
    raws = [str(r).strip() for r in (raw_names or []) if str(r).strip()]
    parsed = [_parse_legacy_provider_name(r) for r in raws]
    if parsed:
        ptype, model_override, _provided = parsed[0]
    else:
        ptype, model_override, _provided = _parse_legacy_provider_name(name)
    for _candidate_type, candidate_model, _ in parsed[1:]:
        if candidate_model and not model_override:
            model_override = candidate_model
    low_type = ptype.lower()
    endpoint = ""
    model = ""
    keys: list[str] = []
    options: dict = {}
    system_prompt = str(_flat_get(flat, "llm_system_prompt", "") or "")
    if low_type in _PROVIDER_OLLAMA_TYPES:
        endpoint = str(_flat_get(flat, "ollama_host", "") or "")
        model = model_override or str(_flat_get(flat, "ollama_model", "") or "")
        try:
            num_predict = int(_flat_get(flat, "ollama_num_predict", 512) or 512)
        except (TypeError, ValueError):
            num_predict = 512
        options["num_predict"] = num_predict
        if system_prompt:
            options["system_prompt"] = system_prompt
    elif low_type in _PROVIDER_LLAMACPP_TYPES:
        endpoint = str(_flat_get(flat, "llamacpp_host", "") or "")
        model = model_override or str(_flat_get(flat, "llamacpp_model", "") or "")
        managed_val = _opt_bool(_flat_get(flat, "llamacpp_managed", True))
        options["managed"] = True if managed_val is None else bool(managed_val)
        binary = str(_flat_get(flat, "llamacpp_binary", "") or "")
        if binary:
            options["binary"] = binary
        model_path = str(_flat_get(flat, "llamacpp_model_path", "") or "")
        if model_path:
            options["model_path"] = model_path
        try:
            raw_ngl = _flat_get(flat, "llamacpp_gpu_layers", -1)
            options["gpu_layers"] = -1 if raw_ngl in (None, "") else int(raw_ngl)
        except (TypeError, ValueError):
            options["gpu_layers"] = -1
        try:
            options["ctx_size"] = int(_flat_get(flat, "llamacpp_ctx_size", 4096) or 4096)
        except (TypeError, ValueError):
            options["ctx_size"] = 4096
        try:
            options["threads"] = int(_flat_get(flat, "llamacpp_threads", 0) or 0)
        except (TypeError, ValueError):
            options["threads"] = 0
        if system_prompt:
            options["system_prompt"] = system_prompt
    elif low_type == "deepl":
        key = str(_flat_get(flat, "deepl_api_key", "") or "")
        if key:
            keys = [key]
    elif low_type in _PROVIDER_OPENAI_TYPES:
        endpoint = str(_flat_get(flat, "openai_endpoint", "") or "")
        model = model_override or str(_flat_get(flat, "openai_model", "") or "")
        key = str(_flat_get(flat, "openai_api_key", "") or "")
        if key:
            keys = [key]
        if system_prompt:
            options["system_prompt"] = system_prompt
    elif low_type == "libre":
        endpoint = str(_flat_get(flat, "libre_host", "") or "")
    elif low_type == "lingva":
        endpoint = str(_flat_get(flat, "lingva_host", "") or "")

    if low_type and not _is_known_provider_type(ptype) and warnings is not None:
        warnings.append(
            f"provider instance {name!r}: unknown provider type {ptype!r}; "
            "preserved as a legacy fallback that reports an actionable error when used")
    return ProviderConfig(
        name=name,
        type=ptype,
        enabled=True,
        endpoint=endpoint,
        model=model,
        keys=keys,
        options=options,
    )


def providers_from_legacy(raw_names, flat, *, warnings: list[str] | None = None) -> list[ProviderConfig]:
    """Migrate legacy translator names + flat fields into ordered instances."""
    warnings = warnings if warnings is not None else []
    if isinstance(raw_names, str):
        raw_list = [s.strip() for s in raw_names.split(",") if s.strip()]
    else:
        raw_list = [str(n).strip() for n in (raw_names or []) if str(n).strip()]
    collapsed = _migrate_providers(raw_list)
    grouped: dict[str, list[str]] = {}
    for raw in raw_list:
        key = _collapse_legacy_provider_name(raw)
        grouped.setdefault(key, []).append(raw)
    out: list[ProviderConfig] = []
    for name in collapsed:
        raws = grouped.get(name, [])
        # For case-preserved unknown names the dict key matches; fallback to
        # the collapsed name itself so empty lists still produce google.
        if not raws:
            raws = [name]
        out.append(_legacy_provider_instance_for_name(name, raws, flat, warnings))
    return out


def _instance_type_lower(provider: ProviderConfig) -> str:
    return str(provider.type or "").strip().lower()


def _select_legacy_targets(providers: list[ProviderConfig], types: set[str],
                           preferred_names: set[str] = frozenset(),
                           prefixes: tuple[str, ...] = ()) -> list[ProviderConfig]:
    candidates = [p for p in providers if _instance_type_lower(p) in types]
    if not candidates:
        return []
    preferred = []
    for p in candidates:
        name_l = p.name.lower()
        if name_l in preferred_names or (prefixes and name_l.startswith(prefixes)):
            preferred.append(p)
    if preferred:
        return preferred
    if len(candidates) == 1:
        return candidates
    return []


def _project_flat_from_providers(cfg, providers: list[ProviderConfig]) -> None:
    """Synchronize legacy flat fields and translators from provider instances."""
    cfg.translators = [p.name for p in providers if p.enabled]

    ollama = _select_legacy_targets(
        providers, _PROVIDER_OLLAMA_TYPES, {"ollama"}, ("ollama:",))
    if ollama:
        p = ollama[0]
        cfg.ollama_host = p.endpoint or "http://127.0.0.1:11434"
        cfg.ollama_model = p.model
        if "num_predict" in (p.options or {}):
            try:
                cfg.ollama_num_predict = int(p.options.get("num_predict"))
            except (TypeError, ValueError):
                pass

    llamacpp = _select_legacy_targets(
        providers, _PROVIDER_LLAMACPP_TYPES, {"llamacpp"})
    if llamacpp:
        p = llamacpp[0]
        opts = p.options or {}
        cfg.llamacpp_host = p.endpoint or "http://127.0.0.1:8080"
        cfg.llamacpp_model = p.model
        if "managed" in opts:
            parsed_managed = _opt_bool(opts.get("managed"))
            if parsed_managed is not None:
                cfg.llamacpp_managed = bool(parsed_managed)
        if "binary" in opts:
            cfg.llamacpp_binary = str(opts.get("binary") or "")
        if "model_path" in opts:
            cfg.llamacpp_model_path = str(opts.get("model_path") or "")
        if "gpu_layers" in opts:
            try:
                cfg.llamacpp_gpu_layers = int(opts.get("gpu_layers"))
            except (TypeError, ValueError):
                pass
        if "ctx_size" in opts:
            try:
                cfg.llamacpp_ctx_size = int(opts.get("ctx_size"))
            except (TypeError, ValueError):
                pass
        if "threads" in opts:
            try:
                cfg.llamacpp_threads = int(opts.get("threads"))
            except (TypeError, ValueError):
                pass

    deepl = _select_legacy_targets(providers, {"deepl"}, {"deepl"})
    if deepl:
        cfg.deepl_api_key = str(deepl[0].keys[0]) if deepl[0].keys else ""

    openai = _select_legacy_targets(
        providers, _PROVIDER_OPENAI_TYPES, {"openai-compat"}, ("llm:",))
    if openai:
        p = openai[0]
        cfg.openai_endpoint = p.endpoint or "https://api.openai.com/v1"
        cfg.openai_api_key = str(p.keys[0]) if p.keys else ""
        cfg.openai_model = p.model

    libre = _select_legacy_targets(providers, {"libre"}, {"libre"})
    if libre:
        cfg.libre_host = libre[0].endpoint or "http://127.0.0.1:5000"

    lingva = _select_legacy_targets(providers, {"lingva"}, {"lingva"})
    if lingva:
        cfg.lingva_host = lingva[0].endpoint or "https://lingva.ml"

    llm_targets = _select_legacy_targets(
        providers, _PROVIDER_OLLAMA_TYPES | _PROVIDER_LLAMACPP_TYPES | _PROVIDER_OPENAI_TYPES,
        {"ollama", "llamacpp", "openai-compat"}, ("ollama:", "llm:"))
    for p in llm_targets:
        if "system_prompt" in (p.options or {}):
            cfg.llm_system_prompt = str(p.options.get("system_prompt") or "")
            break


def _reconcile_providers_with_flat(
    providers: list[ProviderConfig],
    old_flat: dict,
    new_flat: dict,
    *,
    warnings: list[str] | None = None,
) -> list[ProviderConfig]:
    """Apply legacy flat-field/translator-list edits to provider instances."""
    warnings = warnings if warnings is not None else []
    result = [p.clone() for p in providers]

    old_translators = list(old_flat.get("translators") or [])
    new_translators = list(new_flat.get("translators") or [])
    desired_providers: list[ProviderConfig] = []
    if new_translators != old_translators:
        desired_ids: list[int] = []
        for raw in new_translators:
            raw_s = str(raw or "").strip()
            if not raw_s:
                continue
            collapsed = _collapse_legacy_provider_name(raw_s)
            existing = None
            for p in result:
                if p.name == raw_s or p.name == collapsed or p.name.lower() == raw_s.lower():
                    existing = p
                    break
            created = False
            if existing is None:
                existing = _legacy_provider_instance_for_name(
                    collapsed, [raw_s], new_flat, warnings)
                # Keep unique names if a new legacy name collides with an
                # existing differently-cased instance.
                used = {p.name for p in result}
                if existing.name in used:
                    base = existing.name
                    n = 2
                    while existing.name in used:
                        existing.name = f"{base}-{n}"
                        n += 1
                result.append(existing)
                created = True
            existing.enabled = True
            raw_low = raw_s.lower()
            if raw_low.startswith("ollama:"):
                suffix = raw_s.split(":", 1)[1].strip()
                if suffix and (created or existing.name.lower() in ("ollama", collapsed.lower())):
                    existing.model = suffix
            elif raw_low.startswith("llm:"):
                suffix = raw_s.split(":", 1)[1].strip()
                if suffix and (created or not existing.model):
                    existing.model = suffix
            if id(existing) not in desired_ids:
                desired_ids.append(id(existing))
        # Preserve unmentioned instances as disabled rather than dropping them.
        wanted = {id(p) for p in result if id(p) in desired_ids}
        for p in result:
            if id(p) not in wanted:
                p.enabled = False
        by_id = {id(p): p for p in result}
        desired_providers = [by_id[i] for i in desired_ids if i in by_id]

    changed_fields = [
        k for k in _PROVIDER_FLAT_FIELDS
        if k != "translators" and old_flat.get(k) != new_flat.get(k)
    ]
    if changed_fields:
        # Ensure order is at least the translator order when it also changed.
        ordered = desired_providers + [p for p in result if p not in desired_providers]

        if "deepl_api_key" in changed_fields:
            targets = _select_legacy_targets(ordered, {"deepl"}, {"deepl"})
            if not targets:
                warnings.append(
                    "legacy setting 'deepl_api_key' changed but no unambiguous DeepL instance exists; "
                    "legacy value preserved until a DeepL instance is selected")
            for p in targets:
                val = str(new_flat.get("deepl_api_key") or "")
                p.keys = [val] if val else []

        if "openai_endpoint" in changed_fields or "openai_api_key" in changed_fields or "openai_model" in changed_fields:
            targets = _select_legacy_targets(
                ordered, _PROVIDER_OPENAI_TYPES, {"openai-compat"}, ("llm:",))
            if not targets:
                warnings.append(
                    "legacy OpenAI-compatible setting changed but no unambiguous instance exists; "
                    "legacy value preserved until an instance is selected")
            for p in targets:
                if "openai_endpoint" in changed_fields:
                    p.endpoint = str(new_flat.get("openai_endpoint") or "")
                if "openai_api_key" in changed_fields:
                    val = str(new_flat.get("openai_api_key") or "")
                    p.keys = [val] if val else []
                if "openai_model" in changed_fields and not p.name.lower().startswith("llm:"):
                    p.model = str(new_flat.get("openai_model") or "")

        if "ollama_host" in changed_fields or "ollama_model" in changed_fields or "ollama_num_predict" in changed_fields:
            targets = _select_legacy_targets(
                ordered, _PROVIDER_OLLAMA_TYPES, {"ollama"}, ("ollama:",))
            if not targets:
                warnings.append(
                    "legacy Ollama setting changed but no unambiguous Ollama instance exists; "
                    "legacy value preserved until an instance is selected")
            for p in targets:
                if "ollama_host" in changed_fields:
                    p.endpoint = str(new_flat.get("ollama_host") or "")
                if "ollama_model" in changed_fields:
                    p.model = str(new_flat.get("ollama_model") or "")
                if "ollama_num_predict" in changed_fields:
                    try:
                        p.options["num_predict"] = int(new_flat.get("ollama_num_predict") or 512)
                    except (TypeError, ValueError):
                        pass

        llamacpp_flat_keys = (
            "llamacpp_managed", "llamacpp_binary", "llamacpp_host",
            "llamacpp_model_path", "llamacpp_model", "llamacpp_gpu_layers",
            "llamacpp_ctx_size", "llamacpp_threads",
        )
        if any(k in changed_fields for k in llamacpp_flat_keys):
            targets = _select_legacy_targets(
                ordered, _PROVIDER_LLAMACPP_TYPES, {"llamacpp"})
            if not targets:
                warnings.append(
                    "legacy llama.cpp setting changed but no unambiguous llamacpp instance exists; "
                    "legacy value preserved until a llamacpp instance is selected")
            for p in targets:
                if "llamacpp_host" in changed_fields:
                    p.endpoint = str(new_flat.get("llamacpp_host") or "")
                if "llamacpp_model" in changed_fields:
                    p.model = str(new_flat.get("llamacpp_model") or "")
                if "llamacpp_managed" in changed_fields:
                    p.options["managed"] = bool(new_flat.get("llamacpp_managed", True))
                if "llamacpp_binary" in changed_fields:
                    val = str(new_flat.get("llamacpp_binary") or "")
                    if val:
                        p.options["binary"] = val
                    else:
                        p.options.pop("binary", None)
                if "llamacpp_model_path" in changed_fields:
                    val = str(new_flat.get("llamacpp_model_path") or "")
                    if val:
                        p.options["model_path"] = val
                    else:
                        p.options.pop("model_path", None)
                if "llamacpp_gpu_layers" in changed_fields:
                    try:
                        p.options["gpu_layers"] = int(new_flat.get("llamacpp_gpu_layers", -1))
                    except (TypeError, ValueError):
                        pass
                if "llamacpp_ctx_size" in changed_fields:
                    try:
                        p.options["ctx_size"] = int(new_flat.get("llamacpp_ctx_size") or 4096)
                    except (TypeError, ValueError):
                        pass
                if "llamacpp_threads" in changed_fields:
                    try:
                        p.options["threads"] = int(new_flat.get("llamacpp_threads") or 0)
                    except (TypeError, ValueError):
                        pass

        if "libre_host" in changed_fields:
            targets = _select_legacy_targets(ordered, {"libre"}, {"libre"})
            if not targets:
                warnings.append(
                    "legacy setting 'libre_host' changed but no unambiguous LibreTranslate instance exists; "
                    "legacy value preserved until an instance is selected")
            for p in targets:
                p.endpoint = str(new_flat.get("libre_host") or "")

        if "lingva_host" in changed_fields:
            targets = _select_legacy_targets(ordered, {"lingva"}, {"lingva"})
            if not targets:
                warnings.append(
                    "legacy setting 'lingva_host' changed but no unambiguous Lingva instance exists; "
                    "legacy value preserved until an instance is selected")
            for p in targets:
                p.endpoint = str(new_flat.get("lingva_host") or "")

        if "llm_system_prompt" in changed_fields:
            targets = _select_legacy_targets(
                ordered, _PROVIDER_OLLAMA_TYPES | _PROVIDER_LLAMACPP_TYPES | _PROVIDER_OPENAI_TYPES,
                {"ollama", "llamacpp", "openai-compat"}, ("ollama:", "llm:"))
            if not targets:
                warnings.append(
                    "legacy setting 'llm_system_prompt' changed but no unambiguous LLM instance exists; "
                    "legacy value preserved until an instance is selected")
            val = str(new_flat.get("llm_system_prompt") or "")
            for p in targets:
                if val:
                    p.options["system_prompt"] = val
                else:
                    p.options.pop("system_prompt", None)

    if desired_providers:
        desired_ids = {id(p) for p in desired_providers}
        rest = [p for p in result if p.enabled and id(p) not in desired_ids]
        # Build final ordering: desired enabled order, then any remaining
        # enabled instances in prior order, then disabled instances.
        disabled = [p for p in result if not p.enabled]
        final: list[ProviderConfig] = []
        seen: set[int] = set()
        for p in desired_providers + rest + disabled:
            if id(p) not in seen:
                seen.add(id(p))
                final.append(p)
        return final
    return result


def _migrate_providers(names: list[str]) -> list[str]:
    """Collapse legacy ollama names to the single "ollama" provider."""
    out: list[str] = []
    for n in names or []:
        nl = str(n).strip().lower()
        if nl in ("ollama-milmmt", "milmmt", "ollama-generic") or nl.startswith("ollama:"):
            nl = "ollama"
        else:
            nl = str(n).strip()
        if nl and nl not in out:
            out.append(nl)
    return out or ["google"]
