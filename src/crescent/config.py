"""App config + generic profiles. Stdlib only, no game presets.

Provider-instance migration/fallback contract (task 3.1)
--------------------------------------------------------
* ``providers`` is the canonical ordered list of named provider instances
  (``name``/``id``, ``type``, ``enabled``, ``endpoint``, ``model``, ``keys``,
  ``options``). ``translators`` remains a projection of enabled instance names
  and the legacy flat provider fields are synchronized projections for older
  UI/API callers.
* Legacy configs without ``providers`` are migrated from ``translators`` and
  the flat fields; the old flat fields remain populated so rollback to a
  previous build keeps working. Saving writes both representations.
* Anything migration cannot map is never silently dropped: unknown provider
  instance fields are preserved under ``extra`` and unknown/unsupported
  provider types stay as ordered instances that report an actionable error at
  call time. Every such fallback is listed in ``provider_diagnostics`` and
  surfaced by diagnostics/status reports. Malformed ``providers`` values fall
  back to the legacy flat fields with a diagnostic instead of crashing load.
* Provider-instance credentials (``keys`` and secret-named nested option/extra
  fields) use the same ``enc:v1:`` at-rest encryption as the flat API keys and
  are excluded/redacted from diagnostics.
"""
from __future__ import annotations

import copy
import json
import math
import os
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .atomicio import atomic_write_bytes, atomic_write_json
from .i18n import normalize_locale_preference

# API keys are encrypted at rest in config.json. The Fernet key lives in a
# separate 0600 file in the same directory; config.json can be copied,
# backed up or pasted into a bug report without leaking the keys.
_SECRET_FIELDS = ("ocrspace_api_key", "gvision_api_key",
                  "deepl_api_key", "openai_api_key")
_SECRET_PREFIX = "enc:v1:"
_SECRET_KEY_FILE = "secret.key"

# Provider-instance schema (task 3.1).  Instances are ordered and named; the
# legacy flat provider fields below remain synchronized projections so older
# UI paths and hand-edited configs keep working.
PROVIDER_FIELDS = ("name", "type", "enabled", "endpoint", "model",
                   "keys", "options", "extra")
_PROVIDER_KNOWN_TYPES = {
    "google", "bing", "mymemory", "deepl", "libre", "lingva",
    "ollama", "ollama-generic", "ollama-milmmt", "milmmt",
    "ollama-translategemma", "translategemma", "openai-compat", "argos",
}
_PROVIDER_OLLAMA_TYPES = {
    "ollama", "ollama-generic", "ollama-milmmt", "milmmt",
    "ollama-translategemma", "translategemma",
}
_PROVIDER_OPENAI_TYPES = {"openai-compat"}
_PLUGIN_PROVIDER_PREFIX = "plugin:"
_PROVIDER_SECRET_OPTION_NAMES = {
    "key", "keys", "api_key", "api-key", "apikey", "api_keys",
    "token", "access_token", "secret", "password", "authorization",
    "bearer", "credentials",
}
_PROVIDER_FLAT_FIELDS = (
    "translators", "ollama_host", "ollama_model", "ollama_num_predict",
    "deepl_api_key", "openai_endpoint", "openai_api_key", "openai_model",
    "libre_host", "lingva_host", "llm_system_prompt",
)


def _is_plugin_provider_type(provider_type) -> bool:
    """True for opt-in plugin provider types (``plugin:<plugin>[:<translator>]``)."""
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


def _normalize_secret_key_name(name) -> str:
    """Casefold and strip separators so apiKeys/access-token variants match."""
    return "".join(ch for ch in str(name or "").strip().lower() if ch.isalnum())


_SECRET_KEY_EXACT = {
    "key", "keys", "secret", "secrets", "token", "tokens", "auth",
    "oauth", "password", "passwd", "credential", "credentials",
    "authorization", "bearer", "passkey", "apikey", "apikeys",
    "accesskey", "privatekey", "secretkey", "authkey", "sessionkey",
    "signingkey", "encryptionkey", "masterkey", "clientkey",
}
_SECRET_KEY_SUBSTRINGS = (
    "apikey", "secret", "password", "passwd", "credential",
    "authorization", "accesstoken", "refreshtoken", "authtoken",
    "apitoken", "bearertoken", "idtoken", "sessiontoken", "oauthtoken",
    "accesskey", "privatekey", "authkey", "signingkey", "encryptionkey",
    "masterkey", "clientkey", "sessionkey", "hmackey", "passkey",
)
_NORMALIZED_FLAT_SECRET_FIELDS = {
    _normalize_secret_key_name(name) for name in _SECRET_FIELDS
}
# Prefixes that mark token-related *budget/accounting* labels rather than a
# credential (e.g. max_tokens, token_count, prompt_tokens, num_tokens).
_SAFE_TOKEN_KEY_PREFIXES = (
    "max", "min", "num", "context", "prompt", "completion",
    "output", "input", "total", "token",
)


def _is_provider_secret_key(name) -> bool:
    """Detect credential-bearing keys across snake_case/camelCase variants."""
    norm = _normalize_secret_key_name(name)
    if not norm:
        return False
    if norm in _SECRET_KEY_EXACT or norm in _NORMALIZED_FLAT_SECRET_FIELDS:
        return True
    if any(fragment in norm for fragment in _SECRET_KEY_SUBSTRINGS):
        return True
    # A bare "*Token" suffix is credential-like (myToken, githubToken,
    # access_token, ...), but token-budget labels such as max_tokens and
    # token_count must stay visible in diagnostics.
    return bool(norm.endswith("token")
                and not norm.startswith(_SAFE_TOKEN_KEY_PREFIXES))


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


def _map_secret_values(value, fn, *, secret: bool = False):
    """Apply `fn` to string secret values nested in a provider payload."""
    if isinstance(value, str):
        return fn(value) if secret else value
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            is_secret = secret or _is_provider_secret_key(k)
            out[k] = _map_secret_values(v, fn, secret=is_secret)
        return out
    if isinstance(value, list):
        return [_map_secret_values(v, fn, secret=secret) for v in value]
    return value


def _strip_provider_secrets(value):
    """Return a diagnostics-safe copy with secret-named keys removed."""
    if isinstance(value, dict):
        return {
            str(k): _strip_provider_secrets(v)
            for k, v in value.items()
            if not _is_provider_secret_key(k)
        }
    if isinstance(value, list):
        return [_strip_provider_secrets(v) for v in value]
    return value


def _encrypt_provider_payload(data: dict) -> dict:
    out = copy.deepcopy(data)
    keys = out.get("keys")
    if isinstance(keys, list):
        out["keys"] = [_encrypt_secret(k) for k in keys]
    for field_name in ("options", "extra"):
        if isinstance(out.get(field_name), dict):
            out[field_name] = _map_secret_values(out[field_name], _encrypt_secret)
    return out


def _decrypt_provider_payload(data: dict) -> dict:
    out = copy.deepcopy(data)
    keys = out.get("keys")
    if isinstance(keys, list):
        out["keys"] = [_decrypt_secret(k) for k in keys]
    for field_name in ("options", "extra"):
        if isinstance(out.get(field_name), dict):
            out[field_name] = _map_secret_values(out[field_name], _decrypt_secret)
    return out


