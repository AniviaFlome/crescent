"""LibreTranslate (self-hostable) translator. Works with public or local hosts."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from ..languages import LIBRE_LANG as _LANG
from .base import (
    TranslateError,
    TranslateResult,
    Translator,
    error_from_http,
    validate_http_url,
)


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
        if (src or "").strip().lower() in ("", "auto"):
            sl = "auto"
        else:
            sl = _LANG.get(src)
            if not sl:
                raise TranslateError(f"libre: unsupported source language {src!r}")
        tl = _LANG.get(dst)
        if not tl:
            raise TranslateError(f"libre: unsupported target language {dst!r}")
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
        except urllib.error.HTTPError as e:
            raise error_from_http(e, "libre", f"libre failed: {e}") from e
        except Exception as e:
            raise TranslateError(f"libre failed: {e}") from e
