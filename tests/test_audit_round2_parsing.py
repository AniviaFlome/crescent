"""Regression tests for audit round 2 parsing/redaction fixes."""
from __future__ import annotations

from crescent.logging_setup import _redact_text
from crescent.textio.filetrans import iter_file_texts, parse_file

# ---------------------------------------------------------------------------
# BUG-003: secret redaction ordering
# ---------------------------------------------------------------------------

def test_redact_text_overlapping_secrets_redacts_fully_in_both_orders():
    text = "before secret-token-123456 after"
    secrets_a = ["secret-token", "secret-token-123456"]
    secrets_b = list(reversed(secrets_a))
    for secrets in (secrets_a, secrets_b):
        assert _redact_text(text, secrets) == "before [REDACTED] after"


def test_redact_text_nested_and_duplicate_secrets_deduplicated():
    secrets = [
        "secret-token",
        "secret-token-123456",
        "secret-token",
        "secret-token-123456",
        "tok",
    ]
    out = _redact_text("tok secret-token-123456 tail secret-token", secrets)
    # The 3-char secret is below the minimum redaction length; the longer
    # overlapping secrets are both fully replaced despite duplicates.
    assert out == "tok [REDACTED] tail [REDACTED]"


def test_redact_text_keeps_regex_pattern_redaction_and_plain_text():
    token = "tok" + "en-value-1234567890"
    header = "Authorization: " + "Bea" + "rer " + token
    assert token not in _redact_text(header)
    assert "topsecret" not in _redact_text("api_key=topsecret")
    url = "https://example.test/path?key=urlsecret123&lang=en"
    redacted_url = _redact_text(url)
    assert "urlsecret123" not in redacted_url
    assert "lang=en" in redacted_url
    assert _redact_text("unrelated plain text") == "unrelated plain text"


def test_redact_text_non_string_unchanged():
    marker = object()
    assert _redact_text(None) is None
    assert _redact_text(12345) == 12345
    assert _redact_text(marker) is marker


# ---------------------------------------------------------------------------
# BUG-006: Markdown front matter and fence tracking
# ---------------------------------------------------------------------------

def _write_md(tmp_path, content: str):
    path = tmp_path / "doc.md"
    path.write_text(content, encoding="utf-8")
    return path


def test_markdown_unclosed_leading_rule_does_not_hide_document(tmp_path):
    path = _write_md(
        tmp_path,
        "---\n"
        "First paragraph.\n"
        "\n"
        "Second paragraph.\n",
    )
    pairs = iter_file_texts(path)
    assert [text for _, text in pairs] == ["First paragraph.", "Second paragraph."]
    rendered = parse_file(path).render({k: f"TR:{v}" for k, v in pairs})
    assert rendered == (
        "---\n"
        "TR:First paragraph.\n"
        "\n"
        "TR:Second paragraph.\n"
    )


def test_markdown_closed_frontmatter_stays_skipped(tmp_path):
    path = _write_md(
        tmp_path,
        "---\n"
        "title: Game\n"
        "tags:\n"
        "  - rpg\n"
        "---\n"
        "# Heading\n"
        "\n"
        "Body text\n",
    )
    pairs = iter_file_texts(path)
    texts = [text for _, text in pairs]
    assert "title: Game" not in texts
    assert "tags:" not in texts
    assert "rpg" not in texts
    assert texts == ["Heading", "Body text"]
    rendered = parse_file(path).render({k: f"TR:{v}" for k, v in pairs})
    assert rendered.startswith("---\ntitle: Game\ntags:\n  - rpg\n---\n")
    assert "# TR:Heading" in rendered
    assert "TR:Body text" in rendered


def test_markdown_existing_headings_bullets_and_fences_still_work(tmp_path):
    path = _write_md(
        tmp_path,
        "# Title\n"
        "- Bullet\n"
        "> Quote\n"
        "```python\n"
        "print('keep')\n"
        "```\n"
        "After fence\n",
    )
    pairs = iter_file_texts(path)
    assert [text for _, text in pairs] == ["Title", "Bullet", "Quote", "After fence"]
    rendered = parse_file(path).render({k: f"TR:{v}" for k, v in pairs})
    assert "# TR:Title" in rendered
    assert "- TR:Bullet" in rendered
    assert "> TR:Quote" in rendered
    assert "```python\nprint('keep')\n```" in rendered
    assert "TR:After fence" in rendered


def test_markdown_longer_fence_not_closed_by_shorter_fence(tmp_path):
    path = _write_md(
        tmp_path,
        "````md\n"
        "```\n"
        "inside code\n"
        "````\n"
        "Outside text\n",
    )
    pairs = iter_file_texts(path)
    assert [text for _, text in pairs] == ["Outside text"]
    rendered = parse_file(path).render({k: f"TR:{v}" for k, v in pairs})
    assert rendered == (
        "````md\n"
        "```\n"
        "inside code\n"
        "````\n"
        "TR:Outside text\n"
    )


def test_markdown_mismatched_fence_character_does_not_close(tmp_path):
    path = _write_md(
        tmp_path,
        "`````\n"
        "````\n"
        "~~~\n"
        "still inside\n"
        "`````\n"
        "Outside text\n",
    )
    pairs = iter_file_texts(path)
    assert [text for _, text in pairs] == ["Outside text"]
    rendered = parse_file(path).render({k: f"TR:{v}" for k, v in pairs})
    assert "still inside" in rendered
    assert "TR:Outside text" in rendered


# ---------------------------------------------------------------------------
# WebVTT cue identifiers beginning with metadata keywords
# ---------------------------------------------------------------------------

def test_vtt_cue_identifiers_with_metadata_prefixes_stay_cues(tmp_path):
    path = tmp_path / "sub.vtt"
    path.write_text(
        "WEBVTT\n"
        "\n"
        "NOTES\n"
        "00:00:01.000 --> 00:00:02.000\n"
        "First cue\n"
        "\n"
        "NOTE real comment\n"
        "not a cue\n"
        "\n"
        "STYLEHINT\n"
        "00:00:03.000 --> 00:00:04.000\n"
        "Second cue\n"
        "\n"
        "REGIONAL\n"
        "00:00:05.000 --> 00:00:06.000\n"
        "Third cue\n",
        encoding="utf-8",
    )
    pairs = iter_file_texts(path)
    assert [text for _, text in pairs] == ["First cue", "Second cue", "Third cue"]
    rendered = parse_file(path).render({pairs[0][0]: "Premier"})
    assert "NOTES\n00:00:01.000 --> 00:00:02.000\nPremier\n" in rendered
    assert "NOTE real comment\nnot a cue\n" in rendered
    assert "STYLEHINT\n00:00:03.000 --> 00:00:04.000\nSecond cue\n" in rendered
    assert "REGIONAL\n00:00:05.000 --> 00:00:06.000\nThird cue\n" in rendered
