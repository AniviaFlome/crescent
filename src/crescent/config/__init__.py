"""App config + generic profiles. Stdlib only, no game presets.

Provider-instance migration/fallback contract
--------------------------------------------------------
* ``providers`` is the canonical ordered list of named provider instances.
  ``translators`` remains a projection of enabled instance names and the
  legacy flat provider fields are synchronized projections for older UI/API
  callers.
* Legacy configs without ``providers`` are migrated from ``translators`` and
  the flat fields; the old flat fields remain populated so rollback to a
  previous build keeps working. Saving writes both representations.
* Anything migration cannot map is never silently dropped: unknown provider
  instance fields are preserved under ``extra`` and unknown/unsupported
  provider types stay as ordered instances that report an actionable error at
  call time. Every such fallback is listed in ``provider_diagnostics`` and
  surfaced by diagnostics/status reports. Malformed ``providers`` values fall
  back to the legacy flat fields with a diagnostic instead of crashing load.
* Provider-instance credentials use the same ``enc:v1:`` at-rest encryption
  as the flat API keys and are redacted from diagnostics.
"""
from __future__ import annotations

# Preserve the stdlib/imported top-level names the old module exposed.
import copy
import json
import math
import os
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from ..atomicio import atomic_write_bytes, atomic_write_json
from ..i18n import normalize_locale_preference
from .appconfig import AppConfig
from .coercion import (
    _INVALID_CONFIG_VALUE,
    _MODE_ALIASES,
    _bool_or,
    _canon_anki_context_content,
    _canon_anki_duplicate_policy,
    _canon_mode,
    _clamp01,
    _coerce_config_value,
    _normalize_anki_config,
    _normalize_anki_tags,
    _opt_bool,
    _opt_float,
    _opt_int,
    parse_glossary,
    parse_replace_rules,
)
from .paths import (
    _PORTAL_RESTORE_FILE,
    PROFILE_NAME_MAX_BYTES,
    PROFILE_NAME_MAX_LENGTH,
    PortalRestoreTokenStore,
    _profile_candidate_path,
    _profile_name_is_path_safe,
    _profile_path,
    _safe_profile_name,
    config_dir,
    portal_restore_path,
    profile_name_is_valid,
    profiles_dir,
)
from .profile import Profile
from .providers import (
    _PLUGIN_PROVIDER_PREFIX,
    _PROVIDER_FLAT_FIELDS,
    _PROVIDER_KNOWN_TYPES,
    _PROVIDER_LLAMACPP_TYPES,
    _PROVIDER_OLLAMA_TYPES,
    _PROVIDER_OPENAI_TYPES,
    _PROVIDER_SECRET_OPTION_NAMES,
    PROVIDER_FIELDS,
    ProviderConfig,
    ProviderInstance,
    _collapse_legacy_provider_name,
    _collect_provider_keys,
    _flat_get,
    _flat_provider_snapshot,
    _instance_type_lower,
    _is_known_provider_type,
    _is_plugin_provider_type,
    _json_safe,
    _legacy_provider_instance_for_name,
    _migrate_providers,
    _normalize_enabled_plugin_ids,
    _parse_legacy_provider_name,
    _project_flat_from_providers,
    _reconcile_providers_with_flat,
    _select_legacy_targets,
    normalize_provider_instances,
    providers_from_legacy,
)
from .region import Region
from .secrets import (
    _NORMALIZED_FLAT_SECRET_FIELDS,
    _SAFE_TOKEN_KEY_PREFIXES,
    _SECRET_FIELDS,
    _SECRET_KEY_EXACT,
    _SECRET_KEY_FILE,
    _SECRET_KEY_SUBSTRINGS,
    _SECRET_PREFIX,
    SecretEncryptionError,
    _decrypt_provider_payload,
    _decrypt_secret,
    _encrypt_provider_payload,
    _encrypt_secret,
    _is_provider_secret_key,
    _map_secret_values,
    _normalize_secret_key_name,
    _regenerate_secret_key,
    _secret_key,
    _strip_provider_secrets,
    _valid_secret_key,
    secrets_available,
)

__all__ = [
    "PROFILE_NAME_MAX_BYTES",
    "PROFILE_NAME_MAX_LENGTH",
    "PROVIDER_FIELDS",
    "_INVALID_CONFIG_VALUE",
    "_MODE_ALIASES",
    "_NORMALIZED_FLAT_SECRET_FIELDS",
    "_PLUGIN_PROVIDER_PREFIX",
    "_PORTAL_RESTORE_FILE",
    "_PROVIDER_FLAT_FIELDS",
    "_PROVIDER_KNOWN_TYPES",
    "_PROVIDER_LLAMACPP_TYPES",
    "_PROVIDER_OLLAMA_TYPES",
    "_PROVIDER_OPENAI_TYPES",
    "_PROVIDER_SECRET_OPTION_NAMES",
    "_SAFE_TOKEN_KEY_PREFIXES",
    "_SECRET_FIELDS",
    "_SECRET_KEY_EXACT",
    "_SECRET_KEY_FILE",
    "_SECRET_KEY_SUBSTRINGS",
    "_SECRET_PREFIX",
    "AppConfig",
    "Path",
    "PortalRestoreTokenStore",
    "Profile",
    "ProviderConfig",
    "ProviderInstance",
    "Region",
    "SecretEncryptionError",
    "_bool_or",
    "_canon_anki_context_content",
    "_canon_anki_duplicate_policy",
    "_canon_mode",
    "_clamp01",
    "_coerce_config_value",
    "_collapse_legacy_provider_name",
    "_collect_provider_keys",
    "_decrypt_provider_payload",
    "_decrypt_secret",
    "_encrypt_provider_payload",
    "_encrypt_secret",
    "_flat_get",
    "_flat_provider_snapshot",
    "_instance_type_lower",
    "_is_known_provider_type",
    "_is_plugin_provider_type",
    "_is_provider_secret_key",
    "_json_safe",
    "_legacy_provider_instance_for_name",
    "_map_secret_values",
    "_migrate_providers",
    "_normalize_anki_config",
    "_normalize_anki_tags",
    "_normalize_enabled_plugin_ids",
    "_normalize_secret_key_name",
    "_opt_bool",
    "_opt_float",
    "_opt_int",
    "_parse_legacy_provider_name",
    "_profile_candidate_path",
    "_profile_name_is_path_safe",
    "_profile_path",
    "_project_flat_from_providers",
    "_reconcile_providers_with_flat",
    "_regenerate_secret_key",
    "_safe_profile_name",
    "_secret_key",
    "_select_legacy_targets",
    "_strip_provider_secrets",
    "_valid_secret_key",
    "asdict",
    "atomic_write_bytes",
    "atomic_write_json",
    "config_dir",
    "copy",
    "dataclass",
    "field",
    "fields",
    "json",
    "math",
    "normalize_locale_preference",
    "normalize_provider_instances",
    "os",
    "parse_glossary",
    "parse_replace_rules",
    "portal_restore_path",
    "profile_name_is_valid",
    "profiles_dir",
    "providers_from_legacy",
    "secrets_available",
    "time",
]
