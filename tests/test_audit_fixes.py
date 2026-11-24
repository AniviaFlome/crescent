"""Regression tests for all audit fixes, IPC, and opt-in game context/glossary."""
from __future__ import annotations

import io
import threading
import urllib.error
from pathlib import Path

import pytest

from crescent.config import (
    AppConfig,
    Profile,
    Region,
    parse_glossary,
    parse_replace_rules,
)
from crescent.hook.unity import build_agent
from crescent.hotkeys import GlobalShortcutsPortal, qt_to_xdg_trigger
from crescent.ipc import IpcServer, send_command
from crescent.ocr.online import _LANG as OCRSPACE_LANG
from crescent.ocr.pipeline import OcrPipeline, OcrResult, _sort_vertical_rtl
from crescent.ocr.preprocess import preprocess_array
from crescent.ocr.rapid import RapidOcrEngine
from crescent.ocr.recmodels import select_preset
from crescent.ocr.tesseract import TesseractEngine
from crescent.pipeline import CaptureService, TranslationPipeline
from crescent.textprocess import TextProcessor, _dedup_repeat_chars
from crescent.textutils import guess_source_lang
from crescent.translate.base import TranslateError, TranslateResult, Translator
from crescent.translate.bing import _LANG as BING_LANG
from crescent.translate.cache import TranslationCache
from crescent.translate.chain import TranslatorChain
from crescent.translate.deepl import _LANG as DEEPL_LANG
from crescent.translate.deepl import DeepLTranslator
from crescent.translate.google import _LANG as GOOGLE_LANG
from crescent.translate.libre import _LANG as LIBRE_LANG
from crescent.translate.lingva import _LANG as LINGVA_LANG
from crescent.translate.mymemory import _LANG as MYMEMORY_LANG
from crescent.translate.ollama import _TG_LANG, _post_generate

# -- Text processing ---------------------------------------------------------

def test_dedup_repeat_chars_preserves_numbers_and_punctuation():
    assert _dedup_repeat_chars("1000") == "1000"
    assert _dedup_repeat_chars("$100,000") == "$100,000"
    assert _dedup_repeat_chars("...") == "..."
    assert _dedup_repeat_chars("Wait...") == "Wait..."
    assert _dedup_repeat_chars("Objection!!!") == "Objection!!!"
    assert _dedup_repeat_chars("ぐわあああ") == "ぐわあああ"
    # Uniform hook-style repetition still collapses cleanly.
    assert _dedup_repeat_chars("AAABBB") == "AB"
    assert _dedup_repeat_chars("あああいいい") == "あい"


def test_parse_glossary_and_replace_rules():
    entries = parse_glossary("# comment\nObjection! = İtirazım var!\n成歩堂 -> Phoenix Wright\n")
    assert entries == [
        {"src": "Objection!", "dst": "İtirazım var!"},
        {"src": "成歩堂", "dst": "Phoenix Wright"},
    ]
    rules = parse_replace_rules("l'm => I'm\nre:\\b0bjection\\b => Objection\n")
    tp = TextProcessor(rules=rules)
    assert tp.process("l'm yelling 0bjection!") == "I'm yelling Objection!"


# -- Language detection & complete 11-language support -----------------------

def test_guess_source_lang_distinguishes_chinese_japanese_russian_turkish():
    assert guess_source_lang("你好世界") == "Chinese (Simplified)"
    assert guess_source_lang("異議あり！") == "Japanese"
    assert guess_source_lang("안녕하세요") == "Korean"
    assert guess_source_lang("Привет мир") == "Russian"
    assert guess_source_lang("Şimdi başla") == "Turkish"
    assert guess_source_lang("Hold it!") == "English"

    # Kanji-only Japanese stays Japanese when src_lang is Japanese.
    cfg_jp = AppConfig(src_lang="Japanese", auto_detect_lang=True)
    assert cfg_jp.resolve_src_lang(Profile(), "証言")[0] == "Japanese"
    cfg_auto = AppConfig(src_lang="auto", auto_detect_lang=True)
    assert cfg_auto.resolve_src_lang(Profile(), "测试文本")[0] == "Chinese (Simplified)"


