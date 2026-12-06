"""TDD regression tests for Wave 4 OCR, text processing & pipeline fixes (BUG-21 to BUG-26)."""
from __future__ import annotations

import pytest


# ── BUG-21: Tesseract line-level union boxes match line count ──────────────
def test_tesseract_emits_one_union_box_per_line(tmp_path, monkeypatch):
    import subprocess

    from crescent.ocr.tesseract import TesseractEngine

    tsv_content = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t10\t20\t30\t12\t90\tHello\n"
        "5\t1\t1\t1\t1\t2\t45\t20\t35\t12\t92\tworld\n"
        "5\t1\t1\t1\t2\t1\t10\t40\t50\t12\t88\tSecond\n"
    )

    def fake_run(cmd, **kw):
        out_base = cmd[2]
        if "tsv" in cmd:
            with open(out_base + ".tsv", "w", encoding="utf-8") as f:
                f.write(tsv_content)
        else:
            with open(out_base + ".txt", "w", encoding="utf-8") as f:
                f.write("Hello world\nSecond\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/tesseract")
    monkeypatch.setattr("subprocess.run", fake_run)
    eng = TesseractEngine()
    lines, boxes, _conf = eng.recognize(b"\x89PNG\r\n\x1a\n")
    assert lines == ["Hello world", "Second"]
    assert len(boxes) == 2
    # Line 1 union box: left=10, top=20, right=80 -> width=70, height=12
    assert boxes[0] == (10.0, 20.0, 70.0, 12.0)
    assert boxes[1] == (10.0, 40.0, 50.0, 12.0)


# ── BUG-22: preserve_casing must not uppercase CJK sentences with acronyms ─
def test_preserve_casing_does_not_uppercase_cjk_with_acronym():
    from crescent.inplace import preserve_casing

    assert preserve_casing("HPが足りない", "Not enough HP", "English") == "Not enough HP"
    assert preserve_casing("GAME OVER", "game over", "English") == "GAME OVER"


# ── BUG-23: textutils & textprocess text corruption fixes ──────────────────
def test_clean_ocr_text_preserves_large_numbers():
    from crescent.textutils import clean_ocr_text

    assert clean_ocr_text("100000 gold") == "100000 gold"
    assert clean_ocr_text("Damage: 99999") == "Damage: 99999"


def test_dedup_repeat_lines_preserves_reduplicatives():
    from crescent.textprocess import TextProcessor

    tp = TextProcessor()
    assert tp.process("ドキドキ") == "ドキドキ"
    assert tp.process("わくわく") == "わくわく"
    assert tp.process("haha") == "haha"
    assert tp.process("ABCDABCD") == "ABCD"


def test_strip_html_preserves_inequalities():
    from crescent.textprocess import TextProcessor

    tp = TextProcessor()
    assert tp.process("HP < 50 and MP > 20") == "HP < 50 and MP > 20"
    assert tp.process("<b>Hello</b>") == "Hello"


# ── BUG-24: TranslatorChain.translate_all rejects empty translations ───────
def test_translate_all_rejects_empty_translation():
    from crescent.translate.base import TranslateResult
    from crescent.translate.chain import TranslatorChain

    class _EmptyT:
        name = "empty"

        def translate(self, text, src, dst, ctx):
            return TranslateResult("   ", "empty")

    class _GoodT:
        name = "good"

        def translate(self, text, src, dst, ctx):
            return TranslateResult("hello", "good")

    chain = TranslatorChain([_EmptyT(), _GoodT()], use_cache=False)
    res = chain.translate_all("こんにちは", "Japanese", "English")
    assert res.result is not None
    assert res.result.text == "hello"
    assert res.result.provider == "good"


# ── BUG-25: _translate_file raises ValueError when src lang is unset ───────
def test_translate_file_raises_when_src_lang_unset(tmp_path):
    from crescent.config import AppConfig, Profile
    from crescent.ui.worker import InputCancellation, PipelineWorker

    f = tmp_path / "sample.txt"
    f.write_text("hello\nworld\n", encoding="utf-8")
    cfg = AppConfig(src_lang="", dst_lang="English", auto_detect_lang=False)
    prof = Profile(name="default")
    cancel = InputCancellation()
    w = PipelineWorker(wayland=False)
    with pytest.raises(ValueError, match="No source language set"):
        w._translate_file(str(f), cfg, prof, chain=object(), cancel=cancel)
