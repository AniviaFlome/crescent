"""TTS voice discovery, Piper voice manager, visible errors, and UI wiring."""
from __future__ import annotations

import importlib
import json
import subprocess
import threading
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from crescent.config import AppConfig
from crescent.tts import duck


def _speak_mod():
    return importlib.import_module("crescent.tts.speak")


def _voices_mod():
    return importlib.import_module("crescent.tts.voices")


@pytest.fixture(autouse=True)
def _clear_voice_cache():
    voices = _voices_mod()
    voices.clear_voice_cache()
    yield
    voices.clear_voice_cache()


def _wait_until(predicate, timeout=4.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def _wait_qt(predicate, timeout_ms=5000):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    waited = 0
    while waited < timeout_ms:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        QTest.qWait(20)
        waited += 20
    return bool(predicate())


def _skip_ocr_model_download(monkeypatch) -> None:
    import crescent.pipeline as pipeline_mod

    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))


# ---------------------------------------------------------------------------
# Voice discovery
# ---------------------------------------------------------------------------

def test_parse_espeak_and_spd_say_voice_tables():
    voices = _voices_mod()
    espeak_table = """Pty Language Age/Gender VoiceName          File          Other Languages
  5  en-gb            M  english              en/en            (en 2)
  5  tr               F  turkish
not a voice row
"""
    rows = voices.parse_espeak_voices(espeak_table, engine="espeak-ng")
    assert len(rows) == 2
    assert rows[0]["id"] == "en-gb"
    assert rows[0]["name"] == "english"
    assert rows[0]["engine"] == "espeak-ng"
    assert rows[0]["language"] == "en-gb"
    assert rows[0]["path"] == ""
    assert rows[0]["metadata"]["age_gender"] == "M"
    assert rows[0]["metadata"]["file"] == "en/en"
    assert rows[0]["metadata"]["other_languages"] == "(en 2)"
    assert rows[1]["id"] == "tr"
    assert rows[1]["language"] == "tr"
    assert rows[1]["metadata"]["file"] == ""

    spd_table = """                     NAME                 LANGUAGE                  VARIANT
                 samantha                    en-US                     none
                   serena                    en-GB                     none
                     ----------------------------------"""
    spd = voices.parse_spd_say_voices(spd_table)
    assert len(spd) == 2
    assert spd[0]["id"] == "samantha"
    assert spd[0]["name"] == "samantha"
    assert spd[0]["engine"] == "spd-say"
    assert spd[0]["language"] == "en-US"
    assert spd[0]["metadata"]["variant"] == "none"
    assert spd[1]["id"] == "serena"


def test_voice_discovery_fail_soft_timeout_and_bounded_output(monkeypatch):
    voices = _voices_mod()
    monkeypatch.setattr(
        voices.shutil, "which",
        lambda name: "/bin/espeak-ng" if name == "espeak-ng" else None)

    def timeout_run(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd="espeak-ng", timeout=0.1)

    monkeypatch.setattr(voices.subprocess, "run", timeout_run)
    assert voices.espeak_voices("espeak-ng", timeout=0.1) == []

    monkeypatch.setattr(
        voices.subprocess, "run",
        lambda *a, **k: SimpleNamespace(returncode=1, stdout=b"broken"))
    assert voices.espeak_voices("espeak-ng", timeout=0.1) == []

    # Overlong/garbage output is bounded and does not crash parsing.
    monkeypatch.setattr(
        voices.subprocess, "run",
        lambda *a, **k: SimpleNamespace(
            returncode=0, stdout=(b"Pty Language\n" + b"x" * 5000)))
    assert voices.espeak_voices("espeak-ng", timeout=0.1) == []


def test_piper_voice_discovery_managed_custom_dirs_and_language_filter(
        tmp_path, monkeypatch):
    voices = _voices_mod()
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    managed = voices.piper_voices_dir()
    managed.mkdir(parents=True)
    managed_model = managed / "en_US-lessac-medium.onnx"
    managed_model.write_bytes(b"model-bytes")
    (managed / "en_US-lessac-medium.onnx.json").write_text(
        json.dumps({"audio": {"sample_rate": 22050},
                    "language": {"code": "en_US"}}),
        encoding="utf-8")
    custom = tmp_path / "custom-voices"
    custom.mkdir()
    custom_model = custom / "tr_TR-dfki-medium.onnx"
    custom_model.write_bytes(b"other-model")
    (custom / "tr_TR-dfki-medium.onnx.json").write_text(
        json.dumps({"audio": {"sample_rate": 22050}}), encoding="utf-8")

    rows = voices.piper_voices(extra_dirs=[custom])
    assert len(rows) == 2
    by_name = {row["name"]: row for row in rows}
    en = by_name["en_US-lessac-medium"]
    assert en["engine"] == "piper"
    assert en["language"] == "en_US"
    assert en["path"] == str(managed_model)
    assert en["metadata"]["managed"] is True
    assert en["metadata"]["source"] == "managed"
    assert en["metadata"]["sample_rate"] == 22050
    assert en["metadata"]["voice_id"] == "en_US-lessac-medium"
    assert en["metadata"]["quality"] == "medium"
    tr = by_name["tr_TR-dfki-medium"]
    assert tr["language"] == "tr_TR"
    assert tr["metadata"]["managed"] is False
    assert tr["metadata"]["source"] == "custom"
    assert tr["path"] == str(custom_model)

    filtered = voices.discover_voices(
        "piper", refresh=True, extra_dirs=[custom], language="tr")
    assert [row["name"] for row in filtered] == ["tr_TR-dfki-medium"]
    # Path under XDG_CACHE_HOME is exposed even before it exists.
    assert str(tmp_path / "cache") in str(voices.piper_cache_dir())


