"""Regression tests for the comprehensive security & bug audit (BUG-01..BUG-25)."""
from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import time
from pathlib import Path
from unittest import mock

import pytest

# ---------------------------------------------------------------------------
# Tier 1 — Security Vulnerabilities (BUG-01 .. BUG-08)
# ---------------------------------------------------------------------------


def test_bug01_release_workflow_no_direct_inputs_interpolation():
    yml = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "release.yml"
    text = yml.read_text(encoding="utf-8")
    # Direct ${{ inputs.tag }} inside a python string literal allows script injection.
    assert '"${{ inputs.tag }}"' not in text
    assert "'${{ inputs.tag }}'" not in text
    assert "INPUT_TAG" in text


def test_bug02_tts_and_notify_send_use_end_of_options(monkeypatch):
    import importlib

    speak_mod = importlib.import_module("crescent.tts.speak")

    seen: list[list[str]] = []

    def fake_run(cmd, *, input_bytes=None, timeout=30.0):
        seen.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(speak_mod, "_run_tracked", fake_run)
    monkeypatch.setattr(speak_mod.shutil, "which", lambda n: f"/usr/bin/{n}")

    assert speak_mod.speak("-w/tmp/pwn.wav", engine="espeak-ng") is True
    assert "--" in seen[0]
    assert seen[0].index("--") < seen[0].index("-w/tmp/pwn.wav")

    assert speak_mod.speak("-option", engine="spd-say") is True
    assert "--" in seen[1]
    assert seen[1].index("--") < seen[1].index("-option")

    # __main__._ocr_once notify-send must also include "--" before positional args.
    main_src = (
        Path(__file__).resolve().parents[1] / "src" / "crescent" / "__main__.py"
    ).read_text(encoding="utf-8")
    assert '["notify-send", "-a", "crescent", "--",' in main_src


def test_bug03_preload_c_harfbuzz_slice_bounds():
    c_src = (
        Path(__file__).resolve().parents[1] / "csrc" / "crescent_hook_preload.c"
    ).read_text(encoding="utf-8")
    # Must clamp item_offset / item_length against text_length (no naive `item_length >= 0 ? item_length : text_length`).
    assert "int slice_len = (item_length >= 0) ? item_length : text_length;" not in c_src
    assert "hb_slice_len" in c_src


def test_bug04_profile_path_traversal_blocked(tmp_path, monkeypatch):
    from crescent.config import Profile, profiles_dir

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    secret_outside = tmp_path / "crescent" / "secret.json"
    secret_outside.parent.mkdir(parents=True, exist_ok=True)
    secret_outside.write_text('{"name":"leaked","src_lang":"French"}', encoding="utf-8")

    # Attempting to load/save via traversal must NOT read or write outside profiles_dir().
    loaded = Profile.load("../secret")
    assert loaded.src_lang != "French"
    p = Profile(name="../../escape")
    resolved_dir = profiles_dir().resolve()
    assert p.path().resolve().parent == resolved_dir


def test_bug05_websocket_server_survives_non_ascii_key_and_caps_buffer():
    from crescent.hook.passive import WebSocketHookBackend, _decode_ws_frames

    be = WebSocketHookBackend(mode="server", url="ws://127.0.0.1:0")
    be.attach("", on_text=lambda ev: None)
    try:
        port = be.bound_port
        assert port > 0
        # Send malformed non-ASCII Sec-WebSocket-Key — server thread must NOT die.
        with socket.create_connection(("127.0.0.1", port), timeout=2.0) as s:
            s.sendall(b"GET / HTTP/1.1\r\nSec-WebSocket-Key: \xff\xfe\r\n\r\n")
            time.sleep(0.15)
        assert be._thread is not None and be._thread.is_alive()

        # Oversized frame length (>1 MiB) must signal close rather than buffer forever.
        huge_hdr = bytearray(b"\x81\x7f" + (10 * 1024 * 1024).to_bytes(8, "big"))
        texts, closed = _decode_ws_frames(huge_hdr)
        assert closed is True
        assert texts == []
    finally:
        be.detach()