@dataclass
class ProviderConfig:
    """One named, ordered translation provider instance.

    ``name`` is the stable identity used for ordering, cache scoping and
    display in status snapshots. ``type`` selects a built-in backend (legacy
    aliases such as ``ollama:<model>`` and ``llm:<model>`` are accepted).
    ``keys`` holds zero or more credentials (OpenAI-compatible backends rotate
    them; single-key backends use the first one). ``options`` carries backend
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


def secrets_available() -> bool:
    """True when the optional ``cryptography`` dependency is importable."""
    try:
        from cryptography.fernet import Fernet  # noqa: F401
    except Exception:
        return False
    return True


class SecretEncryptionError(RuntimeError):
    """Raised when a secret cannot be encrypted safely (never store plaintext)."""


def _valid_secret_key(key) -> bool:
    """True when *key* is a well-formed Fernet key accepted by cryptography."""
    if not isinstance(key, (bytes, bytearray)) or not key:
        return False
    try:
        from cryptography.fernet import Fernet

        Fernet(bytes(key))
    except Exception:
        return False
    return True


def _regenerate_secret_key(path: Path) -> bytes:
    from cryptography.fernet import Fernet

    new_key = Fernet.generate_key()
    atomic_write_bytes(path, new_key, mode=0o600)
    return new_key


def _secret_key(create: bool = False) -> bytes | None:
    try:
        from cryptography.fernet import Fernet
    except Exception:
        return None
    path = config_dir() / _SECRET_KEY_FILE
    try:
        if path.exists():
            key = path.read_bytes().strip()
            if key and _valid_secret_key(key):
                return key
            if not create:
                return None
            # Empty or corrupt non-empty key file: regenerate atomically rather
            # than ever falling back to plaintext secrets.
            return _regenerate_secret_key(path)
    except OSError:
        return None
    if not create:
        return None
    key = Fernet.generate_key()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.write(fd, key)
            os.fsync(fd)
        finally:
            os.close(fd)
        return key
    except FileExistsError:
        try:
            existing = path.read_bytes().strip()
        except OSError:
            return None
        if existing and _valid_secret_key(existing):
            return existing
        try:
            return _regenerate_secret_key(path)
        except OSError:
            return None
    except OSError:
        return None


def _encrypt_secret(value) -> str:
    text = str(value or "")
    if not text or text.startswith(_SECRET_PREFIX):
        return text
    try:
        key = _secret_key(create=True)
    except Exception as exc:
        raise SecretEncryptionError(
            f"cannot encrypt secret: failed to load secret key ({type(exc).__name__})"
        ) from exc
    if not key:
        raise SecretEncryptionError(
            "cannot encrypt secret: secret key is unavailable")
    try:
        from cryptography.fernet import Fernet

        token = Fernet(key).encrypt(text.encode("utf-8")).decode("ascii")
    except Exception as exc:
        raise SecretEncryptionError(
            f"cannot encrypt secret: {type(exc).__name__}: {exc}") from exc
    return _SECRET_PREFIX + token


def _decrypt_secret(value) -> str:
    text = str(value or "")
    if not text.startswith(_SECRET_PREFIX):
        return text
    key = _secret_key(create=False)
    if key is None:
        return ""
    try:
        from cryptography.fernet import Fernet

        raw = Fernet(key).decrypt(text[len(_SECRET_PREFIX):].encode("ascii"))
        return raw.decode("utf-8")
    except Exception:
        # A missing/replaced key must not crash startup or leak the blob.
        return ""


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "crescent"


def profiles_dir() -> Path:
    return config_dir() / "profiles"


_PORTAL_RESTORE_FILE = "portal_restore_tokens.json"


def portal_restore_path() -> Path:
    return config_dir() / _PORTAL_RESTORE_FILE


class PortalRestoreTokenStore:
    """Per-profile/source xdg-desktop-portal ScreenCast restore tokens.

    Tokens are client-side secrets: the store is written atomically with
    0600 permissions, ignores corrupt/malformed files, and never exposes
    tokens through repr/logging/diagnostics.
    """

    def __init__(self, path: Path | None = None) -> None:
        self._path = Path(path) if path is not None else None

    @property
    def path(self) -> Path:
        return self._path if self._path is not None else portal_restore_path()

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        profiles = data.get("profiles") if isinstance(data, dict) else None
        if not isinstance(profiles, dict):
            return {}
        out: dict = {}
        for profile, sources in profiles.items():
            if not isinstance(profile, str) or not isinstance(sources, dict):
                continue
            clean_sources: dict = {}
            for source, entry in sources.items():
                if not isinstance(source, str) or not isinstance(entry, dict):
                    continue
                token = entry.get("token")
                if not isinstance(token, str) or not token:
                    continue
                clean_sources[source] = dict(entry)
            if clean_sources:
                out[profile] = clean_sources
        return out

    def _write(self, profiles: dict) -> None:
        atomic_write_json(
            self.path, {"version": 1, "profiles": profiles}, mode=0o600)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    @staticmethod
    def _profile_key(profile) -> str:
        return str(profile or "default").strip() or "default"

    @staticmethod
    def _source_key(source) -> str:
        return str(source or "window").strip() or "window"

    def get(self, profile: str, source: str = "window") -> str | None:
        entry = self.entry(profile, source)
        token = entry.get("token") if entry else None
        return token if isinstance(token, str) and token else None

    def entry(self, profile: str, source: str = "window") -> dict | None:
        profiles = self._read()
        sources = profiles.get(self._profile_key(profile))
        if not isinstance(sources, dict):
            return None
        item = sources.get(self._source_key(source))
        return dict(item) if isinstance(item, dict) else None

    def set(self, profile: str, source: str, token: str,
            metadata: dict | None = None, **meta) -> None:
        token = str(token or "").strip()
        if not token:
            return
        profile_key = self._profile_key(profile)
        source_key = self._source_key(source)
        profiles = self._read()
        entry = {"token": token, "updated_at": time.time()}
        details = dict(metadata or {})
        details.update(meta)
        for key in ("source_type", "identity", "title", "name", "position"):
            if key in details and details[key] is not None:
                entry[key] = details[key]
        profiles.setdefault(profile_key, {})[source_key] = entry
        self._write(profiles)

    def clear(self, profile: str | None = None,
              source: str | None = None) -> None:
        path = self.path
        if not path.exists():
            return
        profiles = self._read()
        if profile is None and source is None:
            profiles = {}
        elif profile is None:
            source_key = self._source_key(source)
            for sources in profiles.values():
                if isinstance(sources, dict):
                    sources.pop(source_key, None)
            profiles = {p: s for p, s in profiles.items() if s}
        else:
            profile_key = self._profile_key(profile)
            if source is None:
                profiles.pop(profile_key, None)
            else:
                sources = profiles.get(profile_key)
                if isinstance(sources, dict):
                    sources.pop(self._source_key(source), None)
                    if not sources:
                        profiles.pop(profile_key, None)
        self._write(profiles)

    def clear_profile(self, profile: str) -> None:
        self.clear(profile, None)

    def clear_source(self, profile: str, source: str) -> None:
        self.clear(profile, source)

    def __repr__(self) -> str:
        return f"PortalRestoreTokenStore(path={str(self.path)!r})"


PROFILE_NAME_MAX_LENGTH = 64
# Linux NAME_MAX is 255 bytes for a single path component. Profiles are stored
# as ``<name>.json`` and atomic writes create a sibling temp file
# ``.<name>.json.<random>.tmp``; 200 UTF-8 bytes leaves headroom for both so
# validation rejects names that would otherwise fail at save time.
PROFILE_NAME_MAX_BYTES = 200


def _profile_name_is_path_safe(name) -> bool:
    """True when *name* is a non-escaping single-component filename stem."""
    if not isinstance(name, str) or not name:
        return False
    if name in (".", ".."):
        return False
    return not ("/" in name or "\\" in name or "\x00" in name)


def profile_name_is_valid(name) -> bool:
    """True when *name* is canonical and safe as a new profile filename.

    This is the validation counterpart to :func:`_safe_profile_name`: valid
    names map to their own ``<name>.json`` file under ``profiles_dir()``
    without any sanitization or truncation. Existing legacy files whose stems
    fail these stricter rules remain readable through the path-safe legacy
    compatibility path, but new saves must pass this validation.
    """
    if not _profile_name_is_path_safe(name):
        return False
    if name != name.strip():
        return False
    if len(name) > PROFILE_NAME_MAX_LENGTH:
        return False
    try:
        if len(name.encode("utf-8")) > PROFILE_NAME_MAX_BYTES:
            return False
    except UnicodeEncodeError:
        return False
    return ".." not in name


def _safe_profile_name(name: str) -> str:
    """Return a path-safe profile stem, falling back to ``default``.

    Canonical names and path-safe legacy stems (e.g. older files containing
    ``..`` or exceeding the canonical length) are preserved verbatim so they
    can be addressed without aliasing ``default.json``. Traversal-shaped names
    (separators, NUL, bare dot segments) still fall back to default.
    """
    raw = name if isinstance(name, str) else str(name or "")
    raw = raw.strip()
    if profile_name_is_valid(raw):
        return raw
    if _profile_name_is_path_safe(raw):
        return raw
    return "default"


def _profile_candidate_path(name: str, base: Path | None = None) -> Path | None:
    """Build ``<name>.json`` under *base* only when it resolves inside *base*."""
    if not _profile_name_is_path_safe(name):
        return None
    base = profiles_dir() if base is None else base
    candidate = base / f"{name}.json"
    try:
        resolved_base = base.resolve()
        if candidate.resolve().parent != resolved_base:
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return candidate


def _profile_path(name: str) -> Path:
    base = profiles_dir()
    raw = name if isinstance(name, str) else str(name or "")
    safe = _safe_profile_name(raw)
    if _profile_name_is_path_safe(raw) and raw != safe:
        exact = _profile_candidate_path(raw, base)
        if exact is not None and exact.exists():
            return exact
    candidate = _profile_candidate_path(safe, base)
    if candidate is None:
        return base / "default.json"
    return candidate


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


def _collapse_legacy_provider_name(name: str) -> str:
    """Collapse legacy ollama aliases the same way _migrate_providers does."""
    raw = str(name or "").strip()
    nl = raw.lower()
    if nl in ("ollama-milmmt", "milmmt", "ollama-generic") or nl.startswith("ollama:"):
        return "ollama"
    return raw


def _parse_legacy_provider_name(name: str) -> tuple[str, str, str]:
    """Return (canonical_type, model_override, provided_type) for a legacy name."""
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
    return {
        "translators": translators,
        "ollama_host": str(_flat_get(source, "ollama_host", "") or ""),
        "ollama_model": str(_flat_get(source, "ollama_model", "") or ""),
        "ollama_num_predict": num_predict,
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
        providers, _PROVIDER_OLLAMA_TYPES | _PROVIDER_OPENAI_TYPES,
        {"ollama", "openai-compat"}, ("ollama:", "llm:"))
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
                ordered, _PROVIDER_OLLAMA_TYPES | _PROVIDER_OPENAI_TYPES,
                {"ollama", "openai-compat"}, ("ollama:", "llm:"))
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


@dataclass
class Region:
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (int(self.x), int(self.y), int(self.w), int(self.h))

    def valid(self) -> bool:
        return self.w > 10 and self.h > 10


@dataclass
class AppConfig:
    # Translation (no defaults — user selects source/target explicitly)
    src_lang: str = ""
    dst_lang: str = ""
    auto_detect_lang: bool = True
    # Luna default 1.5 s; saved configs keep their own value.
    interval_ms: int = 1500
    ocr_engine: str = "auto"  # auto | rapid | manga | tesseract | ocrspace | gvision
    ocr_cls_enabled: bool = False  # direction classifier: slow, only for vertical text
    ocr_use_cuda: bool = False  # needs onnxruntime-gpu + NVIDIA; auto-degrades to CPU
    ocr_color_mode: str = "gray"  # gray | color | bright
    ocr_vertical_text: bool = False  # sort vertical Japanese columns right-to-left
    ocrspace_api_key: str = field(default="", repr=False)
    gvision_api_key: str = field(default="", repr=False)
    ocr_rec_model: str = ""  # auto by src lang | v5 | v5-server | v6-small | v6-medium | english | korean | bundled | custom .onnx path
    ocr_max_side: int = 1280  # longest side handed to detection (downscale-only cap)
    ocr_det_limit: int = 960  # detector long-side target; raise if tiny text is missed
    ocr_threads: int = 0  # onnxruntime intra-op threads; 0 = all CPU cores
    ocr_reuse_threshold: float = 0.9  # deprecated: ocr_text_diff (edit distance) replaces it
    # Legacy projection of enabled provider instance names/order. Kept in
    # sync with `providers` for existing UI/API consumers.
    translators: list[str] = field(default_factory=lambda: ["google"])
    # Named, ordered provider instances (task 3.1). Empty in direct
    # construction triggers migration from the legacy flat fields above.
    providers: list[ProviderConfig] = field(default_factory=list)
    # Task 3.4: opt-in plugin ids. Empty means no plugin module is ever
    # imported/executed; plugins are disabled by default.
    enabled_plugins: list[str] = field(default_factory=list)
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = ""
    ollama_num_predict: int = 512
    deepl_api_key: str = field(default="", repr=False)
    openai_endpoint: str = "https://api.openai.com/v1"
    openai_api_key: str = field(default="", repr=False)
    openai_model: str = ""
    libre_host: str = "http://127.0.0.1:5000"
    lingva_host: str = "https://lingva.ml"
    llm_system_prompt: str = ""  # optional custom LLM system prompt
    # Opt-in generic game/media context & glossary (never hardcoded to any title).
    game_context_enabled: bool = False
    game_context: str = ""
    glossary_text: str = ""  # lines of "source = target" or "source -> target"
    replace_rules_text: str = ""  # pre-translation lines of "find => replace"
    use_trans_cache: bool = True
    translation_memory_path: str = ""  # empty = XDG config translation_memory.json
    request_interval: float = 0.0
    context_lines: int = 5
    # Text processing (Luna pre/post chain toggles)
    tp_remove_controls: bool = True
    tp_normalize_unicode: bool = True
    tp_strip_html: bool = True
    tp_strip_braces: bool = True
    tp_collapse_newlines: bool = True
    tp_dedup: bool = True
    clipboard_auto_output: str = "off"  # off | translation | original | both
    history_autosave: bool = True
    # TTS (Linux espeak/piper/spd-say)
    tts_enabled: bool = False
    tts_engine: str = "auto"
    tts_voice: str = ""
    tts_rate: int = 175
    tts_auto_read: bool = False
    tts_target: str = "translation"  # translation | source
    tts_duck_audio: bool = False
    tts_duck_volume: int = 30  # percentage (10..90) to lower other audio during TTS
    # AnkiConnect
    anki_host: str = "http://127.0.0.1:8765"
    anki_deck: str = "Default"
    anki_model: str = "Basic"
    anki_front_field: str = "Front"
    anki_back_field: str = "Back"
    anki_tags: list[str] = field(default_factory=lambda: ["crescent"])
    anki_context_enabled: bool = False
    anki_context_field: str = "Context"
    anki_context_content: str = "both"  # both | context | sentence
    anki_duplicate_policy: str = "prevent"  # prevent | allow
    # Dictionary (unified offline JMdict/Yomitan + online Jisho fallback)
    dict_source: str = "auto"  # auto | offline | jmdict | yomitan | jisho
    dict_jmdict_path: str = ""  # optional local EDICT/JMdict file or data dir
    dict_online_fallback: bool = True
    dict_tokenizer: bool = True
    # Network API
    network_enabled: bool = False
    network_port: int = 45727

    # Hotkeys
    global_hotkey: bool = False  # opt-in: portal GlobalShortcuts (shows a dialog once)
    hotkey_trigger: str = ""  # deprecated legacy alias; hotkey_capture is canonical
    # In-app shortcuts (QML Shortcut) and portal capture trigger. Empty disables the binding.
    hotkey_capture: str = "F8"
    hotkey_pause: str = "F9"
    hotkey_overlay: str = "F10"
    hotkey_region: str = "F7"
    hotkey_palette: str = "Ctrl+K"
    hotkey_minimize: str = "Ctrl+M"

    # Overlay (legacy keys kept for migration)
    overlay_opacity: float = 0.92
    overlay_font_pt: int = 14
    overlay_mode: str = "translation"  # translation | bilingual | source
    overlay_anchor: str = "above"  # above | below | top | bottom | manual | inplace
    overlay_inplace_bg: str = "auto"  # auto | solid | inpaint
    overlay_inplace_match_font: bool = True
    overlay_inplace_hide_on_capture: bool = True
    ocr_filter_hud_noise: bool = True
    overlay_offset_x: int = 0
    overlay_offset_y: int = -12
    overlay_max_width_pct: int = 60
    overlay_max_lines: int = 4
    overlay_plate_opacity: float = 0.72
    overlay_text_opacity: float = 1.0
    overlay_src_opacity: float = 0.85
    overlay_click_through: bool = True
    overlay_hide_on_blur: bool = True
    overlay_show_edges: bool = False
    overlay_monitor: str = "auto"
    overlay_fade_ms: int = 120
    overlay_auto_hide_s: float = 0.0  # 0 = sticky
    overlay_show_provider: bool = False
    overlay_text_color: str = ""  # empty = theme default
    overlay_plate_color: str = ""
    overlay_src_color: str = ""
    overlay_edge_color: str = ""
    overlay_font_family: str = ""  # empty = UI font
    overlay_font_weight: str = "medium"  # regular | medium | bold
    overlay_text_align: str = "left"  # left | center
    overlay_radius: int = 10
    overlay_pad_x: int = 14
    overlay_pad_y: int = 10
    overlay_line_height: float = 1.25
    overlay_show_region_edges: bool = False
    overlay_region_edge_color: str = "#cba6f7"
    overlay_region_edge_width: int = 2

    # Capture / UI
    capture_backend: str = "auto"  # auto | portal | grim | mss
    portal_pinned_only: bool = False  # when True + portal pinned, never fall back to desktop capture
    # OCR trigger (LunaTranslator parity): period = OCR every interval;
    # analysis = fast poll, OCR when the frame settled and changed vs the
    # last OCR; trigger = after a manual hotkey trigger, wait until the
    # frame stops changing, then OCR once. New installs default to analysis
    # because Linux/Wayland has no global mouse-click hook.
    ocr_auto_mode: str = "analysis"  # analysis | period | trigger
    fast_tick_ms: int = 200  # analysis/trigger settle poll cadence
    image_stability_threshold: float = 0.5  # analysis: settled vs previous frame (Luna 0.5)
    image_consistency_threshold: float = 0.95  # analysis: changed vs last OCR (Luna 0.95)
    ocr_trigger_delay_ms: int = 0  # trigger: wait before settle polling
    ocr_trigger_stable_similarity: float = 0.95  # trigger: settled similarity (Luna 0.95)
    ocr_text_diff: int = 3  # skip results within this edit distance (Luna)
    show_ocr_boxes: bool = True
    # Live translation card (in-app UI, global — not per-profile)
    live_translation_pt: int = 24
    live_src_pt: int = 15
    live_show_source: bool = True
    live_show_meta: bool = True
    live_show_preview: bool = True
    live_show_pipeline: bool = True
    history_limit: int = 200
    start_minimized: bool = False
    close_to_tray: bool = False  # opt-in: closing hides instead of quitting
    # Legacy setup-checklist dismissal flag, kept for old configs and tests.
    onboarding_done: bool = False
    # Guided first-run setup wizard state (skippable + resumable across restart).
    onboarding_step: int = 0
    onboarding_completed: bool = False
    onboarding_skipped: bool = False
    onboarding_wizard_version: int = 1
    theme: str = "graphite"  # graphite | mocha | macchiato | frappe | latte | system
    accent: str = "amber"
    locale: str = "system"  # system | en | tr
    reduce_motion: bool = False  # disable UI transitions/animations
    active_profile: str = "default"
    profile_order: list[str] = field(default_factory=list)  # manual order; empty = creation order
    config_version: int = 2  # schema version for one-time default migrations
    # Input mode & text hooking
    input_mode: str = "ocr"  # ocr | hook | clipboard
    hook_backend: str = "auto"  # auto | lunahook | textractor | frida | ldpreload | cdp | procmem | websocket
    hook_flush_ms: int = 120
    hook_lunahook_dir: str = ""
    hook_textractor_dir: str = ""
    hook_ws_mode: str = "client"  # client | server
    hook_ws_url: str = "ws://127.0.0.1:6677"
    hook_auto_reselect: bool = True
    hook_skip_ocr_when_attached: bool = True
    # Watch running processes and auto-switch to a profile whose game_exe
    # matches; users can opt out from Profiles > Game & Hooks.
    profile_auto_switch: bool = True

    def __post_init__(self) -> None:
        _normalize_anki_config(self)
        self.locale = normalize_locale_preference(getattr(self, "locale", "system"))
        self._provider_diagnostics = list(
            getattr(self, "_provider_diagnostics", []) or [])
        self.enabled_plugins = _normalize_enabled_plugin_ids(
            getattr(self, "enabled_plugins", []))
        raw_providers = getattr(self, "providers", None)
        warnings: list[str] = []
        if raw_providers is None:
            warnings.append(
                "providers: null value; falling back to legacy flat provider settings")
        if raw_providers:
            providers = normalize_provider_instances(raw_providers, warnings=warnings)
            if not providers:
                warnings.append(
                    "providers: no valid provider instances found; "
                    "falling back to legacy flat provider settings")
                raw_providers = None
            else:
                self.providers = providers
                self._provider_diagnostics.extend(warnings)
                _project_flat_from_providers(self, providers)
        if not raw_providers:
            raw_names = list(self.translators or [])
            providers = providers_from_legacy(raw_names, self, warnings=warnings)
            self.providers = providers
            self._provider_diagnostics.extend(warnings)
            self.translators = [p.name for p in providers if p.enabled]
        self._legacy_snapshot = _flat_provider_snapshot(self)

    @property
    def provider_diagnostics(self) -> list[str]:
        """Migration/fallback notices surfaced in Diagnostics/status reports."""
        return list(getattr(self, "_provider_diagnostics", []) or [])

    @property
    def provider_warnings(self) -> list[str]:
        return self.provider_diagnostics

    @property
    def migration_warnings(self) -> list[str]:
        return self.provider_diagnostics

    def get_provider_instance(self, name: str) -> ProviderConfig | None:
        wanted = str(name or "").strip()
        if not wanted:
            return None
        for p in self.effective_providers():
            if p.name == wanted:
                return p
        low = wanted.lower()
        for p in self.effective_providers():
            if p.name.lower() == low:
                return p
        return None

    def effective_providers(self) -> list[ProviderConfig]:
        """Provider instances including any unsaved legacy flat edits."""
        providers = normalize_provider_instances(
            getattr(self, "providers", None) or [], warnings=[])
        if not providers:
            return []
        old = getattr(self, "_legacy_snapshot", None)
        if old is not None:
            current = _flat_provider_snapshot(self)
            if current != old:
                reconciled = _reconcile_providers_with_flat(
                    providers, old, current, warnings=[])
                providers = normalize_provider_instances(
                    reconciled, warnings=[])
        return providers

    def sync_providers(self) -> list[ProviderConfig]:
        """Reconcile legacy flat edits and provider instances in place."""
        old = getattr(self, "_legacy_snapshot", None)
        current = _flat_provider_snapshot(self)
        warnings: list[str] = []
        providers = normalize_provider_instances(
            getattr(self, "providers", None) or [], warnings=warnings)
        if old is not None and current != old:
            providers = _reconcile_providers_with_flat(
                providers, old, current, warnings=warnings)
            providers = normalize_provider_instances(providers, warnings=warnings)
            self.providers = providers
            self.translators = [p.name for p in providers if p.enabled]
        else:
            self.providers = providers
            _project_flat_from_providers(self, providers)
        diags = list(getattr(self, "_provider_diagnostics", []) or [])
        for item in warnings:
            if item not in diags:
                diags.append(item)
        self._provider_diagnostics = diags
        self._legacy_snapshot = _flat_provider_snapshot(self)
        return self.providers

    # -- persistence -------------------------------------------------------
    @classmethod
    def load(cls) -> AppConfig:
        p = config_dir() / "config.json"
        if not p.exists():
            return cls()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        if not isinstance(data, dict):
            return cls()
        cfg = cls()
        valid_fields = {f.name for f in fields(cls)}
        warnings: list[str] = []
        for key in sorted(set(data) - valid_fields):
            warnings.append(
                f"unknown config field {key!r} ignored (legacy compatibility)")
        for k, v in data.items():
            if k not in valid_fields:
                continue
            if k == "providers":
                continue
            default = getattr(cfg, k)
            coerced = _coerce_config_value(default, v)
            if coerced is _INVALID_CONFIG_VALUE:
                continue
            setattr(cfg, k, coerced)
        cfg.enabled_plugins = _normalize_enabled_plugin_ids(
            getattr(cfg, "enabled_plugins", []))
        # Legacy overlay opacity -> plate opacity.
        if "overlay_plate_opacity" not in data and "overlay_opacity" in data:
            try:
                cfg.overlay_plate_opacity = float(data["overlay_opacity"])
            except (TypeError, ValueError):
                pass
        # Legacy provider names -> single "ollama".
        raw_translators = list(cfg.translators or [])
        cfg.translators = _migrate_providers(raw_translators)
        # The old shipped ollama default was milmmt-46-1b; new installs ship
        # no default (the user picks a discovered tag). Drop the stale one.
        if (cfg.ollama_model or "").strip() == "milmmt-46-1b":
            cfg.ollama_model = ""
        # Legacy OCR trigger ids -> Luna's canonical names.
        cfg.ocr_auto_mode = _canon_mode(cfg.ocr_auto_mode)
        _normalize_anki_config(cfg)
        try:
            cfg.onboarding_step = max(0, min(4, int(cfg.onboarding_step)))
        except (TypeError, ValueError):
            cfg.onboarding_step = 0
        cfg.locale = normalize_locale_preference(getattr(cfg, "locale", "system"))
        # Legacy hotkey_trigger -> unified hotkey_capture when customized.
        raw_trigger = str(data.get("hotkey_trigger", "") or "").strip()
        raw_capture = data.get("hotkey_capture")
        if raw_trigger and raw_trigger != "F8" and raw_capture in (None, "", "F8"):
            cfg.hotkey_capture = raw_trigger
        # One-time v1 -> v2 migration for configs saved under older defaults:
        #   - overlay_show_provider defaulted to True and was frozen into disk
        #     on every save/exit even when the user never enabled it.
        #   - ocr_auto_mode defaulted to "trigger", which has no timer and
        #     translates only once on Start when global_hotkey is off.
        #   - pre-MSSIM byte-MAD thresholds (0.98/0.97) stall settling on video.
        try:
            file_ver = int(data.get("config_version", 1) or 1)
        except (TypeError, ValueError):
            file_ver = 1
        migrated = False
        if file_ver < 2:
            if data.get("overlay_show_provider") is True:
                cfg.overlay_show_provider = False
                migrated = True
            if cfg.ocr_auto_mode == "trigger" and not cfg.global_hotkey:
                cfg.ocr_auto_mode = "analysis"
                migrated = True
            if (cfg.image_stability_threshold >= 0.95
                    and cfg.image_consistency_threshold >= 0.97):
                cfg.image_stability_threshold = 0.5
                cfg.image_consistency_threshold = 0.95
                migrated = True
            cfg.config_version = 2
            migrated = True
        # Pre-wizard configs on disk belong to existing installs. They must
        # not be forced through the new setup wizard on upgrade, regardless
        # of whether the old dismissible banner was ever dismissed.
        if "onboarding_wizard_version" not in data:
            cfg.onboarding_completed = True
            cfg.onboarding_skipped = False
            cfg.onboarding_wizard_version = 1
            migrated = True
        # Decrypt API keys (plaintext values from older configs pass through).
        for name in _SECRET_FIELDS:
            setattr(cfg, name, _decrypt_secret(getattr(cfg, name, "")))

        raw_providers_present = "providers" in data
        raw_providers = data.get("providers") if raw_providers_present else None
        used_provider_list = False
        if raw_providers_present and raw_providers is None:
            warnings.append(
                "providers: null value; falling back to legacy flat provider settings")
        elif raw_providers is not None:
            if not isinstance(raw_providers, list):
                warnings.append(
                    "providers: invalid value (expected a list); falling back to legacy flat provider settings")
            else:
                decrypted = []
                for item in raw_providers:
                    if isinstance(item, dict):
                        decrypted.append(_decrypt_provider_payload(item))
                    else:
                        decrypted.append(item)
                providers = normalize_provider_instances(decrypted, warnings=warnings)
                if raw_providers and not providers:
                    warnings.append(
                        "providers: no valid provider instances found; "
                        "falling back to legacy flat provider settings")
                else:
                    cfg.providers = providers
                    _project_flat_from_providers(cfg, providers)
                    used_provider_list = True
        if not used_provider_list:
            providers = providers_from_legacy(
                raw_translators, cfg, warnings=warnings)
            cfg.providers = providers
            cfg.translators = [p.name for p in providers if p.enabled]
            # Persist the one-time legacy-flat -> provider-instance schema
            # migration on next controller startup, like the v1->v2 pass.
            migrated = True
        cfg._migrated = migrated  # type: ignore[attr-defined]
        cfg._provider_diagnostics = warnings
        cfg._legacy_snapshot = _flat_provider_snapshot(cfg)
        return cfg

    def save(self) -> None:
        # Atomic + 0600: a crash mid-write can never corrupt the config,
        # and the API keys inside stay private to this user. Secret values
        # (flat legacy fields and provider-instance keys/options) are
        # encrypted before they reach the JSON file.
        self.sync_providers()
        data = asdict(self)
        for name in _SECRET_FIELDS:
            data[name] = _encrypt_secret(data.get(name, ""))
        providers_payload = []
        for provider in data.get("providers") or []:
            if isinstance(provider, dict):
                providers_payload.append(
                    _encrypt_provider_payload(_json_safe(provider)))
        data["providers"] = providers_payload
        atomic_write_json(config_dir() / "config.json", data)

    # -- effective per-profile values -------------------------------------
    def src_for(self, profile: Profile) -> str:
        return profile.src_lang or self.src_lang

    def resolve_src_lang(self, profile: Profile, text: str) -> tuple[str, str]:
        """Return (src_lang, detected_label).

        Explicit Auto (or global auto-detect) runs script/Latin detection.  If
        detection is uncertain and a concrete source language is configured,
        fall back to that language instead of guessing English.  When the
        user chose Auto and detection is uncertain, return "Auto" so
        providers with native language detection can handle the line.  An
        empty source setting only auto-detects when global auto-detect is on;
        with auto-detect off, empty means no source language is configured.
        """
        from .textutils import guess_source_lang
        setting = (self.src_for(profile) or "").strip()
        explicit_auto = setting.lower() == "auto"
        configured = "" if (explicit_auto or not setting) else setting
        auto = bool(self.auto_detect_lang) or explicit_auto
        if auto:
            # Kanji-only phrases (e.g. "証言") stay Japanese when Japanese is the
            # configured source language; otherwise CJK without kana is Chinese.
            default_cjk = ("Japanese" if configured.lower() == "japanese"
                           else "Chinese (Simplified)")
            try:
                g = guess_source_lang(text or "", default_cjk=default_cjk)
            except Exception:
                g = ""
            if g:
                return g, g
            if configured:
                return configured, ""
            return "Auto", ""
        return configured, ""

    def ocr_color_mode_for(self, profile: Profile) -> str:
        mode = (getattr(profile, "ocr_color_mode", "") or self.ocr_color_mode or "gray").strip().lower()
        return mode if mode in ("gray", "color", "bright") else "gray"

    def ocr_vertical_for(self, profile: Profile) -> bool:
        pv = getattr(profile, "ocr_vertical_text", None)
        return bool(self.ocr_vertical_text if pv is None else pv)

    def effective_game_context(self, profile: Profile) -> tuple[str, list[dict]]:
        """Return (context_text, glossary_entries) when game context is enabled."""
        pe = getattr(profile, "game_context_enabled", None)
        enabled = bool(self.game_context_enabled if pe is None else pe)
        if not enabled:
            return "", []
        ctx = (getattr(profile, "game_context", "") or "").strip() or (self.game_context or "").strip()
        glossary = parse_glossary(self.glossary_text) + parse_glossary(
            getattr(profile, "glossary_text", "") or "")
        return ctx, glossary

    def dst_for(self, profile: Profile) -> str:
        return profile.dst_lang or self.dst_lang

    def interval_for(self, profile: Profile) -> int:
        ms = int(profile.interval_ms or self.interval_ms)
        # Luna's execution period is 0.1..100 s; clamp hand-edited values
        # into that contract so a typo can never freeze or flood the loop.
        return max(100, min(100000, ms))

    def auto_mode_for(self, profile: Profile) -> str:
        mode = (profile.ocr_auto_mode or self.ocr_auto_mode
                or "analysis").strip().lower()
        mode = _MODE_ALIASES.get(mode, mode)
        return mode if mode in ("period", "analysis", "trigger") else "analysis"

    def fast_tick_for(self, profile: Profile) -> int:
        try:
            ms = int(profile.fast_tick_ms or self.fast_tick_ms)
        except (TypeError, ValueError):
            ms = 200
        return max(100, min(2000, ms))

    def stability_for(self, profile: Profile) -> float:
        return _clamp01(profile.image_stability_threshold
                        if profile.image_stability_threshold is not None
                        else self.image_stability_threshold, 0.5)

    def consistency_for(self, profile: Profile) -> float:
        return _clamp01(profile.image_consistency_threshold
                        if profile.image_consistency_threshold is not None
                        else self.image_consistency_threshold, 0.95)

    def text_diff_for(self, profile: Profile) -> int:
        """Luna's ocr_text_diff: skip results within this edit distance."""
        v = (profile.ocr_text_diff if profile.ocr_text_diff is not None
             else self.ocr_text_diff)
        try:
            return max(0, int(v))
        except (TypeError, ValueError):
            return 3

    def trigger_delay_for(self, profile: Profile) -> int:
        v = (profile.ocr_trigger_delay_ms
             if profile.ocr_trigger_delay_ms is not None
             else self.ocr_trigger_delay_ms)
        try:
            return max(0, min(10000, int(v or 0)))
        except (TypeError, ValueError):
            return 0

    def trigger_stable_for(self, profile: Profile) -> float:
        v = (profile.ocr_trigger_stable_similarity
             if profile.ocr_trigger_stable_similarity is not None
             else self.ocr_trigger_stable_similarity)
        return _clamp01(v, 0.95)

    def input_mode_for(self, profile: Profile) -> str:
        mode = (getattr(profile, "input_mode", "") or getattr(self, "input_mode", "ocr") or "ocr").strip().lower()
        return mode if mode in ("ocr", "hook", "clipboard") else "ocr"

    def hook_backend_for(self, profile: Profile) -> str:
        be = (getattr(profile, "hook_backend", "") or getattr(self, "hook_backend", "auto") or "auto").strip().lower()
        return be or "auto"

    def hook_flush_ms_for(self, profile: Profile) -> int:
        v = getattr(profile, "hook_flush_ms", None)
        if v is None:
            v = getattr(self, "hook_flush_ms", 120)
        try:
            return max(0, min(2000, int(v)))
        except (TypeError, ValueError):
            return 120

    @classmethod
    def from_dict(cls, data: dict) -> AppConfig:
        cfg = cls()
        data = data if isinstance(data, dict) else {}
        valid_fields = {f.name for f in fields(cls)}
        warnings: list[str] = []
        for key in sorted(set(data) - valid_fields):
            warnings.append(
                f"unknown config field {key!r} ignored (legacy compatibility)")
        for k, v in data.items():
            if k not in valid_fields or k == "providers":
                continue
            default = getattr(cfg, k)
            coerced = _coerce_config_value(default, v)
            if coerced is _INVALID_CONFIG_VALUE:
                continue
            setattr(cfg, k, coerced)
        if isinstance(cfg.translators, str):
            cfg.translators = [
                s.strip() for s in cfg.translators.split(",") if s.strip()]
        elif not isinstance(cfg.translators, (list, tuple)):
            cfg.translators = ["google"]
        cfg.translators = [str(x) for x in cfg.translators]
        cfg.enabled_plugins = _normalize_enabled_plugin_ids(
            getattr(cfg, "enabled_plugins", []))
        cfg.ocr_auto_mode = _canon_mode(cfg.ocr_auto_mode)
        _normalize_anki_config(cfg)
        try:
            cfg.onboarding_step = max(0, min(4, int(cfg.onboarding_step)))
        except (TypeError, ValueError):
            cfg.onboarding_step = 0
        if data and "onboarding_wizard_version" not in data:
            # Legacy serialized config: existing install, do not force wizard.
            cfg.onboarding_completed = True
            cfg.onboarding_skipped = False
            cfg.onboarding_wizard_version = 1
        for name in _SECRET_FIELDS:
            setattr(cfg, name, _decrypt_secret(getattr(cfg, name, "")))

        raw_translators = list(cfg.translators or [])
        raw_providers_present = "providers" in data
        raw_providers = data.get("providers") if raw_providers_present else None
        used_provider_list = False
        if raw_providers_present and raw_providers is None:
            warnings.append(
                "providers: null value; falling back to legacy flat provider settings")
        elif raw_providers is not None:
            if not isinstance(raw_providers, list):
                warnings.append(
                    "providers: invalid value (expected a list); falling back to legacy flat provider settings")
            else:
                decrypted = []
                for item in raw_providers:
                    if isinstance(item, dict):
                        decrypted.append(_decrypt_provider_payload(item))
                    elif isinstance(item, ProviderConfig):
                        decrypted.append(item)
                    else:
                        decrypted.append(item)
                providers = normalize_provider_instances(decrypted, warnings=warnings)
                if raw_providers and not providers:
                    warnings.append(
                        "providers: no valid provider instances found; "
                        "falling back to legacy flat provider settings")
                else:
                    cfg.providers = providers
                    _project_flat_from_providers(cfg, providers)
                    used_provider_list = True
        if not used_provider_list:
            providers = providers_from_legacy(
                raw_translators, cfg, warnings=warnings)
            cfg.providers = providers
            cfg.translators = [p.name for p in providers if p.enabled]
        cfg.locale = normalize_locale_preference(getattr(cfg, "locale", "system"))
        cfg._provider_diagnostics = warnings
        cfg._legacy_snapshot = _flat_provider_snapshot(cfg)
        return cfg


