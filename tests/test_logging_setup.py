"""Tests for rotating logs, exception hooks, and redacted diagnostics ZIPs."""
from __future__ import annotations

import json
import logging
import sys
import threading
import zipfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from crescent.config import AppConfig
from crescent.logging_setup import (
    _redact_text,
    _safe_config_summary,
    export_diagnostics,
    install_exception_hooks,
    setup_logging,
)


@pytest.fixture(autouse=True)
def _close_crescent_handlers():
    yield
    lg = logging.getLogger("crescent")
    for handler in list(lg.handlers):
        if isinstance(handler, RotatingFileHandler):
            lg.removeHandler(handler)
            handler.close()


def _flush(logger_name: str = "crescent") -> None:
    for handler in logging.getLogger(logger_name).handlers:
        try:
            handler.flush()
        except Exception:
            pass


def _zip_text(zip_path: Path, entry: str) -> str:
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        return zf.read(entry).decode("utf-8", errors="replace")


def test_setup_logging_creates_writable_file(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    log_file = setup_logging(max_bytes=4096, backup_count=2)
    try:
        assert log_file.is_file()
        assert log_file == tmp_path / "state" / "crescent" / "logs" / "crescent.log"
        logging.getLogger("crescent").info("hello-log-marker")
        _flush()
        assert "hello-log-marker" in log_file.read_text(encoding="utf-8")
    finally:
        pass
    # Calling setup twice should not duplicate handlers.
    setup_logging(max_bytes=4096, backup_count=2)
    handlers = [h for h in logging.getLogger("crescent").handlers
                if isinstance(h, RotatingFileHandler)]
    assert len(handlers) == 1


def test_log_dir_and_file_are_private(monkeypatch, tmp_path):
    import stat

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    log_file = setup_logging(max_bytes=4096, backup_count=1)
    assert stat.S_IMODE(log_file.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(log_file.stat().st_mode) == 0o600


def test_setup_logging_fallback_when_xdg_path_unusable(monkeypatch, tmp_path):
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory", encoding="utf-8")
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))
    monkeypatch.setenv("HOME", str(home))
    log_file = setup_logging(max_bytes=4096, backup_count=1)
    assert log_file == home / ".local" / "state" / "crescent" / "logs" / "crescent.log"
    assert log_file.is_file()