def test_bug06_translators_and_anki_reject_non_http_urls(tmp_path):
    from crescent.anki.connect import invoke as anki_invoke
    from crescent.translate.base import TranslateError
    from crescent.translate.libre import LibreTranslator
    from crescent.translate.lingva import LingvaTranslator
    from crescent.translate.ollama import OllamaGenericTranslator
    from crescent.translate.openai_compat import OpenAICompatTranslator

    # Valid JSON file so only URL scheme validation prevents local file read!
    payload = tmp_path / "local.json"
    payload.write_text(
        json.dumps({
            "translation": "leaked",
            "translatedText": "leaked",
            "response": "leaked",
            "choices": [{"message": {"content": "leaked"}}],
            "result": "leaked",
        }),
        encoding="utf-8",
    )
    file_url = f"file://{payload}#"

    with pytest.raises(TranslateError, match="http://"):
        LingvaTranslator(host=file_url).translate("hello")
    with pytest.raises(TranslateError, match="http://"):
        LibreTranslator(host=file_url).translate("hello")
    with pytest.raises(TranslateError, match="http://"):
        OllamaGenericTranslator(host=file_url, model="m").translate("hello")
    with pytest.raises(TranslateError, match="http://"):
        OpenAICompatTranslator(endpoint=file_url, model="m").translate("hello")
    with pytest.raises(ValueError, match="http://"):
        anki_invoke("version", host=file_url)


def test_bug07_preload_backend_bad_pid_and_xdg_cache_home(tmp_path, monkeypatch):
    from crescent.hook import preload_backend as pb

    # 1. XDG_CACHE_HOME honored by find_preload_library()
    custom_cache = tmp_path / "xdg_cache"
    lib_path = custom_cache / "crescent" / "libcrescent_hook.so"
    lib_path.parent.mkdir(parents=True, exist_ok=True)
    lib_path.write_bytes(b"\x7fELF")
    monkeypatch.setenv("XDG_CACHE_HOME", str(custom_cache))
    monkeypatch.delenv("CRESCENT_HOOK_PRELOAD_LIB", raising=False)
    assert pb.find_preload_library() == lib_path

    # 2. Bad pid in JSON must not crash _handle_line / _serve_loop
    received = []
    be = pb.PreloadSocketBackend(sock_path=tmp_path / "hook.sock")
    be._on_text = received.append
    be._handle_line(json.dumps({"pid": "not-an-int", "sym": "hb", "text": "Hello world!"}))
    assert len(received) == 1
    assert received[0].pid == 0


def test_bug08_gvision_header_and_recmodels_cache_and_cleanup(tmp_path, monkeypatch):
    from crescent.ocr import online, recmodels

    # 1. GoogleVisionEngine must pass key in X-Goog-Api-Key header, not URL query string.
    captured_reqs = []

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"responses": [{"fullTextAnnotation": {"text": "ok"}}]}).encode()

    def fake_urlopen(req, timeout=20.0):
        captured_reqs.append(req)
        return _FakeResp()

    monkeypatch.setattr(online.urllib.request, "urlopen", fake_urlopen)
    eng = online.GoogleVisionEngine(api_key="SECRET_KEY_123")
    lines, _, _ = eng.recognize(b"\x89PNG")
    assert lines == ["ok"]
    assert "SECRET_KEY_123" not in captured_reqs[0].full_url
    assert captured_reqs[0].get_header("X-goog-api-key") == "SECRET_KEY_123"

    # 2. Empty XDG_CACHE_HOME="" must fall back to ~/.cache, never CWD.
    monkeypatch.setenv("XDG_CACHE_HOME", "")
    assert recmodels.cache_dir().is_absolute()
    assert recmodels.cache_dir() == Path.home() / ".cache" / "crescent" / "models"

    # 3. _fetch() cleans up .part file on error and rejects oversized streams.
    dest = tmp_path / "model.onnx"
    part = dest.with_suffix(".onnx.part")

    class _StreamResp:
        def __init__(self, chunks):
            self._it = iter(chunks)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return next(self._it, b"")

    with mock.patch.object(
        recmodels.urllib.request,
        "urlopen",
        return_value=_StreamResp([b"x" * 2048, b"y" * 2048]),
    ):
        assert recmodels._fetch("https://example.com/m.onnx", dest, minimum=10, max_bytes=1024) is False
    assert not dest.exists()
    assert not part.exists()


