"""Bing web translator (no key). Stdlib urllib + session cookie jar."""
from __future__ import annotations

import http.cookiejar
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from ..languages import BING_LANG as _LANG
from .base import TranslateError, TranslateResult, Translator, error_from_http

_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _lang(name: str, default: str) -> str:
    return _LANG.get(name, default)


class BingFreeTranslator(Translator):
    name = "bing"

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout
        self._lock = threading.Lock()
        self._opener = None
        self._host = "www.bing.com"
        self._referer = "https://www.bing.com/translator"
        self._ig = ""
        self._iid = "translator.5023"
        self._key = ""
        self._token = ""
        self._session_exp = 0.0
        self._count = 0

    def _clear_session(self) -> None:
        with self._lock:
            self._opener = None
            self._host = "www.bing.com"
            self._referer = "https://www.bing.com/translator"
            self._ig = ""
            self._iid = "translator.5023"
            self._key = ""
            self._token = ""
            self._session_exp = 0.0
            self._count = 0

    def _ensure_session(self, force: bool = False):
        now = time.monotonic()
        with self._lock:
            if not force and self._opener is not None and now < self._session_exp:
                self._count += 1
                return (
                    self._opener,
                    self._host,
                    self._referer,
                    self._ig,
                    self._iid,
                    self._key,
                    self._token,
                    self._count,
                )

        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        req = urllib.request.Request(
            "https://www.bing.com/translator",
            headers={"User-Agent": _UA},
        )
        with opener.open(req, timeout=self.timeout) as r:
            html = r.read().decode("utf-8", errors="replace")
            final_url = r.geturl() or "https://www.bing.com/translator"

        ig_m = re.search(r'IG:"([A-Za-z0-9]+)"', html)
        iid_m = re.search(r'data-iid="([^"]+)"', html)
        abuse_m = re.search(
            r'var\s+params_AbusePreventionHelper\s*=\s*\[(\d+),\s*"([^"]+)"(?:,\s*(\d+))?\]',
            html,
        )
        if not ig_m or not abuse_m:
            raise TranslateError("bing: failed to parse translator session tokens")

        ig = ig_m.group(1)
        iid = iid_m.group(1) if iid_m else "translator.5023"
        key = abuse_m.group(1)
        token = abuse_m.group(2)
        ttl = min(max(60.0, int(abuse_m.group(3)) / 1000.0 * 0.8), 1800.0) if abuse_m.group(3) else 1200.0
        host = urllib.parse.urlparse(final_url).netloc or "www.bing.com"

        with self._lock:
            self._opener = opener
            self._host = host
            self._referer = final_url
            self._ig = ig
            self._iid = iid
            self._key = key
            self._token = token
            self._session_exp = time.monotonic() + ttl
            self._count = 1
            return (opener, host, final_url, ig, iid, key, token, 1)

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        if (src or "").strip().lower() in ("", "auto"):
            sl = "auto-detect"
        else:
            sl = _LANG.get(src)
            if not sl:
                raise TranslateError(f"bing: unsupported source language {src!r}")
        tl = _LANG.get(dst)
        if not tl:
            raise TranslateError(f"bing: unsupported target language {dst!r}")
        for attempt in (0, 1):
            try:
                opener, host, referer, ig, iid, key, token, count = self._ensure_session(
                    force=(attempt > 0)
                )
                url = f"https://{host}/ttranslatev3?isVertical=1&IG={ig}&IID={iid}.{count}"
                form = urllib.parse.urlencode({
                    "fromLang": sl,
                    "text": text,
                    "to": tl,
                    "token": token,
                    "key": key,
                }).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=form,
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Origin": f"https://{host}",
                        "Referer": referer,
                        "User-Agent": _UA,
                    },
                )
                with opener.open(req, timeout=self.timeout) as r:
                    data = json.loads(r.read().decode("utf-8"))
                if isinstance(data, list) and data:
                    trs = data[0].get("translations") or []
                    if trs:
                        out = str(trs[0].get("text") or "").strip()
                        if out:
                            return TranslateResult(out, self.name)
                if isinstance(data, dict):
                    code = data.get("statusCode")
                    self._clear_session()
                    if code in (205, 401, 403) and attempt == 0:
                        continue
                    raise TranslateError(
                        f"bing error {code}: {data.get('errorMessage') or data}",
                        status=int(code) if isinstance(code, int) else None,
                        retryable=(isinstance(code, int) and code >= 500),
                    )
                break
            except TranslateError:
                raise
            except urllib.error.HTTPError as e:
                self._clear_session()
                if e.code in (401, 403) and attempt == 0:
                    continue
                raise error_from_http(e, "bing", f"bing failed: {e}") from e
            except Exception as e:
                self._clear_session()
                raise TranslateError(f"bing failed: {e}") from e
        raise TranslateError("bing: empty response")
