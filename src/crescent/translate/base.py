"""Translator base types."""
from __future__ import annotations

import urllib.parse
from dataclasses import dataclass


class TranslateError(RuntimeError):
    pass


def validate_http_url(url: str, *, label: str = "URL") -> str:
    """Reject non-HTTP(S) URLs (e.g. file://) before passing to urllib.request.urlopen."""
    raw = str(url or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise TranslateError(f"invalid {label} (must be http:// or https://): {raw!r}")
    return raw


@dataclass
class TranslateResult:
    text: str
    provider: str


class Translator:
    name: str = "base"

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        raise NotImplementedError
