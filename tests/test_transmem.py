"""Translation memory: persistence, priority, exchange, history and files."""
from __future__ import annotations

import stat
import threading
import time

import pytest

from crescent.config import AppConfig, Profile
from crescent.history import History
from crescent.textio import transmem
from crescent.textio.transmem import (
    TranslationMemory,
    TranslationMemoryError,
    export_csv_text,
    export_tmx_text,
    normalize_key,
    parse_csv_text,
    parse_tmx_text,
)
from crescent.translate.base import TranslateResult, Translator
from crescent.translate.chain import TranslatorChain
from crescent.ui.worker import InputCancellation, PipelineWorker


class CountingTranslator(Translator):
    name = "counter"

    def __init__(self, text_prefix="provider"):
        self.calls = []
        self._prefix = text_prefix

    def translate(self, text, src="Japanese", dst="English", context=None):
        self.calls.append((text, src, dst, context))
        return TranslateResult(f"{self._prefix}:{text}", self.name)


class CountingCache:
    def __init__(self):
        self.gets = 0
        self.puts = 0
        self.data = {}

    def get(self, key, src, dst, text):
        self.gets += 1
        return self.data.get((key, src, dst, text))

    def put(self, key, src, dst, src_text, dst_text):
        self.puts += 1
        self.data[(key, src, dst, src_text)] = dst_text


def test_persistence_mode_0600_and_corrupt_load(tmp_path):
    path = tmp_path / "tm.json"
    tm = TranslationMemory(path)
    entry = tm.add("Japanese", "English", "こんにちは", "Hello",
                   provider="google", note="greeting")
    assert entry is not None
    assert tm.lookup("Japanese", "English", "こんにちは") == "Hello"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    reloaded = TranslationMemory(path)
    hit = reloaded.get("Japanese", "English", "こんにちは")
    assert hit is not None
    assert hit.dst == "Hello"
    assert hit.provider == "google"
    assert hit.note == "greeting"

    path.write_text("{definitely broken json", encoding="utf-8")
    corrupt = TranslationMemory(path)
    assert corrupt.list() == []
    assert corrupt.lookup("Japanese", "English", "こんにちは") is None
    assert corrupt.stats()["load_error"]
    # The corrupt file is tolerated and can be replaced by a fresh save.
    corrupt.add("Japanese", "English", "こんにちは", "Hi")
    assert TranslationMemory(path).lookup("Japanese", "English", "こんにちは") == "Hi"

    path.write_text('{"version": 1, "entries": [{"src_lang": "Japanese", '
                    '"dst_lang": "English", "src": "ok", "dst": "fine"}, '
                    '"bad", {"src": ""}]}', encoding="utf-8")
    partial = TranslationMemory(path)
    assert [e.dst for e in partial.list()] == ["fine"]


