"""Preprocess game text for OCR: bound input size, normalize contrast.

Detection re-normalizes small images internally (RapidOCR upscales inputs
whose short side is below its limit), so blindly upscaling every capture
only multiplies the detector's work. This module therefore never upscales:
it decodes the capture PNG once, downscales oversized inputs with BILINEAR,
applies the same grayscale+autocontrast normalization as before, and hands
a numpy array straight to the engine — no PNG re-encode/decode roundtrips.
"""
from __future__ import annotations

import io

#: Hard cap on the longest side handed to detection. Detection internally
#: re-normalizes small images, so shrinking huge regions only removes work
#: (detector feature maps grow quadratically with input size).
DEFAULT_MAX_SIDE = 1280


def preprocess_array(png_bytes: bytes, max_side: int = DEFAULT_MAX_SIDE):
    """Decode PNG -> normalized RGB-stacked numpy array.

    Returns ``(array, (orig_w, orig_h))``. ``array`` is ``None`` when Pillow
    or numpy is unavailable or the bytes do not decode. The array holds the
    same grayscale+autocontrast pixels the old PNG path produced, stacked to
    3 channels (symmetric, so channel order is irrelevant downstream).
    """
    try:
        import numpy as np
        from PIL import Image, ImageOps
    except Exception:
        return None, (0, 0)
    try:
        img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        orig_w, orig_h = img.size
        limit = max(64, int(max_side or DEFAULT_MAX_SIDE))
        if max(orig_w, orig_h) > limit:
            scale = limit / max(orig_w, orig_h)
            img = img.resize((max(1, int(orig_w * scale)),
                              max(1, int(orig_h * scale))),
                             Image.BILINEAR)
        # Ace Attorney-style white text w/ black outline: keep as-is, just
        # autocontrast. Matches the previous pipeline's pixel content.
        gray = ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=1)
        arr = np.stack([np.asarray(gray)] * 3, axis=-1)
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
        return png_bytes
    try:
        from PIL import Image
        buf = io.BytesIO()
        Image.fromarray(arr[:, :, 0]).save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return png_bytes
