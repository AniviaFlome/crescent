"""Structure-preserving file translation tests for every supported format."""
from __future__ import annotations

import json

import pytest

from crescent.textio.filetrans import (
    entry_locators,
    iter_file_texts,
    parse_file,
    write_translated,
)


def _tr(pairs):
    return [(k, f"TR[{k}]:{t}") for k, t in pairs]


def test_txt_preserves_crlf_blank_lines_indent_and_trailing_newline(tmp_path):
    p = tmp_path / "notes.txt"
    original = "  Hello world\r\n\r\nSecond line\r\n"
    p.write_text(original, encoding="utf-8", newline="")
    pairs = iter_file_texts(p)
    assert pairs == [("0", "Hello world"), ("2", "Second line")]
    out = write_translated(p, _tr(pairs))
    assert out == tmp_path / "luna_notes.txt"
    assert out.read_bytes().decode("utf-8") == (
        "  TR[0]:Hello world\r\n\r\nTR[2]:Second line\r\n"
    )


def test_txt_render_scales_linearly_for_large_files(tmp_path):
    import time

    p = tmp_path / "large.txt"
    lines = [f"line {i}" for i in range(20_000)]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    doc = parse_file(p)
    assert len(doc.entries) == 20_000
    translations = {e.key: f"L{e.key}" for e in doc.entries}
    started = time.perf_counter()
    rendered = doc.render(translations)
    elapsed = time.perf_counter() - started
    out_lines = rendered.splitlines()
    assert len(out_lines) == 20_000
    assert out_lines[0] == "L0" and out_lines[-1] == "L19999"
    # The previous per-line scan of slots was O(n^2) (~8 s at 20k lines).
    assert elapsed < 2.0


def test_markdown_preserves_frontmatter_prefixes_and_code_fences(tmp_path):
    p = tmp_path / "guide.md"
    original = (
        "---\n"
        "title: Game\n"
        "---\n"
        "# Heading one\n"
        "- Bullet item\n"
        "1. Numbered item\n"
        "> Quoted line\n"
        "```python\n"
        "print('do not translate')\n"
        "```\n"
        "Plain paragraph\n"
    )
    p.write_text(original, encoding="utf-8")
    pairs = iter_file_texts(p)
    texts = [t for _, t in pairs]
    assert "Heading one" in texts and "Bullet item" in texts
    assert "print('do not translate')" not in texts
    assert "title: Game" not in texts
    out = write_translated(p, _tr(pairs))
    rendered = out.read_text(encoding="utf-8")
    assert "---\ntitle: Game\n---\n" in rendered
    assert "# TR[3]:Heading one" in rendered
    assert "- TR[4]:Bullet item" in rendered
    assert "1. TR[5]:Numbered item" in rendered
    assert "> TR[6]:Quoted line" in rendered
    assert "```python\nprint('do not translate')\n```" in rendered
    assert "TR[10]:Plain paragraph" in rendered


def test_srt_preserves_cue_ids_timestamps_settings_and_multiline(tmp_path):
    p = tmp_path / "episode.srt"
    original = (
        "1\r\n"
        "00:00:01,000 --> 00:00:02,500 align:start position:10%\r\n"
        "Hello there\r\n"
        "\r\n"
        "2\r\n"
        "00:00:03,000 --> 00:00:05,000\r\n"
        "Line one\r\n"
        "Line two\r\n"
        "\r\n"
    )
    p.write_text(original, encoding="utf-8", newline="")
    pairs = iter_file_texts(p)
    assert [k for k, _ in pairs] == ["0", "1"]
    assert pairs[0][1] == "Hello there"
    assert pairs[1][1] == "Line one\nLine two"
    assert entry_locators(p) == {"0": "cue 1", "1": "cue 2"}
    rendered = parse_file(p).render({"0": "Bonjour", "1": "Première\nDeuxième"})
    assert "1\r\n00:00:01,000 --> 00:00:02,500 align:start position:10%\r\nBonjour\r\n" in rendered
    assert "2\r\n00:00:03,000 --> 00:00:05,000\r\nPremière\r\nDeuxième\r\n" in rendered
    out = write_translated(p, _tr(pairs))
    assert out.name == "luna_episode.srt"
    saved = out.read_bytes().decode("utf-8")
    assert "00:00:01,000 --> 00:00:02,500 align:start position:10%" in saved
    assert "00:00:03,000 --> 00:00:05,000" in saved


def test_vtt_preserves_header_note_cue_ids_and_settings(tmp_path):
    p = tmp_path / "sub.vtt"
    original = (
        "WEBVTT - demo\n"
        "\n"
        "NOTE this is a comment\n"
        "not a cue\n"
        "\n"
        "intro\n"
        "00:00:01.000 --> 00:00:02.000 line:90% align:start\n"
        "Welcome\n"
        "\n"
        "00:00:03.000 --> 00:00:04.000\n"
        "Second cue\n"
    )
    p.write_text(original, encoding="utf-8")
    pairs = iter_file_texts(p)
    assert pairs == [("0", "Welcome"), ("1", "Second cue")]
    rendered = parse_file(p).render({"0": "Bienvenue"})
    assert rendered.startswith("WEBVTT - demo\n\nNOTE this is a comment\nnot a cue\n")
    assert "intro\n00:00:01.000 --> 00:00:02.000 line:90% align:start\nBienvenue\n" in rendered
    assert "00:00:03.000 --> 00:00:04.000\nSecond cue\n" in rendered


