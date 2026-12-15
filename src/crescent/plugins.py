"""Opt-in user translator plugins.

Plugins are single-file Python modules in ``<config_dir>/plugins/<id>.py``.
They are **never imported or executed by default**. Discovery/listing reads
module metadata statically with ``ast``; a module is imported and its
``register()`` function called only when its id appears in an explicit
``enabled_plugins`` list (``AppConfig.enabled_plugins`` defaults to ``[]``).

Module contract
---------------
Optional static metadata constants (literal strings, readable without import):

    PLUGIN_NAME = "My translator"
    PLUGIN_DESCRIPTION = "Short description shown in Settings"
    PLUGIN_VERSION = "1.0"

Required module-level callable::

    def register():
        return {
            "id": "echo",
            "name": "Echo",
            "description": "Repeats source text",
            "translator": EchoTranslator,  # class or factory callable
        }

``register()`` may return one descriptor mapping/object or a list/tuple of
them. Each descriptor needs a non-empty ``id`` (letters, digits, ``_``, ``.``,
``-``; no ``:``) and a callable ``translator``. ``name``/``description`` are
optional strings. A translator class/factory is called with any keyword
arguments from ``instance``, ``provider``, ``keys``, ``options``, ``endpoint``,
``model`` and ``api_key`` that its signature declares (a zero-argument
class/factory works too). The resulting object must expose
``translate(text, src, dst, context=None) -> TranslateResult``.

Provider instances address a registered translator with the type
``plugin:<plugin-id>:<translator-id>`` (``plugin:<plugin-id>`` is accepted as
a shorthand when the plugin registers exactly one translator, or one whose id
equals the plugin id).

Failure isolation: import, ``register()``, factory, descriptor validation and
``translate()`` failures are all caught per plugin. Disabled/unknown plugins
are represented by an actionable non-retryable error translator without ever
importing the module. Plugins run in-process with the user's full privileges;
only enable trusted code. Credentials and secret-named options are redacted
from translation error messages, and diagnostics never include key material.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import inspect
import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from . import config as _config
from .config import (
    ProviderConfig,
    _is_provider_secret_key,
    _normalize_enabled_plugin_ids,
)
from .translate.base import TranslateError, TranslateResult, Translator

PLUGIN_PROVIDER_PREFIX = "plugin:"
_PLUGIN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_DESCRIPTOR_ID_RE = _PLUGIN_ID_RE
_MAX_PROVIDERS = 64
_MAX_PLUGIN_BYTES = 2 * 1024 * 1024
_MAX_ERROR_CHARS = 400
_MAX_TEXT_CHARS = 300


class PluginError(RuntimeError):
    """Base class for isolated plugin load/contract failures."""


class PluginLoadError(PluginError):
    """The plugin module could not be imported."""


class PluginContractError(PluginError):
    """The plugin module did not satisfy the register()/Translator contract."""


@dataclass(frozen=True)
class _Descriptor:
    id: str
    name: str
    description: str
    translator: object


@dataclass(frozen=True)
class _LoadedPlugin:
    plugin_id: str
    path: Path
    mtime_ns: int
    size: int
    name: str
    description: str
    version: str
    descriptors: tuple[_Descriptor, ...]


_LOCK = threading.RLock()
_CACHE: dict[str, _LoadedPlugin] = {}


def plugins_dir() -> Path:
    """Directory scanned for opt-in translator plugin modules."""
    return _config.config_dir() / "plugins"


def normalize_enabled_plugins(values) -> list[str]:
    """Normalize the explicit opt-in enabled plugin id list."""
    return _normalize_enabled_plugin_ids(values)


def _redact(text: str, secrets=()) -> str:
    out = str(text or "")
    for secret in sorted(
            {str(s) for s in (secrets or ()) if s is not None and len(str(s)) >= 3},
            key=len, reverse=True):
        if secret in out:
            out = out.replace(secret, "***")
    try:
        from .logging_setup import _redact_text
        out = _redact_text(out, list(secrets or ()))
    except Exception:
        pass
    return out


def _safe_error(exc, secrets=()) -> str:
    if isinstance(exc, str):
        text = exc
    else:
        try:
            detail = str(exc)
        except Exception:
            detail = "<unprintable error>"
        text = f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
    text = _redact(text, secrets).replace("\n", " ").strip()
    if len(text) > _MAX_ERROR_CHARS:
        text = text[:_MAX_ERROR_CHARS - 1].rstrip() + "…"
    return text


def _collect_instance_secrets(instance: ProviderConfig) -> list[str]:
    secrets: list[str] = []

    def add(value) -> None:
        if isinstance(value, str) and value and value not in secrets:
            secrets.append(value)

    def walk(value, *, secret: bool = False) -> None:
        if isinstance(value, str):
            if secret:
                add(value)
            return
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, secret=secret or _is_provider_secret_key(key))
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item, secret=secret)

    for key in (instance.keys or []):
        add(str(key))
    walk(instance.options or {})
    walk(instance.extra or {})
    return secrets


# ---------------------------------------------------------------------------
# Static (non-executing) discovery
# ---------------------------------------------------------------------------

def _static_metadata(path: Path) -> dict:
    """Read safe metadata and syntax/register shape without executing code."""
    try:
        stat = path.stat()
        if stat.st_size > _MAX_PLUGIN_BYTES:
            return {
                "error": f"plugin file is too large ({stat.st_size} bytes; max {_MAX_PLUGIN_BYTES})",
                "name": "", "description": "", "version": "",
                "has_register": False,
            }
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return {
            "error": f"cannot read plugin file: {_safe_error(exc)}",
            "name": "", "description": "", "version": "",
            "has_register": False,
        }
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        line = f" line {exc.lineno}" if exc.lineno else ""
        return {
            "error": f"Python syntax error{line}: {exc.msg or exc}",
            "name": "", "description": "", "version": "",
            "has_register": False,
        }
    except (ValueError, TypeError, MemoryError) as exc:
        return {
            "error": f"cannot parse plugin file: {_safe_error(exc)}",
            "name": "", "description": "", "version": "",
            "has_register": False,
        }
    meta = {
        "name": "",
        "description": "",
        "version": "",
        "has_register": False,
        "error": "",
    }
    doc = ast.get_docstring(tree) or ""
    if doc.strip():
        meta["description"] = doc.strip().splitlines()[0].strip()[:_MAX_TEXT_CHARS]
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "register":
                meta["has_register"] = True
            continue
        targets: list[ast.expr] = []
        value = None
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
            value = node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
            value = node.value
        if value is None:
            continue
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            if target.id == "register":
                meta["has_register"] = True
            elif target.id in ("PLUGIN_NAME", "PLUGIN_DESCRIPTION", "PLUGIN_VERSION"):
                try:
                    literal = ast.literal_eval(value)
                except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                    continue
                if isinstance(literal, str):
                    key = {
                        "PLUGIN_NAME": "name",
                        "PLUGIN_DESCRIPTION": "description",
                        "PLUGIN_VERSION": "version",
                    }[target.id]
                    meta[key] = literal.strip()[:_MAX_TEXT_CHARS]
    return meta


def _scan_plugin_files() -> list[Path]:
    base = plugins_dir()
    try:
        if not base.is_dir():
            return []
        candidates = []
        for path in base.iterdir():
            if path.name.startswith("_") or path.suffix != ".py":
                continue
            plugin_id = path.stem
            if not _PLUGIN_ID_RE.match(plugin_id):
                continue
            try:
                if not path.is_file():
                    continue
            except OSError:
                continue
            candidates.append(path)
        candidates.sort(key=lambda p: (p.stem.lower(), p.stem))
        return candidates
    except OSError:
        return []


# ---------------------------------------------------------------------------
# Explicit, isolated loading/validation
# ---------------------------------------------------------------------------

def _descriptor_field(item, name: str, default=None):
    if isinstance(item, dict):
        return item.get(name, default)
    if isinstance(item, (str, bytes, bytearray, int, float, bool)) or item is None:
        return default
    return getattr(item, name, default)


def _validate_register_result(plugin_id: str, result) -> tuple[_Descriptor, ...]:
    if result is None:
        raise PluginContractError(
            f"plugin '{plugin_id}': register() returned None; "
            "expected a descriptor or list of descriptors")
    items = result if isinstance(result, (list, tuple)) else [result]
    if not items:
        raise PluginContractError(
            f"plugin '{plugin_id}': register() returned no translator descriptors")
    if len(items) > _MAX_PROVIDERS:
        raise PluginContractError(
            f"plugin '{plugin_id}': register() returned {len(items)} descriptors "
            f"(max {_MAX_PROVIDERS})")
    descriptors: list[_Descriptor] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        desc_id = str(_descriptor_field(item, "id", "") or "").strip()
        if not desc_id:
            raise PluginContractError(
                f"plugin '{plugin_id}': descriptor[{index}] is missing required 'id'")
        if not _DESCRIPTOR_ID_RE.match(desc_id):
            raise PluginContractError(
                f"plugin '{plugin_id}': descriptor id {desc_id!r} is invalid "
                "(use letters, digits, '_', '.', '-'; no ':')")
        if desc_id in seen:
            raise PluginContractError(
                f"plugin '{plugin_id}': duplicate translator id {desc_id!r}")
        seen.add(desc_id)
        translator = _descriptor_field(item, "translator", None)
        if not callable(translator):
            raise PluginContractError(
                f"plugin '{plugin_id}': descriptor {desc_id!r} must provide a "
                "callable 'translator' class or factory")
        if inspect.isclass(translator) and not callable(
                getattr(translator, "translate", None)):
            raise PluginContractError(
                f"plugin '{plugin_id}': descriptor {desc_id!r} translator class "
                "must implement translate(text, src, dst, context=None)")
        name = str(_descriptor_field(item, "name", "") or desc_id).strip()
        description = str(_descriptor_field(item, "description", "") or "").strip()
        descriptors.append(_Descriptor(
            id=desc_id,
            name=name[:120] or desc_id,
            description=description[:_MAX_TEXT_CHARS],
            translator=translator,
        ))
    return tuple(descriptors)


def _entry_fingerprint(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return int(stat.st_mtime_ns), int(stat.st_size)


def _load_plugin(plugin_id: str, path: Path, *, static: dict | None = None) -> _LoadedPlugin:
    if not _PLUGIN_ID_RE.match(str(plugin_id or "")):
        raise PluginLoadError(f"invalid plugin id {plugin_id!r}")
    try:
        mtime_ns, size = _entry_fingerprint(path)
    except OSError as exc:
        raise PluginLoadError(
            f"plugin '{plugin_id}' cannot be read: {_safe_error(exc)}") from exc
    with _LOCK:
        cached = _CACHE.get(plugin_id)
        if (cached is not None and cached.path == path
                and cached.mtime_ns == mtime_ns and cached.size == size):
            return cached

        static = static if static is not None else _static_metadata(path)
        if static.get("error"):
            raise PluginLoadError(f"plugin '{plugin_id}': {static['error']}")
        if not static.get("has_register"):
            raise PluginContractError(
                f"plugin '{plugin_id}': module must define a callable module-level "
                "register() function")

        safe_name = re.sub(r"[^A-Za-z0-9_]", "_", plugin_id)
        digest = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:8]
        module_name = f"_crescent_plugin_{safe_name}_{digest}"
        module = None
        try:
            spec = importlib.util.spec_from_file_location(module_name, str(path))
            if spec is None or spec.loader is None:
                raise PluginLoadError(
                    f"plugin '{plugin_id}': cannot create import spec")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
        except PluginError:
            raise
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            raise PluginLoadError(
                f"plugin '{plugin_id}' failed to import: {_safe_error(exc)}") from exc
        finally:
            if module is not None and sys.modules.get(module_name) is module:
                sys.modules.pop(module_name, None)

        try:
            register = getattr(module, "register", None)
            if not callable(register):
                raise PluginContractError(
                    f"plugin '{plugin_id}': module must define a callable register() function")
            result = register()
        except PluginError:
            raise
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            raise PluginContractError(
                f"plugin '{plugin_id}' register() failed: {_safe_error(exc)}") from exc

        descriptors = _validate_register_result(plugin_id, result)
        meta = _static_metadata(path)
        name = str(getattr(module, "PLUGIN_NAME", "") or "").strip()
        description = str(getattr(module, "PLUGIN_DESCRIPTION", "") or "").strip()
        version = str(getattr(module, "PLUGIN_VERSION", "") or "").strip()
        if not name:
            name = meta.get("name") or plugin_id
        if not description:
            description = meta.get("description") or ""
        loaded = _LoadedPlugin(
            plugin_id=plugin_id,
            path=path,
            mtime_ns=mtime_ns,
            size=size,
            name=name[:120] or plugin_id,
            description=description[:_MAX_TEXT_CHARS],
            version=version[:40],
            descriptors=descriptors,
        )
        _CACHE[plugin_id] = loaded
        return loaded


def clear_cache() -> None:
    """Drop the in-process plugin module cache (tests/diagnostics refresh)."""
    with _LOCK:
        _CACHE.clear()


def _base_entry(plugin_id: str, path: Path, *, enabled: bool) -> dict:
    return {
        "id": plugin_id,
        "name": plugin_id,
        "version": "",
        "description": "",
        "path": str(path),
        "enabled": bool(enabled),
        "status": "disabled" if not enabled else "error",
        "loaded": False,
        "error": "",
        "providers": [],
        "translatorCount": 0,
    }


def _provider_entries(plugin_id: str, loaded: _LoadedPlugin) -> list[dict]:
    return [{
        "id": desc.id,
        "providerType": f"{PLUGIN_PROVIDER_PREFIX}{plugin_id}:{desc.id}",
        "name": desc.name,
        "description": desc.description,
    } for desc in loaded.descriptors]


def discover_plugins(enabled_plugins=None) -> list[dict]:
    """List installed plugins and validate explicitly enabled ones.

    Disabled modules are inspected statically only; they are never imported.
    Enabled modules are imported and their register() contract validated in
    isolation. Every failure becomes an ``error`` entry instead of raising.
    """
    enabled = _normalize_enabled_plugin_ids(enabled_plugins)
    enabled_set = set(enabled)
    entries: list[dict] = []
    seen: set[str] = set()
    for path in _scan_plugin_files():
        plugin_id = path.stem
        if plugin_id in seen:
            continue
        seen.add(plugin_id)
        is_enabled = plugin_id in enabled_set
        entry = _base_entry(plugin_id, path, enabled=is_enabled)
        static = _static_metadata(path)
        if static.get("error"):
            entry["status"] = "error"
            entry["error"] = static["error"]
            entries.append(entry)
            continue
        if not static.get("has_register"):
            entry["status"] = "error"
            entry["error"] = "module must define a callable module-level register() function"
            entries.append(entry)
            continue
        entry["name"] = static.get("name") or plugin_id
        entry["description"] = static.get("description") or ""
        entry["version"] = static.get("version") or ""
        if not is_enabled:
            entry["status"] = "disabled"
            entries.append(entry)
            continue
        try:
            loaded = _load_plugin(plugin_id, path, static=static)
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            entry["status"] = "error"
            entry["error"] = _safe_error(exc)
            entries.append(entry)
            continue
        entry["status"] = "ready"
        entry["loaded"] = True
        entry["name"] = loaded.name
        entry["description"] = loaded.description
        entry["version"] = loaded.version
        entry["providers"] = _provider_entries(plugin_id, loaded)
        entry["translatorCount"] = len(entry["providers"])
        entries.append(entry)

    for plugin_id in enabled:
        if plugin_id in seen:
            continue
        synthetic = plugins_dir() / f"{plugin_id}.py" if _PLUGIN_ID_RE.match(plugin_id) else plugins_dir()
        entry = _base_entry(plugin_id, synthetic, enabled=True)
        if not _PLUGIN_ID_RE.match(plugin_id):
            entry["status"] = "error"
            entry["error"] = f"invalid plugin id {plugin_id!r}"
        else:
            entry["status"] = "error"
            entry["error"] = (
                f"enabled plugin '{plugin_id}' is not installed "
                f"(expected {synthetic.name} in {plugins_dir()})")
        entries.append(entry)
    return entries


def list_plugins(enabled_plugins=None) -> list[dict]:
    """Alias for discover_plugins() returning JSON-safe plugin entries."""
    return discover_plugins(enabled_plugins)


def plugin_diagnostics(entries) -> list[str]:
    """Actionable diagnostics lines for plugin entries with errors."""
    out: list[str] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        error = str(entry.get("error") or "")
        if error:
            out.append(f"plugin '{entry.get('id', '?')}': {error}")
    return out


def plugin_snapshot(enabled_plugins=None) -> dict:
    """Worker-safe JSON snapshot: entries, diagnostics, directory, enabled ids."""
    enabled = _normalize_enabled_plugin_ids(enabled_plugins)
    try:
        entries = discover_plugins(enabled)
    except KeyboardInterrupt:
        raise
    except BaseException as exc:
        entries = []
        return {
            "plugins": entries,
            "diagnostics": [f"plugin discovery failed: {_safe_error(exc)}"],
            "directory": str(plugins_dir()),
            "enabled": enabled,
        }
    return {
        "plugins": entries,
        "diagnostics": plugin_diagnostics(entries),
        "directory": str(plugins_dir()),
        "enabled": enabled,
    }


# ---------------------------------------------------------------------------
# Provider type parsing / runtime translator isolation
# ---------------------------------------------------------------------------

def plugin_provider_type(plugin_id: str, descriptor_id: str = "") -> str:
    base = f"{PLUGIN_PROVIDER_PREFIX}{plugin_id}"
    return f"{base}:{descriptor_id}" if descriptor_id else base


def parse_plugin_provider_type(provider_type: str) -> tuple[str, str]:
    """Return (plugin_id, descriptor_id_or_empty) for a plugin provider type."""
    raw = str(provider_type or "").strip()
    if not raw.lower().startswith(PLUGIN_PROVIDER_PREFIX):
        raise ValueError(f"not a plugin provider type: {raw!r}")
    rest = raw.split(":", 1)[1].strip()
    if not rest:
        raise ValueError("missing plugin id")
    parts = rest.split(":", 1)
    plugin_id = parts[0].strip()
    descriptor_id = parts[1].strip() if len(parts) > 1 else ""
    if not _PLUGIN_ID_RE.match(plugin_id):
        raise ValueError(f"invalid plugin id {plugin_id!r}")
    if descriptor_id and not _DESCRIPTOR_ID_RE.match(descriptor_id):
        raise ValueError(f"invalid translator id {descriptor_id!r}")
    return plugin_id, descriptor_id


def _unavailable(instance: ProviderConfig, provider_type: str, message: str) -> Translator:
    return PluginUnavailableTranslator(
        instance.name, provider_type or instance.type, message)


def _instantiate_translator(factory, instance: ProviderConfig):
    available = {
        "instance": instance,
        "provider": instance,
        "keys": [str(k) for k in (instance.keys or []) if str(k)],
        "options": dict(instance.options or {}),
        "endpoint": str(instance.endpoint or ""),
        "model": str(instance.model or ""),
        "api_key": str(instance.keys[0]) if instance.keys else "",
    }
    try:
        signature = inspect.signature(factory)
    except (TypeError, ValueError):
        return factory()
    kwargs: dict = {}
    has_var_kwargs = False
    for name, param in signature.parameters.items():
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            has_var_kwargs = True
            continue
        if param.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.VAR_POSITIONAL):
            continue
        if name in available:
            kwargs[name] = available[name]
    if has_var_kwargs:
        for key, value in available.items():
            kwargs.setdefault(key, value)
    return factory(**kwargs)


def build_plugin_translator(
    instance: ProviderConfig,
    *,
    enabled_plugins=None,
) -> Translator:
    """Resolve and wrap one plugin provider instance, isolating all failures.

    A plugin whose id is not in ``enabled_plugins`` is never imported; the
    returned placeholder raises a clear non-retryable TranslateError.
    """
    provider_type = str(instance.type or "").strip()
    try:
        plugin_id, descriptor_id = parse_plugin_provider_type(provider_type)
    except ValueError as exc:
        return _unavailable(
            instance, provider_type,
            f"provider instance '{instance.name}': invalid plugin provider type "
            f"'{provider_type}': {exc}")
    enabled = set(_normalize_enabled_plugin_ids(enabled_plugins))
    if plugin_id not in enabled:
        return _unavailable(
            instance, provider_type,
            f"provider instance '{instance.name}': plugin '{plugin_id}' is disabled — "
            "enable it explicitly in Settings → Translation (plugins never load by default)")
    base = plugins_dir()
    path = base / f"{plugin_id}.py"
    try:
        is_file = path.is_file()
    except OSError:
        is_file = False
    if not is_file:
        return _unavailable(
            instance, provider_type,
            f"provider instance '{instance.name}': plugin '{plugin_id}' is not "
            f"installed in {base}")
    try:
        loaded = _load_plugin(plugin_id, path)
    except KeyboardInterrupt:
        raise
    except BaseException as exc:
        message = _safe_error(exc, _collect_instance_secrets(instance))
        return _unavailable(
            instance, provider_type,
            f"provider instance '{instance.name}': plugin '{plugin_id}' failed to load: {message}")
    descriptor = None
    if descriptor_id:
        for candidate in loaded.descriptors:
            if candidate.id == descriptor_id:
                descriptor = candidate
                break
        if descriptor is None:
            available = ", ".join(d.id for d in loaded.descriptors)
            return _unavailable(
                instance, provider_type,
                f"provider instance '{instance.name}': plugin '{plugin_id}' has no "
                f"translator '{descriptor_id}' (available: {available})")
    else:
        if len(loaded.descriptors) == 1:
            descriptor = loaded.descriptors[0]
        else:
            for candidate in loaded.descriptors:
                if candidate.id == plugin_id:
                    descriptor = candidate
                    break
        if descriptor is None:
            available = ", ".join(d.id for d in loaded.descriptors)
            return _unavailable(
                instance, provider_type,
                f"provider instance '{instance.name}': plugin '{plugin_id}' exposes "
                f"multiple translators ({available}); use plugin:{plugin_id}:<translator-id>")
    try:
        inner = _instantiate_translator(descriptor.translator, instance)
        translate = getattr(inner, "translate", None)
        if not callable(translate):
            raise PluginContractError(
                f"plugin '{plugin_id}' translator '{descriptor.id}' does not implement "
                "translate(text, src, dst, context=None)")
    except KeyboardInterrupt:
        raise
    except BaseException as exc:
        message = _safe_error(exc, _collect_instance_secrets(instance))
        return _unavailable(
            instance, provider_type,
            f"provider instance '{instance.name}': plugin '{plugin_id}' translator "
            f"'{descriptor.id}' failed to initialize: {message}")
    return PluginProviderTranslator(
        plugin_id=plugin_id,
        descriptor=descriptor,
        inner=inner,
        instance=instance,
    )


class PluginUnavailableTranslator(Translator):
    """Non-retryable placeholder for disabled/missing/failed plugin providers."""

    def __init__(self, instance_name: str, provider_type: str, message: str):
        self.name = str(provider_type or instance_name or "plugin")
        self.provider_type = provider_type or ""
        self.model = ""
        self._message = str(message or "plugin provider unavailable")

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        raise TranslateError(self._message, retryable=False)


class PluginProviderTranslator(Translator):
    """Runtime wrapper isolating a plugin translator's failures per call."""

    def __init__(self, *, plugin_id: str, descriptor: _Descriptor,
                 inner, instance: ProviderConfig):
        self.plugin_id = plugin_id
        self.descriptor_id = descriptor.id
        self.plugin_descriptor_name = descriptor.name
        self.instance_name = str(instance.name or "")
        self.name = f"{PLUGIN_PROVIDER_PREFIX}{plugin_id}:{descriptor.id}"
        self.model = str(instance.model or "")
        self.provider_type = str(instance.type or self.name)
        self._inner = inner
        self._secrets = _collect_instance_secrets(instance)

    def _label(self) -> str:
        suffix = f" (instance '{self.instance_name}')" if self.instance_name else ""
        return (f"plugin '{self.plugin_id}' translator "
                f"'{self.descriptor_id}'{suffix}")

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        try:
            result = self._inner.translate(text, src, dst, context)
        except KeyboardInterrupt:
            raise
        except TranslateError as exc:
            message = _safe_error(str(exc) or exc.__class__.__name__, self._secrets)
            raise TranslateError(
                f"{self._label()}: {message}",
                retryable=exc.retryable,
                status=getattr(exc, "status", None),
                retry_after=getattr(exc, "retry_after", None),
            ) from exc
        except BaseException as exc:
            message = _safe_error(exc, self._secrets)
            raise TranslateError(
                f"{self._label()} failed: {message}",
                retryable=False,
            ) from exc
        out_text = getattr(result, "text", None)
        if not isinstance(out_text, str):
            raise TranslateError(
                f"{self._label()} returned an invalid result: "
                "expected TranslateResult with string text",
                retryable=False,
            )
        provider = getattr(result, "provider", "") or self.name
        if not isinstance(provider, str):
            provider = str(provider)
        return TranslateResult(out_text, provider)
