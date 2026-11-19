"""Clipboard text source (Linux: wl-paste / xclip / xsel). Stdlib only."""
from __future__ import annotations

import shutil
import subprocess


def _run(cmd: list[str], timeout: float = 5.0) -> str | None:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                          check=False)
        if p.returncode != 0:
            return None
        out = (p.stdout or "").strip()
        return out or None
    except Exception:
        return None


def read_clipboard() -> str | None:
    """Return current clipboard text, or None when unavailable/empty."""
    if shutil.which("wl-paste"):
        out = _run(["wl-paste", "-n"])
        if out:
            return out
    if shutil.which("xclip"):
        out = _run(["xclip", "-selection", "clipboard", "-o"])
        if out:
            return out
    if shutil.which("xsel"):
        out = _run(["xsel", "--clipboard", "--output"])
        if out:
            return out
    return None


def write_clipboard(text: str) -> bool:
    """Best-effort clipboard write. Returns True on success."""
    if not text:
        return False
    try:
        if shutil.which("wl-copy"):
            p = subprocess.run(["wl-copy"], input=text, text=True, timeout=5,
                               check=False)
            return p.returncode == 0
        if shutil.which("xclip"):
            p = subprocess.run(["xclip", "-selection", "clipboard"],
                               input=text, text=True, timeout=5, check=False)
            return p.returncode == 0
        if shutil.which("xsel"):
            p = subprocess.run(["xsel", "--clipboard", "--input"],
                               input=text, text=True, timeout=5, check=False)
            return p.returncode == 0
    except Exception:
        return False
    return False
