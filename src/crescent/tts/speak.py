"""Lightweight TTS. Prefers piper/espeak-ng/spd-say, optional edge-tts.

Stdlib + subprocess. ``speak()`` keeps its historical boolean contract while
``speak_with_result()`` exposes an actionable error detail to callers/UI.
"""
from __future__ import annotations

import asyncio
import importlib
import inspect
import shutil
import subprocess
import tempfile
import threading
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from .voices import MISSING_EDGE_TTS_MESSAGE, PIPER_MISSING_MESSAGE
from .voices import edge_tts_available as _voices_edge_tts_available

_PROC_LOCK = threading.Lock()
_ACTIVE_PROCS: list[subprocess.Popen] = []
_PLAYBACK_TLS = threading.local()
_SPD_USED = False
DEFAULT_EDGE_VOICE = "en-US-AriaNeural"


class SpeakError(RuntimeError):
    """Actionable speech synthesis/playback failure."""


@dataclass
class SpeakResult:
    ok: bool
    engine: str = ""
    error: str = ""
    text: str = ""

    def __bool__(self) -> bool:
        return bool(self.ok)

    def as_dict(self) -> dict:
        return {
            "ok": bool(self.ok),
            "engine": self.engine,
            "error": self.error,
        }


def edge_tts_available(*, import_check: bool = False) -> bool:
    return _voices_edge_tts_available(import_check=import_check)


def _set_playback_error(message: str) -> None:
    _PLAYBACK_TLS.error = str(message or "")


def _get_playback_error() -> str:
    return str(getattr(_PLAYBACK_TLS, "error", "") or "")


def _decode(data) -> str:
    if isinstance(data, bytes):
        text = data.decode("utf-8", errors="replace")
    else:
        text = str(data or "")
    return " ".join(text.split())[:300]


def _track(proc: subprocess.Popen) -> None:
    with _PROC_LOCK:
        _ACTIVE_PROCS.append(proc)


def _untrack(proc: subprocess.Popen) -> None:
    with _PROC_LOCK:
        try:
            _ACTIVE_PROCS.remove(proc)
        except ValueError:
            pass


def _run_tracked(cmd: list[str], *, input_bytes: bytes | None = None,
                 timeout: float = 30.0) -> subprocess.CompletedProcess:
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE if input_bytes is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    _track(proc)
    try:
        out, err = proc.communicate(input=input_bytes, timeout=timeout)
        return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise
    finally:
        _untrack(proc)


def available_engines() -> list[str]:
    out = []
    for name in ("piper", "espeak-ng", "espeak", "spd-say"):
        if shutil.which(name):
            out.append(name)
    return out


def available() -> bool:
    return bool(available_engines())


def _failure_detail(res) -> str:
    detail = _decode(getattr(res, "stderr", b""))
    if detail:
        return detail
    out = _decode(getattr(res, "stdout", b""))
    return out


def _play_raw_pcm(pcm: bytes, timeout: float = 30.0) -> bool:
    """Play 22050 Hz 16-bit mono PCM via PipeWire, PulseAudio or ALSA."""
    _set_playback_error("")
    if not pcm:
        _set_playback_error("No audio data was produced")
        return False
    errors: list[str] = []
    found_player = False
    for cmd in (
        ["pw-cat", "--playback", "--raw", "--rate", "22050", "--format", "s16", "--channels", "1", "-"],
        ["paplay", "--raw", "--rate=22050", "--format=s16le", "--channels=1"],
        ["aplay", "-r", "22050", "-f", "S16_LE", "-t", "raw", "-"],
    ):
        if shutil.which(cmd[0]):
            found_player = True
            try:
                res = _run_tracked(cmd, input_bytes=pcm, timeout=timeout)
                if res.returncode == 0:
                    return True
                detail = _failure_detail(res)
                errors.append(
                    f"{cmd[0]} exited with status {res.returncode}"
                    + (f" ({detail})" if detail else "")
                )
            except subprocess.TimeoutExpired:
                errors.append(f"{cmd[0]} timed out")
                continue
            except Exception as exc:
                errors.append(f"{cmd[0]}: {exc}")
                continue
    if not found_player:
        message = (
            "No audio player available — install pw-cat for PipeWire, paplay for "
            "PulseAudio/PipeWire-Pulse, or aplay for ALSA"
        )
    elif errors:
        message = "; ".join(errors[:3])
    else:
        message = "Audio playback failed"
    _set_playback_error(message)
    return False


