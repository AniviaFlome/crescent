"""Config JSON coercion, mode/Anki canonicalizers and text rule parsers."""
from __future__ import annotations

import math


def _clamp01(value, default: float) -> float:
    """Clamp a threshold to 0.0..1.0, falling back to `default` on garbage."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, v))


# Legacy mode ids stored by older Crescent configs; Luna's ids are canonical.
_MODE_ALIASES = {"periodic": "period", "image_update": "analysis"}


def _canon_mode(value: str) -> str:
    mode = str(value or "").strip().lower()
    return _MODE_ALIASES.get(mode, mode)


def _normalize_anki_tags(value) -> list[str]:
    """Return a clean, ordered, case-insensitively deduplicated tag list."""
    if value is None:
        return ["crescent"]
    if isinstance(value, str):
        raw = value.split(",")
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        return ["crescent"]
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        tag = str(item or "").strip()
        if not tag:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(tag)
    return out


def _canon_anki_context_content(value) -> str:
    raw = str(value or "").strip().lower()
    aliases = {
        "sentence": "sentence",
        "context": "context",
        "both": "both",
        "all": "both",
        "context+sentence": "both",
        "sentence+context": "both",
    }
    return aliases.get(raw, "both")


def _canon_anki_duplicate_policy(value) -> str:
    raw = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if raw in ("allow", "allow_duplicate", "allow_duplicates", "duplicate"):
        return "allow"
    return "prevent"


def _normalize_anki_config(cfg) -> None:
    cfg.anki_host = (str(getattr(cfg, "anki_host", "") or "").strip()
                     or "http://127.0.0.1:8765")
    cfg.anki_deck = (str(getattr(cfg, "anki_deck", "") or "").strip()
                     or "Default")
    cfg.anki_model = (str(getattr(cfg, "anki_model", "") or "").strip()
                      or "Basic")
    cfg.anki_front_field = (
        str(getattr(cfg, "anki_front_field", "") or "").strip() or "Front")
    cfg.anki_back_field = (
        str(getattr(cfg, "anki_back_field", "") or "").strip() or "Back")
    cfg.anki_context_field = (
        str(getattr(cfg, "anki_context_field", "") or "").strip() or "Context")
    if cfg.anki_front_field.casefold() == cfg.anki_back_field.casefold():
        cfg.anki_back_field = "Back"
    cfg.anki_tags = _normalize_anki_tags(getattr(cfg, "anki_tags", None))
    cfg.anki_context_enabled = bool(getattr(cfg, "anki_context_enabled", False))
    cfg.anki_context_content = _canon_anki_context_content(
        getattr(cfg, "anki_context_content", "both"))
    cfg.anki_duplicate_policy = _canon_anki_duplicate_policy(
        getattr(cfg, "anki_duplicate_policy", "prevent"))


_INVALID_CONFIG_VALUE = object()


def _coerce_config_value(default, value):
    """Coerce one AppConfig field value, returning sentinel when invalid.

    Shared by ``AppConfig.load`` and ``AppConfig.from_dict`` so both paths
    accept/reject the same JSON shapes.
    """
    if isinstance(default, bool):
        parsed = _opt_bool(value)
        return _INVALID_CONFIG_VALUE if parsed is None else parsed
    if isinstance(default, int):
        if isinstance(value, bool):
            return _INVALID_CONFIG_VALUE
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return _INVALID_CONFIG_VALUE
    if isinstance(default, float):
        if isinstance(value, bool):
            return _INVALID_CONFIG_VALUE
        try:
            result = float(value)
        except (TypeError, ValueError, OverflowError):
            return _INVALID_CONFIG_VALUE
        return result if math.isfinite(result) else _INVALID_CONFIG_VALUE
    if isinstance(default, list):
        if isinstance(value, str):
            return [s.strip() for s in value.split(",") if s.strip()]
        if not isinstance(value, list):
            return _INVALID_CONFIG_VALUE
        return [str(x) for x in value]
    if isinstance(default, str):
        return value if isinstance(value, str) else _INVALID_CONFIG_VALUE
    return _INVALID_CONFIG_VALUE


def _opt_int(value) -> int | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        number = float(value)
        if not math.isfinite(number):
            return None
        return int(number)
    except (TypeError, ValueError, OverflowError):
        return None


def _opt_float(value) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _opt_bool(value) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return bool(value)
    if not isinstance(value, str):
        return None
    s = value.strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return None


def _bool_or(value, default: bool) -> bool:
    parsed = _opt_bool(value)
    return default if parsed is None else parsed


def parse_glossary(text: str | None) -> list[dict]:
    """Parse newline-separated 'source = target' / 'source -> target' lines."""
    out: list[dict] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        sep = next((s for s in ("->", "=>", "=", "\t") if s in line), None)
        if sep is None:
            continue
        left, right = line.split(sep, 1)
        src, dst = left.strip(), right.strip()
        if src and dst:
            out.append({"src": src, "dst": dst})
    return out


def parse_replace_rules(text: str | None) -> list:
    """Parse newline-separated 'find => replace' rules."""
    from ..textprocess import ReplaceRule
    rules: list[ReplaceRule] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        sep = next((s for s in ("=>", "->", "=", "\t") if s in line), None)
        if sep is None:
            continue
        left, right = line.split(sep, 1)
        pattern = left.strip()
        replacement = right.strip()
        if not pattern:
            continue
        is_regex = False
        if pattern.startswith("re:"):
            is_regex = True
            pattern = pattern[3:].strip()
        if pattern:
            rules.append(ReplaceRule(pattern=pattern, replacement=replacement, regex=is_regex))
    return rules
