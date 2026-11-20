"""AppConfig / Profile persistence and migration."""
import json

import pytest

from crescent import config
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
    assert cfg.theme == "graphite"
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
    assert cfg.theme == "graphite"        # non-string keeps the default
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
    assert profile.region.as_tuple() == (0, 0, 0, 0)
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


def test_interval_clamped_to_the_spinner_range(cfg_dir):
    """The UI spinners only offer 200..5000 ms; hand-edited values
    outside that range (e.g. a profile saved with 60000) made Start feel
    dead — one forced pass, then a minute of silence per tick."""
    cfg = AppConfig(src_lang="Japanese", dst_lang="English", interval_ms=600)
    assert cfg.interval_for(Profile(name="slow", interval_ms=60000)) == 5000
    assert cfg.interval_for(Profile(name="neg", interval_ms=-5)) == 200
    assert cfg.interval_for(Profile(name="inherit", interval_ms=0)) == 600
    assert cfg.interval_for(Profile(name="fine", interval_ms=250)) == 250


def test_profile_list_names(cfg_dir):
    assert Profile.list_names() == ["default"]
    Profile(name="beta").save()
    Profile(name="alpha").save()
    assert Profile.list_names() == ["alpha", "beta"]


# -- OCR trigger mode (periodic vs image_update) ---------------------------

def test_ocr_trigger_defaults_keep_periodic_behavior(cfg_dir):
    cfg = AppConfig()
    p = Profile(name="default")
    assert cfg.auto_mode_for(p) == "periodic"
    assert cfg.fast_tick_for(p) == 200
    assert cfg.stability_for(p) == 0.98
    assert cfg.consistency_for(p) == 0.97


def test_profile_overrides_ocr_trigger(cfg_dir):
    cfg = AppConfig(ocr_auto_mode="image_update", fast_tick_ms=150,
                    image_stability_threshold=0.9,
                    image_consistency_threshold=0.8)
    p = Profile(name="game", ocr_auto_mode="periodic", fast_tick_ms=300,
                image_stability_threshold=0.95,
                image_consistency_threshold=0.6)
    assert cfg.auto_mode_for(p) == "periodic"       # profile wins
    assert cfg.fast_tick_for(p) == 300
    assert cfg.stability_for(p) == 0.95
    assert cfg.consistency_for(p) == 0.6
    inherited = Profile(name="other")
    assert cfg.auto_mode_for(inherited) == "image_update"
    assert cfg.fast_tick_for(inherited) == 150


def test_bad_ocr_trigger_values_fall_back(cfg_dir):
    cfg = AppConfig(ocr_auto_mode="nonsense", fast_tick_ms=5,
                    image_stability_threshold=7.0,
                    image_consistency_threshold="x")
    p = Profile(name="p")
    assert cfg.auto_mode_for(p) == "periodic"
    assert cfg.fast_tick_for(p) == 100            # clamped low bound
    assert cfg.stability_for(p) == 1.0            # clamped high bound
    assert cfg.consistency_for(p) == 0.97         # garbage -> default


def test_ocr_trigger_roundtrips_through_disk(cfg_dir):
    cfg = AppConfig(ocr_auto_mode="image_update", fast_tick_ms=150,
                    image_stability_threshold=0.9,
                    image_consistency_threshold=0.8)
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.ocr_auto_mode == "image_update"
    assert loaded.fast_tick_ms == 150
    assert loaded.image_stability_threshold == 0.9
    assert loaded.image_consistency_threshold == 0.8

    p = Profile(name="game", ocr_auto_mode="image_update", fast_tick_ms=250,
                image_stability_threshold=0.93,
                image_consistency_threshold=0.87)
    p.save()
    again = Profile.load("game")
    assert again.ocr_auto_mode == "image_update"
    assert again.fast_tick_ms == 250
    assert again.image_stability_threshold == 0.93
    assert again.image_consistency_threshold == 0.87


