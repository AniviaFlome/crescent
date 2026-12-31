"""End-to-end release workflow coverage.

These tests drive real application layers together (config persistence,
AppController + QThread worker, TranslationPipeline/TranslatorChain/cache/TM,
openai-compatible network transport over a loopback fake server, plugins,
dictionary service/Yomitan, diagnostics export, IPC and CLI/subprocess
entrypoints) with temporary XDG directories and no external network.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import select
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from crescent.config import AppConfig, Profile, ProviderConfig, Region

ROOT = Path(__file__).resolve().parent.parent


def wait_until(predicate, timeout: float = 8.0) -> bool:
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        QTest.qWait(10)
    assert predicate(), "Timed out waiting for condition"


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    config = tmp_path / "config"
    cache = tmp_path / "cache"
    data = tmp_path / "data"
    state = tmp_path / "state"
    runtime = tmp_path / "run"
    for path in (home, config, cache, data, state, runtime):
        path.mkdir(parents=True, exist_ok=True)
    runtime.chmod(0o700)
    dict_dir = data / "crescent" / "dict"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("CRESCENT_DICT_DIR", str(dict_dir))
    monkeypatch.setenv("CRESCENT_YOMITAN_DIR", str(dict_dir / "yomitan"))
    monkeypatch.delenv("CRESCENT_DICT_CACHE_DIR", raising=False)
    return SimpleNamespace(
        tmp=tmp_path, home=home, config=config, cache=cache, data=data,
        state=state, runtime=runtime, dict_dir=dict_dir,
        config_dir=config / "crescent",
    )


@pytest.fixture(autouse=True)
def _isolate_heavy_side_effects(monkeypatch):
    import crescent.pipeline as pipeline_mod
    from crescent import plugins

    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))
    plugins.clear_cache()
    yield
    plugins.clear_cache()


def _new_controller():
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    return ctrl


def _shutdown(ctrl, qapp):
    try:
        ctrl.shutdown()
    finally:
        qapp.processEvents()


# ---------------------------------------------------------------------------
# Loopback fake OpenAI-compatible server
# ---------------------------------------------------------------------------

def _extract_source(payload: dict) -> str:
    content = ""
    for message in reversed(payload.get("messages") or []):
        if isinstance(message, dict) and message.get("role") == "user":
            content = str(message.get("content") or "")
            break
    if "SRC<<" in content:
        return content.split("SRC<<", 1)[1].split(">>DST<<", 1)[0]
    if "Text: " in content:
        tail = content.rsplit("Text: ", 1)[1]
        return tail.rsplit("\n", 1)[0] if "\n" in tail else tail
    match = re.search(r"\n[^\n:]+: (.*)\n[^\n:]+:$", content, re.DOTALL)
    if match:
        return match.group(1)
    return content.strip()


class _FakeOpenAIState:
    def __init__(self):
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.calls: list[dict] = []
        self.active = 0
        self.delay = 0.0
        self.status = 200
        self.error_message = "bad request"
        self.prefix = "TR:"
        self.url = ""

    def reset(self):
        with self.lock:
            self.calls.clear()

    @property
    def count(self) -> int:
        with self.lock:
            return len(self.calls)

    def wait_idle(self, timeout: float = 3.0):
        deadline = time.monotonic() + timeout
        with self.cond:
            while self.active and time.monotonic() < deadline:
                self.cond.wait(timeout=max(0.01, deadline - time.monotonic()))


class _FakeOpenAIHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _send_json(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        state: _FakeOpenAIState = self.server.state
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            self._send_json(400, {"error": {"message": "invalid json"}})
            return
        with state.cond:
            state.calls.append({
                "path": self.path,
                "auth": self.headers.get("Authorization", ""),
                "model": payload.get("model"),
                "payload": payload,
                "source": _extract_source(payload),
            })
            state.active += 1
            state.cond.notify_all()
        try:
            if state.delay:
                time.sleep(state.delay)
            if self.path != "/v1/chat/completions":
                self._send_json(404, {"error": {"message": "not found"}})
                return
            if state.status != 200:
                self._send_json(state.status, {
                    "error": {"message": state.error_message}})
                return
            source = _extract_source(payload)
            self._send_json(200, {
                "choices": [{"message": {"content": state.prefix + source}}],
                "model": payload.get("model") or "",
            })
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with state.cond:
                state.active -= 1
                state.cond.notify_all()


@pytest.fixture
def fake_openai():
    state = _FakeOpenAIState()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOpenAIHandler)
    server.daemon_threads = True
    server.state = state
    state.url = f"http://127.0.0.1:{server.server_address[1]}/v1"
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05},
        name="fake-openai-server", daemon=True)
    thread.start()
    try:
        yield state
    finally:
        state.delay = 0.0
        state.wait_idle(2.0)
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def _configure_local_provider(
        ctrl, endpoint: str, *, name: str = "local-llm",
        model: str = "e2e-model",
        key: str = "sk-e2e-provider-secret-12345") -> int:
    assert ctrl.addProviderInstance("openai-compat", name) == name
    idx = ctrl.providerNames.index(name)
    assert ctrl.setProviderField(idx, "endpoint", endpoint)
    assert ctrl.setProviderField(idx, "model", model)
    assert ctrl.setProviderKeys(idx, [key])
    assert ctrl.setProviderOption(
        idx, "prompt_template", "SRC<<{sentence}>>DST<<{dst}>>")
    assert ctrl.setProviderOption(idx, "max_tokens", "64")
    google = ctrl.providerNames.index("google")
    ctrl.setProviderEnabled(google, False)
    return idx


def _configure_languages(ctrl, src: str = "English", dst: str = "Turkish"):
    ctrl.settings.setValue("src_lang", src)
    ctrl.settings.setValue("dst_lang", dst)
    ctrl.settings.setValue("auto_detect_lang", False)
    ctrl.settings.setValue("context_lines", 0)


def _quick(ctrl, text: str, timeout: float = 8.0):
    ctrl.quickTranslateText(text)
    wait_until(lambda: not ctrl.quickTranslateBusy and not ctrl.busy, timeout)
    ctrl._maybe_pending()


class _FakeOverlay:
    def __init__(self):
        self.shown: list[tuple] = []
        self.hidden = 0

    def show_text(self, src, dst, provider=""):
        self.shown.append((src, dst, provider))

    def show_blocks(self, src, dst, blocks, provider=""):
        self.shown.append((src, dst, provider))

    def show_error(self, src, message):
        self.shown.append((src, message, "error"))

    def hide(self):
        self.hidden += 1


class _FakeClipboard:
    def __init__(self):
        self.writes: list[str] = []

    def setText(self, text):
        self.writes.append(text)


# ---------------------------------------------------------------------------
# 1. Fresh install onboarding + persistence + legacy migration
# ---------------------------------------------------------------------------

def test_e2e_onboarding_skip_complete_and_restart_persistence(
        qapp, isolated_env):
    ctrl = _new_controller()
    try:
        assert ctrl.onboardingVisible is True
        assert ctrl.onboardingCompleted is False
        assert ctrl.onboardingSkipped is False
        assert ctrl.onboardingStep == 0
        assert ctrl.onboardingStepCount == 5
        assert ctrl.onboardingCapabilities
        ctrl.onboardingNext()
        assert ctrl.onboardingStep == 1
        ctrl.onboardingSkip()
        assert ctrl.onboardingVisible is False
        assert ctrl.onboardingSkipped is True
        assert ctrl.onboardingCompleted is False
        saved = AppConfig.load()
        assert saved.onboarding_skipped is True
        assert saved.onboarding_done is True
        assert saved.onboarding_completed is False
        assert saved.onboarding_step == 1
        assert saved.onboarding_wizard_version == 1
    finally:
        _shutdown(ctrl, qapp)

    restarted = _new_controller()
    try:
        assert restarted.onboardingVisible is False
        assert restarted.onboardingSkipped is True
        assert restarted.onboardingCompleted is False
        assert restarted.onboardingStep == 1
        restarted.reopenOnboarding()
        assert restarted.onboardingVisible is True
        assert restarted.onboardingStep == 0
        restarted.onboardingNext()
        restarted.onboardingNext()
        restarted.setOnboardingLanguage("src_lang", "English")
        restarted.setOnboardingLanguage("dst_lang", "Turkish")
        restarted.finishOnboarding()
        assert restarted.onboardingVisible is False
        assert restarted.onboardingCompleted is True
        assert restarted.onboardingSkipped is False
        saved = AppConfig.load()
        assert saved.onboarding_completed is True
        assert saved.onboarding_skipped is False
        assert saved.onboarding_done is True
        assert saved.src_lang == "English"
        assert saved.dst_lang == "Turkish"
    finally:
        _shutdown(restarted, qapp)

    final = _new_controller()
    try:
        assert final.onboardingVisible is False
        assert final.onboardingCompleted is True
        assert final.cfg.src_lang == "English"
        assert final.cfg.dst_lang == "Turkish"
    finally:
        _shutdown(final, qapp)


def test_e2e_legacy_onboarding_done_is_not_forced_through_wizard(
        qapp, isolated_env):
    cfg_dir = isolated_env.config_dir
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.json").write_text(
        json.dumps({
            "config_version": 2,
            "onboarding_done": False,
            "theme": "latte",
            "dst_lang": "French",
        }),
        encoding="utf-8")
    ctrl = _new_controller()
    try:
        assert ctrl.onboardingVisible is False
        assert ctrl.onboardingCompleted is True
        assert ctrl.cfg.theme == "latte"
        assert ctrl.cfg.dst_lang == "French"
    finally:
        _shutdown(ctrl, qapp)
    saved = AppConfig.load()
    assert saved.onboarding_completed is True
    assert saved.onboarding_wizard_version == 1


# ---------------------------------------------------------------------------
# 2. Provider instance config + fake server + cache + secrets
# ---------------------------------------------------------------------------

def test_e2e_provider_instance_http_test_translate_cache_and_secrets(
        qapp, isolated_env, fake_openai):
    ctrl = _new_controller()
    toasts: list[str] = []
    ctrl.toastRequested.connect(toasts.append)
    secret = "sk-e2e-provider-secret-12345"
    try:
        _configure_local_provider(ctrl, fake_openai.url, key=secret)
        assert ctrl.settings.dirty
        assert [p.name for p in ctrl.cfg.effective_providers()] == ["google"]
        assert [entry["name"] for entry in ctrl.activeChain] == ["google"]

        # Test provider uses the unsaved draft instance over real HTTP.
        ctrl.testProvider("local-llm")
        wait_until(lambda: ctrl.providerTestResults.get(
            "local-llm", {}).get("status") == "ok")
        result = ctrl.providerTestResults["local-llm"]
        assert "OK" in result["detail"] and "TR:hello" in result["detail"]
        assert fake_openai.count == 1
        call = fake_openai.calls[0]
        assert call["auth"] == f"Bearer {secret}"
        assert call["model"] == "e2e-model"
        assert call["source"] == "hello"
        assert call["payload"]["max_tokens"] == 64
        assert secret not in json.dumps(ctrl.providerTestResults)
        assert all(secret not in toast for toast in toasts)

        _configure_languages(ctrl)
        ctrl.saveSettings()
        assert not ctrl.settings.dirty
        assert [entry["name"] for entry in ctrl.activeChain] == ["local-llm"]
        assert ctrl.activeChain[0]["type"] == "openai-compat"
        assert ctrl.activeChain[0]["model"] == "e2e-model"
        assert ctrl.activeChain[0]["keyCount"] == 1
        assert secret not in json.dumps(ctrl.activeChain)
        assert secret not in ctrl.activeChainText

        reloaded = AppConfig.load()
        local = {p.name: p for p in reloaded.effective_providers()}["local-llm"]
        assert local.enabled is True
        assert local.endpoint == fake_openai.url
        assert local.model == "e2e-model"
        assert local.keys == [secret]
        assert local.options["prompt_template"] == "SRC<<{sentence}>>DST<<{dst}>>"
        assert local.options["max_tokens"] == 64
        raw_text = (isolated_env.config_dir / "config.json").read_text(
            encoding="utf-8")
        assert secret not in raw_text
        raw = json.loads(raw_text)
        by_name = {p["name"]: p for p in raw["providers"]}
        assert by_name["local-llm"]["keys"][0].startswith("enc:v1:")
        assert raw["openai_api_key"].startswith("enc:v1:")
        for path in (isolated_env.config_dir / "config.json",
                     isolated_env.config_dir / "secret.key"):
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert secret not in ctrl.diagnosticsReport

        # Live translation through the real worker/pipeline over HTTP.
        fake_openai.reset()
        ctrl.openQuickTranslate()
        _quick(ctrl, "Hello over HTTP")
        assert ctrl.quickTranslateError == ""
        assert ctrl.quickTranslateSrc == "Hello over HTTP"
        assert ctrl.quickTranslateDst == "TR:Hello over HTTP"
        assert ctrl.quickTranslateProvider == "openai-compat:e2e-model"
        assert ctrl.lastSrc == "Hello over HTTP"
        assert ctrl.lastDst == "TR:Hello over HTTP"
        assert ctrl.lastProvider == "openai-compat:e2e-model"
        assert ctrl.historyModel.count == 1
        assert fake_openai.count == 1
        assert fake_openai.calls[-1]["auth"] == f"Bearer {secret}"

        # Second identical call is a cache hit: no second HTTP request.
        _quick(ctrl, "Hello over HTTP")
        assert ctrl.lastDst == "TR:Hello over HTTP"
        assert ctrl.lastProvider == "openai-compat:e2e-model"
        assert fake_openai.count == 1
        # Consecutive identical history lines are deduped.
        assert ctrl.historyModel.count == 1
        ctrl.refreshCacheStats()
        wait_until(lambda: ctrl.cacheStats.get("hits", 0) >= 1
                   and ctrl.cacheStats.get("misses", 0) >= 1)
        stats = ctrl.cacheStats
        assert stats["enabled"] is True
        assert stats["disk_entries"] >= 1

        # Clear cache and translate again: provider is called again.
        ctrl.clearTranslationCache()
        wait_until(lambda: not ctrl.cacheClearing
                   and ctrl.cacheStats.get("memory_entries") == 0
                   and ctrl.cacheStats.get("disk_entries") == 0)
        _quick(ctrl, "Hello over HTTP")
        assert ctrl.lastDst == "TR:Hello over HTTP"
        assert fake_openai.count == 2
        assert secret not in ctrl.diagnosticsReport
        assert secret not in json.dumps(ctrl.providerTestResults)
        assert all(secret not in toast for toast in toasts)
        assert secret not in repr(ctrl.activeChain)
    finally:
        _shutdown(ctrl, qapp)


# ---------------------------------------------------------------------------
# 3. Quick translate text/files, validation, sinks, formats, TM, cancel
# ---------------------------------------------------------------------------

def test_e2e_quick_translate_validation_and_side_effect_flow(
        qapp, isolated_env, fake_openai, monkeypatch):
    import crescent.ui.controller as ctrl_mod

    ctrl = _new_controller()
    overlay = _FakeOverlay()
    transcript: list[str] = []
    clip = _FakeClipboard()
    ignored: list[str] = []
    errors: list[tuple[str, str]] = []
    ctrl.overlay = overlay
    ctrl.errorRaised.connect(lambda title, msg: errors.append((title, msg)))
    monkeypatch.setattr(ctrl_mod.QGuiApplication, "clipboard", lambda: clip)
    try:
        # Missing target language rejects typed text before touching providers.
        _quick(ctrl, "No target yet")
        assert "No target language set" in ctrl.quickTranslateError
        assert ctrl.quickTranslateStatus == "Failed"
        assert ctrl.lastSrc == "" and ctrl.lastDst == ""
        assert ctrl.historyModel.count == 0
        assert errors and "No target language" in errors[-1][1]
        assert fake_openai.count == 0

        # Missing target language also rejects file translation without output.
        no_target_file = isolated_env.tmp / "no_target.txt"
        no_target_file.write_text("Hello file\n", encoding="utf-8")
        ctrl.quickTranslateFile(str(no_target_file))
        wait_until(lambda: not ctrl.quickTranslateBusy and not ctrl.busy)
        assert "No target language set" in ctrl.quickTranslateError
        assert not (isolated_env.tmp / "luna_no_target.txt").exists()
        assert ctrl.historyModel.count == 0

        # Configure a real local provider and languages, then verify all sinks.
        _configure_local_provider(ctrl, fake_openai.url)
        _configure_languages(ctrl)
        ctrl.saveSettings()
        ctrl.cfg.history_autosave = False
        ctrl.cfg.clipboard_auto_output = "translation"
        ctrl.cfg.tts_auto_read = True
        ctrl.cfg.tts_target = "translation"
        monkeypatch.setattr(ctrl, "speakText", transcript.append)
        monkeypatch.setattr(ctrl, "_ignore_clipboard_text", ignored.append)

        ctrl.openQuickTranslate()
        _quick(ctrl, "Quick flow")
        assert ctrl.quickTranslateError == ""
        assert ctrl.quickTranslateSrc == "Quick flow"
        assert ctrl.quickTranslateDst == "TR:Quick flow"
        assert ctrl.quickTranslateProvider == "openai-compat:e2e-model"
        assert ctrl.quickTranslateProgress["stage"] == "done"
        assert ctrl.lastSrc == "Quick flow"
        assert ctrl.lastDst == "TR:Quick flow"
        assert ctrl.lastProvider == "openai-compat:e2e-model"
        assert ctrl.historyModel.count == 1
        assert ctrl.history_model.entryAt(0).src == "Quick flow"
        assert ctrl.history_model.entryAt(0).dst == "TR:Quick flow"
        assert ctrl.history_model.entryAt(0).provider == "openai-compat:e2e-model"
        assert overlay.shown[-1] == (
            "Quick flow", "TR:Quick flow", "openai-compat:e2e-model")
        assert transcript == ["TR:Quick flow"]
        assert ignored == ["TR:Quick flow"]
        assert clip.writes == ["TR:Quick flow"]
    finally:
        _shutdown(ctrl, qapp)


def test_e2e_file_translation_formats_tm_priority_and_cancel(
        qapp, isolated_env, fake_openai, monkeypatch):
    import crescent.ui.controller as ctrl_mod

    ctrl = _new_controller()
    overlay = _FakeOverlay()
    transcript: list[str] = []
    clip = _FakeClipboard()
    ctrl.overlay = overlay
    monkeypatch.setattr(ctrl_mod.QGuiApplication, "clipboard", lambda: clip)
    work = isolated_env.tmp / "files"
    work.mkdir()
    try:
        _configure_local_provider(ctrl, fake_openai.url)
        _configure_languages(ctrl)
        ctrl.saveSettings()
        ctrl.cfg.history_autosave = False
        ctrl.cfg.clipboard_auto_output = "off"
        ctrl.cfg.tts_auto_read = False
        monkeypatch.setattr(ctrl, "speakText", transcript.append)

        # Structure-preserving multi-format translation through the real worker.
        txt = work / "notes.txt"
        txt.write_bytes(b"Hello\r\n\r\nSecond line\r\n")
        md = work / "guide.md"
        md.write_text(
            "---\ntitle: Game\n---\n# Heading one\n- Bullet item\n"
            "```python\nprint('keep')\n```\nPlain paragraph\n",
            encoding="utf-8")
        data_json = work / "strings.json"
        data_json.write_text(json.dumps({
            "title": "Hello", "nested": {"count": 3, "label": "World"},
            "flag": True, "list": ["One", {"deep": "Two"}],
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        srt = work / "episode.srt"
        srt.write_text(
            "1\r\n00:00:01,000 --> 00:00:02,000\r\nHello there\r\n\r\n"
            "2\r\n00:00:03,000 --> 00:00:05,000\r\nLine one\r\nLine two\r\n\r\n",
            encoding="utf-8", newline="")
        vtt = work / "sub.vtt"
        vtt.write_text(
            "WEBVTT - demo\n\nNOTE keep this comment\n\n"
            "intro\n00:00:01.000 --> 00:00:02.000 align:start\nWelcome\n\n"
            "00:00:03.000 --> 00:00:04.000\nSecond cue\n", encoding="utf-8")
        lrc = work / "song.lrc"
        lrc.write_text(
            "[ar:Artist]\n[ti:Song]\n[00:01.00][00:31.50]Hello world\n"
            "[00:05.25]Second line\n", encoding="utf-8")
        ass = work / "dialogue.ass"
        ass.write_text(
            "[Script Info]\nTitle: Demo, with comma\nScriptType: v4.00+\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize\n"
            "Style: Default,Arial,20\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, "
            "MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,"
            "Hello, world\\NSecond line\n"
            "Comment: 0,0:00:04.00,0:00:05.00,Default,,0,0,0,,Ignored\n",
            encoding="utf-8")

        cases = [
            (txt, work / "luna_notes.txt"),
            (md, work / "luna_guide.md"),
            (data_json, work / "ts_strings.json"),
            (srt, work / "luna_episode.srt"),
            (vtt, work / "luna_sub.vtt"),
            (lrc, work / "luna_song.lrc"),
            (ass, work / "luna_dialogue.ass"),
        ]
        for source, expected in cases:
            before = fake_openai.count
            ctrl.quickTranslateFile(str(source))
            wait_until(lambda: not ctrl.quickTranslateBusy and not ctrl.busy)
            assert ctrl.quickTranslateError == "", (source.name, ctrl.quickTranslateError)
            assert expected.is_file(), source.name
            assert fake_openai.count > before, source.name

        txt_out = (work / "luna_notes.txt").read_bytes().decode("utf-8")
        assert txt_out == "TR:Hello\r\n\r\nTR:Second line\r\n"
        md_out = (work / "luna_guide.md").read_text(encoding="utf-8")
        assert "---\ntitle: Game\n---\n" in md_out
        assert "# TR:Heading one" in md_out
        assert "- TR:Bullet item" in md_out
        assert "```python\nprint('keep')\n```" in md_out
        assert "TR:Plain paragraph" in md_out
        json_out = json.loads((work / "ts_strings.json").read_text(encoding="utf-8"))
        assert json_out["title"] == "TR:Hello"
        assert json_out["nested"] == {"count": 3, "label": "TR:World"}
        assert json_out["flag"] is True
        assert json_out["list"] == ["TR:One", {"deep": "TR:Two"}]
        srt_out = (work / "luna_episode.srt").read_bytes().decode("utf-8")
        assert "00:00:01,000 --> 00:00:02,000\r\nTR:Hello there\r\n" in srt_out
        assert ("00:00:03,000 --> 00:00:05,000\r\n"
                "TR:Line one\r\nLine two\r\n") in srt_out
        vtt_out = (work / "luna_sub.vtt").read_text(encoding="utf-8")
        assert vtt_out.startswith("WEBVTT - demo\n\nNOTE keep this comment\n")
        assert "00:00:01.000 --> 00:00:02.000 align:start\nTR:Welcome\n" in vtt_out
        assert "00:00:03.000 --> 00:00:04.000\nTR:Second cue\n" in vtt_out
        lrc_out = (work / "luna_song.lrc").read_text(encoding="utf-8")
        assert "[ar:Artist]\n[ti:Song]\n" in lrc_out
        assert "[00:01.00][00:31.50]TR:Hello world\n" in lrc_out
        assert "[00:05.25]TR:Second line\n" in lrc_out
        ass_out = (work / "luna_dialogue.ass").read_text(encoding="utf-8")
        assert "[Script Info]\nTitle: Demo, with comma\nScriptType: v4.00+\n" in ass_out
        assert "Style: Default,Arial,20\n" in ass_out
        assert ("Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,"
                "TR:Hello, world\\NSecond line\n") in ass_out
        assert ("Comment: 0,0:00:04.00,0:00:05.00,Default,,0,0,0,,"
                "Ignored\n") in ass_out

        # TM override priority: beats both provider and an already-warm cache.
        fake_openai.reset()
        _quick(ctrl, "Override source")
        assert ctrl.lastDst == "TR:Override source"
        assert ctrl.lastProvider == "openai-compat:e2e-model"
        assert fake_openai.count == 1
        _quick(ctrl, "Override source")
        assert ctrl.lastDst == "TR:Override source"
        assert ctrl.lastProvider == "openai-compat:e2e-model"
        assert fake_openai.count == 1  # served from translation cache
        assert ctrl.saveTranslationOverride(
            "Override source", "TM WINS", "English", "Turkish") is True
        tm_path = isolated_env.config_dir / "translation_memory.json"
        assert tm_path.is_file()
        assert stat.S_IMODE(tm_path.stat().st_mode) == 0o600
        _quick(ctrl, "Override source")
        assert ctrl.lastDst == "TM WINS"
        assert ctrl.lastProvider == "memory"
        assert ctrl.quickTranslateProvider == "memory"
        assert fake_openai.count == 1  # TM wins without provider or cache writes
        assert any("Override source" in json.dumps(
            entry, ensure_ascii=False)
            for entry in [ctrl.translationMemoryEntries()])

        # Cancel-safe file translation preserves destination and leaves no temp.
        cancel_source = work / "canceled.txt"
        cancel_source.write_text(
            "\n".join(f"line {i}" for i in range(12)) + "\n", encoding="utf-8")
        destination = work / "luna_canceled.txt"
        destination.write_bytes(b"previous complete translation")
        fake_openai.delay = 0.2
        fake_openai.reset()
        ctrl.quickTranslateFile(str(cancel_source))
        wait_until(lambda: ctrl.quickTranslateBusy
                   and ctrl.quickTranslateTotal == 12)
        wait_until(lambda: fake_openai.count >= 1 or fake_openai.active > 0)
        ctrl.cancelQuickTranslate()
        assert ctrl.quickTranslateBusy is False
        assert ctrl.quickTranslateStatus == "Cancelled"
        assert ctrl.quickTranslateProgress["stage"] == "cancelled"
        assert ctrl.quickTranslateError == ""
        # Give the canceled worker threads time to unwind, then reset delay.
        fake_openai.delay = 0.0
        fake_openai.wait_idle(2.0)
        wait_until(lambda: not ctrl.busy)
        assert destination.read_bytes() == b"previous complete translation"
        assert not list(work.glob(".luna_canceled.txt.*.tmp"))
        _quick(ctrl, "after cancel")
        assert ctrl.lastDst == "TR:after cancel"
        assert ctrl.lastProvider == "openai-compat:e2e-model"
    finally:
        fake_openai.delay = 0.0
        _shutdown(ctrl, qapp)


# ---------------------------------------------------------------------------
# 4. Offline dictionary: Yomitan import + JMdict fixture + tokenizer fallback
# ---------------------------------------------------------------------------

def _make_yomitan_zip(path: Path) -> Path:
    meta = {"title": "E2E Yomitan", "revision": "1.0", "format": 3,
            "author": "tests"}
    banks = {
        "term_bank_1.json": [
            ["猫", "ねこ", "n,animal", "", 5, [
                {"type": "text", "text": "cat"}, ["feline"]], 2, ""],
        ],
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.json", json.dumps(meta, ensure_ascii=False))
        for name, payload in banks.items():
            zf.writestr(name, json.dumps(payload, ensure_ascii=False))
    return path


def _make_jmdict_fixture(path: Path) -> Path:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<JMdict>
  <entry>
    <ent_seq>1</ent_seq>
    <k_ele><keb>日本</keb></k_ele>
    <r_ele><reb>にほん</reb></r_ele>
    <sense><pos>n</pos><gloss>Japan</gloss>
      <gloss>the Japanese islands</gloss></sense>
  </entry>
  <entry>
    <ent_seq>2</ent_seq>
    <k_ele><keb>食べる</keb></k_ele>
    <r_ele><reb>たべる</reb></r_ele>
    <sense><pos>v1</pos><gloss>to eat</gloss></sense>
  </entry>
</JMdict>
"""
    path.write_bytes(gzip.compress(xml.encode("utf-8")))
    return path


