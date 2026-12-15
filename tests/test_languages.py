"""Language registry, detection, Auto handling, and provider code tests."""
from __future__ import annotations

import json
import urllib.parse

import pytest

from crescent.config import AppConfig, Profile, Region
from crescent.languages import (
    BING_LANG,
    DEEPL_LANG,
    GOOGLE_LANG,
    LANGUAGE_SET,
    LANGUAGES,
    LIBRE_LANG,
    LINGVA_LANG,
    MYMEMORY_LANG,
    OCRSPACE_LANG,
    TRANSLATEGEMMA_LANG,
    codes_for,
    is_supported,
    provider_code,
)
from crescent.pipeline import TranslationPipeline
from crescent.textutils import guess_source_lang
from crescent.translate.base import TranslateError, TranslateResult, Translator
from crescent.translate.chain import TranslatorChain
from crescent.translate.google import GoogleFreeTranslator
from crescent.translate.ollama import build_milmmt_prompt, build_translategemma_prompt


def _profile(**kw):
    return Profile(name="p", region=Region(0, 0, 100, 50), **kw)


LEGACY_11 = [
    "Japanese", "English", "Chinese (Simplified)", "Chinese (Traditional)",
    "Korean", "French", "German", "Spanish", "Portuguese", "Russian", "Turkish",
]


def test_registry_has_at_least_25_languages_and_complete_legacy_maps():
    assert len(LANGUAGES) >= 25
    assert len(LANGUAGE_SET) == len(LANGUAGES)
    assert len(set(LANGUAGES)) == len(LANGUAGES)
    tables = {
        "google": GOOGLE_LANG, "bing": BING_LANG, "deepl": DEEPL_LANG,
        "translategemma": TRANSLATEGEMMA_LANG, "libre": LIBRE_LANG,
        "lingva": LINGVA_LANG, "mymemory": MYMEMORY_LANG, "ocrspace": OCRSPACE_LANG,
    }
    for provider, table in tables.items():
        assert set(table) == set(codes_for(provider))
        for lang in LEGACY_11:
            assert lang in table, f"{provider} missing legacy language {lang}"
    assert DEEPL_LANG["Chinese (Traditional)"] == "ZH-HANT"
    assert OCRSPACE_LANG["Turkish"] == "tur"


def test_unsupported_provider_language_is_explicit():
    assert provider_code("deepl", "Thai") is None
    assert not is_supported("deepl", "Thai")
    assert is_supported("google", "Thai")
    assert provider_code("google", "Auto") is None


@pytest.mark.parametrize("text,expected", [
    ("Bonjour, comment allez-vous?", "French"),
    ("Guten Morgen, wie geht es dir?", "German"),
    ("¿Dónde está la biblioteca?", "Spanish"),
    ("Olá, como você está?", "Portuguese"),
    ("Ciao, come stai?", "Italian"),
    ("Dzień dobry, jak się masz?", "Polish"),
    ("Xin chào, bạn khỏe không?", "Vietnamese"),
    ("Selamat pagi, apa kabar?", "Indonesian"),
    ("Привіт, як справи?", "Ukrainian"),
    ("Привет мир", "Russian"),
    ("Καλημέρα τι κάνεις;", "Greek"),
    ("مرحبا كيف حالك؟", "Arabic"),
    ("שלום מה שלומך?", "Hebrew"),
    ("नमस्ते कैसे हो?", "Hindi"),
    ("สวัสดีครับ สบายดีไหม", "Thai"),
    ("안녕하세요", "Korean"),
    ("你好世界", "Chinese (Simplified)"),
    ("異議あり！", "Japanese"),
    ("Hello world", "English"),
    ("Hold it!", "English"),
    ("Şimdi oyunu başlat", "Turkish"),
])
def test_script_and_latin_language_detection(text, expected):
    assert guess_source_lang(text) == expected


def test_uncertain_latin_detection_returns_empty():
    assert guess_source_lang("...") == ""
    assert guess_source_lang("42 42") == ""


def test_resolve_auto_detects_latin_languages_without_english_bias():
    cfg = AppConfig(src_lang="Japanese", auto_detect_lang=True)
    assert cfg.resolve_src_lang(_profile(), "Bonjour, comment allez-vous?") == (
        "French", "French")
    assert cfg.resolve_src_lang(_profile(), "Guten Morgen, wie geht es dir?") == (
        "German", "German")
    assert cfg.resolve_src_lang(_profile(), "¿Dónde está la biblioteca?") == (
        "Spanish", "Spanish")


def test_resolve_uncertain_falls_back_to_configured_language_not_english():
    cfg = AppConfig(src_lang="Japanese", auto_detect_lang=True)
    src, detected = cfg.resolve_src_lang(_profile(), "...")
    assert (src, detected) == ("Japanese", "")


def test_resolve_explicit_auto_returns_auto_when_uncertain():
    cfg = AppConfig(src_lang="auto", auto_detect_lang=False)
    assert cfg.resolve_src_lang(_profile(), "42") == ("Auto", "")
    assert cfg.resolve_src_lang(_profile(), "Bonjour, comment allez-vous?") == (
        "French", "French")


def test_pipeline_forwards_auto_source_to_chain():
    from crescent.ocr.pipeline import OcrResult
    from crescent.translate.base import TranslateResult, Translator

    class FakeOcr:
        engine_name = "rapid"

        def run(self, png):
            return OcrResult(["42"], "42", "rapid", [], 0.9, {})

    class Echo(Translator):
        name = "echo"

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult(f"{src}:{text}", self.name)

    cfg = AppConfig(translators=["echo"], src_lang="auto", dst_lang="French",
                    auto_detect_lang=False)
    pipe = TranslationPipeline.__new__(TranslationPipeline)
    pipe.cfg = cfg
    pipe.profile = _profile()
    pipe.ocr = FakeOcr()
    pipe._english_ocr = None
    pipe.chain = TranslatorChain([Echo()], use_cache=False)
    pipe._last = None
    res = pipe.run(b"png", [])
    assert res.error == ""
    assert res.dst == "Auto:42"


def test_google_auto_source_and_unsupported_language(monkeypatch):
    seen: list[str] = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps([[["Bonjour", "Hello", None, None, 10]]]).encode()

    def fake_open(req, timeout=None):
        seen.append(req.full_url)
        return Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_open)
    out = GoogleFreeTranslator().translate("Hello", "Auto", "French")
    assert out.text == "Bonjour"
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(seen[0]).query)
    assert qs["sl"] == ["auto"] and qs["tl"] == ["fr"]

    with pytest.raises(TranslateError, match="unsupported target"):
        # Thai is supported by Google; use a deliberately unknown language name.
        GoogleFreeTranslator().translate("Hello", "English", "Klingon")


def test_auto_prompts_for_llm_providers():
    p = build_milmmt_prompt("Bonjour", "Auto", "English")
    assert "Detect the source language" in p and "English:" in p
    assert "Auto:" not in p
    with pytest.raises(TranslateError, match="explicit source"):
        build_translategemma_prompt("Bonjour", "Auto", "English")


def test_chain_auto_source_works_with_provider_accepting_auto():
    class AutoAware(Translator):
        name = "auto"

        def translate(self, text, src="Japanese", dst="English", context=None):
            assert src == "Auto"
            return TranslateResult("translated", self.name)

    out = TranslatorChain([AutoAware()], use_cache=False).translate(
        "Bonjour", "Auto", "English")
    assert out.result is not None and out.result.text == "translated"
