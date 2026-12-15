"""Optional Argos Translate offline provider and language-package manager.

``argostranslate`` is an optional dependency.  This module never imports it at
import time: every helper resolves the backend lazily (or accepts an injected
backend for tests), so Crescent starts and degrades with actionable errors when
the extra is not installed.
"""
from __future__ import annotations

import importlib
import importlib.util
import re
from typing import Any

from .base import TranslateError, TranslateResult, Translator

MISSING_DEPENDENCY_MESSAGE = (
    "Argos Translate is not installed — enable the optional Argos offline "
    "provider (Crescent 'argos' extra or the Nix package variant withArgos), "
    "then refresh."
)

_RAW_CODE_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z]{2,4})?$")


class ArgosError(RuntimeError):
    """Actionable Argos model-management failure."""


class ArgosUnavailableError(ArgosError):
    """The optional argostranslate package is missing or unimportable."""


class ArgosCancelled(ArgosError):
    """A model download/install was cancelled before completion."""


def module_present() -> bool:
    """Cheap availability probe that does not import argostranslate."""
    try:
        return importlib.util.find_spec("argostranslate") is not None
    except Exception:
        return False


def _load_backend() -> dict[str, Any]:
    """Import argostranslate lazily and return its package/translate modules."""
    try:
        package_mod = importlib.import_module("argostranslate.package")
        translate_mod = importlib.import_module("argostranslate.translate")
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        raise ArgosUnavailableError(
            f"{MISSING_DEPENDENCY_MESSAGE} ({detail})"
        ) from exc
    if package_mod is None or translate_mod is None:
        raise ArgosUnavailableError(MISSING_DEPENDENCY_MESSAGE)
    return {"package": package_mod, "translate": translate_mod}


def _resolve_backend(backend: Any = None) -> dict[str, Any]:
    """Return {'package': ..., 'translate': ...} for a real or injected backend."""
    raw = _load_backend() if backend is None else backend
    if isinstance(raw, dict):
        package_mod = raw.get("package")
        translate_mod = raw.get("translate")
    else:
        package_mod = getattr(raw, "package", None)
        translate_mod = getattr(raw, "translate", None)
    if package_mod is None or translate_mod is None:
        raise ArgosUnavailableError(
            "Argos Translate backend is incomplete (expected package and translate modules)"
        )
    return {"package": package_mod, "translate": translate_mod}


def available(backend: Any = None, *, import_check: bool = True) -> bool:
    """True when the Argos backend can be used.

    With ``import_check=False`` only the module spec is probed (fast, safe for
    the GUI thread).  The default performs a real lazy import and catches broken
    installs as unavailable.
    """
    if backend is None and not import_check:
        return module_present()
    try:
        resolved = _resolve_backend(backend)
    except Exception:
        return False
    return callable(getattr(resolved["translate"], "translate", None))


def diagnostics(backend: Any = None, *, import_check: bool = True) -> dict:
    """Availability report for capabilities, diagnostics, and --help-engines."""
    if backend is None and not import_check:
        present = module_present()
        return {
            "available": present,
            "installed": present,
            "error": "" if present else MISSING_DEPENDENCY_MESSAGE,
            "pairs": [],
        }
    try:
        resolved = _resolve_backend(backend)
        if not callable(getattr(resolved["translate"], "translate", None)):
            raise ArgosUnavailableError(
                "Argos Translate backend is missing its translate() function — "
                "reinstall the optional Argos provider."
            )
        info = {"available": True, "installed": True, "error": "", "pairs": []}
        if callable(getattr(resolved["package"], "get_installed_packages", None)):
            try:
                pairs = list_installed_pairs(resolved)
                info["pairs"] = pairs
                info["installed_pairs"] = pairs
            except Exception:
                pass
        return info
    except Exception as exc:
        return {
            "available": False,
            "installed": False,
            "error": str(exc) or MISSING_DEPENDENCY_MESSAGE,
            "pairs": [],
        }