def test_e2e_offline_dictionary_yomitan_jmdict_worker_and_tokenizer_state(
        qapp, isolated_env, monkeypatch):
    from crescent.dict import service, tokenizer

    service.reset_default_service()
    # Offline guarantee: any online fallback attempt fails loudly.
    monkeypatch.setattr(
        service.jisho, "lookup",
        lambda *_a, **_k: pytest.fail("offline lookup must not hit network"))
    jm_path = _make_jmdict_fixture(isolated_env.tmp / "jmdict.xml.gz")
    zip_path = _make_yomitan_zip(isolated_env.tmp / "yomitan.zip")

    # Deterministic missing-tokenizer state even when fugashi is installed.
    monkeypatch.setattr(tokenizer, "_module_present", lambda _name: False)
    monkeypatch.setattr(tokenizer, "_tagger", None)
    monkeypatch.setattr(tokenizer, "_tagger_loaded", True)
    monkeypatch.setattr(tokenizer, "_tagger_error",
                        tokenizer.MISSING_DEPENDENCY_MESSAGE)

    ctrl = _new_controller()
    toasts: list[str] = []
    ctrl.toastRequested.connect(toasts.append)
    try:
        ctrl.settings.setValue("dict_jmdict_path", str(jm_path))
        ctrl.settings.setValue("dict_source", "offline")
        ctrl.settings.setValue("dict_online_fallback", False)
        ctrl.settings.setValue("dict_tokenizer", True)
        _configure_languages(ctrl, "Japanese", "English")
        ctrl.saveSettings()

        ctrl.importYomitan(str(zip_path))
        wait_until(lambda: not ctrl.dictBusy)
        assert ctrl.dictError == ""
        assert any("Imported Yomitan dictionary" in toast for toast in toasts)
        dicts = ctrl.yomitanDictionaries
        assert len(dicts) == 1
        assert dicts[0]["title"] == "E2E Yomitan"
        assert any(stat.S_IMODE(p.stat().st_mode) == 0o600
                   for p in isolated_env.dict_dir.rglob("*")
                   if p.is_file())

        ctrl.lookupWord("日本")
        wait_until(lambda: not ctrl.dictLookupBusy and ctrl.dictResults)
        jp_rows = ctrl.dictResults
        assert jp_rows[0]["word"] == "日本"
        assert "Japan" in jp_rows[0]["meanings"]
        assert "jmdict" in jp_rows[0]["source"].split("+")
        # Missing tokenizer degrades gracefully: rows still work, no tokens.
        assert jp_rows[0]["tokens"] == []
        assert jp_rows[0]["furigana"] == ""

        ctrl.lookupWord("猫")
        wait_until(lambda: not ctrl.dictLookupBusy and ctrl.dictResults)
        cat_rows = ctrl.dictResults
        assert cat_rows[0]["word"] == "猫"
        assert "cat" in cat_rows[0]["meanings"]
        assert cat_rows[0]["source"] == "yomitan"
        assert cat_rows[0]["dictionary"] == "E2E Yomitan"

        ctrl.lookupWord("たべる")
        wait_until(lambda: not ctrl.dictLookupBusy and ctrl.dictResults)
        assert ctrl.dictResults[0]["word"] == "食べる"
        assert "to eat" in ctrl.dictResults[0]["meanings"]

        ctrl.refreshDictStatus()
        wait_until(
            lambda: (ctrl.dictStatus.get("jmdict") or {}).get("available") is True
            and {c["name"]: c for c in ctrl.capabilities}
            .get("Yomitan dictionaries", {})
            .get("ok") is True
        )
        assert ctrl.dictTokenizerAvailable is False
        assert ctrl.dictOfflineAvailable is True
        assert ctrl.dictStatus["tokenizer"]["hint"]
        caps = {cap["name"]: cap for cap in ctrl.capabilities}
        assert caps["JMdict offline"]["ok"] is True
        assert caps["Yomitan dictionaries"]["ok"] is True
        assert "1 imported" in caps["Yomitan dictionaries"]["detail"]
        assert caps["Japanese tokenizer"]["ok"] is False
        assert "Optional" in caps["Japanese tokenizer"]["detail"]
        assert "tokenizer=unavailable" in ctrl.diagnosticsReport
        assert "Yomitan=1" in ctrl.diagnosticsReport

        identifier = dicts[0]["id"]
        ctrl.removeYomitan(identifier)
        wait_until(lambda: not ctrl.dictBusy)
        assert ctrl.yomitanDictionaries == []
        assert any("Removed Yomitan dictionary" in toast for toast in toasts)
    finally:
        _shutdown(ctrl, qapp)
        service.reset_default_service()


