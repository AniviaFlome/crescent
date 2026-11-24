"""Lingva (Google-scrape frontend) translator. No key, configurable host."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .base import TranslateError, TranslateResult, Translator

_LANG = {
    "Japanese": "ja",
    "English": "en",
    "Korean": "ko",
    "Chinese (Simplified)": "zh",
    "Chinese (Traditional)": "zh",
    "French": "fr",
    "German": "de",
    "Spanish": "es",
    "Portuguese": "pt",
    "Russian": "ru",
    "Turkish": "tr",
}


class LingvaTranslator(Translator):
    name = "lingva"

    def __init__(self, host: str = "https://lingva.ml", timeout: float = 15.0):
        self.host = (host or "https://lingva.ml").rstrip("/")
        self.timeout = timeout

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        sl, tl = _LANG.get(src, "auto"), _LANG.get(dst, "en")
        url = f"{self.host}/api/v1/{sl}/{tl}/{urllib.parse.quote(text)}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            out = str(data.get("translation", "")).strip()
            if not out:
                raise TranslateError("lingva: empty response")
            return TranslateResult(out, self.name)
        except TranslateError:
            raise
        except Exception as e:
            raise TranslateError(f"lingva failed: {e}") from e
