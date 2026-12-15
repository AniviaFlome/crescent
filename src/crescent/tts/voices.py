"""TTS voice discovery and Piper voice model management.

Everything here is standard-library only and fail-soft: voice discovery never
raises when an engine is missing or prints malformed output, and the Piper
manager validates downloads before atomically publishing them into the
managed XDG data directory.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

MISSING_EDGE_TTS_MESSAGE = (
    "edge-tts is not installed — enable the optional edge-tts extra "
    "(Crescent 'tts' extra or the Nix package variant withTts), then retry."
)
PIPER_MISSING_MESSAGE = (
    "Piper is not installed — install Piper to use Piper voice models, or "
    "choose eSpeak NG / spd-say."
)
DEFAULT_PIPER_BASE_URL = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main"
)
LOCAL_ENGINES = ("espeak-ng", "espeak", "spd-say", "piper")
_MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
_MAX_CONFIG_BYTES = 4 * 1024 * 1024
_MAX_DISCOVERY_OUTPUT = 2 * 1024 * 1024
_VOICE_CACHE_TTL = 60.0
_VOICE_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
_VOICE_CACHE_LOCK = threading.Lock()
_ACTIVE_DOWNLOAD_LOCK = threading.Lock()
_ACTIVE_DOWNLOADS: set[str] = set()
_PIPER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

# A small, stable set of online voices advertised by edge-tts.  Discovery is
# deliberately offline: the edge_tts package's list_voices() is async and
# performs a network request, so Crescent exposes this known list when the
# optional package is present and lets playback use any configured voice id.
KNOWN_EDGE_VOICES: tuple[tuple[str, str, str, str], ...] = (
    ("en-US-AriaNeural", "Aria", "en-US", "F"),
    ("en-US-GuyNeural", "Guy", "en-US", "M"),
    ("en-GB-SoniaNeural", "Sonia", "en-GB", "F"),
    ("en-GB-RyanNeural", "Ryan", "en-GB", "M"),
    ("ja-JP-NanamiNeural", "Nanami", "ja-JP", "F"),
    ("ja-JP-KeitaNeural", "Keita", "ja-JP", "M"),
    ("zh-CN-XiaoxiaoNeural", "Xiaoxiao", "zh-CN", "F"),
    ("zh-CN-YunxiNeural", "Yunxi", "zh-CN", "M"),
    ("ko-KR-SunHiNeural", "SunHi", "ko-KR", "F"),
    ("ko-KR-InJoonNeural", "InJoon", "ko-KR", "M"),
    ("es-ES-ElviraNeural", "Elvira", "es-ES", "F"),
    ("fr-FR-DeniseNeural", "Denise", "fr-FR", "F"),
    ("de-DE-KatjaNeural", "Katja", "de-DE", "F"),
    ("it-IT-ElsaNeural", "Elsa", "it-IT", "F"),
    ("pt-BR-FranciscaNeural", "Francisca", "pt-BR", "F"),
    ("ru-RU-SvetlanaNeural", "Svetlana", "ru-RU", "F"),
    ("tr-TR-EmelNeural", "Emel", "tr-TR", "F"),
)


class PiperVoiceError(RuntimeError):
    """Actionable Piper voice-manager failure."""


class PiperVoiceCancelled(PiperVoiceError):
    """A Piper model download/import was cancelled before completion."""


# Compatibility alias used by the worker cancellation path.
PiperCancelled = PiperVoiceCancelled


def _voice_entry(
    *,
    vid: str,
    name: str,
    engine: str,
    language: str = "",
    path: str = "",
    metadata: dict | None = None,
) -> dict:
    return {
        "id": str(vid),
        "name": str(name or vid),
        "engine": str(engine),
        "language": str(language or ""),
        "path": str(path or ""),
        "metadata": dict(metadata or {}),
    }


def _which(name: str) -> str | None:
    try:
        return shutil.which(name)
    except Exception:
        return None


def edge_tts_available(*, import_check: bool = False) -> bool:
    """Cheap probe for the optional edge_tts package (never imports by default)."""
    try:
        if importlib_find_spec("edge_tts") is None:
            return False
        if not import_check:
            return True
        import importlib

        mod = importlib.import_module("edge_tts")
        return callable(getattr(mod, "Communicate", None))
    except Exception:
        return False


def importlib_find_spec(name: str):
    import importlib.util

    return importlib.util.find_spec(name)


def piper_available() -> bool:
    return bool(_which("piper"))


def local_available_engines() -> list[str]:
    return [name for name in LOCAL_ENGINES if _which(name)]


def engine_diagnostics() -> dict:
    local = local_available_engines()
    piper_ok = piper_available()
    edge_ok = edge_tts_available()
    return {
        "engines": local,
        "available_engines": local + (["edge-tts"] if edge_ok else []),
        "optional": {
            "piper": {
                "available": piper_ok,
                "error": "" if piper_ok else PIPER_MISSING_MESSAGE,
            },
            "edge-tts": {
                "available": edge_ok,
                "error": "" if edge_ok else MISSING_EDGE_TTS_MESSAGE,
            },
        },
    }


# ---------------------------------------------------------------------------
# XDG paths
# ---------------------------------------------------------------------------

def piper_voices_dir() -> Path:
    """Managed Piper voice directory under XDG_DATA_HOME."""
    override = (os.environ.get("CRESCENT_PIPER_VOICES_DIR") or "").strip()
    if override:
        return Path(override).expanduser()
    base = (os.environ.get("XDG_DATA_HOME") or "").strip()
    if not base:
        base = str(Path.home() / ".local" / "share")
    return Path(base) / "crescent" / "tts" / "piper"


def piper_cache_dir() -> Path:
    """Crescent Piper cache directory under XDG_CACHE_HOME."""
    base = (os.environ.get("XDG_CACHE_HOME") or "").strip()
    if not base:
        base = str(Path.home() / ".cache")
    return Path(base) / "crescent" / "tts" / "piper"


# Common aliases for callers that use data/cache naming.
data_dir = piper_voices_dir
cache_dir = piper_cache_dir
managed_dir = piper_voices_dir


def _custom_piper_dirs() -> list[Path]:
    raw = (os.environ.get("CRESCENT_PIPER_VOICES_DIR") or "").strip()
    if not raw:
        return []
    out: list[Path] = []
    for part in raw.split(os.pathsep):
        part = part.strip()
        if part:
            out.append(Path(part).expanduser())
    return out


# ---------------------------------------------------------------------------
# Subprocess helpers / parsers
# ---------------------------------------------------------------------------

def _run_command(cmd: list[str], timeout: float = 2.0) -> str:
    """Run a discovery command fail-soft; return stdout text or empty string."""
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            timeout=max(0.05, float(timeout)),
            check=False,
        )
    except Exception:
        return ""
    if getattr(res, "returncode", 1) != 0:
        return ""
    raw = getattr(res, "stdout", b"") or b""
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="replace")
    else:
        text = str(raw)
    return text[:_MAX_DISCOVERY_OUTPUT]


def parse_espeak_voices(output: str, engine: str = "espeak-ng") -> list[dict]:
    """Parse ``espeak-ng --voices`` / ``espeak --voices`` table output."""
    out: list[dict] = []
    seen: set[str] = set()
    for raw_line in str(output or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith(("pty", "language")):
            continue
        parts = line.split(None, 5)
        if len(parts) < 4 or not parts[0].isdigit():
            continue
        language = parts[1].strip()
        age_gender = parts[2].strip()
        voice_name = parts[3].strip()
        if not language or not voice_name:
            continue
        file_col = parts[4].strip() if len(parts) > 4 else ""
        other = parts[5].strip() if len(parts) > 5 else ""
        vid = language
        if vid in seen:
            vid = voice_name
        if vid in seen:
            continue
        seen.add(vid)
        out.append(_voice_entry(
            vid=vid,
            name=voice_name,
            engine=engine,
            language=language,
            path="",
            metadata={
                "age_gender": age_gender,
                "voice_name": voice_name,
                "file": file_col,
                "other_languages": other,
                "source": engine,
            },
        ))
    return out


def espeak_voices(
    engine: str = "espeak-ng", *, timeout: float = 2.0
) -> list[dict]:
    name = "espeak" if str(engine).strip().lower() == "espeak" else "espeak-ng"
    exe = _which(name)
    if not exe:
        return []
    output = _run_command([exe, "--voices"], timeout=timeout)
    return parse_espeak_voices(output, engine=name)


def parse_spd_say_voices(output: str) -> list[dict]:
    """Parse ``spd-say -L`` (NAME LANGUAGE VARIANT) synthesis voice table."""
    out: list[dict] = []
    seen: set[str] = set()
    for raw_line in str(output or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith(("name ", "name\t")):
            continue
        if set(line) <= {"-", " ", "\t"}:
            continue
        parts = line.split(None, 2)
        if len(parts) < 2:
            continue
        voice_name = parts[0].strip()
        language = parts[1].strip()
        variant = parts[2].strip() if len(parts) > 2 else ""
        if not voice_name or voice_name.lower() == "name":
            continue
        vid = voice_name
        if vid in seen:
            vid = f"{voice_name}@{language}"
        if vid in seen:
            continue
        seen.add(vid)
        out.append(_voice_entry(
            vid=vid,
            name=voice_name,
            engine="spd-say",
            language=language,
            path="",
            metadata={
                "variant": variant,
                "voice_name": voice_name,
                "source": "spd-say",
            },
        ))
    return out


def spd_say_voices(*, timeout: float = 2.0) -> list[dict]:
    exe = _which("spd-say")
    if not exe:
        return []
    output = _run_command([exe, "-L"], timeout=timeout)
    return parse_spd_say_voices(output)


# ---------------------------------------------------------------------------
# Piper voice model listing / parsing
# ---------------------------------------------------------------------------

def _read_piper_config(path: Path) -> dict:
    cfg_path = Path(str(path) + ".json")
    try:
        if not cfg_path.is_file():
            return {}
        if cfg_path.stat().st_size > _MAX_CONFIG_BYTES:
            return {}
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _piper_language_from_name(stem: str) -> str:
    if "-" in stem:
        return stem.split("-", 1)[0]
    return ""


def _piper_entry(
    path: Path,
    *,
    managed_dir_path: Path | None = None,
) -> dict:
    path = Path(path)
    stem = path.name[:-5] if path.name.endswith(".onnx") else path.stem
    cfg = _read_piper_config(path)
    language = ""
    lang_obj = cfg.get("language")
    if isinstance(lang_obj, dict):
        language = str(lang_obj.get("code") or lang_obj.get("name") or "")
    elif isinstance(lang_obj, str):
        language = lang_obj
    if not language:
        language = _piper_language_from_name(stem)
    parts = stem.split("-")
    quality = parts[-1] if len(parts) >= 3 else ""
    voice_name = "-".join(parts[1:-1]) if len(parts) >= 3 else stem
    managed = False
    if managed_dir_path is not None:
        try:
            path.resolve().relative_to(Path(managed_dir_path).resolve())
            managed = True
        except Exception:
            managed = False
    try:
        size_bytes = path.stat().st_size
    except OSError:
        size_bytes = 0
    metadata: dict[str, Any] = {
        "voice_id": stem,
        "quality": quality,
        "voice": voice_name,
        "managed": managed,
        "source": "managed" if managed else "custom",
        "has_config": Path(str(path) + ".json").is_file(),
        "size_bytes": size_bytes,
        "config_path": str(path) + ".json",
    }
    if isinstance(cfg, dict) and cfg:
        for key in ("sample_rate", "num_speakers", "espeak"):
            if key in cfg:
                metadata[key] = cfg.get(key)
        if isinstance(cfg.get("audio"), dict):
            metadata["sample_rate"] = cfg["audio"].get(
                "sample_rate", metadata.get("sample_rate", ""))
        metadata["config_loaded"] = True
    return _voice_entry(
        vid=str(path),
        name=stem,
        engine="piper",
        language=language,
        path=str(path),
        metadata=metadata,
    )


def _scan_piper_dirs(
    dirs: list[Path], *, managed_dir_path: Path | None = None
) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for directory in dirs:
        try:
            root = Path(directory).expanduser()
            if not root.is_dir():
                continue
            candidates = sorted(root.rglob("*.onnx"))
        except Exception:
            continue
        for model in candidates:
            try:
                if model.name.startswith("."):
                    continue
                resolved = str(model.resolve())
            except Exception:
                resolved = str(model)
            if resolved in seen:
                continue
            seen.add(resolved)
            out.append(_piper_entry(
                model, managed_dir_path=managed_dir_path))
    out.sort(key=lambda item: (
        item.get("language", ""), item.get("name", ""),
        item.get("path", "")))
    return out


def piper_voices(extra_dirs: list[str | Path] | None = None) -> list[dict]:
    """List local Piper ``.onnx`` voices in managed and custom directories."""
    managed = piper_voices_dir()
    dirs: list[Path] = [managed]
    for directory in list(extra_dirs or []) + _custom_piper_dirs():
        try:
            candidate = Path(directory).expanduser()
        except Exception:
            continue
        if candidate not in dirs:
            dirs.append(candidate)
    return _scan_piper_dirs(dirs, managed_dir_path=managed)


def known_edge_voices() -> list[dict]:
    return [
        _voice_entry(
            vid=vid,
            name=f"{name} ({language})",
            engine="edge-tts",
            language=language,
            path="",
            metadata={
                "gender": gender,
                "voice_name": name,
                "source": "known",
                "online": True,
            },
        )
        for vid, name, language, gender in KNOWN_EDGE_VOICES
    ]


def edge_tts_voices() -> list[dict]:
    if not edge_tts_available():
        return []
    return known_edge_voices()


# ---------------------------------------------------------------------------
# Discovery / filtering / caching
# ---------------------------------------------------------------------------

def _engine_voices(
    engine: str,
    *,
    timeout: float,
    extra_dirs: list[str | Path] | None,
) -> list[dict]:
    if engine in ("espeak-ng", "espeak"):
        return espeak_voices(engine, timeout=timeout)
    if engine == "spd-say":
        return spd_say_voices(timeout=timeout)
    if engine == "piper":
        return piper_voices(extra_dirs=extra_dirs)
    if engine in ("edge-tts", "edge_tts"):
        return edge_tts_voices()
    return []


def _discovery_key(
    engine: str,
    timeout: float,
    extra_dirs: list[str | Path] | None,
) -> tuple:
    dirs = []
    for directory in list(extra_dirs or []) + [piper_voices_dir()] + \
            _custom_piper_dirs():
        try:
            dirs.append(str(Path(directory).expanduser().resolve()))
        except Exception:
            dirs.append(str(directory))
    signature = tuple(
        (_which(name), edge_tts_available()) for name in LOCAL_ENGINES
    )
    return (engine, round(float(timeout), 3), tuple(dirs), signature)


def clear_voice_cache() -> None:
    with _VOICE_CACHE_LOCK:
        _VOICE_CACHE.clear()


def _language_matches(voice_language: str, wanted: str) -> bool:
    if not wanted:
        return True
    have = str(voice_language or "").strip().lower().replace("_", "-")
    want = str(wanted).strip().lower().replace("_", "-")
    if not have or not want:
        return False
    return have == want or have.startswith(want + "-") or want.startswith(have + "-")


def discover_voices(
    engine: str = "",
    *,
    refresh: bool = False,
    timeout: float = 2.0,
    extra_dirs: list[str | Path] | None = None,
    language: str = "",
) -> list[dict]:
    """Discover voices for one engine or every available local/optional engine."""
    raw_engine = str(engine or "").strip().lower()
    auto = raw_engine in ("", "auto", "all")
    key = _discovery_key(raw_engine, timeout, extra_dirs)
    now = time.monotonic()
    cached = None
    if not refresh:
        with _VOICE_CACHE_LOCK:
            hit = _VOICE_CACHE.get(key)
            if hit is not None and now - hit[0] <= _VOICE_CACHE_TTL:
                cached = copy.deepcopy(hit[1])
    if cached is None:
        if auto:
            engines: list[str] = []
            for name in LOCAL_ENGINES:
                if _which(name):
                    engines.append(name)
            if edge_tts_available():
                engines.append("edge-tts")
        else:
            engines = [raw_engine]
        voices: list[dict] = []
        for name in engines:
            try:
                voices.extend(_engine_voices(
                    name, timeout=timeout, extra_dirs=extra_dirs))
            except Exception:
                continue
        with _VOICE_CACHE_LOCK:
            _VOICE_CACHE[key] = (now, copy.deepcopy(voices))
        cached = voices
    if language:
        cached = [
            v for v in cached
            if _language_matches(str(v.get("language") or ""), language)
        ]
    return copy.deepcopy(cached)


def voices_for_engine(
    engine: str,
    *,
    refresh: bool = False,
    timeout: float = 2.0,
    extra_dirs: list[str | Path] | None = None,
    language: str = "",
) -> list[dict]:
    return discover_voices(
        engine,
        refresh=refresh,
        timeout=timeout,
        extra_dirs=extra_dirs,
        language=language,
    )


# Aliases for callers that use listing terminology.
list_voices = discover_voices
voices_for = voices_for_engine


def voice_snapshot(
    engine: str = "",
    *,
    refresh: bool = False,
    timeout: float = 2.0,
    extra_dirs: list[str | Path] | None = None,
    language: str = "",
) -> dict:
    diag = engine_diagnostics()
    raw_engine = str(engine or "").strip().lower()
    errors: dict[str, str] = {}
    error = ""
    if raw_engine and raw_engine not in ("auto", "all"):
        if raw_engine in ("edge-tts", "edge_tts"):
            if not diag["optional"]["edge-tts"]["available"]:
                error = MISSING_EDGE_TTS_MESSAGE
                errors["edge-tts"] = error
        elif raw_engine == "piper":
            if not diag["optional"]["piper"]["available"]:
                error = PIPER_MISSING_MESSAGE
                errors["piper"] = error
        elif raw_engine in LOCAL_ENGINES and not _which(raw_engine):
            error = (
                f"TTS engine '{raw_engine}' is not installed — install it or "
                "choose another engine."
            )
            errors[raw_engine] = error
        elif raw_engine not in LOCAL_ENGINES + ("edge-tts", "edge_tts"):
            error = (
                f"Unknown TTS engine '{raw_engine}' — choose auto, espeak-ng, "
                "espeak, spd-say, piper, or edge-tts."
            )
            errors[raw_engine] = error
    try:
        voices = discover_voices(
            engine,
            refresh=refresh,
            timeout=timeout,
            extra_dirs=extra_dirs,
            language=language,
        )
    except Exception as exc:
        voices = []
        error = error or str(exc)[:300]
    return {
        "voices": voices,
        "engines": list(diag.get("engines") or []),
        "available_engines": list(diag.get("available_engines") or []),
        "optional": diag.get("optional") or {},
        "errors": errors,
        "error": error,
    }


def diagnostics() -> dict:
    try:
        return engine_diagnostics()
    except Exception as exc:
        return {
            "engines": [],
            "available_engines": [],
            "optional": {},
            "error": str(exc)[:300],
        }


# ---------------------------------------------------------------------------
# Piper voice URLs and manager
# ---------------------------------------------------------------------------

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
    if not _PIPER_ID_RE.fullmatch(raw):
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
    return normalize_piper_voice_id(name) if name else ""


def _piper_model_relpath(voice_id: str) -> str:
    vid = normalize_piper_voice_id(voice_id)
    parts = vid.split("-")
    if len(parts) < 3:
        return f"{vid}.onnx"
    lang_region = parts[0]
    language = lang_region.split("_", 1)[0] or lang_region
    quality = parts[-1]
    voice = "-".join(parts[1:-1])
    return f"{language}/{lang_region}/{voice}/{quality}/{vid}.onnx"


def piper_voice_urls(voice_id: str, base_url: str = "") -> tuple[str, str]:
    """Return (model_url, config_url) for a Piper voice id."""
    vid = normalize_piper_voice_id(voice_id)
    base = str(base_url or "").strip() or (
        os.environ.get("CRESCENT_PIPER_BASE_URL") or ""
    ).strip() or DEFAULT_PIPER_BASE_URL
    rel = _piper_model_relpath(vid)
    model_url = base.rstrip("/") + "/" + rel
    return model_url, model_url + ".json"


def piper_voice_url(
    voice_id: str, base_url: str = "", *, config: bool = False
) -> str:
    model_url, config_url = piper_voice_urls(voice_id, base_url)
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
    """Stream a URL into temp_path; return (bytes_written, sha256)."""
    _check_cancel(cancel)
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
                    _check_cancel(cancel)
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
        raise PiperVoiceError(
            f"Download failed: {_decode_error(exc)}. "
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
        raise PiperVoiceError(
            f"Downloaded Piper voice config is not valid JSON: "
            f"{_decode_error(exc)}"
        ) from exc
    if not isinstance(data, dict):
        raise PiperVoiceError(
            "Downloaded Piper voice config must be a JSON object")


def _claim_download(key: str) -> None:
    with _ACTIVE_DOWNLOAD_LOCK:
        if key in _ACTIVE_DOWNLOADS:
            raise PiperVoiceError(
                "A Piper voice operation is already in progress for this voice"
            )
        _ACTIVE_DOWNLOADS.add(key)


def _release_download(key: str) -> None:
    with _ACTIVE_DOWNLOAD_LOCK:
        _ACTIVE_DOWNLOADS.discard(key)


def _is_download_active(key: str) -> bool:
    with _ACTIVE_DOWNLOAD_LOCK:
        return key in _ACTIVE_DOWNLOADS


class PiperVoiceManager:
    """Download, import, list and remove Piper voices in an XDG data dir."""

    def __init__(
        self,
        data_dir_path: str | Path | None = None,
        cache_dir_path: str | Path | None = None,
        *,
        base_url: str = "",
        fetch: Callable | None = None,
        timeout: float = 30.0,
        max_bytes: int = _MAX_DOWNLOAD_BYTES,
    ):
        self._data_dir = Path(data_dir_path).expanduser() \
            if data_dir_path is not None else None
        self._cache_dir = Path(cache_dir_path).expanduser() \
            if cache_dir_path is not None else None
        self._base_url = str(base_url or "").strip()
        self.fetch = fetch
        self.timeout = float(timeout or 30.0)
        self.max_bytes = int(max_bytes or _MAX_DOWNLOAD_BYTES)

    @property
    def data_dir(self) -> Path:
        return self._data_dir if self._data_dir is not None else piper_voices_dir()

    @property
    def managed_dir(self) -> Path:
        return self.data_dir

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir if self._cache_dir is not None \
            else piper_cache_dir()

    @property
    def base_url(self) -> str:
        return self._base_url or (
            os.environ.get("CRESCENT_PIPER_BASE_URL") or ""
        ).strip() or DEFAULT_PIPER_BASE_URL

    def available(self) -> bool:
        return piper_available()

    def list_voices(
        self, extra_dirs: list[str | Path] | None = None
    ) -> list[dict]:
        dirs: list[Path] = [self.data_dir]
        for directory in list(extra_dirs or []) + _custom_piper_dirs():
            try:
                candidate = Path(directory).expanduser()
            except Exception:
                continue
            if candidate not in dirs:
                dirs.append(candidate)
        return _scan_piper_dirs(dirs, managed_dir_path=self.data_dir)

    # Common aliases.
    installed_voices = list_voices
    list_installed_voices = list_voices

    def snapshot(self) -> dict:
        return manager_snapshot(self)

    def _fetch_into(
        self,
        url: str,
        temp_path: Path,
        *,
        max_bytes: int,
        progress: Callable[[int, int | None], None] | None,
        cancel,
    ) -> None:
        if callable(self.fetch):
            _check_cancel(cancel)
            try:
                try:
                    result = self.fetch(
                        url, temp_path, progress=progress, cancel=cancel)
                except TypeError:
                    result = self.fetch(url, temp_path)
            except PiperVoiceCancelled:
                raise
            except PiperVoiceError:
                raise
            except Exception as exc:
                raise PiperVoiceError(
                    f"Download failed: {_decode_error(exc)}. "
                    "Check the voice source and retry."
                ) from exc
            _check_cancel(cancel)
            if isinstance(result, (bytes, bytearray)):
                existing = (
                    temp_path.stat().st_size if temp_path.exists() else 0)
                if existing == 0:
                    temp_path.write_bytes(bytes(result))
            if not temp_path.exists() or temp_path.stat().st_size == 0:
                raise PiperVoiceError("Voice download produced no data")
            if temp_path.stat().st_size > max_bytes:
                raise PiperVoiceError(
                    f"Download exceeded the {max_bytes} byte limit")
            return
        _download_bytes_from_url(
            url,
            temp_path,
            timeout=self.timeout,
            max_bytes=max_bytes,
            progress=progress,
            cancel=cancel,
        )

    def _run_fetch(
        self,
        url: str,
        temp_path: Path,
        *,
        start: float,
        end: float,
        base_message: str,
        max_bytes: int,
        progress,
        cancel,
    ) -> None:
        def on_chunk(written: int, total: int | None):
            if total and total > 0:
                fraction = min(1.0, written / total)
            else:
                fraction = 0.5 if written > 0 else 0.0
            if callable(progress):
                _report_progress(
                    progress, start + (end - start) * fraction, base_message)

        if callable(progress):
            _report_progress(progress, start, base_message)
        self._fetch_into(
            url, temp_path, max_bytes=max_bytes,
            progress=on_chunk, cancel=cancel)

    def download_voice(
        self,
        voice_id: str,
        *,
        url: str = "",
        source: str = "",
        config_url: str = "",
        base_url: str = "",
        expected_size: int | None = None,
        sha256: str = "",
        config_sha256: str = "",
        overwrite: bool = True,
        include_config: bool = True,
        progress=None,
        cancel=None,
    ) -> dict:
        raw_vid = str(voice_id or "").strip()
        raw_url = str(url or "").strip()
        raw_source = str(source or "").strip()
        if "://" in raw_vid:
            if not raw_url:
                raw_url = raw_vid
            raw_vid = voice_id_from_url(raw_vid)
        if raw_source:
            if raw_source.startswith(("http://", "https://")):
                if raw_source.endswith((".onnx", ".onnx.json")):
                    if not raw_url:
                        raw_url = raw_source
                elif not base_url:
                    base_url = raw_source
            elif not raw_url:
                local_source = raw_source
                if raw_source.startswith("file://"):
                    parsed_source = urllib.parse.urlparse(raw_source)
                    local_source = urllib.parse.unquote(parsed_source.path)
                return self.import_voice(
                    local_source, voice_id=raw_vid, overwrite=overwrite,
                    progress=progress, cancel=cancel)
        if not raw_vid and raw_url:
            raw_vid = voice_id_from_url(raw_url)
        vid = normalize_piper_voice_id(raw_vid)
        _check_cancel(cancel)

        if raw_url:
            if raw_url.endswith(".onnx.json"):
                model_url = raw_url[:-5]
                if not config_url and include_config:
                    config_url = raw_url
            else:
                model_url = raw_url
                if (not config_url and include_config
                        and raw_url.endswith(".onnx")):
                    config_url = raw_url + ".json"
        else:
            model_url, derived_config = piper_voice_urls(
                vid, base_url or self.base_url)
            if not config_url and include_config:
                config_url = derived_config

        model_dest = self.data_dir / f"{vid}.onnx"
        config_dest = self.data_dir / f"{vid}.onnx.json"
        if not overwrite and model_dest.exists():
            raise PiperVoiceError(
                f"Piper voice '{vid}' is already installed at {model_dest}")
        key = str(model_dest.resolve())
        _claim_download(key)
        temp_paths: list[Path] = []
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
            fd, temp_name = tempfile.mkstemp(
                dir=str(self.data_dir), prefix=f".{vid}.", suffix=".part")
            os.close(fd)
            model_tmp = Path(temp_name)
            temp_paths.append(model_tmp)
            _report_progress(progress, 0.02, f"Downloading {vid} model")
            self._run_fetch(
                model_url,
                model_tmp,
                start=0.02,
                end=0.80 if config_url else 0.94,
                base_message=f"Downloading {vid} model",
                max_bytes=self.max_bytes,
                progress=progress,
                cancel=cancel,
            )
            size = model_tmp.stat().st_size
            if size <= 0:
                raise PiperVoiceError("Downloaded Piper model is empty")
            if expected_size is not None and int(expected_size) > 0 \
                    and size != int(expected_size):
                raise PiperVoiceError(
                    f"Piper model size mismatch: expected "
                    f"{int(expected_size)} bytes, got {size} bytes"
                )
            if sha256:
                _report_progress(progress, 0.86, "Verifying model checksum")
                actual_sha = _hash_file(model_tmp)
                if actual_sha.lower() != str(sha256).strip().lower():
                    raise PiperVoiceError(
                        "Piper model checksum mismatch — the download may be "
                        "corrupted or the source changed."
                    )

            config_tmp: Path | None = None
            if config_url:
                _check_cancel(cancel)
                fd, temp_name = tempfile.mkstemp(
                    dir=str(self.data_dir), prefix=f".{vid}.cfg.",
                    suffix=".part")
                os.close(fd)
                config_tmp = Path(temp_name)
                temp_paths.append(config_tmp)
                _report_progress(progress, 0.88, f"Downloading {vid} config")
                self._run_fetch(
                    config_url,
                    config_tmp,
                    start=0.88,
                    end=0.97,
                    base_message=f"Downloading {vid} config",
                    max_bytes=_MAX_CONFIG_BYTES,
                    progress=progress,
                    cancel=cancel,
                )
                if config_tmp.stat().st_size <= 0:
                    raise PiperVoiceError(
                        "Downloaded Piper voice config is empty")
                if config_sha256:
                    actual_cfg_sha = _hash_file(config_tmp)
                    if actual_cfg_sha.lower() != \
                            str(config_sha256).strip().lower():
                        raise PiperVoiceError(
                            "Piper voice config checksum mismatch")
                _validate_json_config(config_tmp)

            _check_cancel(cancel)
            _report_progress(progress, 0.98, f"Installing {vid}")
            try:
                os.chmod(model_tmp, 0o644)
            except OSError:
                pass
            if config_tmp is not None:
                try:
                    os.chmod(config_tmp, 0o644)
                except OSError:
                    pass
                os.replace(config_tmp, config_dest)
                try:
                    temp_paths.remove(config_tmp)
                except ValueError:
                    pass
            os.replace(model_tmp, model_dest)
            try:
                temp_paths.remove(model_tmp)
            except ValueError:
                pass
            _report_progress(progress, 1.0, f"Downloaded Piper voice {vid}")
            entry = _piper_entry(model_dest, managed_dir_path=self.data_dir)
            entry["metadata"].update({
                "downloaded": True,
                "url": model_url,
                "config_url": config_url,
                "size_bytes": size,
            })
            return entry
        except PiperVoiceCancelled:
            raise
        except PiperVoiceError:
            raise
        except Exception as exc:
            raise PiperVoiceError(
                f"Failed to install Piper voice '{vid}': {_decode_error(exc)}"
            ) from exc
        finally:
            for temp in temp_paths:
                try:
                    temp.unlink(missing_ok=True)
                except Exception:
                    pass
            _release_download(key)

    def import_voice(
        self,
        source_path: str | Path,
        *,
        voice_id: str = "",
        overwrite: bool = True,
        progress=None,
        cancel=None,
    ) -> dict:
        raw_text = str(source_path or "").strip()
        if not raw_text:
            raise PiperVoiceError("Piper model file path is required")
        raw_source = Path(raw_text).expanduser()
        if str(raw_source).endswith(".onnx.json"):
            raw_source = Path(str(raw_source)[:-5])
        if not raw_source.is_file():
            raise PiperVoiceError(
                f"Piper model file not found: {raw_source}")
        if raw_source.suffix.lower() != ".onnx":
            raise PiperVoiceError(
                "Pick a Piper .onnx model file (with an optional matching "
                ".onnx.json config beside it)")
        vid = normalize_piper_voice_id(
            voice_id or raw_source.name[:-5])
        dest = self.data_dir / f"{vid}.onnx"
        config_dest = self.data_dir / f"{vid}.onnx.json"
        if not overwrite and dest.exists():
            raise PiperVoiceError(
                f"Piper voice '{vid}' is already installed at {dest}")
        try:
            if raw_source.resolve() == dest.resolve() and dest.exists():
                return _piper_entry(dest, managed_dir_path=self.data_dir)
        except Exception:
            pass
        key = str(dest.resolve())
        _claim_download(key)
        temp_paths: list[Path] = []
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            config_source = Path(str(raw_source) + ".json")
            if config_source.is_file():
                _validate_json_config(config_source)
            _report_progress(progress, 0.05, f"Importing {vid}")
            fd, temp_name = tempfile.mkstemp(
                dir=str(self.data_dir), prefix=f".{vid}.", suffix=".part")
            os.close(fd)
            model_tmp = Path(temp_name)
            temp_paths.append(model_tmp)
            total = raw_source.stat().st_size
            copied = 0
            with raw_source.open("rb") as src, model_tmp.open("wb") as dst:
                while True:
                    _check_cancel(cancel)
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
                    copied += len(chunk)
                    if callable(progress) and total > 0:
                        _report_progress(
                            progress,
                            0.05 + 0.85 * (copied / total),
                            f"Importing {vid}",
                        )
            if copied <= 0:
                raise PiperVoiceError("Piper model file is empty")
            config_tmp: Path | None = None
            if config_source.is_file():
                fd, temp_name = tempfile.mkstemp(
                    dir=str(self.data_dir), prefix=f".{vid}.cfg.",
                    suffix=".part")
                os.close(fd)
                config_tmp = Path(temp_name)
                temp_paths.append(config_tmp)
                shutil.copyfile(config_source, config_tmp)
            _check_cancel(cancel)
            if config_tmp is not None:
                os.chmod(config_tmp, 0o644)
                os.replace(config_tmp, config_dest)
                try:
                    temp_paths.remove(config_tmp)
                except ValueError:
                    pass
            os.chmod(model_tmp, 0o644)
            os.replace(model_tmp, dest)
            try:
                temp_paths.remove(model_tmp)
            except ValueError:
                pass
            _report_progress(progress, 1.0, f"Imported Piper voice {vid}")
            entry = _piper_entry(dest, managed_dir_path=self.data_dir)
            entry["metadata"].update({
                "imported": True,
                "source_path": str(raw_source),
                "size_bytes": copied,
            })
            return entry
        except (PiperVoiceError, PiperVoiceCancelled):
            raise
        except Exception as exc:
            raise PiperVoiceError(
                f"Failed to import Piper voice '{vid}': {_decode_error(exc)}"
            ) from exc
        finally:
            for temp in temp_paths:
                try:
                    temp.unlink(missing_ok=True)
                except Exception:
                    pass
            _release_download(key)

    def remove_voice(self, voice_id: Any) -> dict:
        raw = str(voice_id or "").strip()
        if not raw:
            raise PiperVoiceError("Piper voice id or path is required")
        if isinstance(voice_id, dict):
            raw = str(voice_id.get("path") or voice_id.get("id") or "").strip()
        if "/" in raw or "\\" in raw or raw.endswith(".onnx"):
            try:
                candidate = Path(raw).expanduser()
            except Exception as exc:
                raise PiperVoiceError(
                    f"Invalid Piper voice path {raw!r}") from exc
            if candidate.suffix == ".json":
                candidate = Path(str(candidate)[:-5])
            if candidate.suffix != ".onnx":
                raise PiperVoiceError(
                    f"Not a Piper model file: {raw}")
            try:
                candidate.resolve().relative_to(self.data_dir.resolve())
            except Exception as exc:
                raise PiperVoiceError(
                    "Only Piper voices in the managed voice folder can be "
                    f"removed ({self.data_dir})"
                ) from exc
            vid = candidate.name[:-5]
            dest = candidate
        else:
            vid = normalize_piper_voice_id(raw)
            dest = self.data_dir / f"{vid}.onnx"
        if not dest.is_file():
            raise PiperVoiceError(
                f"Piper voice '{vid}' is not installed in {self.data_dir}")
        key = str(dest.resolve())
        if _is_download_active(key):
            raise PiperVoiceError(
                f"Piper voice '{vid}' is currently being downloaded")
        config = Path(str(dest) + ".json")
        removed: list[str] = []
        try:
            dest.unlink()
            removed.append(str(dest))
            if config.exists():
                config.unlink()
                removed.append(str(config))
        except OSError as exc:
            raise PiperVoiceError(
                f"Failed to remove Piper voice '{vid}': {_decode_error(exc)}"
            ) from exc
        return {
            "id": vid,
            "name": vid,
            "engine": "piper",
            "language": _piper_language_from_name(vid),
            "path": str(dest),
            "metadata": {"removed": removed},
            "removed": removed,
        }

    # Short aliases for callers that use install/delete terminology.
    download = download_voice
    install = download_voice
    install_voice = download_voice
    import_model = import_voice
    remove = remove_voice
    delete = remove_voice
    delete_voice = remove_voice


def manager_snapshot(manager: PiperVoiceManager | None = None) -> dict:
    mgr = manager if manager is not None else PiperVoiceManager()
    available = piper_available()
    error = "" if available else PIPER_MISSING_MESSAGE
    status = "ready" if available else "missing"
    try:
        voices = mgr.list_voices()
    except Exception as exc:
        return {
            "available": available,
            "installed": available,
            "status": "error",
            "error": str(exc)[:300] or "Could not list Piper voices",
            "voices": [],
            "installed_voices": [],
            "managed_dir": str(mgr.data_dir),
            "cache_dir": str(mgr.cache_dir),
            "base_url": mgr.base_url,
        }
    return {
        "available": available,
        "installed": available,
        "status": status,
        "error": error,
        "voices": voices,
        "installed_voices": voices,
        "managed_dir": str(mgr.data_dir),
        "cache_dir": str(mgr.cache_dir),
        "base_url": mgr.base_url,
    }


def piper_manager_snapshot(
    manager: PiperVoiceManager | None = None, **kwargs
) -> dict:
    try:
        if manager is None and kwargs:
            manager = PiperVoiceManager(**kwargs)
        return manager_snapshot(manager)
    except Exception as exc:
        return {
            "available": False,
            "installed": False,
            "status": "error",
            "error": str(exc)[:300] or "Piper voice manager failed",
            "voices": [],
            "installed_voices": [],
            "managed_dir": str(piper_voices_dir()),
            "cache_dir": str(piper_cache_dir()),
            "base_url": DEFAULT_PIPER_BASE_URL,
        }


def download_piper_voice(
    voice_id: str,
    *,
    url: str = "",
    source: str = "",
    base_url: str = "",
    expected_size: int | None = None,
    sha256: str = "",
    overwrite: bool = True,
    progress=None,
    cancel=None,
    manager: PiperVoiceManager | None = None,
    **kwargs,
) -> dict:
    mgr = manager if manager is not None else PiperVoiceManager(**kwargs)
    return mgr.download_voice(
        voice_id,
        url=url,
        source=source,
        base_url=base_url,
        expected_size=expected_size,
        sha256=sha256,
        overwrite=overwrite,
        progress=progress,
        cancel=cancel,
    )


def import_piper_voice(
    source_path: str | Path,
    *,
    voice_id: str = "",
    overwrite: bool = True,
    progress=None,
    cancel=None,
    manager: PiperVoiceManager | None = None,
    **kwargs,
) -> dict:
    mgr = manager if manager is not None else PiperVoiceManager(**kwargs)
    return mgr.import_voice(
        source_path,
        voice_id=voice_id,
        overwrite=overwrite,
        progress=progress,
        cancel=cancel,
    )


def remove_piper_voice(
    voice_id: Any,
    *,
    manager: PiperVoiceManager | None = None,
    **kwargs,
) -> dict:
    mgr = manager if manager is not None else PiperVoiceManager(**kwargs)
    return mgr.remove_voice(voice_id)


def list_piper_voices(
    extra_dirs: list[str | Path] | None = None,
    *,
    manager: PiperVoiceManager | None = None,
    **kwargs,
) -> list[dict]:
    mgr = manager if manager is not None else PiperVoiceManager(**kwargs)
    return mgr.list_voices(extra_dirs=extra_dirs)


# Aliases used by tests and external callers.
install_piper_voice = download_piper_voice
delete_piper_voice = remove_piper_voice
list_installed_piper_voices = list_piper_voices
PIPER_MISSING_DEPENDENCY_MESSAGE = PIPER_MISSING_MESSAGE
EDGE_TTS_MISSING_DEPENDENCY_MESSAGE = MISSING_EDGE_TTS_MESSAGE
