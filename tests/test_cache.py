"""Translator cache and chain reliability tests."""
from __future__ import annotations

import sqlite3
import threading
import time

import pytest

from crescent.translate.base import TranslateError, TranslateResult, Translator
from crescent.translate.cache import TranslationCache
from crescent.translate.chain import TranslatorChain


class Ok(Translator):
    name = "ok"

    def translate(self, text, src="Japanese", dst="English", context=None):
        return TranslateResult(text.upper(), self.name)


def test_cache_uses_wal_v2_stats_and_clear(tmp_path):
    cache = TranslationCache(tmp_path)
    cache.put("google", "English", "Turkish", "hello", "merhaba")
    assert cache.get("google", "English", "Turkish", "hello") == "merhaba"
    stats = cache.stats()
    assert stats["memory_entries"] == 1
    assert stats["disk_entries"] == 1
    assert stats["schema_version"] == 2
    with sqlite3.connect(str(tmp_path / "trans_cache.sqlite")) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert str(mode).lower() == "wal"
    cache.clear()
    assert cache.get("google", "English", "Turkish", "hello") is None
    after = cache.stats()
    assert after["memory_entries"] == 0 and after["disk_entries"] == 0
    cache.close()


def test_cache_stats_disk_bytes_includes_wal(tmp_path):
    cache = TranslationCache(tmp_path)
    for i in range(5):
        cache.put("p", "English", "Turkish", f"src-{i}", f"dst-{i}")
    stats = cache.stats()
    base = tmp_path / "trans_cache.sqlite"
    wal = tmp_path / "trans_cache.sqlite-wal"
    shm = tmp_path / "trans_cache.sqlite-shm"
    assert wal.exists() and wal.stat().st_size > 0
    expected = sum(path.stat().st_size for path in (base, wal, shm) if path.exists())
    assert stats["disk_bytes"] == expected
    assert stats["disk_bytes"] > base.stat().st_size
    cache.close()


def test_cache_memory_lru_is_bounded(tmp_path):
    cache = TranslationCache(None, memory_limit=100)
    for i in range(140):
        cache.put("p", "en", "tr", f"text-{i}", f"out-{i}")
    assert len(cache.memory) == 100
    # Most recent entry retained; oldest evicted.
    assert cache.get("p", "en", "tr", "text-139") == "out-139"
    assert cache.get("p", "en", "tr", "text-0") is None
    cache.put("p", "en", "tr", "text-10", "refreshed")
    stats = cache.stats()
    assert stats["memory_entries"] <= 100
    cache.close()


def test_cache_batched_commit_and_flush(tmp_path):
    cache = TranslationCache(tmp_path, commit_every=4)
    for i in range(3):
        cache.put("p", "en", "tr", f"a-{i}", f"b-{i}")
    reader = TranslationCache(tmp_path)
    # Uncommitted batch is not visible to another connection yet.
    assert reader.get("p", "en", "tr", "a-0") is None
    cache.flush()
    assert reader.get("p", "en", "tr", "a-0") == "b-0"
    cache.put("p", "en", "tr", "a-4", "b-4")  # crosses commit_every eventually
    cache.flush()
    assert reader.get("p", "en", "tr", "a-4") == "b-4"
    reader.close()
    cache.close()


class _Counting(Translator):
    name = "count"

    def __init__(self):
        self.calls = []

    def translate(self, text, src="English", dst="Turkish", context=None):
        self.calls.append((text, tuple(context or ())))
        label = "|".join(context or [])
        return TranslateResult(f"{text}:{label}", self.name)


def test_chain_cache_scopes_context_prompt_and_glossary():
    tr = _Counting()
    cache = TranslationCache(None)
    chain = TranslatorChain([tr], cache=cache, use_cache=True)
    a = chain.translate("hello", "English", "Turkish", context=["alice: hi"])
    b = chain.translate("hello", "English", "Turkish", context=["bob: yo"])
    a2 = chain.translate("hello", "English", "Turkish", context=["alice: hi"])
    assert a.result.text == "hello:alice: hi"
    assert b.result.text == "hello:bob: yo"
    assert a2.result.text == "hello:alice: hi"
    assert len(tr.calls) == 2
    # Prompt/glossary changes also change the cache provider scope.
    tr.system_prompt = "prompt A"
    k1 = TranslatorChain._cache_provider(tr, ["alice: hi"])
    tr.system_prompt = "prompt B"
    k2 = TranslatorChain._cache_provider(tr, ["alice: hi"])
    assert k1 != k2
    cache.close()


