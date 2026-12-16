"""Shared capture -> OCR -> translate pipeline.

The GUI worker and the headless ``--ocr-once`` path both use this module, so
they cannot drift apart. Everything here is Qt-free and safe to run off the
GUI thread; the only exception is the portal frame pull, which the controller
does on the GUI thread and passes in as ``portal_frame``.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import time

from .capture.fallback import grab_region_grim, grab_region_mss, list_mss_monitors
from .capture.region import (
    RawFrame,
    RegionSelector,
    coerce_raw_frame,
    crop_raw_frame,
    detect_textbox,
    image_size,
    image_to_png,
    raw_frame_gray,
)
from .capture.screenshot import grab_screenshot
from .config import (
    AppConfig,
    Profile,
    ProviderConfig,
    _json_safe,
    normalize_provider_instances,
)
from .ocr.pipeline import OcrPipeline
from .ocr.rapid import RapidOcrEngine
from .ocr.recmodels import engine_name_for, prepare_rec_model, select_preset
from .textutils import levenshtein_distance
from .translate.chain import ChainResult, TranslationAttempt, TranslatorChain


def _ms(t0: float) -> int:
    return max(0, int((time.perf_counter() - t0) * 1000))


class CaptureResult:
    """Captured image plus metadata.

    ``raw_frame`` carries a PNG-free frame for portal ticks; ``png`` remains
    available for callers (preview/history/legacy paths) and is encoded lazily
    from the raw frame only when actually accessed.
    """

    def __init__(self, png: bytes = b"", backend: str = "", width: int = 0,
                 height: int = 0, ms: int = 0, *, raw_frame=None,
                 raw=None, frame=None):
        raw_value = raw_frame
        if raw_value is None:
            raw_value = raw if raw is not None else frame
        if raw_value is not None and not isinstance(raw_value, RawFrame):
            try:
                raw_value = coerce_raw_frame(raw_value)
            except Exception:
                raw_value = None
        self.raw_frame = raw_value
        self.backend = str(backend or "")
        self.ms = int(ms or 0)
        if (not width or not height) and raw_value is not None:
            width, height = raw_value.width, raw_value.height
        self.width = int(width or 0)
        self.height = int(height or 0)
        self._png_cache = bytes(png) if png else None

    @property
    def png(self) -> bytes:
        if self._png_cache is None:
            raw_value = self.raw_frame
            if raw_value is None:
                return b""
            try:
                self._png_cache = image_to_png(raw_value) or b""
            except Exception:
                self._png_cache = b""
        return self._png_cache

    @png.setter
    def png(self, value) -> None:
        self._png_cache = bytes(value) if value else None

    @property
    def raw(self):
        return self.raw_frame

    @property
    def frame(self):
        return self.raw_frame


class PipelineResult:
    """Pipeline result; ``png`` is encoded lazily for raw-frame captures."""

    def __init__(
        self, src: str = "", dst: str = "", provider: str = "",
        detected_lang: str = "", ocr_engine: str = "",
        confidence: float = 0.0, boxes: list | None = None,
        blocks: list[dict] | None = None, capture_backend: str = "",
        capture_width: int = 0, capture_height: int = 0,
        timings: dict | None = None, attempts: list[TranslationAttempt] | None = None,
        error: str = "", png: bytes = b"", skipped: bool = False,
        reused: bool = False, *, partial_errors: list[str] | None = None,
        raw_frame=None, raw=None, frame=None,
    ):
        raw_value = raw_frame
        if raw_value is None:
            raw_value = raw if raw is not None else frame
        if raw_value is not None and not isinstance(raw_value, RawFrame):
            try:
                raw_value = coerce_raw_frame(raw_value)
            except Exception:
                pass
        self.src = src
        self.dst = dst
        self.provider = provider
        self.detected_lang = detected_lang
        self.ocr_engine = ocr_engine
        self.confidence = confidence
        self.boxes = list(boxes) if boxes is not None else []
        self.blocks = list(blocks) if blocks is not None else []
        self.capture_backend = capture_backend
        self.capture_width = capture_width
        self.capture_height = capture_height
        self.timings = dict(timings) if timings is not None else {}
        self.attempts = list(attempts) if attempts is not None else []
        self.error = error
        self.partial_errors = list(partial_errors) if partial_errors is not None else []
        self.skipped = skipped
        self.reused = reused
        self.raw_frame = raw_value
        self._png_cache = bytes(png) if png else None

    @property
    def png(self) -> bytes:
        if self._png_cache is None:
            raw_value = self.raw_frame
            if raw_value is None:
                return b""
            try:
                self._png_cache = image_to_png(raw_value) or b""
            except Exception:
                self._png_cache = b""
        return self._png_cache

    @png.setter
    def png(self, value) -> None:
        self._png_cache = bytes(value) if value else None

    @property
    def raw(self):
        return self.raw_frame

    @property
    def frame(self):
        return self.raw_frame


def _png_from_bgrx(raw: bytes, w: int, h: int) -> bytes:
    from PIL import Image
    # Portal frames are BGRx (the 4th byte is padding, not alpha). Pillow's
    # raw "BGRX" decoder only exists for RGB targets; RGBA rejects it.
    img = Image.frombytes("RGB", (w, h), raw, "raw", "BGRX")
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=0)
    return buf.getvalue()


def _image_size(image) -> tuple[int, int]:
    return image_size(image)


class CaptureService:
    """Ordered capture backends, chosen by session type and cfg.capture_backend."""

    def __init__(self, wayland: bool | None = None, backend: str = "auto"):
        self.wayland = wayland
        self.backend = (backend or "auto").strip().lower()
        # Per-frame crop/signature memo for portal ticks. Cleared on close or
        # whenever the frame object changes (a new PipeWire buffer).
        self._portal_cache_frame = None
        self._portal_cache_frame_set = False
        self._portal_crops: dict = {}
        self._portal_full_frame: RawFrame | None = None
        self._portal_full_frame_error: Exception | None = None

    def _is_wayland(self) -> bool:
        if self.wayland is not None:
            return bool(self.wayland)
        from .session import is_wayland_session
        return is_wayland_session()

    def _order(self, x: int, y: int, w: int, h: int):
        grim = ("grim", lambda: grab_region_grim(x, y, w, h))
        shot = ("screenshot", lambda: self._crop_screenshot(x, y, w, h))
        mss_fn = ("mss", lambda: grab_region_mss(x, y, w, h))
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
        shot = ("screenshot", grab_screenshot)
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
            # legacy PNG path (PIL crop + PNG encode), keeping fail-closed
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
        """Main region + extra_regions (Luna multi-region)."""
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
                from .config import Region as _R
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
        region = detect_textbox(image)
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
        crop = crop_raw_frame(full, x, y, w, h)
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
        """Downscaled grayscale MSSIM array straight from raw BGRx (no PNG roundtrip)."""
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

        Reuses the same cropped ``RawFrame``s (and their cached PIL decode)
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

        from .config import Region as _R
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
            return _png_from_bgrx(raw, fw, fh)
        x, y, w, h = profile.region.as_tuple()
        source = metadata.get("source_type") if metadata is not None else None
        if metadata is not None and source == "window":
            if not profile.region.valid():
                return _png_from_bgrx(raw, fw, fh)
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
        # Window source may legitimately crop to nothing (unpicked region):
        # fall back to the whole window, never a different source. Legacy
        # tuples and monitors fail closed rather than OCR the wrong pixels.
        if metadata is not None and source == "window":
            return _png_from_bgrx(raw, fw, fh)
        return None

    @staticmethod
    def _crop_screenshot(x: int, y: int, w: int, h: int) -> bytes | None:
        shot = grab_screenshot()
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
        monitors = list_mss_monitors()
        if not monitors:
            return None
        mon = monitors[1] if len(monitors) > 1 else monitors[0]
        return grab_region_mss(mon["left"], mon["top"], mon["width"], mon["height"])


def _secret_digest(value) -> str:
    text = str(value or "")
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _provider_config_key(provider: ProviderConfig) -> tuple:
    """Canonical, hashable pipeline key component for one provider instance.

    Credentials and option/extra values are represented by digests so edits
    still invalidate the chain key without retaining plaintext secrets in the
    in-memory key tuple or its repr.
    """
    options_raw = json.dumps(_json_safe(provider.options or {}), sort_keys=True,
                             ensure_ascii=False, separators=(",", ":"), default=str)
    extra_raw = json.dumps(_json_safe(provider.extra or {}), sort_keys=True,
                           ensure_ascii=False, separators=(",", ":"), default=str)
    keys = [str(k) for k in (provider.keys or [])]
    option_keys = tuple(sorted(str(k) for k in (provider.options or {})))
    return (
        str(provider.name or ""),
        str(provider.type or ""),
        bool(provider.enabled),
        str(provider.endpoint or ""),
        str(provider.model or ""),
        _secret_digest("\n".join(keys)) if keys else "",
        option_keys,
        hashlib.sha256(options_raw.encode("utf-8")).hexdigest(),
        hashlib.sha256(extra_raw.encode("utf-8")).hexdigest(),
    )


def _effective_cfg_providers(cfg) -> list[ProviderConfig]:
    effective = getattr(cfg, "effective_providers", None)
    if callable(effective):
        return effective()
    return normalize_provider_instances(
        getattr(cfg, "providers", None) or [], warnings=[])


_UNSET = object()


def build_chain_from_config(cfg, profile: Profile | None = None, *,
                            use_cache: bool | None = None,
                            request_interval: float | None = None,
                            cache_dir=_UNSET,
                            translation_memory=_UNSET,
                            tm=_UNSET) -> TranslatorChain:
    """Construct a TranslatorChain from provider instances or legacy flats."""
    from pathlib import Path
    tm_arg = translation_memory if translation_memory is not _UNSET else tm
    tm_kwargs = {}
    if tm_arg is not _UNSET:
        tm_kwargs["translation_memory"] = tm_arg
    elif getattr(cfg, "translation_memory_path", ""):
        tm_kwargs["translation_memory_path"] = str(
            getattr(cfg, "translation_memory_path", "") or "")
    if "translation_memory_path" in tm_kwargs:
        try:
            from .textio.transmem import TranslationMemory
            tm_kwargs["translation_memory"] = TranslationMemory(
                tm_kwargs.pop("translation_memory_path"))
        except Exception:
            tm_kwargs = {}
    game_ctx, glossary = "", []
    if profile is not None and callable(getattr(cfg, "effective_game_context", None)):
        game_ctx, glossary = cfg.effective_game_context(profile)
    providers = _effective_cfg_providers(cfg)
    if use_cache is None:
        use_cache = bool(getattr(cfg, "use_trans_cache", True))
    if request_interval is None:
        request_interval = float(getattr(cfg, "request_interval", 0.0) or 0.0)
    if cache_dir is _UNSET:
        try:
            cache_dir = (Path(os.environ.get("XDG_CACHE_HOME")
                              or str(Path.home() / ".cache")) / "crescent")
        except Exception:
            cache_dir = None
    enabled_plugins = list(getattr(cfg, "enabled_plugins", []) or [])
    if providers:
        # Instance fields are authoritative. Global prompt/context defaults
        # remain fallbacks for options the instance does not override.
        return TranslatorChain.from_providers(
            providers,
            ollama_num_predict=int(getattr(cfg, "ollama_num_predict", 512) or 512),
            llm_system_prompt=str(getattr(cfg, "llm_system_prompt", "") or ""),
            game_context=game_ctx,
            glossary=glossary,
            enabled_plugins=enabled_plugins,
            use_cache=bool(use_cache),
            request_interval=float(request_interval or 0.0),
            cache_dir=cache_dir,
            **tm_kwargs,
        )
    # Legacy fallback when a config object only has flat provider fields.
    return TranslatorChain.from_names(
        list(getattr(cfg, "translators", []) or []),
        ollama_host=str(getattr(cfg, "ollama_host", "") or "http://127.0.0.1:11434"),
        ollama_model=str(getattr(cfg, "ollama_model", "") or ""),
        ollama_num_predict=int(getattr(cfg, "ollama_num_predict", 512) or 512),
        deepl_key=str(getattr(cfg, "deepl_api_key", "") or ""),
        openai_endpoint=str(getattr(cfg, "openai_endpoint", "") or ""),
        openai_key=str(getattr(cfg, "openai_api_key", "") or ""),
        openai_model=str(getattr(cfg, "openai_model", "") or ""),
        libre_host=str(getattr(cfg, "libre_host", "") or ""),
        lingva_host=str(getattr(cfg, "lingva_host", "") or ""),
        llm_system_prompt=str(getattr(cfg, "llm_system_prompt", "") or ""),
        game_context=game_ctx,
        glossary=glossary,
        enabled_plugins=enabled_plugins,
        use_cache=bool(use_cache),
        request_interval=float(request_interval or 0.0),
        cache_dir=cache_dir,
        **tm_kwargs,
    )


class TranslationPipeline:
    """OCR + translator chain with per-stage timings and fallback attempts."""

    def __init__(self, cfg: AppConfig, profile: Profile, *,
                 ocr: OcrPipeline | None = None, chain: TranslatorChain | None = None):
        self.cfg = cfg
        self.profile = profile
        self.ocr = ocr or self._build_ocr()
        self.chain = chain or self._build_chain()
        self._english_ocr: OcrPipeline | None = None  # lazy retry engine
        self._last: tuple[str, str, str] | None = None  # (src, dst, provider)
        self._ocr_key = self.ocr_config_key(cfg, profile)
        self._chain_key = self.chain_config_key(cfg, profile)

    @staticmethod
    def ocr_config_key(cfg: AppConfig, profile: Profile) -> tuple:
        mode = cfg.ocr_engine if cfg.ocr_engine in (
            "rapid", "manga", "tesseract", "ocrspace", "gvision") else "auto"
        src_lang = cfg.src_for(profile)
        preset = select_preset(getattr(cfg, "ocr_rec_model", ""), src_lang)
        return (
            mode,
            preset,
            bool(getattr(cfg, "ocr_cls_enabled", False)),
            int(getattr(cfg, "ocr_threads", 0) or 0),
            int(getattr(cfg, "ocr_det_limit", 0) or 960),
            bool(getattr(cfg, "ocr_use_cuda", False)),
            int(getattr(cfg, "ocr_max_side", 0) or 1280),
            cfg.ocr_color_mode_for(profile),
            cfg.ocr_vertical_for(profile),
            src_lang if mode in ("tesseract", "auto", "ocrspace") else "",
            str(getattr(cfg, "ocrspace_api_key", "") or "") if mode == "ocrspace" else "",
            str(getattr(cfg, "gvision_api_key", "") or "") if mode == "gvision" else "",
        )

    @staticmethod
    def chain_config_key(cfg: AppConfig, profile: Profile) -> tuple:
        game_ctx, glossary = cfg.effective_game_context(profile)
        providers = _effective_cfg_providers(cfg)
        return (
            tuple(cfg.translators or []),
            tuple(_provider_config_key(p) for p in providers),
            cfg.ollama_host,
            cfg.ollama_model,
            int(getattr(cfg, "ollama_num_predict", 512) or 512),
            _secret_digest(getattr(cfg, "deepl_api_key", "")),
            getattr(cfg, "openai_endpoint", ""),
            _secret_digest(getattr(cfg, "openai_api_key", "")),
            getattr(cfg, "openai_model", ""),
            getattr(cfg, "libre_host", ""),
            getattr(cfg, "lingva_host", ""),
            str(getattr(cfg, "llm_system_prompt", "") or ""),
            game_ctx,
            tuple((g.get("src", ""), g.get("dst", ""), g.get("note", "")) for g in glossary),
            bool(getattr(cfg, "use_trans_cache", True)),
            float(getattr(cfg, "request_interval", 0.0) or 0.0),
            tuple(getattr(cfg, "enabled_plugins", []) or []),
        )

    def configure(self, cfg: AppConfig, profile: Profile) -> None:
        self.cfg = cfg
        self.profile = profile
        self.ocr = self._build_ocr()
        old_chain = getattr(self, "chain", None)
        self.chain = self._build_chain()
        if old_chain is not None and hasattr(old_chain, "close"):
            old_chain.close()
        self._english_ocr = None
        self._last = None
        self._ocr_key = self.ocr_config_key(cfg, profile)
        self._chain_key = self.chain_config_key(cfg, profile)

    def reconfigure(self, cfg: AppConfig, profile: Profile) -> bool:
        """Update cfg/profile in place; rebuild OCR/chain only when their keys change.

        Returns True when the OCR engine was rebuilt and needs warmup.
        """
        self.cfg = cfg
        self.profile = profile
        self._last = None
        new_ocr_key = self.ocr_config_key(cfg, profile)
        new_chain_key = self.chain_config_key(cfg, profile)
        rebuilt_ocr = False
        if new_ocr_key != getattr(self, "_ocr_key", None):
            self.ocr = self._build_ocr()
            self._english_ocr = None
            self._ocr_key = new_ocr_key
            rebuilt_ocr = True
        if new_chain_key != getattr(self, "_chain_key", None):
            old_chain = getattr(self, "chain", None)
            self.chain = self._build_chain()
            if old_chain is not None and hasattr(old_chain, "close"):
                old_chain.close()
            self._chain_key = new_chain_key
        return rebuilt_ocr

    def warmup(self) -> bool:
        """Pre-load the OCR engine so the first real pass isn't cold."""
        try:
            return bool(self.ocr.warmup())
        except Exception:
            return False

    def _build_ocr(self) -> OcrPipeline:
        mode = self.cfg.ocr_engine if self.cfg.ocr_engine in (
            "rapid", "manga", "tesseract", "ocrspace", "gvision") else "auto"
        src_lang = self.cfg.src_for(self.profile)
        kind, model_path, keys_path = prepare_rec_model(
            select_preset(getattr(self.cfg, "ocr_rec_model", ""), src_lang))
        rapid = RapidOcrEngine(
            rec_model_path=model_path,
            rec_keys_path=keys_path,
            use_cls=bool(getattr(self.cfg, "ocr_cls_enabled", False)),
            intra_op_num_threads=int(getattr(self.cfg, "ocr_threads", 0) or 0) or None,
            det_limit_side_len=int(getattr(self.cfg, "ocr_det_limit", 0) or 960),
            # The English CRNN rec model caps input width, so full-width
            # lines get squished and lose their tails; overlapping tiles
            # keep every segment readable. Bundled model needs no splitting.
            split_wide_lines=(kind == "english"),
            use_cuda=bool(getattr(self.cfg, "ocr_use_cuda", False)),
        )
        tesseract = None
        if mode in ("tesseract", "auto"):
            try:
                from .ocr.tesseract import TesseractEngine
                lang_map = {
                    "Japanese": "jpn+eng",
                    "English": "eng",
                    "Korean": "kor+eng",
                    "Chinese (Simplified)": "chi_sim+eng",
                    "Chinese (Traditional)": "chi_tra+eng",
                    "French": "fra+eng",
                    "German": "deu+eng",
                    "Spanish": "spa+eng",
                    "Portuguese": "por+eng",
                    "Russian": "rus+eng",
                    "Turkish": "tur+eng",
                }
                tesseract = TesseractEngine(lang=lang_map.get(src_lang, "jpn+eng"))
            except Exception:
                tesseract = None
        ocrspace = gvision = None
        if mode in ("ocrspace", "gvision"):
            # Online engines: keyless setups yield an always-empty engine,
            # so a missing key degrades to "no text found", never a crash.
            try:
                if mode == "ocrspace":
                    from .ocr.online import OcrSpaceEngine
                    ocrspace = OcrSpaceEngine(
                        api_key=str(getattr(self.cfg, "ocrspace_api_key", "") or ""),
                        src_lang=src_lang)
                else:
                    from .ocr.online import GoogleVisionEngine
                    gvision = GoogleVisionEngine(
                        api_key=str(getattr(self.cfg, "gvision_api_key", "") or ""))
            except Exception:
                pass
        from .ocr.manga import MangaOcrEngine

        color_mode = self.cfg.ocr_color_mode_for(self.profile)
        vertical_text = self.cfg.ocr_vertical_for(self.profile)
        allow_manga = (src_lang or "").strip().lower() in ("", "auto", "japanese")
        manga = MangaOcrEngine(use_cuda=bool(getattr(self.cfg, "ocr_use_cuda", False)))
        return OcrPipeline(mode=mode, rapid=rapid, manga=manga,
                           tesseract=tesseract,
                           ocrspace=ocrspace, gvision=gvision,
                           max_side=int(getattr(self.cfg, "ocr_max_side", 0) or 1280),
                           engine_name=engine_name_for(kind),
                           color_mode=color_mode,
                           vertical_text=vertical_text,
                           allow_manga_fallback=allow_manga)

    def _ensure_english_ocr(self) -> OcrPipeline | None:
        """Lazy English rec-model pipeline for the spaceless retry.

        Returns None when the primary engine already handles spaces
        (english/custom) or the preset cannot be fetched (offline) —
        the caller then keeps the original result. Never raises.
        """
        try:
            if self._english_ocr is not None:
                return self._english_ocr
            if getattr(self.ocr, "engine_name", "") in ("rapid-en", "rapid-custom"):
                return None
            from .ocr.recmodels import engine_name_for, prepare_rec_model
            kind, model_path, keys_path = prepare_rec_model("english")
            if kind != "english":
                return None
            from .ocr.rapid import RapidOcrEngine
            rapid = RapidOcrEngine(
                rec_model_path=model_path,
                rec_keys_path=keys_path,
                use_cls=bool(getattr(self.cfg, "ocr_cls_enabled", False)),
                intra_op_num_threads=int(getattr(self.cfg, "ocr_threads", 0) or 0) or None,
                det_limit_side_len=int(getattr(self.cfg, "ocr_det_limit", 0) or 960),
                split_wide_lines=True,
            )
            self._english_ocr = OcrPipeline(
                mode="rapid", rapid=rapid,
                max_side=int(getattr(self.cfg, "ocr_max_side", 0) or 1280),
                engine_name=engine_name_for(kind))
            return self._english_ocr
        except Exception:
            return None

    def _maybe_retry_english(self, image, res):
        """Re-OCR spaceless Latin with the English model (never raises)."""
        try:
            from .textutils import looks_spaceless_english
            if not looks_spaceless_english(getattr(res, "text", "")):
                return res
            eng = self._ensure_english_ocr()
            if eng is None:
                return res
            t1 = time.perf_counter()
            retry = eng.run(image)
            try:
                res.stage_ms = {**(getattr(res, "stage_ms", None) or {}),
                                "ocr_retry": (time.perf_counter() - t1) * 1000.0}
            except Exception:
                pass
            new_text = (getattr(retry, "text", "") or "").strip()
            if not new_text:
                return res
            old_letters = len(re.sub(r"[^A-Za-z]", "", getattr(res, "text", "")))
            new_letters = len(re.sub(r"[^A-Za-z]", "", new_text))
            # Accept when the retry restores spaces without losing content:
            # same letter substance (within 30%), strictly more spaces.
            if (new_text.count(" ") > getattr(res, "text", "").count(" ")
                    and old_letters > 0
                    and abs(new_letters - old_letters) <= 0.3 * old_letters):
                return retry
            return res
        except Exception:
            return res
    def _build_chain(self) -> TranslatorChain:
        return build_chain_from_config(self.cfg, self.profile)

    def _clean_text(self, text: str) -> str:
        try:
            from .config import parse_replace_rules
            from .textprocess import TextProcessor
            tp = TextProcessor(
                remove_controls=bool(getattr(self.cfg, "tp_remove_controls", True)),
                normalize_unicode=bool(getattr(self.cfg, "tp_normalize_unicode", True)),
                strip_html_tags=bool(getattr(self.cfg, "tp_strip_html", True)),
                strip_brace_furigana=bool(getattr(self.cfg, "tp_strip_braces", True)),
                collapse_newlines=bool(getattr(self.cfg, "tp_collapse_newlines", True)),
                dedup_chars=bool(getattr(self.cfg, "tp_dedup", True)),
                dedup_lines=bool(getattr(self.cfg, "tp_dedup", True)),
                dedup_progressive=bool(getattr(self.cfg, "tp_dedup", True)),
                rules=parse_replace_rules(getattr(self.cfg, "replace_rules_text", "")),
            )
            cleaned = tp.process(text)
            return cleaned or text
        except Exception:
            return text

    def _ocr_single(self, image):
        res = self.ocr.run(image)
        if getattr(res, "text", ""):
            res = self._maybe_retry_english(image, res)
        if getattr(res, "text", ""):
            res.text = self._clean_text(res.text)
        return res

    def _translate_cleaned(self, src_text: str, base: PipelineResult,
                           context: list[str] | None, t0: float,
                           on_stage=None) -> PipelineResult:
        # Luna's ocr_text_diff gate: OCR jitter within N edits of the last
        # committed line is not new dialogue — skip the result entirely
        # instead of re-emitting it (Luna does the same).
        if self._duplicate_text(src_text):
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        dst_lang = (self.cfg.dst_for(self.profile) or "").strip()
        if not dst_lang:
            base.error = "No target language set — select a target language in the header or Settings → Translation"
            base.timings["total"] = _ms(t0)
            return base
        src_lang, detected = self.cfg.resolve_src_lang(self.profile, src_text)
        if not src_lang:
            base.error = "No source language set — select a source language or enable Auto-detect"
            base.timings["total"] = _ms(t0)
            return base
        base.detected_lang = detected

        if on_stage:
            on_stage("translate")
        t1 = time.perf_counter()
        out: ChainResult = self.chain.translate(src_text, src_lang, dst_lang, context)
        base.timings["translate"] = _ms(t1)
        base.timings["total"] = _ms(t0)
        base.attempts = list(out.attempts)
        if out.result is None:
            base.error = "All translators failed:\n" + "\n".join(out.errors)
            return base
        base.dst = out.result.text
        base.provider = out.result.provider
        if not base.dst.strip():
            base.error = "Translator returned empty text"
            return base
        if base.dst:
            self._last = (src_text, base.dst, base.provider)
        return base

    def _inplace_enabled(self) -> bool:
        try:
            pv = getattr(self.profile, "overlay_anchor", None)
            if isinstance(pv, str) and pv.strip() not in ("", "__inherit__", "inherit"):
                return pv.strip().lower() == "inplace"
        except Exception:
            pass
        return str(getattr(self.cfg, "overlay_anchor", "") or "").strip().lower() == "inplace"

    def _run_inplace_blocks(
        self,
        image,
        raw_lines: list[str],
        boxes: list,
        base: PipelineResult,
        context: list[str] | None,
        t0: float,
        on_stage=None,
    ) -> PipelineResult:
        from .inplace import cluster_ocr_boxes, is_translatable_block, preserve_casing
        from .overlay_style import extract_block_styles, extract_line_fg_colors

        line_colors = extract_line_fg_colors(image, boxes)
        blocks = cluster_ocr_boxes(raw_lines, boxes, line_colors=line_colors or None)
        if bool(getattr(self.cfg, "ocr_filter_hud_noise", True)):
            blocks = [b for b in blocks if is_translatable_block(b.src)]
        if not blocks:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        for b in blocks:
            b.src = self._clean_text(b.src)
        blocks = [b for b in blocks if b.src.strip()]
        if not blocks:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        joined_src = "\n".join(b.src for b in blocks)
        base.src = joined_src
        if self._duplicate_text(joined_src):
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        dst_lang = (self.cfg.dst_for(self.profile) or "").strip()
        if not dst_lang:
            base.error = "No target language set — select a target language in the header or Settings → Translation"
            base.timings["total"] = _ms(t0)
            return base

        bg_mode = str(getattr(self.cfg, "overlay_inplace_bg", "auto") or "auto")
        match_font = bool(getattr(self.cfg, "overlay_inplace_match_font", True))
        extract_block_styles(image, blocks, bg_mode=bg_mode, match_font=match_font)

        if on_stage:
            on_stage("translate")
        t1 = time.perf_counter()
        attempts: list[TranslationAttempt] = []
        errors: list[str] = []
        prov = ""
        detected_first = ""
        translated_blocks = []
        for blk in blocks:
            src_lang, detected = self.cfg.resolve_src_lang(self.profile, blk.src)
            if not src_lang:
                errors.append("No source language set — select a source language or enable Auto-detect")
                continue
            detected_first = detected_first or detected
            out: ChainResult = self.chain.translate(blk.src, src_lang, dst_lang, context)
            attempts.extend(out.attempts or [])
            if out.result is None or not out.result.text.strip():
                errors.extend(out.errors or ["empty result"])
                continue
            blk.dst = preserve_casing(blk.src, out.result.text, dst_lang)
            prov = prov or out.result.provider
            translated_blocks.append(blk)

        base.timings["translate"] = _ms(t1)
        base.timings["total"] = _ms(t0)
        base.attempts = attempts
        base.detected_lang = detected_first
        if not translated_blocks:
            base.error = "All translators failed:\n" + "\n".join(errors)
            return base

        base.blocks = [b.to_dict(include_patch=True) for b in translated_blocks]
        base.dst = "\n".join(b.dst for b in translated_blocks)
        base.provider = prov
        self._last = (joined_src, base.dst, prov)
        return base

    def run(self, image, context: list[str] | None = None, *,
            capture_backend: str = "", capture_ms: int = 0,
            on_stage=None) -> PipelineResult:
        t0 = time.perf_counter()
        if not isinstance(image, (bytes, bytearray)) and not isinstance(image, RawFrame):
            try:
                image = coerce_raw_frame(image)
            except Exception:
                pass
        timings = {"capture": int(capture_ms)}
        if on_stage:
            on_stage("ocr")
        res = self._ocr_single(image)
        timings["ocr"] = _ms(t0)
        for stage, ms in (res.stage_ms or {}).items():
            timings[f"ocr_{stage}"] = round(ms)
        base = PipelineResult(
            src=res.text, ocr_engine=res.engine, confidence=res.confidence,
            boxes=list(res.boxes), capture_backend=capture_backend,
            timings=timings, png=b"" if not isinstance(image, (bytes, bytearray)) else image,
            raw_frame=None if isinstance(image, (bytes, bytearray)) else image,
        )
        base.capture_width, base.capture_height = _image_size(image)
        if not res.text:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base
        if (self._inplace_enabled() and getattr(res, "raw_lines", None)
                and res.boxes and len(res.raw_lines) == len(res.boxes)):
            return self._run_inplace_blocks(
                image, list(res.raw_lines), list(res.boxes), base, context, t0, on_stage=on_stage
            )
        return self._translate_cleaned(res.text, base, context, t0, on_stage=on_stage)

    def run_oneshot(self, image, context: list[str] | None = None, *,
                    capture_backend: str = "image", capture_ms: int = 0,
                    on_stage=None) -> PipelineResult:
        """Run the shared OCR+translation path without polluting dedup state.

        One-shot screen crops and dropped/opened images must translate even
        when the text matches the last live capture, and must leave the
        live capture's ``_last`` dedup memory untouched afterwards.
        """
        saved = self._last
        self._last = None
        try:
            return self.run(
                image, context, capture_backend=capture_backend,
                capture_ms=capture_ms, on_stage=on_stage)
        finally:
            self._last = saved

    def run_all(self, images: list, context: list[str] | None = None, *,
                capture_backend: str = "", capture_ms: int = 0,
                on_stage=None) -> PipelineResult:
        """Multi-region: OCR every region, join source lines, dedup & translate once."""
        if not images:
            return PipelineResult(skipped=True, timings={"total": 0})
        normalized: list = []
        for image in images:
            if not isinstance(image, (bytes, bytearray)) and not isinstance(image, RawFrame):
                try:
                    image = coerce_raw_frame(image)
                except Exception:
                    pass
            normalized.append(image)
        images = normalized
        if len(images) == 1:
            return self.run(images[0], context, capture_backend=capture_backend,
                            capture_ms=capture_ms, on_stage=on_stage)
        t0 = time.perf_counter()
        timings: dict = {"capture": int(capture_ms)}
        if on_stage:
            on_stage("ocr")
        srcs: list[tuple[int, str]] = []
        boxes: list = []
        eng = ""
        conf = 0.0
        first_image = images[0]
        for idx, image in enumerate(images):
            res = self._ocr_single(image)
            for stage, ms in (res.stage_ms or {}).items():
                key = f"ocr_{stage}"
                timings[key] = int(timings.get(key, 0)) + round(ms)
            if not res.text:
                continue
            # Keep the original capture index so Region N diagnostics point at
            # the actual capture even when an earlier region had no OCR text.
            srcs.append((idx, res.text))
            eng = eng or res.engine
            conf = max(conf, float(res.confidence or 0.0))
            # Only boxes from the primary capture match the preview dimensions.
            if idx == 0:
                boxes.extend(list(res.boxes or []))
        timings["ocr"] = _ms(t0)
        joined_src = "\n".join(text for _index, text in srcs)
        cw, ch = _image_size(first_image)
        base = PipelineResult(
            src=joined_src, ocr_engine=eng, confidence=conf,
            boxes=boxes, capture_backend=capture_backend,
            capture_width=cw, capture_height=ch,
            timings=timings,
            png=b"" if not isinstance(first_image, (bytes, bytearray)) else first_image,
            raw_frame=None if isinstance(first_image, (bytes, bytearray)) else first_image,
        )
        if not joined_src:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base
        # Check the edit-distance gate ONCE on the combined multi-region text
        # (never per-region, which compared region 2 against region 1).
        if self._duplicate_text(joined_src):
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base
        if on_stage:
            on_stage("translate")
        t1 = time.perf_counter()
        dst_lang = (self.cfg.dst_for(self.profile) or "").strip()
        if not dst_lang:
            base.error = "No target language set — select a target language in the header or Settings → Translation"
            base.timings["total"] = _ms(t0)
            return base
        dsts: list[str] = []
        attempts: list[TranslationAttempt] = []
        errors: list[str] = []
        partial_errors: list[str] = []
        translated = 0
        prov = ""
        detected_first = ""
        for image_index, src_part in srcs:
            src_lang, detected = self.cfg.resolve_src_lang(self.profile, src_part)
            if not src_lang:
                message = "No source language set — select a source language or enable Auto-detect"
                errors.append(message)
                partial_errors.append(f"Region {image_index + 1}: {message}")
                dsts.append(src_part)
                continue
            detected_first = detected_first or detected
            out: ChainResult = self.chain.translate(src_part, src_lang, dst_lang, context)
            attempts.extend(out.attempts or [])
            if out.result is None or not out.result.text.strip():
                region_errors = [
                    str(err) for err in (out.errors or ["empty result"])
                ]
                errors.extend(region_errors)
                for err in region_errors:
                    partial_errors.append(f"Region {image_index + 1}: {err}")
                dsts.append(src_part)
                continue
            dsts.append(out.result.text)
            translated += 1
            prov = prov or out.result.provider
        base.timings["translate"] = _ms(t1)
        base.timings["total"] = _ms(t0)
        base.attempts = attempts
        base.detected_lang = detected_first
        if translated == 0:
            base.error = "All translators failed:\n" + "\n".join(errors)
            return base
        joined_dst = "\n".join(dsts)
        base.dst = joined_dst
        base.provider = prov
        if partial_errors:
            base.partial_errors = partial_errors
            # Do not commit the dedup memory while any region failed: the next
            # identical frame must retry the failed region instead of skipping.
        else:
            self._last = (joined_src, joined_dst, prov)
        return base

    def _duplicate_text(self, text: str) -> bool:
        """True when `text` is within ocr_text_diff edits of the last
        committed line (Luna's OCR text gate). 0 disables; a fresh Start
        clears `_last` via resetTranslationState so the first line always
        commits."""
        try:
            diff = self.cfg.text_diff_for(self.profile)
        except Exception:
            return False
        if diff <= 0 or self._last is None:
            return False
        last_src = self._last[0]
        if not last_src:
            return False
        try:
            return levenshtein_distance(text, last_src) < diff
        except Exception:
            return False


def _grab_png(profile: Profile, portal=None) -> bytes | None:
    """Backward-compatible helper used by older callers/CLI paths."""
    frame = None
    if portal is not None and getattr(portal, "stream", None) is not None:
        try:
            frame = portal.frame()
        except Exception:
            frame = None
    res = CaptureService().grab(profile, frame)
    return res.png if res else None
