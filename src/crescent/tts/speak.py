"""Lightweight TTS (Linux). Prefers piper/espeak-ng/spd-say. Stdlib + subprocess."""
from __future__ import annotations

import shutil
import subprocess


def available_engines() -> list[str]:
    out = []
    for name in ("piper", "espeak-ng", "espeak", "spd-say"):
        if shutil.which(name):
            out.append(name)
    return out


def available() -> bool:
    return bool(available_engines())


def speak(text: str, *, engine: str = "auto", voice: str = "",
          rate: int = 175, timeout: float = 30.0) -> bool:
    """Speak text synchronously. Returns True if a backend accepted it."""
    text = (text or "").strip()
    if not text:
        return False
    chain = available_engines() if engine == "auto" else [engine]
    for eng in chain:
        try:
            if eng == "piper":
                # piper needs a voice model; skip unless voice looks like a model path.
                if not voice or not voice.endswith(".onnx"):
                    continue
                p = subprocess.run(["piper", "--model", voice, "--output-raw"],
                                   input=text, text=True, capture_output=True, timeout=timeout,
                                   check=False)
                if p.returncode != 0:
                    continue
                # Pipe raw audio to aplay if present.
                if shutil.which("aplay"):
                    subprocess.run(["aplay", "-r", "22050", "-f", "S16_LE", "-t", "raw", "-"],
                                   input=p.stdout, capture_output=True, timeout=timeout,
                                   check=False)
                return True
            if eng in ("espeak-ng", "espeak"):
                cmd = [eng, "-v", voice] if voice else [eng]
                cmd += ["-s", str(int(rate or 175)), text]
                p = subprocess.run(cmd, capture_output=True, timeout=timeout,
                                   check=False)
                return p.returncode == 0
            if eng == "spd-say":
                cmd = ["spd-say"]
                if voice:
                    cmd += ["-o", voice]
                cmd += ["-r", str(int((rate or 175) - 100))]
                cmd.append(text)
                p = subprocess.run(cmd, capture_output=True, timeout=timeout,
                                   check=False)
                return p.returncode == 0
        except Exception:
            continue
    return False


def stop() -> None:
    """Best-effort stop: kill speech-dispatcher/espeak processes."""
    for proc in ("spd-say", "espeak-ng", "espeak"):
        try:
            subprocess.run(["pkill", "-f", proc], capture_output=True, timeout=5,
                           check=False)
        except Exception:
            pass
