"""Persistence safety: atomic writes, private permissions, crash fallback.

config.json carries API keys (deepl_api_key, openai_api_key, ocrspace_api_key,
gvision_api_key), so every persisted store must be written atomically (a
crash can never truncate it) and with 0600 permissions (no group/world
readers). Profiles and history get the same treatment for crash safety.
"""
import json
import os
import stat

import pytest

from crescent.atomicio import atomic_write_bytes, atomic_write_text
from crescent.config import AppConfig, Profile, Region
from crescent.history import History


def _mode(path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def test_atomic_write_sets_private_perms_and_leaves_no_litter(tmp_path):
    dest = tmp_path / "store.json"
    atomic_write_bytes(dest, b'{"ok": true}')
    assert dest.read_bytes() == b'{"ok": true}'
    assert _mode(dest) == 0o600
    assert list(tmp_path.iterdir()) == [dest]


def test_atomic_write_replaces_existing_file(tmp_path):
    dest = tmp_path / "store.json"
    dest.write_text("old", encoding="utf-8")
    atomic_write_text(dest, "new")
    assert dest.read_text(encoding="utf-8") == "new"
    assert _mode(dest) == 0o600
    assert list(tmp_path.iterdir()) == [dest]


def test_atomic_write_failure_leaves_destination_intact(tmp_path, monkeypatch):
    import crescent.atomicio as aio

    dest = tmp_path / "store.json"
    atomic_write_text(dest, "good")
    before = dest.read_text(encoding="utf-8")

    def boom(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(aio.os, "replace", boom)
    with pytest.raises(OSError):
        atomic_write_text(dest, "overwritten?")
    # The committed value survives; the partial temp file is cleaned up.
    assert dest.read_text(encoding="utf-8") == before
    assert list(tmp_path.iterdir()) == [dest]


def test_appconfig_save_is_private_and_roundtrips(tmp_path, monkeypatch):
    import crescent.config as C

    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(C, "profiles_dir", lambda: tmp_path / "profiles")
    cfg = AppConfig(deepl_api_key="sekrit", ollama_model="milmmt-46-1b")
    cfg.save()
    p = tmp_path / "config.json"
    assert _mode(p) == 0o600
    raw = json.loads(p.read_text(encoding="utf-8"))
    if C.secrets_available():
        assert raw["deepl_api_key"].startswith("enc:v1:")
        assert "sekrit" not in raw["deepl_api_key"]
    else:
        # Best-effort fallback when the optional crypto dep is missing.
        assert raw["deepl_api_key"] == "sekrit"
    assert AppConfig.load().deepl_api_key == "sekrit"


def test_profile_save_is_private_and_roundtrips(tmp_path, monkeypatch):
    import crescent.config as C

    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(C, "profiles_dir", lambda: tmp_path / "profiles")
    Profile(name="g", region=Region(10, 20, 300, 100)).save()
    p = tmp_path / "profiles" / "g.json"
    assert _mode(p) == 0o600
    assert Profile.load("g").region.as_tuple() == (10, 20, 300, 100)


def test_history_save_is_private_and_roundtrips(tmp_path, monkeypatch):
    import crescent.config as C
    import crescent.history as H

    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(H, "config_dir", lambda: tmp_path)
    h = History()
    h.add("こんにちは", "Hello", "google", "rapid", latency_ms=42)
    h.save()
    p = tmp_path / "history.jsonl"
    assert _mode(p) == 0o600
    h2 = History()
    h2.load()
    assert h2.last().dst == "Hello" and h2.last().latency_ms == 42


def test_corrupt_config_load_falls_back_to_defaults(tmp_path, monkeypatch):
    import crescent.config as C

    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    (tmp_path / "config.json").write_text('{"deepl_api_key": "ab', encoding="utf-8")
    cfg = AppConfig.load()
    assert cfg == AppConfig()
