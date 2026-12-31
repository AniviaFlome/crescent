"""Tests for llama.cpp / llama-swap translation backend and local AI presets."""
from __future__ import annotations

import io
import json
import os
import stat
import urllib.error
import urllib.request as U

import pytest

from crescent import config
from crescent.config import AppConfig, Profile, ProviderConfig
from crescent.pipeline import TranslationPipeline
from crescent.translate.base import TranslateError
from crescent.translate.chain import TranslatorChain
from crescent.translate.llamacpp import (
    LlamaCppTranslator,
    LlamaServerConfig,
    LlamaServerManager,
    find_llama_server,
    normalize_v1_endpoint,
    strip_think_tags,
)
from crescent.translate.openai_compat import (
    PRESETS,
    OpenAICompatTranslator,
    list_openai_models,
)


class _Resp:
    def __init__(self, payload: dict, status: int = 200):
        self._data = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeProc:
    def __init__(self, pid: int = 1234, exit_code=None, stderr_text: str = ""):
        self.pid = pid
        self._exit_code = exit_code
        self.stderr = io.StringIO(stderr_text)
        self.terminated = False
        self.killed = False

    def poll(self):
        return self._exit_code

    def terminate(self):
        self.terminated = True
        self._exit_code = 0

    def kill(self):
        self.killed = True
        self._exit_code = -9

    def wait(self, timeout=None):
        if self._exit_code is None:
            self._exit_code = 0
        return self._exit_code


def test_find_llama_server_explicit_and_path(tmp_path, monkeypatch):
    fake_bin = tmp_path / "llama-server"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)

    assert find_llama_server(str(fake_bin)) == str(fake_bin)
    assert find_llama_server(str(tmp_path / "missing-bin")) == ""

    monkeypatch.setattr("shutil.which", lambda name: str(fake_bin) if name == "llama-server" else None)
    assert find_llama_server() == str(fake_bin)

    monkeypatch.setattr("shutil.which", lambda _name: None)
    assert find_llama_server() == ""


def test_strip_think_tags():
    assert strip_think_tags("<think>reasoning\nmore</think>Hello!") == "Hello!"
    assert strip_think_tags("<THINK>hmm</THINK>\n  Answer ") == "Answer"
    assert strip_think_tags("Plain line") == "Plain line"
    assert strip_think_tags("<think>only thought</think>") == "<think>only thought</think>"


def test_normalize_v1_endpoint():
    assert normalize_v1_endpoint("http://127.0.0.1:8080") == (
        "http://127.0.0.1:8080", "http://127.0.0.1:8080/v1")
    assert normalize_v1_endpoint("http://127.0.0.1:8080/v1/") == (
        "http://127.0.0.1:8080", "http://127.0.0.1:8080/v1")


def test_manager_spawns_reuses_restarts_and_stops(tmp_path, monkeypatch):
    fake_bin = tmp_path / "llama-server"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(os.stat(fake_bin).st_mode | stat.S_IXUSR)
    model_a = tmp_path / "a.gguf"
    model_b = tmp_path / "b.gguf"
    model_a.write_bytes(b"gguf")
    model_b.write_bytes(b"gguf")

    spawned: list[tuple[list[str], _FakeProc]] = []

    def fake_popen(argv, **kwargs):
        proc = _FakeProc(pid=1000 + len(spawned))
        spawned.append((argv, proc))
        return proc

    monkeypatch.setattr("crescent.translate.llamacpp.subprocess.Popen", fake_popen)
    monkeypatch.setattr("crescent.translate.llamacpp._pick_free_port", lambda: 18080)
    monkeypatch.setattr("crescent.translate.llamacpp._probe_health", lambda _url: True)

    mgr = LlamaServerManager(health_poll_interval=0.01)
    cfg_a = LlamaServerConfig(
        binary=str(fake_bin), model_path=str(model_a), ctx_size=8192, gpu_layers=32, threads=4)
    ep1 = mgr.ensure_running(cfg_a, startup_timeout=5.0)
    assert ep1 == "http://127.0.0.1:18080"
    assert len(spawned) == 1
    argv = spawned[0][0]
    assert argv[0] == str(fake_bin)
    assert "-m" in argv and str(model_a) in argv
    assert "-c" in argv and "8192" in argv
    assert "-ngl" in argv and "32" in argv
    assert "-t" in argv and "4" in argv
    assert "--no-webui" in argv

    # Same config reuses running process.
    ep2 = mgr.ensure_running(cfg_a, startup_timeout=5.0)
    assert ep2 == ep1
    assert len(spawned) == 1

    # Different model restarts process.
    cfg_b = LlamaServerConfig(
        binary=str(fake_bin), model_path=str(model_b), ctx_size=8192, gpu_layers=32, threads=4)
    mgr.ensure_running(cfg_b, startup_timeout=5.0)
    assert len(spawned) == 2
    assert spawned[0][1].terminated is True

    st = mgr.status()
    assert st["running"] is True
    assert st["pid"] == 1001
    mgr.stop()
    assert spawned[1][1].terminated is True
    assert mgr.status()["running"] is False