def test_lrc_preserves_metadata_and_time_tags(tmp_path):
    p = tmp_path / "song.lrc"
    original = "[ar:Artist]\n[ti:Song]\n[00:01.00][00:31.50]Hello world\n[00:05.25]Second line\n"
    p.write_text(original, encoding="utf-8")
    pairs = iter_file_texts(p)
    assert [t for _, t in pairs] == ["Hello world", "Second line"]
    rendered = parse_file(p).render({"2": "Bonjour le monde", "3": "Deuxième ligne"})
    assert "[ar:Artist]\n[ti:Song]\n" in rendered
    assert "[00:01.00][00:31.50]Bonjour le monde\n" in rendered
    assert "[00:05.25]Deuxième ligne\n" in rendered


def test_lrc_multiline_translation_stays_on_timestamped_line(tmp_path):
    p = tmp_path / "song.lrc"
    original = "[ar:Artist]\n[00:01.00][00:31.50]Hello world\n[00:05.25]Second line\n"
    p.write_text(original, encoding="utf-8")
    rendered = parse_file(p).render({
        "1": "Bonjour\nle monde",
        "2": "Deuxième\r\nligne",
    })
    assert rendered == (
        "[ar:Artist]\n"
        "[00:01.00][00:31.50]Bonjour le monde\n"
        "[00:05.25]Deuxième ligne\n"
    )


def test_lrc_translates_untagged_lyric_lines_without_dropping(tmp_path):
    p = tmp_path / "song.lrc"
    p.write_text(
        "[ar:Artist]\n"
        "[00:01.00]Timed line\n"
        "Untagged continuation\n"
        "  Indented lyric  \n",
        encoding="utf-8",
    )
    pairs = iter_file_texts(p)
    assert pairs == [
        ("1", "Timed line"),
        ("2", "Untagged continuation"),
        ("3", "Indented lyric"),
    ]
    rendered = parse_file(p).render({
        "1": "Ligne minutée",
        "2": "Suite sans minute",
        "3": "Parole indentée",
    })
    assert rendered == (
        "[ar:Artist]\n"
        "[00:01.00]Ligne minutée\n"
        "Suite sans minute\n"
        "  Parole indentée  \n"
    )


def test_ass_preserves_script_styles_events_fields_and_newlines(tmp_path):
    p = tmp_path / "dialogue.ass"
    original = (
        "[Script Info]\n"
        "Title: Demo, with comma\n"
        "ScriptType: v4.00+\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize\n"
        "Style: Default,Arial,20\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Hello, world\\NSecond line\n"
        "Comment: 0,0:00:04.00,0:00:05.00,Default,,0,0,0,,Ignored comment\n"
    )
    p.write_text(original, encoding="utf-8")
    pairs = iter_file_texts(p)
    assert pairs == [("0", "Hello, world\nSecond line")]
    rendered = parse_file(p).render({"0": "Bonjour, monde\\NDeuxième"})
    assert "[Script Info]\nTitle: Demo, with comma\nScriptType: v4.00+\n" in rendered
    assert "Style: Default,Arial,20\n" in rendered
    assert "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Bonjour, monde\\NDeuxième\n" in rendered
    assert "Comment: 0,0:00:04.00,0:00:05.00,Default,,0,0,0,,Ignored comment\n" in rendered


def test_json_preserves_shape_types_order_and_indentation(tmp_path):
    p = tmp_path / "strings.json"
    data = {
        "title": "Hello",
        "nested": {"count": 3, "label": "World", "items": ["One", "Two"]},
        "flag": True,
        "list": ["Alpha", {"deep": "Beta"}],
    }
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pairs = iter_file_texts(p)
    keys = [k for k, _ in pairs]
    assert "title" in keys and "nested.label" in keys and "nested.items.0" in keys
    assert "list.1.deep" in keys
    mapping = {
        "title": "Titre", "nested.label": "Monde",
        "nested.items.0": "Un", "nested.items.1": "Deux",
        "list.0": "Alpha!", "list.1.deep": "Bêta",
    }
    rendered = parse_file(p).render(mapping)
    out = json.loads(rendered)
    assert out["title"] == "Titre"
    assert out["nested"] == {"count": 3, "label": "Monde", "items": ["Un", "Deux"]}
    assert out["flag"] is True
    assert out["list"] == ["Alpha!", {"deep": "Bêta"}]
    assert list(out.keys()) == ["title", "nested", "flag", "list"]
    assert "\n  \"title\"" in rendered and rendered.endswith("\n")
    written = write_translated(p, list(mapping.items()))
    assert written.name == "ts_strings.json"
    assert json.loads(written.read_text(encoding="utf-8"))["nested"]["label"] == "Monde"


def test_write_translated_commit_cancel_leaves_destination_and_no_temp(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("hello\n", encoding="utf-8")
    dest = tmp_path / "luna_a.txt"
    dest.write_text("existing\n", encoding="utf-8")
    before = sorted(x.name for x in tmp_path.iterdir())
    result = write_translated(p, [("0", "bonjour")], commit=lambda _t, _d: False)
    assert result is None
    assert dest.read_text(encoding="utf-8") == "existing\n"
    assert sorted(x.name for x in tmp_path.iterdir()) == before


def test_invalid_json_raises_without_output(tmp_path):
    p = tmp_path / "broken.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        write_translated(p, [])
    assert not (tmp_path / "ts_broken.json").exists()
