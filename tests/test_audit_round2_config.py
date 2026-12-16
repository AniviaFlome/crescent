"""TDD regression tests for audit round 2 config fixes (BUG-002/004/010)."""
from __future__ import annotations

import json
import stat

import pytest

from crescent import config
from crescent.config import (
    _SECRET_KEY_FILE,
    _SECRET_PREFIX,
    AppConfig,
    Profile,
    Region,
    _decrypt_secret,
    _encrypt_secret,
    secrets_available,
)


@pytest.fixture
def cfg_root(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    return tmp_path / "crescent"


# ── BUG-002: secret encryption must fail closed ────────────────────────────

def test_corrupt_secret_key_is_regenerated_and_encrypts(cfg_root):
    if not secrets_available():
        pytest.skip("cryptography not installed")
    from cryptography.fernet import Fernet

    cfg_root.mkdir(parents=True)
    key_path = cfg_root / _SECRET_KEY_FILE
    key_path.write_bytes(b"not-a-valid-fernet-key")

    enc = _encrypt_secret("my-super-secret-api-key")
    assert enc.startswith(_SECRET_PREFIX)
    assert "my-super-secret-api-key" not in enc

    regenerated = key_path.read_bytes().strip()
    assert regenerated != b"not-a-valid-fernet-key"
    Fernet(regenerated)  # must be a valid Fernet key
    assert stat.S_IMODE(key_path.stat().st_mode) == 0o600
    assert _decrypt_secret(enc) == "my-super-secret-api-key"


def test_appconfig_save_with_corrupt_key_stores_no_plaintext_and_roundtrips(cfg_root):
    if not secrets_available():
        pytest.skip("cryptography not installed")

    cfg_root.mkdir(parents=True)
    (cfg_root / _SECRET_KEY_FILE).write_bytes(b"corrupt-key-data")

    cfg = AppConfig(
        deepl_api_key="dk-secret-value-123",
        openai_api_key="sk-secret-value-456",
    )
    cfg.save()

    raw_text = (cfg_root / "config.json").read_text(encoding="utf-8")
    assert "dk-secret-value-123" not in raw_text
    assert "sk-secret-value-456" not in raw_text
    raw = json.loads(raw_text)
    for field in ("deepl_api_key", "openai_api_key"):
        assert raw[field].startswith(_SECRET_PREFIX), field

    loaded = AppConfig.load()
    assert loaded.deepl_api_key == "dk-secret-value-123"
    assert loaded.openai_api_key == "sk-secret-value-456"


def test_appconfig_save_fails_closed_when_secret_key_unavailable(cfg_root, monkeypatch):
    cfg_root.mkdir(parents=True)
    cfg_path = cfg_root / "config.json"
    monkeypatch.setattr(config, "_secret_key", lambda create=False: None)

    # No existing config: encryption failure must abort before creating a file.
    cfg = AppConfig(deepl_api_key="must-not-leak")
    with pytest.raises(RuntimeError, match="(?i)encrypt|secret"):
        cfg.save()
    assert not cfg_path.exists()

    # Existing config: failure must not overwrite it with plaintext.
    original = '{"theme": "latte"}'
    cfg_path.write_text(original, encoding="utf-8")
    with pytest.raises(RuntimeError, match="(?i)encrypt|secret"):
        cfg.save()
    assert cfg_path.read_text(encoding="utf-8") == original
    assert "must-not-leak" not in cfg_path.read_text(encoding="utf-8")


def test_appconfig_save_fails_closed_when_fernet_encrypt_raises(cfg_root, monkeypatch):
    if not secrets_available():
        pytest.skip("cryptography not installed")
    from cryptography.fernet import Fernet

    cfg_root.mkdir(parents=True)
    cfg_path = cfg_root / "config.json"
    original = '{"theme": "latte"}'
    cfg_path.write_text(original, encoding="utf-8")

    def boom(self, data):
        raise RuntimeError("fernet exploded")

    monkeypatch.setattr(Fernet, "encrypt", boom)
    cfg = AppConfig(openai_api_key="must-not-leak-either")
    with pytest.raises(RuntimeError, match="(?i)encrypt|secret"):
        cfg.save()
    assert cfg_path.read_text(encoding="utf-8") == original
    assert "must-not-leak-either" not in cfg_path.read_text(encoding="utf-8")


# ── BUG-004: bool coercion parity and invalid-value fallback ────────────────

@pytest.mark.parametrize(
    "field",
    [
        "auto_detect_lang",
        "show_ocr_boxes",
        "profile_auto_switch",
        "ocr_cls_enabled",
        "close_to_tray",
        "overlay_show_edges",
    ],
)
def test_appconfig_bool_load_from_dict_parity(cfg_root, field):
    cfg_root.mkdir(parents=True)
    cfg_path = cfg_root / "config.json"
    default = getattr(AppConfig(), field)
    cases = [
        (True, True),
        (False, False),
        ("yes", True),
        ("no", False),
        ("true", True),
        ("false", False),
        ("1", True),
        ("0", False),
        ("on", True),
        ("off", False),
        ("invalid", default),
        ("", default),
        (None, default),
        ([], default),
        ({}, default),
        (0, False),
        (1, True),
    ]
    for raw, expected in cases:
        cfg_path.write_text(json.dumps({field: raw}), encoding="utf-8")
        loaded = AppConfig.load()
        direct = AppConfig.from_dict({field: raw})
        assert getattr(loaded, field) is expected, (field, raw, "load")
        assert getattr(direct, field) is expected, (field, raw, "from_dict")
        assert getattr(loaded, field) == getattr(direct, field)


@pytest.mark.parametrize(
    "raw,expected",
    [
        (True, True),
        (False, False),
        ("false", False),
        ("False", False),
        ("0", False),
        ("no", False),
        ("off", False),
        ("true", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("bogus", False),
        ([], False),
        (None, False),
    ],
)
def test_profile_region_window_local_bool_coercion(cfg_root, raw, expected):
    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    (profiles / "boolprof.json").write_text(
        json.dumps({"name": "boolprof", "region_window_local": raw}),
        encoding="utf-8",
    )
    loaded = Profile.load("boolprof")
    direct = Profile.from_dict({"name": "boolprof", "region_window_local": raw})
    assert loaded.region_window_local is expected
    assert direct.region_window_local is expected


# ── BUG-010: malformed profile fields degrade to defaults ──────────────────

@pytest.mark.parametrize("bad_region", [[1], "not-a-dict", 5, None])
def test_profile_malformed_region_does_not_crash(cfg_root, bad_region):
    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    (profiles / "badregion.json").write_text(
        json.dumps({"name": "badregion", "region": bad_region}),
        encoding="utf-8",
    )
    loaded = Profile.load("badregion")
    direct = Profile.from_dict({"name": "badregion", "region": bad_region})
    assert loaded.region.as_tuple() == (0, 0, 0, 0)
    assert direct.region.as_tuple() == (0, 0, 0, 0)


@pytest.mark.parametrize("key", ["hook_codes", "hook_selected_threads"])
@pytest.mark.parametrize("bad_value", [5, "abc", {"no": "dict"}, None])
def test_profile_malformed_string_lists_do_not_crash(cfg_root, key, bad_value):
    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    (profiles / "badlist.json").write_text(
        json.dumps({"name": "badlist", key: bad_value}),
        encoding="utf-8",
    )
    loaded = Profile.load("badlist")
    direct = Profile.from_dict({"name": "badlist", key: bad_value})
    assert getattr(loaded, key) == []
    assert getattr(direct, key) == []


@pytest.mark.parametrize("bad_value", [5, "abc", {"no": "dict"}, None])
def test_profile_malformed_extra_regions_does_not_crash(cfg_root, bad_value):
    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    (profiles / "badregions.json").write_text(
        json.dumps({"name": "badregions", "extra_regions": bad_value}),
        encoding="utf-8",
    )
    loaded = Profile.load("badregions")
    direct = Profile.from_dict({"name": "badregions", "extra_regions": bad_value})
    assert loaded.extra_regions == []
    assert direct.extra_regions == []


def test_profile_extra_regions_skips_non_dict_and_malformed_entries(cfg_root):
    data = {
        "name": "mixed",
        "extra_regions": [
            {"x": 1, "y": 2, "w": 30, "h": 40},
            5,
            "not-a-dict",
            {"x": "bad", "y": 0, "w": 10, "h": 10},
        ],
    }
    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    (profiles / "mixed.json").write_text(json.dumps(data), encoding="utf-8")
    expected = [{"x": 1, "y": 2, "w": 30, "h": 40}]
    assert Profile.load("mixed").extra_regions == expected
    assert Profile.from_dict(data).extra_regions == expected


def test_profile_from_dict_non_dict_and_malformed_numbers(cfg_root):
    assert Profile.from_dict(5).name == "default"  # type: ignore[arg-type]
    assert Profile.from_dict([1, 2]).name == "default"  # type: ignore[arg-type]

    payload = {
        "name": "badnums",
        "interval_ms": "fast",
        "created_at": "not-a-time",
        "fast_tick_ms": [],
        "overlay_offset_x": "left",
    }
    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    (profiles / "badnums.json").write_text(json.dumps(payload), encoding="utf-8")

    loaded = Profile.load("badnums")
    direct = Profile.from_dict(payload)
    for profile in (loaded, direct):
        assert profile.interval_ms == 0
        assert profile.created_at == 0.0
        assert profile.fast_tick_ms == 0
        assert profile.overlay_offset_x is None


def test_profile_valid_fields_still_roundtrip(cfg_root):
    profile = Profile(
        name="valid",
        region=Region(1, 2, 300, 100),
        region_window_local=True,
        interval_ms=450,
        hook_codes=["H1234"],
        extra_regions=[{"x": 10, "y": 20, "w": 30, "h": 40}],
        hook_selected_threads=["TextOutW|HS@401000|10|0"],
        created_at=123.5,
    )
    profile.save()
    loaded = Profile.load("valid")
    direct = Profile.from_dict({
        "name": "valid",
        "region": {"x": 1, "y": 2, "w": 300, "h": 100},
        "region_window_local": True,
        "interval_ms": 450,
        "hook_codes": ["H1234"],
        "extra_regions": [{"x": 10, "y": 20, "w": 30, "h": 40}],
        "hook_selected_threads": ["TextOutW|HS@401000|10|0"],
        "created_at": 123.5,
    })
    for result in (loaded, direct):
        assert result.region.as_tuple() == (1, 2, 300, 100)
        assert result.region_window_local is True
        assert result.interval_ms == 450
        assert result.hook_codes == ["H1234"]
        assert result.extra_regions == [{"x": 10, "y": 20, "w": 30, "h": 40}]
        assert result.hook_selected_threads == ["TextOutW|HS@401000|10|0"]
        assert result.created_at == 123.5


# ── Profile name validation helper (for follow-up sanitizer integration) ───

def test_profile_name_validator_matches_canonical_safe_names():
    from crescent.config import profile_name_is_valid

    assert profile_name_is_valid("default")
    assert profile_name_is_valid("game-1")
    assert profile_name_is_valid("x" * 64)
    for bad in [
        "",
        " ",
        " default",
        "default ",
        ".",
        "..",
        "../outside",
        "a/b",
        "a\\b",
        "a..b",
        "bad\x00name",
        "x" * 65,
    ]:
        assert not profile_name_is_valid(bad), bad
    assert not profile_name_is_valid(None)
