"""Bing free web translator (no key). Stdlib urllib only."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .base import TranslateError, TranslateResult, Translator

_LANG = {"Japanese": "ja", "English": "en", "Korean": "ko",
         "Chinese (Simplified)": "zh-Hans", "Chinese (Traditional)": "zh-Hant",
         "French": "fr", "German": "de", "Spanish": "es", "Russian": "ru",
         "Turkish": "tr"}


def _lang(name: str, default: str) -> str:
    return _LANG.get(name, default)


class BingFreeTranslator(Translator):
    name = "bing"

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        sl, tl = _lang(src, "auto-detect"), _lang(dst, "en")
        try:
            form = urllib.parse.urlencode(
                {"fromLang": sl, "text": text, "to": tl}).encode()
            req = urllib.request.Request(
                "https://www.bing.com/ttranslatev3",
                data=form,
                headers={"User-Agent": "Mozilla/5.0",
                         "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            # [{"translations":[{"text": "...", "to": "en"}]}]
            out = ""
            if isinstance(data, list) and data:
                trs = (data[0].get("translations") or [])
                if trs:
                    out = str(trs[0].get("text") or "").strip()
            if out:
                return TranslateResult(out, self.name)
        except Exception as e:
            raise TranslateError(f"bing failed: {e}") from e
        raise TranslateError("bing: empty response")