def test_voice_discovery_auto_optional_engines_cache_and_refresh(monkeypatch):
    voices = _voices_mod()
    monkeypatch.setattr(
        voices.shutil, "which",
        lambda name: "/bin/espeak-ng" if name == "espeak-ng" else None)
    monkeypatch.setattr(voices, "edge_tts_available", lambda *a, **k: True)
    calls = []

    def fake_engine(engine, *, timeout, extra_dirs):
        calls.append(engine)
        return [voices._voice_entry(
            vid="en", name="English", engine=engine, language="en-gb")]

    monkeypatch.setattr(voices, "_engine_voices", fake_engine)
    first = voices.discover_voices(refresh=True, timeout=0.2)
    assert [v["engine"] for v in first] == ["espeak-ng", "edge-tts"]
    assert len(calls) == 2
    second = voices.discover_voices(timeout=0.2)
    assert [v["engine"] for v in second] == ["espeak-ng", "edge-tts"]
    assert len(calls) == 2  # served from cache
    refreshed = voices.discover_voices(refresh=True, timeout=0.2)
    assert [v["engine"] for v in refreshed] == ["espeak-ng", "edge-tts"]
    assert len(calls) == 4

    # Language filtering applies to cached entries too.
    assert voices.discover_voices(
        refresh=True, timeout=0.2, language="en") != []
    assert voices.discover_voices(
        refresh=True, timeout=0.2, language="ja") == []


def test_voice_snapshot_reports_optional_missing_dependencies(monkeypatch):
    voices = _voices_mod()
    monkeypatch.setattr(voices, "piper_available", lambda: False)
    monkeypatch.setattr(voices, "edge_tts_available", lambda *a, **k: False)
    monkeypatch.setattr(
        voices.shutil, "which", lambda name: None)
    snap = voices.voice_snapshot("edge-tts", refresh=True)
    assert snap["voices"] == []
    assert "edge-tts is not installed" in snap["error"]
    assert "pip install" not in snap["error"].lower()
    assert snap["optional"]["edge-tts"]["available"] is False
    assert snap["optional"]["piper"]["available"] is False

    piper_snap = voices.voice_snapshot("piper", refresh=True)
    assert "Piper is not installed" in piper_snap["error"]
    assert "pip install" not in piper_snap["error"].lower()

    diag = voices.diagnostics()
    assert diag["optional"]["edge-tts"]["available"] is False


def test_known_edge_tts_voices_only_when_available(monkeypatch):
    voices = _voices_mod()
    monkeypatch.setattr(voices, "edge_tts_available", lambda *a, **k: False)
    assert voices.edge_tts_voices() == []
    monkeypatch.setattr(voices, "edge_tts_available", lambda *a, **k: True)
    rows = voices.edge_tts_voices()
    ids = {row["id"] for row in rows}
    assert "en-US-AriaNeural" in ids
    assert "ja-JP-NanamiNeural" in ids
    aria = next(row for row in rows if row["id"] == "en-US-AriaNeural")
    assert aria["engine"] == "edge-tts"
    assert aria["language"] == "en-US"
    assert aria["metadata"]["online"] is True


# ---------------------------------------------------------------------------
# Piper voice model manager
# ---------------------------------------------------------------------------

def _fake_media_fetch(calls, *, model=b"model-bytes",
                      config=b'{"audio":{"sample_rate":22050}}'):
    def fetch(url, dest, progress=None, cancel=None):
        calls.append(url)
        payload = config if str(url).endswith(".json") else model
        Path(dest).write_bytes(payload)
        if progress:
            progress(len(payload), len(payload))
        if cancel is not None and cancel.is_set():
            return
        return payload
    return fetch


def test_piper_manager_download_progress_list_delete(tmp_path, monkeypatch):
    voices = _voices_mod()
    calls = []
    progress_events = []
    manager = voices.PiperVoiceManager(
        data_dir_path=tmp_path / "data",
        cache_dir_path=tmp_path / "cache",
        base_url="https://voices.example/base",
        fetch=_fake_media_fetch(calls),
    )
    entry = manager.download_voice(
        "en_US-lessac-medium",
        progress=lambda frac, msg: progress_events.append((frac, msg)),
    )
    assert entry["engine"] == "piper"
    assert entry["name"] == "en_US-lessac-medium"
    assert entry["language"] == "en_US"
    assert entry["metadata"]["downloaded"] is True
    assert Path(entry["path"]).is_file()
    assert (tmp_path / "data" / "en_US-lessac-medium.onnx").is_file()
    assert (tmp_path / "data" / "en_US-lessac-medium.onnx.json").is_file()
    assert calls[0] == (
        "https://voices.example/base/en/en_US/lessac/medium/"
        "en_US-lessac-medium.onnx")
    assert calls[1].endswith("en_US-lessac-medium.onnx.json")
    assert progress_events
    assert progress_events[-1][0] == pytest.approx(1.0)
    assert any("lessac" in msg or "en_US" in msg for _, msg in progress_events)

    listed = manager.list_voices()
    assert [v["name"] for v in listed] == ["en_US-lessac-medium"]
    assert listed[0]["metadata"]["managed"] is True

    monkeypatch.setattr(voices, "piper_available", lambda: True)
    snap = voices.manager_snapshot(manager)
    assert snap["available"] is True
    assert snap["status"] == "ready"
    assert snap["error"] == ""
    assert snap["managed_dir"] == str(tmp_path / "data")
    assert snap["cache_dir"] == str(tmp_path / "cache")
    assert len(snap["voices"]) == 1

    removed = manager.remove_voice("en_US-lessac-medium")
    assert removed["id"] == "en_US-lessac-medium"
    assert len(removed["removed"]) == 2
    assert manager.list_voices() == []
    with pytest.raises(voices.PiperVoiceError, match="not installed"):
        manager.remove_voice("en_US-lessac-medium")


def test_piper_manager_download_source_url_and_snapshot_missing(tmp_path,
                                                              monkeypatch):
    voices = _voices_mod()
    calls = []
    manager = voices.PiperVoiceManager(
        data_dir_path=tmp_path / "data",
        fetch=_fake_media_fetch(calls),
    )
    entry = manager.download_voice(
        "en_US-amy-low",
        url="https://mirror.example/en_US-amy-low.onnx",
    )
    assert entry["name"] == "en_US-amy-low"
    assert calls[0] == "https://mirror.example/en_US-amy-low.onnx"
    assert calls[1] == "https://mirror.example/en_US-amy-low.onnx.json"

    monkeypatch.setattr(voices, "piper_available", lambda: False)
    snap = voices.manager_snapshot(manager)
    assert snap["available"] is False
    assert snap["status"] == "missing"
    assert "Piper is not installed" in snap["error"]
    assert "pip install" not in snap["error"].lower()
    # Voice files remain visible even when the binary is missing.
    assert len(snap["voices"]) == 1


