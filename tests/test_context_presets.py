from pathlib import Path

from crescent.context_presets import (
    TEMPLATES_DIR,
    get_context_preset,
    list_context_presets,
)
from crescent.translate.ollama import format_glossary_hint


def test_context_presets_are_markdown_templates():
    files = sorted(Path(TEMPLATES_DIR).glob("*.md"))
    presets = list_context_presets()
    assert len(presets) == len(files) >= 6
    ids = [p["id"] for p in presets]
    assert len(ids) == len(set(ids))
    assert "ace_attorney" in ids
    assert "pyproject" not in {p.stem for p in files}

    for p in presets:
        assert p["id"].strip()
        assert p["name"].strip()
        assert "\n" in p["context"]
        assert len(p["context"]) >= 180
        assert "glossary" not in p

    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    assert "context_templates/*.md" in pyproject.read_text(encoding="utf-8")


def test_ace_attorney_special_preset_content():
    aa = get_context_preset("ace_attorney")
    assert aa is not None
    assert aa["name"] == "Ace Attorney"
    assert "Gyakuten Saiban" in aa["context"]
    assert "cross-examinations" in aa["context"]
    assert "contradictions" in aa["context"]
    assert get_context_preset("does_not_exist") is None


def test_ace_attorney_template_matches_markdown_source():
    raw = (Path(TEMPLATES_DIR) / "ace_attorney.md").read_text(encoding="utf-8")
    aa = get_context_preset("ace_attorney")
    assert aa is not None
    assert raw.startswith("# Ace Attorney\n\n")
    assert raw.split("\n\n", 1)[1].strip() == aa["context"]


def test_multiline_context_formatting_in_prompt():
    aa = get_context_preset("ace_attorney")
    assert aa is not None
    hint = format_glossary_hint([], aa["context"])
    assert hint.startswith("Context:\nGame: Ace Attorney")
    assert format_glossary_hint([], "Single line") == "Context: Single line\n"


def test_apply_context_preset_preserves_existing_glossary(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    try:
        ctrl.settings.setValue("glossary_text", "カスタム = Custom")
        ctrl.profileEditor.setValue("glossary_text", "固有 = Unique")

        ctrl.applyContextPreset("ace_attorney", "settings")
        assert ctrl.settings.values["game_context_enabled"] is True
        assert "Ace Attorney" in ctrl.settings.values["game_context"]
        assert ctrl.settings.values["glossary_text"] == "カスタム = Custom"

        ctrl.applyContextPreset("ace_attorney", "profile")
        assert ctrl.profileEditor.values["game_context_enabled"] is True
        assert "Ace Attorney" in ctrl.profileEditor.values["game_context"]
        assert ctrl.profileEditor.values["glossary_text"] == "固有 = Unique"
    finally:
        ctrl.shutdown()
