"""Result types and shared image/timing helpers for the pipeline package."""
from __future__ import annotations

import io
import time

from ..capture.region import (
    RawFrame,
    coerce_raw_frame,
    image_size,
    image_to_png,
)
from ..translate.chain import TranslationAttempt


def _ms(t0: float) -> int:
    return max(0, int((time.perf_counter() - t0) * 1000))


class CaptureResult:
    """Captured image plus metadata.

    ``raw_frame`` carries a PNG-free frame for portal ticks; ``png`` remains
    available for callers and is encoded lazily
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
    # Portal frames are BGRx. Pillow's
    # raw "BGRX" decoder only exists for RGB targets; RGBA rejects it.
    img = Image.frombytes("RGB", (w, h), raw, "raw", "BGRX")
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=0)
    return buf.getvalue()


def _image_size(image) -> tuple[int, int]:
    return image_size(image)
