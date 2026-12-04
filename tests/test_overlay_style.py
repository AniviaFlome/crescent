"""Tests for pixel-level style extraction and OpenCV Telea inpainting."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw

from crescent.inplace import OverlayBlock
from crescent.overlay_style import extract_block_styles, extract_line_fg_colors


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_extract_solid_dark_box_and_gold_text():
    img = Image.new("RGB", (320, 100), (20, 24, 34))
    draw = ImageDraw.Draw(img)
    # Draw crisp gold bars simulating bold glyphs
    for i in range(6):
        x = 40 + i * 32
        draw.rectangle([x, 30, x + 16, 66], fill=(245, 205, 65))
    png = _png_bytes(img)

    colors = extract_line_fg_colors(png, [(35, 26, 200, 44)])
    assert len(colors) == 1
    assert colors[0][0] > 200 and colors[0][1] > 160 and colors[0][2] < 110

    blocks = [OverlayBlock(x=35, y=26, w=200, h=44, src="QUEST COMPLETE")]
    extract_block_styles(png, blocks, bg_mode="auto", match_font=True)
    st = blocks[0].style
    assert st.bg_mode == "solid"
    assert st.is_uppercase is True
    assert st.font_px >= 24
    # Foreground should be gold-ish
    r = int(st.fg_color[1:3], 16)
    g = int(st.fg_color[3:5], 16)
    b = int(st.fg_color[5:7], 16)
    assert r > 200 and g > 160 and b < 110


def test_extract_textured_background_triggers_inpaint_patch():
    import numpy as np

    rng = np.random.default_rng(42)
    arr = rng.integers(30, 110, size=(100, 260, 3), dtype=np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    for i in range(5):
        x = 30 + i * 36
        draw.rectangle([x, 32, x + 18, 64], fill=(250, 250, 250))
    png = _png_bytes(img)

    blocks = [OverlayBlock(x=26, y=28, w=200, h=40, src="Hello world")]
    extract_block_styles(png, blocks, bg_mode="auto", match_font=True)
    st = blocks[0].style
    assert st.bg_mode == "inpaint"
    assert len(st.bg_patch_b64) > 20

    # Explicit solid mode must not generate an inpaint patch
    blocks_solid = [OverlayBlock(x=26, y=28, w=200, h=40, src="Hello world")]
    extract_block_styles(png, blocks_solid, bg_mode="solid", match_font=False)
    assert blocks_solid[0].style.bg_mode == "solid"
    assert blocks_solid[0].style.bg_patch_b64 == ""