def test_all_ui_languages_mapped_in_every_provider():
    ui_langs = [
        "Japanese", "English", "Chinese (Simplified)", "Chinese (Traditional)",
        "Korean", "French", "German", "Spanish", "Portuguese", "Russian", "Turkish",
    ]
    for name, table in (
        ("google", GOOGLE_LANG),
        ("deepl", DEEPL_LANG),
        ("translategemma", _TG_LANG),
        ("bing", BING_LANG),
        ("lingva", LINGVA_LANG),
        ("mymemory", MYMEMORY_LANG),
        ("libre", LIBRE_LANG),
        ("ocrspace", OCRSPACE_LANG),
    ):
        for lang in ui_langs:
            assert lang in table, f"{name} missing {lang}"


def test_deepl_autodetects_free_vs_pro():
    assert DeepLTranslator(api_key="abc:fx").free is True
    assert DeepLTranslator(api_key="abc-pro-key").free is False
    assert DeepLTranslator(api_key="abc-pro-key", free=True).free is True


# -- Ollama 404 & opt-in generic game context / glossary ---------------------

def test_ollama_http_404_reports_model_not_found(monkeypatch):
    import urllib.request as U

    def fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b'{"error":"model not found"}'))

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    with pytest.raises(TranslateError, match="model not found"):
        _post_generate("http://127.0.0.1:11434", "missing:tag", "hi", 64, 5.0)


def test_opt_in_game_context_and_glossary_wiring():
    cfg = AppConfig(
        game_context_enabled=False,
        game_context="Courtroom drama",
        glossary_text="Objection = İtiraz",
    )
    prof = Profile(name="p", region=Region(0, 0, 100, 40))
    assert cfg.effective_game_context(prof) == ("", [])

    # Turning on per-profile enables context & merges profile glossary.
    prof.game_context_enabled = True
    prof.glossary_text = "Witness = Tanık"
    ctx, gloss = cfg.effective_game_context(prof)
    assert ctx == "Courtroom drama"
    assert gloss == [
        {"src": "Objection", "dst": "İtiraz"},
        {"src": "Witness", "dst": "Tanık"},
    ]

    chain = TranslatorChain.from_names(
        ["ollama"],
        ollama_model="qwen2.5:7b",
        ollama_num_predict=256,
        game_context=ctx,
        glossary=gloss,
        use_cache=False,
    )
    t = chain.translators[0]
    assert t.num_predict == 256
    assert t.game_context == "Courtroom drama"
    assert len(t.glossary) == 2


# -- Cache thread-safety & model-scoped keys ---------------------------------

def test_cache_scopes_by_model_and_is_thread_safe(tmp_path):
    cache = TranslationCache(tmp_path)

    class ModelTranslator(Translator):
        name = "ollama-generic"

        def __init__(self, model: str, out: str):
            self.model = model
            self._out = out

        def translate(self, text, src="English", dst="Turkish", context=None):
            return TranslateResult(self._out, f"{self.name}:{self.model}")

    c1 = TranslatorChain([ModelTranslator("m1", "bir")], cache=cache, use_cache=True)
    c2 = TranslatorChain([ModelTranslator("m2", "iki")], cache=cache, use_cache=True)
    assert c1.translate("one", "English", "Turkish").result.text == "bir"
    assert c2.translate("one", "English", "Turkish").result.text == "iki"

    # Concurrent translate_all writes must not raise SQLite threading errors.
    workers = [ModelTranslator(f"w{i}", f"out{i}") for i in range(6)]
    c_par = TranslatorChain(workers, cache=cache, use_cache=True)
    res = c_par.translate_all("hello", "English", "Turkish")
    assert len(res.all_results) == 6
    cache.close()


# -- OCR fixes (Tesseract, Rapid fallback, auto preset, vertical, color) -----

