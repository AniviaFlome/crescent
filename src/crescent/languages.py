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
    argos: str = ""


# 30 common game-translation languages.  Empty code means the provider does
# not support that language; adapters raise a clear unsupported error instead
# of silently falling back to English.
_LANGUAGE_ROWS: tuple[Language, ...] = (
    Language("Japanese", "ja", "ja", "ja", "ja", "ja", "JA", "ja", "jpn", "jpn", "ja"),
    Language("English", "en", "en", "en", "en", "en", "EN", "en", "eng", "eng", "en"),
    Language("Chinese (Simplified)", "zh-CN", "zh-Hans", "zh", "zh", "zh-CN", "ZH", "zh-Hans", "chs", "chi_sim", "zh"),
    Language("Chinese (Traditional)", "zh-TW", "zh-Hant", "zh", "zh", "zh-TW", "ZH-HANT", "zh-Hant", "cht", "chi_tra", "zh"),
    Language("Korean", "ko", "ko", "ko", "ko", "ko", "KO", "ko", "kor", "kor", "ko"),
    Language("French", "fr", "fr", "fr", "fr", "fr", "FR", "fr", "fre", "fra", "fr"),
    Language("German", "de", "de", "de", "de", "de", "DE", "de", "ger", "deu", "de"),
    Language("Spanish", "es", "es", "es", "es", "es", "ES", "es", "spa", "spa", "es"),
    Language("Portuguese", "pt", "pt", "pt", "pt", "pt", "PT", "pt", "por", "por", "pt"),
    Language("Italian", "it", "it", "it", "it", "it", "IT", "it", "ita", "ita", "it"),
    Language("Russian", "ru", "ru", "ru", "ru", "ru", "RU", "ru", "rus", "rus", "ru"),
    Language("Ukrainian", "uk", "uk", "uk", "uk", "uk", "", "uk", "ukr", "ukr", "uk"),
    Language("Turkish", "tr", "tr", "tr", "tr", "tr", "TR", "tr", "tur", "tur", "tr"),
    Language("Dutch", "nl", "nl", "nl", "nl", "nl", "NL", "nl", "dut", "nld", "nl"),
    Language("Polish", "pl", "pl", "pl", "pl", "pl", "PL", "pl", "pol", "pol", "pl"),
    Language("Czech", "cs", "cs", "cs", "cs", "cs", "CS", "cs", "cze", "ces", "cs"),
    Language("Swedish", "sv", "sv", "sv", "sv", "sv", "", "sv", "swe", "swe", "sv"),
    Language("Danish", "da", "da", "da", "da", "da", "", "da", "dan", "dan", "da"),
    Language("Norwegian", "no", "nb", "no", "no", "no", "", "no", "nor", "nor", "no"),
    Language("Finnish", "fi", "fi", "fi", "fi", "fi", "", "fi", "fin", "fin", "fi"),
    Language("Greek", "el", "el", "el", "el", "el", "EL", "el", "gre", "ell", "el"),
    Language("Arabic", "ar", "ar", "ar", "ar", "ar", "", "ar", "ara", "ara", "ar"),
    Language("Hebrew", "he", "he", "he", "he", "he", "", "he", "heb", "heb", "he"),
    Language("Hindi", "hi", "hi", "hi", "hi", "hi", "", "hi", "hin", "hin", "hi"),
    Language("Thai", "th", "th", "th", "th", "th", "", "th", "tha", "tha", "th"),
    Language("Vietnamese", "vi", "vi", "vi", "vi", "vi", "", "vi", "vie", "vie", "vi"),
    Language("Indonesian", "id", "id", "id", "id", "id", "", "id", "ind", "ind", "id"),
    Language("Romanian", "ro", "ro", "ro", "ro", "ro", "RO", "ro", "rum", "ron", "ro"),
    Language("Hungarian", "hu", "hu", "hu", "hu", "hu", "HU", "hu", "hun", "hun", "hu"),
    Language("Bulgarian", "bg", "bg", "bg", "bg", "bg", "BG", "bg", "bul", "bul", "bg"),
)

LANGUAGES: list[str] = [row.name for row in _LANGUAGE_ROWS]
LANGUAGE_SET = frozenset(LANGUAGES)
_BY_NAME = {row.name: row for row in _LANGUAGE_ROWS}
_PROVIDER_FIELDS = (
    "google", "bing", "libre", "lingva", "mymemory", "deepl",
    "translategemma", "ocrspace", "tesseract", "argos",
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
ARGOS_LANG = codes_for("argos")