# ---------------------------------------------------------------------------
# Tier 2 — High Functional, Concurrency, Deadlock & Packaging Bugs (BUG-09 .. BUG-16)
# ---------------------------------------------------------------------------


def test_bug09_controller_capture_state_has_thread_lock():
    src = (
        Path(__file__).resolve().parents[1] / "src" / "crescent" / "ui" / "controller.py"
    ).read_text(encoding="utf-8")
    assert "_capture_lock" in src
    assert "_global_portal_lock" in src


def test_bug10_hook_registry_resumes_flushing_after_close_and_clear():
    from crescent.hook.base import HookEvent
    from crescent.hook.threads import ThreadRegistry

    delivered: list[str] = []
    reg = ThreadRegistry(flush_ms=20, on_selected_line=lambda _t, text: delivered.append(text))
    reg.close()
    reg.clear()
    reg.offer(HookEvent(text="after restart", address="0x10", thread_name="t1"))
    deadline = time.monotonic() + 1.0
    while not delivered and time.monotonic() < deadline:
        time.sleep(0.01)
    reg.close()
    assert delivered == ["after restart"]


def test_bug11_textractor_utf16le_multiline_stream_not_shifted():
    from crescent.hook.wine_textractor import TextractorCliBackend

    payload = (
        "[1:2:100:0:0:Main:H@1] First line\r\n"
        "[1:2:100:0:0:Main:H@1] Second line\r\n"
        "[1:2:100:0:0:Main:H@1] Third line\r\n"
    ).encode("utf-16-le")

    class _FakeProc:
        def __init__(self, data: bytes):
            self.stdin = io.BytesIO()
            self.stdout = io.BytesIO(data)
            self.stderr = None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    got: list[str] = []
    be = TextractorCliBackend(popen_fn=lambda *a, **kw: _FakeProc(payload))
    be._proc = _FakeProc(payload)
    be._on_text = lambda ev: got.append(ev.text)
    be._read_loop()
    assert got == ["First line", "Second line", "Third line"]


def test_bug12_wine_backends_do_not_create_undrained_stderr_pipe():
    from crescent.hook.wine_lunahook import LunaHookBridgeBackend
    from crescent.hook.wine_textractor import TextractorCliBackend

    for cls in (LunaHookBridgeBackend, TextractorCliBackend):
        src = Path(cls.__module__.replace(".", "/") + ".py")
        full = Path(__file__).resolve().parents[1] / "src" / src
        text = full.read_text(encoding="utf-8")
        assert "stderr=subprocess.PIPE" not in text


def test_bug13_mymemory_rejects_error_status_quota_and_auto(monkeypatch):
    from crescent.translate import mymemory
    from crescent.translate.base import TranslateError

    seen_urls: list[str] = []

    def _mock_resp(obj: dict):
        class _R:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(obj).encode()

        def _open(req, timeout=15.0):
            seen_urls.append(req.full_url)
            return _R()

        return _open

    # Quota/error with HTTP 200 and responseStatus 429 must raise TranslateError
    monkeypatch.setattr(
        mymemory.urllib.request,
        "urlopen",
        _mock_resp({
            "responseStatus": 429,
            "quotaFinished": True,
            "responseData": {"translatedText": "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS"},
        }),
    )
    with pytest.raises(TranslateError):
        mymemory.MyMemoryTranslator().translate("hello", src="English", dst="Japanese")

    # Auto source must use Autodetect, not invalid "auto"
    monkeypatch.setattr(
        mymemory.urllib.request,
        "urlopen",
        _mock_resp({"responseStatus": 200, "responseData": {"translatedText": "Hello"}}),
    )
    res = mymemory.MyMemoryTranslator().translate("こんにちは", src="Auto", dst="English")
    assert res.text == "Hello"
    assert "Autodetect" in seen_urls[-1]
    assert "auto%7C" not in seen_urls[-1].lower()