def language_code(language: str) -> str | None:
    """Map a display language name (or code) to an Argos language code."""
    raw = str(language or "").strip()
    if not raw or raw.lower() in ("auto", "not set", "none"):
        return None
    try:
        from ..languages import provider_code
        code = provider_code("argos", raw)
    except Exception:
        code = None
    if code:
        return code
    low = raw.lower()
    if _RAW_CODE_RE.fullmatch(raw) and low != raw and raw[0].islower():
        # Already an ISO-like code (e.g. "zh-CN" or a code outside our table).
        return low
    if _RAW_CODE_RE.fullmatch(low) and low == raw:
        return low
    return None


def normalize_code(language: str) -> str | None:
    """Coerce a display name or raw language code into an Argos code."""
    return language_code(language)


def language_label(code: str) -> str:
    """Best-effort display name for an Argos language code."""
    wanted = str(code or "").strip().lower()
    if not wanted:
        return ""
    try:
        from ..languages import LANGUAGES, provider_code
        for name in LANGUAGES:
            if provider_code("argos", name) == wanted:
                return name
    except Exception:
        pass
    return wanted


def _package_attr(pkg: Any, attr: str) -> str:
    if isinstance(pkg, dict):
        return str(pkg.get(attr) or "").strip()
    return str(getattr(pkg, attr, "") or "").strip()


def _package_info(pkg: Any) -> dict:
    from_code = _package_attr(pkg, "from_code").lower()
    to_code = _package_attr(pkg, "to_code").lower()
    from_name = _package_attr(pkg, "from_name") or language_label(from_code)
    to_name = _package_attr(pkg, "to_name") or language_label(to_code)
    info = {
        "from_code": from_code,
        "to_code": to_code,
        "from_name": from_name,
        "to_name": to_name,
        "pair": f"{from_code}-{to_code}",
        "label": f"{from_name} → {to_name}",
    }
    pkg_path = _package_attr(pkg, "package_path") or _package_attr(pkg, "path")
    if pkg_path:
        info["path"] = pkg_path
    return info


def _installed_objects(backend: Any = None) -> list[Any]:
    resolved = _resolve_backend(backend)
    package_mod = resolved["package"]
    getter = getattr(package_mod, "get_installed_packages", None)
    if not callable(getter):
        raise ArgosError(
            "This Argos Translate version does not expose installed packages; "
            "update the optional Argos provider."
        )
    try:
        return list(getter() or [])
    except Exception as exc:
        raise ArgosError(f"Could not read installed Argos packages: {exc}") from exc


def list_installed_packages(backend: Any = None) -> list[dict]:
    """Return serializable installed package records sorted by pair."""
    packages = _installed_objects(backend)
    out = [_package_info(p) for p in packages]
    out.sort(key=lambda item: (item.get("from_code", ""), item.get("to_code", "")))
    return out


def list_installed_pairs(backend: Any = None) -> list[dict]:
    """Return one serializable record per installed language pair."""
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for info in list_installed_packages(backend):
        key = (info.get("from_code", ""), info.get("to_code", ""))
        if not key[0] or not key[1] or key in seen:
            continue
        seen.add(key)
        out.append(info)
    return out


def manager_snapshot(backend: Any = None) -> dict:
    """Return the complete UI/worker snapshot for the Argos model manager."""
    try:
        _resolve_backend(backend)
    except Exception as exc:
        return {
            "available": False,
            "installed": False,
            "status": "missing" if isinstance(exc, ArgosUnavailableError) else "error",
            "error": str(exc) or MISSING_DEPENDENCY_MESSAGE,
            "installed_pairs": [],
            "installed_packages": [],
        }
    try:
        packages = list_installed_packages(backend)
        pairs = list_installed_pairs(backend)
    except Exception as exc:
        return {
            "available": True,
            "installed": True,
            "status": "error",
            "error": str(exc)[:300],
            "installed_pairs": [],
            "installed_packages": [],
        }
    return {
        "available": True,
        "installed": True,
        "status": "ready",
        "error": "",
        "installed_pairs": pairs,
        "installed_packages": packages,
    }


