"""Capture backends. Import-safe: gi/portal only loaded on demand."""
from __future__ import annotations

from .fallback import grab_region_grim, grab_region_mss, list_mss_monitors
from .portal import PortalCapture, PortalError, portal_available
from .region import RegionSelector, detect_textbox, frames_equal, hash_frame
from .screenshot import ScreenshotError, grab_screenshot, screenshot_available

__all__ = [
    "PortalCapture",
    "PortalError",
    "RegionSelector",
    "ScreenshotError",
    "detect_textbox",
    "frames_equal",
    "grab_region_grim",
    "grab_region_mss",
    "grab_screenshot",
    "hash_frame",
    "list_mss_monitors",
    "portal_available",
    "screenshot_available",
]
