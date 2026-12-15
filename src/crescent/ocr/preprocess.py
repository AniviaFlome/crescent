"""Preprocess game text for OCR: bound input size, normalize contrast.

Detection re-normalizes small images internally (RapidOCR upscales inputs
whose short side is below its limit), so blindly upscaling every capture
only multiplies the detector's work. This module therefore never upscales:
it accepts PNG (or other encoded image) bytes as well as raw BGRx/ndarray
frames, decodes/opens once without a PNG roundtrip, downscales oversized
inputs with BILINEAR, applies the same grayscale+autocontrast normalization
as before, and hands a numpy array straight to the engine.
"""
from __future__ import annotations

import io

#: Hard cap on the longest side handed to detection. Detection internally
#: re-normalizes small images, so shrinking huge regions only removes work
#: (detector feature maps grow quadratically with input size).
DEFAULT_MAX_SIDE = 1280


def preprocess_array(image, max_side: int = DEFAULT_MAX_SIDE,
                     color_mode: str = "gray"):
    """Decode PNG/raw frame -> normalized 3-channel numpy array.

    ``image`` may be encoded PNG/image bytes, a ``RawFrame``, a portal
    ``(raw, width, height)`` tuple, a numpy array, or a PIL image.
    ``color_mode``:
    - ``"gray"`` (default): grayscale + autocontrast stacked to 3 channels.
    - ``"color"``: keep RGB channels (helps colored VN dialogue on busy
      backgrounds where grayscale merges text and background luminance).
    - ``"bright"``: keep bright pixels (white/light outlined dialogue text on
      translucent dark textboxes), suppressing dark background clutter.

    Returns ``(array, (orig_w, orig_h))``. ``array`` is ``None`` when Pillow
    or numpy is unavailable or the input does not decode.
    """
    try:
        import numpy as np
        from PIL import Image, ImageOps
    except Exception:
        return None, (0, 0)
    try:
        if isinstance(image, (bytes, bytearray, memoryview)):
            with Image.open(io.BytesIO(bytes(image))) as opened:
                img = opened.convert("RGB")
        else:
            from ..capture.region import image_to_pil
            img = image_to_pil(image)
            if img.mode != "RGB":
                img = img.convert("RGB")
        orig_w, orig_h = img.size
        limit = max(64, int(max_side or DEFAULT_MAX_SIDE))
        if max(orig_w, orig_h) > limit:
            scale = limit / max(orig_w, orig_h)
            img = img.resize((max(1, int(orig_w * scale)),
                              max(1, int(orig_h * scale))),
                             Image.BILINEAR)
        mode = (color_mode or "gray").strip().lower()
        if mode == "color":
            arr = np.asarray(ImageOps.autocontrast(img, cutoff=1))
            return arr, (int(orig_w), int(orig_h))
        gray = ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=1)
        g = np.asarray(gray)
        if mode == "bright":
            # Keep upper luminance band (white/light VN text), crush dark clutter.
            thr = max(140, int(np.percentile(g, 80)))
            g = np.where(g >= thr, g, 0).astype(np.uint8)
        arr = np.stack([g] * 3, axis=-1)
        return arr, (int(orig_w), int(orig_h))
    except Exception:
        return None, (0, 0)


def preprocess_for_ocr(png_bytes: bytes, scale: float = 2.0) -> bytes:
    """Return processed PNG bytes. Falls back to input if Pillow missing.

    ``scale`` is kept for backward compatibility and ignored: detection
    normalizes small inputs internally, so upscaling only added work.
    """
    arr, _ = preprocess_array(png_bytes)
    if arr is None:
        if isinstance(png_bytes, (bytes, bytearray)):
            return bytes(png_bytes)
        from ..capture.region import image_to_png
        return image_to_png(png_bytes) or b""
    try:
        from PIL import Image
        buf = io.BytesIO()
        Image.fromarray(arr[:, :, 0]).save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return png_bytes if isinstance(png_bytes, (bytes, bytearray)) else b""
