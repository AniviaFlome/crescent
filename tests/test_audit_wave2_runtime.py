"""TDD regression tests for Wave 2 runtime, leak, and concurrency fixes (BUG-06 to BUG-11)."""
from __future__ import annotations

import threading
import time
import urllib.request


# ── BUG-06: searchHookText must not crash with Q_ARG(object, ...) ──────────
def test_search_hook_text_uses_signal_not_q_arg(qapp, tmp_path, monkeypatch):
    from PySide6.QtTest import QTest

    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        class _FakeHook:
            backend = type("B", (), {"status": type("S", (), {"attached": True})()})()

            def search_hooks(self, q):
                return [{"hook_code": "H@1234", "preview": q}]

            def detach(self):
                pass

        ctrl._hook = _FakeHook()
        ctrl.searchHookText("hello")
        deadline = time.monotonic() + 2.0
        while not ctrl._hook_search_results and time.monotonic() < deadline:
            QTest.qWait(20)
        assert ctrl._hook_search_results == [{"hook_code": "H@1234", "preview": "hello"}]
    finally:
        ctrl.shutdown()


# ── BUG-07: GTK overlay io_add_watch must watch IO_HUP | IO_ERR ───────────
def test_overlay_layer_watches_hup_and_err():
    from pathlib import Path

    src = Path("src/crescent/ui/overlay_layer.py").read_text(encoding="utf-8")
    assert "IO_HUP" in src
    assert "IO_ERR" in src


# ── BUG-08: HTTP API closes TranslatorChain & TranslationCache closes on fail
def test_api_server_closes_translator_chain():
    from crescent.network.server import ApiServer
    from crescent.translate.base import TranslateResult
    from crescent.translate.chain import ChainResult

    closed = []

    class _FakeChain:
        def __init__(self):
            self.translators = [type("T", (), {"name": "fake"})()]

        def translate(self, text, src, dst, ctx):
            return ChainResult(TranslateResult("hi", "fake"), [], [])

        def close(self):
            closed.append(True)

    srv = ApiServer(host="127.0.0.1", port=0, chain_factory=_FakeChain)
    assert srv.start()
    try:
        base = f"http://127.0.0.1:{srv.port}"
        with urllib.request.urlopen(f"{base}/api/list/translator", timeout=2) as r:
            assert r.status == 200
        with urllib.request.urlopen(f"{base}/api/translate?text=hello", timeout=2) as r:
            assert r.status == 200
        assert len(closed) == 2
    finally:
        srv.stop()


def test_translation_cache_closes_conn_on_init_error(tmp_path, monkeypatch):
    import sqlite3

    from crescent.translate.cache import TranslationCache

    closed = []

    class _FakeConn:
        def execute(self, *a, **kw):
            raise sqlite3.DatabaseError("corrupt")

        def close(self):
            closed.append(True)

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: _FakeConn())
    cache = TranslationCache(tmp_path)
    assert cache._db is None
    assert closed == [True]


# ── BUG-09: Concurrent duck_audio() refcounting ────────────────────────────
def test_duck_audio_concurrent_refcount_restores_original_volume(monkeypatch):
    from crescent.tts import duck

    duck._DUCKED.clear()
    vol = {42: 100}

    monkeypatch.setattr(duck.shutil, "which", lambda cmd: "/usr/bin/pactl")
    monkeypatch.setattr(
        duck, "_list_sink_inputs",
        lambda: [(42, vol[42], {"application.name": "game"})],
    )
    monkeypatch.setattr(
        duck, "_set_sink_input_volume",
        lambda idx, pct: vol.__setitem__(idx, pct),
    )

    entered_b = threading.Event()
    exit_a = threading.Event()
    exit_b = threading.Event()

    def run_a():
        with duck.duck_audio(30):
            entered_b.wait(timeout=2.0)
            exit_a.wait(timeout=2.0)

    def run_b():
        with duck.duck_audio(30):
            entered_b.set()
            exit_b.wait(timeout=2.0)

    t_a = threading.Thread(target=run_a)
    t_b = threading.Thread(target=run_b)
    t_a.start()
    time.sleep(0.05)
    t_b.start()
    assert entered_b.wait(timeout=2.0)
    # Volume must not be double-ducked (stays 30, not 9)
    assert vol[42] == 30
    # A exits first -> B is still active, so volume stays 30
    exit_a.set()
    t_a.join(timeout=2.0)
    assert vol[42] == 30
    # B exits -> volume restores to original 100, NOT 30
    exit_b.set()
    t_b.join(timeout=2.0)
    assert vol[42] == 100


# ── BUG-10: hotkeys.py close() joins pump thread & resets state ────────────
def test_hotkeys_close_joins_and_clears_pump_thread():
    from crescent.hotkeys import GlobalShortcutsPortal

    p = GlobalShortcutsPortal()
    started = threading.Event()

    def fake_pump():
        started.set()
        while not p._pump_stop.is_set():
            time.sleep(0.01)

    t = threading.Thread(target=fake_pump, daemon=True)
    p._pump_thread = t
    p._ctx = object()
    p._callback = lambda _id: None
    t.start()
    assert started.wait(timeout=1.0)
    p.close()
    assert not t.is_alive()
    assert p._pump_thread is None
    assert p._ctx is None
    assert p._callback is None


# ── BUG-11: capture/screenshot.py uses dedicated GLib.MainContext ──────────
def test_screenshot_uses_dedicated_glib_main_context():
    from pathlib import Path

    src = Path("src/crescent/capture/screenshot.py").read_text(encoding="utf-8")
    assert "MainContext.new()" in src
    assert "push_thread_default" in src
    assert "pop_thread_default" in src
