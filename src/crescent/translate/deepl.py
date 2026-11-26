"""DeepL API (needs key)."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .base import TranslateError, TranslateResult, Translator

_LANG = {
    "Japanese": "JA",
    "English": "EN",
    "Korean": "KO",
    "Chinese (Simplified)": "ZH",
    "Chinese (Traditional)": "ZH-HANT",
    "French": "FR",
    "German": "DE",
    "Spanish": "ES",
    "Portuguese": "PT",
    "Russian": "RU",
    "Turkish": "TR",
}


class DeepLTranslator(Translator):
    name = "deepl"

    def __init__(self, api_key: str = "", free: bool | None = None, timeout: float = 15.0):
        self.api_key = (api_key or "").strip()
        # DeepL Free API keys always end with ':fx'; Pro keys do not.
        self.free = self.api_key.endswith(":fx") if free is None else bool(free)
        self.timeout = timeout

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not self.api_key:
            raise TranslateError("deepl: missing API key")
        if not text.strip():
            return TranslateResult("", self.name)
        host = "api-free.deepl.com" if self.free else "api.deepl.com"
        params = {
            "text": text,
            "target_lang": _LANG.get(dst, "EN"),
        }
        src_code = _LANG.get(src)
        if src_code:
            # DeepL auto-detects source language when source_lang is omitted.
            params["source_lang"] = "ZH" if src_code == "ZH-HANT" else src_code
        body = urllib.parse.urlencode(params).encode()
        req = urllib.request.Request(f"https://{host}/v2/translate", data=body,
                                     headers={"Authorization": f"DeepL-Auth-Key {self.api_key}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            out = str(data["translations"][0]["text"] or "").strip()
            if not out:
                raise TranslateError("deepl: empty response")
            return TranslateResult(out, self.name)
        except TranslateError:
            raise
        except Exception as e:
            raise TranslateError(f"deepl failed: {e}") from e