def test_lookup_before_provider_and_cache_for_translate_and_all(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    tm.add("Japanese", "English", "異議あり", "Objection!")

    provider = CountingTranslator()
    cache = CountingCache()
    chain = TranslatorChain(
        [provider], cache=cache, use_cache=True, translation_memory=tm)
    # Prime a stale provider cache entry: TM must win over it.
    cache.data[(chain._cache_provider(provider), "異議あり", "Japanese",
                "English")] = "stale cache"
    before_health = chain.health_snapshot()

    out = chain.translate("異議あり", "Japanese", "English")
    assert out.result is not None
    assert out.result.text == "Objection!"
    assert out.result.provider == "memory"
    assert provider.calls == []
    assert cache.gets == 0 and cache.puts == 0
    assert chain.health_snapshot() == before_health

    out_all = chain.translate_all("異議あり", "Japanese", "English", timeout=5)
    assert out_all.result is not None
    assert out_all.result.provider == "memory"
    assert out_all.result.text == "Objection!"
    assert len(out_all.all_results) == 1
    assert provider.calls == []
    assert cache.gets == 0 and cache.puts == 0
    assert chain.health_snapshot() == before_health

    # Misses still go through the provider/cache path.
    miss = chain.translate("普通", "Japanese", "English")
    assert miss.result is not None and miss.result.provider == "counter"
    assert len(provider.calls) == 1
    assert cache.puts == 1


def test_chain_preserves_empty_and_passthrough_semantics(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    tm.add("English", "French", "hello", "bonjour")
    provider = CountingTranslator()
    chain = TranslatorChain([provider], translation_memory=tm)

    empty = chain.translate("   ", "English", "French")
    assert empty.result is not None and empty.result.text == ""
    assert empty.result.provider == "none"
    assert chain.translate_all("", "English", "French").result.provider == "none"

    passthrough = chain.translate("hello", "French", "French")
    assert passthrough.result is not None
    assert passthrough.result.text == "hello"
    assert passthrough.result.provider == "passthrough"
    assert chain.translate_all("hello", "French", "French").result.provider == "passthrough"
    assert provider.calls == []


def test_tm_hit_without_configured_providers(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    tm.add("Japanese", "English", "はい", "Yes")
    chain = TranslatorChain([], translation_memory=tm)
    out = chain.translate("はい", "Japanese", "English")
    assert out.result is not None and out.result.text == "Yes"
    assert out.result.provider == "memory"


def test_language_and_source_separation_normalization(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    tm.add("Japanese", "English", "  異議  あり ", "Objection!")
    tm.add("Japanese", "French", "異議あり", "Objection !")
    tm.add("Japanese", "English", "異議あり", "Different!")
    assert tm.lookup("japanese", "ENGLISH", "異議 あり") == "Objection!"
    assert tm.lookup("Japanese", "French", "異議あり") == "Objection !"
    assert tm.lookup("Japanese", "English", "異議あり") == "Different!"
    assert tm.lookup("Japanese", "German", "異議あり") is None
    assert normalize_key("ja", "en", " a \r\n b ") == (
        "japanese", "english", "a\nb")


def test_crud_search_stats_and_thread_safety(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    e1 = tm.add("Japanese", "English", "one", "first", note="n1")
    e2 = tm.add("Japanese", "English", "two", "second", metadata={"k": 1})
    assert e1 is not None and e2 is not None
    assert tm.add("Japanese", "English", "one", "ignored", overwrite=False).dst == "first"
    assert tm.lookup("Japanese", "English", "one") == "first"
    assert tm.lookup("Japanese", "English", "missing") is None
    stats = tm.stats()
    assert stats["entries"] == 2 and stats["count"] == 2
    assert stats["lookups"] == 2 and stats["hits"] == 1 and stats["misses"] == 1
    assert stats["pairs"] == {"Japanese→English": 2}

    assert tm.update("Japanese", "English", "one", "FIRST", note="n1b") is not None
    assert tm.update("Japanese", "English", "nope", "x") is None
    assert tm.get("Japanese", "English", "one").dst == "FIRST"
    assert [e.src for e in tm.search("FIRST")] == ["one"]
    assert [e.src for e in tm.search("n1b", case_sensitive=True)] == ["one"]
    assert [e.src for e in tm.list(src_lang="Japanese", dst_lang="English")] == [
        "one", "two"]
    assert tm.list(query="sec")[0].src == "two"
    assert tm.list(limit=1, offset=1)[0].src == "two"

    errors = []
    barrier = threading.Barrier(8)

    def worker(i):
        try:
            barrier.wait(timeout=5)
            tm.add("Japanese", "English", f"thread {i}", f"out {i}")
            tm.lookup("Japanese", "English", f"thread {i}")
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)
    assert errors == []
    assert tm.lookup("Japanese", "English", "thread 3") == "out 3"
    reloaded = TranslationMemory(tmp_path / "tm.json")
    assert len(reloaded.list()) == 10

    assert tm.remove("Japanese", "English", "one") is True
    assert tm.remove("Japanese", "English", "one") is False
    assert len(tm.list()) == 9
    assert tm.clear() == 9
    assert tm.list() == []


def test_csv_roundtrip_unicode_quotes_multiline_and_malformed(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    tm.add("Japanese", "English", 'He said, "hi"', 'Line one\nLine "two"')
    tm.add("French", "English", "Café", "Coffee ☕")
    csv_path = tmp_path / "export.csv"
    assert tm.export_csv(csv_path) == 2
    first_line = csv_path.read_text(encoding="utf-8").splitlines()[0]
    assert first_line == "src_lang,dst_lang,src,dst"

    restored = TranslationMemory(tmp_path / "other.json")
    assert restored.import_csv(csv_path) == 2
    assert restored.lookup("Japanese", "English", 'He said, "hi"') == (
        'Line one\nLine "two"')
    assert restored.lookup("French", "English", "Café") == "Coffee ☕"

    malformed = (
        "src_lang,dst_lang,src,dst\n"
        "Japanese,English,ok,fine\n"
        "Japanese,English,too,many,columns\n"
        "Japanese,English,,empty source\n"
        "Japanese,English,no dst,\n"
        "French,English,deux,deux\n"
    )
    maybe = TranslationMemory(tmp_path / "malformed.json")
    # Malformed rows are skipped; valid rows survive.
    assert maybe.import_csv(malformed) == 2
    assert maybe.lookup("Japanese", "English", "ok") == "fine"
    assert maybe.lookup("French", "English", "deux") == "deux"

    bad_header = TranslationMemory(tmp_path / "bad.json")
    assert bad_header.import_csv("foo,bar\n1,2\n") == 0
    assert bad_header.last_import_errors
    assert bad_header.list() == []

    # Header aliases + BOM are accepted, and quoted unicode survives.
    alias_csv = "\ufeffsource_lang,target_lang,source,translation\n" \
                'Japanese,English,"q,r","say ""yes"""\n'
    assert bad_header.import_csv(alias_csv) == 1
    assert bad_header.lookup("Japanese", "English", "q,r") == 'say "yes"'

    assert parse_csv_text("src_lang,dst_lang,src,dst\n").__len__() == 0
    assert export_csv_text([]).startswith("src_lang,dst_lang,src,dst")


def test_tmx_roundtrip_safe_parsing_and_malformed(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    tm.add("Japanese", "English", "A < B & C", '1 < 2 & "ok"',
           provider="memory", note="quoted")
    tm.add("Japanese", "French", "こんにちは", "Bonjour")
    tmx_path = tmp_path / "export.tmx"
    assert tm.export_tmx(tmx_path) == 2
    xml = tmx_path.read_text(encoding="utf-8")
    assert '<tmx version="1.4">' in xml
    assert "xml:lang=" in xml
    assert "<header" in xml and "<body>" in xml and "<tuv" in xml
    assert "&lt;" in xml and "&amp;" in xml

    restored = TranslationMemory(tmp_path / "other.json")
    assert restored.import_tmx(tmx_path) == 2
    assert restored.lookup("Japanese", "English", "A < B & C") == '1 < 2 & "ok"'
    assert restored.lookup("Japanese", "French", "こんにちは") == "Bonjour"
    assert restored.get("Japanese", "English", "A < B & C").note == "quoted"
    assert restored.get("Japanese", "English", "A < B & C").provider == "memory"

    xml_ns = (
        '<?xml version="1.0"?><tmx version="1.4" xmlns="urn:tmx">'
        '<body><tu><tuv xml:lang="ja-JP"><seg>テスト</seg></tuv>'
        '<tuv xml:lang="en-US"><seg>Test</seg></tuv></tu></body></tmx>'
    )
    ns_store = TranslationMemory(tmp_path / "ns.json")
    assert ns_store.import_tmx(xml_ns) == 1
    assert ns_store.lookup("Japanese", "English", "テスト") == "Test"

    # Unsafe DOCTYPE/ENTITY declarations are rejected fail-soft.
    evil = ('<?xml version="1.0"?><!DOCTYPE foo ['
            '<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            '<tmx version="1.4"><body><tu>'
            '<tuv xml:lang="ja"><seg>&xxe;</seg></tuv>'
            '<tuv xml:lang="en"><seg>leak</seg></tuv>'
            '</tu></body></tmx>')
    safe_store = TranslationMemory(tmp_path / "safe.json")
    assert safe_store.import_tmx(evil) == 0
    assert safe_store.last_import_errors
    assert safe_store.list() == []
    with pytest.raises(TranslationMemoryError):
        parse_tmx_text(evil)

    # Malformed XML, wrong root and size limits never raise from import.
    for bad in ("<tmx><body>", "<not-tmx/>", ""):
        store = TranslationMemory(tmp_path / "bad.json")
        assert store.import_tmx(bad) == 0
        assert store.last_import_errors

    old_limit = transmem.MAX_IMPORT_BYTES
    try:
        transmem.MAX_IMPORT_BYTES = 64
        big = "<tmx version=\"1.4\"><body>" + ("a" * 200) + "</body></tmx>"
        store = TranslationMemory(tmp_path / "big.json")
        assert store.import_tmx(big) == 0
        assert store.last_import_errors
        with pytest.raises(TranslationMemoryError):
            parse_tmx_text(big)
    finally:
        transmem.MAX_IMPORT_BYTES = old_limit

    assert export_tmx_text([]).startswith('<?xml version="1.0"')
    assert parse_tmx_text(export_tmx_text([])) == []


def test_history_override_helper_updates_row_and_memory(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    history = History()
    entry = history.add(
        "こんにちは", "Hello", "google", "rapid",
        src_lang="Japanese", dst_lang="English")
    assert entry is not None
    assert history.update(0, "Hi there") is entry
    assert entry.dst == "Hi there"
    assert history.update(-1, "  ") is None
    assert history.update_entry(entry, "Hi again") is entry
    assert entry.dst == "Hi again"
    assert history.update(99, "nope") is None

    updated = history.set_override(
        entry, "Greetings", tm, src_lang="Japanese", dst_lang="English")
    assert updated is entry
    assert entry.dst == "Greetings"
    assert entry.provider == "memory"
    assert entry.edited is True
    assert tm.lookup("Japanese", "English", "こんにちは") == "Greetings"
    assert history.set_override(entry, "", tm) is None
    assert history.set_override(999, "x", tm) is None


def test_history_model_override_updates_data(qapp, tmp_path):
    from crescent.ui.models import HistoryModel
    tm = TranslationMemory(tmp_path / "tm.json")
    history = History()
    model = HistoryModel(history)
    assert model.add("hello", "salut", "google", "text",
                     src_lang="English", dst_lang="French")
    assert model.setOverride(0, "bonjour", tm, src_lang="English",
                             dst_lang="French")
    assert model.entryAt(0).dst == "bonjour"
    assert model.entryAt(0).provider == "memory"
    assert tm.lookup("English", "French", "hello") == "bonjour"
    assert model.updateEntry(0, "coucou", provider="memory")
    assert model.entryAt(0).dst == "coucou"
    assert not model.updateEntry(99, "x")


def test_worker_file_translation_uses_tm_per_line(tmp_path):
    tm = TranslationMemory(tmp_path / "tm.json")
    tm.add("English", "Turkish", "hello", "Merhaba")
    provider = CountingTranslator("tr")
    chain = TranslatorChain([provider], translation_memory=tm)
    path = tmp_path / "input.txt"
    path.write_text("hello\nworld\n", encoding="utf-8")
    cfg = AppConfig(src_lang="English", dst_lang="Turkish",
                    auto_detect_lang=False)
    worker = PipelineWorker(wayland=False)
    result = worker._translate_file(
        str(path), cfg, Profile(), chain, InputCancellation())
    assert result["failed"] == 0
    assert result["provider"] == "memory"
    assert result["dst_lang"] == "Turkish"
    assert (tmp_path / "luna_input.txt").read_text(encoding="utf-8") == (
        "Merhaba\ntr:world\n")
    assert [call[0] for call in provider.calls] == ["world"]

    # Cancellation still prevents writing even when TM hits exist.
    path.write_text("hello\n", encoding="utf-8")
    (tmp_path / "luna_input.txt").unlink()
    cancel = InputCancellation()
    cancel.set()
    assert worker._translate_file(
        str(path), cfg, Profile(), chain, cancel) == {}
    assert not (tmp_path / "luna_input.txt").exists()


def test_worker_stub_chain_falls_back_to_persisted_tm(tmp_path):
    tm_path = tmp_path / "tm.json"
    tm = TranslationMemory(tm_path)
    tm.add("English", "Turkish", "hello", "Merhaba")

    class StubChain:
        def __init__(self):
            self.calls = []

        def translate(self, text, src, dst, context):
            self.calls.append(text)
            from types import SimpleNamespace
            return SimpleNamespace(
                result=SimpleNamespace(text=f"{dst}:{text}", provider="stub"),
                errors=[])

    chain = StubChain()
    path = tmp_path / "input.txt"
    path.write_text("hello\nbye\n", encoding="utf-8")
    cfg = AppConfig(src_lang="English", dst_lang="Turkish",
                    auto_detect_lang=False)
    result = PipelineWorker(wayland=False)._translate_file(
        str(path), cfg, Profile(), chain, InputCancellation(),
        memory_path=str(tm_path))
    assert result["provider"] == "memory"
    assert chain.calls == ["bye"]
    assert (tmp_path / "luna_input.txt").read_text(encoding="utf-8") == (
        "Merhaba\nTurkish:bye\n")


def test_worker_import_export_tm_roundtrip(tmp_path):
    store_path = tmp_path / "tm.json"
    tm = TranslationMemory(store_path)
    tm.add("Japanese", "English", "テスト", "Test")
    source_csv = tmp_path / "in.csv"
    source_csv.write_text(
        "src_lang,dst_lang,src,dst\nJapanese,English,新しい,New\n",
        encoding="utf-8")

    worker = PipelineWorker(wayland=False)
    imported, exported = [], []
    worker.translationMemoryImportReady.connect(lambda *a: imported.append(a))
    worker.translationMemoryExportReady.connect(lambda *a: exported.append(a))

    worker.importTranslationMemory(1, str(source_csv), "csv", str(store_path))
    assert imported and imported[-1][0] == 1 and imported[-1][1] is True
    assert imported[-1][3]["entries"] == 2
    assert TranslationMemory(store_path).lookup("Japanese", "English", "新しい") == "New"

    out_tmx = tmp_path / "out.tmx"
    worker.exportTranslationMemory(2, str(out_tmx), "auto", str(store_path))
    assert exported and exported[-1][0] == 2 and exported[-1][1] is True
    assert out_tmx.exists() and "<tmx" in out_tmx.read_text(encoding="utf-8")

    stats = []
    worker.translationMemoryStatsReady.connect(lambda *a: stats.append(a))
    worker.translationMemoryStats(3, str(store_path))
    assert stats and stats[-1][1]["entries"] == 2

    # Bad imports report an error instead of crashing the worker.
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("nope\na,b\n", encoding="utf-8")
    worker.importTranslationMemory(4, str(bad_csv), "csv", str(store_path))
    assert imported[-1][0] == 4 and imported[-1][1] is False


def _wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert predicate()


def test_controller_history_override_and_tm_exchange(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    try:
        ctrl.processRequested.disconnect()
        ctrl.cfg.src_lang = "Japanese"
        ctrl.cfg.dst_lang = "English"
        ctrl.cfg.auto_detect_lang = False
        assert ctrl.history_model.add(
            "こんにちは", "Hello", "google", "rapid",
            src_lang="Japanese", dst_lang="English")
        ctrl.editHistoryTranslation(0, "Hi!")
        assert ctrl.history_model.entryAt(0).dst == "Hi!"
        assert ctrl.history_model.entryAt(0).provider == "memory"
        assert ctrl.translationMemoryStats["entries"] == 1
        assert ctrl.translation_memory.lookup(
            "Japanese", "English", "こんにちは") == "Hi!"
        assert any(cap.get("name") == "Translation memory"
                   for cap in ctrl.capabilities)
        assert "Translation memory:" in ctrl.diagnosticsReport

        # Saving an override by source updates current display/history too.
        ctrl._last_src = "こんにちは"
        ctrl._last_dst = "Hi!"
        assert ctrl.saveTranslationOverride("こんにちは", "Greetings")
        assert ctrl.lastDst == "Greetings" and ctrl.lastProvider == "memory"
        assert ctrl.history_model.entryAt(0).dst == "Greetings"
        assert ctrl.translation_memory.lookup(
            "Japanese", "English", "こんにちは") == "Greetings"

        # Invalid edits are rejected with a toast.
        toasts = []
        ctrl.toastRequested.connect(toasts.append)
        assert not ctrl.editHistoryTranslation(0, "   ")
        assert not ctrl.editHistoryTranslation(99, "x")
        assert toasts

        # Import/export run on the worker and report back with guards.
        csv_path = tmp_path / "controller.csv"
        csv_path.write_text(
            "src_lang,dst_lang,src,dst\nJapanese,English,さようなら,Goodbye\n",
            encoding="utf-8")
        ready = []
        ctrl.translationMemoryChanged.connect(lambda: ready.append(True))
        ctrl.importTranslationMemory(str(csv_path), "csv")
        _wait_until(lambda: ctrl.translation_memory.lookup(
            "Japanese", "English", "さようなら") == "Goodbye")
        assert ctrl.translationMemoryStats["entries"] == 2

        out_file = tmp_path / "controller-out.tmx"
        ctrl.exportTranslationMemory(str(out_file), "auto")
        _wait_until(lambda: out_file.exists())
        assert "<tmx" in out_file.read_text(encoding="utf-8")

        # Stale import/export callbacks are ignored.
        before = len(toasts)
        ctrl._on_tm_import_ready(999, True, "stale", {})
        ctrl._on_tm_export_ready(999, True, "stale", {})
        assert len(toasts) == before

        assert ctrl.clearTranslationMemory()
        assert ctrl.translationMemoryStats["entries"] == 0
    finally:
        ctrl.shutdown()
        qapp.processEvents()