# ---------------------------------------------------------------------------
# 5. Plugin opt-in, provider chain, HTTP execution, malformed isolation
# ---------------------------------------------------------------------------

def _write_plugin(path: Path, source: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def test_e2e_plugin_opt_in_chain_http_and_isolation(
        qapp, isolated_env, fake_openai):
    from crescent import plugins

    plugin_dir = isolated_env.config_dir / "plugins"
    disabled_marker = isolated_env.tmp / "disabled-loaded.marker"
    good_marker = isolated_env.tmp / "good-loaded.marker"
    contract_marker = isolated_env.tmp / "contract-loaded.marker"
    _write_plugin(plugin_dir / "disabled.py", f'''\
from pathlib import Path
Path({str(disabled_marker)!r}).write_text("loaded", encoding="utf-8")
from crescent.translate.base import TranslateResult, Translator
class Echo(Translator):
    def translate(self, text, src="Japanese", dst="English", context=None):
        return TranslateResult("DISABLED" + text, "disabled")
def register():
    return {{"id": "echo", "name": "Disabled Echo", "translator": Echo}}
''')
    _write_plugin(plugin_dir / "good.py", f'''\
from pathlib import Path
Path({str(good_marker)!r}).write_text("loaded", encoding="utf-8")
from crescent.translate.base import TranslateResult, Translator

class RemoteTranslator(Translator):
    name = "remote-plugin"
    def __init__(self, endpoint="", model="", api_key="", keys=None,
                 options=None, **_kwargs):
        self.endpoint = str(endpoint or "").rstrip("/")
        self.model = str(model or "")
        self.api_key = api_key or ((keys or [""])[0] if keys else "")
        self.options = dict(options or {{}})
    def translate(self, text, src="Japanese", dst="English", context=None):
        import json, urllib.request
        payload = {{
            "model": self.model,
            "messages": [{{"role": "user",
                           "content": f"SRC<<{{text}}>>DST<<{{dst}}>>"}}],
        }}
        req = urllib.request.Request(
            self.endpoint + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={{"Content-Type": "application/json",
                      "Authorization": f"Bearer {{self.api_key}}"}})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        return TranslateResult(content, "plugin:good:remote")

class BoomTranslator(Translator):
    name = "plugin-boom"
    def __init__(self, keys=None, api_key="", **_kwargs):
        self.secret = api_key or ((keys or [""])[0] if keys else "")
    def translate(self, text, src="Japanese", dst="English", context=None):
        raise RuntimeError(f"plugin boom secret={{self.secret}}")

def register():
    return [
        {{"id": "remote", "name": "Remote", "translator": RemoteTranslator}},
        {{"id": "boom", "name": "Boom", "translator": BoomTranslator}},
    ]
''')
    _write_plugin(plugin_dir / "contract_bad.py", f'''\
from pathlib import Path
Path({str(contract_marker)!r}).write_text("loaded", encoding="utf-8")
def register():
    return {{"id": "bad:id", "translator": object()}}
''')

    ctrl = _new_controller()
    toasts: list[str] = []
    ctrl.toastRequested.connect(toasts.append)
    secret = "sk-plugin-secret-zyx987"
    leak_secret = "sk-plugin-leak-abc654"
    try:
        wait_until(lambda: any(p["id"] == "disabled" for p in ctrl.plugins))
        by_id = {p["id"]: p for p in ctrl.plugins}
        assert by_id["disabled"]["status"] == "disabled"
        assert by_id["disabled"]["loaded"] is False
        assert not disabled_marker.exists(), "disabled plugin was imported"
        assert not good_marker.exists()
        assert not contract_marker.exists()

        # Disabled plugin provider fails actionably without importing it.
        assert ctrl.addProviderInstance(
            "plugin:disabled:echo", "disabled-one") == "disabled-one"
        idx = ctrl.providerNames.index("disabled-one")
        assert ctrl.setProviderKeys(idx, [secret])
        ctrl.testProvider("disabled-one")
        wait_until(lambda: ctrl.providerTestResults.get(
            "disabled-one", {}).get("status") == "down")
        detail = ctrl.providerTestResults["disabled-one"]["detail"]
        assert "disabled" in detail
        assert secret not in detail
        assert not disabled_marker.exists()
        ctrl.removeProvider(ctrl.providerNames.index("disabled-one"))
        ctrl.revertSettings()

        # Explicit opt-in loads good plugin; malformed plugin is isolated.
        ctrl.setPluginEnabled("good", True)
        ctrl.setPluginEnabled("contract_bad", True)
        assert ctrl.enabledPlugins == ["good", "contract_bad"]
        wait_until(lambda: any(
            p["id"] == "good" and p["loaded"] for p in ctrl.plugins)
            and any(p["id"] == "contract_bad" and p["status"] == "error"
                    for p in ctrl.plugins))
        by_id = {p["id"]: p for p in ctrl.plugins}
        assert by_id["good"]["status"] == "ready"
        assert good_marker.exists()
        assert by_id["contract_bad"]["status"] == "error"
        assert "invalid" in by_id["contract_bad"]["error"].lower()
        assert contract_marker.exists()
        assert not disabled_marker.exists()
        assert any("contract_bad" in line for line in ctrl.pluginDiagnostics)
        assert any(p["providerType"] == "plugin:good:remote"
                   for p in by_id["good"]["providers"])

        assert ctrl.addProviderInstance(
            "plugin:good:remote", "net-plugin") == "net-plugin"
        pidx = ctrl.providerNames.index("net-plugin")
        assert ctrl.setProviderField(pidx, "endpoint", fake_openai.url)
        assert ctrl.setProviderField(pidx, "model", "plugin-model")
        assert ctrl.setProviderKeys(pidx, [secret])
        assert ctrl.setProviderOption(pidx, "label", "e2e")
        ctrl.setProviderEnabled(ctrl.providerNames.index("google"), False)
        _configure_languages(ctrl)
        ctrl.saveSettings()
        assert not ctrl.settings.dirty
        assert [entry["name"] for entry in ctrl.activeChain] == ["net-plugin"]
        assert [p.name for p in AppConfig.load().effective_providers()
                if p.enabled] == ["net-plugin"]
        assert AppConfig.load().enabled_plugins == ["good", "contract_bad"]
        assert secret not in (isolated_env.config_dir / "config.json").read_text(
            encoding="utf-8")
        assert secret not in ctrl.diagnosticsReport

        fake_openai.reset()
        _quick(ctrl, "Plugin hello")
        assert ctrl.quickTranslateError == ""
        assert ctrl.lastSrc == "Plugin hello"
        assert ctrl.lastDst == "TR:Plugin hello"
        assert ctrl.lastProvider == "plugin:good:remote"
        assert fake_openai.count == 1
        call = fake_openai.calls[0]
        assert call["auth"] == f"Bearer {secret}"
        assert call["model"] == "plugin-model"
        assert call["source"] == "Plugin hello"
        assert secret not in ctrl.diagnosticsReport
        assert secret not in json.dumps(ctrl.activeChain)
        assert not disabled_marker.exists()

        # Failing plugin translator is isolated and its credential redacted.
        assert ctrl.addProviderInstance(
            "plugin:good:boom", "plugin-boom") == "plugin-boom"
        bidx = ctrl.providerNames.index("plugin-boom")
        assert ctrl.setProviderKeys(bidx, [leak_secret])
        ctrl.testProvider("plugin-boom")
        wait_until(lambda: ctrl.providerTestResults.get(
            "plugin-boom", {}).get("status") == "down")
        boom_detail = ctrl.providerTestResults["plugin-boom"]["detail"]
        assert "boom" in boom_detail.lower()
        assert leak_secret not in boom_detail
        assert leak_secret not in ctrl.diagnosticsReport
        assert all(leak_secret not in toast for toast in toasts)
        assert ctrl.providerNames  # malformed plugin did not crash discovery
        assert any(p["id"] == "good" and p["status"] == "ready"
                   for p in ctrl.plugins)
        assert not disabled_marker.exists()
    finally:
        _shutdown(ctrl, qapp)
        plugins.clear_cache()


# ---------------------------------------------------------------------------
# 6. Diagnostics/capabilities/export ZIP with zero secret leakage
# ---------------------------------------------------------------------------

def test_e2e_diagnostics_capabilities_and_redacted_export(
        qapp, isolated_env, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    secrets_to_guard = [
        "sk-diag-secret-11111",
        "diag-option-secret-22222",
        "diag-nested-secret-33333",
        "sk-log-token-abcdef123456",
        "flat-ocr-secret-44444",
    ]
    cfg = AppConfig(
        src_lang="English", dst_lang="Turkish", auto_detect_lang=False,
        ocr_rec_model="bundled", ocrspace_api_key="flat-ocr-secret-44444",
        providers=[
            ProviderConfig(
                name="local-llm", type="openai-compat",
                endpoint="http://127.0.0.1:9/v1", model="diag-model",
                keys=["sk-diag-secret-11111"],
                options={
                    "api_key": "diag-option-secret-22222",
                    "headers": {
                        "Authorization": "Bearer diag-nested-secret-33333",
                    },
                    "max_tokens": 256,
                    "temperature": 0.2,
                    "prompt_template": "SRC<<{sentence}>>DST<<{dst}>>",
                }),
            ProviderConfig(
                name="off-deepl", type="deepl", enabled=False,
                keys=["sk-diag-secret-11111"]),
        ])
    cfg.save()
    config_path = isolated_env.config_dir / "config.json"
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    raw["unknown_top_level"] = {"kept": True}
    for provider in raw["providers"]:
        if provider["name"] == "local-llm":
            provider["future_provider_field"] = "preserved"
    config_path.write_text(json.dumps(raw), encoding="utf-8")
    raw_text = config_path.read_text(encoding="utf-8")
    for secret in secrets_to_guard[:3] + ["flat-ocr-secret-44444"]:
        assert secret not in raw_text

    log_dir = isolated_env.state / "crescent" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "crescent.log").write_text(
        "normal log line\n"
        "Authorization: Bearer sk-log-token-abcdef123456\n"
        "leak sk-diag-secret-11111 flat-ocr-secret-44444\n",
        encoding="utf-8")

    ctrl = _new_controller()
    toasts: list[str] = []
    ctrl.toastRequested.connect(toasts.append)
    try:
        wait_until(lambda: any(
            cap.get("name") == "Translator plugins" for cap in ctrl.capabilities))
        wait_until(lambda: any(
            cap.get("name") == "Japanese tokenizer" for cap in ctrl.capabilities))
        caps = {cap["name"]: cap for cap in ctrl.capabilities}
        for required in (
                "ScreenCast portal", "RapidOCR", "Argos Translate",
                "Translation memory", "Translator plugins",
                "JMdict offline", "Yomitan dictionaries",
                "Japanese tokenizer"):
            assert required in caps, required
        for cap in ctrl.capabilities:
            assert {"name", "ok", "tier", "detail", "hint"} <= set(cap)
            assert isinstance(cap["ok"], bool)

        warnings = "\n".join(ctrl.providerWarnings)
        assert "future_provider_field" in warnings
        assert "unknown_top_level" in warnings
        assert ctrl.providerDiagnostics == ctrl.providerWarnings

        report = ctrl.diagnosticsReport
        assert "Capabilities:" in report
        assert "Active chain" in report
        assert "1. local-llm" in report
        assert "openai-compat · diag-model" in report
        assert "Provider migration/fallback warnings" in report
        assert "future_provider_field" in report
        assert "Translation cache:" in report
        assert "Translator plugins:" in report
        for secret in secrets_to_guard:
            assert secret not in report
        assert "sk-diag-secret-11111" not in ctrl.activeChainText
        assert "sk-diag-secret-11111" not in json.dumps(ctrl.activeChain)

        ctrl.refreshCacheStats()
        wait_until(lambda: ctrl.cacheStats.get("enabled") is True)
        assert "enabled=True" in ctrl.diagnosticsReport

        zip_path = isolated_env.tmp / "diagnostics-export.zip"
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            staticmethod(lambda *_a, **_k: (str(zip_path), "ZIP Archive (*.zip)")))
        ctrl.exportDiagnostics()
        wait_until(lambda: zip_path.is_file()
                   and any("Diagnostics exported" in t for t in toasts))
        with zipfile.ZipFile(str(zip_path), "r") as zf:
            names = set(zf.namelist())
            assert {"diagnostics.txt", "environment.json", "config.json",
                    "crescent.log"} <= names
            archive_text = "\n".join(
                zf.read(name).decode("utf-8", errors="replace")
                for name in names)
            diagnostics_text = zf.read("diagnostics.txt").decode("utf-8")
            config_summary = json.loads(
                zf.read("config.json").decode("utf-8"))
            environment = json.loads(
                zf.read("environment.json").decode("utf-8"))
            log_text = zf.read("crescent.log").decode("utf-8")
        for secret in secrets_to_guard:
            assert secret not in archive_text
        assert "Active chain" in diagnostics_text
        assert "RapidOCR" in diagnostics_text
        assert "Translation cache:" in diagnostics_text
        assert "normal log line" in log_text
        assert "crescent_version" in environment
        assert str(isolated_env.tmp) not in json.dumps(environment)
        provider_summary = next(
            p for p in config_summary["providers"]
            if p["name"] == "local-llm")
        assert provider_summary["type"] == "openai-compat"
        assert provider_summary["model"] == "diag-model"
        assert provider_summary["key_count"] == 1
        assert provider_summary["options"]["max_tokens"] == 256
        assert "api_key" not in provider_summary.get("options", {})
        assert "Authorization" not in provider_summary.get("options", {}).get(
            "headers", {})
        assert any("future_provider_field" in w
                   for w in config_summary.get("provider_diagnostics", []))
    finally:
        _shutdown(ctrl, qapp)


