"""Tests for spatial block clustering, HUD noise filtering, and casing preservation."""
from __future__ import annotations

from crescent.inplace import (
    OverlayBlock,
    TextStyle,
    cluster_ocr_boxes,
    is_translatable_block,
    preserve_casing,
)
from crescent.ui.engine_stdio import _find_forbidden


def test_hud_noise_filter():
    assert not is_translatable_block("")
    assert not is_translatable_block("   ")
    assert not is_translatable_block("100")
    assert not is_translatable_block("100/100")
    assert not is_translatable_block("00:42")
    assert not is_translatable_block("60 FPS")
    assert not is_translatable_block("144Hz")
    assert not is_translatable_block("...")
    assert not is_translatable_block("E")

    assert is_translatable_block("Press Start")
    assert is_translatable_block("Hello, world!")
    assert is_translatable_block("剣")
    assert is_translatable_block("Merhaba")


def test_preserve_casing_english_and_turkish():
    assert preserve_casing("NEW GAME", "yeni oyun", "Turkish") == "YENİ OYUN"
    assert preserve_casing("INVENTORY", "envanter", "Turkish") == "ENVANTER"
    assert preserve_casing("OPTIONS", "options", "English") == "OPTIONS"
    assert preserve_casing("Hello there", "Merhaba orada", "Turkish") == "Merhaba orada"
    assert preserve_casing("Geralt: Winds howling.", "Rüzgar uluyor.", "Turkish") == "Geralt: Rüzgar uluyor."


def test_cluster_merges_dialogue_but_splits_buttons_and_speaker_color():
    lines = ["Geralt", "The wind is", "howling today.", "CANCEL"]
    boxes = [
        (100, 100, 90, 22),   # gold speaker name
        (100, 128, 220, 24),  # white dialogue line 1
        (100, 156, 210, 24),  # white dialogue line 2
        (600, 400, 120, 26),  # separate button far away
    ]
    colors = [
        (240, 200, 60),   # gold
        (250, 250, 250),  # white
        (248, 248, 248),  # white
        (240, 240, 240),  # white
    ]
    blocks = cluster_ocr_boxes(lines, boxes, line_colors=colors)
    assert len(blocks) == 3
    assert blocks[0].src == "Geralt"
    assert blocks[1].src == "The wind is howling today."
    assert blocks[1].line_count == 2
    assert blocks[2].src == "CANCEL"


def test_cluster_infers_center_alignment():
    lines = ["A very long centered line of text", "Short line"]
    boxes = [
        (100, 200, 400, 24),  # center = 300
        (220, 230, 160, 24),  # center = 300
    ]
    blocks = cluster_ocr_boxes(lines, boxes)
    assert len(blocks) == 1
    assert blocks[0].alignment == "center"


def test_block_serialization_strips_patch_for_stdio_safety():
    blk = OverlayBlock(
        x=10, y=20, w=200, h=30, src="Hello", dst="Merhaba",
        style=TextStyle(bg_mode="inpaint", bg_patch_b64="AAAA"),
    )
    internal = blk.to_dict(include_patch=True)
    assert internal["style"]["bg_patch_b64"] == "AAAA"
    assert _find_forbidden(internal)

    wire_safe = blk.to_dict(include_patch=False)
    assert "bg_patch_b64" not in wire_safe["style"]
    assert not _find_forbidden(wire_safe)