def test_piper_manager_size_checksum_config_and_atomic_cleanup(tmp_path,
                                                               monkeypatch):
    voices = _voices_mod()
    calls = []
    manager = voices.PiperVoiceManager(
        data_dir_path=tmp_path / "data",
        fetch=_fake_media_fetch(calls, model=b"12345"),
    )
    with pytest.raises(voices.PiperVoiceError, match="size mismatch"):
        manager.download_voice("en_US-lessac-medium", expected_size=99)
    assert not (tmp_path / "data" / "en_US-lessac-medium.onnx").exists()
    leftovers = list((tmp_path / "data").glob("*.part"))
    assert leftovers == []

    with pytest.raises(voices.PiperVoiceError, match="checksum mismatch"):
        manager.download_voice("en_US-lessac-medium", sha256="0" * 64)
    assert not (tmp_path / "data" / "en_US-lessac-medium.onnx").exists()
    assert list((tmp_path / "data").glob("*.part")) == []

    bad_config = voices.PiperVoiceManager(
        data_dir_path=tmp_path / "data2",
        fetch=_fake_media_fetch([], config=b"not-json"),
    )
    with pytest.raises(voices.PiperVoiceError, match="not valid JSON"):
        bad_config.download_voice("en_US-lessac-medium")
    assert not (tmp_path / "data2" / "en_US-lessac-medium.onnx").exists()
    assert list((tmp_path / "data2").glob("*.part")) == []

    with pytest.raises(voices.PiperVoiceError, match="Invalid Piper voice id"):
        manager.download_voice("../escape")
    with pytest.raises(voices.PiperVoiceError, match="Download failed"):
        broken = voices.PiperVoiceManager(
            data_dir_path=tmp_path / "data3",
            fetch=lambda *a, **k: (_ for _ in ()).throw(
                OSError("network down")),
        )
        broken.download_voice("en_US-lessac-medium")
    assert list((tmp_path / "data3").glob("*.part")) == []


def test_piper_manager_checksum_success_and_url_builder(tmp_path):
    voices = _voices_mod()
    import hashlib

    payload = b"valid-model"
    manager = voices.PiperVoiceManager(
        data_dir_path=tmp_path / "data",
        fetch=_fake_media_fetch([], model=payload),
    )
    entry = manager.download_voice(
        "en_US-lessac-medium",
        expected_size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    assert Path(entry["path"]).read_bytes() == payload
    model_url, config_url = voices.piper_voice_urls(
        "en_US-lessac-medium", "https://base.example/")
    assert model_url == (
        "https://base.example/en/en_US/lessac/medium/"
        "en_US-lessac-medium.onnx")
    assert config_url == model_url + ".json"
    assert voices.voice_id_from_url(model_url) == "en_US-lessac-medium"
    with pytest.raises(voices.PiperVoiceError, match="voice id"):
        voices.normalize_piper_voice_id("")


def test_piper_manager_cancel_and_concurrent_download_guard(tmp_path):
    voices = _voices_mod()
    cancel = threading.Event()

    def cancelling_fetch(url, dest, progress=None, cancel=None):
        if str(url).endswith(".json"):
            Path(dest).write_bytes(b'{"audio":{}}')
            return
        Path(dest).write_bytes(b"partial")
        if progress:
            progress(7, 7)
        if cancel is not None:
            cancel.set()

    manager = voices.PiperVoiceManager(
        data_dir_path=tmp_path / "data",
        fetch=cancelling_fetch,
    )
    with pytest.raises(voices.PiperVoiceCancelled, match="cancelled"):
        manager.download_voice("en_US-lessac-medium", cancel=cancel)
    assert not (tmp_path / "data" / "en_US-lessac-medium.onnx").exists()
    assert list((tmp_path / "data").glob("*.part")) == []

    started = threading.Event()
    release = threading.Event()
    result: dict = {}

    def blocking_fetch(url, dest, progress=None, cancel=None):
        started.set()
        release.wait(3.0)
        Path(dest).write_bytes(b"model")

    manager2 = voices.PiperVoiceManager(
        data_dir_path=tmp_path / "data",
        fetch=blocking_fetch,
    )

    def first_download():
        try:
            result["entry"] = manager2.download_voice(
                "en_US-lessac-medium", include_config=False)
        except Exception as exc:  # pragma: no cover - diagnostic
            result["error"] = exc

    thread = threading.Thread(target=first_download, daemon=True)
    thread.start()
    assert started.wait(2.0)
    with pytest.raises(voices.PiperVoiceError, match="already in progress"):
        manager2.download_voice(
            "en_US-lessac-medium", include_config=False)
    release.set()
    thread.join(3.0)
    assert "error" not in result
    assert result["entry"]["name"] == "en_US-lessac-medium"


def test_piper_manager_urllib_download_and_truncated_response(
        tmp_path, monkeypatch):
    voices = _voices_mod()
    urls = []

    class FakeResp:
        def __init__(self, payload: bytes, length: int | None = None):
            self._payload = payload
            self._pos = 0
            self.headers = {
                "Content-Length": str(
                    length if length is not None else len(payload)),
            }

        def read(self, n: int = -1) -> bytes:
            if n is None or n < 0:
                chunk = self._payload[self._pos:]
                self._pos = len(self._payload)
                return chunk
            chunk = self._payload[self._pos:self._pos + n]
            self._pos += len(chunk)
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=30.0):
        urls.append((req.full_url, timeout))
        if req.full_url.endswith(".json"):
            return FakeResp(b'{"audio":{"sample_rate":22050}}')
        return FakeResp(b"url-model")

    monkeypatch.setattr(voices.urllib.request, "urlopen", fake_urlopen)
    manager = voices.PiperVoiceManager(
        data_dir_path=tmp_path / "data",
        cache_dir_path=tmp_path / "cache",
    )
    entry = manager.download_voice("en_US-lessac-medium")
    assert Path(entry["path"]).read_bytes() == b"url-model"
    assert urls[0][0].endswith("en_US-lessac-medium.onnx")
    assert urls[1][0].endswith("en_US-lessac-medium.onnx.json")

    def truncated_urlopen(req, timeout=30.0):
        del timeout
        return FakeResp(b"short", length=500)

    monkeypatch.setattr(
        voices.urllib.request, "urlopen", truncated_urlopen)
    manager2 = voices.PiperVoiceManager(data_dir_path=tmp_path / "data2")
    with pytest.raises(voices.PiperVoiceError, match="incomplete"):
        manager2.download_voice("en_US-lessac-medium", include_config=False)
    assert not (tmp_path / "data2" / "en_US-lessac-medium.onnx").exists()


