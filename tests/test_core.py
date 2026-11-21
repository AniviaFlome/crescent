from crescent.capture.region import RegionSelector, frames_equal, hash_frame
from crescent.config import AppConfig, Profile


def test_region_normalize():
    r = RegionSelector().normalized((100, 100), (10, 20))
    assert r.as_tuple() == (10, 20, 90, 80)


def test_hash_stable(tmp_path, monkeypatch):
    import crescent.config as C
    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(C, "profiles_dir", lambda: tmp_path / "profiles")
    p = Profile.load("testprof")
    p.region.x = 5
    p.save()
    q = Profile.load("testprof")
    assert q.region.x == 5
    assert Profile.list_names() == ["testprof"]


def test_frames_equal():
    assert frames_equal(b"abc", b"abc")
    assert not frames_equal(b"abc", b"abd")
    assert not frames_equal(None, b"a")


def test_hash_changes():
    assert hash_frame(b"a") != hash_frame(b"b")


def test_appconfig_roundtrip(tmp_path, monkeypatch):
    import crescent.config as C
    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    c = AppConfig(ollama_model="qwen2.5:7b")
    c.save()
    c2 = AppConfig.load()
    assert c2.ollama_model == "qwen2.5:7b"


def test_old_ollama_default_model_migrates_to_empty(tmp_path, monkeypatch):
    import crescent.config as C
    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    (tmp_path / "config.json").write_text(
        '{"ollama_model": "milmmt-46-1b"}', encoding="utf-8")
    assert AppConfig.load().ollama_model == ""


def test_ollama_model_has_no_shipped_default():
    assert AppConfig().ollama_model == ""