# ---------------------------------------------------------------------------
# 7. Single instance / IPC with real controller and real client
# ---------------------------------------------------------------------------

def test_e2e_ipc_real_controller_activate_stale_and_foreign_sockets(
        qapp, isolated_env):
    from crescent.ipc import IpcServer, send_command

    ctrl = _new_controller()
    activated: list[bool] = []
    toggled: list[bool] = []
    ctrl.activateRequested.connect(lambda: activated.append(True))
    ctrl.toggleWindowRequested.connect(lambda: toggled.append(True))
    sock_path = isolated_env.runtime / "ipc-e2e.sock"
    # Create a stale socket file to test recovery.
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(str(sock_path))
    stale.close()
    assert sock_path.exists()
    srv = IpcServer(ctrl, path=sock_path)
    try:
        assert srv.start() is True
        assert stat.S_IMODE(sock_path.stat().st_mode) == 0o600

        def send(cmd: str) -> tuple[bool, str]:
            outcome: list[tuple[bool, str]] = []

            def client():
                outcome.append(send_command(cmd, path=sock_path, timeout=2.0))

            thread = threading.Thread(target=client, daemon=True)
            thread.start()
            wait_until(lambda: bool(outcome), timeout=4.0)
            thread.join(timeout=1.0)
            return outcome[0]

        assert send("ping") == (True, "pong")
        assert send("activate") == (True, "activated")
        assert activated == [True]
        assert send("toggle-window") == (True, "toggled")
        assert toggled == [True]
        assert send("trigger") == (False, "no region set")
        assert send("ocr-once") == (False, "no region set")
        assert send("toggle-overlay") == (True, "hidden")
        ok, detail = send("not-a-command")
        assert ok is False and "unknown command" in detail
    finally:
        srv.close()
        _shutdown(ctrl, qapp)
    assert not sock_path.exists()

    foreign = isolated_env.runtime / "foreign.sock"
    target = isolated_env.tmp / "foreign-target"
    target.write_text("keep", encoding="utf-8")
    foreign.symlink_to(target)
    srv2 = IpcServer(object(), path=foreign)
    assert srv2.start() is False
    srv2.close()
    assert foreign.is_symlink()
    assert target.read_text(encoding="utf-8") == "keep"

    # Missing socket path is simply not delivered.
    assert send_command("activate", path=isolated_env.runtime / "none.sock") == (
        False, "")