@dataclass
class Profile:
    name: str = "default"
    region: Region = field(default_factory=Region)
    # True when region coords are window-local (picked on a pinned portal
    # window frame); False when they are global screen coords (slurp).
    region_window_local: bool = False
    # Empty / zero means "inherit the global AppConfig value".
    src_lang: str = ""
    dst_lang: str = ""
    interval_ms: int = 0
    # OCR trigger overrides (""/None = inherit the global AppConfig value).
    ocr_auto_mode: str = ""
    fast_tick_ms: int = 0
    image_stability_threshold: float | None = None
    image_consistency_threshold: float | None = None
    ocr_trigger_delay_ms: int | None = None
    ocr_trigger_stable_similarity: float | None = None
    ocr_text_diff: int | None = None
    overlay_anchor: str = ""
    overlay_offset_x: int | None = None
    overlay_offset_y: int | None = None
    # Per-profile overlay overrides (None/"" = inherit global).
    overlay_mode: str = ""
    overlay_font_pt: int | None = None
    overlay_max_width_pct: int | None = None
    overlay_max_lines: int | None = None
    overlay_plate_opacity: float | None = None
    overlay_text_opacity: float | None = None
    overlay_src_opacity: float | None = None
    overlay_show_edges: bool | None = None
    overlay_show_provider: bool | None = None
    overlay_fade_ms: int | None = None
    overlay_auto_hide_s: float | None = None
    overlay_text_color: str = ""
    overlay_plate_color: str = ""
    overlay_src_color: str = ""
    overlay_edge_color: str = ""
    overlay_font_family: str = ""
    overlay_font_weight: str = ""
    overlay_text_align: str = ""
    overlay_radius: int | None = None
    overlay_pad_x: int | None = None
    overlay_pad_y: int | None = None
    overlay_line_height: float | None = None
    overlay_show_region_edges: bool | None = None
    overlay_region_edge_color: str = ""
    overlay_region_edge_width: int | None = None
    last_used: float = 0.0
    created_at: float = 0.0
    # Luna per-game parity: executable, free-form notes, hook codes (H/R/E),
    # per-game context/glossary overrides, and extra OCR regions.
    game_exe: str = ""
    game_notes: str = ""
    game_context_enabled: bool | None = None
    game_context: str = ""
    glossary_text: str = ""
    ocr_color_mode: str = ""
    ocr_vertical_text: bool | None = None
    hook_codes: list[str] = field(default_factory=list)
    extra_regions: list = field(default_factory=list)  # [{x,y,w,h}]
    input_mode: str = ""
    hook_backend: str = ""
    hook_flush_ms: int | None = None
    hook_selected_threads: list[str] = field(default_factory=list)
    wine_prefix: str = ""

    def path(self) -> Path:
        return _profile_path(self.name)

    def valid(self) -> bool:
        return self.region.valid()

    def all_regions(self) -> list[Region]:
        regs = [self.region]
        for r in self.extra_regions or []:
            try:
                regs.append(Region(x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                                   w=int(r.get("w", 0)), h=int(r.get("h", 0))))
            except Exception:
                continue
        return [r for r in regs if r.valid()]

    def save(self) -> None:
        if not profile_name_is_valid(self.name):
            raise ValueError(f"invalid profile name: {self.name!r}")
        profiles_dir().mkdir(parents=True, exist_ok=True)
        if not self.created_at:
            self.created_at = time.time()
        data = {
            "name": self.name,
            "region": asdict(self.region),
            "region_window_local": bool(self.region_window_local),
            "src_lang": self.src_lang,
            "dst_lang": self.dst_lang,
            "interval_ms": self.interval_ms,
            "ocr_auto_mode": _canon_mode(self.ocr_auto_mode),
            "fast_tick_ms": self.fast_tick_ms,
            "image_stability_threshold": self.image_stability_threshold,
            "image_consistency_threshold": self.image_consistency_threshold,
            "ocr_trigger_delay_ms": self.ocr_trigger_delay_ms,
            "ocr_trigger_stable_similarity": self.ocr_trigger_stable_similarity,
            "ocr_text_diff": self.ocr_text_diff,
            "overlay_anchor": self.overlay_anchor,
            "overlay_offset_x": self.overlay_offset_x,
            "overlay_offset_y": self.overlay_offset_y,
            "overlay_mode": self.overlay_mode,
            "overlay_font_pt": self.overlay_font_pt,
            "overlay_max_width_pct": self.overlay_max_width_pct,
            "overlay_max_lines": self.overlay_max_lines,
            "overlay_plate_opacity": self.overlay_plate_opacity,
            "overlay_text_opacity": self.overlay_text_opacity,
            "overlay_src_opacity": self.overlay_src_opacity,
            "overlay_show_edges": self.overlay_show_edges,
            "overlay_show_provider": self.overlay_show_provider,
            "overlay_fade_ms": self.overlay_fade_ms,
            "overlay_auto_hide_s": self.overlay_auto_hide_s,
            "overlay_text_color": self.overlay_text_color,
            "overlay_plate_color": self.overlay_plate_color,
            "overlay_src_color": self.overlay_src_color,
            "overlay_edge_color": self.overlay_edge_color,
            "overlay_font_family": self.overlay_font_family,
            "overlay_font_weight": self.overlay_font_weight,
            "overlay_text_align": self.overlay_text_align,
            "overlay_radius": self.overlay_radius,
            "overlay_pad_x": self.overlay_pad_x,
            "overlay_pad_y": self.overlay_pad_y,
            "overlay_line_height": self.overlay_line_height,
            "overlay_show_region_edges": self.overlay_show_region_edges,
            "overlay_region_edge_color": self.overlay_region_edge_color,
            "overlay_region_edge_width": self.overlay_region_edge_width,
            "last_used": self.last_used,
            "created_at": self.created_at,
            "game_exe": self.game_exe,
            "game_notes": self.game_notes,
            "game_context_enabled": self.game_context_enabled,
            "game_context": self.game_context,
            "glossary_text": self.glossary_text,
            "ocr_color_mode": self.ocr_color_mode,
            "ocr_vertical_text": self.ocr_vertical_text,
            "hook_codes": list(self.hook_codes or []),
            "extra_regions": [dict(r) for r in (self.extra_regions or [])],
            "input_mode": self.input_mode,
            "hook_backend": self.hook_backend,
            "hook_flush_ms": self.hook_flush_ms,
            "hook_selected_threads": list(self.hook_selected_threads or []),
            "wine_prefix": self.wine_prefix,
        }
        # Atomic + 0600 write: a crash mid-save can never truncate a
        # profile, which would silently reset its region on next load.
        atomic_write_json(self.path(), data)

    @classmethod
    def _parse_region(cls, data: dict) -> Region:
        if not isinstance(data, dict):
            return Region()
        r = data.get("region")
        if not isinstance(r, dict):
            return Region()
        try:
            return Region(
                x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                w=int(r.get("w", 800)), h=int(r.get("h", 200)))
        except (TypeError, ValueError, OverflowError):
            return Region()

    @classmethod
    def _parse_extra(cls, data: dict) -> list:
        if not isinstance(data, dict):
            return []
        raw = data.get("extra_regions")
        if not isinstance(raw, (list, tuple)):
            return []
        out = []
        for r in raw:
            if not isinstance(r, dict):
                continue
            try:
                out.append({"x": int(r.get("x", 0)), "y": int(r.get("y", 0)),
                            "w": int(r.get("w", 0)), "h": int(r.get("h", 0))})
            except (TypeError, ValueError, OverflowError):
                continue
        return out

    @classmethod
    def _parse_str_list(cls, data: dict, key: str, limit: int = 32) -> list[str]:
        if not isinstance(data, dict) or limit <= 0:
            return []
        items = data.get(key)
        if not isinstance(items, (list, tuple)):
            return []
        out: list[str] = []
        for item in items:
            if item is None or isinstance(item, (dict, list, tuple, set)):
                continue
            text = str(item)
            if text.strip():
                out.append(text)
            if len(out) >= limit:
                break
        return out

    @classmethod
    def _parse_hooks(cls, data: dict) -> list[str]:
        return cls._parse_str_list(data, "hook_codes", limit=32)

    @classmethod
    def _from_mapping(cls, data, *, default_name: str) -> Profile:
        if not isinstance(data, dict):
            data = {}

        def text_field(key: str) -> str:
            return str(data.get(key, "") or "")

        return cls(
            name=str(data.get("name", default_name) or default_name),
            region=cls._parse_region(data),
            region_window_local=_bool_or(data.get("region_window_local"), False),
            src_lang=text_field("src_lang"),
            dst_lang=text_field("dst_lang"),
            interval_ms=_opt_int(data.get("interval_ms")) or 0,
            ocr_auto_mode=_canon_mode(str(data.get("ocr_auto_mode", "") or "")),
            fast_tick_ms=_opt_int(data.get("fast_tick_ms")) or 0,
            image_stability_threshold=_opt_float(data.get("image_stability_threshold")),
            image_consistency_threshold=_opt_float(data.get("image_consistency_threshold")),
            ocr_trigger_delay_ms=_opt_int(data.get("ocr_trigger_delay_ms")),
            ocr_trigger_stable_similarity=_opt_float(data.get("ocr_trigger_stable_similarity")),
            ocr_text_diff=_opt_int(data.get("ocr_text_diff")),
            overlay_anchor=text_field("overlay_anchor"),
            overlay_offset_x=_opt_int(data.get("overlay_offset_x")),
            overlay_offset_y=_opt_int(data.get("overlay_offset_y")),
            overlay_mode=text_field("overlay_mode"),
            overlay_font_pt=_opt_int(data.get("overlay_font_pt")),
            overlay_max_width_pct=_opt_int(data.get("overlay_max_width_pct")),
            overlay_max_lines=_opt_int(data.get("overlay_max_lines")),
            overlay_plate_opacity=_opt_float(data.get("overlay_plate_opacity")),
            overlay_text_opacity=_opt_float(data.get("overlay_text_opacity")),
            overlay_src_opacity=_opt_float(data.get("overlay_src_opacity")),
            overlay_show_edges=_opt_bool(data.get("overlay_show_edges")),
            overlay_show_provider=_opt_bool(data.get("overlay_show_provider")),
            overlay_fade_ms=_opt_int(data.get("overlay_fade_ms")),
            overlay_auto_hide_s=_opt_float(data.get("overlay_auto_hide_s")),
            overlay_text_color=text_field("overlay_text_color"),
            overlay_plate_color=text_field("overlay_plate_color"),
            overlay_src_color=text_field("overlay_src_color"),
            overlay_edge_color=text_field("overlay_edge_color"),
            overlay_font_family=text_field("overlay_font_family"),
            overlay_font_weight=text_field("overlay_font_weight"),
            overlay_text_align=text_field("overlay_text_align"),
            overlay_radius=_opt_int(data.get("overlay_radius")),
            overlay_pad_x=_opt_int(data.get("overlay_pad_x")),
            overlay_pad_y=_opt_int(data.get("overlay_pad_y")),
            overlay_line_height=_opt_float(data.get("overlay_line_height")),
            overlay_show_region_edges=_opt_bool(data.get("overlay_show_region_edges")),
            overlay_region_edge_color=text_field("overlay_region_edge_color"),
            overlay_region_edge_width=_opt_int(data.get("overlay_region_edge_width")),
            last_used=_opt_float(data.get("last_used")) or 0.0,
            created_at=_opt_float(data.get("created_at")) or 0.0,
            game_exe=text_field("game_exe"),
            game_notes=text_field("game_notes"),
            game_context_enabled=_opt_bool(data.get("game_context_enabled")),
            game_context=text_field("game_context"),
            glossary_text=text_field("glossary_text"),
            ocr_color_mode=text_field("ocr_color_mode"),
            ocr_vertical_text=_opt_bool(data.get("ocr_vertical_text")),
            hook_codes=cls._parse_hooks(data),
            extra_regions=cls._parse_extra(data),
            input_mode=text_field("input_mode"),
            hook_backend=text_field("hook_backend"),
            hook_flush_ms=_opt_int(data.get("hook_flush_ms")),
            hook_selected_threads=cls._parse_str_list(data, "hook_selected_threads", limit=32),
            wine_prefix=text_field("wine_prefix"),
        )

    @classmethod
    def load(cls, name: str) -> Profile:
        raw_name = name if isinstance(name, str) else str(name or "")
        safe_name = _safe_profile_name(raw_name)
        if _profile_name_is_path_safe(raw_name) and raw_name != safe_name:
            exact = _profile_candidate_path(raw_name)
            if exact is not None and exact.exists():
                safe_name = raw_name
        p = _profile_candidate_path(safe_name)
        if p is None:
            # Traversal-shaped name or a symlink escaping profiles_dir().
            safe_name = "default"
            p = _profile_path(safe_name)
        else:
            legacy_name = not profile_name_is_valid(safe_name)
            if legacy_name and not p.exists():
                # Missing legacy profile: preserve the historical default
                # fallback instead of surfacing an unsaveable profile name.
                safe_name = "default"
                p = _profile_path(safe_name)
        if not p.exists():
            return cls(name=safe_name)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return cls(name=safe_name)
        if not isinstance(data, dict):
            return cls(name=safe_name)
        profile = cls._from_mapping(data, default_name=safe_name)
        if profile.name != safe_name:
            profile.name = safe_name
        raw_created = data.get("created_at")
        parsed_created = _opt_float(raw_created)
        # Legacy profiles without created_at (or with an explicit zero) fall
        # back to file mtime; malformed timestamps keep the 0.0 default.
        if raw_created in (None, "") or parsed_created == 0.0:
            try:
                profile.created_at = float(p.stat().st_mtime)
            except Exception:
                profile.created_at = 0.0
        return profile

    @classmethod
    def from_dict(cls, data: dict) -> Profile:
        return cls._from_mapping(data, default_name="default")

    @classmethod
    def list_names(cls) -> list[str]:
        d = profiles_dir()
        if not d.exists():
            return ["default"]
        names: list[str] = []
        for p in d.glob("*.json"):
            stem = p.stem
            if not _profile_name_is_path_safe(stem):
                continue
            candidate = _profile_candidate_path(stem, d)
            if candidate is None:
                continue
            try:
                if candidate.is_file():
                    names.append(stem)
            except OSError:
                continue
        return sorted(names) or ["default"]


_INVALID_CONFIG_VALUE = object()


def _coerce_config_value(default, value):
    """Coerce one AppConfig field value, returning sentinel when invalid.

    Shared by ``AppConfig.load`` and ``AppConfig.from_dict`` so both paths
    accept/reject the same JSON shapes (notably boolean strings/numbers).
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
    """Parse newline-separated 'find => replace' rules (prefix 're:' for regex)."""
    from .textprocess import ReplaceRule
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