def test_tesseract_reconstructs_lines_from_tsv(tmp_path, monkeypatch):
    import crescent.ocr.tesseract as T

    tsv_content = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t10\t20\t30\t12\t95\tHold\n"
        "5\t1\t1\t1\t1\t2\t45\t20\t20\t12\t90\tit!\n"
        "5\t1\t1\t1\t2\t1\t10\t40\t60\t12\t92\tObjection!\n"
    )

    def fake_run(cmd, **_kw):
        Path(cmd[2] + ".tsv").write_text(tsv_content, encoding="utf-8")

    monkeypatch.setattr(T, "available", lambda: True)
    monkeypatch.setattr(T.subprocess, "run", fake_run)
    lines, boxes, conf = TesseractEngine().recognize(b"fakepng")
    assert lines == ["Hold it!", "Objection!"]
    assert len(boxes) == 3
    assert conf > 0.9


def test_rapid_fallback_drops_keys_and_auto_selects_v5():
    eng = RapidOcrEngine(rec_model_path="/bad.onnx", rec_keys_path="/bad.txt")
    assert "rec_keys_path" in eng._kwargs(True)
    assert "rec_keys_path" not in eng._kwargs(False)
    assert select_preset("auto", "auto") == "v5"
    assert select_preset("", "") == "v5"


def test_ocr_color_modes_vertical_sort_and_blank_guard():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 32), (20, 200, 40)).save(buf, format="PNG")
    png = buf.getvalue()
    arr_c, _ = preprocess_array(png, color_mode="color")
    assert arr_c is not None and arr_c[0, 0, 1] > arr_c[0, 0, 0]
    arr_b, _ = preprocess_array(png, color_mode="bright")
    assert arr_b is not None

    lines, _ = _sort_vertical_rtl(["left", "right"], [(10, 5, 20, 60), (80, 5, 20, 60)])
    assert lines == ["right", "left"]

    # Blank solid frame must not invoke MangaOCR fallback.
    called = []

    class EmptyRapid:
        def recognize_array(self, arr):
            return [], [], 0.0, {}

    class SpyManga:
        def recognize_with_boxes(self, png_bytes):
            called.append(True)
            return ["hallucination"], [], 0.0

    blank_buf = io.BytesIO()
    Image.new("RGB", (64, 32), (0, 0, 0)).save(blank_buf, format="PNG")
    res = OcrPipeline(mode="auto", rapid=EmptyRapid(), manga=SpyManga()).run(blank_buf.getvalue())
    assert res.text == ""
    assert called == []


# -- Capture backend & multi-region dedup ------------------------------------

def test_capture_service_honors_backend_setting(monkeypatch):
    import crescent.pipeline as P

    monkeypatch.setattr(P, "grab_region_grim", lambda *a: b"grim")
    monkeypatch.setattr(P, "grab_region_mss", lambda *a: b"mss")
    prof = Profile(name="p", region=Region(0, 0, 100, 50))
    assert CaptureService(wayland=True, backend="mss").grab(prof).backend == "mss"
    assert CaptureService(wayland=False, backend="grim").grab(prof).backend == "grim"
    assert CaptureService(wayland=True, backend="portal").grab(prof, None) is None


def test_multi_region_dedups_on_combined_text():
    class FakeOcr:
        engine_name = "rapid"

        def run(self, png):
            t = png.decode("utf-8")
            return OcrResult([t], t, "rapid", [], 0.9, {})

    calls = []

    class Echo(Translator):
        name = "echo"

        def translate(self, text, src="English", dst="Turkish", context=None):
            calls.append(text)
            return TranslateResult(text.upper(), self.name)

    cfg = AppConfig(src_lang="English", dst_lang="Turkish", auto_detect_lang=False, ocr_text_diff=3)
    prof = Profile(name="p", region=Region(0, 0, 100, 50))
    pipe = TranslationPipeline(cfg, prof, ocr=FakeOcr(), chain=TranslatorChain([Echo()], use_cache=False))

    # Region 1 and Region 2 have similar text; both must translate on pass 1.
    r1 = pipe.run_all([b"Phoenix", b"Phoenix!"])
    assert not r1.skipped and r1.dst == "PHOENIX\nPHOENIX!"
    assert len(calls) == 2

    # Repeating the same two regions hits the combined text gate once (0 new calls).
    r2 = pipe.run_all([b"Phoenix", b"Phoenix!"])
    assert r2.skipped is True
    assert len(calls) == 2


