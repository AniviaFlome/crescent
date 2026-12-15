"""Automatic text-region detection beyond the legacy dark lower-half band."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw

from crescent.capture.region import detect_textbox, detect_textbox_candidates


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _draw_glyphs(draw, x0, y0, *, rows=2, cols=14, fg=30, gw=14, gh=18,
                 gap=8, row_gap=14):
    """Simple word-like glyph blocks (text-density without a dark plate)."""
    for r in range(rows):
        for c in range(cols):
            x = x0 + c * (gw + gap)
            y = y0 + r * (gh + row_gap)
            draw.rectangle((x, y, x + gw, y + gh), fill=fg)
    return (x0, y0, x0 + cols * (gw + gap) - gap, y0 + rows * (gh + row_gap) - row_gap)


def _overlaps(box, region) -> bool:
    x, y, w, h = box
    rx, ry, rw, rh = region
    return x < rx + rw and x + w > rx and y < ry + rh and y + h > ry


def _assert_bounds(box, w, h):
    x, y, bw, bh = box
    assert 0 <= x < w and 0 <= y < h
    assert bw > 0 and bh > 0 and x + bw <= w and y + bh <= h


def test_detect_light_panel_with_dark_glyphs():
    img = Image.new("RGB", (860, 520), (232, 234, 240))
    draw = ImageDraw.Draw(img)
    draw.rectangle((50, 300, 810, 460), fill=(205, 210, 220))
    glyphs = _draw_glyphs(draw, 80, 330, rows=2, cols=24, fg=(28, 30, 36))
    box = detect_textbox(_png(img))
    assert box is not None, "light panel text must be detected"
    assert _overlaps(box, glyphs), (box, glyphs)
    _assert_bounds(box, 860, 520)


def test_detect_light_background_text_without_plate():
    img = Image.new("L", (820, 500), 246)
    draw = ImageDraw.Draw(img)
    glyphs = _draw_glyphs(draw, 120, 350, rows=2, cols=18, fg=24)
    box = detect_textbox(_png(img))
    assert box is not None
    assert _overlaps(box, glyphs)
    _assert_bounds(box, 820, 500)


def test_detect_low_contrast_scene():
    # Light gray panel + slightly darker text (contrast ~22/255).
    img = Image.new("L", (840, 520), 190)
    draw = ImageDraw.Draw(img)
    draw.rectangle((60, 310, 780, 450), fill=176)
    glyphs = _draw_glyphs(draw, 90, 338, rows=2, cols=22, fg=150)
    box = detect_textbox(_png(img))
    assert box is not None, "low-contrast text must be detected"
    assert _overlaps(box, glyphs)
    _assert_bounds(box, 840, 520)


def test_detect_low_contrast_on_noisy_gradient():
    rng = np.random.default_rng(11)
    base = np.linspace(150, 190, 520, dtype=np.float32)[:, None]
    base = np.broadcast_to(base, (520, 840)).copy()
    base += rng.integers(-4, 5, size=base.shape)
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(img)
    glyphs = _draw_glyphs(draw, 100, 340, rows=2, cols=20, fg=120)
    box = detect_textbox(_png(img))
    assert box is not None
    assert _overlaps(box, glyphs)
    _assert_bounds(box, 840, 520)


def test_detect_bright_text_on_mid_gray():
    img = Image.new("L", (800, 500), 88)
    draw = ImageDraw.Draw(img)
    glyphs = _draw_glyphs(draw, 100, 345, rows=2, cols=18, fg=232)
    box = detect_textbox(_png(img))
    assert box is not None
    assert _overlaps(box, glyphs)
    _assert_bounds(box, 800, 500)


def test_detect_edge_text_density_in_upper_area_with_real_glyphs():
    # Actual text-like edges are allowed outside the lower half; a flat solid
    # block in the upper half is still rejected (see test_textbox / below).
    img = Image.new("L", (820, 500), 236)
    draw = ImageDraw.Draw(img)
    glyphs = _draw_glyphs(draw, 100, 90, rows=1, cols=20, fg=32)
    box = detect_textbox(_png(img))
    assert box is not None
    assert _overlaps(box, glyphs)
    _assert_bounds(box, 820, 500)


def test_detect_blank_gradient_and_noise_return_none():
    assert detect_textbox(_png(Image.new("L", (800, 480), 240))) is None
    gradient = np.linspace(30, 225, 480, dtype=np.uint8)[:, None].repeat(800, 1)
    assert detect_textbox(_png(Image.fromarray(gradient))) is None
    for seed in (1, 3, 7):
        rng = np.random.default_rng(seed)
        noise = rng.integers(0, 256, size=(480, 800), dtype=np.uint8)
        assert detect_textbox(_png(Image.fromarray(noise))) is None, seed


def test_detect_flat_outlined_shapes_are_not_text():
    # Solid rectangles/outlines have perimeter edges but no interior text
    # density, so they must not be mistaken for a textbox.
    img = Image.new("L", (800, 420), 235)
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 20, 760, 100), fill=20)
    assert detect_textbox(_png(img)) is None
    img2 = Image.new("L", (800, 420), 235)
    draw2 = ImageDraw.Draw(img2)
    draw2.rectangle((80, 260, 720, 360), outline=30, width=4)
    assert detect_textbox(_png(img2)) is None


def test_detect_cv2less_fallback_light_and_low_contrast(monkeypatch):
    import crescent.capture.region as R

    real_import = (__builtins__["__import__"] if isinstance(__builtins__, dict)
                   else __builtins__.__import__)

    def fake_import(name, *args, **kwargs):
        if name == "cv2":
            raise ImportError("no cv2")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", fake_import)
    img = Image.new("L", (820, 500), 244)
    draw = ImageDraw.Draw(img)
    glyphs = _draw_glyphs(draw, 100, 340, rows=2, cols=18, fg=28)
    box = R.detect_textbox(_png(img))
    assert box is not None
    assert _overlaps(box, glyphs)
    assert R.detect_textbox(_png(Image.new("L", (400, 300), 230))) is None


def test_detect_candidates_report_source_and_sorted_scores():
    img = Image.new("L", (800, 480), 235)
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 270, 760, 370), fill=20)
    cands = detect_textbox_candidates(_png(img))
    assert cands and cands[0]["source"] == "dark_band"
    scores = [c["score"] for c in cands]
    assert scores == sorted(scores, reverse=True)
    assert all({"box", "score", "source"} <= set(c) for c in cands)

    light = Image.new("L", (800, 480), 245)
    _draw_glyphs(ImageDraw.Draw(light), 100, 330, rows=2, cols=18, fg=25)
    cands2 = detect_textbox_candidates(_png(light))
    assert cands2 and cands2[0]["source"] == "text_density"
