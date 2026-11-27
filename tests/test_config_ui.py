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
    loaded = AppConfig.load()
    assert loaded.src_lang == ""
    assert loaded.dst_lang == ""


def test_bad_types_are_ignored(cfg_dir):
    (cfg_dir / "config.json").write_text(json.dumps({
        "interval_ms": "not-a-number",
        "theme": 42,
        "translators": "google, deepl",
        "show_ocr_boxes": 0,
    }), encoding="utf-8")
    cfg = AppConfig.load()
    assert cfg.interval_ms == 1500         # invalid int keeps the default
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


def test_interval_clamped_to_luna_range(cfg_dir):
    """Luna's execution period is 0.1..100 s; hand-edited values outside
    that range clamp into the contract instead of freezing the loop."""
    cfg = AppConfig(src_lang="Japanese", dst_lang="English", interval_ms=600)
    assert cfg.interval_for(Profile(name="slow", interval_ms=60000)) == 60000
    assert cfg.interval_for(Profile(name="too-slow", interval_ms=999999)) == 100000
    assert cfg.interval_for(Profile(name="neg", interval_ms=-5)) == 100
    assert cfg.interval_for(Profile(name="inherit", interval_ms=0)) == 600
    assert cfg.interval_for(Profile(name="fine", interval_ms=250)) == 250


def test_profile_list_names(cfg_dir):
    assert Profile.list_names() == ["default"]
    Profile(name="beta").save()
    Profile(name="alpha").save()
    assert Profile.list_names() == ["alpha", "beta"]


# -- OCR trigger modes (Luna parity: period | analysis | trigger) ------------

def test_ocr_trigger_defaults_match_luna(cfg_dir):
    """New installs start in analysis (automatic change detection) with Luna's thresholds."""
    cfg = AppConfig()
    p = Profile(name="default")
    assert cfg.auto_mode_for(p) == "analysis"
    assert cfg.fast_tick_for(p) == 200
    assert cfg.stability_for(p) == 0.5
    assert cfg.consistency_for(p) == 0.95
    assert cfg.trigger_delay_for(p) == 0
    assert cfg.trigger_stable_for(p) == 0.95
    assert cfg.text_diff_for(p) == 3
    assert cfg.config_version == 2


def test_v1_config_migrates_provider_trigger_and_legacy_thresholds(cfg_dir):
    """Pre-v2 configs migrate off legacy show_provider=True, trigger w/o global hotkey,
    and old byte-MAD thresholds, while v2 configs keep explicit user choices."""
    (cfg_dir / "config.json").write_text(json.dumps({
        "overlay_show_provider": True,
        "ocr_auto_mode": "trigger",
        "global_hotkey": False,
        "image_stability_threshold": 0.98,
        "image_consistency_threshold": 0.97,
    }), encoding="utf-8")
    loaded = AppConfig.load()
    assert loaded.config_version == 2
    assert loaded.overlay_show_provider is False
    assert loaded.ocr_auto_mode == "analysis"
    assert loaded.image_stability_threshold == 0.5
    assert loaded.image_consistency_threshold == 0.95

    # v1 user who explicitly enabled global_hotkey keeps trigger mode.
    (cfg_dir / "config.json").write_text(json.dumps({
        "overlay_show_provider": True,
        "ocr_auto_mode": "trigger",
        "global_hotkey": True,
    }), encoding="utf-8")
    hotkey_cfg = AppConfig.load()
    assert hotkey_cfg.ocr_auto_mode == "trigger"
    assert hotkey_cfg.overlay_show_provider is False

    # v2 config preserves explicit opt-in back to show_provider=True and trigger mode.
    (cfg_dir / "config.json").write_text(json.dumps({
        "config_version": 2,
        "overlay_show_provider": True,
        "ocr_auto_mode": "trigger",
        "global_hotkey": False,
        "image_stability_threshold": 0.98,
        "image_consistency_threshold": 0.97,
    }), encoding="utf-8")
    v2 = AppConfig.load()
    assert v2.overlay_show_provider is True
    assert v2.ocr_auto_mode == "trigger"
    assert v2.image_stability_threshold == 0.98
    assert v2.image_consistency_threshold == 0.97