def test_rotation_caps_files(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    log_file = setup_logging(max_bytes=256, backup_count=2)
    logger = logging.getLogger("crescent")
    for i in range(30):
        logger.info("rotation-line-%02d %s", i, "x" * 60)
    _flush()
    logs_dir = log_file.parent
    backups = sorted(p.name for p in logs_dir.glob("crescent.log.*"))
    assert backups, "handler must rotate into backup files"
    assert len(backups) <= 2, f"backupCount exceeded: {backups}"
    for p in logs_dir.glob("crescent.log*"):
        assert p.stat().st_size <= 512


def test_exception_hooks_write_tracebacks(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)
    monkeypatch.setattr(threading, "excepthook", getattr(threading, "__excepthook__", threading.excepthook))
    log_file = setup_logging(max_bytes=64 * 1024, backup_count=1)
    install_exception_hooks()

    try:
        raise ValueError("main-hook-boom")
    except ValueError:
        exc_type, exc, tb = sys.exc_info()
        sys.excepthook(exc_type, exc, tb)

    def _boom():
        raise RuntimeError("thread-hook-boom")

    worker = threading.Thread(target=_boom, name="hook-test")
    worker.start()
    worker.join(timeout=5)
    _flush()
    text = log_file.read_text(encoding="utf-8")
    assert "main-hook-boom" in text and "ValueError" in text and "Traceback" in text
    assert "thread-hook-boom" in text and "RuntimeError" in text


def test_safe_config_summary_excludes_secret_fields():
    cfg = AppConfig()
    cfg.theme = "latte"
    cfg.capture_backend = "portal"
    cfg.ocr_engine = "rapid"
    for name, value in (
        ("deepl_api_key", "deepl-secret-value-123"),
        ("openai_api_key", "openai-secret-value-456"),
        ("gvision_api_key", "vision-secret-value-789"),
        ("ocrspace_api_key", "ocr-space-secret-000"),
    ):
        setattr(cfg, name, value)
    summary = _safe_config_summary(cfg)
    assert summary["theme"] == "latte"
    assert summary["capture_backend"] == "portal"
    assert summary["ocr_engine"] == "rapid"
    blob = json.dumps(summary)
    for secret in ("deepl-secret-value-123", "openai-secret-value-456",
                   "vision-secret-value-789", "ocr-space-secret-000"):
        assert secret not in blob


def test_redact_text_patterns():
    token = "tok" + "en-value-1234567890"
    header = "Authorization: " + "Bea" + "rer " + token
    assert token not in _redact_text(header)
    assert "topsecret" not in _redact_text("api_key=topsecret")
    assert "SHOULD_LEAK" not in _redact_text("value SHOULD_LEAK here", ["SHOULD_LEAK"])


def test_export_diagnostics_redacts_and_whitelists(monkeypatch, tmp_path):
    state = tmp_path / "state"
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))

    cfg = AppConfig()
    cfg.theme = "graphite"
    cfg.capture_backend = "portal"
    cfg.ocr_engine = "rapid"
    cfg.translators = ["google"]
    cfg.deepl_api_key = "deepl-secret-abc-12345"
    cfg.openai_api_key = "openai-secret-def-67890"
    cfg.save()

    log_file = setup_logging(max_bytes=64 * 1024, backup_count=1)
    token = "tok" + "en-value-abcdef123456"
    header = "Authorization: " + "Bea" + "rer " + token
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(header + "\n")
        f.write("deepl-secret-abc-12345\n")

    report = "Capabilities: portal OK\n" + header + "\nsecret: deepl-secret-abc-12345\n"
    zip_path = export_diagnostics(
        zip_path=tmp_path / "out" / "diag.zip",
        diagnostics_text=report,
    )
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        names = set(zf.namelist())
        assert {"diagnostics.txt", "environment.json", "config.json", "crescent.log"} <= names
        all_text = "\n".join(
            zf.read(name).decode("utf-8", errors="replace") for name in names
        )
        env = json.loads(zf.read("environment.json").decode("utf-8"))
        config = json.loads(zf.read("config.json").decode("utf-8"))

    assert "deepl-secret-abc-12345" not in all_text
    assert "openai-secret-def-67890" not in all_text
    assert token not in all_text
    assert "Capabilities: portal OK" in _zip_text(zip_path, "diagnostics.txt")
    assert config["theme"] == "graphite" and config["capture_backend"] == "portal"
    assert "deepl_api_key" not in config and "openai_api_key" not in config
    assert "crescent_version" in env
    assert str(tmp_path) not in json.dumps(env)


def test_export_diagnostics_uses_passed_log_content(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    cfg_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg_home))
    log_file = setup_logging(max_bytes=64 * 1024, backup_count=1)
    with open(log_file, "a", encoding="utf-8") as f:
        f.write("FILE-ONLY-MARKER\n")

    token = "tok" + "en-in-log-1234567890"
    header = "Authorization: " + "Bea" + "rer " + token
    zip_path = export_diagnostics(
        zip_path=tmp_path / "custom.zip",
        diagnostics_text="report",
        log_content="CUSTOM-ONLY-MARKER\n" + header + "\n",
    )
    log_text = _zip_text(zip_path, "crescent.log")
    assert "CUSTOM-ONLY-MARKER" in log_text
    assert "FILE-ONLY-MARKER" not in log_text
    assert token not in log_text


def test_export_diagnostics_enforces_cap(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    setup_logging(max_bytes=256 * 1024, backup_count=1)
    cap = 2048
    big_log = "HEAD-MARKER\n" + ("z" * 5000) + "\nTAIL-MARKER"
    zip_path = export_diagnostics(
        zip_path=tmp_path / "capped.zip",
        diagnostics_text="report",
        log_content=str(big_log),
        max_total_bytes=cap,
    )
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        total = sum(info.file_size for info in zf.infolist())
        log_text = zf.read("crescent.log").decode("utf-8", errors="replace") if "crescent.log" in zf.namelist() else ""
    assert total <= cap, f"archive entries exceed cap: {total} > {cap}"
    assert "TAIL-MARKER" in log_text
    assert len(log_text.encode("utf-8")) <= cap


def test_ui_app_imports():
    import crescent.ui.app as app_mod
    assert callable(app_mod.run_app)
