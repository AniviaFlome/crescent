"""Lingva (Google-scrape frontend) translator. No key, configurable host."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from ..languages import LINGVA_LANG as _LANG
from .base import TranslateError, TranslateResult, Translator, validate_http_url

DEFAULT_HOST = "https://lingva.ml"
FALLBACK_HOSTS = (
    "https://lingva.ml",
    "https://lingva.thedaviddelta.com",
    "https://lingva.dialectapp.org",
)

_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

class LingvaTranslator(Translator):
    name = "lingva"

    def __init__(self, host: str = DEFAULT_HOST, timeout: float = 15.0):
        self.host = (host or DEFAULT_HOST).rstrip("/")
        self._custom_host = bool((host or "").strip()) and self.host != DEFAULT_HOST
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
                raise TranslateError(f"lingva: unsupported source language {src!r}")
        tl = _LANG.get(dst)
        if not tl:
            raise TranslateError(f"lingva: unsupported target language {dst!r}")
        encoded = urllib.parse.quote(text, safe="")
        hosts = (self.host,) if self._custom_host else FALLBACK_HOSTS
        errs: list[str] = []
        for host in hosts:
            try:
                safe_host = validate_http_url(host, label="lingva host").rstrip("/")
                url = f"{safe_host}/api/v1/{sl}/{tl}/{encoded}"
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": _UA, "Accept": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    data = json.loads(r.read().decode("utf-8"))
                out = str(data.get("translation", "")).strip()
                if out:
                    return TranslateResult(out, self.name)
                errs.append(f"{host}: empty response")
            except urllib.error.HTTPError as e:
                errs.append(f"{host}: HTTP {e.code}")
            except Exception as e:
                errs.append(f"{host}: {e}")
        joined = "; ".join(errs)
        if not self._custom_host:
            raise TranslateError(
                f"lingva failed ({joined}) — public Lingva instances are currently "
                "blocked/down; set a custom/self-hosted Lingva host in "
                "Settings → Translation or use Google/Bing/Ollama"
            )
        raise TranslateError(f"lingva failed: {joined}")