def test_legacy_mode_ids_migrate(cfg_dir):
    """periodic/image_update stay readable and canonicalize to Luna's ids."""
    cfg = AppConfig(ocr_auto_mode="periodic")
    assert cfg.auto_mode_for(Profile(name="p")) == "period"
    cfg = AppConfig(ocr_auto_mode="image_update")
    assert cfg.auto_mode_for(Profile(name="p")) == "analysis"
    # A saved legacy config migrates on load.
    (cfg_dir / "config.json").write_text(
        json.dumps({"ocr_auto_mode": "image_update"}), encoding="utf-8")
    loaded = AppConfig.load()
    assert loaded.ocr_auto_mode == "analysis"
    assert loaded.auto_mode_for(Profile(name="p")) == "analysis"
    p = Profile(name="legacy", ocr_auto_mode="periodic")
    p.save()
    assert Profile.load("legacy").ocr_auto_mode == "period"


def test_profile_overrides_ocr_trigger(cfg_dir):
    cfg = AppConfig(ocr_auto_mode="analysis", fast_tick_ms=150,
                    image_stability_threshold=0.9,
                    image_consistency_threshold=0.8)
    p = Profile(name="game", ocr_auto_mode="period", fast_tick_ms=300,
                image_stability_threshold=0.95,
                image_consistency_threshold=0.6)
    assert cfg.auto_mode_for(p) == "period"          # profile wins
    assert cfg.fast_tick_for(p) == 300
    assert cfg.stability_for(p) == 0.95
    assert cfg.consistency_for(p) == 0.6
    inherited = Profile(name="other")
    assert cfg.auto_mode_for(inherited) == "analysis"
    assert cfg.fast_tick_for(inherited) == 150

    # Trigger + text-diff overrides follow the same rule.
    cfg2 = AppConfig(ocr_trigger_delay_ms=250, ocr_trigger_stable_similarity=0.9,
                     ocr_text_diff=5)
    p2 = Profile(name="t", ocr_trigger_delay_ms=None,
                 ocr_trigger_stable_similarity=None, ocr_text_diff=None)
    assert cfg2.trigger_delay_for(p2) == 250
    assert cfg2.trigger_stable_for(p2) == 0.9
    assert cfg2.text_diff_for(p2) == 5
    p3 = Profile(name="t2", ocr_trigger_delay_ms=0,
                 ocr_trigger_stable_similarity=0.97, ocr_text_diff=0)
    assert cfg2.trigger_delay_for(p3) == 0
    assert cfg2.trigger_stable_for(p3) == 0.97
    assert cfg2.text_diff_for(p3) == 0               # 0 disables the gate


def test_bad_ocr_trigger_values_fall_back(cfg_dir):
    cfg = AppConfig(ocr_auto_mode="nonsense", fast_tick_ms=5,
                    image_stability_threshold=7.0,
                    image_consistency_threshold="x")
    p = Profile(name="p")
    assert cfg.auto_mode_for(p) == "analysis"       # unknown -> new default
    assert cfg.fast_tick_for(p) == 100              # clamped low bound
    assert cfg.stability_for(p) == 1.0              # clamped high bound
    assert cfg.consistency_for(p) == 0.95           # garbage -> default


def test_ocr_trigger_roundtrips_through_disk(cfg_dir):
    cfg = AppConfig(ocr_auto_mode="analysis", fast_tick_ms=150,
                    image_stability_threshold=0.9,
                    image_consistency_threshold=0.8,
                    ocr_trigger_delay_ms=400, ocr_trigger_stable_similarity=0.93,
                    ocr_text_diff=7)
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.ocr_auto_mode == "analysis"
    assert loaded.fast_tick_ms == 150
    assert loaded.image_stability_threshold == 0.9
    assert loaded.image_consistency_threshold == 0.8
    assert loaded.ocr_trigger_delay_ms == 400
    assert loaded.ocr_trigger_stable_similarity == 0.93
    assert loaded.ocr_text_diff == 7

    p = Profile(name="game", ocr_auto_mode="trigger", fast_tick_ms=250,
                image_stability_threshold=0.93,
                image_consistency_threshold=0.87,
                ocr_trigger_delay_ms=120, ocr_trigger_stable_similarity=0.96,
                ocr_text_diff=1)
    p.save()
    again = Profile.load("game")
    assert again.ocr_auto_mode == "trigger"
    assert again.fast_tick_ms == 250
    assert again.image_stability_threshold == 0.93
    assert again.image_consistency_threshold == 0.87
    assert again.ocr_trigger_delay_ms == 120
    assert again.ocr_trigger_stable_similarity == 0.96
    assert again.ocr_text_diff == 1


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