def test_e2e_second_launch_hands_off_and_exits_cleanly(isolated_env):
    import crescent

    helper = isolated_env.tmp / "ipc_holder.py"
    helper.write_text(
        "import sys\n"
        "from PySide6.QtCore import QCoreApplication, QTimer\n"
        "from crescent.ipc import IpcServer\n"
        "class Controller:\n"
        "    def requestActivate(self):\n"
        "        print('ACTIVATED', flush=True)\n"
        "        QTimer.singleShot(0, app.quit)\n"
        "app = QCoreApplication([])\n"
        "srv = IpcServer(Controller())\n"
        "assert srv.start()\n"
        "app.aboutToQuit.connect(srv.close)\n"
        "print('READY', flush=True)\n"
        "app.exec()\n",
        encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="crescent-rt-", dir="/tmp") as rt:
        runtime = Path(rt)
        runtime.chmod(0o700)
        env = _subprocess_env(isolated_env, offscreen=True)
        env["XDG_RUNTIME_DIR"] = str(runtime)
        env.pop("QT_QUICK_BACKEND", None)
        env["QT_QPA_PLATFORM"] = "offscreen"
        holder = subprocess.Popen(
            [sys.executable, str(helper)], cwd=str(ROOT), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            ready, _, _ = select.select([holder.stdout], [], [], 10.0)
            assert ready, "IPC holder did not print READY within 10s"
            ready_line = holder.stdout.readline().strip()
            assert ready_line == "READY"
            second = subprocess.run(
                [sys.executable, "-m", "crescent"], cwd=str(ROOT), env=env,
                capture_output=True, text=True, timeout=15, check=False)
            assert second.returncode == 0, second.stderr
            out, err = holder.communicate(timeout=5)
            assert holder.returncode == 0, err
            assert "ACTIVATED" in out
            assert not (isolated_env.state / "crescent" / "logs" / "crescent.log").exists()
            assert not (isolated_env.config_dir / "config.json").exists()
        finally:
            if holder.poll() is None:
                holder.kill()
                try:
                    holder.communicate(timeout=3)
                except subprocess.TimeoutExpired:
                    holder.wait(timeout=3)
    assert crescent.__version__ == "0.2.0"


# ---------------------------------------------------------------------------
# 8. Subprocess CLI smoke: version/help-engines/ui-smoke/engine-stdio/ocr-once
# ---------------------------------------------------------------------------

def _subprocess_env(isolated_env, *, offscreen: bool = False) -> dict:
    env = dict(os.environ)
    for key in (
            "CRESCENT_RENDER_BACKEND", "QT_QUICK_BACKEND",
            "QT_QPA_PLATFORM", "LIBGL_ALWAYS_SOFTWARE",
            "CI", "GITHUB_ACTIONS", "GITLAB_CI", "BUILDKITE",
            "TF_BUILD", "JENKINS_URL", "CRESCENT_CI", "WAYLAND_DISPLAY"):
        env.pop(key, None)
    env.update({
        "HOME": str(isolated_env.home),
        "XDG_CONFIG_HOME": str(isolated_env.config),
        "XDG_CACHE_HOME": str(isolated_env.cache),
        "XDG_DATA_HOME": str(isolated_env.data),
        "XDG_STATE_HOME": str(isolated_env.state),
        "XDG_RUNTIME_DIR": str(isolated_env.runtime),
        "CRESCENT_DICT_DIR": str(isolated_env.dict_dir),
        "CRESCENT_YOMITAN_DIR": str(isolated_env.dict_dir / "yomitan"),
        "PYTHONPATH": str(ROOT / "src")
        + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""),
    })
    if offscreen:
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["QT_QUICK_BACKEND"] = "software"
        env["QML_DISABLE_DISK_CACHE"] = "1"
    return env


