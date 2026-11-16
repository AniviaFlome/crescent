"""Capture backends. Import-safe: gi/portal only loaded on demand."""
from __future__ import annotations

from .portal import PortalCapture, PortalError, portal_available
from .screenshot import ScreenshotError, grab_screenshot, screenshot_available
from .fallback import grab_region_mss, grab_region_grim, list_mss_monitors
from .region import RegionSelector, hash_frame, frames_equal, detect_textbox

__all__ = [
    "PortalCapture", "PortalError", "portal_available",
    "ScreenshotError", "grab_screenshot", "screenshot_available",
    "grab_region_mss", "grab_region_grim", "list_mss_monitors",
    "RegionSelector", "hash_frame", "frames_equal", "detect_textbox",
]
