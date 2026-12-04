"""Lightweight TTS (Linux). Prefers piper/espeak-ng/spd-say. Stdlib + subprocess."""
from __future__ import annotations

import shutil
import subprocess
import threading

_PROC_LOCK = threading.Lock()
_ACTIVE_PROCS: list[subprocess.Popen] = []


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


def _play_raw_pcm(pcm: bytes, timeout: float = 30.0) -> bool:
    """Play 22050 Hz 16-bit mono PCM via PipeWire, PulseAudio or ALSA."""
    if not pcm:
        return False
    for cmd in (
        ["pw-cat", "--playback", "--raw", "--rate", "22050", "--format", "s16", "--channels", "1", "-"],
        ["paplay", "--raw", "--rate=22050", "--format=s16le", "--channels=1"],
        ["aplay", "-r", "22050", "-f", "S16_LE", "-t", "raw", "-"],
    ):
        if shutil.which(cmd[0]):
            try:
                res = _run_tracked(cmd, input_bytes=pcm, timeout=timeout)
                if res.returncode == 0:
                    return True
            except Exception:
                continue
    return False


def speak(text: str, *, engine: str = "auto", voice: str = "",
          rate: int = 175, timeout: float = 30.0,
          duck: bool = False, duck_volume: int = 30) -> bool:
    """Speak text synchronously. Returns True if a backend accepted it."""
    text = (text or "").strip()
    if not text:
        return False
    from contextlib import nullcontext

    from .duck import duck_audio

    ctx = duck_audio(duck_volume) if duck else nullcontext()
    chain = available_engines() if engine == "auto" else [engine]
    with ctx:
        for eng in chain:
            try:
                if eng == "piper":
                    # piper needs a voice model; skip unless voice looks like a model path.
                    if not voice or not voice.endswith(".onnx"):
                        continue
                    # Binary mode: --output-raw emits raw 16-bit PCM bytes, not UTF-8 text.
                    p = _run_tracked(
                        ["piper", "--model", voice, "--output-raw"],
                        input_bytes=text.encode("utf-8"),
                        timeout=timeout,
                    )
                    if p.returncode != 0 or not p.stdout:
                        continue
                    if _play_raw_pcm(p.stdout, timeout=timeout):
                        return True
                    continue
                if eng in ("espeak-ng", "espeak"):
                    cmd = [eng, "-v", voice] if voice else [eng]
                    cmd += ["-s", str(int(rate or 175)), "--", text]
                    p = _run_tracked(cmd, timeout=timeout)
                    if p.returncode == 0:
                        return True
                    continue
                if eng == "spd-say":
                    cmd = ["spd-say"]
                    if voice:
                        cmd += ["-o", voice]
                    cmd += ["-r", str(int((rate or 175) - 100)), "--", text]
                    p = _run_tracked(cmd, timeout=timeout)
                    if p.returncode == 0:
                        return True
                    continue
            except Exception:
                continue
    return False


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
    if shutil.which("spd-say"):
        try:
            subprocess.run(["spd-say", "--cancel"], capture_output=True, timeout=3, check=False)
        except Exception:
            pass
