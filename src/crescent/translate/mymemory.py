"""MyMemory free quota translator (no key). Stdlib only."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from ..languages import MYMEMORY_LANG as _LANG
from .base import TranslateError, TranslateResult, Translator, error_from_http


class MyMemoryTranslator(Translator):
    name = "mymemory"

    def __init__(self, timeout: float = 15.0, email: str = ""):
        self.timeout = timeout
        self.email = email

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        if (src or "").strip().lower() in ("", "auto"):
            sl = "Autodetect"
        else:
            sl = _LANG.get(src)
            if not sl:
                raise TranslateError(f"mymemory: unsupported source language {src!r}")
        tl = _LANG.get(dst)
        if not tl:
            raise TranslateError(f"mymemory: unsupported target language {dst!r}")
        q = {"q": text, "langpair": f"{sl}|{tl}"}
        if self.email:
            q["de"] = self.email
        url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(q)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            try:
                status = int(data.get("responseStatus", 200))
            except (TypeError, ValueError):
                status = 200
            out = str((data.get("responseData") or {}).get("translatedText") or "").strip()
            if (
                status != 200
                or bool(data.get("quotaFinished"))
                or not out
                or out.upper() == "QUERY LENGTH LIMIT EXCEEDED"
                or out.upper().startswith("MYMEMORY WARNING:")
            ):
                detail = data.get("responseDetails") or out or data
                raise TranslateError(f"mymemory quota/error (status={status}): {detail}")
            return TranslateResult(out, self.name)
        except TranslateError:
            raise
        except urllib.error.HTTPError as e:
            raise error_from_http(e, "mymemory", f"mymemory failed: {e}") from e
        except Exception as e:
            raise TranslateError(f"mymemory failed: {e}") from e
