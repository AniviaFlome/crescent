"""Google free endpoint (unofficial GT endpoint). No key needed."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .base import TranslateError, TranslateResult, Translator

_LANG = {
    "Japanese": "ja",
    "English": "en",
    "Korean": "ko",
    "Chinese (Simplified)": "zh-CN",
    "Chinese (Traditional)": "zh-TW",
    "French": "fr",
    "German": "de",
    "Spanish": "es",
    "Portuguese": "pt",
    "Russian": "ru",
    "Turkish": "tr",
}


class GoogleFreeTranslator(Translator):
    name = "google"

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        sl, tl = _LANG.get(src, "auto"), _LANG.get(dst, "en")
        q = urllib.parse.urlencode({"client": "gtx", "sl": sl, "tl": tl, "dt": "t", "q": text})
        url = f"https://translate.googleapis.com/translate_a/single?{q}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            out = "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
            if not out:
                raise TranslateError("google: empty response")
            return TranslateResult(out, self.name)
        except TranslateError:
            raise
        except Exception as e:
            raise TranslateError(f"google failed: {e}") from e
