"""Capture backend selection and portal raw-frame handling."""
from __future__ import annotations

import subprocess
import time

from ..capture.fallback import grab_region_grim, grab_region_mss, list_mss_monitors
from ..capture.region import (
    RawFrame,
    RegionSelector,
    coerce_raw_frame,
    crop_raw_frame,
    detect_textbox,
    raw_frame_gray,
)
from ..capture.screenshot import grab_screenshot
from ..config import Profile
from ._compat import resolve_root_symbol
from .types import CaptureResult, _image_size, _ms, _png_from_bgrx


class CaptureService:
    """Ordered capture backends, chosen by session type and cfg.capture_backend."""

    def __init__(self, wayland: bool | None = None, backend: str = "auto"):
        self.wayland = wayland
        self.backend = (backend or "auto").strip().lower()
        # Per-frame crop/signature memo for portal ticks. Cleared on close or
        # whenever the frame object changes.
        self._portal_cache_frame = None
        self._portal_cache_frame_set = False
        self._portal_crops: dict = {}
        self._portal_full_frame: RawFrame | None = None
        self._portal_full_frame_error: Exception | None = None

    def _is_wayland(self) -> bool:
        if self.wayland is not None:
            return bool(self.wayland)
        from ..session import is_wayland_session
        return is_wayland_session()

    def _order(self, x: int, y: int, w: int, h: int):
        grim = ("grim", lambda: resolve_root_symbol(
            "grab_region_grim", grab_region_grim)(x, y, w, h))
        shot = ("screenshot", lambda: self._crop_screenshot(x, y, w, h))
        mss_fn = ("mss", lambda: resolve_root_symbol(
            "grab_region_mss", grab_region_mss)(x, y, w, h))
        mode = (self.backend or "auto").strip().lower()
        if mode == "portal":
            return ()
        if mode == "grim":
            return (grim,)
        if mode == "mss":
            return (mss_fn,)
        return (grim, shot, mss_fn) if self._is_wayland() else (mss_fn, shot, grim)

    def _order_full(self):
        grim = ("grim", self._grab_grim_full)
        shot = ("screenshot", lambda: resolve_root_symbol(
            "grab_screenshot", grab_screenshot)())
        mss_fn = ("mss", self._grab_mss_full)
        mode = (self.backend or "auto").strip().lower()
        if mode == "portal":
            return ()
        if mode == "grim":
            return (grim,)
        if mode == "mss":
            return (mss_fn,)
        return (grim, shot, mss_fn) if self._is_wayland() else (mss_fn, shot, grim)

    # -- region ------------------------------------------------------------
    def grab(self, profile: Profile, portal_frame=None) -> CaptureResult | None:
        x, y, w, h = profile.region.as_tuple()
        t0 = time.perf_counter()
        mode = (self.backend or "auto").strip().lower()
        allow_portal = mode in ("auto", "portal") or (
            isinstance(portal_frame, dict) and portal_frame.get("required", False)
        )
        if allow_portal and portal_frame is not None:
            try:
                raw = self._portal_raw(portal_frame, profile)
                if raw is not None:
                    return CaptureResult(b"", "portal", raw.width, raw.height,
                                         _ms(t0), raw_frame=raw)
            except Exception:
                pass
            # Raw-frame conversion/crop failed: automatically fall back to the
            # legacy PNG path, keeping fail-closed
            # behavior for required envelopes.
            try:
                png = self._portal_png(portal_frame, profile)
                if png is not None:
                    cw, ch = _image_size(png)
                    return CaptureResult(png, "portal", cw, ch, _ms(t0))
            except Exception:
                pass
            if isinstance(portal_frame, dict) and portal_frame.get("required", False):
                return None
        for backend, fn in self._order(x, y, w, h):
            png = fn()
            if png:
                return CaptureResult(png, backend, w, h, _ms(t0))
        return None

    def grab_all(self, profile: Profile, portal_frame=None) -> list:
        """Main region + extra_regions."""
        out = []
        try:
            main_valid = bool(profile.region.valid())
        except Exception:
            main_valid = False
        if main_valid:
            main = self.grab(profile, portal_frame)
            if main is not None:
                out.append(main)
        for r in (getattr(profile, "extra_regions", None) or []):
            try:
                from ..config import Region as _R
                tmp = _R(x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                         w=int(r.get("w", 0)), h=int(r.get("h", 0)))
                if not tmp.valid():
                    continue
                # Temporarily swap region for reuse of grab().
                orig = profile.region
                profile.region = tmp
                try:
                    cap = self.grab(profile, portal_frame)
                finally:
                    profile.region = orig
                if cap is not None:
                    out.append(cap)
            except Exception:
                continue
        return out

    # -- full screen -------------------------------------------------------
    def grab_full(self, portal_frame=None) -> CaptureResult | None:
        t0 = time.perf_counter()
        mode = (self.backend or "auto").strip().lower()
        allow_portal = mode in ("auto", "portal") or (
            isinstance(portal_frame, dict) and portal_frame.get("required", False)
        )
        if allow_portal and portal_frame is not None:
            try:
                raw = self._portal_raw(portal_frame, None)
                if raw is not None:
                    return CaptureResult(b"", "portal", raw.width, raw.height,
                                         _ms(t0), raw_frame=raw)
            except Exception:
                pass
            try:
                png = self._portal_png(portal_frame)
                if png is not None:
                    fw, fh = _image_size(png)
                    return CaptureResult(png, "portal", fw, fh, _ms(t0))
            except Exception:
                pass
            if isinstance(portal_frame, dict) and portal_frame.get("required", False):
                return None
        for backend, fn in self._order_full():
            png = fn()
            if png:
                w, h = _image_size(png)
                return CaptureResult(png, backend, w, h, _ms(t0))
        return None

    def detect(self, profile: Profile, portal_frame=None) -> tuple[int, int, int, int] | None:
        """Detect window-local coords, or global coords for a positioned monitor."""
        if (isinstance(portal_frame, dict)
                and portal_frame.get("frame") is not None
                and portal_frame.get("source_type") == "monitor"
                and portal_frame.get("position") is None):
            return None  # A global origin cannot be inferred from frame dimensions.
        full = self.grab_full(portal_frame)
        if full is None:
            return None
        image = full.raw_frame if full.raw_frame is not None else full.png
        region = resolve_root_symbol("detect_textbox", detect_textbox)(image)
        if (region is not None and full.backend == "portal"
                and isinstance(portal_frame, dict)
                and portal_frame.get("source_type") == "monitor"):
            px, py = portal_frame["position"]
            x, y, w, h = region
            return x + px, y + py, w, h
        return region

    # -- helpers -----------------------------------------------------------
    def _portal_cache_info(self, portal_frame):
        metadata = portal_frame if isinstance(portal_frame, dict) else None
        frame = metadata.get("frame") if metadata is not None else portal_frame
        if frame is None:
            return None, metadata, None
        same_frame = frame is self._portal_cache_frame
        if not same_frame and isinstance(frame, tuple) and isinstance(
                self._portal_cache_frame, tuple):
            old = self._portal_cache_frame
            # The controller may wrap the same immutable raw bytes in a fresh
            # 3-tuple; treat it as the same frame so crop/signature caches hit.
            try:
                same_frame = (len(frame) == len(old) >= 3
                              and frame[0] is old[0]
                              and tuple(frame[1:]) == tuple(old[1:]))
            except Exception:
                same_frame = False
        if not self._portal_cache_frame_set or not same_frame:
            self._portal_cache_frame = frame
            self._portal_cache_frame_set = True
            self._portal_crops = {}
            self._portal_full_frame = None
            self._portal_full_frame_error = None
        return frame, metadata, self._portal_crops

    def _portal_full_raw(self, portal_frame) -> RawFrame | None:
        frame, _metadata, _cache = self._portal_cache_info(portal_frame)
        if frame is None:
            return None
        if self._portal_full_frame is not None:
            return self._portal_full_frame
        if self._portal_full_frame_error is not None:
            raise self._portal_full_frame_error
        try:
            full = coerce_raw_frame(frame)
        except Exception as exc:
            self._portal_full_frame_error = exc
            raise
        self._portal_full_frame = full
        return full

    def _portal_raw_rect(self, portal_frame, x: int, y: int, w: int, h: int,
                         *, fallback_full: bool = False) -> RawFrame | None:
        _frame, _metadata, cache = self._portal_cache_info(portal_frame)
        if cache is None:
            return None
        full = self._portal_full_raw(portal_frame)
        if full is None:
            return None
        if (int(x), int(y), int(w), int(h)) == (0, 0, full.width, full.height):
            return full
        key = ("crop", int(x), int(y), int(w), int(h), bool(fallback_full))
        if key in cache:
            return cache[key]
        crop = resolve_root_symbol(
            "crop_raw_frame", crop_raw_frame)(full, x, y, w, h)
        if crop is None and fallback_full:
            crop = full
        cache[key] = crop
        return crop

    def _portal_raw(self, portal_frame, profile: Profile | None = None) -> RawFrame | None:
        frame, metadata, cache = self._portal_cache_info(portal_frame)
        if frame is None or cache is None:
            return None
        source = metadata.get("source_type") if metadata is not None else None
        if metadata is not None and source not in ("window", "monitor"):
            return None
        if profile is None:
            return self._portal_full_raw(portal_frame)
        if (metadata is not None and source == "window"
                and not profile.region.valid()):
            return self._portal_full_raw(portal_frame)
        x, y, w, h = profile.region.as_tuple()
        fallback_full = False
        if metadata is not None and source == "monitor":
            position = metadata.get("position")
            if position is None:
                return None
            px, py = position
            x, y = x - int(px), y - int(py)
        elif metadata is not None and source == "window":
            fallback_full = True
        return self._portal_raw_rect(
            portal_frame, x, y, w, h, fallback_full=fallback_full)

    @staticmethod
    def _crop_bgrx_rows(raw: bytes, fw: int, fh: int,
                        x: int, y: int, w: int, h: int) -> tuple[bytes, int, int] | None:
        """Slice tightly packed BGRx rows for a clamped rect."""
        left, top = max(0, x), max(0, y)
        right, bottom = min(fw, x + w), min(fh, y + h)
        if right <= left or bottom <= top:
            return None
        row_bytes = fw * 4
        if len(raw) < bottom * row_bytes:
            return None
        if left == 0 and right == fw:
            data = raw[top * row_bytes:bottom * row_bytes]
        else:
            data = b"".join(
                raw[top * row_bytes + r * row_bytes + left * 4:
                    top * row_bytes + r * row_bytes + right * 4]
                for r in range(bottom - top))
        return data, right - left, bottom - top

    @staticmethod
    def _crop_bgrx(raw: bytes, fw: int, fh: int,
                   x: int, y: int, w: int, h: int) -> bytes | None:
        """Crop tightly packed BGRx pixels and PNG-encode only the crop.

        The old path encoded the full frame to PNG, then decoded it again to
        crop — hundreds of ms per capture at 1440p, which made any sub-second
        poll interval meaningless. Slicing rows out of the raw buffer keeps
        the expensive work proportional to the region, not the screen.
        """
        sliced = CaptureService._crop_bgrx_rows(raw, fw, fh, x, y, w, h)
        if sliced is None:
            return None
        data, cw, ch = sliced
        try:
            import io

            from PIL import Image
            img = Image.frombytes("RGB", (cw, ch), data, "raw", "BGRX")
            buf = io.BytesIO()
            img.save(buf, format="PNG", compress_level=0)
            return buf.getvalue()
        except Exception:
            return None

    @staticmethod
    def _crop_bgrx_gray(raw: bytes, fw: int, fh: int,
                        x: int, y: int, w: int, h: int, side: int = 48):
        """Downscaled grayscale MSSIM array straight from raw BGRx."""
        sliced = CaptureService._crop_bgrx_rows(raw, fw, fh, x, y, w, h)
        if sliced is None:
            return None
        data, cw, ch = sliced
        try:
            import numpy as np
            from PIL import Image
            img = Image.frombytes("RGB", (cw, ch), data, "raw", "BGRX")
            small = img.convert("L").resize((side, side))
            return np.asarray(small, dtype=np.float64)
        except Exception:
            return None

    def portal_gray_signatures(self, profile: Profile, portal_frame):
        """Compute combined 48x48 grayscale MSSIM array directly from raw frames.

        Reuses the same cropped ``RawFrame``s
        that ``grab_all`` will hand to OCR, so a portal tick decodes and crops
        each region once. Returns None when portal_frame cannot be used
        directly so callers fall back to grab_all()/the legacy PNG path.
        """
        if not isinstance(portal_frame, dict):
            return None
        mode = (self.backend or "auto").strip().lower()
        allow_portal = mode in ("auto", "portal") or bool(portal_frame.get("required", False))
        if not allow_portal:
            return None
        frame = portal_frame.get("frame")
        if frame is None:
            return None
        source = portal_frame.get("source_type")
        if source not in ("window", "monitor"):
            return None
        position = portal_frame.get("position")
        if source == "monitor" and position is None:
            return None
        try:
            full = self._portal_full_raw(portal_frame)
        except Exception:
            return None
        if full is None:
            return None
        fw, fh = int(full.width), int(full.height)
        if fw <= 0 or fh <= 0:
            return None

        from ..config import Region as _R
        regions = []
        try:
            if profile.region.valid():
                regions.append(profile.region)
        except Exception:
            pass
        for r in (getattr(profile, "extra_regions", None) or []):
            try:
                tmp = _R(x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                         w=int(r.get("w", 0)), h=int(r.get("h", 0)))
                if tmp.valid():
                    regions.append(tmp)
            except Exception:
                continue

        sigs = []
        for reg in regions:
            x, y, w, h = reg.as_tuple()
            fallback_full = source == "window"
            if source == "window":
                if not reg.valid():
                    x, y, w, h = 0, 0, fw, fh
            else:
                px, py = position
                x, y = x - int(px), y - int(py)
            raw_crop = self._portal_raw_rect(
                portal_frame, x, y, w, h, fallback_full=fallback_full)
            gray = raw_frame_gray(raw_crop, 48) if raw_crop is not None else None
            if gray is None and source == "window" and raw_crop is not full:
                gray = raw_frame_gray(full, 48)
            if gray is not None:
                sigs.append(gray)
        if not sigs:
            return None
        if len(sigs) == 1:
            return sigs[0]
        return tuple(sigs)

    @staticmethod
    def _portal_png(portal_frame, profile: Profile | None = None) -> bytes | None:
        """Decode legacy tuples or the pinned-source integration envelope.

        Required envelopes fail closed in the callers, including malformed data
        and unmappable regions, rather than capturing a different desktop source.
        """
        metadata = portal_frame if isinstance(portal_frame, dict) else None
        frame = metadata.get("frame") if metadata is not None else portal_frame
        if frame is None:
            return None
        if not isinstance(frame, tuple):
            try:
                obj = frame if isinstance(frame, RawFrame) else coerce_raw_frame(frame)
                if (isinstance(obj.data, (bytes, bytearray, memoryview))
                        and obj.pixel_format.strip().lower() in ("bgrx", "bgra")):
                    frame = (bytes(obj.data), obj.width, obj.height)
                else:
                    return None
            except Exception:
                return None
        raw, fw, fh = frame
        if profile is None:
            return resolve_root_symbol("_png_from_bgrx", _png_from_bgrx)(
                raw, fw, fh)
        x, y, w, h = profile.region.as_tuple()
        source = metadata.get("source_type") if metadata is not None else None
        if metadata is not None and source == "window":
            if not profile.region.valid():
                return resolve_root_symbol("_png_from_bgrx", _png_from_bgrx)(
                    raw, fw, fh)
        elif metadata is not None and source == "monitor":
            position = metadata.get("position")
            if position is None:
                return None
            px, py = position
            x, y = x - px, y - py
        elif metadata is not None:
            return None
        png = CaptureService._crop_bgrx(raw, fw, fh, x, y, w, h)
        if png is not None:
            return png
        # Window source may legitimately crop to nothing:
        # fall back to the whole window, never a different source. Legacy
        # tuples and monitors fail closed rather than OCR the wrong pixels.
        if metadata is not None and source == "window":
            return resolve_root_symbol("_png_from_bgrx", _png_from_bgrx)(
                raw, fw, fh)
        return None

    @staticmethod
    def _crop_screenshot(x: int, y: int, w: int, h: int) -> bytes | None:
        shot = resolve_root_symbol("grab_screenshot", grab_screenshot)()
        if shot is None:
            return None
        return RegionSelector(x, y, w, h).crop_png(shot)

    @staticmethod
    def _grab_grim_full() -> bytes | None:
        import shutil
        if shutil.which("grim") is None:
            return None
        try:
            res = subprocess.run(
                ["grim", "-l", "0", "-"],
                capture_output=True, check=False, timeout=10)
            if res.returncode != 0 or not res.stdout:
                return None
            return res.stdout
        except Exception:
            return None

    @staticmethod
    def _grab_mss_full() -> bytes | None:
        monitors = resolve_root_symbol("list_mss_monitors", list_mss_monitors)()
        if not monitors:
            return None
        mon = monitors[1] if len(monitors) > 1 else monitors[0]
        return resolve_root_symbol(
            "grab_region_mss", grab_region_mss)(
                mon["left"], mon["top"], mon["width"], mon["height"])


def _grab_png(profile: Profile, portal=None) -> bytes | None:
    """Backward-compatible helper used by older callers/CLI paths."""
    frame = None
    if portal is not None and getattr(portal, "stream", None) is not None:
        try:
            frame = portal.frame()
        except Exception:
            frame = None
    service_cls = resolve_root_symbol("CaptureService", CaptureService)
    res = service_cls().grab(profile, frame)
    return res.png if res else None
