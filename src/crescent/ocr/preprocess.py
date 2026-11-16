"""Preprocess game text for OCR: upscale, grayscale, outline handling."""
from __future__ import annotations


def preprocess_for_ocr(png_bytes: bytes, scale: float = 2.0) -> bytes:
    """Return processed PNG bytes. Falls back to input if Pillow missing."""
    try:
        import io
        from PIL import Image, ImageOps
    except Exception:
        return png_bytes
    try:
        img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        w, h = img.size
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        img = img.resize((nw, nh), Image.LANCZOS)
        gray = ImageOps.grayscale(img)
        # Ace Attorney white text w/ black outline: keep as-is, just autocontrast
        gray = ImageOps.autocontrast(gray, cutoff=1)
        buf = io.BytesIO()
        gray.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return png_bytes