def test_chain_cache_identity_tracks_prompt_template_and_endpoint():
    from crescent.translate.libre import LibreTranslator
    from crescent.translate.openai_compat import OpenAICompatTranslator

    class CountingOpenAI(OpenAICompatTranslator):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.calls = 0

        def translate(self, text, src="Japanese", dst="English", context=None):
            self.calls += 1
            return TranslateResult(f"{self.endpoint}|{self.prompt_template}|{text}", self.name)

    cache = TranslationCache(None)
    tr = CountingOpenAI(endpoint="https://one.example/v1", model="m",
                        prompt_template="A:{sentence}")
    chain = TranslatorChain([tr], cache=cache, use_cache=True)
    first = chain.translate("hello", "English", "Turkish")
    cached = chain.translate("hello", "English", "Turkish")
    assert first.result.text == cached.result.text
    assert tr.calls == 1
    prompt_key = TranslatorChain._cache_provider(tr)

    tr.prompt_template = "B:{sentence}"
    assert TranslatorChain._cache_provider(tr) != prompt_key
    after_prompt = chain.translate("hello", "English", "Turkish")
    assert tr.calls == 2
    assert after_prompt.result.text.startswith("https://one.example/v1|B:")
    endpoint_key = TranslatorChain._cache_provider(tr)

    tr.endpoint = "https://two.example/v1"
    assert TranslatorChain._cache_provider(tr) != endpoint_key
    after_endpoint = chain.translate("hello", "English", "Turkish")
    assert tr.calls == 3
    assert after_endpoint.result.text.startswith("https://two.example/v1|B:")

    class CountingLibre(LibreTranslator):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.calls = 0

        def translate(self, text, src="Japanese", dst="English", context=None):
            self.calls += 1
            return TranslateResult(f"{self.host}|{text}", self.name)

    host_tr = CountingLibre(host="http://libre-a:5000")
    host_chain = TranslatorChain([host_tr], cache=cache, use_cache=True)
    host_chain.translate("hello", "English", "Turkish")
    host_key = TranslatorChain._cache_provider(host_tr)
    host_tr.host = "http://libre-b:5000"
    assert TranslatorChain._cache_provider(host_tr) != host_key
    shifted = host_chain.translate("hello", "English", "Turkish")
    assert host_tr.calls == 2
    assert shifted.result.text == "http://libre-b:5000|hello"
    cache.close()


def test_chain_retries_with_backoff_and_retry_after():
    sleeps: list[float] = []

    class Flaky(Translator):
        name = "flaky"

        def __init__(self):
            self.calls = 0

        def translate(self, text, src="Japanese", dst="English", context=None):
            self.calls += 1
            if self.calls == 1:
                raise TranslateError("temporary blip", retryable=True, status=503)
            if self.calls == 2:
                raise TranslateError("rate limited", retryable=True, status=429, retry_after=1.5)
            return TranslateResult("recovered", self.name)

    tr = Flaky()
    chain = TranslatorChain([tr], use_cache=False, max_retries=2,
                            retry_backoff=0.25, sleep_fn=sleeps.append,
                            circuit_threshold=10)
    out = chain.translate("hello")
    assert out.result is not None and out.result.text == "recovered"
    assert tr.calls == 3
    assert sleeps == [0.25, 1.5]
    assert chain.health_snapshot()["flaky"]["failures"] == 0