# -- Hotkeys, IPC, TTS, Unity hook, OverlayPicker ----------------------------

def test_qt_to_xdg_trigger():
    assert qt_to_xdg_trigger("F8") == "F8"
    assert qt_to_xdg_trigger("Ctrl+Shift+T") == "CTRL+SHIFT+t"
    assert qt_to_xdg_trigger("Meta+Alt+O") == "LOGO+ALT+o"


def test_global_shortcuts_subscribes_desktop_path_and_closes_session():
    subs = []
    closed = []

    class FakeBus:
        def signal_subscribe(self, sender, iface, sig, path, arg0, flags, cb):
            subs.append((iface, sig, path, flags))
            return 42

        def signal_unsubscribe(self, sub_id):
            closed.append(("unsub", sub_id))

        def call_sync(self, bus_name, path, iface, method, *a):
            closed.append((iface, path, method))

    try:
        from gi.repository import Gio
    except Exception:
        pytest.skip("PyGObject unavailable")

    p = GlobalShortcutsPortal()
    p._bus = FakeBus()
    p._session = "/org/freedesktop/portal/desktop/session/1/s"
    p._subscribe_activated(p._bus)
    assert subs == [(
        "org.freedesktop.portal.GlobalShortcuts",
        "Activated",
        "/org/freedesktop/portal/desktop",
        Gio.DBusSignalFlags.NONE,
    )]
    p.close()
    assert ("unsub", 42) in closed
    assert ("org.freedesktop.portal.Session", "/org/freedesktop/portal/desktop/session/1/s", "Close") in closed


def test_ipc_roundtrip():
    import tempfile

    with tempfile.TemporaryDirectory(dir="/tmp", prefix="crescent-ipc-") as td:
        sock = Path(td) / "c.sock"
        assert send_command("ping", path=sock) == (False, "")

        events = []

        class StubCtrl:
            running = False
            overlayVisible = False

            def triggerCapture(self):
                events.append("trigger")

            def ocrOnce(self):
                events.append("ocr-once")

            def togglePause(self):
                self.running = not self.running
                events.append("toggle-pause")

            def toggleOverlay(self):
                self.overlayVisible = not self.overlayVisible
                events.append("toggle-overlay")

            def toggleWindow(self):
                events.append("toggle-window")

        srv = IpcServer(StubCtrl(), path=sock)
        assert srv.start()
        try:
            for cmd in ("ping", "trigger", "toggle-pause", "toggle-overlay"):
                t = threading.Thread(target=lambda: (threading.Event().wait(0.02), srv._accept_once()))
                t.start()
                ok, _detail = send_command(cmd, path=sock, timeout=1.0)
                t.join(timeout=1.0)
                assert ok is True
            assert events == ["trigger", "toggle-pause", "toggle-overlay"]
        finally:
            srv.close()
        assert not sock.exists()


def test_piper_tts_uses_binary_stdout(monkeypatch):
    import importlib

    S = importlib.import_module("crescent.tts.speak")

    calls = []

    class FakeProc:
        def __init__(self, cmd):
            self.cmd = cmd
            self.returncode = 0

        def communicate(self, input=None, timeout=None):
            calls.append((self.cmd[0], type(input), input))
            if self.cmd[0] == "piper":
                # Raw binary PCM with invalid UTF-8 bytes (0xff, 0xfe).
                return b"\xff\xfe\x00\x01", b""
            return b"", b""

    monkeypatch.setattr(S.shutil, "which", lambda name: f"/usr/bin/{name}" if name in ("piper", "aplay") else None)
    monkeypatch.setattr(S.subprocess, "Popen", lambda cmd, **_kw: FakeProc(cmd))
    assert S.speak("Merhaba", engine="piper", voice="/models/tr.onnx") is True
    assert calls[0][0] == "piper" and calls[0][1] is bytes
    assert calls[1][0] == "aplay" and calls[1][2] == b"\xff\xfe\x00\x01"


