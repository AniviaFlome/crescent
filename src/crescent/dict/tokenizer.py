"""Optional Japanese tokenizer/furigana helper (fugashi + unidic-lite).

``fugashi`` is never imported at module import time. When it is absent or no
UniDic dictionary can be found, tokenization degrades to empty results and
diagnostics explain how to opt into the optional dependency without
suggesting automatic network installs.
"""
from __future__ import annotations

import importlib.util
import threading
from typing import Any

MISSING_DEPENDENCY_MESSAGE = (
    "Japanese tokenizer is not installed (optional fugashi/unidic-lite)")
MISSING_HINT = (
    "Optional: enable the dict extra or Nix withDict variant for "
    "Japanese tokens and furigana")


class TokenizerUnavailableError(RuntimeError):
    """Raised internally when the optional tokenizer cannot be loaded."""


_tagger: Any = None
_tagger_loaded = False
_tagger_error = ""
_lock = threading.RLock()


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _load_tagger():
    """Lazily import fugashi and create a Tagger. Raises on failure."""
    global _tagger, _tagger_loaded, _tagger_error
    with _lock:
        if _tagger is not None:
            return _tagger
        if _tagger_loaded:
            raise TokenizerUnavailableError(_tagger_error or
                                            MISSING_DEPENDENCY_MESSAGE)
        _tagger_loaded = True
        try:
            import fugashi
        except Exception:
            _tagger_error = MISSING_DEPENDENCY_MESSAGE
            raise TokenizerUnavailableError(_tagger_error) from None
        try:
            tagger = fugashi.Tagger()
        except Exception:
            tagger = None
        if tagger is None:
            try:
                import unidic_lite
                dicdir = getattr(unidic_lite, "DICDIR", "")
                if not dicdir:
                    raise TokenizerUnavailableError(
                        "unidic-lite dictionary path is unavailable")
                try:
                    tagger = fugashi.Tagger(["-d", str(dicdir)])
                except TypeError:
                    tagger = fugashi.Tagger(f'-d "{dicdir}"')
            except Exception as exc:
                _tagger_error = (
                    f"Japanese tokenizer dictionary unavailable: {exc}")
                raise TokenizerUnavailableError(_tagger_error) from None
        if tagger is None:
            _tagger_error = MISSING_DEPENDENCY_MESSAGE
            raise TokenizerUnavailableError(_tagger_error)
        _tagger = tagger
        _tagger_error = ""
        return _tagger


def reset() -> None:
    """Clear the cached tagger (tests or after environment changes)."""
    global _tagger, _tagger_loaded, _tagger_error
    with _lock:
        _tagger = None
        _tagger_loaded = False
        _tagger_error = ""


def available(*, import_check: bool = True) -> bool:
    """Whether the optional tokenizer is usable (does not install anything)."""
    if _tagger is not None:
        return True
    if import_check:
        return _module_present("fugashi")
    try:
        _load_tagger()
        return True
    except Exception:
        return False


def diagnostics(*, import_check: bool = True) -> dict:
    """Capability/diagnostic snapshot without importing heavy modules."""
    installed = _tagger is not None or _module_present("fugashi")
    ok = _tagger is not None or installed
    error = ""
    if _tagger_error and _tagger is None:
        ok = False
        error = _tagger_error
    elif not installed:
        ok = False
        error = MISSING_DEPENDENCY_MESSAGE
    dictionary = "unidic-lite" if _module_present("unidic_lite") else ""
    return {
        "available": bool(ok),
        "installed": bool(installed),
        "backend": "fugashi" if installed else "",
        "dictionary": dictionary,
        "error": error,
        "hint": "" if ok else MISSING_HINT,
    }


def _feature_get(feature: Any, name: str) -> str:
    if feature is None:
        return ""
    if isinstance(feature, dict):
        value = feature.get(name)
    else:
        value = getattr(feature, name, None)
    if value is None:
        return ""
    text = str(value).strip()
    if text in ("*", "", "None"):
        return ""
    return text


def _node_values(node: Any) -> tuple[str, str, str, str]:
    surface = getattr(node, "surface", None)
    if surface is None:
        surface = str(node)
    surface = str(surface)
    feature = getattr(node, "feature", None)
    reading = (_feature_get(feature, "kana")
               or _feature_get(feature, "pron")
               or _feature_get(feature, "reading"))
    lemma = _feature_get(feature, "lemma") or surface
    pos = (_feature_get(feature, "pos1")
           or _feature_get(feature, "pos"))
    return surface, reading, lemma, pos


def tokenize(text: str) -> list[dict]:
    """Tokenize Japanese text via fugashi; returns [] when unavailable."""
    value = str(text or "").strip()
    if not value:
        return []
    try:
        tagger = _load_tagger()
    except Exception:
        return []
    out: list[dict] = []
    try:
        with _lock:
            nodes = list(tagger(value))
        for node in nodes:
            surface, reading, lemma, pos = _node_values(node)
            if not surface:
                continue
            out.append({
                "surface": surface,
                "reading": reading,
                "lemma": lemma,
                "pos": pos,
            })
    except Exception:
        return out
    return out


def _has_kanji(text: str) -> bool:
    return any(0x4E00 <= ord(ch) <= 0x9FFF
               or 0x3400 <= ord(ch) <= 0x4DBF for ch in text)


def furigana(text: str) -> str:
    """Render lightweight ``kanji(reading)`` furigana; empty if unavailable."""
    tokens = tokenize(text)
    if not tokens:
        return ""
    parts: list[str] = []
    for token in tokens:
        surface = str(token.get("surface") or "")
        reading = str(token.get("reading") or "")
        if surface and reading and reading != surface and _has_kanji(surface):
            parts.append(f"{surface}({reading})")
        else:
            parts.append(surface)
    return "".join(parts)
