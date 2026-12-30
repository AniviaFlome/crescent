"""Runtime Qt localization helpers.

Locale preference is stored in ``AppConfig.locale`` as ``"system"`` or an
explicit supported locale code. The module is import-safe without a running Qt
application and for CLI-only code paths: :func:`tr` and the translator loading
helpers fail soft back to English source strings when Qt or a compiled
``.qm`` catalog is unavailable.

Translation catalogs live in ``src/crescent/translations`` as
``crescent_<locale>.ts`` sources and compiled ``crescent_<locale>.qm`` files.
QML components use ``qsTr()`` and Python UI messages call :func:`tr` with
the ``"AppController"`` context.
"""
from __future__ import annotations

import os
import sys
import weakref
from pathlib import Path

DEFAULT_LOCALE = "system"
SUPPORTED_LOCALES = ("system", "en", "tr")
TRANSLATION_LOCALES = ("en", "tr")
LOCALE_LABELS = {
    "system": "System",
    "en": "English",
    "tr": "Türkçe",
}

TRANSLATIONS_DIR = Path(__file__).resolve().parent / "translations"

_ALIASES = {
    "": "system",
    "system": "system",
    "auto": "system",
    "default": "system",
    "en": "en",
    "en-us": "en",
    "en-gb": "en",
    "en_us": "en",
    "english": "en",
    "tr": "tr",
    "tr-tr": "tr",
    "tr_tr": "tr",
    "turkish": "tr",
    "türkçe": "tr",
    "turkce": "tr",
}

_translator = None
_installed_locale: str | None = None
_installed_preference: str | None = None
_engines: weakref.WeakSet = weakref.WeakSet()
_retranslate_callbacks: list[weakref.ref] = []


def _locale_code(raw) -> str:
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    # Strip encoding/modifier suffixes from POSIX locale strings.
    text = text.split(".", 1)[0].split("@", 1)[0]
    return text.replace("_", "-")


def normalize_locale_preference(value) -> str:
    """Return a valid stored locale preference.

    Unknown values intentionally collapse to ``system`` so hand-edited or
    stale configs never break startup.
    """
    if value is None:
        return DEFAULT_LOCALE
    raw = str(value).strip().lower()
    if raw in _ALIASES:
        return _ALIASES[raw]
    code = _locale_code(raw)
    if code in _ALIASES:
        return _ALIASES[code]
    if code.startswith("tr"):
        return "tr"
    if code.startswith("en"):
        return "en"
    return DEFAULT_LOCALE


def validate_locale_preference(value) -> str:
    """Alias for :func:`normalize_locale_preference`."""
    return normalize_locale_preference(value)


def available_locales() -> tuple[str, ...]:
    """Selectable locale preferences, including ``system``."""
    return SUPPORTED_LOCALES


def translation_locales() -> tuple[str, ...]:
    """Explicit locales that have translation catalogs."""
    return TRANSLATION_LOCALES


def detect_system_locale(env: dict | None = None) -> str:
    """Resolve the desktop locale to a supported translation locale."""
    environ = os.environ if env is None else env
    for key in ("LC_ALL", "LC_MESSAGES", "LC_CTYPE", "LANG"):
        raw = environ.get(key)
        if not raw:
            continue
        code = _locale_code(raw)
        if not code or code in ("c", "posix"):
            return "en"
        if code.startswith("tr"):
            return "tr"
        if code.startswith("en"):
            return "en"
        # Unsupported system language: English source is the fallback.
        return "en"
    try:
        from PySide6.QtCore import QLocale

        name = _locale_code(QLocale.system().name())
        if name.startswith("tr"):
            return "tr"
    except Exception:
        pass
    return "en"


def resolve_locale(preference="system", env: dict | None = None) -> str:
    """Return the concrete translation locale."""
    pref = normalize_locale_preference(preference)
    if pref == "system":
        return detect_system_locale(env)
    return pref if pref in TRANSLATION_LOCALES else "en"


def system_locale() -> str:
    """Return the detected system translation locale."""
    return detect_system_locale()


def bundled_translations_dir() -> Path:
    return Path(TRANSLATIONS_DIR)