def test_chain_non_retryable_error_does_not_retry():
    class AuthFail(Translator):
        name = "auth"

        def __init__(self):
            self.calls = 0

        def translate(self, text, src="Japanese", dst="English", context=None):
            self.calls += 1
            raise TranslateError("invalid api key", retryable=False, status=401)

    tr = AuthFail()
    out = TranslatorChain([tr, Ok()], use_cache=False, max_retries=3,
                          sleep_fn=lambda _s: None).translate("hello")
    assert tr.calls == 1
    assert out.result is not None and out.result.text == "HELLO"
    assert any("auth" in e for e in out.errors)


@pytest.mark.parametrize("message,kwargs", [
    ("invalid api key", {"retryable": False, "status": 401}),
    ("ollama model not found 'qwen'", {}),
    ("unsupported target language 'Klingon'", {}),
])
def test_chain_non_retryable_errors_do_not_open_circuit(message, kwargs):
    class BadConfig(Translator):
        name = "badcfg"

        def __init__(self):
            self.calls = 0

        def translate(self, text, src="Japanese", dst="English", context=None):
            self.calls += 1
            raise TranslateError(message, **kwargs)

    tr = BadConfig()
    chain = TranslatorChain([tr], use_cache=False, max_retries=2,
                            circuit_threshold=2, sleep_fn=lambda _s: None)
    for _ in range(5):
        out = chain.translate("hello")
        assert out.result is None
        assert any(message in error for error in out.errors)
        assert not any("circuit open" in error for error in out.errors)
    assert tr.calls == 5
    health = chain.health_snapshot()["badcfg"]
    assert health["failures"] == 0
    assert health["open_seconds"] == 0.0
    assert message in health["last_error"]


def test_chain_circuit_breaker_opens_skips_and_recovers():
    now = [100.0]
    calls = []
    fail = [True]

    class Toggle(Translator):
        name = "toggle"

        def translate(self, text, src="Japanese", dst="English", context=None):
            calls.append(text)
            if fail[0]:
                raise TranslateError("service unavailable", retryable=True, status=503)
            return TranslateResult("back", self.name)

    chain = TranslatorChain([Toggle()], use_cache=False, max_retries=0,
                            circuit_threshold=2, circuit_cooldown=10.0,
                            clock_fn=lambda: now[0], sleep_fn=lambda _s: None)
    assert chain.translate("x").result is None
    assert chain.translate("x").result is None
    assert len(calls) == 2
    skipped = chain.translate("x")
    assert skipped.result is None and "circuit open" in skipped.errors[0]
    assert len(calls) == 2  # skipped without calling provider
    now[0] += 10.5
    fail[0] = False
    recovered = chain.translate("x")
    assert recovered.result is not None and recovered.result.text == "back"
    assert len(calls) == 3
    health = chain.health_snapshot()["toggle"]
    assert health["failures"] == 0 and health["open_seconds"] == 0.0


def test_chain_bounded_retries_on_persistent_retryable_failure():
    class Always(Translator):
        name = "always"

        def __init__(self):
            self.calls = 0

        def translate(self, text, src="Japanese", dst="English", context=None):
            self.calls += 1
            raise TranslateError("timeout talking to provider", retryable=True)

    tr = Always()
    sleeps: list[float] = []
    chain = TranslatorChain([tr], use_cache=False, max_retries=2,
                            retry_backoff=0.1, sleep_fn=sleeps.append,
                            circuit_threshold=99)
    out = chain.translate("x")
    assert out.result is None
    assert tr.calls == 3
    assert sleeps == [0.1, 0.2]


def test_translate_all_timeout_uses_daemon_workers_and_discards_late_results():
    release = threading.Event()

    class Hung(Translator):
        name = "hung"

        def translate(self, text, src="Japanese", dst="English", context=None):
            release.wait(5.0)
            return TranslateResult("late", "hung")

    chain = TranslatorChain([Ok(), Hung()], use_cache=False, max_retries=0)
    t0 = time.monotonic()
    out = chain.translate_all("hi", timeout=0.1)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0
    assert out.result is not None and out.result.text == "HI"
    assert [r.text for r in out.all_results] == ["HI"]
    assert any("hung" in e and "timeout" in e for e in out.errors)
    workers = [t for t in threading.enumerate() if t.name.startswith("crescent-translate-")]
    assert all(t.daemon for t in workers)
    release.set()


