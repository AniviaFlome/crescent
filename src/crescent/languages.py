"""Central language registry and provider code maps.

Single source of truth for selectable languages, provider codes, and
script/Latin-script detection used by config and translator adapters.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    name: str
    google: str
    bing: str
    libre: str
    lingva: str
    mymemory: str
    deepl: str = ""
    translategemma: str = ""
    ocrspace: str = ""
    tesseract: str = ""


# 30 common game-translation languages.  Empty code means the provider does
# not support that language; adapters raise a clear unsupported error instead
# of silently falling back to English.
_LANGUAGE_ROWS: tuple[Language, ...] = (
    Language("Japanese", "ja", "ja", "ja", "ja", "ja", "JA", "ja", "jpn", "jpn"),
    Language("English", "en", "en", "en", "en", "en", "EN", "en", "eng", "eng"),
    Language("Chinese (Simplified)", "zh-CN", "zh-Hans", "zh", "zh", "zh-CN", "ZH", "zh-Hans", "chs", "chi_sim"),
    Language("Chinese (Traditional)", "zh-TW", "zh-Hant", "zh", "zh", "zh-TW", "ZH-HANT", "zh-Hant", "cht", "chi_tra"),
    Language("Korean", "ko", "ko", "ko", "ko", "ko", "KO", "ko", "kor", "kor"),
    Language("French", "fr", "fr", "fr", "fr", "fr", "FR", "fr", "fre", "fra"),
    Language("German", "de", "de", "de", "de", "de", "DE", "de", "ger", "deu"),
    Language("Spanish", "es", "es", "es", "es", "es", "ES", "es", "spa", "spa"),
    Language("Portuguese", "pt", "pt", "pt", "pt", "pt", "PT", "pt", "por", "por"),
    Language("Italian", "it", "it", "it", "it", "it", "IT", "it", "ita", "ita"),
    Language("Russian", "ru", "ru", "ru", "ru", "ru", "RU", "ru", "rus", "rus"),
    Language("Ukrainian", "uk", "uk", "uk", "uk", "uk", "", "uk", "ukr", "ukr"),
    Language("Turkish", "tr", "tr", "tr", "tr", "tr", "TR", "tr", "tur", "tur"),
    Language("Dutch", "nl", "nl", "nl", "nl", "nl", "NL", "nl", "dut", "nld"),
    Language("Polish", "pl", "pl", "pl", "pl", "pl", "PL", "pl", "pol", "pol"),
    Language("Czech", "cs", "cs", "cs", "cs", "cs", "CS", "cs", "cze", "ces"),
    Language("Swedish", "sv", "sv", "sv", "sv", "sv", "", "sv", "swe", "swe"),
    Language("Danish", "da", "da", "da", "da", "da", "", "da", "dan", "dan"),
    Language("Norwegian", "no", "nb", "no", "no", "no", "", "no", "nor", "nor"),
    Language("Finnish", "fi", "fi", "fi", "fi", "fi", "", "fi", "fin", "fin"),
    Language("Greek", "el", "el", "el", "el", "el", "EL", "el", "gre", "ell"),
    Language("Arabic", "ar", "ar", "ar", "ar", "ar", "", "ar", "ara", "ara"),
    Language("Hebrew", "he", "he", "he", "he", "he", "", "he", "heb", "heb"),
    Language("Hindi", "hi", "hi", "hi", "hi", "hi", "", "hi", "hin", "hin"),
    Language("Thai", "th", "th", "th", "th", "th", "", "th", "tha", "tha"),
    Language("Vietnamese", "vi", "vi", "vi", "vi", "vi", "", "vi", "vie", "vie"),
    Language("Indonesian", "id", "id", "id", "id", "id", "", "id", "ind", "ind"),
    Language("Romanian", "ro", "ro", "ro", "ro", "ro", "RO", "ro", "rum", "ron"),
    Language("Hungarian", "hu", "hu", "hu", "hu", "hu", "HU", "hu", "hun", "hun"),
    Language("Bulgarian", "bg", "bg", "bg", "bg", "bg", "BG", "bg", "bul", "bul"),
)

LANGUAGES: list[str] = [row.name for row in _LANGUAGE_ROWS]
LANGUAGE_SET = frozenset(LANGUAGES)
_BY_NAME = {row.name: row for row in _LANGUAGE_ROWS}
_PROVIDER_FIELDS = (
    "google", "bing", "libre", "lingva", "mymemory", "deepl",
    "translategemma", "ocrspace", "tesseract",
)


def codes_for(provider: str, *, include_empty: bool = False) -> dict[str, str]:
    """Return {language name: provider code} for supported languages."""
    if provider not in _PROVIDER_FIELDS:
        raise KeyError(f"unknown provider: {provider}")
    out: dict[str, str] = {}
    for row in _LANGUAGE_ROWS:
        code = getattr(row, provider)
        if code or include_empty:
            out[row.name] = code
    return out


def is_supported(provider: str, language: str) -> bool:
    row = _BY_NAME.get(language)
    if row is None:
        return False
    return bool(getattr(row, provider))


def provider_code(provider: str, language: str) -> str | None:
    """Explicit code for a language, or None (Auto/unknown/unsupported)."""
    if (language or "").strip().lower() in ("", "auto"):
        return None
    row = _BY_NAME.get(language)
    if row is None:
        return None
    code = getattr(row, provider)
    return code or None


GOOGLE_LANG = codes_for("google")
BING_LANG = codes_for("bing")
LIBRE_LANG = codes_for("libre")
LINGVA_LANG = codes_for("lingva")
MYMEMORY_LANG = codes_for("mymemory")
DEEPL_LANG = codes_for("deepl")
TRANSLATEGEMMA_LANG = codes_for("translategemma")
OCRSPACE_LANG = codes_for("ocrspace")
TESSERACT_LANG = codes_for("tesseract")
