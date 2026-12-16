"""Config root/profile paths and portal restore token storage."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from ..atomicio import atomic_write_json


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "crescent"


def _root_attribute_override(name: str, canonical):
    """Return a monkeypatched ``crescent.config`` attribute when it differs.

    Tests patch path helpers on the package root (the old module surface).
    Submodules resolve those overrides lazily through ``sys.modules`` so they
    observe them at call time without importing ``crescent.config`` at module
    import time. Returning ``None`` when the root holds the canonical object
    avoids recursion.
    """
    root = sys.modules.get("crescent.config")
    if root is None:
        return None
    candidate = getattr(root, name, None)
    if candidate is None or candidate is canonical:
        return None
    return candidate


def _resolve_config_dir() -> Path:
    override = _root_attribute_override("config_dir", config_dir)
    if override is not None:
        return Path(override())
    return config_dir()


def profiles_dir() -> Path:
    return _resolve_config_dir() / "profiles"


def _resolve_profiles_dir() -> Path:
    override = _root_attribute_override("profiles_dir", profiles_dir)
    if override is not None:
        return Path(override())
    return profiles_dir()


_PORTAL_RESTORE_FILE = "portal_restore_tokens.json"


def portal_restore_path() -> Path:
    return _resolve_config_dir() / _PORTAL_RESTORE_FILE


def _resolve_portal_restore_path() -> Path:
    override = _root_attribute_override("portal_restore_path", portal_restore_path)
    if override is not None:
        return Path(override())
    return portal_restore_path()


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
        return self._path if self._path is not None else _resolve_portal_restore_path()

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

    Canonical names and path-safe legacy stems are preserved verbatim so they
    can be addressed without aliasing ``default.json``. Traversal-shaped names
     still fall back to default.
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
    base = _resolve_profiles_dir() if base is None else base
    candidate = base / f"{name}.json"
    try:
        resolved_base = base.resolve()
        if candidate.resolve().parent != resolved_base:
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return candidate


def _profile_path(name: str) -> Path:
    base = _resolve_profiles_dir()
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