def test_translate_all_timeout_discards_late_success_cache_and_health():
    release = threading.Event()
    entered = threading.Event()

    class LateOk(Translator):
        name = "lateok"

        def translate(self, text, src="Japanese", dst="English", context=None):
            entered.set()
            release.wait(5.0)
            return TranslateResult("late", self.name)

    cache = TranslationCache(None)
    chain = TranslatorChain([LateOk()], cache=cache, use_cache=True,
                            max_retries=0, circuit_threshold=1)
    out = chain.translate_all("hello", "English", "Turkish", timeout=0.1)
    assert entered.is_set()
    assert out.result is None
    assert any("lateok" in error and "timeout" in error for error in out.errors)
    workers = [t for t in threading.enumerate() if t.name.startswith("crescent-translate-")]
    assert workers and all(t.daemon for t in workers)
    release.set()
    for worker in workers:
        worker.join(timeout=2.0)
    assert cache.stats()["memory_entries"] == 0
    key = TranslatorChain._cache_provider(chain.translators[0])
    assert cache.get(key, "English", "Turkish", "hello") is None
    assert chain.health_snapshot() == {}
    cache.close()


def test_translate_all_timeout_discards_late_failure_health():
    release = threading.Event()

    class LateFail(Translator):
        name = "latefail"

        def translate(self, text, src="Japanese", dst="English", context=None):
            release.wait(5.0)
            raise TranslateError("service unavailable", retryable=True, status=503)

    chain = TranslatorChain([LateFail()], use_cache=False, max_retries=0,
                            circuit_threshold=1)
    out = chain.translate_all("hello", timeout=0.1)
    assert out.result is None
    assert any("latefail" in error and "timeout" in error for error in out.errors)
    workers = [t for t in threading.enumerate() if t.name.startswith("crescent-translate-")]
    release.set()
    for worker in workers:
        worker.join(timeout=2.0)
    assert chain.health_snapshot() == {}
    # With circuit threshold 1, a recorded late failure would make this call
    # report "circuit open" instead of the provider's error.
    later = chain.translate("hello")
    assert later.result is None
    assert any("service unavailable" in error for error in later.errors)
    assert not any("circuit open" in error for error in later.errors)


def test_translate_all_timed_out_calls_are_bounded_per_chain():
    release = threading.Event()
    lock = threading.Lock()
    started: list[str] = []
    active = 0
    max_active = 0

    class Hung(Translator):
        name = "hung"

        def translate(self, text, src="Japanese", dst="English", context=None):
            nonlocal active, max_active
            with lock:
                started.append(text)
                active += 1
                max_active = max(max_active, active)
            try:
                release.wait(5.0)
                return TranslateResult("late", self.name)
            finally:
                with lock:
                    active -= 1

    chain = TranslatorChain([Hung()], use_cache=False, max_retries=0,
                            max_inflight=2)
    t0 = time.monotonic()
    outs = [chain.translate_all("hi", timeout=0.1) for _ in range(5)]
    assert time.monotonic() - t0 < 1.0
    wait_deadline = time.monotonic() + 1.0
    while len(started) < 2 and time.monotonic() < wait_deadline:
        time.sleep(0.01)
    assert len(started) == 2
    assert max_active <= 2
    assert all(out.result is None for out in outs)
    assert any("in-flight" in error for out in outs for error in out.errors)
    assert all(t.daemon for t in threading.enumerate()
               if t.name.startswith("crescent-translate-"))
    release.set()
    wait_deadline = time.monotonic() + 2.0
    while active > 0 and time.monotonic() < wait_deadline:
        time.sleep(0.01)
    assert active == 0
    deadline = time.monotonic() + 2.0
    out = chain.translate_all("again", timeout=0.5)
    while out.result is None and time.monotonic() < deadline:
        time.sleep(0.01)
        out = chain.translate_all("again", timeout=0.5)
    assert out.result is not None and out.result.text == "late"