def _write_cli_config(isolated_env, *, providers=None, wire_secret="") -> Path:
    cfg_dir = isolated_env.config_dir
    cfg_dir.mkdir(parents=True, exist_ok=True)
    if providers is None:
        providers = [
            {"name": "local-llm", "type": "openai-compat", "enabled": True,
             "endpoint": "http://127.0.0.1:9/v1", "model": "cli-model",
             "keys": [wire_secret] if wire_secret else [],
             "options": {}},
        ]
    data = {
        "config_version": 2,
        "onboarding_done": True,
        "onboarding_completed": True,
        "onboarding_skipped": False,
        "onboarding_wizard_version": 1,
        "theme": "graphite",
        "src_lang": "English",
        "dst_lang": "Turkish",
        "auto_detect_lang": False,
        "ocr_rec_model": "bundled",
        "use_trans_cache": False,
        "translators": [p["name"] for p in providers if p.get("enabled", True)],
        "providers": providers,
    }
    path = cfg_dir / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_e2e_cli_version_help_ui_smoke_stdio_and_ocr_once(
        isolated_env, qapp):
    from crescent import __version__

    _write_cli_config(isolated_env, wire_secret="engine-wire-secret-key")
    env = _subprocess_env(isolated_env, offscreen=True)

    version = subprocess.run(
        [sys.executable, "-m", "crescent", "--version"], cwd=str(ROOT),
        env=env, capture_output=True, text=True, timeout=30, check=False)
    assert version.returncode == 0, version.stderr
    assert version.stdout.strip() == __version__

    engines = subprocess.run(
        [sys.executable, "-m", "crescent", "--help-engines"], cwd=str(ROOT),
        env=env, capture_output=True, text=True, timeout=60, check=False)
    assert engines.returncode == 0, engines.stderr
    assert "rapid available=" in engines.stdout
    assert "translators:" in engines.stdout
    assert "dictionary:" in engines.stdout
    assert "portal screencast:" in engines.stdout
    assert "Traceback" not in engines.stdout + engines.stderr

    smoke = subprocess.run(
        [sys.executable, "-m", "crescent", "--ui-smoke"], cwd=str(ROOT),
        env=env, capture_output=True, text=True, timeout=90, check=False)
    assert smoke.returncode == 0, (
        f"stdout:\n{smoke.stdout}\nstderr:\n{smoke.stderr}")
    assert "QML warning" not in smoke.stderr
    assert "QML:" not in smoke.stderr
    assert "Traceback" not in smoke.stderr

    requests = [
        {"v": 1, "type": "hello", "id": "h1", "pid": os.getpid()},
        {"v": 1, "type": "ping", "id": "p1"},
        {"v": 1, "type": "status", "id": "s1"},
        {"v": 1, "type": "status", "id": "px", "png": "AAAA"},
    ]
    stdio = subprocess.run(
        [sys.executable, "-m", "crescent", "--engine-stdio"], cwd=str(ROOT),
        env=env, input="\n".join(json.dumps(item) for item in requests) + "\n",
        capture_output=True, text=True, timeout=60, check=False)
    assert stdio.returncode == 0, stdio.stderr
    messages = [json.loads(line) for line in stdio.stdout.splitlines() if line.strip()]
    assert messages[0]["type"] == "ready"
    assert messages[0]["version"] == __version__
    by_type_id = {(m.get("type"), m.get("id")): m for m in messages}
    assert by_type_id[("pong", "h1")]["protocol"] == 1
    assert by_type_id[("pong", "p1")]["id"] == "p1"
    snapshot = by_type_id[("snapshot", "s1")]
    assert snapshot["version"] == __version__
    assert snapshot["providers"] == ["local-llm"]
    assert snapshot["provider_details"][0]["name"] == "local-llm"
    assert snapshot["provider_details"][0]["key_count"] == 1
    assert by_type_id[("error", "px")]["type"] == "error"
    assert "pixel" in by_type_id[("error", "px")]["message"]
    assert messages[-1]["type"] == "bye"
    assert "engine-wire-secret-key" not in stdio.stdout
    assert "png" not in json.dumps([m for m in messages if m.get("type") == "snapshot"])

    # --ocr-once --headless with a window-local profile reports the contract
    # error and exits cleanly without trying to capture on a nonexistent display.
    profile_dir = isolated_env.config_dir / "profiles"
    profile_dir.mkdir(parents=True, exist_ok=True)
    Profile(name="default", region=Region(0, 0, 120, 60),
            region_window_local=True).save()
    ocr_once = subprocess.run(
        [sys.executable, "-m", "crescent", "--ocr-once", "--headless"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=30,
        check=False)
    assert ocr_once.returncode == 1
    assert "window-local region" in ocr_once.stderr


# ---------------------------------------------------------------------------
# 9. Rendering / platform selection end-to-end
# ---------------------------------------------------------------------------

def test_e2e_render_backend_virtual_x11_and_stale_wayland_selection(
        tmp_path, monkeypatch):
    import crescent.ui.app as app_mod

    runtime = tmp_path / "run"
    runtime.mkdir()
    probe_displays: list[str] = []

    def virtual_flags(display: str):
        probe_displays.append(display)
        return (True, False, False)  # GLX present, no DRI2/DRI3

    monkeypatch.setattr(app_mod, "_x11_extension_flags", virtual_flags)

    # Virtual X11 with stale/leaked WAYLAND_DISPLAY -> software + xcb.
    stale_env = {
        "DISPLAY": ":99", "XDG_RUNTIME_DIR": str(runtime),
        "WAYLAND_DISPLAY": "wayland-99",
        "QT_QPA_PLATFORM": "wayland;xcb",
    }
    assert app_mod.select_quick_backend(stale_env) == "software"
    assert probe_displays, "virtual X11 heuristic was not consulted"
    assert app_mod.apply_render_environment(stale_env) == "software"
    assert stale_env["QT_QUICK_BACKEND"] == "software"
    assert stale_env["QT_QPA_PLATFORM"] == "xcb"

    # Explicit xcb + virtual X11 also falls back to software.
    xcb_env = {
        "DISPLAY": ":99", "XDG_RUNTIME_DIR": str(runtime),
        "QT_QPA_PLATFORM": "xcb",
    }
    assert app_mod.select_quick_backend(xcb_env) == "software"

    # A stale socket inode is not a
    # live Wayland display and must still take the virtual-X11 fallback.
    stale_sock = runtime / "wayland-stale"
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(str(stale_sock))
    stale.close()
    assert stale_sock.exists()
    stale_inode_env = {
        "DISPLAY": ":99", "XDG_RUNTIME_DIR": str(runtime),
        "WAYLAND_DISPLAY": "wayland-stale",
        "QT_QPA_PLATFORM": "wayland;xcb",
    }
    assert app_mod._wayland_socket_ready(stale_inode_env) is False
    assert app_mod.select_quick_backend(stale_inode_env) == "software"
    assert app_mod.apply_render_environment(stale_inode_env) == "software"
    assert stale_inode_env["QT_QPA_PLATFORM"] == "xcb"
    assert stale_inode_env["QT_QUICK_BACKEND"] == "software"

    # Explicit GPU override still wins over the virtual X11 heuristic.
    forced = {
        "DISPLAY": ":99", "XDG_RUNTIME_DIR": str(runtime),
        "QT_QPA_PLATFORM": "xcb", app_mod.RENDER_BACKEND_ENV: "gpu",
    }
    assert app_mod.select_quick_backend(forced) is None
    assert app_mod.apply_render_environment(forced) is None
    assert "QT_QUICK_BACKEND" not in forced

    # A genuinely listening Wayland socket keeps the normal GPU/RHI default
    # when Wayland is first in the ordered platform list.
    wayland_sock = runtime / "wayland-0"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(wayland_sock))
    listener.listen(64)
    try:
        assert app_mod._wayland_socket_ready({
            "WAYLAND_DISPLAY": "wayland-0",
            "XDG_RUNTIME_DIR": str(runtime)}) is True
        wayland_env = {
            "DISPLAY": ":0", "XDG_RUNTIME_DIR": str(runtime),
            "WAYLAND_DISPLAY": "wayland-0",
            "QT_QPA_PLATFORM": "wayland;xcb",
        }
        probes_before = len(probe_displays)
        assert app_mod.select_quick_backend(wayland_env) is None
        assert app_mod.apply_render_environment(wayland_env) is None
        assert len(probe_displays) == probes_before
        assert wayland_env["QT_QPA_PLATFORM"] == "wayland;xcb"
        assert "QT_QUICK_BACKEND" not in wayland_env

        # Ordered fallback list "xcb;wayland" selects xcb first even though a
        # live Wayland socket also exists; the X11 probe must run.
        xcb_first_env = {
            "DISPLAY": ":99", "XDG_RUNTIME_DIR": str(runtime),
            "WAYLAND_DISPLAY": "wayland-0",
            "QT_QPA_PLATFORM": "xcb;wayland",
        }
        probes_before = len(probe_displays)
        assert app_mod.select_quick_backend(xcb_first_env) == "software"
        assert len(probe_displays) > probes_before
        assert app_mod.apply_render_environment(xcb_first_env) == "software"
        assert xcb_first_env["QT_QPA_PLATFORM"] == "xcb;wayland"
        assert xcb_first_env["QT_QUICK_BACKEND"] == "software"
    finally:
        listener.close()

    # Explicit wayland-only platform is never rewritten to xcb.
    explicit = {
        "DISPLAY": ":99", "XDG_RUNTIME_DIR": str(runtime),
        "WAYLAND_DISPLAY": "wayland-missing",
        "QT_QPA_PLATFORM": "wayland",
    }
    app_mod.apply_render_environment(explicit)
    assert explicit["QT_QPA_PLATFORM"] == "wayland"
    assert "QT_QUICK_BACKEND" not in explicit


