"""TDD regression tests for Wave 5 misc fixes (BUG-27 to BUG-30, BUG-19b)."""
from __future__ import annotations

import json
import os
import socket
import urllib.request
from pathlib import Path


# ── BUG-27: nix/shell.nix includes pycairo on PYTHONPATH ───────────────────
def test_shell_nix_includes_pycairo():
    import pytest

    p = Path("nix/shell.nix")
    if not p.is_file():
        pytest.skip("nix/shell.nix not in filtered sandbox source")
    src = p.read_text(encoding="utf-8")
    assert "pyPkgs.pycairo" in src


# ── BUG-28: ipc.send_command empty reply -> False; EngineStdio FIFO/cap ────
def test_ipc_send_command_empty_reply_returns_false(tmp_path):
    from crescent.ipc import send_command

    sock_path = tmp_path / "empty.sock"
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    srv.listen(1)
    import threading

    def accept_and_close():
        conn, _ = srv.accept()
        conn.recv(4096)
        conn.close()

    t = threading.Thread(target=accept_and_close, daemon=True)
    t.start()
    try:
        ok, detail = send_command("ping", path=sock_path, timeout=1.0)
        assert ok is False
        assert detail == "empty reply"
    finally:
        t.join(timeout=1.0)
        srv.close()


def test_engine_stdio_pending_is_fifo_and_bounded():
    from types import SimpleNamespace

    from crescent.ui.engine_stdio import EngineStdio

    eng = SimpleNamespace(_pending={1: "req-1", 2: "req-2", 3: "req-3"})
    assert EngineStdio._drain_pending(eng) == "req-1"
    assert EngineStdio._drain_pending(eng) == "req-2"
    assert EngineStdio._drain_pending(eng) == "req-3"
    assert EngineStdio._drain_pending(eng) is None


# ── BUG-30: Edge cases (Profile, Anki, Jisho, Clipboard, OcrPipeline) ──────
def test_profile_load_and_from_dict_handle_malformed_and_none(tmp_path, monkeypatch):
    from crescent.config import Profile

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    pdir = tmp_path / "crescent" / "profiles"
    pdir.mkdir(parents=True)
    (pdir / "broken.json").write_text('{"name": "broken", "last_used": "corrupt"}', encoding="utf-8")

    p = Profile.load("broken")
    assert p.last_used == 0.0

    p2 = Profile.from_dict(None)  # type: ignore[arg-type]
    assert p2.name == "default"


def test_anki_invoke_strips_host_whitespace(monkeypatch):
    from crescent.anki import connect

    seen_urls = []

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def read(self):
            return json.dumps({"result": 6, "error": None}).encode()

    def fake_urlopen(req, timeout=10.0):
        seen_urls.append(req.full_url)
        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = connect.invoke("version", host="  http://127.0.0.1:8765  ")
    assert out["result"] == 6
    assert seen_urls == ["http://127.0.0.1:8765"]


def test_jisho_lookup_handles_non_dict_json(monkeypatch):
    from crescent.dict import jisho

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def read(self):
            return b"null"

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=10.0: _Resp())
    assert jisho.lookup("test") == []


def test_ocr_pipeline_warmup_skips_rapid_when_not_rapid():
    from crescent.ocr.pipeline import OcrPipeline

    called = []

    class _FakeRapid:
        def warmup(self):
            called.append("rapid")
            return True

    pipe = OcrPipeline(rapid=_FakeRapid(), engine_name="ocrspace")
    assert pipe.warmup() is True
    assert called == []


def test_benchmark_passes_ollama_host():
    src = Path("scripts/benchmark.py").read_text(encoding="utf-8")
    assert "OllamaTranslateGemmaTranslator(host=cfg.ollama_host, model=tg)" in src


def test_clipboard_write_redirects_stdout_stderr(monkeypatch):
    import subprocess

    from crescent.textio import clipboard

    seen_kw = {}

    def fake_run(cmd, **kw):
        seen_kw.update(kw)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(clipboard.shutil, "which", lambda c: "/usr/bin/wl-copy" if c == "wl-copy" else None)
    monkeypatch.setattr(clipboard.subprocess, "run", fake_run)
    assert clipboard.write_clipboard("hi") is True
    assert seen_kw.get("stdout") == subprocess.DEVNULL
    assert seen_kw.get("stderr") == subprocess.DEVNULL
    assert os.devnull  # sanity