def test_piper_manager_import_remove_path_guards(tmp_path):
    voices = _voices_mod()
    manager = voices.PiperVoiceManager(data_dir_path=tmp_path / "managed")
    source = tmp_path / "myvoice.onnx"
    source.write_bytes(b"source-model")
    Path(str(source) + ".json").write_text(
        json.dumps({"audio": {"sample_rate": 16000}}), encoding="utf-8")
    entry = manager.import_voice(source, voice_id="en_US-test-medium")
    assert entry["name"] == "en_US-test-medium"
    assert entry["metadata"]["imported"] is True
    assert (tmp_path / "managed" / "en_US-test-medium.onnx").is_file()
    assert (tmp_path / "managed" / "en_US-test-medium.onnx.json").is_file()
    assert manager.list_voices()[0]["metadata"]["managed"] is True

    outside = tmp_path / "outside.onnx"
    outside.write_bytes(b"outside")
    with pytest.raises(voices.PiperVoiceError, match="managed voice folder"):
        manager.remove_voice(str(outside))
    assert outside.exists()
    with pytest.raises(voices.PiperVoiceError,
                       match="Not a Piper model file|only"):
        manager.remove_voice("../../outside")

    with pytest.raises(voices.PiperVoiceError, match="not found"):
        manager.import_voice(tmp_path / "missing.onnx")
    assert manager.remove_voice(str(tmp_path / "managed" /
                                    "en_US-test-medium.onnx"))["id"] == \
        "en_US-test-medium"
    assert manager.list_voices() == []


# ---------------------------------------------------------------------------
# Speak error details, edge-tts, and playback
# ---------------------------------------------------------------------------

def test_speak_returns_actionable_errors_for_missing_and_invalid_backends(
        monkeypatch):
    speak = _speak_mod()
    monkeypatch.setattr(speak.shutil, "which", lambda name: None)
    res = speak.speak_with_result("hello")
    assert not res.ok
    assert "No TTS engine available" in res.error
    assert speak.speak("hello") is False

    res = speak.speak_with_result("hello", engine="espeak-ng")
    assert not res.ok
    assert "'espeak-ng' is not installed" in res.error

    res = speak.speak_with_result("hello", engine="unknown-engine")
    assert not res.ok
    assert "Unknown TTS engine" in res.error

    monkeypatch.setattr(
        speak.shutil, "which",
        lambda name: "/bin/piper" if name == "piper" else None)
    res = speak.speak_with_result("hello", engine="piper", voice="/tmp/no-model")
    assert not res.ok
    assert "requires a voice model (.onnx)" in res.error


def test_speak_captures_piper_stderr_and_playback_failure(monkeypatch):
    speak = _speak_mod()
    monkeypatch.setattr(
        speak.shutil, "which",
        lambda name: "/bin/piper" if name == "piper" else (
            "/bin/aplay" if name == "aplay" else None))
    monkeypatch.setattr(
        speak, "_run_tracked",
        lambda cmd, *, input_bytes=None, timeout=30.0: subprocess.CompletedProcess(
            cmd, 1, b"", b"model load error"))
    res = speak.speak_with_result(
        "hello", engine="piper", voice="/models/tr.onnx")
    assert not res.ok
    assert "Piper failed: model load error" in res.error

    def fake_run(cmd, *, input_bytes=None, timeout=30.0):
        if cmd[0] == "piper":
            return subprocess.CompletedProcess(cmd, 0, b"\x00\x01", b"")
        return subprocess.CompletedProcess(cmd, 1, b"", b"device busy")

    monkeypatch.setattr(speak, "_run_tracked", fake_run)
    res = speak.speak_with_result(
        "hello", engine="piper", voice="/models/tr.onnx")
    assert not res.ok
    assert "Piper playback failed" in res.error
    assert "device busy" in res.error


def test_speak_captures_espeak_failure_and_success(monkeypatch):
    speak = _speak_mod()
    monkeypatch.setattr(
        speak.shutil, "which",
        lambda name: "/bin/espeak-ng" if name == "espeak-ng" else None)
    seen = []

    def failing_run(cmd, *, input_bytes=None, timeout=30.0):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 2, b"", b"bad voice")

    monkeypatch.setattr(speak, "_run_tracked", failing_run)
    res = speak.speak_with_result(
        "hello", engine="espeak-ng", voice="xx", rate=220)
    assert not res.ok
    assert "espeak-ng failed: bad voice" in res.error
    assert "-s" in seen[0] and "220" in seen[0]
    assert "--" in seen[0]

    monkeypatch.setattr(
        speak, "_run_tracked",
        lambda cmd, *, input_bytes=None, timeout=30.0: subprocess.CompletedProcess(
            cmd, 0, b"", b""))
    res = speak.speak_with_result(
        "hello", engine="espeak-ng", voice="en", rate=220)
    assert res.ok and res.engine == "espeak-ng" and res.error == ""
    assert bool(res) is True