def test_e2e_render_backend_real_hardware_keeps_gpu_rhi(
        tmp_path, monkeypatch):
    import crescent.ui.app as app_mod

    runtime = tmp_path / "run"
    runtime.mkdir()

    # Pure decision table: only GLX without DRI2/DRI3 is
    # virtual/software-only; any DRI-backed display keeps hardware RHI.
    assert app_mod._x11_extensions_are_software_only(
        (True, True, False)) is False
    assert app_mod._x11_extensions_are_software_only(
        (True, False, True)) is False
    assert app_mod._x11_extensions_are_software_only(
        (True, True, True)) is False
    assert app_mod._x11_extensions_are_software_only(
        (True, False, False)) is True
    assert app_mod._x11_extensions_are_software_only(
        (False, False, False)) is True
    assert app_mod._x11_extensions_are_software_only(None) is False

    probes: list[str] = []

    def dri2_flags(display: str):
        probes.append(display)
        return (True, True, False)

    monkeypatch.setattr(app_mod, "_x11_extension_flags", dri2_flags)
    x11_env = {"DISPLAY": ":0", "XDG_RUNTIME_DIR": str(runtime)}
    assert app_mod._x11_display_is_software_only(x11_env) is False
    assert app_mod.select_quick_backend(x11_env) is None
    assert app_mod.apply_render_environment(x11_env) is None
    assert "QT_QUICK_BACKEND" not in x11_env
    assert probes and all(display == ":0" for display in probes)

    probes.clear()

    def dri3_flags(display: str):
        probes.append(display)
        return (True, False, True)

    monkeypatch.setattr(app_mod, "_x11_extension_flags", dri3_flags)
    xcb_env = {
        "DISPLAY": ":0", "XDG_RUNTIME_DIR": str(runtime),
        "QT_QPA_PLATFORM": "xcb",
    }
    assert app_mod.select_quick_backend(xcb_env) is None
    assert app_mod.apply_render_environment(xcb_env) is None
    assert "QT_QUICK_BACKEND" not in xcb_env
    assert probes and all(display == ":0" for display in probes)

    # Live Wayland never probes X11 and preserves hardware RHI.
    wayland_sock = runtime / "wayland-live"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(wayland_sock))
    listener.listen(64)
    try:
        monkeypatch.setattr(
            app_mod, "_x11_extension_flags",
            lambda _display: pytest.fail(
                "X11 probe must not run when Wayland is selected"))
        wayland_env = {
            "DISPLAY": ":0", "XDG_RUNTIME_DIR": str(runtime),
            "WAYLAND_DISPLAY": "wayland-live",
            "QT_QPA_PLATFORM": "wayland;xcb",
        }
        assert app_mod.select_quick_backend(wayland_env) is None
        assert app_mod.apply_render_environment(wayland_env) is None
        assert wayland_env["QT_QPA_PLATFORM"] == "wayland;xcb"
        assert "QT_QUICK_BACKEND" not in wayland_env
    finally:
        listener.close()


