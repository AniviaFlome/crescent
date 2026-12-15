"""Google free endpoint (unofficial GT endpoint). No key needed."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from ..languages import GOOGLE_LANG as _LANG
from .base import TranslateError, TranslateResult, Translator, error_from_http


class GoogleFreeTranslator(Translator):
    name = "google"

    def __init__(self, timeout: float = 15.0):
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
                raise TranslateError(f"google: unsupported source language {src!r}")
        tl = _LANG.get(dst)
        if not tl:
            raise TranslateError(f"google: unsupported target language {dst!r}")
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
        except urllib.error.HTTPError as e:
            raise error_from_http(e, "google", f"google failed: {e}") from e
        except Exception as e:
            raise TranslateError(f"google failed: {e}") from e
