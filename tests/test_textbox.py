import io

import numpy as np
from PIL import Image, ImageDraw

from crescent.capture.region import detect_textbox


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _textbox_frame(w=800, h=400, band=(40, 260, 760, 340), bg=235, fg=20):
    img = Image.new("L", (w, h), bg)
    ImageDraw.Draw(img).rectangle(band, fill=fg)
    return _png(img)


def test_detect_finds_dark_band():
    box = detect_textbox(_textbox_frame())
    assert box is not None, "dark textbox band should be detected"
    x, y, w, h = box
    # must overlap the drawn band (y 260..340) and be wide
    assert y < 340 and y + h > 260
    assert w >= 320, f"band is 720px wide, got {w}"
    assert h >= 40


def test_detect_none_on_blank_frame():
    img = Image.new("L", (800, 400), 235)
    assert detect_textbox(_png(img)) is None


def test_detect_numpy_fallback(monkeypatch):
    """Force the cv2-less path and check the same band is found."""
    import crescent.capture.region as R
    real_import = __builtins__["__import__"] if isinstance(__builtins__, dict) else __builtins__.__import__

    def fake_import(name, *a, **kw):
        if name == "cv2":
            raise ImportError("no cv2")
        return real_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", fake_import)
    box = R.detect_textbox(_textbox_frame())
    assert box is not None
    x, y, w, h = box
    assert y < 340 and y + h > 260


def test_detect_ignores_upper_half():
    """A dark band only in the top half must not be picked."""
    img = Image.new("L", (800, 400), 235)
    ImageDraw.Draw(img).rectangle((40, 20, 760, 100), fill=20)
    assert detect_textbox(_png(img)) is None


def test_detect_returns_image_relative_coords():
    """Coordinates are relative to the captured image, not the screen."""
    box = detect_textbox(_textbox_frame())
    assert box is not None
    x, y, w, h = box
    assert 0 <= x < 800 and 0 <= y < 400
    assert x + w <= 800 and y + h <= 400
