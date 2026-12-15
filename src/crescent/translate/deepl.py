"""DeepL API (needs key)."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from ..languages import DEEPL_LANG as _LANG
from .base import TranslateError, TranslateResult, Translator, error_from_http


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
        target = _LANG.get(dst)
        if not target:
            raise TranslateError(f"deepl: unsupported target language {dst!r}")
        params = {"text": text, "target_lang": target}
        if (src or "").strip().lower() not in ("", "auto"):
            src_code = _LANG.get(src)
            if not src_code:
                raise TranslateError(f"deepl: unsupported source language {src!r}")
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
        except urllib.error.HTTPError as e:
            raise error_from_http(e, "deepl", f"deepl failed: {e}") from e
        except Exception as e:
            raise TranslateError(f"deepl failed: {e}") from e
