from crescent.config import AppConfig, Profile, parse_glossary
from crescent.context_presets import (
    CONTEXT_PRESETS,
    get_context_preset,
    list_context_presets,
)


def test_context_presets_structure_and_glossaries():
    presets = list_context_presets()
    assert len(presets) == len(CONTEXT_PRESETS) >= 5
    ids = [p["id"] for p in presets]
    assert len(ids) == len(set(ids))
    assert "ace_attorney" in ids

    for p in presets:
        assert p["id"].strip()
        assert p["name"].strip()
        assert p["context"].strip()
        if p["glossary"].strip():
            pairs = parse_glossary(p["glossary"])
            assert len(pairs) >= 1
            for item in pairs:
                assert item["src"] and item["dst"]


def test_ace_attorney_preset_content():
    aa = get_context_preset("ace_attorney")
    assert aa is not None
    assert aa["name"] == "Ace Attorney"
    assert "Courtroom" in aa["context"]
    pairs = {item["src"]: item["dst"] for item in parse_glossary(aa["glossary"])}
    assert pairs["成歩堂 龍一"] == "Phoenix Wright"
    assert pairs["御剣 怜侍"] == "Miles Edgeworth"
    assert pairs["異議あり！"] == "Objection!"
    assert get_context_preset("does_not_exist") is None


def test_apply_context_preset_updates_editors(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.editors import ProfileEditor, SettingsEditor

    cfg = AppConfig()
    prof = Profile(name="aa-test")
    se = SettingsEditor(cfg)
    pe = ProfileEditor(prof, cfg)

    aa = get_context_preset("ace_attorney")
    assert aa is not None

    for ed in (se, pe):
        ed.setValue("game_context_enabled", True)
        ed.setValue("game_context", aa["context"])
        ed.setValue("glossary_text", aa["glossary"])
        assert ed.values["game_context_enabled"] is True
        assert ed.values["game_context"] == aa["context"]
        assert "Phoenix Wright" in ed.values["glossary_text"]
        assert ed.dirty is True
