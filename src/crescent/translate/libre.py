"""LibreTranslate (self-hostable) translator. Works with public or local hosts."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .base import TranslateError, TranslateResult, Translator, validate_http_url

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


class LibreTranslator(Translator):
    name = "libre"

    def __init__(self, host: str = "http://127.0.0.1:5000",
                 api_key: str = "", timeout: float = 20.0):
        self.host = (host or "http://127.0.0.1:5000").rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        sl, tl = _LANG.get(src, "auto"), _LANG.get(dst, "en")
        payload = {"q": text, "source": sl, "target": tl, "format": "text"}
        if self.api_key:
            payload["api_key"] = self.api_key
        try:
            safe_host = validate_http_url(self.host, label="libre host").rstrip("/")
            body = json.dumps(payload).encode()
            req = urllib.request.Request(
                safe_host + "/translate", data=body,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            out = str(data.get("translatedText", "")).strip()
            if not out:
                raise TranslateError("libre: empty response")
            return TranslateResult(out, self.name)
        except TranslateError:
            raise
        except Exception as e:
            raise TranslateError(f"libre failed: {e}") from e