def test_edge_tts_missing_dependency_message(monkeypatch):
    speak = _speak_mod()

    def missing_module(name):
        raise ModuleNotFoundError("No module named 'edge_tts'", name=name)

    monkeypatch.setattr(speak.importlib, "import_module", missing_module)
    res = speak.speak_with_result("hello", engine="edge-tts")
    assert not res.ok
    assert "edge-tts is not installed" in res.error
    assert "pip install" not in res.error.lower()
    assert speak.edge_rate_string(175) == "+0%"
    assert speak.edge_rate_string(200) == "+14%"
    assert speak.edge_rate_string(80) == "-50%"


def test_edge_tts_fake_success_rate_voice_and_cleanup(monkeypatch):
    speak = _speak_mod()
    records = []
    played = []

    class FakeCommunicate:
        def __init__(self, text, *, voice="", rate=""):
            records.append((text, voice, rate))

        async def save(self, path):
            Path(path).write_bytes(b"fake-mp3-audio")

    fake_module = SimpleNamespace(Communicate=FakeCommunicate)
    monkeypatch.setattr(
        speak.importlib, "import_module",
        lambda name: fake_module if name == "edge_tts" else None)
    monkeypatch.setattr(
        speak.shutil, "which",
        lambda name: "/bin/pw-play" if name == "pw-play" else None)

    def fake_run(cmd, *, input_bytes=None, timeout=30.0):
        played.append((list(cmd), Path(cmd[-1]).exists()))
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(speak, "_run_tracked", fake_run)
    res = speak.speak_with_result(
        "hello", engine="edge-tts", voice="ja-JP-NanamiNeural", rate=200)
    assert res.ok is True
    assert res.engine == "edge-tts"
    assert records == [("hello", "ja-JP-NanamiNeural", "+14%")]
    assert played and played[0][0][0] == "pw-play"
    assert played[0][1] is True
    assert not Path(played[0][0][-1]).exists()


def test_edge_tts_network_and_playback_errors(monkeypatch):
    speak = _speak_mod()

    class FailingCommunicate:
        def __init__(self, text, *, voice="", rate=""):
            pass

        async def save(self, path):
            raise RuntimeError("network unreachable")

    fake_module = SimpleNamespace(Communicate=FailingCommunicate)
    monkeypatch.setattr(
        speak.importlib, "import_module", lambda name: fake_module)
    res = speak.speak_with_result("hello", engine="edge-tts")
    assert not res.ok
    assert "edge-tts failed: network unreachable" in res.error
    assert "network connection" in res.error

    class OkCommunicate:
        def __init__(self, text, *, voice="", rate=""):
            pass

        async def save(self, path):
            Path(path).write_bytes(b"fake-mp3-audio")

    monkeypatch.setattr(
        speak.importlib, "import_module",
        lambda name: SimpleNamespace(Communicate=OkCommunicate))
    monkeypatch.setattr(
        speak.shutil, "which",
        lambda name: "/bin/pw-play" if name == "pw-play" else None)
    monkeypatch.setattr(
        speak, "_run_tracked",
        lambda cmd, *, input_bytes=None, timeout=30.0: subprocess.CompletedProcess(
            cmd, 1, b"", b"audio device busy"))
    res = speak.speak_with_result("hello", engine="edge-tts")
    assert not res.ok
    assert "edge-tts playback failed" in res.error
    assert "audio device busy" in res.error


def test_speak_with_result_auto_falls_back_and_reports_all_errors(monkeypatch):
    speak = _speak_mod()
    monkeypatch.setattr(
        speak.shutil, "which",
        lambda name: "/bin/espeak-ng" if name == "espeak-ng" else (
            "/bin/piper" if name == "piper" else None))
    calls = []

    def fake_run(cmd, *, input_bytes=None, timeout=30.0):
        calls.append(cmd[0])
        return subprocess.CompletedProcess(cmd, 1, b"", b"engine broken")

    monkeypatch.setattr(speak, "_run_tracked", fake_run)
    res = speak.speak_with_result(
        "hello", engine="auto", voice="/models/tr.onnx")
    assert not res.ok
    assert calls and calls[0] == "piper"
    assert "Piper failed: engine broken" in res.error
    assert "espeak-ng failed: engine broken" in res.error


# ---------------------------------------------------------------------------
# Worker / controller wiring and request-id stale guards
# ---------------------------------------------------------------------------

def test_worker_tts_speak_dedicated_thread_options_and_stale_stop(
        qapp, monkeypatch):
    speak = _speak_mod()
    started = threading.Event()
    release = threading.Event()
    seen = []
    thread_ids = []

    def fake_speak(text, *, engine="auto", voice="", rate=175, duck=False,
                   duck_volume=30, cancel=None, **kwargs):
        del kwargs
        thread_ids.append(threading.current_thread().ident)
        seen.append({
            "text": text, "engine": engine, "voice": voice, "rate": rate,
            "duck": duck, "duck_volume": duck_volume,
        })
        started.set()
        release.wait(3.0)
        return speak.SpeakResult(ok=True, engine=engine, text=text)

    monkeypatch.setattr(speak, "speak_with_result", fake_speak)
    from crescent.ui.worker import PipelineWorker

    worker = PipelineWorker(wayland=False)
    results = []
    worker.ttsSpeakReady.connect(lambda *a: results.append(a))
    t0 = time.monotonic()
    worker.speakTts(7, "hello", {
        "engine": "piper", "voice": "/models/tr.onnx",
        "rate": 220, "duck": True, "duck_volume": 25,
    })
    assert time.monotonic() - t0 < 0.5
    assert started.wait(2.0)
    assert thread_ids and thread_ids[-1] != threading.main_thread().ident
    assert seen[0] == {
        "text": "hello", "engine": "piper", "voice": "/models/tr.onnx",
        "rate": 220, "duck": True, "duck_volume": 25,
    }
    release.set()
    assert _wait_qt(lambda: results)
    assert results[0][0] == 7
    assert results[0][1] is True
    assert results[0][2] == "piper"


