"""TTS voice discovery, parsing, diagnostics, and caching."""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from ._compat import resolve_root_symbol
from ._constants import (
    _MAX_CONFIG_BYTES,
    _MAX_DISCOVERY_OUTPUT,
    _VOICE_CACHE,
    _VOICE_CACHE_LOCK,
    _VOICE_CACHE_TTL,
    KNOWN_EDGE_VOICES,
    LOCAL_ENGINES,
    MISSING_EDGE_TTS_MESSAGE,
    PIPER_MISSING_MESSAGE,
)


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
    """Cheap probe for the optional edge_tts package."""
    try:
        find_spec = resolve_root_symbol(
            "importlib_find_spec", importlib_find_spec)
        if find_spec("edge_tts") is None:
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
    which = resolve_root_symbol("_which", _which)
    return bool(which("piper"))


def local_available_engines() -> list[str]:
    which = resolve_root_symbol("_which", _which)
    engines = resolve_root_symbol("LOCAL_ENGINES", LOCAL_ENGINES)
    return [name for name in engines if which(name)]


def engine_diagnostics() -> dict:
    local_avail = resolve_root_symbol(
        "local_available_engines", local_available_engines)
    piper_avail = resolve_root_symbol("piper_available", piper_available)
    edge_avail = resolve_root_symbol("edge_tts_available", edge_tts_available)
    local = local_avail()
    piper_ok = piper_avail()
    edge_ok = edge_avail()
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
    entry = resolve_root_symbol("_voice_entry", _voice_entry)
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
        out.append(entry(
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
    which = resolve_root_symbol("_which", _which)
    exe = which(name)
    if not exe:
        return []
    run_command = resolve_root_symbol("_run_command", _run_command)
    output = run_command([exe, "--voices"], timeout=timeout)
    parse = resolve_root_symbol("parse_espeak_voices", parse_espeak_voices)
    return parse(output, engine=name)


def parse_spd_say_voices(output: str) -> list[dict]:
    """Parse ``spd-say -L`` synthesis voice table."""
    out: list[dict] = []
    seen: set[str] = set()
    entry = resolve_root_symbol("_voice_entry", _voice_entry)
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
        out.append(entry(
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
    which = resolve_root_symbol("_which", _which)
    exe = which("spd-say")
    if not exe:
        return []
    run_command = resolve_root_symbol("_run_command", _run_command)
    output = run_command([exe, "-L"], timeout=timeout)
    parse = resolve_root_symbol("parse_spd_say_voices", parse_spd_say_voices)
    return parse(output)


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
    read_config = resolve_root_symbol("_read_piper_config", _read_piper_config)
    cfg = read_config(path)
    language = ""
    lang_obj = cfg.get("language")
    if isinstance(lang_obj, dict):
        language = str(lang_obj.get("code") or lang_obj.get("name") or "")
    elif isinstance(lang_obj, str):
        language = lang_obj
    if not language:
        lang_from_name = resolve_root_symbol(
            "_piper_language_from_name", _piper_language_from_name)
        language = lang_from_name(stem)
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
    entry = resolve_root_symbol("_voice_entry", _voice_entry)
    return entry(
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
    make_entry = resolve_root_symbol("_piper_entry", _piper_entry)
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
            out.append(make_entry(
                model, managed_dir_path=managed_dir_path))
    out.sort(key=lambda item: (
        item.get("language", ""), item.get("name", ""),
        item.get("path", "")))
    return out


def piper_voices(extra_dirs: list[str | Path] | None = None) -> list[dict]:
    """List local Piper ``.onnx`` voices in managed and custom directories."""
    voices_dir = resolve_root_symbol("piper_voices_dir", piper_voices_dir)
    custom_dirs = resolve_root_symbol(
        "_custom_piper_dirs", _custom_piper_dirs)
    scan = resolve_root_symbol("_scan_piper_dirs", _scan_piper_dirs)
    managed = voices_dir()
    dirs: list[Path] = [managed]
    for directory in list(extra_dirs or []) + custom_dirs():
        try:
            candidate = Path(directory).expanduser()
        except Exception:
            continue
        if candidate not in dirs:
            dirs.append(candidate)
    return scan(dirs, managed_dir_path=managed)


def known_edge_voices() -> list[dict]:
    entry = resolve_root_symbol("_voice_entry", _voice_entry)
    known = resolve_root_symbol("KNOWN_EDGE_VOICES", KNOWN_EDGE_VOICES)
    return [
        entry(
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
        for vid, name, language, gender in known
    ]


def edge_tts_voices() -> list[dict]:
    available = resolve_root_symbol(
        "edge_tts_available", edge_tts_available)
    if not available():
        return []
    known = resolve_root_symbol("known_edge_voices", known_edge_voices)
    return known()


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
        fn = resolve_root_symbol("espeak_voices", espeak_voices)
        return fn(engine, timeout=timeout)
    if engine == "spd-say":
        fn = resolve_root_symbol("spd_say_voices", spd_say_voices)
        return fn(timeout=timeout)
    if engine == "piper":
        fn = resolve_root_symbol("piper_voices", piper_voices)
        return fn(extra_dirs=extra_dirs)
    if engine in ("edge-tts", "edge_tts"):
        fn = resolve_root_symbol("edge_tts_voices", edge_tts_voices)
        return fn()
    return []


def _discovery_key(
    engine: str,
    timeout: float,
    extra_dirs: list[str | Path] | None,
) -> tuple:
    voices_dir = resolve_root_symbol("piper_voices_dir", piper_voices_dir)
    custom_dirs = resolve_root_symbol(
        "_custom_piper_dirs", _custom_piper_dirs)
    which = resolve_root_symbol("_which", _which)
    edge_available = resolve_root_symbol(
        "edge_tts_available", edge_tts_available)
    engines = resolve_root_symbol("LOCAL_ENGINES", LOCAL_ENGINES)
    dirs = []
    for directory in list(extra_dirs or []) + [voices_dir()] + \
            custom_dirs():
        try:
            dirs.append(str(Path(directory).expanduser().resolve()))
        except Exception:
            dirs.append(str(directory))
    signature = tuple(
        (which(name), edge_available()) for name in engines
    )
    return (engine, round(float(timeout), 3), tuple(dirs), signature)


def clear_voice_cache() -> None:
    cache = resolve_root_symbol("_VOICE_CACHE", _VOICE_CACHE)
    lock = resolve_root_symbol("_VOICE_CACHE_LOCK", _VOICE_CACHE_LOCK)
    with lock:
        cache.clear()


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
    which = resolve_root_symbol("_which", _which)
    edge_available = resolve_root_symbol(
        "edge_tts_available", edge_tts_available)
    discovery_key = resolve_root_symbol("_discovery_key", _discovery_key)
    cache = resolve_root_symbol("_VOICE_CACHE", _VOICE_CACHE)
    lock = resolve_root_symbol("_VOICE_CACHE_LOCK", _VOICE_CACHE_LOCK)
    key = discovery_key(raw_engine, timeout, extra_dirs)
    now = time.monotonic()
    cached = None
    if not refresh:
        with lock:
            hit = cache.get(key)
            if hit is not None and now - hit[0] <= _VOICE_CACHE_TTL:
                cached = copy.deepcopy(hit[1])
    if cached is None:
        if auto:
            engines: list[str] = []
            local_engines = resolve_root_symbol("LOCAL_ENGINES", LOCAL_ENGINES)
            for name in local_engines:
                if which(name):
                    engines.append(name)
            if edge_available():
                engines.append("edge-tts")
        else:
            engines = [raw_engine]
        voices: list[dict] = []
        engine_voices = resolve_root_symbol(
            "_engine_voices", _engine_voices)
        for name in engines:
            try:
                voices.extend(engine_voices(
                    name, timeout=timeout, extra_dirs=extra_dirs))
            except Exception:
                continue
        with lock:
            cache[key] = (now, copy.deepcopy(voices))
        cached = voices
    if language:
        matches = resolve_root_symbol("_language_matches", _language_matches)
        cached = [
            v for v in cached
            if matches(str(v.get("language") or ""), language)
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
    discover = resolve_root_symbol("discover_voices", discover_voices)
    return discover(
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
    diag_fn = resolve_root_symbol("engine_diagnostics", engine_diagnostics)
    which = resolve_root_symbol("_which", _which)
    local_engines = resolve_root_symbol("LOCAL_ENGINES", LOCAL_ENGINES)
    diag = diag_fn()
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
        elif raw_engine in local_engines and not which(raw_engine):
            error = (
                f"TTS engine '{raw_engine}' is not installed — install it or "
                "choose another engine."
            )
            errors[raw_engine] = error
        elif raw_engine not in local_engines + ("edge-tts", "edge_tts"):
            error = (
                f"Unknown TTS engine '{raw_engine}' — choose auto, espeak-ng, "
                "espeak, spd-say, piper, or edge-tts."
            )
            errors[raw_engine] = error
    try:
        discover = resolve_root_symbol("discover_voices", discover_voices)
        voices = discover(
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
        diag = resolve_root_symbol("engine_diagnostics", engine_diagnostics)
        return diag()
    except Exception as exc:
        return {
            "engines": [],
            "available_engines": [],
            "optional": {},
            "error": str(exc)[:300],
        }