def test_overlay_picker_paints_without_shadowing_qwidget_rect(qapp):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QKeyEvent

    from crescent.ui.selector import pick_overlay_position

    def dismiss():
        win = qapp.activeWindow() or (qapp.topLevelWidgets()[-1] if qapp.topLevelWidgets() else None)
        if win is not None:
            win.repaint()
            ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
            qapp.sendEvent(win, ev)

    QTimer.singleShot(50, dismiss)
    assert pick_overlay_position((100, 100, 320, 90)) is None


def test_unity_frida_agent_supports_proton_dlls_and_utf8():
    il2 = build_agent("il2cpp")
    assert "GameAssembly.dll" in il2
    assert "il2cpp_string_new_utf16" in il2
    assert "readUtf8String" in il2
    mono = build_agent("mono")
    assert "mono-2.0-bdwgc.dll" in mono
    assert "mono_string_new_utf16" in mono
    assert "readUtf8String" in mono


def test_controller_shortcuts_clear_and_timer_mode_switch_and_tts_decoupled(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        # Clearing an in-app shortcut to "" must keep it disabled (not restore default).
        ctrl.settings.setValue("hotkey_minimize", "")
        ctrl.saveSettings()
        assert ctrl.shortcuts["minimize"] == ""

        # Switching ocr_auto_mode while running must start/stop _timer properly.
        ctrl._running = True
        ctrl.cfg.ocr_auto_mode = "trigger"
        ctrl._sync_poll_interval()
        assert not ctrl._timer.isActive()
        ctrl.cfg.ocr_auto_mode = "period"
        ctrl._sync_poll_interval()
        assert ctrl._timer.isActive()
        ctrl.cfg.ocr_auto_mode = "trigger"
        ctrl._sync_poll_interval()
        assert not ctrl._timer.isActive()
        ctrl._running = False

        # tts_auto_read must work even when history_autosave is False.
        spoken = []
        monkeypatch.setattr(ctrl, "speakText", spoken.append)
        ctrl.cfg.history_autosave = False
        ctrl.cfg.tts_auto_read = True
        ctrl.cfg.tts_target = "source"
        ctrl._present_text("Objection!", "İtirazım var!", "google")
        assert spoken == ["Objection!"]

        # testProvider forwards OpenAI-compat and LibreTranslate draft values.
        ctrl.providerCheckRequested.disconnect()
        req = []
        ctrl.providerCheckRequested.connect(lambda *a: req.append(a))
        ctrl.settings.setValue("openai_endpoint", "http://draft-llm/v1")
        ctrl.settings.setValue("openai_model", "gpt-test")
        ctrl.settings.setValue("openai_api_key", "sk-draft")
        ctrl.testProvider("openai-compat")
        assert req[-1] == ("openai-compat", "http://draft-llm/v1", "gpt-test", "sk-draft")
    finally:
        ctrl.shutdown()


# -- Bing web session, Lingva encoding/host wiring, chain cache label --------

def test_bing_session_reuse_and_retry(monkeypatch):
    import urllib.request as U

    from crescent.translate.bing import BingFreeTranslator

    calls = []

    class FakeResp:
        def __init__(self, body: bytes, final_url: str = "https://www.bing.com/translator"):
            self._body = body
            self._url = final_url

        def read(self):
            return self._body

        def geturl(self):
            return self._url

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    post_replies = [
        b'[{"translations":[{"text":"Birinci"}]}]',
        b'{"statusCode":205}',
        b'[{"translations":[{"text":"Ikinci"}]}]',
    ]
    post_idx = {"i": 0}

    class FakeOpener:
        def open(self, req, timeout=None):
            calls.append((req.full_url, req.data))
            if req.data is None:
                html = (
                    b'<html><div id="rich_tta" data-iid="translator.5023"></div>'
                    b'<script>IG:"AB12CD",var params_AbusePreventionHelper = '
                    b'[170000,"tok123",3600000];</script></html>'
                )
                return FakeResp(html)
            body = post_replies[post_idx["i"]]
            post_idx["i"] += 1
            return FakeResp(body)

    monkeypatch.setattr(U, "build_opener", lambda *a, **kw: FakeOpener())
    tr = BingFreeTranslator()
    assert tr.translate("First", "English", "Turkish").text == "Birinci"
    # Second call receives statusCode 205, clears session, re-fetches HTML, and succeeds.
    assert tr.translate("Second", "English", "Turkish").text == "Ikinci"
    gets = [u for u, d in calls if d is None]
    posts = [u for u, d in calls if d is not None]
    assert len(gets) == 2
    assert len(posts) == 3
    assert "IG=AB12CD" in posts[0]
    assert "IID=translator.5023.1" in posts[0]
    assert "ttranslatev3" in posts[2]


def test_lingva_slash_encoding_and_custom_host_wiring(monkeypatch):
    import urllib.request as U

    from crescent.translate.lingva import LingvaTranslator

    seen_urls = []

    class FakeResp:
        def __init__(self, payload: bytes):
            self._payload = payload

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        seen_urls.append(req.full_url)
        return FakeResp(b'{"translation":"31/7"}')

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    lt = LingvaTranslator(host="http://127.0.0.1:3000/")
    assert lt.translate("7/31", "English", "Turkish").text == "31/7"
    assert seen_urls == ["http://127.0.0.1:3000/api/v1/en/tr/7%2F31"]

    # Custom host must NOT leak requests to FALLBACK_HOSTS on failure.
    seen_urls.clear()

    def always_fail(req, timeout=None):
        seen_urls.append(req.full_url)
        raise OSError("conn refused")

    monkeypatch.setattr(U, "urlopen", always_fail)
    with pytest.raises(TranslateError, match="conn refused"):
        lt.translate("hello", "English", "Turkish")
    assert seen_urls == ["http://127.0.0.1:3000/api/v1/en/tr/hello"]

    # Default host falls back across FALLBACK_HOSTS and surfaces hint.
    seen_urls.clear()
    default_lt = LingvaTranslator()
    with pytest.raises(TranslateError, match="self-hosted"):
        default_lt.translate("hello", "English", "Turkish")
    assert len(seen_urls) == 3

    chain = TranslatorChain.from_names(
        ["lingva"], lingva_host="http://127.0.0.1:3000", use_cache=False)
    assert chain.translators[0].host == "http://127.0.0.1:3000"


def test_chain_cache_hit_preserves_provider_label_and_all_results(tmp_path):
    cache = TranslationCache(tmp_path)

    class ModelTr(Translator):
        name = "ollama-translategemma"

        def __init__(self):
            self.model = "translategemma:4b"
            self.calls = 0

        def translate(self, text, src="English", dst="Turkish", context=None):
            self.calls += 1
            return TranslateResult("Merhaba", f"{self.name}:{self.model}")

    tr = ModelTr()
    chain = TranslatorChain([tr], cache=cache, use_cache=True)
    cold = chain.translate("Hello", "English", "Turkish")
    warm = chain.translate("Hello", "English", "Turkish")
    warm_all = chain.translate_all("Hello", "English", "Turkish")
    assert tr.calls == 1
    assert cold.result.provider == "ollama-translategemma:translategemma:4b"
    assert warm.result.provider == "ollama-translategemma:translategemma:4b"
    assert len(warm.all_results) == 1
    assert warm_all.all_results[0].provider == "ollama-translategemma:translategemma:4b"
    cache.close()