def test_profile_editor_shows_defaults_and_only_overrides(qapp):
    """The profile UI shows applied values; only explicit edits are overrides."""
    from crescent.ui.editors import ProfileEditor

    cfg = AppConfig(src_lang="Japanese", dst_lang="English", interval_ms=600,
                    overlay_max_lines=4, overlay_show_edges=False)
    editor = ProfileEditor(Profile(name="p"), cfg)

    assert editor.effectiveValues["src_lang"] == "Japanese"
    assert editor.effectiveValues["interval_ms"] == 600
    assert editor.effectiveValues["overlay_max_lines"] == 4
    assert editor.effectiveValues["overlay_show_edges"] is False
    assert not editor.overrides["src_lang"]
    assert not editor.overrides["interval_ms"]

    editor.setValue("src_lang", "English")
    editor.setValue("interval_ms", 900)
    editor.setValue("overlay_show_edges", True)

    assert editor.effectiveValues["src_lang"] == "English"
    assert editor.effectiveValues["interval_ms"] == 900
    assert editor.effectiveValues["overlay_show_edges"] is True
    assert editor.overrides["src_lang"]
    assert editor.overrides["interval_ms"]
    assert editor.overrides["overlay_show_edges"]

    editor.resetValue("src_lang")
    editor.resetValue("interval_ms")
    editor.resetValue("overlay_show_edges")

    assert editor.effectiveValues["src_lang"] == "Japanese"
    assert editor.effectiveValues["interval_ms"] == 600
    assert editor.effectiveValues["overlay_show_edges"] is False
    assert not editor.overrides["src_lang"]
    assert not editor.overrides["interval_ms"]


def test_profile_editor_clamps_interval_into_spinner_range(qapp, cfg_dir):
    """Saving keeps 0 = inherit-global, and pins anything else into the
    200..5000 contract the spinners offer, so a stale profile can never
    freeze continuous translation again."""
    from crescent.ui.editors import ProfileEditor

    cfg = AppConfig(src_lang="Japanese", dst_lang="English", interval_ms=600)
    profile = Profile(name="p", interval_ms=60000)  # legacy hand-edited value
    editor = ProfileEditor(profile, cfg)

    editor.setValue("interval_ms", 60000)
    editor.save()
    assert profile.interval_ms == 5000

    editor.setValue("interval_ms", 10)
    editor.save()
    assert profile.interval_ms == 200

    editor.setValue("interval_ms", 0)
    editor.save()
    assert profile.interval_ms == 0  # inherit the global interval


def test_api_keys_are_encrypted_at_rest_and_roundtrip(cfg_dir):
    pytest.importorskip("cryptography")
    cfg = AppConfig(deepl_api_key="dk-secret-value",
                    openai_api_key="sk-secret-value",
                    ollama_host="http://127.0.0.1:11434")
    cfg.save()

    raw = json.loads((cfg_dir / "config.json").read_text(encoding="utf-8"))
    for field in ("deepl_api_key", "openai_api_key"):
        assert raw[field].startswith("enc:v1:"), field
        assert "secret-value" not in raw[field], field
    # Non-secret settings stay readable.
    assert raw["ollama_host"] == "http://127.0.0.1:11434"
    assert (cfg_dir / "secret.key").exists()
    assert (cfg_dir / "secret.key").stat().st_mode & 0o077 == 0

    loaded = AppConfig.load()
    assert loaded.deepl_api_key == "dk-secret-value"
    assert loaded.openai_api_key == "sk-secret-value"


def test_plaintext_api_keys_from_older_configs_still_load(cfg_dir):
    (cfg_dir / "config.json").write_text(
        json.dumps({"deepl_api_key": "legacy-plain-key"}), encoding="utf-8")
    assert AppConfig.load().deepl_api_key == "legacy-plain-key"


def test_encrypted_key_without_key_file_fails_soft(cfg_dir):
    pytest.importorskip("cryptography")
    AppConfig(deepl_api_key="gone").save()
    (cfg_dir / "secret.key").unlink()
    # Losing the key must not crash startup or expose the ciphertext.
    assert AppConfig.load().deepl_api_key == ""


def test_in_app_hotkeys_roundtrip(cfg_dir):
    cfg = AppConfig(hotkey_capture="Ctrl+Shift+O", hotkey_palette="")
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.hotkey_capture == "Ctrl+Shift+O"
    assert loaded.hotkey_palette == ""
    assert loaded.hotkey_minimize == "Ctrl+M"
    assert AppConfig().hotkey_pause == "F9"


def test_close_to_tray_defaults_off_and_roundtrips(cfg_dir):
    assert AppConfig().close_to_tray is False
    AppConfig(close_to_tray=True).save()
    assert AppConfig.load().close_to_tray is True