def test_worker_voice_discovery_and_piper_operations(qapp, monkeypatch):
    voices = _voices_mod()
    from crescent.ui.worker import PipelineWorker

    snapshot = {
        "voices": [{
            "id": "en", "name": "English", "engine": "espeak-ng",
            "language": "en-gb", "path": "", "metadata": {},
        }],
        "engines": ["espeak-ng"],
        "available_engines": ["espeak-ng"],
        "optional": {"piper": {"available": False, "error": "missing"}},
        "errors": {},
        "error": "",
    }
    monkeypatch.setattr(voices, "voice_snapshot", lambda engine="", **kw: snapshot)
    worker = PipelineWorker(wayland=False)
    voice_results = []
    worker.ttsVoicesReady.connect(lambda rid, snap: voice_results.append((rid, snap)))
    worker.listTtsVoices(3, "espeak-ng")
    assert _wait_qt(lambda: voice_results)
    assert voice_results[0][0] == 3
    assert voice_results[0][1]["voices"][0]["id"] == "en"

    started = threading.Event()
    release = threading.Event()
    calls = []
    piper_snapshot = {
        "available": True, "installed": True, "status": "ready", "error": "",
        "voices": [{
            "id": "/data/en_US-lessac-medium.onnx",
            "name": "en_US-lessac-medium", "engine": "piper",
            "language": "en_US", "path": "/data/en_US-lessac-medium.onnx",
            "metadata": {"voice_id": "en_US-lessac-medium", "managed": True},
        }],
        "installed_voices": [],
        "managed_dir": "/data",
        "cache_dir": "/cache",
        "base_url": "",
    }

    def fake_download(voice_id, *, url="", source="", base_url="",
                      progress=None, cancel=None, **kwargs):
        del kwargs
        calls.append(("download", voice_id, url, source, base_url))
        if progress:
            progress(0.4, "Downloading model")
        started.set()
        release.wait(3.0)
        if cancel is not None and cancel.is_set():
            raise voices.PiperCancelled("Piper voice download cancelled")
        if progress:
            progress(1.0, "Installed")
        return {"id": voice_id, "name": voice_id}

    monkeypatch.setattr(voices, "download_piper_voice", fake_download)
    monkeypatch.setattr(
        voices, "import_piper_voice",
        lambda path, **kw: {"id": "imported", "name": "imported"})
    monkeypatch.setattr(
        voices, "remove_piper_voice",
        lambda voice_id, **kw: {"id": voice_id})
    monkeypatch.setattr(
        voices, "piper_manager_snapshot",
        lambda *a, **k: dict(piper_snapshot))

    progress_events = []
    downloads = []
    imports = []
    removes = []
    worker.piperProgress.connect(
        lambda rid, frac, msg: progress_events.append((rid, frac, msg)))
    worker.piperDownloadReady.connect(
        lambda rid, ok, msg, snap: downloads.append((rid, ok, msg, snap)))
    worker.piperImportReady.connect(
        lambda rid, ok, msg, snap: imports.append((rid, ok, msg, snap)))
    worker.piperRemoveReady.connect(
        lambda rid, ok, msg, snap: removes.append((rid, ok, msg, snap)))

    worker.downloadPiperVoice(5, "en_US-lessac-medium", "https://x.test/base")
    assert started.wait(2.0)
    assert _wait_qt(lambda: any(
        rid == 5 and frac == pytest.approx(0.4)
        for rid, frac, _ in progress_events))
    assert calls[0][4] == "https://x.test/base"
    worker.downloadPiperVoice(6, "en_US-lessac-medium", "")
    assert any(rid == 6 and not ok for rid, ok, _, _ in downloads)
    assert "already running" in downloads[-1][2].lower()
    release.set()
    assert _wait_qt(lambda: any(rid == 5 and ok for rid, ok, _, _ in downloads))
    assert downloads[-1][1] is True

    started.clear()
    release.clear()
    worker.downloadPiperVoice(7, "en_US-lessac-medium", "")
    assert started.wait(2.0)
    worker.cancelPiperOperation()
    release.set()
    assert _wait_qt(lambda: any(rid == 7 and not ok for rid, ok, _, _ in downloads))
    assert "cancel" in downloads[-1][2].lower()

    worker.importPiperVoice(8, "/tmp/voice.onnx", "")
    assert _wait_qt(lambda: any(rid == 8 and ok for rid, ok, _, _ in imports))
    worker.removePiperVoice(9, "en_US-lessac-medium")
    assert _wait_qt(lambda: any(rid == 9 and ok for rid, ok, _, _ in removes))


