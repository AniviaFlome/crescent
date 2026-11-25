"""Fallback capture: mss (XWayland) and grim (one-shot Wayland stills)."""
from __future__ import annotations

import shutil
import subprocess


def list_mss_monitors() -> list[dict]:
    try:
        import mss
    except Exception:
        return []
    try:
        with mss.MSS() as sct:
            return list(sct.monitors)
    except Exception:
        return []


def grab_region_mss(x: int, y: int, w: int, h: int) -> bytes | None:
    """Return PNG bytes of region via mss. None if unavailable (native Wayland)."""
    try:
        import mss
    except Exception:
        return None
    try:
        with mss.MSS() as sct:
            shot = sct.grab({"left": int(x), "top": int(y), "width": int(w), "height": int(h)})
            return mss.tools.to_png(shot.rgb, shot.size)
    except Exception:
        return None


def grab_region_grim(x: int, y: int, w: int, h: int) -> bytes | None:
    """One-shot via grim (wlroots/niri). Returns PNG bytes or None."""
    if shutil.which("grim") is None:
        return None
    geom = f"{int(x)},{int(y)} {int(w)}x{int(h)}"
    try:
        res = subprocess.run(
            ["grim", "-l", "0", "-g", geom, "-"],
            capture_output=True, check=False, timeout=10)
        if res.returncode != 0 or not res.stdout:
            return None
        return res.stdout
    except Exception:
        return None