@pytest.mark.skipif(shutil.which("Xvfb") is None,
                    reason="Xvfb not available in this environment")
def test_e2e_xvfb_virtual_x11_detected_and_gui_launches_without_env_overrides(
        isolated_env, qapp):
    import crescent.ui.app as app_mod
    from crescent.ipc import send_command

    display_file = isolated_env.tmp / "xvfb-display"
    fd = os.open(str(display_file), os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
    xvfb = subprocess.Popen(
        ["Xvfb", "-displayfd", str(fd), "-screen", "0", "1280x800x24"],
        pass_fds=(fd,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(fd)
    try:
        display_num = None
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if xvfb.poll() is not None:
                pytest.skip(f"Xvfb failed to start rc={xvfb.returncode}")
            try:
                raw_display = display_file.read_text(encoding="utf-8").strip()
            except OSError:
                raw_display = ""
            if raw_display.isdigit():
                display_num = int(raw_display)
                break
            time.sleep(0.05)
        assert display_num is not None, "Xvfb did not report a display number"
        probe_env = {
            "DISPLAY": f":{display_num}",
            "XDG_RUNTIME_DIR": str(isolated_env.runtime),
        }
        assert app_mod._x11_display_is_software_only(probe_env) is True

        with tempfile.TemporaryDirectory(
                prefix="crescent-rt-", dir="/tmp") as rt:
            runtime = Path(rt)
            runtime.chmod(0o700)
            marker = isolated_env.tmp / "render-selected.json"
            recorder = isolated_env.tmp / "gui_probe.py"
            recorder.write_text(
                "import json, os\n"
                "import crescent.ui.app as app_mod\n"
                "from crescent.__main__ import main\n"
                "_orig = app_mod.apply_render_environment\n"
                "def _wrapped(env=None, **kwargs):\n"
                "    selected = _orig(env, **kwargs)\n"
                f"    with open({str(marker)!r}, 'w', encoding='utf-8') as fh:\n"
                "        json.dump({'selected': selected, "
                "'qt_quick_backend': os.environ.get('QT_QUICK_BACKEND'), "
                "'qpa': os.environ.get('QT_QPA_PLATFORM')}, fh)\n"
                "    return selected\n"
                "app_mod.apply_render_environment = _wrapped\n"
                "raise SystemExit(main([]))\n",
                encoding="utf-8")
            env = _subprocess_env(isolated_env, offscreen=False)
            env["XDG_RUNTIME_DIR"] = str(runtime)
            env["DISPLAY"] = f":{display_num}"
            env["QT_QPA_PLATFORM"] = "wayland;xcb"
            for key in (
                    "WAYLAND_DISPLAY", "CRESCENT_RENDER_BACKEND",
                    "QT_QUICK_BACKEND", "LIBGL_ALWAYS_SOFTWARE",
                    "CI", "GITHUB_ACTIONS", "GITLAB_CI", "BUILDKITE",
                    "TF_BUILD", "JENKINS_URL", "CRESCENT_CI"):
                assert key not in env, key
            _write_cli_config(isolated_env)
            proc = subprocess.Popen(
                [sys.executable, str(recorder)], cwd=str(ROOT), env=env,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 15.0
                failure: tuple[int, str] | None = None
                while time.monotonic() < deadline and not marker.is_file():
                    if proc.poll() is not None:
                        _remaining_out, remaining_err = proc.communicate(
                            timeout=2)
                        failure = (proc.returncode, remaining_err)
                        break
                    time.sleep(0.05)
                if failure is not None:
                    pytest.fail(
                        f"GUI exited before render setup rc={failure[0]}: "
                        f"{failure[1]}")
                assert marker.is_file(), "GUI did not reach render setup"
                selected = json.loads(marker.read_text(encoding="utf-8"))
                assert selected["selected"] == "software", selected
                assert selected["qt_quick_backend"] == "software", selected
                assert selected["qpa"] == "xcb", selected

                sock_path = runtime / f"crescent-{os.getuid()}.sock"
                deadline = time.monotonic() + 15.0
                ready = False
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        _remaining_out, remaining_err = proc.communicate(
                            timeout=2)
                        pytest.fail(
                            "GUI exited before IPC ready "
                            f"rc={proc.returncode}: {remaining_err}")
                    if sock_path.exists():
                        ok, detail = send_command(
                            "ping", path=sock_path, timeout=0.4)
                        if ok and detail == "pong":
                            ready = True
                            break
                    time.sleep(0.05)
                assert ready, "GUI did not become IPC-ready"

                assert proc.poll() is None
                proc.terminate()
                out, err = proc.communicate(timeout=8)
                assert proc.returncode == 0, (proc.returncode, out, err)
                assert "Could not initialize GLX" not in err
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.communicate(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        try:
                            proc.communicate(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.wait(timeout=3)
    finally:
        xvfb.terminate()
        try:
            xvfb.wait(timeout=3)
        except subprocess.TimeoutExpired:
            xvfb.kill()
            xvfb.wait(timeout=3)
