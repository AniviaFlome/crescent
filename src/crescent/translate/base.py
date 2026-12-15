"""Translator base types and structured provider error metadata."""
from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime


class TranslateError(RuntimeError):
    """Translation failure with optional retry/circuit metadata.

    Existing adapters may keep raising ``TranslateError("message")``; the
    chain classifies unannotated errors from their status text.  HTTP-aware
    adapters can pass ``retryable``/``status``/``retry_after`` explicitly.
    """

    def __init__(self, message: str = "", *, retryable: bool | None = None,
                 status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status
        self.retry_after = retry_after


def parse_retry_after(value) -> float | None:
    """Parse an HTTP Retry-After value (seconds or HTTP-date) to seconds."""
    if value is None:
        return None
    try:
        seconds = float(str(value).strip())
        return max(0.0, seconds)
    except (TypeError, ValueError):
        pass
    try:
        dt = parsedate_to_datetime(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return max(0.0, (dt - datetime.now(UTC)).total_seconds())
    except Exception:
        return None


def error_from_http(exc: Exception, label: str, message: str | None = None) -> TranslateError:
    """Build a TranslateError from an HTTP/network exception with metadata."""
    status = getattr(exc, "status", None) or getattr(exc, "code", None)
    try:
        status = int(status) if status is not None else None
    except (TypeError, ValueError):
        status = None
    retry_after = None
    headers = getattr(exc, "headers", None)
    if headers is not None:
        try:
            retry_after = parse_retry_after(headers.get("Retry-After"))
        except Exception:
            retry_after = None
    if hasattr(exc, "retry_after") and exc.retry_after is not None:
        try:
            retry_after = max(0.0, float(exc.retry_after))
        except (TypeError, ValueError):
            pass
    retryable = None
    if status is not None:
        if status in (408, 425, 429, 500, 502, 503, 504):
            retryable = True
        elif 400 <= status < 500:
            retryable = False
    msg = message or f"{label} failed: {exc}"
    return TranslateError(msg, retryable=retryable, status=status, retry_after=retry_after)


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