def test_manager_early_exit_includes_stderr(tmp_path, monkeypatch):
    fake_bin = tmp_path / "llama-server"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(os.stat(fake_bin).st_mode | stat.S_IXUSR)
    model = tmp_path / "bad.gguf"
    model.write_bytes(b"bad")

    monkeypatch.setattr(
        "crescent.translate.llamacpp.subprocess.Popen",
        lambda argv, **kw: _FakeProc(exit_code=1, stderr_text="failed to load model\nout of vram\n"),
    )
    mgr = LlamaServerManager(health_poll_interval=0.01)
    with pytest.raises(TranslateError, match="out of vram"):
        mgr.ensure_running(LlamaServerConfig(binary=str(fake_bin), model_path=str(model)))


def test_manager_missing_binary_and_model(tmp_path, monkeypatch):
    monkeypatch.setattr("crescent.translate.llamacpp.find_llama_server", lambda _b="": "")
    mgr = LlamaServerManager()
    with pytest.raises(TranslateError, match="llama-server binary not found"):
        mgr.ensure_running(LlamaServerConfig(model_path=str(tmp_path / "x.gguf")))

    fake_bin = tmp_path / "llama-server"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(os.stat(fake_bin).st_mode | stat.S_IXUSR)
    monkeypatch.setattr("crescent.translate.llamacpp.find_llama_server", lambda _b="": str(fake_bin))
    with pytest.raises(TranslateError, match="no GGUF model selected"):
        mgr.ensure_running(LlamaServerConfig(model_path=""))
    with pytest.raises(TranslateError, match="GGUF model file not found"):
        mgr.ensure_running(LlamaServerConfig(model_path=str(tmp_path / "nope.gguf")))


def test_translator_external_llama_swap_explicit_model_and_think_strip(monkeypatch):
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _Resp({
            "choices": [{
                "message": {"content": "<think>translating...</think>English: Hold it!"},
            }],
        })

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    t = LlamaCppTranslator(
        managed=False,
        endpoint="http://127.0.0.1:8080",
        model="qwen3-14b-q4",
        game_context="Courtroom VN",
        glossary=[{"src": "異議", "dst": "Objection"}],
    )
    res = t.translate("待った！", "Japanese", "English", context=["Previous line"])
    assert res.text == "Hold it!"
    assert res.provider == "llamacpp:qwen3-14b-q4"
    assert captured["url"] == "http://127.0.0.1:8080/v1/chat/completions"
    assert captured["body"]["model"] == "qwen3-14b-q4"
    user_msg = captured["body"]["messages"][1]["content"]
    assert "Courtroom VN" in user_msg
    assert "異議 -> Objection" in user_msg
    assert "Previous line" in user_msg


def test_translator_external_discovers_model_when_empty(monkeypatch):
    seen_urls: list[str] = []

    def fake_urlopen(req, timeout=None):
        seen_urls.append(req.full_url)
        if req.full_url.endswith("/v1/models"):
            return _Resp({"data": [{"id": "zeta-model"}, {"id": "alpha-model"}]})
        body = json.loads(req.data.decode("utf-8"))
        assert body["model"] == "alpha-model"
        return _Resp({"choices": [{"message": {"content": "Hello"}}]})

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    t = LlamaCppTranslator(managed=False, endpoint="http://127.0.0.1:8080", model="")
    res = t.translate("こんにちは", "Japanese", "English")
    assert res.text == "Hello"
    assert res.provider == "llamacpp:alpha-model"
    assert seen_urls == [
        "http://127.0.0.1:8080/v1/models",
        "http://127.0.0.1:8080/v1/chat/completions",
    ]