def test_bug14_translate_all_respects_timeout_without_blocking():
    from crescent.translate.base import TranslateResult, Translator
    from crescent.translate.chain import TranslatorChain

    class _Fast(Translator):
        name = "fast"

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult("fast-ok", "fast")

    class _Hung(Translator):
        name = "hung"

        def translate(self, text, src="Japanese", dst="English", context=None):
            time.sleep(5.0)
            return TranslateResult("late", "hung")

    chain = TranslatorChain([_Fast(), _Hung()], use_cache=False)
    t0 = time.monotonic()
    res = chain.translate_all("hi", timeout=0.15)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0, f"translate_all blocked for {elapsed:.2f}s despite 0.15s timeout"
    assert res.result is not None and res.result.text == "fast-ok"
    assert any("hung" in e for e in res.errors)


def test_bug15_build_appimage_fixes_rpaths_before_packing():
    script = (
        Path(__file__).resolve().parents[1] / "scripts" / "build-appimage.sh"
    ).read_text(encoding="utf-8")
    # Must NOT pack with `--output appimage` BEFORE calling fix_rpaths
    assert "linuxdeploy --appdir \"$APPDIR\" --output appimage\n    fix_rpaths" not in script


def test_bug16_lunabridge_c_unescapes_unicode():
    c_src = (
        Path(__file__).resolve().parents[1] / "csrc" / "crescent_lunabridge.c"
    ).read_text(encoding="utf-8")
    # Must handle \uXXXX escape sequences in json_get_str
    assert "else if (*p == 'u'" in c_src or "*p == 'u'" in c_src


# ---------------------------------------------------------------------------
# Tier 3 — Medium Functional, Resource Leak & Edge-Case Bugs (BUG-17 .. BUG-24)
# ---------------------------------------------------------------------------


def test_bug17_png_from_array_preserves_color_channels():
    import numpy as np
    from PIL import Image

    from crescent.ocr.pipeline import _png_from_array

    # Pure blue image (R=0, G=0, B=255) — old code took arr[:, :, 0] (all zeros!)
    arr = np.zeros((16, 16, 3), dtype=np.uint8)
    arr[:, :, 2] = 255
    png = _png_from_array(arr)
    assert png is not None
    with Image.open(io.BytesIO(png)) as img:
        assert img.mode == "RGB"
        assert img.getpixel((0, 0)) == (0, 0, 255)


def test_bug18_rapid_maybe_bgr_flips_blue_and_bordered_color_images():
    import numpy as np

    from crescent.ocr.rapid import _maybe_bgr

    # 1. Pure blue (0, 0, 255) has R==G==0, so old R==G check missed flipping it to BGR (255, 0, 0)
    blue = np.zeros((10, 10, 3), dtype=np.uint8)
    blue[:, :, 2] = 255
    flipped = _maybe_bgr(blue)
    assert tuple(flipped[0, 0]) == (255, 0, 0)

    # 2. Dark 4-row top border + red text below (outside first 256 pixels)
    bordered = np.zeros((20, 100, 3), dtype=np.uint8)
    bordered[10:15, 10:20, 0] = 255  # red in RGB
    flipped2 = _maybe_bgr(bordered)
    assert tuple(flipped2[12, 15]) == (0, 0, 255)  # red moved to B channel in BGR


def test_bug19_ocr_pipeline_legacy_handles_online_and_flags(monkeypatch):
    from crescent.ocr import pipeline as ocr_pipe

    called = []

    class _FakeOnline:
        def recognize(self, png):
            called.append("ocrspace")
            return ["hello"], [], 0.9

    monkeypatch.setattr(ocr_pipe, "preprocess_array", lambda *a, **kw: (None, (0, 0)))
    p = ocr_pipe.OcrPipeline(mode="ocrspace", ocrspace=_FakeOnline())
    res = p.run(b"raw")
    assert called == ["ocrspace"]
    assert res.engine == "ocrspace"
    assert res.text == "hello"