def test_controller_tts_state_visible_errors_stale_and_shutdown(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    _skip_ocr_model_download(monkeypatch)
    voices = _voices_mod()
    speak = _speak_mod()
    monkeypatch.setattr(voices, "engine_diagnostics", lambda: {
        "engines": ["espeak-ng"],
        "available_engines": ["espeak-ng"],
        "optional": {
            "piper": {"available": False, "error": voices.PIPER_MISSING_MESSAGE},
            "edge-tts": {"available": False,
                         "error": voices.MISSING_EDGE_TTS_MESSAGE},
        },
    })
    monkeypatch.setattr(voices, "piper_available", lambda: False)
    monkeypatch.setattr(voices, "edge_tts_available", lambda *a, **k: False)
    monkeypatch.setattr(voices, "piper_voices_dir", lambda: tmp_path / "piper")
    monkeypatch.setattr(speak, "available_engines", lambda: ["espeak-ng"])
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        assert ctrl.ttsEngines == ["espeak-ng"]
        assert "edge-tts is not installed" in ctrl.ttsStatusSummary
        caps = {cap["name"]: cap for cap in ctrl.capabilities}
        assert "TTS" in caps and "edge-tts" in caps and "Piper TTS" in caps
        for cap in ctrl.capabilities:
            assert "pip install" not in cap.get("detail", "").lower()
            assert "pip install" not in cap.get("hint", "").lower()
        assert "TTS:" in ctrl.diagnosticsReport

        # Rate/voice options flow from config to the worker request.
        requests = []
        ctrl.ttsSpeakRequested.disconnect()
        ctrl.ttsSpeakRequested.connect(lambda *a: requests.append(a))
        toasts = []
        ctrl.toastRequested.connect(toasts.append)
        changed = []
        ctrl.ttsChanged.connect(lambda: changed.append(True))
        ctrl.cfg.tts_engine = "edge-tts"
        ctrl.cfg.tts_voice = "ja-JP-NanamiNeural"
        ctrl.cfg.tts_rate = 220
        ctrl.cfg.tts_duck_audio = True
        ctrl.cfg.tts_duck_volume = 25
        ctrl.speakText("hello")
        assert ctrl.ttsSpeaking is True
        assert changed
        req_id, text, options = requests[-1]
        assert text == "hello"
        assert options == {
            "engine": "edge-tts", "voice": "ja-JP-NanamiNeural",
            "rate": 220, "duck": True, "duck_volume": 25,
        }
        ctrl._on_tts_speak_ready(
            req_id - 1, False, "edge-tts", "stale failure")
        assert ctrl.ttsSpeaking is True
        assert not any("stale failure" in t for t in toasts)
        ctrl._on_tts_speak_ready(
            req_id, False, "edge-tts",
            "edge-tts is not installed — enable the optional edge-tts extra")
        assert ctrl.ttsSpeaking is False
        assert "edge-tts is not installed" in ctrl.ttsError
        assert any("Speech failed" in t and "edge-tts is not installed" in t
                   for t in toasts)

        # Auto-read uses the same visible failure path.
        ctrl.cfg.tts_auto_read = True
        ctrl.cfg.tts_target = "source"
        ctrl._auto_speak("source line", "translated line")
        auto_id, auto_text, _ = requests[-1]
        assert auto_text == "source line"
        ctrl._on_tts_speak_ready(
            auto_id, False, "edge-tts", "edge-tts is not installed")
        assert any("Speech failed" in t for t in toasts[-1:])

        # Manual speak with nothing still toasts and does not dispatch.
        before = len(requests)
        ctrl._last_dst = ""
        ctrl.speakText(" ")
        assert len(requests) == before
        assert any("Nothing to speak" in t for t in toasts)

        # Voice discovery + Piper list snapshots with stale-id guards.
        ctrl.ttsVoicesRequested.disconnect()
        ctrl.piperListRequested.disconnect()
        voice_requests = []
        piper_list_requests = []
        ctrl.ttsVoicesRequested.connect(
            lambda *a: voice_requests.append(a))
        ctrl.piperListRequested.connect(
            lambda *a: piper_list_requests.append(a))
        ctrl.refreshTtsVoices()
        assert voice_requests and piper_list_requests
        voice_id = voice_requests[-1][0]
        ctrl._on_tts_voices(voice_id - 1, {"voices": [{"id": "stale"}]})
        assert ctrl.ttsVoices == []
        snap = {
            "voices": [{
                "id": "en", "name": "English", "engine": "espeak-ng",
                "language": "en-gb", "path": "", "metadata": {},
            }],
            "engines": ["espeak-ng"],
            "available_engines": ["espeak-ng"],
            "optional": {
                "piper": {"available": False, "error": "piper missing"},
                "edge-tts": {"available": False, "error": "edge missing"},
            },
            "errors": {},
            "error": "",
        }
        ctrl._on_tts_voices(voice_id, snap)
        assert ctrl.ttsVoices[0]["id"] == "en"
        assert "edge missing" in ctrl.ttsStatusSummary

        piper_list_id = piper_list_requests[-1][0]
        piper_snapshot = {
            "available": True, "installed": True, "status": "ready",
            "error": "", "managed_dir": str(tmp_path / "piper"),
            "cache_dir": "", "base_url": "",
            "voices": [{
                "id": str(tmp_path / "piper" / "en_US-lessac-medium.onnx"),
                "name": "en_US-lessac-medium", "engine": "piper",
                "language": "en_US",
                "path": str(tmp_path / "piper" / "en_US-lessac-medium.onnx"),
                "metadata": {"voice_id": "en_US-lessac-medium",
                             "managed": True},
            }],
            "installed_voices": [],
        }
        ctrl._on_piper_list(piper_list_id - 1, piper_snapshot)
        assert ctrl.piperVoices == []
        ctrl._on_piper_list(piper_list_id, piper_snapshot)
        assert ctrl.piperVoices[0]["name"] == "en_US-lessac-medium"
        assert ctrl.piperAvailable is True

        # Piper download/import/remove lifecycle with progress and errors.
        download_requests = []
        import_requests = []
        remove_requests = []
        cancel_requests = []
        ctrl.piperDownloadRequested.disconnect()
        ctrl.piperImportRequested.disconnect()
        ctrl.piperRemoveRequested.disconnect()
        ctrl.piperCancelRequested.disconnect()
        ctrl.piperDownloadRequested.connect(
            lambda *a: download_requests.append(a))
        ctrl.piperImportRequested.connect(
            lambda *a: import_requests.append(a))
        ctrl.piperRemoveRequested.connect(
            lambda *a: remove_requests.append(a))
        ctrl.piperCancelRequested.connect(
            lambda: cancel_requests.append(True))
        toasts.clear()
        assert ctrl.downloadPiperVoice("en_US-lessac-medium") is True
        assert ctrl.piperBusy is True
        dl_id = download_requests[-1][0]
        assert download_requests[-1][1:] == ("en_US-lessac-medium", "")
        assert ctrl.downloadPiperVoice("other") is False
        assert any("already running" in t.lower() for t in toasts)
        assert ctrl.importPiperVoice("/tmp/x.onnx") is False
        assert ctrl.removePiperVoice("voice") is False

        ctrl._on_piper_progress(dl_id - 1, 0.9, "stale")
        assert ctrl.piperProgress == 0.0
        ctrl._on_piper_progress(dl_id, 0.5, "Downloading")
        assert ctrl.piperProgress == pytest.approx(0.5)
        assert ctrl.piperStage == "Downloading"
        ctrl._on_piper_download_ready(
            dl_id - 1, True, "stale done", piper_snapshot)
        assert ctrl.piperBusy is True
        ctrl._on_piper_download_ready(
            dl_id, False, "download failed: offline", piper_snapshot)
        assert ctrl.piperBusy is False
        assert "download failed" in ctrl.piperError
        assert any("download failed" in t for t in toasts)

        assert ctrl.downloadPiperVoice(
            "https://mirror.test/en_US-lessac-medium.onnx") is True
        dl_id2 = download_requests[-1][0]
        assert download_requests[-1][1] == "en_US-lessac-medium"
        assert download_requests[-1][2] == (
            "https://mirror.test/en_US-lessac-medium.onnx")
        ctrl._on_piper_download_ready(
            dl_id2, True, "Downloaded Piper voice en_US-lessac-medium",
            piper_snapshot)
        assert ctrl.piperBusy is False
        assert ctrl.piperError == ""
        assert any(v.get("engine") == "piper" for v in ctrl.ttsVoices)

        assert ctrl.importPiperVoice("/tmp/model.onnx") is True
        imp_id = import_requests[-1][0]
        ctrl._on_piper_import_ready(
            imp_id, True, "Imported Piper voice model", piper_snapshot)
        assert ctrl.piperBusy is False
        assert ctrl.removePiperVoice("en_US-lessac-medium") is True
        rm_id = remove_requests[-1][0]
        empty_snapshot = dict(piper_snapshot, voices=[], installed_voices=[])
        ctrl._on_piper_remove_ready(
            rm_id, True, "Removed Piper voice en_US-lessac-medium",
            empty_snapshot)
        assert ctrl.piperBusy is False
        assert not any(v.get("engine") == "piper" for v in ctrl.ttsVoices)

        assert ctrl.downloadPiperVoice("en_US-lessac-medium") is True
        busy_id = download_requests[-1][0]
        ctrl.cancelPiperOperation()
        assert cancel_requests
        assert ctrl.piperStage == "Cancelling…"
        assert ctrl.downloadPiperVoice("") is False
        assert ctrl.importPiperVoice("") is False
        assert ctrl.removePiperVoice("") is False

        # Shutdown drops late results and clears in-flight Piper state.
        toasts_before = len(toasts)
        voices_before = list(ctrl.ttsVoices)
        ctrl.shutdown()
        assert ctrl.piperBusy is False
        assert ctrl.ttsSpeaking is False
        ctrl._on_piper_progress(busy_id, 0.9, "late progress")
        ctrl._on_piper_download_ready(
            busy_id, True, "late done", piper_snapshot)
        ctrl._on_tts_voices(ctrl._tts_voices_id, snap)
        ctrl._on_tts_speak_ready(ctrl._tts_speak_id, False, "", "late")
        assert ctrl.ttsVoices == voices_before
        assert len(toasts) == toasts_before
    finally:
        ctrl.shutdown()


# ---------------------------------------------------------------------------
# Config bounds, UI wiring, duck names, packaging metadata
# ---------------------------------------------------------------------------

def test_tts_settings_editor_bounds_and_roundtrip(tmp_path, monkeypatch):
    import crescent.config as cfg_mod
    from crescent.ui.editors import SettingsEditor

    monkeypatch.setattr(cfg_mod, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(cfg_mod, "profiles_dir", lambda: tmp_path / "profiles")
    cfg = AppConfig()
    editor = SettingsEditor(cfg)
    editor.setValue("tts_rate", 999)
    assert editor.values["tts_rate"] == 300
    editor.setValue("tts_rate", 10)
    assert editor.values["tts_rate"] == 80
    editor.setValue("tts_rate", 210)
    editor.setValue("tts_engine", "edge-tts")
    editor.setValue("tts_voice", "ja-JP-NanamiNeural")
    editor.setValue("tts_duck_volume", 999)
    assert editor.values["tts_duck_volume"] == 90
    editor.save()
    loaded = AppConfig.load()
    assert loaded.tts_rate == 210
    assert loaded.tts_engine == "edge-tts"
    assert loaded.tts_voice == "ja-JP-NanamiNeural"
    assert loaded.tts_duck_volume == 90


def test_tts_duck_stream_names_include_new_playback_tools():
    for name in ("pw-play", "ffplay", "mpg123", "edge-tts"):
        props = {"application.process.binary": name, "application.name": name}
        assert duck._is_tts_stream(props), name
    assert not duck._is_tts_stream({
        "application.name": "Cyberpunk 2077",
        "application.process.binary": "wine64-preloader",
    })


def test_tts_qml_and_packaging_metadata():
    root = Path(__file__).resolve().parents[1]
    settings = (root / "src/crescent/ui/qml/settings/GeneralSettings.qml").read_text(
        encoding="utf-8")
    for marker in (
        "tts_rate", "edge-tts", "ttsVoiceCombo", "ttsRefreshVoicesButton",
        "ttsErrorText", "piperManagerCard", "piperDownloadButton",
        "piperImportButton", "piperCancelButton", "downloadPiperVoice",
        "importPiperVoice", "removePiperVoice", "cancelPiperOperation",
        "refreshTtsVoices",
    ):
        assert marker in settings, marker
    labels = (root / "src/crescent/ui/qml/components/Labels.js").read_text(
        encoding="utf-8")
    assert '"edge-tts"' in labels

    pyproject = tomllib.loads(
        (root / "pyproject.toml").read_text(encoding="utf-8"))
    deps = pyproject["project"]["dependencies"]
    extras = pyproject["project"]["optional-dependencies"]
    assert not any("edge-tts" in dep for dep in deps)
    assert any("edge-tts" in dep for dep in extras.get("tts", []))
    assert any("edge-tts" in dep for dep in extras.get("edge-tts", []))

    package_nix = (root / "nix" / "package.nix").read_text(encoding="utf-8")
    assert "withTts ? false" in package_nix
    assert "py.edge-tts" in package_nix
    assert "lib.optionals withTts" in package_nix
    assert "espeak-ng" in package_nix and "piper-tts" in package_nix
    assert "speechd" in package_nix

    flake = (root / "flake.nix").read_text(encoding="utf-8")
    assert "with-tts = crescent.override { withTts = true; };" in flake
    assert "withTts = true;" in flake

    appimage = (root / "scripts" / "build-appimage.sh").read_text(
        encoding="utf-8")
    assert "WITH_TTS" in appimage
    assert "edge-tts>=6.1" in appimage