def _report_progress(progress, fraction: float, message: str) -> None:
    if not callable(progress):
        return
    try:
        progress(max(0.0, min(1.0, float(fraction))), str(message))
    except Exception:
        pass


def _check_cancel(cancel) -> None:
    if cancel is not None and cancel.is_set():
        raise ArgosCancelled("Argos model operation cancelled")


def install_language_package(
    from_lang: str,
    to_lang: str,
    *,
    backend: Any = None,
    progress=None,
    cancel=None,
) -> dict:
    """Download and install one Argos language package on demand.

    ``progress(fraction, message)`` is optional; ``cancel`` is an optional
    threading.Event-like object polled between stages.
    """
    from_code = normalize_code(from_lang)
    to_code = normalize_code(to_lang)
    if not from_code or not to_code:
        raise ArgosError(
            f"Unsupported Argos language pair {from_lang!r} → {to_lang!r}; "
            "choose supported languages from the language list."
        )
    if from_code == to_code:
        raise ArgosError("Source and target languages must differ")
    _check_cancel(cancel)
    resolved = _resolve_backend(backend)
    package_mod = resolved["package"]
    _report_progress(progress, 0.02, f"Preparing {from_code} → {to_code}")

    updater = getattr(package_mod, "update_package_index", None)
    if callable(updater):
        try:
            updater()
        except Exception as exc:
            raise ArgosError(
                f"Could not update the Argos package index: {exc}. "
                "Check your network connection and retry."
            ) from exc
    _check_cancel(cancel)
    _report_progress(progress, 0.15, "Finding Argos language package")

    getter = getattr(package_mod, "get_available_packages", None)
    if not callable(getter):
        raise ArgosError(
            "This Argos Translate version cannot list available packages; "
            "update the optional Argos provider."
        )
    try:
        available_packages = list(getter() or [])
    except Exception as exc:
        raise ArgosError(
            f"Could not list available Argos packages: {exc}. "
            "Check your network connection and retry."
        ) from exc
    chosen = None
    for pkg in available_packages:
        if (_package_attr(pkg, "from_code").lower() == from_code
                and _package_attr(pkg, "to_code").lower() == to_code):
            chosen = pkg
            break
    if chosen is None:
        raise ArgosError(
            f"Argos has no downloadable package for {language_label(from_code)} → "
            f"{language_label(to_code)} ({from_code} → {to_code}). "
            "Try another language pair."
        )
    _check_cancel(cancel)
    _report_progress(progress, 0.25, f"Downloading {from_code} → {to_code} package")

    try:
        download = getattr(chosen, "download", None)
        if callable(download):
            package_path = download()
        else:
            package_path = (_package_attr(chosen, "package_path")
                            or _package_attr(chosen, "path"))
        if not package_path:
            raise ArgosError("downloaded package path is missing")
    except ArgosError:
        raise
    except Exception as exc:
        raise ArgosError(
            f"Failed to download Argos {from_code} → {to_code} package: {exc}. "
            "Check your network connection and retry."
        ) from exc
    _check_cancel(cancel)
    _report_progress(progress, 0.7, f"Installing {from_code} → {to_code} package")

    installer = getattr(package_mod, "install_from_path", None)
    if not callable(installer):
        raise ArgosError(
            "This Argos Translate version cannot install packages; "
            "update the optional Argos provider."
        )
    try:
        installer(package_path)
    except Exception as exc:
        raise ArgosError(
            f"Failed to install Argos {from_code} → {to_code} package: {exc}"
        ) from exc
    _report_progress(progress, 1.0, f"Installed {from_code} → {to_code}")
    return {
        "from_code": from_code,
        "to_code": to_code,
        "pair": f"{from_code}-{to_code}",
        "label": f"{language_label(from_code)} → {language_label(to_code)}",
    }


