"""Session detection shared by capture, overlay and selector code."""
from __future__ import annotations


def is_wayland_session() -> bool:
    """True only when this process actually draws on a Wayland compositor.

    Env vars lie under XWayland (WAYLAND_DISPLAY is inherited), so ask Qt
    which platform plugin is really in use. Falls back to env heuristics when
    no QGuiApplication exists yet.
    """
    import os
    try:
        from PySide6.QtGui import QGuiApplication
        name = QGuiApplication.platformName()
        if name:
            return "wayland" in name.lower()
    except Exception:
        pass
    if os.environ.get("QT_QPA_PLATFORM", "").split(";")[0].strip() == "xcb":
        return False
    if os.environ.get("XDG_SESSION_TYPE") == "x11":
        return False
    return bool(os.environ.get("WAYLAND_DISPLAY"))
