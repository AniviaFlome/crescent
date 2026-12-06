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
    for cmd in (
        ["wl-copy"],
        ["xclip", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--input"],
    ):
        if not shutil.which(cmd[0]):
            continue
        try:
            p = subprocess.run(
                cmd, input=text, text=True, timeout=5, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            if p.returncode == 0:
                return True
        except Exception:
            continue
    return False