def test_bug20_empty_google_fallback_deepl_auto_and_ollama_generic_model(monkeypatch):
    from crescent.translate import deepl, google
    from crescent.translate.base import TranslateError, TranslateResult, Translator
    from crescent.translate.chain import TranslatorChain

    # 1. Google empty result raises TranslateError and allows fallback
    class _EmptyGoogleResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps([[["   ", "hi"]]]).encode()

    monkeypatch.setattr(google.urllib.request, "urlopen", lambda req, timeout=15.0: _EmptyGoogleResp())
    with pytest.raises(TranslateError):
        google.GoogleFreeTranslator().translate("hi")

    class _EmptyStub(Translator):
        name = "empty"

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult("   ", "empty")

    class _OkStub(Translator):
        name = "ok"

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult("world", "ok")

    out = TranslatorChain([_EmptyStub(), _OkStub()], use_cache=False).translate("hi")
    assert out.result is not None and out.result.text == "world"

    # 2. DeepL omits source_lang for Auto and uses ZH-HANT for Chinese (Traditional)
    sent_bodies: list[bytes] = []

    class _DeepLResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"translations": [{"text": "你好"}]}).encode()

    def fake_deepl_open(req, timeout=15.0):
        sent_bodies.append(req.data)
        return _DeepLResp()

    monkeypatch.setattr(deepl.urllib.request, "urlopen", fake_deepl_open)
    deepl.DeepLTranslator(api_key="k:fx").translate("hello", src="Auto", dst="Chinese (Traditional)")
    body_str = sent_bodies[0].decode()
    assert "source_lang=" not in body_str
    assert "target_lang=ZH-HANT" in body_str

    # 3. ollama-generic honors ollama_model and TranslatorChain has close()
    chain = TranslatorChain.from_names(["ollama-generic"], ollama_model="llama3:8b", use_cache=False)
    assert getattr(chain.translators[0], "model", "") == "llama3:8b"
    assert hasattr(chain, "close")


def test_bug21_worker_selftest_emits_terminal_signal_on_exception():
    from dataclasses import asdict

    from crescent.config import AppConfig, Profile, Region
    from crescent.ui.worker import PipelineWorker

    worker = PipelineWorker()
    worker.configure(asdict(AppConfig()), asdict(Profile(name="t", region=Region(0, 0, 100, 100))))
    emitted: list[tuple] = []
    worker.selfTestStage.connect(lambda stage, ok, ms, detail: emitted.append((stage, ok, ms, detail)))
    worker.capture.grab = mock.MagicMock(side_effect=RuntimeError("boom"))
    worker.selfTest()
    assert any(stage in ("pipeline", "translate") and not ok for stage, ok, _, _ in emitted)


