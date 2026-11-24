"""Bing/Edge free web translator (no key). Stdlib urllib only."""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request

from .base import TranslateError, TranslateResult, Translator

_LANG = {
    "Japanese": "ja",
    "English": "en",
    "Korean": "ko",
    "Chinese (Simplified)": "zh-Hans",
    "Chinese (Traditional)": "zh-Hant",
    "French": "fr",
    "German": "de",
    "Spanish": "es",
    "Portuguese": "pt",
    "Russian": "ru",
    "Turkish": "tr",
}


def _lang(name: str, default: str) -> str:
    return _LANG.get(name, default)


class BingFreeTranslator(Translator):
    name = "bing"

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout
        self._lock = threading.Lock()
        self._token = ""
        self._token_exp = 0.0

    def _edge_token(self) -> str:
        now = time.monotonic()
        with self._lock:
            if self._token and now < self._token_exp:
                return self._token
        req = urllib.request.Request(
            "https://edge.microsoft.com/translate/auth",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            token = r.read().decode("utf-8").strip()
        if not token:
            raise TranslateError("bing: empty auth token")
        with self._lock:
            self._token = token
            # Edge JWTs last ~10 minutes; refresh well before expiry.
            self._token_exp = time.monotonic() + 480.0
        return token

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        sl = _lang(src, "")
        tl = _lang(dst, "en")
        try:
            token = self._edge_token()
            params = {"api-version": "3.0", "to": tl}
            if sl:
                params["from"] = sl
            url = ("https://api-edge.cognitive.microsofttranslator.com/translate?"
                   + urllib.parse.urlencode(params))
            body = json.dumps([{"Text": text}]).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0",
                },
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            out = ""
            if isinstance(data, list) and data:
                trs = (data[0].get("translations") or [])
                if trs:
                    out = str(trs[0].get("text") or "").strip()
            if out:
                return TranslateResult(out, self.name)
        except TranslateError:
            raise
        except Exception as e:
            with self._lock:
                self._token = ""
                self._token_exp = 0.0
            raise TranslateError(f"bing failed: {e}") from e
        raise TranslateError("bing: empty response")
