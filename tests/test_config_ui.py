"""AppConfig / Profile persistence and migration."""
import json

import pytest

import crescent.config as config
from crescent.config import AppConfig, Profile, Region


@pytest.fixture
def cfg_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path / "profiles")
    return tmp_path


def test_new_ui_fields_roundtrip(cfg_dir):
    cfg = AppConfig(theme="latte", accent="teal", overlay_mode="bilingual",
                    overlay_anchor="below", overlay_max_lines=7,
                    show_ocr_boxes=False, onboarding_done=True,
                    start_minimized=True, context_lines=9)
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.theme == "latte"
    assert loaded.accent == "teal"
    assert loaded.overlay_mode == "bilingual"
    assert loaded.overlay_anchor == "below"
    assert loaded.overlay_max_lines == 7
    assert loaded.show_ocr_boxes is False
    assert loaded.onboarding_done is True
    assert loaded.start_minimized is True
    assert loaded.context_lines == 9


def test_new_configs_default_to_google(cfg_dir):
    assert AppConfig().translators == ["google"]


def test_malformed_config_falls_back_to_defaults(cfg_dir):
    (cfg_dir / "config.json").write_text("{not json", encoding="utf-8")
    cfg = AppConfig.load()
    assert cfg.theme == "mocha"
    assert cfg.translators == ["google"]


def test_non_dict_config_falls_back(cfg_dir):
    (cfg_dir / "config.json").write_text("[]", encoding="utf-8")
    assert AppConfig.load().src_lang == "Japanese"


def test_bad_types_are_ignored(cfg_dir):
    (cfg_dir / "config.json").write_text(json.dumps({
        "interval_ms": "not-a-number",
        "theme": 42,
        "translators": "google, deepl",
        "show_ocr_boxes": 0,
    }), encoding="utf-8")
    cfg = AppConfig.load()
    assert cfg.interval_ms == 600          # invalid int keeps the default
    assert cfg.theme == "mocha"            # non-string keeps the default
    assert cfg.translators == ["google", "deepl"]  # comma string -> list
    assert cfg.show_ocr_boxes is False     # truthy coercion for bools


def test_legacy_overlay_opacity_migrates(cfg_dir):
    (cfg_dir / "config.json").write_text(
        json.dumps({"overlay_opacity": 0.5}), encoding="utf-8")
    cfg = AppConfig.load()
    assert cfg.overlay_plate_opacity == pytest.approx(0.5)


def test_explicit_plate_opacity_wins_over_legacy(cfg_dir):
    (cfg_dir / "config.json").write_text(json.dumps({
        "overlay_opacity": 0.5, "overlay_plate_opacity": 0.9,
    }), encoding="utf-8")
    assert AppConfig.load().overlay_plate_opacity == pytest.approx(0.9)


def test_profile_optional_fields_roundtrip(cfg_dir):
    profile = Profile(name="game", region=Region(1, 2, 300, 100),
                      src_lang="Japanese", dst_lang="English",
                      interval_ms=450, overlay_anchor="below",
                      overlay_offset_x=-4, overlay_offset_y=8)
    profile.save()
    loaded = Profile.load("game")
    assert loaded.region.as_tuple() == (1, 2, 300, 100)
    assert loaded.interval_ms == 450
    assert loaded.overlay_anchor == "below"
    assert loaded.overlay_offset_x == -4
    assert loaded.overlay_offset_y == 8


def test_legacy_profile_without_new_fields(cfg_dir):
    (cfg_dir / "profiles").mkdir()
    (cfg_dir / "profiles" / "old.json").write_text(json.dumps({
        "name": "old", "region": {"x": 5, "y": 6, "w": 700, "h": 200},
        "src": "Japanese", "dst": "English", "interval": 300,
    }), encoding="utf-8")
    profile = Profile.load("old")
    assert profile.region.as_tuple() == (5, 6, 700, 200)
    assert profile.src_lang == ""       # inherits the global language
    assert profile.interval_ms == 0     # inherits the global interval
    assert profile.overlay_offset_x is None


def test_profile_with_bad_numbers_still_loads(cfg_dir):
    (cfg_dir / "profiles").mkdir()
    (cfg_dir / "profiles" / "bad.json").write_text(json.dumps({
        "region": {"x": "x", "y": None, "w": "wide", "h": 10},
        "interval_ms": "fast", "overlay_offset_x": "left",
    }), encoding="utf-8")
    profile = Profile.load("bad")
    assert profile.region.as_tuple() == (0, 0, 800, 200)
    assert profile.interval_ms == 0
    assert profile.overlay_offset_x is None


def test_effective_values_inherit_from_global(cfg_dir):
    cfg = AppConfig(src_lang="Japanese", dst_lang="English", interval_ms=600)
    inheriting = Profile(name="a")
    assert cfg.src_for(inheriting) == "Japanese"
    assert cfg.dst_for(inheriting) == "English"
    assert cfg.interval_for(inheriting) == 600

    override = Profile(name="b", src_lang="Korean", dst_lang="French", interval_ms=250)
    assert cfg.src_for(override) == "Korean"
    assert cfg.dst_for(override) == "French"
    assert cfg.interval_for(override) == 250


def test_profile_list_names(cfg_dir):
    assert Profile.list_names() == ["default"]
    Profile(name="beta").save()
    Profile(name="alpha").save()
    assert Profile.list_names() == ["alpha", "beta"]