def test_bug22_hook_backends_frida_lunahook_textractor_cdp_procmem(tmp_path):
    from crescent.hook.cdp_backend import CdpBackend
    from crescent.hook.native_agents import build_native_agent
    from crescent.hook.proc_backend import ProcMemBackend, scan_process_memory
    from crescent.hook.wine_lunahook import LunaHookBridgeBackend
    from crescent.hook.wine_textractor import TextractorCliBackend

    # 1. Frida agent must not use browser-only TextEncoder
    agent = build_native_agent("auto")
    assert "TextEncoder" not in agent

    # 2. LunaHookBridgeBackend fails fast on EOF instead of waiting 8s
    class _EofProc:
        stdin = io.BytesIO()
        stdout = io.BytesIO(b"")
        stderr = None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    lb = LunaHookBridgeBackend(popen_fn=lambda *a, **kw: _EofProc())
    t0 = time.monotonic()
    with pytest.raises(RuntimeError):
        lb.attach(1234, on_text=lambda ev: None)
    assert time.monotonic() - t0 < 2.0

    # 3. TextractorCliBackend.search_hooks works after >100 console lines
    tr = TextractorCliBackend()
    tr._status.attached = True
    tr._win_pid = 42
    tr._console_lines = [(i, f"noise {i}") for i in range(1, 101)] if hasattr(tr, "_console_seq") else [f"noise {i}" for i in range(100)]
    if hasattr(tr, "_console_seq"):
        tr._console_seq = 100
    tr._send = lambda cmd: (
        tr._console_lines.append((101, "HQ@1234 found") if hasattr(tr, "_console_seq") else "HQ@1234 found"),
        setattr(tr, "_console_seq", 101) if hasattr(tr, "_console_seq") else None,
        tr._console_lines.__delitem__(slice(None, -100)),
        True,
    )[-1]
    hits = tr.search_hooks("hello", timeout_s=0.3)
    assert any(h["hook_code"] == "HQ@1234" for h in hits)

    # 4. CdpBackend._resolve_port checks PID cmdline before treating numeric string as port
    fake_proc = tmp_path / "25000"
    fake_proc.mkdir()
    (fake_proc / "cmdline").write_bytes(b"nw\x00--remote-debugging-port=9229\x00")
    cdp = CdpBackend(port=9222, proc_root=tmp_path)
    assert cdp._resolve_port("25000") == 9229
    assert cdp._resolve_port(9225) == 9225

    # 5. ProcMemBackend.poll() does not crash with TypeError when on_text=None
    pm = ProcMemBackend()
    pm._poll_pid = 1
    pm._on_text = None
    with mock.patch("crescent.hook.proc_backend.scan_process_memory", return_value=[{"text": "Hello world", "addr": "0x1000"}]):
        evs = pm.poll()
    assert len(evs) == 1

    # 6. scan_process_memory reports start-of-string address, not NUL terminator address
    buf = b"\x00\x00" + "Hello world!".encode("utf-16-le") + b"\x00\x00"
    with mock.patch("crescent.hook.proc_backend._read_maps", return_value=[(0x10000, 0x11000, "rw-p", "")]), \
         mock.patch("crescent.hook.proc_backend.os.open", return_value=99), \
         mock.patch("crescent.hook.proc_backend.os.close"), \
         mock.patch("crescent.hook.proc_backend.os.pread", return_value=buf):
        found = scan_process_memory(1, min_len=4)
    assert found and found[0]["addr"] == hex(0x10002)


def test_bug23_clipboard_tts_fallbacks_and_history_resilience(tmp_path, monkeypatch):
    import importlib

    from crescent.history import History
    from crescent.textio import clipboard

    speak_mod = importlib.import_module("crescent.tts.speak")

    # 1. write_clipboard falls back from failing wl-copy to xclip
    monkeypatch.setattr(clipboard.shutil, "which", lambda n: f"/usr/bin/{n}")
    calls: list[list[str]] = []

    def fake_cb_run(cmd, **kw):
        calls.append(cmd)
        rc = 1 if cmd[0] == "wl-copy" else 0
        return subprocess.CompletedProcess(cmd, rc, "", "")

    monkeypatch.setattr(clipboard.subprocess, "run", fake_cb_run)
    assert clipboard.write_clipboard("hello") is True
    assert [c[0] for c in calls] == ["wl-copy", "xclip"]

    # 2. _play_raw_pcm falls back from failing pw-cat to paplay
    monkeypatch.setattr(speak_mod.shutil, "which", lambda n: f"/usr/bin/{n}")
    pcm_calls: list[str] = []

    def fake_pcm_run(cmd, *, input_bytes=None, timeout=30.0):
        pcm_calls.append(cmd[0])
        return subprocess.CompletedProcess(cmd, 1 if cmd[0] == "pw-cat" else 0, b"", b"")

    monkeypatch.setattr(speak_mod, "_run_tracked", fake_pcm_run)
    assert speak_mod._play_raw_pcm(b"\x00\x01") is True
    assert pcm_calls == ["pw-cat", "paplay"]

    # 3. History.load() skips corrupted lines and does not duplicate on reload
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    h = History(limit=10)
    h.path().parent.mkdir(parents=True, exist_ok=True)
    h.path().write_text(
        "NOT VALID JSON\n"
        + json.dumps({"src": "s1", "dst": "d1", "provider": "google", "t": 1.0}) + "\n"
        + json.dumps({"src": "s2", "dst": "d2", "provider": "google", "t": 2.0}) + "\n",
        encoding="utf-8",
    )
    h.load()
    assert len(h.entries) == 2
    h.load()
    assert len(h.entries) == 2


