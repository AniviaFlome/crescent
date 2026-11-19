"""Turkish is selectable end to end: UI list, auto-detect, provider codes."""
from crescent.config import AppConfig, Profile
from crescent.ocr.online import _LANG as OCR_LANG
from crescent.translate.bing import _LANG as BING_LANG
from crescent.translate.deepl import _LANG as DEEPL_LANG
from crescent.translate.google import _LANG as GOOGLE_LANG
from crescent.translate.libre import _LANG as LIBRE_LANG
from crescent.translate.lingva import _LANG as LINGVA_LANG
from crescent.translate.mymemory import _LANG as MYMEMORY_LANG


def test_turkish_codes_for_every_translator_and_online_ocr():
    assert GOOGLE_LANG["Turkish"] == "tr"
    assert BING_LANG["Turkish"] == "tr"
    assert LIBRE_LANG["Turkish"] == "tr"
    assert LINGVA_LANG["Turkish"] == "tr"
    assert MYMEMORY_LANG["Turkish"] == "tr"
    assert DEEPL_LANG["Turkish"] == "TR"
    assert OCR_LANG["Turkish"] == "tur"


def test_auto_detect_resolves_turkish():
    cfg = AppConfig(auto_detect_lang=True)
    src, detected = cfg.resolve_src_lang(Profile(), "Kılıcı al ve kapıyı aç")
    assert (src, detected) == ("Turkish", "Turkish")