def _split_pair_args(from_lang: Any, to_lang: str | None) -> tuple[str, str]:
    if to_lang is None:
        if isinstance(from_lang, dict):
            return (str(from_lang.get("from_code") or ""),
                    str(from_lang.get("to_code") or ""))
        if isinstance(from_lang, (tuple, list)) and len(from_lang) == 2:
            return str(from_lang[0] or ""), str(from_lang[1] or "")
        raw = str(from_lang or "").strip()
        if "-" in raw:
            left, right = raw.split("-", 1)
            return left, right
        return raw, ""
    return str(from_lang or ""), str(to_lang or "")


def remove_language_package(
    from_lang: Any,
    to_lang: str | None = None,
    *,
    backend: Any = None,
) -> dict:
    """Remove an installed Argos language package by pair or display names."""
    raw_from, raw_to = _split_pair_args(from_lang, to_lang)
    from_code = normalize_code(raw_from)
    to_code = normalize_code(raw_to)
    if not from_code or not to_code:
        raise ArgosError(
            f"Unsupported Argos language pair {raw_from!r} → {raw_to!r}; "
            "specify both source and target languages."
        )
    resolved = _resolve_backend(backend)
    packages = _installed_objects(resolved)
    matches = [
        pkg for pkg in packages
        if _package_attr(pkg, "from_code").lower() == from_code
        and _package_attr(pkg, "to_code").lower() == to_code
    ]
    if not matches:
        raise ArgosError(
            f"Argos language pair {from_code} → {to_code} is not installed"
        )
    package_mod = resolved["package"]
    uninstall = getattr(package_mod, "uninstall", None)
    for pkg in matches:
        try:
            if callable(uninstall):
                try:
                    uninstall(pkg)
                except TypeError:
                    uninstall(from_code, to_code)
            elif callable(getattr(pkg, "uninstall", None)):
                pkg.uninstall()
            else:
                package_path = _package_attr(pkg, "package_path")
                uninstaller = getattr(package_mod, "uninstall_from_path", None)
                if package_path and callable(uninstaller):
                    uninstaller(package_path)
                else:
                    raise ArgosError(
                        "This Argos Translate version does not support removing "
                        "installed packages; remove it with the Argos tooling."
                    )
        except ArgosError:
            raise
        except Exception as exc:
            raise ArgosError(
                f"Failed to remove Argos {from_code} → {to_code} package: {exc}"
            ) from exc
    return {
        "from_code": from_code,
        "to_code": to_code,
        "pair": f"{from_code}-{to_code}",
        "label": f"{language_label(from_code)} → {language_label(to_code)}",
    }


# Convenience aliases for callers that use shorter model-manager names.
list_packages = list_installed_packages
list_pairs = list_installed_pairs
install_package = install_language_package
install_pair = install_language_package
remove_package = remove_language_package
remove_pair = remove_language_package


class ArgosModelManager:
    """Small stateful wrapper around the module helpers with an injected backend."""

    def __init__(self, backend: Any = None):
        self.backend = backend

    def available(self) -> bool:
        return available(self.backend)

    def diagnostics(self) -> dict:
        return diagnostics(self.backend)

    def snapshot(self) -> dict:
        return manager_snapshot(self.backend)

    def list_installed_packages(self) -> list[dict]:
        return list_installed_packages(self.backend)

    def list_installed_pairs(self) -> list[dict]:
        return list_installed_pairs(self.backend)

    def install(self, from_lang: str, to_lang: str, *, progress=None,
                cancel=None) -> dict:
        return install_language_package(
            from_lang, to_lang, backend=self.backend,
            progress=progress, cancel=cancel)

    def remove(self, from_lang: Any, to_lang: str | None = None) -> dict:
        return remove_language_package(
            from_lang, to_lang, backend=self.backend)