def translations_dir() -> Path:
    return bundled_translations_dir()


def translation_search_paths() -> list[Path]:
    """Ordered directories searched for compiled translation catalogs."""
    paths: list[Path] = []
    override = (os.environ.get("CRESCENT_TRANSLATIONS_DIR") or "").strip()
    if override:
        paths.append(Path(override))
    paths.append(bundled_translations_dir())
    try:
        paths.append(Path(sys.prefix) / "share" / "crescent" / "translations")
    except Exception:
        pass
    for raw in (os.environ.get("XDG_DATA_DIRS") or "").split(":"):
        raw = raw.strip()
        if raw:
            paths.append(Path(raw) / "crescent" / "translations")
    paths.append(Path.home() / ".local" / "share" / "crescent" / "translations")
    seen: set[str] = set()
    out: list[Path] = []
    for path in paths:
        key = str(path)
        if key not in seen:
            seen.add(key)
            out.append(path)
    return out


def translation_filename(locale: str) -> str:
    code = resolve_locale(locale)
    return f"crescent_{code}.qm"


def find_translation_file(locale: str, search_paths=None) -> Path | None:
    """Find the compiled ``.qm`` catalog for a concrete locale, if present."""
    pref = normalize_locale_preference(locale)
    if pref == "system":
        pref = resolve_locale("system")
    if pref not in TRANSLATION_LOCALES:
        return None
    name = f"crescent_{pref}.qm"
    dirs = translation_search_paths() if search_paths is None else list(search_paths)
    for directory in dirs:
        try:
            candidate = Path(directory) / name
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def translation_file(locale: str, search_paths=None) -> Path:
    """Return the catalog path for a locale."""
    found = find_translation_file(locale, search_paths=search_paths)
    if found is not None:
        return found
    code = resolve_locale(locale)
    return bundled_translations_dir() / f"crescent_{code}.qm"


def tr(text: str, context: str = "Crescent", disambiguation: str | None = None,
       n: int = -1) -> str:
    """Translate a Python UI string, falling back to the English source.

    Safe to call without a QApplication, without PySide6, and before/after
    translator lifecycle.  Empty and non-string inputs pass through.
    """
    if not isinstance(text, str) or not text:
        return text
    try:
        from PySide6.QtCore import QCoreApplication

        translated = QCoreApplication.translate(
            str(context or "Crescent"), text, disambiguation, int(n))
        return translated if isinstance(translated, str) and translated else text
    except Exception:
        return text


def load_translator(locale: str, search_paths=None):
    """Create and load a QTranslator for *locale*; return None if unavailable.

    Fail-soft: missing PySide6, an unknown locale, or a missing/corrupt
    ``.qm`` catalog returns ``None`` and callers keep the English source.
    """
    pref = normalize_locale_preference(locale)
    concrete = resolve_locale(pref)
    try:
        from PySide6.QtCore import QTranslator
    except Exception:
        return None
    path = find_translation_file(concrete, search_paths=search_paths)
    if path is None:
        return None
    translator = QTranslator()
    try:
        loaded = translator.load(str(path))
    except Exception:
        loaded = False
    if not loaded:
        return None
    return translator


def uninstall_translator(app=None) -> None:
    """Remove any previously installed Crescent translator."""
    global _translator, _installed_locale, _installed_preference
    translator = _translator
    _translator = None
    _installed_locale = None
    _installed_preference = None
    if translator is None:
        return
    try:
        from PySide6.QtCore import QCoreApplication

        target = app if app is not None else QCoreApplication.instance()
        if target is not None:
            target.removeTranslator(translator)
    except Exception:
        pass
    try:
        translator.deleteLater()
    except Exception:
        pass


