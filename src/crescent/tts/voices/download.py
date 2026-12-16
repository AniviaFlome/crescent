"""Piper voice id validation, URL builders, and download helpers."""
from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

from ._compat import resolve_root_symbol
from ._constants import (
    _ACTIVE_DOWNLOAD_LOCK,
    _ACTIVE_DOWNLOADS,
    _MAX_CONFIG_BYTES,
    _PIPER_ID_RE,
    DEFAULT_PIPER_BASE_URL,
    PiperVoiceCancelled,
    PiperVoiceError,
)


def normalize_piper_voice_id(voice_id: str) -> str:
    raw = str(voice_id or "").strip()
    if not raw:
        raise PiperVoiceError("Piper voice id is required")
    if raw.endswith(".onnx.json"):
        raw = raw[:-10]
    elif raw.endswith(".onnx"):
        raw = raw[:-5]
    if "/" in raw or "\\" in raw or ".." in raw:
        raise PiperVoiceError(
            f"Invalid Piper voice id {voice_id!r} — use a voice id like "
            "en_US-lessac-medium or a direct .onnx URL."
        )
    id_re = resolve_root_symbol("_PIPER_ID_RE", _PIPER_ID_RE)
    if not id_re.fullmatch(raw):
        raise PiperVoiceError(
            f"Invalid Piper voice id {voice_id!r} — use letters, digits, dots, "
            "dashes and underscores."
        )
    return raw


