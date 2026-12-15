"""Unified dictionary service, Yomitan import, tokenizer and UI/API wiring."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from crescent.config import AppConfig, Profile
from crescent.dict import service, tokenizer, yomitan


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


def _edict_file(tmp_path: Path) -> Path:
    path = tmp_path / "fixture.edict"
    path.write_text(
        "日本 [にほん] /(n) Japan/the Japanese islands/\n"
        "食べる [たべる] /(v1,vt) to eat/to consume/\n",
        encoding="utf-8",
    )
    return path


def _make_yomitan_zip(path: Path, *, title: str = "Test Dictionary",
                      banks: dict[str, object] | None = None,
                      extra_entries: dict[str, bytes] | None = None,
                      metadata: dict | None = None) -> Path:
    if banks is None:
        banks = {
            "term_bank_1.json": [
                ["日本", "にほん", "n", "", 10, "Japan", 1, ""],
                ["猫", "ねこ", "n,animal", "", 5, [
                    {"type": "text", "text": "cat"},
                    ["feline"],
                ], 2, ""],
            ],
            "term_bank_2.jsonl": (
                '["食べる","たべる","v1", "", 3, "to eat", 3, ""]\n'
                'not-json-line\n'
                '["飲む","のむ","v5", "", 2, "to drink", 4, ""]\n'
            ),
        }
    meta = metadata if metadata is not None else {
        "title": title,
        "revision": "1.0",
        "format": 3,
        "author": "tester",
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.json", json.dumps(meta, ensure_ascii=False))
        for name, payload in banks.items():
            if isinstance(payload, str):
                zf.writestr(name, payload)
            else:
                zf.writestr(name, json.dumps(payload, ensure_ascii=False))
        for name, data in (extra_entries or {}).items():
            zf.writestr(name, data)
    return path


# ---------------------------------------------------------------------------
# Language-aware service selection / merging
# ---------------------------------------------------------------------------

def test_service_offline_first_online_fallback_and_explicit_sources(
        tmp_path, monkeypatch):
    calls = []

    def fake_jisho(word, timeout=10.0):
        calls.append((word, timeout))
        return [{
            "word": word, "reading": "にほん",
            "meanings": ["online definition"], "parts": ["n"],
        }]

    monkeypatch.setattr(service.jisho, "lookup", fake_jisho)
    svc = service.DictionaryService(
        jmdict_path=str(_edict_file(tmp_path)),
        language="Japanese", tokenizer_enabled=False,
        yomitan_dir=tmp_path / "yomitan",
    )
    rows = svc.lookup("日本")
    assert calls == []
    assert rows and rows[0]["word"] == "日本"
    assert rows[0]["reading"] == "にほん"
    assert rows[0]["meanings"] == ["Japan", "the Japanese islands"]
    assert rows[0]["parts"] == ["n"]
    assert rows[0]["source"] == "jmdict"
    for key in ("word", "reading", "meanings", "parts", "source",
                "tokens", "furigana"):
        assert key in rows[0]
    assert rows[0]["tokens"] == [] and rows[0]["furigana"] == ""

    # No offline entry -> online Jisho fallback.
    online = svc.lookup("未知語", timeout=3.5)
    assert calls == [("未知語", 3.5)]
    assert online[0]["source"] == "jisho"
    assert online[0]["meanings"] == ["online definition"]

    # Explicit online source bypasses the available offline dictionary.
    calls.clear()
    explicit_online = svc.lookup("日本", source="jisho")
    assert len(calls) == 1
    assert explicit_online[0]["source"] == "jisho"

    # Explicit offline/jmdict never hit the network; offline_only also blocks.
    calls.clear()
    assert svc.lookup("未知語", source="offline") == []
    assert svc.lookup("未知語", source="jmdict") == []
    assert svc.lookup("未知語", online=False) == []
    assert calls == []

    # Other languages: French skips JMdict and gets no online fallback.
    calls.clear()
    assert svc.lookup("bonjour", language="French") == []
    assert calls == []
    # English still uses Jisho as a sensible online fallback.
    assert svc.lookup("eat", language="English")[0]["source"] == "jisho"
    assert calls and calls[0][0] == "eat"

    # Empty queries never touch network or dictionaries.
    assert svc.lookup("   ") == []


def test_service_merges_dedups_caps_and_handles_errors(
        tmp_path, monkeypatch):
    jmdict_file = _edict_file(tmp_path)
    svc = service.DictionaryService(
        jmdict_path=str(jmdict_file),
        language="Japanese", tokenizer_enabled=False,
        yomitan_dir=tmp_path / "yomitan",
    )
    zip_path = _make_yomitan_zip(tmp_path / "dict.zip")
    imported = svc.import_yomitan(zip_path)
    assert imported["ok"] is True

    rows = svc.lookup("日本", source="offline")
    assert len(rows) == 1
    assert set(rows[0]["source"].split("+")) == {"jmdict", "yomitan"}
    assert "Japan" in rows[0]["meanings"]
    assert "Japan" in rows[0]["meanings"] and len(rows[0]["meanings"]) <= 3
    assert len(rows[0]["parts"]) <= 2

    # Explicit Yomitan source returns the imported row metadata.
    ym = svc.lookup("猫", source="yomitan")
    assert ym and ym[0]["word"] == "猫"
    assert ym[0]["source"] == "yomitan"
    assert "cat" in ym[0]["meanings"]
    assert "feline" in ym[0]["meanings"]

    # Merging duplicate online rows caps meanings/parts and keeps keys.
    monkeypatch.setattr(service.jisho, "lookup", lambda word, timeout=10.0: [
        {"word": "dupe", "reading": "dupe", "meanings": ["a", "b", "c"],
         "parts": ["p1", "p2"]},
        {"word": "dupe", "reading": "dupe", "meanings": ["b", "d", "e"],
         "parts": ["p2", "p3"]},
    ])
    merged = svc.lookup("dupe", source="jisho")
    assert len(merged) == 1
    assert merged[0]["meanings"] == ["a", "b", "c"]
    assert merged[0]["parts"] == ["p1", "p2"]
    assert merged[0]["source"] == "jisho"

    # A failing online backend fails soft to [].
    def boom(word, timeout=10.0):
        raise RuntimeError("network down")

    monkeypatch.setattr(service.jisho, "lookup", boom)
    assert svc.lookup("nothing", source="jisho") == []


def test_legacy_dict_lookup_remains_compatible(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("CRESCENT_DICT_DIR", str(tmp_path / "empty"))
    service.reset_default_service()
    monkeypatch.setattr(service.jisho, "lookup", lambda word, timeout=10.0: [{
        "word": word, "reading": "", "meanings": ["legacy"],
        "parts": ["n"],
    }])
    from crescent.dict import lookup as legacy_lookup

    rows = legacy_lookup("legacy")
    assert rows and rows[0]["word"] == "legacy"
    for key in ("word", "reading", "meanings", "parts"):
        assert key in rows[0]
    assert legacy_lookup("") == []


# ---------------------------------------------------------------------------
# Yomitan import / list / remove / security
# ---------------------------------------------------------------------------

def test_yomitan_import_list_lookup_and_remove(tmp_path):
    target = tmp_path / "yomitan"
    zip_path = _make_yomitan_zip(
        tmp_path / "jp.zip", title="日本語辞書",
        metadata={"title": "日本語辞書", "revision": "2.1",
                  "author": "someone", "format": 3})
    result = yomitan.import_zip(zip_path, target_dir=target)
    assert result["ok"] is True, result
    assert result["title"] == "日本語辞書"
    assert result["entries"] == 4
    stored = list(target.iterdir())
    assert stored
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in stored
               if path.is_file())

    listed = yomitan.list_dictionaries(target)
    assert len(listed) == 1
    meta = listed[0]
    assert meta["title"] == "日本語辞書"
    assert meta["revision"] == "2.1"
    assert meta["author"] == "someone"
    assert meta["entries"] == 4

    rows = yomitan.lookup("猫", target_dir=target)
    assert rows and rows[0]["word"] == "猫"
    assert rows[0]["source"] == "yomitan"
    assert rows[0]["dictionary"] == "日本語辞書"
    assert "cat" in rows[0]["meanings"]
    assert yomitan.lookup("食べる", target_dir=target)
    assert yomitan.lookup("存在しない", target_dir=target) == []

    # Re-import replaces the stored dictionary instead of duplicating it.
    again = yomitan.import_zip(zip_path, target_dir=target)
    assert again["ok"] is True
    assert len(yomitan.list_dictionaries(target)) == 1

    removed = yomitan.remove_dictionary(meta["id"], target)
    assert removed["ok"] is True
    assert yomitan.list_dictionaries(target) == []
    assert yomitan.lookup("猫", target_dir=target) == []
    missing = yomitan.remove_dictionary("nonexistent", target)
    assert missing["ok"] is False
    assert "not found" in missing["error"].lower()


def test_yomitan_corrupt_and_security_limits(tmp_path):
    target = tmp_path / "store"
    corrupt = tmp_path / "corrupt.zip"
    corrupt.write_bytes(b"not a zip archive")
    result = yomitan.import_zip(corrupt, target_dir=target)
    assert result["ok"] is False
    assert "invalid" in result["error"].lower()
    assert not target.exists() or not list(target.iterdir())

    no_index = tmp_path / "noindex.zip"
    with zipfile.ZipFile(no_index, "w") as zf:
        zf.writestr("term_bank_1.json", "[]")
    missing = yomitan.import_zip(no_index, target_dir=target)
    assert missing["ok"] is False and "index.json" in missing["error"]

    traversal = tmp_path / "traversal.zip"
    evil_target = tmp_path / "evil.txt"
    with zipfile.ZipFile(traversal, "w") as zf:
        zf.writestr("index.json", json.dumps({"title": "Evil"}))
        zf.writestr("term_bank_1.json", json.dumps(
            [["x", "x", "", "", 0, "x"]]))
        zf.writestr("../evil.txt", "bad")
    blocked = yomitan.import_zip(traversal, target_dir=target)
    assert blocked["ok"] is False
    assert "unsafe path" in blocked["error"].lower()
    assert not evil_target.exists()
    assert not target.exists() or not list(target.iterdir())

    valid = _make_yomitan_zip(tmp_path / "valid.zip", title="Limits")
    too_many = yomitan.import_zip(valid, target_dir=target, max_entries=2)
    assert too_many["ok"] is False and "too many" in too_many["error"]
    too_large = yomitan.import_zip(valid, target_dir=target, max_entry_bytes=8)
    assert too_large["ok"] is False and "too large" in too_large["error"]
    total_limit = yomitan.import_zip(valid, target_dir=target, max_total_bytes=16)
    assert total_limit["ok"] is False and "size limit" in total_limit["error"]

    # No term banks / empty banks fail soft.
    empty_bank = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty_bank, "w") as zf:
        zf.writestr("index.json", json.dumps({"title": "Empty"}))
        zf.writestr("term_bank_1.json", "[]")
    empty = yomitan.import_zip(empty_bank, target_dir=target)
    assert empty["ok"] is False
    assert not target.exists() or not list(target.iterdir())


# ---------------------------------------------------------------------------
# Optional tokenizer / furigana
# ---------------------------------------------------------------------------

def test_tokenizer_missing_degrades_and_never_suggests_pip(
        tmp_path, monkeypatch):
    tokenizer.reset()
    monkeypatch.setattr(tokenizer, "_module_present", lambda name: False)
    monkeypatch.setattr(
        tokenizer, "_load_tagger",
        lambda: (_ for _ in ()).throw(
            tokenizer.TokenizerUnavailableError(
                tokenizer.MISSING_DEPENDENCY_MESSAGE)))
    info = tokenizer.diagnostics()
    assert info["available"] is False
    assert "not installed" in info["error"].lower()
    assert "pip install" not in info["error"].lower()
    assert "pip install" not in info["hint"].lower()
    assert tokenizer.tokenize("日本") == []
    assert tokenizer.furigana("日本") == ""

    svc = service.DictionaryService(
        jmdict_path=str(_edict_file(tmp_path)),
        language="Japanese", tokenizer_enabled=True,
    )
    rows = svc.lookup("日本", source="jmdict")
    assert rows and rows[0]["tokens"] == []
    assert rows[0]["furigana"] == ""


def test_tokenizer_fake_present_adds_tokens_and_furigana(tmp_path, monkeypatch):
    class FakeNode:
        def __init__(self, surface, kana, pos="noun"):
            self.surface = surface
            self.feature = SimpleNamespace(kana=kana, pos1=pos, lemma=surface)

    class FakeTagger:
        def __call__(self, text):
            return [FakeNode("日本", "にほん"), FakeNode("語", "ご")]

    monkeypatch.setattr(tokenizer, "_load_tagger", lambda: FakeTagger())
    monkeypatch.setattr(tokenizer, "_tagger", FakeTagger())
    tokens = tokenizer.tokenize("日本語")
    assert [t["surface"] for t in tokens] == ["日本", "語"]
    assert tokens[0]["reading"] == "にほん"
    furi = tokenizer.furigana("日本語")
    assert "日本(にほん)" in furi and "語(ご)" in furi

    svc = service.DictionaryService(
        jmdict_path=str(_edict_file(tmp_path)),
        language="Japanese", tokenizer_enabled=True,
    )
    rows = svc.lookup("日本", source="jmdict")
    assert rows and rows[0]["tokens"][0]["reading"] == "にほん"
    assert "日本(にほん)" in rows[0]["furigana"]

    # Disabling the option in config/service omits token metadata cleanly.
    rows_off = svc.lookup("日本", source="jmdict", use_tokenizer=False)
    assert rows_off[0]["tokens"] == [] and rows_off[0]["furigana"] == ""
    tokenizer.reset()


def test_tokenizer_module_import_is_lazy():
    code = (
        "import sys\n"
        "import crescent.dict.service as svc\n"
        "assert 'fugashi' not in sys.modules\n"
        "import crescent.dict.tokenizer as tok\n"
        "assert 'fugashi' not in sys.modules\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], check=False, capture_output=True,
        text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------------------
# Capabilities / diagnostics
# ---------------------------------------------------------------------------

def test_service_diagnostics_and_capabilities(tmp_path):
    svc = service.DictionaryService(
        jmdict_path=str(_edict_file(tmp_path)),
        language="Japanese", tokenizer_enabled=True,
        yomitan_dir=tmp_path / "yomitan",
    )
    snap = svc.diagnostics()
    for key in ("source", "language", "jmdict", "yomitan", "tokenizer",
                "online", "capabilities"):
        assert key in snap
    assert snap["jmdict"]["available"] is True
    assert snap["yomitan"]["count"] == 0
    caps = {cap["name"]: cap for cap in snap["capabilities"]}
    assert "JMdict offline" in caps
    assert caps["JMdict offline"]["ok"] is True
    assert "Yomitan dictionaries" in caps
    assert caps["Yomitan dictionaries"]["ok"] is False
    assert "Japanese tokenizer" in caps
    for cap in snap["capabilities"]:
        assert "pip install" not in cap.get("detail", "").lower()
        assert "pip install" not in cap.get("hint", "").lower()

    zip_path = _make_yomitan_zip(tmp_path / "dict.zip")
    assert svc.import_yomitan(zip_path)["ok"] is True
    snap2 = svc.diagnostics()
    assert snap2["yomitan"]["count"] == 1
    caps2 = {cap["name"]: cap for cap in snap2["capabilities"]}
    assert caps2["Yomitan dictionaries"]["ok"] is True
    assert "1 imported" in caps2["Yomitan dictionaries"]["detail"]
    assert svc.remove_yomitan("Test Dictionary")["ok"] is True
    assert svc.diagnostics()["yomitan"]["count"] == 0


# ---------------------------------------------------------------------------
# Worker / controller / config / network wiring
# ---------------------------------------------------------------------------

def test_worker_lookup_uses_configured_service(qapp, tmp_path, monkeypatch):
    from crescent.ui.worker import PipelineWorker

    calls = []

    def fake_lookup(word, **kwargs):
        calls.append((word, kwargs))
        return [{"word": word, "reading": "にほん",
                 "meanings": ["Japan"], "parts": ["n"],
                 "source": "jmdict", "tokens": [], "furigana": ""}]

    monkeypatch.setattr(service, "lookup", fake_lookup)
    worker = PipelineWorker(wayland=False)
    worker.cfg = AppConfig(
        dict_source="offline", dict_jmdict_path=str(_edict_file(tmp_path)),
        dict_online_fallback=False, dict_tokenizer=False)
    worker.profile = Profile(name="p", src_lang="Japanese")
    ready = []
    worker.dictReady.connect(lambda *args: ready.append(args))
    worker.lookupWord(7, "日本")
    assert len(ready) == 1
    req_id, word, rows, err = ready[0]
    assert (req_id, word, err) == (7, "日本", "")
    assert rows[0]["word"] == "日本"
    assert calls and calls[0][0] == "日本"
    kwargs = calls[0][1]
    assert kwargs["source"] == "offline"
    assert kwargs["language"] == "Japanese"
    assert kwargs["online"] is False
    assert kwargs["use_tokenizer"] is False
    assert kwargs["jmdict_path"] == str(_edict_file(tmp_path))

    monkeypatch.setattr(service, "lookup", lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("boom")))
    worker.lookupWord(8, "bad")
    assert ready[-1][0] == 8 and ready[-1][3] == "boom"
    assert ready[-1][2] == []


def test_controller_dictionary_background_state_and_stale_guards(
        qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    import crescent.pipeline as pipeline_mod
    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))

    main_thread = threading.current_thread().ident
    lookup_started = threading.Event()
    lookup_release = threading.Event()
    lookup_threads = []

    def fake_lookup(word, **kwargs):
        lookup_threads.append(threading.current_thread().ident)
        lookup_started.set()
        lookup_release.wait(5.0)
        return [{"word": word, "reading": "にほん",
                 "meanings": ["Japan"], "parts": ["n"],
                 "source": "jisho" if kwargs.get("source") == "jisho" else "jmdict",
                 "tokens": [], "furigana": ""}]

    monkeypatch.setattr(service, "lookup", fake_lookup)
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    toasts: list[str] = []
    ctrl.toastRequested.connect(toasts.append)
    try:
        caps = {cap["name"]: cap for cap in ctrl.capabilities}
        assert "JMdict offline" in caps
        assert "Yomitan dictionaries" in caps
        assert "Japanese tokenizer" in caps
        for cap in caps.values():
            assert "pip install" not in cap.get("detail", "").lower()
            assert "pip install" not in cap.get("hint", "").lower()
        assert "Dictionary:" in ctrl.diagnosticsReport
        assert ctrl.dictSource == "auto"
        assert ctrl.dictSourceChoices == [
            "auto", "offline", "jmdict", "yomitan", "jisho"]

        ctrl.setDictSource("jisho")
        assert ctrl.dictSource == "jisho"
        assert ctrl.cfg.dict_source == "jisho"
        assert _wait_qt(
            lambda: getattr(ctrl._worker.cfg, "dict_source", "") == "jisho")

        ctrl.lookupWord("日本")
        assert lookup_started.wait(3.0)
        assert lookup_threads and lookup_threads[-1] != main_thread
        lookup_release.set()
        assert _wait_qt(lambda: ctrl.dictResults)
        assert ctrl.dictQuery == "日本"
        assert ctrl.dictResults[0]["source"] == "jisho"

        # Stale request ids are dropped silently.
        stale = ctrl._dict_req_id - 1
        ctrl._on_dict_result(stale, "old", [{"word": "old"}], "")
        assert ctrl.dictResults[0]["word"] == "日本"
        assert ctrl.clearDictResults() is None
        assert ctrl.dictResults == [] and ctrl.dictQuery == ""

        # Download runs on the worker thread and updates status/capabilities.
        dl_started = threading.Event()
        dl_release = threading.Event()
        dl_threads = []

        def fake_download(**kwargs):
            dl_threads.append(threading.current_thread().ident)
            dl_started.set()
            dl_release.wait(5.0)
            return {"ok": True, "entries": 2, "error": ""}

        monkeypatch.setattr(service, "download_jmdict", fake_download)
        monkeypatch.setattr(service, "diagnostics", lambda **kwargs: {
            "source": "jisho", "language": "auto",
            "jmdict": {"available": True, "entries": 2, "source": "jmdict"},
            "yomitan": {"count": 0, "dictionaries": []},
            "tokenizer": {"available": False, "hint": ""},
            "online": {"jisho": True},
        })
        ctrl.downloadJmdict()
        assert ctrl.dictBusy is True
        assert dl_started.wait(3.0)
        assert dl_threads and dl_threads[-1] != main_thread
        dl_release.set()
        assert _wait_qt(lambda: not ctrl.dictBusy)
        assert ctrl.dictJmdictAvailable is True
        assert ctrl.dictJmdictDetail.startswith("2 entries")
        assert any("Offline dictionary" in t for t in toasts)
        caps = {cap["name"]: cap for cap in ctrl.capabilities}
        assert caps["JMdict offline"]["ok"] is True

        # Stale download result cannot clear/alter state.
        ctrl._dict_error = "keep"
        ctrl._on_dict_download_ready(
            ctrl._dict_download_id - 1, False, "stale", {})
        assert ctrl._dict_error == "keep"

        # Yomitan import/remove run in the background too.
        imp_started = threading.Event()
        imp_release = threading.Event()
        imp_threads = []

        def fake_import(path):
            imp_threads.append(threading.current_thread().ident)
            imp_started.set()
            imp_release.wait(5.0)
            return {"ok": True, "title": "Test Dictionary", "entries": 4,
                    "id": "test", "error": ""}

        monkeypatch.setattr(service, "import_yomitan", fake_import)
        ctrl.importYomitan("/tmp/test.zip")
        assert imp_started.wait(3.0)
        assert imp_threads and imp_threads[-1] != main_thread
        imp_release.set()
        assert _wait_qt(lambda: not ctrl.dictBusy)
        assert any("Imported Yomitan dictionary" in t for t in toasts)

        monkeypatch.setattr(
            service, "remove_yomitan",
            lambda ident: {"ok": True, "id": "test", "title": "Test Dictionary",
                           "error": ""})
        ctrl.removeYomitan("test")
        assert _wait_qt(lambda: not ctrl.dictBusy)
        assert any("Removed Yomitan dictionary" in t for t in toasts)

        # Status refresh uses the dedicated request path and drops stale ids.
        ctrl.refreshDictStatus()
        assert _wait_qt(lambda: "jmdict" in ctrl.dictStatus)
    finally:
        lookup_release.set()
        ctrl.shutdown()


def test_controller_import_dialog_wiring(qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    import crescent.pipeline as pipeline_mod
    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))
    from PySide6.QtWidgets import QFileDialog

    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    requested = []
    ctrl.dictImportRequested.disconnect()
    ctrl.dictImportRequested.connect(lambda rid, path: requested.append((rid, path)))
    try:
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName",
            lambda *args, **kwargs: (str(tmp_path / "my dict.zip"), ""))
        ctrl.importYomitanDialog()
        assert requested and requested[-1][1].endswith("my dict.zip")
        assert ctrl.dictBusy is True
        ctrl._on_dict_import_ready(
            ctrl._dict_import_id, True, "Imported", {
                "source": "auto", "jmdict": {"available": False},
                "yomitan": {"count": 1, "dictionaries": [{
                    "id": "my-dict", "title": "My Dict", "entries": 3}]},
                "tokenizer": {"available": False},
            })
        assert ctrl.dictBusy is False
        assert ctrl.yomitanDictionaries[0]["title"] == "My Dict"
        # Cancelled dialog does nothing.
        ctrl.dictImportRequested.disconnect()
        ctrl.dictImportRequested.connect(lambda rid, path: requested.append((rid, path)))
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            lambda *args, **kwargs: ("", ""))
        before = len(requested)
        ctrl.importYomitanDialog()
        assert len(requested) == before
    finally:
        ctrl.shutdown()


def test_network_api_dictionary_uses_unified_service(monkeypatch):
    calls = []

    def fake_lookup(word, **kwargs):
        calls.append((word, kwargs))
        return [{"word": word, "reading": "にほん",
                 "meanings": ["Japan"], "parts": ["n"],
                 "source": "jmdict", "tokens": [], "furigana": ""}]

    monkeypatch.setattr(service, "lookup", fake_lookup)
    from crescent.network.server import ApiServer

    srv = ApiServer(host="127.0.0.1", port=0)
    assert srv.start()
    try:
        url = (f"http://127.0.0.1:{srv.port}/api/dictionary"
               "?word=%E6%97%A5%E6%9C%AC&source=offline&lang=Japanese")
        with urllib.request.urlopen(url, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["word"] == "日本"
        assert data["results"][0]["source"] == "jmdict"
        assert calls and calls[-1][0] == "日本"
        assert calls[-1][1]["language"] == "Japanese"
        assert calls[-1][1]["source"] == "offline"

        # Legacy request without query params still works via unified service.
        url2 = f"http://127.0.0.1:{srv.port}/api/dictionary?word=test"
        with urllib.request.urlopen(url2, timeout=5) as resp:
            data2 = json.loads(resp.read().decode("utf-8"))
        assert data2["results"][0]["word"] == "test"
        assert calls[-1][1]["language"] == "Japanese"
    finally:
        srv.stop()

    # Injectable legacy callable accepting only the word still works.
    srv2 = ApiServer(
        host="127.0.0.1", port=0,
        dict_lookup=lambda word: [{"word": word, "reading": "",
                                   "meanings": ["x"], "parts": []}])
    assert srv2.start()
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{srv2.port}/api/dictionary?word=x",
                timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        assert payload["results"][0]["word"] == "x"
    finally:
        srv2.stop()


def test_dictionary_config_roundtrip_editor_and_diagnostics_safe(
        qapp, tmp_path, monkeypatch):
    import crescent.config as config_mod
    from crescent.logging_setup import _safe_config_summary
    from crescent.ui.editors import SettingsEditor

    monkeypatch.setattr(config_mod, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config_mod, "profiles_dir", lambda: tmp_path / "profiles")
    cfg = AppConfig(
        dict_source="offline",
        dict_jmdict_path="/tmp/jmdict.edict",
        dict_online_fallback=False,
        dict_tokenizer=False,
    )
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.dict_source == "offline"
    assert loaded.dict_jmdict_path == "/tmp/jmdict.edict"
    assert loaded.dict_online_fallback is False
    assert loaded.dict_tokenizer is False
    parsed = AppConfig.from_dict({
        "dict_source": "jisho",
        "dict_online_fallback": "false",
        "dict_tokenizer": "true",
        "dict_jmdict_path": "/data/x",
    })
    assert parsed.dict_source == "jisho"
    assert parsed.dict_online_fallback is False
    assert parsed.dict_tokenizer is True
    assert parsed.dict_jmdict_path == "/data/x"

    summary = _safe_config_summary(cfg)
    assert summary["dict_source"] == "offline"
    assert summary["dict_online_fallback"] is False
    assert summary["dict_tokenizer"] is False

    editor = SettingsEditor(cfg)
    assert editor.values["dict_source"] == "offline"
    editor.setValue("dict_source", "yomitan")
    assert editor.values["dict_source"] == "yomitan"
    qapp.processEvents()
