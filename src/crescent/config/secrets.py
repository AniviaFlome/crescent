"""Secret encryption and provider payload redaction helpers."""
from __future__ import annotations

import copy
import os
import sys
from pathlib import Path

from ..atomicio import atomic_write_bytes
from .paths import _resolve_config_dir

# API keys are encrypted at rest in config.json. The Fernet key lives in a
# separate 0600 file in the same directory; config.json can be copied,
# backed up or pasted into a bug report without leaking the keys.
_SECRET_FIELDS = ("ocrspace_api_key", "gvision_api_key",
                  "deepl_api_key", "openai_api_key")
_SECRET_PREFIX = "enc:v1:"
_SECRET_KEY_FILE = "secret.key"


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
# credential.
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
        out["keys"] = [_resolve_encrypt_secret(k) for k in keys]
    for field_name in ("options", "extra"):
        if isinstance(out.get(field_name), dict):
            out[field_name] = _map_secret_values(
                out[field_name], _resolve_encrypt_secret)
    return out


def _decrypt_provider_payload(data: dict) -> dict:
    out = copy.deepcopy(data)
    keys = out.get("keys")
    if isinstance(keys, list):
        out["keys"] = [_resolve_decrypt_secret(k) for k in keys]
    for field_name in ("options", "extra"):
        if isinstance(out.get(field_name), dict):
            out[field_name] = _map_secret_values(
                out[field_name], _resolve_decrypt_secret)
    return out


def secrets_available() -> bool:
    """True when the optional ``cryptography`` dependency is importable."""
    try:
        from cryptography.fernet import Fernet  # noqa: F401
    except Exception:
        return False
    return True


class SecretEncryptionError(RuntimeError):
    """Raised when a secret cannot be encrypted safely."""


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
    path = _resolve_config_dir() / _SECRET_KEY_FILE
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
        key = _resolve_secret_key(create=True)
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
    key = _resolve_secret_key(create=False)
    if key is None:
        return ""
    try:
        from cryptography.fernet import Fernet

        raw = Fernet(key).decrypt(text[len(_SECRET_PREFIX):].encode("ascii"))
        return raw.decode("utf-8")
    except Exception:
        # A missing/replaced key must not crash startup or leak the blob.
        return ""


def _root_attribute_override(name: str, canonical):
    root = sys.modules.get("crescent.config")
    if root is None:
        return None
    candidate = getattr(root, name, None)
    if candidate is None or candidate is canonical:
        return None
    return candidate


def _resolve_secret_key(create: bool = False) -> bytes | None:
    override = _root_attribute_override("_secret_key", _secret_key)
    if override is not None:
        return override(create=create)
    return _secret_key(create=create)


def _resolve_encrypt_secret(value) -> str:
    override = _root_attribute_override("_encrypt_secret", _encrypt_secret)
    if override is not None:
        return override(value)
    return _encrypt_secret(value)


def _resolve_decrypt_secret(value) -> str:
    override = _root_attribute_override("_decrypt_secret", _decrypt_secret)
    if override is not None:
        return override(value)
    return _decrypt_secret(value)

