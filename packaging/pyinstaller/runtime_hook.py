"""PyInstaller runtime hook for standalone binary and AppImage builds."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _configure_frozen_env() -> None:
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return
    base = Path(meipass) / "crescent"
    hook_lib = base / "native" / "libcrescent_hook.so"
    if hook_lib.is_file():
        os.environ.setdefault("CRESCENT_HOOK_PRELOAD_LIB", str(hook_lib))
    bridge_dir = base / "lunabridge"
    if bridge_dir.is_dir():
        os.environ.setdefault("CRESCENT_LUNABRIDGE_DIR", str(bridge_dir))
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")


_configure_frozen_env()
