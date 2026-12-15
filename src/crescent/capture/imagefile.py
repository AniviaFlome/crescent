"""Safe image-file loading for one-shot OCR translations.

Dropped/opened images are decoded off the GUI thread before entering the
shared OCR pipeline. Limits guard against huge files and decompression bombs.
"""
from __future__ import annotations

import io
from pathlib import Path

#: File extensions accepted by the image file dialog / drag-and-drop router.
IMAGE_EXTENSIONS = (
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif",
)
#: Hard limits so a bad/dropped file cannot exhaust memory on the worker.
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000


def is_image_path(path: str | Path | None) -> bool:
    try:
        return Path(str(path or "")).suffix.lower() in IMAGE_EXTENSIONS
    except Exception:
        return False


def image_bytes_to_png(data: bytes, *,
                       max_bytes: int = MAX_IMAGE_BYTES,
                       max_pixels: int = MAX_IMAGE_PIXELS) -> bytes:
    """Decode arbitrary image bytes safely and re-encode as PNG."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("Image is empty")
    if len(data) > int(max_bytes):
        raise ValueError(
            f"Image is too large (limit {int(max_bytes) // (1024 * 1024) or 1} MB)")
    try:
        from PIL import Image, ImageOps
    except Exception as exc:
        raise ValueError("Pillow is required to read image files") from exc
    try:
        with Image.open(io.BytesIO(bytes(data))) as img:
            if int(img.width) <= 0 or int(img.height) <= 0:
                raise ValueError("Image has invalid dimensions")
            if int(img.width) * int(img.height) > int(max_pixels):
                raise ValueError(
                    f"Image dimensions are too large (limit {int(max_pixels):,} pixels)")
            # verify() catches truncated/corrupt files before full decode.
            img.verify()
        with Image.open(io.BytesIO(bytes(data))) as img:
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass
            if img.mode not in ("RGB", "RGBA", "L"):
                img = img.convert("RGBA" if "transparency" in img.info else "RGB")
            out = io.BytesIO()
            img.save(out, format="PNG", compress_level=1)
            return out.getvalue()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Unsupported or corrupt image: {exc}") from exc


def load_image_file(path: str | Path, *,
                    max_bytes: int = MAX_IMAGE_BYTES,
                    max_pixels: int = MAX_IMAGE_PIXELS) -> bytes:
    """Read an image file from disk with size limits and return PNG bytes."""
    if not path:
        raise ValueError("No image path given")
    p = Path(str(path))
    if not p.is_file():
        raise FileNotFoundError(f"Image not found: {path}")
    if not is_image_path(p):
        raise ValueError(f"Unsupported image type: {p.suffix or p.name}")
    try:
        size = p.stat().st_size
    except OSError as exc:
        raise ValueError(f"Cannot read image: {exc}") from exc
    if size > int(max_bytes):
        raise ValueError(
            f"Image is too large (limit {int(max_bytes) // (1024 * 1024) or 1} MB)")
    try:
        with p.open("rb") as fh:
            data = fh.read(int(max_bytes) + 1)
    except OSError as exc:
        raise ValueError(f"Cannot read image: {exc}") from exc
    return image_bytes_to_png(data, max_bytes=max_bytes, max_pixels=max_pixels)