def install_translator(preference="system", app=None,
                       search_paths=None) -> str:
    """Install the QTranslator for *preference* and return the concrete locale.

    Installing a new translator replaces any previous Crescent translator.
    English installs no translator so QML ``qsTr()`` and
    :func:`tr` fall back to source strings.
    """
    global _translator, _installed_locale, _installed_preference
    resolved = resolve_locale(preference)
    uninstall_translator(app=app)
    _installed_locale = resolved
    _installed_preference = normalize_locale_preference(preference)
    if resolved == "en":
        return resolved
    translator = load_translator(resolved, search_paths=search_paths)
    if translator is None:
        return resolved
    try:
        from PySide6.QtCore import QCoreApplication

        target = app if app is not None else QCoreApplication.instance()
        if target is None:
            try:
                translator.deleteLater()
            except Exception:
                pass
            return resolved
        target.installTranslator(translator)
        _translator = translator
    except Exception:
        try:
            translator.deleteLater()
        except Exception:
            pass
    return resolved


def register_engine(engine) -> None:
    """Track a QML engine so :func:`retranslate` can refresh its bindings."""
    try:
        _engines.add(engine)
    except Exception:
        pass


def unregister_engine(engine) -> None:
    try:
        _engines.discard(engine)
    except Exception:
        pass


def register_retranslate(callback) -> None:
    """Register a callable to run after a locale/translator change."""
    if not callable(callback):
        return
    try:
        ref = (weakref.WeakMethod(callback)
               if hasattr(callback, "__self__") and callback.__self__ is not None
               else weakref.ref(callback))
        for existing in _retranslate_callbacks:
            obj = existing()
            if obj is callback:
                return
        _retranslate_callbacks.append(ref)
    except TypeError:
        # Plain lambdas/closures cannot always be weak-referenced.
        pass


def unregister_retranslate(callback) -> None:
    for ref in list(_retranslate_callbacks):
        if ref() is callback or ref() is None:
            try:
                _retranslate_callbacks.remove(ref)
            except ValueError:
                pass


def retranslate(app=None, engine=None) -> None:
    """Re-evaluate translated UI strings after a translator change."""
    try:
        from PySide6.QtCore import QCoreApplication, QEvent

        target = app if app is not None else QCoreApplication.instance()
        if target is not None:
            target.sendEvent(target, QEvent(QEvent.Type.LanguageChange))
    except Exception:
        pass
    candidates = []
    if engine is not None:
        candidates.append(engine)
    try:
        candidates.extend(list(_engines))
    except Exception:
        pass
    seen: set[int] = set()
    for item in candidates:
        try:
            if id(item) in seen:
                continue
            seen.add(id(item))
            refresh = getattr(item, "retranslate", None)
            if callable(refresh):
                refresh()
        except Exception:
            continue
    for ref in list(_retranslate_callbacks):
        cb = ref()
        if cb is None:
            try:
                _retranslate_callbacks.remove(ref)
            except ValueError:
                pass
            continue
        try:
            cb()
        except Exception:
            continue


def apply_locale(preference="system", app=None, engine=None,
                 search_paths=None) -> str:
    """Resolve, install the translator, then retranslate the UI."""
    resolved = install_translator(preference, app=app,
                                  search_paths=search_paths)
    retranslate(app=app, engine=engine)
    return resolved


def installed_locale() -> str | None:
    """Concrete locale currently installed by this module, if any."""
    return _installed_locale


def installed_preference() -> str | None:
    return _installed_preference


def current_locale() -> str:
    """Best-effort active locale."""
    return _installed_locale or resolve_locale("system")


# Compatibility aliases for callers that refer to the plural helper name.
install_translators = install_translator
setup_translators = apply_locale


__all__ = [
    "DEFAULT_LOCALE",
    "LOCALE_LABELS",
    "SUPPORTED_LOCALES",
    "TRANSLATIONS_DIR",
    "TRANSLATION_LOCALES",
    "apply_locale",
    "available_locales",
    "bundled_translations_dir",
    "current_locale",
    "detect_system_locale",
    "find_translation_file",
    "install_translator",
    "install_translators",
    "installed_locale",
    "installed_preference",
    "load_translator",
    "normalize_locale_preference",
    "register_engine",
    "resolve_locale",
    "retranslate",
    "setup_translators",
    "system_locale",
    "tr",
    "translation_file",
    "translation_filename",
    "translation_locales",
    "translation_search_paths",
    "translations_dir",
    "uninstall_translator",
    "unregister_engine",
    "validate_locale_preference",
]
