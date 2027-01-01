"""Structured rotating logging and redacted diagnostics export.

Logs live under ``$XDG_STATE_HOME/crescent/logs``. The diagnostics archive contains only whitelisted,
redacted data: capability text, versions, a safe config summary, and capped
recent logs. It never includes API keys, clipboard contents, history/capture
text, screenshots, raw environment dumps, or window titles.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import re
import sys
import tempfile
import threading
import zipfile
from dataclasses import fields, is_dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from .config import (
    _SECRET_FIELDS,
    AppConfig,
    _is_provider_secret_key,
)

DEFAULT_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_BACKUP_COUNT = 3
_LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s %(message)s"
_GENERATED_ATTR = "_crescent_hook"

# Fields safe to include in a diagnostics archive.  Everything else is omitted.
_SAFE_CONFIG_KEYS = (
    "theme",
    "accent",
    "locale",
    "src_lang",
    "dst_lang",
    "auto_detect_lang",
    "capture_backend",
    "ocr_engine",
    "ocr_color_mode",
    "ocr_auto_mode",
    "ocr_rec_model",
    "ocr_vertical_text",
    "interval_ms",
    "fast_tick_ms",
    "ocr_text_diff",
    "overlay_anchor",
    "overlay_mode",
    "overlay_show_edges",
    "overlay_click_through",
    "tts_engine",
    "tts_target",
    "anki_deck",
    "anki_model",
    "anki_front_field",
    "anki_back_field",
    "anki_tags",
    "anki_context_enabled",
    "anki_context_field",
    "anki_context_content",
    "anki_duplicate_policy",
    "dict_source",
    "dict_jmdict_path",
    "dict_online_fallback",
    "dict_tokenizer",
    "network_enabled",
    "start_minimized",
    "close_to_tray",
    "onboarding_done",
    "onboarding_step",
    "onboarding_completed",
    "onboarding_skipped",
    "onboarding_wizard_version",
    "context_lines",
    "translators",
    "providers",
    "provider_diagnostics",
    "enabled_plugins",
)

_SECRET_PATTERNS = (
    (re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{10,}"), "[REDACTED]"),
    (re.compile(r"(?i)([?&](?:key|api_key|token|access_token)=)[^&\s]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^\s,;\"']+"), r"\1[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{16,}\b"), "[REDACTED]"),
)


# ---------------------------------------------------------------------------
# Directory / logging setup
# ---------------------------------------------------------------------------

def state_log_dir() -> Path:
    """Return the primary log directory."""
    xdg = (os.environ.get("XDG_STATE_HOME") or "").strip()
    if xdg:
        return Path(xdg) / "crescent" / "logs"
    return Path.home() / ".local" / "state" / "crescent" / "logs"


def _harden_log_dir(path: Path) -> None:
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        _harden_log_dir(path)
        fd, probe = tempfile.mkstemp(prefix=".write-test-", dir=str(path))
        os.close(fd)
        os.unlink(probe)
        return True
    except OSError:
        return False


def ensure_log_dir(log_dir: Path | str | None = None) -> Path:
    """Resolve a writable log directory, with safe fallbacks."""
    if log_dir is not None:
        p = Path(log_dir)
        p.mkdir(parents=True, exist_ok=True)
        _harden_log_dir(p)
        return p
    primary = state_log_dir()
    if _dir_writable(primary):
        return primary
    fallback = Path.home() / ".local" / "state" / "crescent" / "logs"
    if _dir_writable(fallback):
        return fallback
    return Path(tempfile.mkdtemp(prefix="crescent-logs-"))


def setup_logging(
    *,
    log_dir: Path | str | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
    backup_count: int = DEFAULT_BACKUP_COUNT,
    logger_name: str = "crescent",
) -> Path:
    """Attach a rotating file handler to the Crescent logger.

    Returns the resolved log file path.  Repeated calls replace the prior
    rotating handler rather than duplicating lines.
    """
    directory = ensure_log_dir(log_dir)
    log_file = directory / "crescent.log"
    logger = logging.getLogger(logger_name)

    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass

    handler = RotatingFileHandler(
        str(log_file),
        maxBytes=max(1, int(max_bytes)),
        backupCount=max(0, int(backup_count)),
        encoding="utf-8",
    )
    try:
        os.chmod(log_file, 0o600)
    except OSError:
        pass
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.info("--- Crescent logging setup complete ---")
    return log_file


def _chain_hook(previous):
    """Return previous unless it is already one of our hooks."""
    return previous if callable(previous) and not getattr(previous, _GENERATED_ATTR, False) else None


def install_exception_hooks(logger_name: str = "crescent") -> None:
    """Log uncaught main-thread and worker-thread exceptions with tracebacks."""
    logger = logging.getLogger(logger_name)

    prev_sys = _chain_hook(sys.excepthook)

    def _sys_hook(exc_type, exc_value, exc_tb):
        if not issubclass(exc_type, KeyboardInterrupt):
            logger.error("Uncaught exception", exc_info=(exc_type, exc_value, exc_tb))
        if prev_sys is not None:
            prev_sys(exc_type, exc_value, exc_tb)

    setattr(_sys_hook, _GENERATED_ATTR, True)
    sys.excepthook = _sys_hook

    prev_thread = _chain_hook(threading.excepthook)

    def _thread_hook(args):
        exc_type = getattr(args, "exc_type", None)
        if exc_type is not None and not issubclass(exc_type, SystemExit):
            thread = getattr(args, "thread", None)
            name = getattr(thread, "name", "?")
            logger.error(
                "Uncaught thread exception in %s",
                name,
                exc_info=(exc_type, getattr(args, "exc_value", None),
                          getattr(args, "exc_traceback", None)),
            )
        if prev_thread is not None:
            prev_thread(args)

    setattr(_thread_hook, _GENERATED_ATTR, True)
    threading.excepthook = _thread_hook


# ---------------------------------------------------------------------------
# Redaction and safe summaries
# ---------------------------------------------------------------------------

def _collect_secret_values(cfg=None) -> list[str]:
    """Collect literal secret values that must never appear in diagnostics."""
    values: list[str] = []
    if cfg is None:
        return values

    def add(val):
        if isinstance(val, str) and len(val) >= 4 and val not in values:
            values.append(val)

    def collect_leaves(value):
        if isinstance(value, str):
            add(value)
        elif isinstance(value, dict):
            for item in value.values():
                collect_leaves(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                collect_leaves(item)

    def walk(value):
        if isinstance(value, dict):
            for k, v in value.items():
                if _is_provider_secret_key(k):
                    # Secret-named containers
                    # contribute every leaf literal for redaction.
                    collect_leaves(v)
                else:
                    walk(v)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    for name in _SECRET_FIELDS:
        add(str(getattr(cfg, name, "") or ""))
    for provider in (getattr(cfg, "providers", None) or []):
        if isinstance(provider, dict):
            walk(provider)
            continue
        for key in (getattr(provider, "keys", None) or []):
            add(str(key))
        walk(getattr(provider, "options", None) or {})
        walk(getattr(provider, "extra", None) or {})
    return values


def _redact_text(text: str, extra_secrets: list[str] | tuple[str, ...] = ()) -> str:
    if not isinstance(text, str):
        return text
    out = text
    secrets = {
        str(secret) for secret in (extra_secrets or ())
        if secret is not None and len(str(secret)) >= 4
    }
    for secret in sorted(secrets, key=len, reverse=True):
        out = out.replace(secret, "[REDACTED]")
    for pattern, replacement in _SECRET_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


def _redact_bytes(data: bytes, extra_secrets: list[str] | tuple[str, ...] = ()) -> bytes:
    text = data.decode("utf-8", errors="replace")
    return _redact_text(text, extra_secrets).encode("utf-8")


def _redact_obj(value, extra_secrets: list[str] | tuple[str, ...] = ()):
    if isinstance(value, str):
        return _redact_text(value, extra_secrets)
    if isinstance(value, (bytes, bytearray)):
        return _redact_bytes(bytes(value), extra_secrets).decode("utf-8", errors="replace")
    if isinstance(value, dict):
        return {str(k): _redact_obj(v, extra_secrets) for k, v in value.items()
                if not _is_provider_secret_key(k)}
    if isinstance(value, (list, tuple)):
        return [_redact_obj(v, extra_secrets) for v in value]
    return value


def _safe_environment() -> dict:
    qt_version = ""
    try:
        from importlib.metadata import version
        qt_version = version("PySide6")
    except Exception:
        pass
    desktop = (os.environ.get("XDG_CURRENT_DESKTOP") or "").strip()
    return {
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "qt_version": qt_version or "unknown",
        "crescent_version": __version__,
        "session_type": (os.environ.get("XDG_SESSION_TYPE") or "").strip(),
        "desktop": desktop[:80],
        "xdg_state_home_set": bool((os.environ.get("XDG_STATE_HOME") or "").strip()),
        "xdg_config_home_set": bool((os.environ.get("XDG_CONFIG_HOME") or "").strip()),
        "xdg_cache_home_set": bool((os.environ.get("XDG_CACHE_HOME") or "").strip()),
    }


def _safe_provider_summary(provider, secrets=()) -> dict:
    """Diagnostics-safe provider summary: no key material or secret options."""
    secret_values = list(secrets or ())
    if hasattr(provider, "safe_dict") and callable(provider.safe_dict):
        raw = provider.safe_dict()
    elif isinstance(provider, dict):
        keys = provider.get("keys") if isinstance(provider.get("keys"), list) else []
        raw = {
            "name": provider.get("name", ""),
            "type": provider.get("type", ""),
            "enabled": bool(provider.get("enabled", True)),
            "endpoint": provider.get("endpoint", ""),
            "model": provider.get("model", ""),
            "key_count": len(keys),
            "options": provider.get("options")
            if isinstance(provider.get("options"), dict) else {},
            "extra": provider.get("extra")
            if isinstance(provider.get("extra"), dict) else {},
        }
    else:
        return {}
    raw_extra = None
    if hasattr(provider, "extra"):
        raw_extra = getattr(provider, "extra", None)
    elif isinstance(provider, dict):
        raw_extra = provider.get("extra")

    def clean(value, depth=0):
        if depth > 8:
            return _redact_text(str(value), secret_values)[:200]
        if isinstance(value, dict):
            return {
                str(k): clean(v, depth + 1)
                for k, v in value.items()
                if not _is_provider_secret_key(k)
            }
        if isinstance(value, (list, tuple)):
            return [clean(item, depth + 1) for item in list(value)[:50]]
        if isinstance(value, str):
            return _redact_text(value, secret_values)[:300]
        if isinstance(value, (bool, int, float)) or value is None:
            return value
        return _redact_text(str(value), secret_values)[:200]

    out = {
        "name": _redact_text(str(raw.get("name", "")), secret_values)[:80],
        "type": _redact_text(str(raw.get("type", "")), secret_values)[:80],
        "enabled": bool(raw.get("enabled", True)),
        "endpoint": _redact_text(str(raw.get("endpoint", "")), secret_values)[:300],
        "model": _redact_text(str(raw.get("model", "")), secret_values)[:120],
        "key_count": int(raw.get("key_count", 0) or 0),
    }
    options = raw.get("options") if isinstance(raw.get("options"), dict) else {}
    safe_options = clean(options)
    if isinstance(safe_options, dict) and safe_options:
        out["options"] = safe_options
    safe_extra = clean(raw_extra if raw_extra is not None else raw.get("extra"))
    if isinstance(safe_extra, dict) and safe_extra:
        out["extra"] = safe_extra
    return out


def _safe_config_summary(cfg, secrets=None) -> dict:
    """Return only whitelisted, non-secret config fields."""
    summary: dict = {}
    if cfg is None:
        return summary
    secret_values = (list(secrets) if secrets is not None
                     else _collect_secret_values(cfg))
    try:
        names = [f.name for f in fields(cfg)] if is_dataclass(cfg) else _SAFE_CONFIG_KEYS
    except Exception:
        names = _SAFE_CONFIG_KEYS
    for key in names:
        if key not in _SAFE_CONFIG_KEYS or key in _SECRET_FIELDS:
            continue
        try:
            val = getattr(cfg, key)
        except Exception:
            continue
        if key == "providers" and isinstance(val, (list, tuple)):
            safe_providers = [
                _safe_provider_summary(p, secret_values) for p in val[:50]
            ]
            summary[key] = [p for p in safe_providers if p]
            continue
        if isinstance(val, (bool, int, float)):
            summary[key] = val
        elif isinstance(val, str):
            summary[key] = _redact_text(val, secret_values)[:300]
        elif isinstance(val, (list, tuple)):
            safe = [str(x)[:80] for x in val[:30] if isinstance(x, str)]
            if safe and key in ("translators", "enabled_plugins", "anki_tags"):
                summary[key] = [
                    _redact_text(x, secret_values) for x in safe
                ]
    try:
        diagnostics = list(getattr(cfg, "provider_diagnostics", None) or [])
    except Exception:
        diagnostics = []
    if diagnostics:
        summary["provider_diagnostics"] = [
            _redact_text(str(item), secret_values)[:300]
            for item in diagnostics[:30]
        ]
    return summary


# ---------------------------------------------------------------------------
# Diagnostics archive
# ---------------------------------------------------------------------------

def _json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def _read_recent_logs(log_dir: Path, budget: int, secrets: list[str]) -> bytes:
    """Read the newest log tail up to budget."""
    if budget <= 0:
        return b""
    names = []
    try:
        for p in log_dir.glob("crescent.log*"):
            if p.is_file():
                try:
                    names.append((p.stat().st_mtime, p))
                except OSError:
                    continue
    except OSError:
        return b""
    if not names:
        return b""
    names.sort(key=lambda item: item[0], reverse=True)
    chunks: list[bytes] = []
    used = 0
    # Newest log first; take the tail of the newest and then older backups.
    for _mtime, p in names:
        if used >= budget:
            break
        try:
            remaining = budget - used
            size = p.stat().st_size
            with open(p, "rb") as f:
                if size > remaining:
                    f.seek(size - remaining)
                data = f.read(remaining)
        except OSError:
            continue
        if data:
            chunks.append(_redact_bytes(data, secrets))
            used = min(budget, used + len(data))
    if not chunks:
        return b""
    data = b"\n".join(reversed(chunks))
    if len(data) > budget:
        data = data[-budget:]
    return data


def _truncate_diag(text: str, budget: int) -> bytes:
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= budget:
        return raw
    marker = b"\n...[diagnostics truncated to fit archive cap]...\n"
    keep = max(0, budget - len(marker))
    return raw[:keep] + marker if budget >= len(marker) else raw[:budget]


def export_diagnostics(
    log_dir: Path | str | None = None,
    max_total_bytes: int = DEFAULT_MAX_BYTES,
    zip_path: str | Path | None = None,
    diagnostics_text: str | None = None,
    env_json: dict | None = None,
    log_content: str | bytes | None = None,
) -> Path:
    """Write a redacted diagnostics ZIP capped at ``max_total_bytes``.

    Archive entries never exceed the cap:
    ``diagnostics.txt``, ``environment.json``, ``config.json`` and, when
    available, ``crescent.log``.
    """
    cap = max(512, int(max_total_bytes))
    directory = ensure_log_dir(log_dir) if log_dir is not None else (
        state_log_dir() if state_log_dir().is_dir() else ensure_log_dir()
    )

    cfg = None
    try:
        cfg = AppConfig.load()
    except Exception:
        cfg = None
    secrets = _collect_secret_values(cfg)

    env = _redact_obj(env_json, secrets) if env_json is not None else _safe_environment()
    try:
        env_bytes = _json_bytes(env)
    except Exception:
        env_bytes = _json_bytes(_safe_environment())

    config_summary = _safe_config_summary(cfg, secrets)
    try:
        config_bytes = _json_bytes(config_summary)
    except Exception:
        config_bytes = b"{}"

    # Keep environment + config within the cap, even for tiny caps.
    if len(env_bytes) + len(config_bytes) > cap:
        env_bytes = env_bytes[: max(0, cap // 2)]
        config_bytes = config_bytes[: max(0, cap - len(env_bytes))]

    if diagnostics_text is None:
        lines = [
            "Crescent Diagnostics Report",
            f"Version: {__version__}",
            "",
            "Environment:",
        ]
        for key, val in (env.items() if isinstance(env, dict) else []):
            lines.append(f"  {key}: {val}")
        try:
            warnings = list(getattr(cfg, "provider_diagnostics", None) or [])
        except Exception:
            warnings = []
        if warnings:
            lines.append("")
            lines.append("Provider migration/fallback warnings:")
            for warning in warnings[:30]:
                lines.append(f"  - {warning}")
        lines.append("")
        lines.append("Whitelisted configuration is in config.json.")
        diagnostics_text = "\n".join(lines)
    safe_diag = _redact_text(str(diagnostics_text), secrets)
    diag_budget = max(0, cap - len(env_bytes) - len(config_bytes))
    diag_bytes = _truncate_diag(safe_diag, diag_budget)

    log_budget = max(0, cap - len(env_bytes) - len(config_bytes) - len(diag_bytes))
    if log_budget <= 0:
        log_bytes = b""
    elif log_content is not None:
        raw_log = (log_content if isinstance(log_content, bytes)
                   else str(log_content).encode("utf-8", errors="replace"))
        # Always redact even caller-supplied bytes.
        redacted = _redact_bytes(raw_log, secrets)
        log_bytes = redacted[-log_budget:] if len(redacted) > log_budget else redacted
    else:
        log_bytes = _read_recent_logs(directory, log_budget, secrets)

    if zip_path is None:
        zip_path = Path(tempfile.mkdtemp(prefix="crescent-diagnostics-")) / "diagnostics.zip"
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("diagnostics.txt", diag_bytes)
        zf.writestr("environment.json", env_bytes)
        zf.writestr("config.json", config_bytes)
        if log_bytes:
            zf.writestr("crescent.log", log_bytes)
    return zip_path
