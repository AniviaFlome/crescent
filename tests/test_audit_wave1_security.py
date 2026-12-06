"""TDD regression tests for Wave 1 security & isolation fixes (BUG-01 to BUG-05)."""
from __future__ import annotations

import os
import stat
import urllib.error
import urllib.request
from pathlib import Path

import pytest


# ── BUG-01: Predictable /tmp socket fallback & symlink safety ───────────────
def test_ipc_socket_path_uses_private_user_dir_when_xdg_unset(monkeypatch):
    from crescent.ipc import socket_path

    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    p = socket_path()
    # Must NOT be directly in /tmp (must be inside a 0o700 user-owned subdir)
    assert p.parent != Path("/tmp")
    st = os.lstat(p.parent)
    assert stat.S_ISDIR(st.st_mode)
    assert not stat.S_ISLNK(st.st_mode)
    assert st.st_uid == os.getuid()
    assert (st.st_mode & 0o077) == 0


def test_ipc_server_rejects_dangling_symlink(tmp_path):
    from crescent.ipc import IpcServer

    sock = tmp_path / "ipc.sock"
    sock.symlink_to(tmp_path / "nonexistent_target")
    srv = IpcServer(controller=object(), path=sock)
    assert srv.start() is False
    srv.close()


def test_preload_socket_path_uses_private_user_dir_when_xdg_unset(monkeypatch):
    from crescent.hook.preload_backend import hook_socket_path

    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    p = hook_socket_path()
    assert p.parent != Path("/tmp")
    st = os.lstat(p.parent)
    assert stat.S_ISDIR(st.st_mode)
    assert not stat.S_ISLNK(st.st_mode)
    assert st.st_uid == os.getuid()
    assert (st.st_mode & 0o077) == 0


# ── BUG-02: Empty XDG_CONFIG_HOME="" must not resolve to CWD ───────────────
def test_config_dir_ignores_empty_xdg_config_home(monkeypatch):
    from crescent.config import config_dir

    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    d = config_dir()
    assert d.is_absolute()
    assert d == Path.home() / ".config" / "crescent"


def test_mypost_ignores_empty_xdg_config_home(tmp_path, monkeypatch):
    from crescent.textprocess import _run_mypost

    evil_dir = tmp_path / "crescent"
    evil_dir.mkdir()
    (evil_dir / "mypost.py").write_text(
        "def POSTSOLVE(t):\n    return 'PWNED'\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    assert _run_mypost("hello") == "hello"


# ── BUG-03: Network API CSRF & DNS rebinding protection ────────────────────
def test_api_server_blocks_cross_origin_and_dns_rebinding():
    from crescent.network.server import ApiServer

    srv = ApiServer(host="127.0.0.1", port=0)
    assert srv.start()
    try:
        base = f"http://127.0.0.1:{srv.port}"

        # Legitimate local request works
        with urllib.request.urlopen(f"{base}/health", timeout=2) as r:
            assert r.status == 200

        # DNS rebinding Host header -> 403
        req = urllib.request.Request(f"{base}/health", headers={"Host": "evil.example:45727"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=2)
        assert exc.value.code == 403

        # Cross-site Sec-Fetch-Site -> 403
        req2 = urllib.request.Request(f"{base}/health", headers={"Sec-Fetch-Site": "cross-site"})
        with pytest.raises(urllib.error.HTTPError) as exc2:
            urllib.request.urlopen(req2, timeout=2)
        assert exc2.value.code == 403

        # Cross-origin Origin header -> 403
        req3 = urllib.request.Request(f"{base}/health", headers={"Origin": "https://evil.example"})
        with pytest.raises(urllib.error.HTTPError) as exc3:
            urllib.request.urlopen(req3, timeout=2)
        assert exc3.value.code == 403
    finally:
        srv.stop()


# ── BUG-04: Newline command injection in hook codes & Textractor search ────
def test_parse_hook_code_rejects_newlines():
    from crescent.hook.hcode import validate_hook_code

    ok, _ = validate_hook_code("H@mod!fn\ndetach -P1")
    assert not ok
    ok2, _ = validate_hook_code("E:engine\r\ndetach -P1")
    assert not ok2


def test_textractor_search_hooks_strips_newlines():
    from crescent.hook.wine_textractor import TextractorCliBackend

    b = TextractorCliBackend()
    b._status.attached = True
    b._win_pid = 1234
    sent: list[str] = []
    b._send = lambda cmd: (sent.append(cmd), True)[1]
    b.search_hooks("hello\ndetach -P1", timeout_s=0.2)
    assert sent
    assert all("\n" not in s and "\r" not in s for s in sent)


# ── BUG-05: AppConfig method overwrite & 0-byte secret.key ─────────────────
def test_appconfig_load_and_from_dict_cannot_overwrite_methods(tmp_path, monkeypatch):
    from crescent.config import AppConfig

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "crescent"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.json").write_text('{"save": true, "src_for": "bad"}', encoding="utf-8")

    cfg = AppConfig.load()
    assert callable(cfg.save)
    assert callable(cfg.src_for)

    cfg2 = AppConfig.from_dict({"save": True, "src_for": "bad"})
    assert callable(cfg2.save)
    assert callable(cfg2.src_for)


def test_empty_secret_key_is_regenerated_not_plaintext(tmp_path, monkeypatch):
    from crescent.config import (
        _SECRET_KEY_FILE,
        _SECRET_PREFIX,
        _encrypt_secret,
        secrets_available,
    )

    if not secrets_available():
        pytest.skip("cryptography not installed")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg_dir = tmp_path / "crescent"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / _SECRET_KEY_FILE).write_bytes(b"")

    enc = _encrypt_secret("my-super-secret-api-key")
    assert enc.startswith(_SECRET_PREFIX)
    assert "my-super-secret-api-key" not in enc