def voice_id_from_url(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(str(url or "").strip())
        name = Path(urllib.parse.unquote(parsed.path or "")).name
    except Exception:
        name = ""
    if name.endswith(".onnx.json"):
        name = name[:-10]
    elif name.endswith(".onnx"):
        name = name[:-5]
    normalize = resolve_root_symbol(
        "normalize_piper_voice_id", normalize_piper_voice_id)
    return normalize(name) if name else ""


def _piper_model_relpath(voice_id: str) -> str:
    normalize = resolve_root_symbol(
        "normalize_piper_voice_id", normalize_piper_voice_id)
    vid = normalize(voice_id)
    parts = vid.split("-")
    if len(parts) < 3:
        return f"{vid}.onnx"
    lang_region = parts[0]
    language = lang_region.split("_", 1)[0] or lang_region
    quality = parts[-1]
    voice = "-".join(parts[1:-1])
    return f"{language}/{lang_region}/{voice}/{quality}/{vid}.onnx"


def piper_voice_urls(voice_id: str, base_url: str = "") -> tuple[str, str]:
    """Return for a Piper voice id."""
    normalize = resolve_root_symbol(
        "normalize_piper_voice_id", normalize_piper_voice_id)
    relpath = resolve_root_symbol("_piper_model_relpath", _piper_model_relpath)
    vid = normalize(voice_id)
    default_base = resolve_root_symbol(
        "DEFAULT_PIPER_BASE_URL", DEFAULT_PIPER_BASE_URL)
    base = str(base_url or "").strip() or (
        os.environ.get("CRESCENT_PIPER_BASE_URL") or ""
    ).strip() or default_base
    rel = relpath(vid)
    model_url = base.rstrip("/") + "/" + rel
    return model_url, model_url + ".json"


def piper_voice_url(
    voice_id: str, base_url: str = "", *, config: bool = False
) -> str:
    urls = resolve_root_symbol("piper_voice_urls", piper_voice_urls)
    model_url, config_url = urls(voice_id, base_url)
    return config_url if config else model_url


def _report_progress(progress, fraction: float, message: str) -> None:
    if not callable(progress):
        return
    try:
        progress(max(0.0, min(1.0, float(fraction))), str(message))
    except Exception:
        pass


def _check_cancel(cancel) -> None:
    if cancel is not None and cancel.is_set():
        raise PiperVoiceCancelled("Piper voice operation cancelled")


def _decode_error(exc: Exception) -> str:
    text = str(exc).strip()
    return text or type(exc).__name__


def _download_bytes_from_url(
    url: str,
    temp_path: Path,
    *,
    timeout: float,
    max_bytes: int,
    progress: Callable[[int, int | None], None] | None = None,
    cancel=None,
) -> tuple[int, str]:
    """Stream a URL into temp_path; return."""
    check_cancel = resolve_root_symbol("_check_cancel", _check_cancel)
    check_cancel(cancel)
    req = urllib.request.Request(
        url, headers={"User-Agent": "Crescent/0.2 (TTS voice manager)"})
    digest = hashlib.sha256()
    total = 0
    content_length: int | None = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            headers = getattr(resp, "headers", None)
            raw_len = ""
            if headers is not None:
                try:
                    raw_len = str(headers.get("Content-Length") or "")
                except Exception:
                    raw_len = ""
            if raw_len.isdigit():
                parsed_len = int(raw_len)
                if parsed_len > 0:
                    content_length = parsed_len
                    if parsed_len > max_bytes:
                        raise PiperVoiceError(
                            f"Download is too large ({parsed_len} bytes; "
                            f"limit {max_bytes} bytes)"
                        )
            with temp_path.open("wb") as handle:
                while True:
                    check_cancel(cancel)
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    if not isinstance(chunk, (bytes, bytearray)):
                        chunk = bytes(chunk)
                    total += len(chunk)
                    if total > max_bytes:
                        raise PiperVoiceError(
                            f"Download exceeded the {max_bytes} byte limit"
                        )
                    handle.write(chunk)
                    digest.update(chunk)
                    if progress is not None:
                        progress(total, content_length)
            if content_length is not None and total != content_length:
                raise PiperVoiceError(
                    f"Download incomplete: expected {content_length} bytes, "
                    f"received {total}"
                )
    except PiperVoiceError:
        raise
    except PiperVoiceCancelled:
        raise
    except Exception as exc:
        decode = resolve_root_symbol("_decode_error", _decode_error)
        raise PiperVoiceError(
            f"Download failed: {decode(exc)}. "
            "Check your network connection and the voice URL."
        ) from exc
    return total, digest.hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _validate_json_config(path: Path) -> None:
    try:
        if path.stat().st_size > _MAX_CONFIG_BYTES:
            raise PiperVoiceError("Piper voice config is too large")
        data = json.loads(path.read_text(encoding="utf-8"))
    except PiperVoiceError:
        raise
    except Exception as exc:
        decode = resolve_root_symbol("_decode_error", _decode_error)
        raise PiperVoiceError(
            f"Downloaded Piper voice config is not valid JSON: "
            f"{decode(exc)}"
        ) from exc
    if not isinstance(data, dict):
        raise PiperVoiceError(
            "Downloaded Piper voice config must be a JSON object")


def _claim_download(key: str) -> None:
    lock = resolve_root_symbol("_ACTIVE_DOWNLOAD_LOCK", _ACTIVE_DOWNLOAD_LOCK)
    active = resolve_root_symbol("_ACTIVE_DOWNLOADS", _ACTIVE_DOWNLOADS)
    with lock:
        if key in active:
            raise PiperVoiceError(
                "A Piper voice operation is already in progress for this voice"
            )
        active.add(key)


def _release_download(key: str) -> None:
    lock = resolve_root_symbol("_ACTIVE_DOWNLOAD_LOCK", _ACTIVE_DOWNLOAD_LOCK)
    active = resolve_root_symbol("_ACTIVE_DOWNLOADS", _ACTIVE_DOWNLOADS)
    with lock:
        active.discard(key)


def _is_download_active(key: str) -> bool:
    lock = resolve_root_symbol("_ACTIVE_DOWNLOAD_LOCK", _ACTIVE_DOWNLOAD_LOCK)
    active = resolve_root_symbol("_ACTIVE_DOWNLOADS", _ACTIVE_DOWNLOADS)
    with lock:
        return key in active