def _play_audio_file(path: str | Path, timeout: float = 30.0) -> bool:
    """Play an encoded audio file with the first available player."""
    _set_playback_error("")
    target = str(path)
    if not target:
        _set_playback_error("No audio file was produced")
        return False
    candidates = (
        ["pw-play", target],
        ["paplay", target],
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "error", target],
        ["mpv", "--no-video", "--really-quiet", target],
        ["mpg123", "-q", target],
        ["aplay", "-q", target],
    )
    errors: list[str] = []
    found_player = False
    for cmd in candidates:
        if shutil.which(cmd[0]):
            found_player = True
            try:
                res = _run_tracked(cmd, timeout=timeout)
                if res.returncode == 0:
                    return True
                detail = _failure_detail(res)
                errors.append(
                    f"{cmd[0]} exited with status {res.returncode}"
                    + (f" ({detail})" if detail else "")
                )
            except subprocess.TimeoutExpired:
                errors.append(f"{cmd[0]} timed out")
                continue
            except Exception as exc:
                errors.append(f"{cmd[0]}: {exc}")
                continue
    if not found_player:
        message = (
            "No audio player available — install pw-play, paplay, ffplay, "
            "mpg123, or aplay"
        )
    elif errors:
        message = "; ".join(errors[:3])
    else:
        message = "Audio playback failed"
    _set_playback_error(message)
    return False


def _cancelled(cancel) -> bool:
    try:
        return bool(cancel is not None and cancel.is_set())
    except Exception:
        return False