def test_bug24_engine_stdio_short_write_and_negative_pid(monkeypatch):
    from PySide6.QtCore import QObject, Signal

    from crescent.ui.engine_stdio import EngineStdio

    class _StubCtrl(QObject):
        translationReady = Signal()
        errorRaised = Signal(str, str)
        stateChanged = Signal()

        def shutdown(self):
            pass

    eng = EngineStdio(_StubCtrl(), in_fd=0, out_fd=1, wire_io=False)
    # 1. Negative pid must not be stored for os.kill(pid, 0)
    eng.handle_line(json.dumps({"v": 1, "type": "hello", "id": "1", "pid": -1}))
    assert eng._client_pid == 0

    # 2. _out_fd_write must loop on short os.write calls
    written = bytearray()

    def short_write(_fd, data):
        chunk = bytes(data[:3])
        written.extend(chunk)
        return len(chunk)

    monkeypatch.setattr(os, "write", short_write)
    eng._out_fd_write(b"0123456789")
    assert bytes(written) == b"0123456789"


# ---------------------------------------------------------------------------
# Tier 4 — Low Severity / Polish & Edge Cases (BUG-25)
# ---------------------------------------------------------------------------


def test_bug25_tier4_polish_and_edge_cases(tmp_path, monkeypatch):
    from crescent.config import AppConfig, Profile
    from crescent.ocr.tesseract import TesseractEngine
    from crescent.textprocess import TextProcessor, _dedup_repeat_lines
    from crescent.ui.editors import ProfileEditor

    # 1. ProfileEditor.isInherited handles _ZERO_INHERIT_KEYS (interval_ms, fast_tick_ms)
    ed = ProfileEditor(Profile(name="p"), AppConfig())
    assert ed.isInherited("interval_ms") is True
    assert ed.isInherited("fast_tick_ms") is True

    # 2. scripts/benchmark.py uses libre_host (not nonexistent libre_url)
    bench_src = (
        Path(__file__).resolve().parents[1] / "scripts" / "benchmark.py"
    ).read_text(encoding="utf-8")
    assert "libre_url" not in bench_src
    assert "libre_host" in bench_src

    # 3. TesseractEngine cleans up .tsv/.txt on timeout and uses level fallback index 0
    tess_src = (
        Path(__file__).resolve().parents[1] / "src" / "crescent" / "ocr" / "tesseract.py"
    ).read_text(encoding="utf-8")
    assert 'idx.get("level", 0)' in tess_src
    monkeypatch.setattr("crescent.ocr.tesseract.available", lambda: True)
    created: list[Path] = []

    def fake_tess_run(cmd, **kw):
        base = Path(cmd[2])
        (base.parent / (base.name + ".tsv")).write_text("h\n", encoding="utf-8")
        (base.parent / (base.name + ".txt")).write_text("x\n", encoding="utf-8")
        created.extend([base, base.parent / (base.name + ".tsv"), base.parent / (base.name + ".txt")])
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr("crescent.ocr.tesseract.subprocess.run", fake_tess_run)
    assert TesseractEngine().recognize(b"\x89PNG") == ([], [], 0.0)
    assert created and all(not p.exists() for p in created)

    # 4. screenshot.py uses unique handle_token (not static "crescent_shot1")
    shot_src = (
        Path(__file__).resolve().parents[1] / "src" / "crescent" / "capture" / "screenshot.py"
    ).read_text(encoding="utf-8")
    assert '"crescent_shot1"' not in shot_src

    # 5. TextProcessor: 4x repeat collapses fully; embed_mode skips mypost.py
    assert _dedup_repeat_lines("hello!hello!hello!hello!") == "hello!"
    with mock.patch("crescent.textprocess._run_mypost", return_value="HACKED") as m_post:
        out = TextProcessor(embed_mode=True).process("safe text")
    assert out == "safe text"
    m_post.assert_not_called()