def test_translator_managed_and_translategemma(monkeypatch):
    class _FakeMgr:
        def ensure_running(self, cfg, startup_timeout=120.0):
            return "http://127.0.0.1:19999"

    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _Resp({"choices": [{"message": {"content": "Objection!"}}]})

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    t = LlamaCppTranslator(
        managed=True,
        model_path="/models/translategemma-4b-it.gguf",
        manager=_FakeMgr(),
    )
    res = t.translate("異議あり！", "Japanese", "English")
    assert res.text == "Objection!"
    assert captured["url"] == "http://127.0.0.1:19999/v1/chat/completions"
    assert len(captured["body"]["messages"]) == 1
    assert "Japanese (ja) to English (en)" in captured["body"]["messages"][0]["content"]


def test_translator_http_404_surfaces_model_detail(monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 404, "Not Found", {}, io.BytesIO(b'{"error":"unknown model foo"}'))

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    t = LlamaCppTranslator(managed=False, endpoint="http://127.0.0.1:8080", model="foo")
    with pytest.raises(TranslateError, match="unknown model foo"):
        t.translate("hello", "English", "Japanese")


def test_local_presets_and_list_openai_models(monkeypatch):
    for key in ("llamacpp", "llama-swap", "lm-studio", "koboldcpp", "vllm", "tabbyapi"):
        assert key in PRESETS

    def fake_urlopen(req, timeout=None):
        assert req.full_url == "http://127.0.0.1:8080/v1/models"
        return _Resp({"data": [{"id": "b"}, {"id": "a"}, {"id": "a"}]})

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    assert list_openai_models("http://127.0.0.1:8080/v1") == ["a", "b"]


def test_openai_compat_strips_think_tags(monkeypatch):
    monkeypatch.setattr(
        U, "urlopen",
        lambda req, timeout=None: _Resp({"choices": [{"message": {"content": "<think>x</think>OK"}}]}),
    )
    t = OpenAICompatTranslator(endpoint="http://127.0.0.1:8080/v1", model="local")
    assert t.translate("a", "Japanese", "English").text == "OK"


def test_config_roundtrip_and_chain_and_pipeline_key(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path / "profiles")

    cfg = AppConfig(
        providers=[ProviderConfig(
            name="llamacpp",
            type="llamacpp",
            enabled=True,
            endpoint="http://127.0.0.1:8080",
            model="qwen3-8b",
            options={
                "managed": False,
                "binary": "/usr/bin/llama-server",
                "model_path": "/models/qwen3-8b.gguf",
                "gpu_layers": 24,
                "ctx_size": 8192,
                "threads": 6,
            },
        )],
    )
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.llamacpp_managed is False
    assert loaded.llamacpp_binary == "/usr/bin/llama-server"
    assert loaded.llamacpp_model_path == "/models/qwen3-8b.gguf"
    assert loaded.llamacpp_model == "qwen3-8b"
    assert loaded.llamacpp_gpu_layers == 24
    assert loaded.llamacpp_ctx_size == 8192
    assert loaded.llamacpp_threads == 6

    chain = TranslatorChain.from_names(
        ["llamacpp"],
        llamacpp_managed=False,
        llamacpp_host="http://127.0.0.1:8080",
        llamacpp_model="qwen3-8b",
        use_cache=False,
    )
    assert isinstance(chain.translators[0], LlamaCppTranslator)
    assert chain.translators[0].managed is False
    assert chain.translators[0].model == "qwen3-8b"

    # Cache key scopes by model_path so switching GGUF files never collides.
    t1 = LlamaCppTranslator(managed=True, model_path="/m/a.gguf")
    t2 = LlamaCppTranslator(managed=True, model_path="/m/b.gguf")
    assert TranslatorChain._cache_provider(t1) != TranslatorChain._cache_provider(t2)

    prof = Profile(name="default")
    k1 = TranslationPipeline.chain_config_key(loaded, prof)
    loaded.llamacpp_gpu_layers = 0
    k2 = TranslationPipeline.chain_config_key(loaded, prof)
    assert k1 != k2