def _speak_piper(
    text: str, voice: str, timeout: float, result: SpeakResult, cancel
) -> bool:
    if not voice or not str(voice).endswith(".onnx"):
        result.error = (
            "Piper requires a .onnx voice model. Choose a local voice or "
            "download one in Settings → General → Piper voice models."
        )
        return False
    try:
        # Binary mode: --output-raw emits raw 16-bit PCM bytes, not UTF-8 text.
        p = _run_tracked(
            ["piper", "--model", voice, "--output-raw"],
            input_bytes=text.encode("utf-8"),
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        result.error = "Piper is not installed or its model file is missing"
        if str(exc):
            result.error += f" ({exc})"
        return False
    except subprocess.TimeoutExpired:
        result.error = "Piper timed out while generating speech"
        return False
    if _cancelled(cancel):
        result.error = "Speech cancelled"
        return False
    if p.returncode != 0 or not p.stdout:
        detail = _failure_detail(p)
        if detail:
            result.error = f"Piper failed: {detail}"
        elif p.returncode != 0:
            result.error = f"Piper exited with status {p.returncode}"
        else:
            result.error = "Piper produced no audio"
        return False
    if _play_raw_pcm(p.stdout, timeout=timeout):
        return True
    detail = _get_playback_error() or "Audio playback failed"
    result.error = f"Piper playback failed: {detail}"
    return False


def _speak_espeak(
    text: str, engine: str, voice: str, rate: int, timeout: float,
    result: SpeakResult, cancel,
) -> bool:
    cmd = [engine, "-v", voice] if voice else [engine]
    cmd += ["-s", str(int(rate or 175)), "--", text]
    try:
        p = _run_tracked(cmd, timeout=timeout)
    except FileNotFoundError:
        result.error = f"TTS engine '{engine}' is not installed"
        return False
    except subprocess.TimeoutExpired:
        result.error = f"{engine} timed out while speaking"
        return False
    if _cancelled(cancel):
        result.error = "Speech cancelled"
        return False
    if p.returncode == 0:
        return True
    detail = _failure_detail(p)
    result.error = (
        f"{engine} failed: {detail}" if detail
        else f"{engine} exited with status {p.returncode}"
    )
    return False


def _speak_spd_say(
    text: str, voice: str, rate: int, timeout: float,
    result: SpeakResult, cancel,
) -> bool:
    global _SPD_USED
    _SPD_USED = True
    cmd = ["spd-say"]
    if voice:
        cmd += ["-y", voice]
    cmd += ["-r", str(int((rate or 175) - 100)), "--", text]
    try:
        p = _run_tracked(cmd, timeout=timeout)
    except FileNotFoundError:
        result.error = "TTS engine 'spd-say' is not installed"
        return False
    except subprocess.TimeoutExpired:
        result.error = "spd-say timed out while speaking"
        return False
    if _cancelled(cancel):
        result.error = "Speech cancelled"
        return False
    if p.returncode == 0:
        return True
    detail = _failure_detail(p)
    result.error = (
        f"spd-say failed: {detail}" if detail
        else f"spd-say exited with status {p.returncode}"
    )
    return False


def edge_rate_string(rate: int) -> str:
    """Map eSpeak-style wpm to edge-tts percentage."""
    try:
        numeric = int(rate or 175)
    except (TypeError, ValueError):
        numeric = 175
    percent = round((numeric - 175) * 100 / 175)
    percent = max(-50, min(100, percent))
    return f"{percent:+d}%"


def _run_async_factory(factory, timeout: float):
    try:
        asyncio.get_running_loop()
        loop_running = True
    except RuntimeError:
        loop_running = False
    if not loop_running:
        return asyncio.run(factory())
    box: dict = {}

    def runner():
        try:
            box["value"] = asyncio.run(factory())
        except BaseException as exc:  # propagate to calling thread
            box["error"] = exc

    thread = threading.Thread(
        target=runner, name="crescent-edge-tts-async", daemon=True)
    thread.start()
    thread.join(timeout=max(1.0, float(timeout)) + 1.0)
    if thread.is_alive():
        raise TimeoutError("edge-tts timed out")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _synthesize_edge_tts(
    text: str, voice: str, rate: int, timeout: float, path: Path
) -> None:
    try:
        module = importlib.import_module("edge_tts")
    except Exception as exc:
        detail = f" ({type(exc).__name__}: {exc})" if str(exc) else ""
        raise SpeakError(MISSING_EDGE_TTS_MESSAGE + detail) from exc
    communicate_cls = getattr(module, "Communicate", None)
    if not callable(communicate_cls):
        raise SpeakError(
            "edge-tts is installed but its Communicate API is missing — "
            "update the optional edge-tts extra."
        )
    chosen_voice = str(voice or "").strip() or DEFAULT_EDGE_VOICE
    rate_value = edge_rate_string(rate)

    async def save_audio():
        communicator = communicate_cls(
            text, voice=chosen_voice, rate=rate_value)
        saver = getattr(communicator, "save", None)
        if callable(saver):
            outcome = saver(str(path))
            if inspect.isawaitable(outcome):
                await outcome
            return
        streamer = getattr(communicator, "stream", None)
        if not callable(streamer):
            raise SpeakError(
                "edge-tts Communicate exposes neither save() nor stream()")
        chunks: list[bytes] = []
        async for chunk in streamer():
            if isinstance(chunk, dict) and chunk.get("type") == "audio":
                data = chunk.get("data")
                if isinstance(data, (bytes, bytearray)):
                    chunks.append(bytes(data))
        path.write_bytes(b"".join(chunks))

    async def guarded():
        await asyncio.wait_for(save_audio(), timeout=max(1.0, float(timeout)))

    _run_async_factory(guarded, timeout=timeout)


def _speak_edge(
    text: str, voice: str, rate: int, timeout: float,
    result: SpeakResult, cancel,
) -> bool:
    if _cancelled(cancel):
        result.error = "Speech cancelled"
        return False
    temp_dir = Path(tempfile.mkdtemp(prefix="crescent-edge-tts-"))
    audio_path = temp_dir / "speech.mp3"
    try:
        _synthesize_edge_tts(text, voice, rate, timeout, audio_path)
        if _cancelled(cancel):
            result.error = "Speech cancelled"
            return False
        try:
            size = audio_path.stat().st_size
        except OSError:
            size = 0
        if size <= 0:
            result.error = "edge-tts produced no audio"
            return False
        if _play_audio_file(audio_path, timeout=timeout):
            return True
        detail = _get_playback_error() or "Audio playback failed"
        result.error = f"edge-tts playback failed: {detail}"
        return False
    except SpeakError as exc:
        result.error = str(exc)
        return False
    except TimeoutError:
        result.error = "edge-tts timed out — check your network connection"
        return False
    except Exception as exc:
        detail = str(exc).strip() or type(exc).__name__
        result.error = (
            f"edge-tts failed: {detail}. Check your network connection and "
            "retry."
        )
        return False
    finally:
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass


def speak_with_result(
    text: str,
    *,
    engine: str = "auto",
    voice: str = "",
    rate: int = 175,
    timeout: float = 30.0,
    duck: bool = False,
    duck_volume: int = 30,
    cancel=None,
) -> SpeakResult:
    """Speak text synchronously and return ok/engine/error detail."""
    cleaned = (text or "").strip()
    result = SpeakResult(ok=False, engine="", error="", text=cleaned)
    if not cleaned:
        result.error = "Nothing to speak"
        return result
    if _cancelled(cancel):
        result.error = "Speech cancelled"
        return result

    from .duck import duck_audio

    requested = str(engine or "auto").strip().lower()
    chain = available_engines() if requested == "auto" else [requested]
    voice = str(voice or "").strip()
    try:
        numeric_rate = int(rate or 175)
    except (TypeError, ValueError):
        numeric_rate = 175

    if not chain:
        result.error = (
            "No TTS engine available — install espeak-ng, speech-dispatcher "
            "spd-say, or Piper, or enable the optional edge-tts engine."
        )
        return result

    errors: list[str] = []
    ctx = duck_audio(duck_volume) if duck else nullcontext()
    with ctx:
        for eng in chain:
            if _cancelled(cancel):
                result.error = "Speech cancelled"
                return result
            result.engine = eng
            if eng not in ("piper", "espeak-ng", "espeak", "spd-say",
                           "edge-tts", "edge_tts"):
                errors.append(
                    f"Unknown TTS engine '{eng}' — choose auto, espeak-ng, "
                    "espeak, spd-say, piper, or edge-tts."
                )
                result.error = errors[-1]
                if requested != "auto":
                    return result
                continue
            if eng == "piper":
                if not shutil.which("piper"):
                    errors.append(PIPER_MISSING_MESSAGE)
                    result.error = PIPER_MISSING_MESSAGE
                    if requested != "auto":
                        return result
                    continue
            elif eng in ("espeak-ng", "espeak", "spd-say") \
                    and not shutil.which(eng):
                msg = (
                    f"TTS engine '{eng}' is not installed — install it or "
                    "choose another TTS engine."
                )
                errors.append(msg)
                result.error = msg
                if requested != "auto":
                    return result
                continue

            engine_result = SpeakResult(ok=False, engine=eng, text=cleaned)
            try:
                if eng == "piper":
                    ok = _speak_piper(
                        cleaned, voice, timeout, engine_result, cancel)
                elif eng in ("espeak-ng", "espeak"):
                    ok = _speak_espeak(
                        cleaned, eng, voice, numeric_rate, timeout,
                        engine_result, cancel)
                elif eng == "spd-say":
                    ok = _speak_spd_say(
                        cleaned, voice, numeric_rate, timeout,
                        engine_result, cancel)
                else:
                    ok = _speak_edge(
                        cleaned, voice, numeric_rate, timeout,
                        engine_result, cancel)
            except Exception as exc:
                ok = False
                engine_result.error = (
                    f"{eng} failed: {str(exc).strip() or type(exc).__name__}")
            if ok and not _cancelled(cancel):
                result.ok = True
                result.engine = eng
                result.error = ""
                return result
            if ok and _cancelled(cancel):
                engine_result.error = "Speech cancelled"
            if not engine_result.error:
                engine_result.error = f"{eng} failed"
            errors.append(engine_result.error)
            result.error = engine_result.error
            if requested != "auto":
                return result
    if errors:
        result.error = "; ".join(errors)
    elif not result.error:
        result.error = "Speech failed"
    result.ok = False
    return result


def speak(text: str, *, engine: str = "auto", voice: str = "",
          rate: int = 175, timeout: float = 30.0,
          duck: bool = False, duck_volume: int = 30) -> bool:
    """Speak text synchronously. Returns True if a backend accepted it."""
    return speak_with_result(
        text,
        engine=engine,
        voice=voice,
        rate=rate,
        timeout=timeout,
        duck=duck,
        duck_volume=duck_volume,
    ).ok


def stop() -> None:
    """Stop any TTS subprocess launched by Crescent."""
    with _PROC_LOCK:
        procs = list(_ACTIVE_PROCS)
        _ACTIVE_PROCS.clear()
    for proc in procs:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        from .duck import restore_ducked
        restore_ducked()
    except Exception:
        pass
    if _SPD_USED and shutil.which("spd-say"):
        try:
            subprocess.run(
                ["spd-say", "--cancel"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False)
        except Exception:
            pass