class ArgosTranslator(Translator):
    """Offline Translator backed by Argos Translate language packages."""

    name = "argos"

    def __init__(self, *, source_lang: str = "", backend: Any = None):
        self.source_lang = str(source_lang or "").strip()
        self.model = ""
        self.endpoint = ""
        self._backend = backend

    def _backend_or_error(self) -> dict[str, Any]:
        try:
            return _resolve_backend(self._backend)
        except ArgosUnavailableError as exc:
            raise TranslateError(str(exc), retryable=False) from exc
        except Exception as exc:
            raise TranslateError(
                f"Argos Translate is unavailable: {exc}", retryable=False
            ) from exc

    def _resolve_source(self, src: str, dst_code: str,
                        backend: dict[str, Any]) -> str:
        raw = str(src or "").strip()
        if raw.lower() not in ("", "auto", "not set"):
            code = normalize_code(raw)
            if code is None:
                raise TranslateError(
                    f"Argos Translate does not support source language {raw!r} — "
                    "choose a language from Settings → Translation.",
                    retryable=False,
                )
            return code
        if self.source_lang:
            configured = normalize_code(self.source_lang)
            if configured is None:
                raise TranslateError(
                    f"Argos Translate instance has invalid default source "
                    f"{self.source_lang!r}; set source_lang to a supported language.",
                    retryable=False,
                )
            return configured
        try:
            pairs = list_installed_pairs(backend)
        except Exception:
            pairs = []
        matching: list[str] = []
        for pair in pairs:
            if pair.get("to_code") == dst_code:
                candidate = str(pair.get("from_code") or "")
                if candidate and candidate not in matching:
                    matching.append(candidate)
        if len(matching) == 1:
            return matching[0]
        if not matching:
            raise TranslateError(
                f"Argos Translate cannot translate Auto → {dst_code}: no installed "
                f"language pair targets {dst_code}. Select an explicit source "
                "language or install a pair in Settings → Translation → Argos Translate.",
                retryable=False,
            )
        raise TranslateError(
            f"Argos Translate cannot auto-detect the source for Auto → {dst_code}: "
            f"multiple installed pairs match ({', '.join(matching)}). Select an "
            "explicit source language or set the instance default source.",
            retryable=False,
        )

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        dst_code = normalize_code(dst)
        if dst_code is None:
            raise TranslateError(
                f"Argos Translate does not support target language {dst!r} — "
                "choose a supported language from Settings → Translation.",
                retryable=False,
            )
        backend = self._backend_or_error()
        src_code = self._resolve_source(src, dst_code, backend)
        label = f"argos:{src_code}-{dst_code}"
        if src_code == dst_code:
            return TranslateResult(text, label)

        package_mod = backend["package"]
        if callable(getattr(package_mod, "get_installed_packages", None)):
            try:
                pairs = list_installed_pairs(backend)
            except ArgosError as exc:
                raise TranslateError(
                    f"Argos Translate could not list installed packages: {exc}",
                    retryable=False,
                ) from exc
            if not any(pair.get("from_code") == src_code
                       and pair.get("to_code") == dst_code for pair in pairs):
                installed = ", ".join(
                    str(pair.get("pair") or "") for pair in pairs) or "none"
                raise TranslateError(
                    f"Argos Translate language package {src_code} → {dst_code} "
                    f"is not installed (installed: {installed}). Install the pair "
                    "in Settings → Translation → Argos Translate.",
                    retryable=False,
                )

        translate_fn = getattr(backend["translate"], "translate", None)
        if not callable(translate_fn):
            raise TranslateError(
                "Argos Translate backend is missing its translate() function — "
                "reinstall the optional Argos provider.",
                retryable=False,
            )
        try:
            output = translate_fn(text, src_code, dst_code)
        except Exception as exc:
            raise TranslateError(
                f"Argos Translate failed for {src_code} → {dst_code}: {exc}. "
                "Check that the language package is installed and retry.",
                retryable=False,
            ) from exc
        if output is None:
            output = ""
        return TranslateResult(str(output), label)
