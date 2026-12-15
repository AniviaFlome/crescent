"""Worker-level structured file translation tests."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from crescent.config import AppConfig, Profile
from crescent.ui.worker import InputCancellation, PipelineWorker


class _Chain:
    def __init__(self, fail_words=(), delay=0.0):
        self.fail_words = set(fail_words)
        self.delay = delay
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.calls = []

    def translate(self, text, src, dst, context):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.calls.append(text)
        try:
            if self.delay:
                time.sleep(self.delay)
            if text in self.fail_words:
                return SimpleNamespace(result=None, errors=[f"failed {text}"])
            return SimpleNamespace(
                result=SimpleNamespace(text=f"{dst}:{text}", provider="stub"), errors=[])
        finally:
            with self.lock:
                self.active -= 1


def _call(tmp_path, content, chain, filename="input.txt"):
    p = tmp_path / filename
    p.write_text(content, encoding="utf-8")
    cfg = AppConfig(src_lang="English", dst_lang="Turkish", auto_detect_lang=False)
    prof = Profile(name="default")
    w = PipelineWorker(wayland=False)
    result = w._translate_file(str(p), cfg, prof, chain, InputCancellation())
    return p, result


def test_worker_parallel_file_translation_bounded_and_ordered(tmp_path):
    chain = _Chain(delay=0.08)
    _p, result = _call(tmp_path, "one\ntwo\nthree\nfour\nfive\n", chain)
    assert result["message"] == "Translated 5 lines → luna_input.txt"
    assert result["failed"] == 0
    assert (tmp_path / "luna_input.txt").read_text(encoding="utf-8") == (
        "Turkish:one\nTurkish:two\nTurkish:three\nTurkish:four\nTurkish:five\n"
    )
    assert 1 < chain.max_active <= 4
    assert sorted(chain.calls) == ["five", "four", "one", "three", "two"]


def test_worker_partial_failure_reports_locators_and_keeps_original(tmp_path):
    chain = _Chain(fail_words={"bad"})
    _p, result = _call(tmp_path, "hello\nbad\nworld\n", chain)
    assert result["failed"] == 1
    assert result["message"].startswith("Translated 2/3 lines → luna_input.txt — 1 failed: line 2")
    assert (tmp_path / "luna_input.txt").read_text(encoding="utf-8") == (
        "Turkish:hello\nbad\nTurkish:world\n"
    )


def test_worker_all_failed_raises_and_writes_nothing(tmp_path):
    chain = _Chain(fail_words={"one", "two"})
    with pytest.raises(RuntimeError, match="All 2 lines failed"):
        _call(tmp_path, "one\ntwo\n", chain)
    assert not (tmp_path / "luna_input.txt").exists()


def test_worker_pre_canceled_file_does_not_write(tmp_path):
    chain = _Chain()
    p = tmp_path / "input.txt"
    p.write_text("hello\n", encoding="utf-8")
    cancel = InputCancellation()
    cancel.set()
    cfg = AppConfig(src_lang="English", dst_lang="Turkish", auto_detect_lang=False)
    w = PipelineWorker(wayland=False)
    assert w._translate_file(str(p), cfg, Profile(), chain, cancel) == {}
    assert not (tmp_path / "luna_input.txt").exists()


def test_worker_cancel_returns_promptly_and_starts_no_extra_lines(tmp_path):
    p = tmp_path / "input.txt"
    p.write_text("\n".join(f"line {i}" for i in range(8)) + "\n", encoding="utf-8")

    class SlowChain:
        def __init__(self):
            self.lock = threading.Lock()
            self.active = 0
            self.max_active = 0
            self.calls = []
            self.all_started = threading.Event()
            self.release = threading.Event()

        def translate(self, text, src, dst, context):
            with self.lock:
                self.calls.append(text)
                self.active += 1
                self.max_active = max(self.max_active, self.active)
                if self.active >= 4:
                    self.all_started.set()
            try:
                self.release.wait(3.0)
                return SimpleNamespace(
                    result=SimpleNamespace(text=f"{dst}:{text}", provider="stub"),
                    errors=[])
            finally:
                with self.lock:
                    self.active -= 1

    chain = SlowChain()
    cancel = InputCancellation()
    cfg = AppConfig(src_lang="English", dst_lang="Turkish", auto_detect_lang=False)
    w = PipelineWorker(wayland=False)

    def set_cancel():
        if chain.all_started.wait(2.0):
            cancel.set()

    canceller = threading.Thread(target=set_cancel, daemon=True)
    canceller.start()
    try:
        t0 = time.perf_counter()
        result = w._translate_file(str(p), cfg, Profile(), chain, cancel)
        elapsed = time.perf_counter() - t0
        assert result == {}
        assert elapsed < 1.0
        assert cancel.is_set()
        assert len(chain.calls) == 4
        assert chain.max_active == 4
    finally:
        chain.release.set()
        canceller.join(timeout=1.0)
    deadline = time.monotonic() + 2.0
    while chain.active and time.monotonic() < deadline:
        time.sleep(0.01)
    assert chain.active == 0
    assert len(chain.calls) == 4
    assert not (tmp_path / "luna_input.txt").exists()


def test_worker_empty_source_matches_config_resolution(tmp_path):
    p = tmp_path / "input.txt"
    p.write_text("hello\n", encoding="utf-8")
    chain = _Chain()
    cfg = AppConfig(src_lang="", dst_lang="Turkish", auto_detect_lang=False)
    prof = Profile()
    assert cfg.resolve_src_lang(prof, "hello") == ("", "")
    with pytest.raises(ValueError, match="No source language set"):
        PipelineWorker(wayland=False)._translate_file(
            str(p), cfg, prof, chain, InputCancellation())
    assert chain.calls == []
    assert not (tmp_path / "luna_input.txt").exists()