def test_profile_editor_clamps_interval_into_luna_range(qapp, cfg_dir):
    """Saving keeps 0 = inherit-global, and pins anything else into
    Luna's 0.1..100 s execution-period contract."""
    from crescent.ui.editors import ProfileEditor

    cfg = AppConfig(src_lang="Japanese", dst_lang="English", interval_ms=600)
    profile = Profile(name="p", interval_ms=999999)  # legacy hand-edited value
    editor = ProfileEditor(profile, cfg)

    editor.setValue("interval_ms", 999999)
    editor.save()
    assert profile.interval_ms == 100000

    editor.setValue("interval_ms", 10)
    editor.save()
    assert profile.interval_ms == 100

    editor.setValue("interval_ms", 0)
    editor.save()
    assert profile.interval_ms == 0  # inherit the global interval


def test_profile_editor_trigger_keys_roundtrip(qapp, cfg_dir):
    """Trigger-mode overrides save as real values; reset re-inherits."""
    from crescent.ui.editors import ProfileEditor

    cfg = AppConfig(ocr_trigger_delay_ms=300, ocr_trigger_stable_similarity=0.9,
                    ocr_text_diff=4)
    profile = Profile(name="p")
    editor = ProfileEditor(profile, cfg)

    editor.setValue("ocr_trigger_delay_ms", 0)      # zero is a real override
    editor.setValue("ocr_trigger_stable_similarity", 0.97)
    editor.setValue("ocr_text_diff", 2)
    editor.save()
    assert profile.ocr_trigger_delay_ms == 0
    assert profile.ocr_trigger_stable_similarity == 0.97
    assert profile.ocr_text_diff == 2
    assert editor.effectiveValues["ocr_text_diff"] == 2

    editor.resetValue("ocr_trigger_delay_ms")
    editor.resetValue("ocr_trigger_stable_similarity")
    editor.resetValue("ocr_text_diff")
    editor.save()
    assert profile.ocr_trigger_delay_ms is None     # back to inherit
    assert profile.ocr_trigger_stable_similarity is None
    assert profile.ocr_text_diff is None
    assert editor.effectiveValues["ocr_trigger_delay_ms"] == 300

    # Legacy mode ids canonicalize through the editor as well.
    editor.setValue("ocr_auto_mode", "image_update")
    editor.save()
    assert profile.ocr_auto_mode == "analysis"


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
    assert AppConfig().hotkey_trigger == ""


def test_legacy_hotkey_trigger_migrates_to_hotkey_capture(cfg_dir):
    (cfg_dir / "config.json").write_text(
        json.dumps({"hotkey_trigger": "Ctrl+Shift+T", "hotkey_capture": "F8"}),
        encoding="utf-8",
    )
    assert AppConfig.load().hotkey_capture == "Ctrl+Shift+T"


def test_close_to_tray_defaults_off_and_roundtrips(cfg_dir):
    assert AppConfig().close_to_tray is False
    AppConfig(close_to_tray=True).save()
    assert AppConfig.load().close_to_tray is True


def test_hook_config_and_profile_fields_roundtrip(cfg_dir):
    cfg = AppConfig(
        input_mode="hook",
        hook_backend="lunahook",
        hook_flush_ms=180,
        hook_lunahook_dir="/opt/lunahook",
        hook_textractor_dir="/opt/textractor",
        hook_auto_reselect=False,
        hook_skip_ocr_when_attached=False,
    )
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.input_mode == "hook"
    assert loaded.hook_backend == "lunahook"
    assert loaded.hook_flush_ms == 180
    assert loaded.hook_lunahook_dir == "/opt/lunahook"
    assert loaded.hook_textractor_dir == "/opt/textractor"
    assert loaded.hook_auto_reselect is False
    assert loaded.hook_skip_ocr_when_attached is False

    p = Profile(
        name="vn",
        input_mode="hook",
        hook_backend="textractor",
        hook_flush_ms=90,
        hook_selected_threads=["TextOutW|HS@401000|10|0"],
        wine_prefix="/home/user/.wine-vn",
    )
    p.save()
    pl = Profile.load("vn")
    assert pl.input_mode == "hook"
    assert pl.hook_backend == "textractor"
    assert pl.hook_flush_ms == 90
    assert pl.hook_selected_threads == ["TextOutW|HS@401000|10|0"]
    assert pl.wine_prefix == "/home/user/.wine-vn"
    assert loaded.input_mode_for(pl) == "hook"
    assert loaded.hook_backend_for(pl) == "textractor"
    assert loaded.hook_flush_ms_for(pl) == 90

