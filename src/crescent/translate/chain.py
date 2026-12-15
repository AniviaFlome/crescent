"""Fallback chain with context-safe caching, retries, and circuit breaking.

- sequential fallback translate() (first success wins)
- translate_all() runs enabled engines concurrently with a hard wall-clock
  timeout; timed-out calls run in daemon workers whose late results are dropped
- cache keys include normalized context, prompt, glossary, model and provider
  identity so contextual LLM lines never collide with different context
- transient provider failures retry with bounded exponential backoff (honoring
  Retry-After) and open a per-provider circuit after repeated failures
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .base import TranslateError, TranslateResult, Translator, parse_retry_after


def _ms(t0: float) -> int:
    return max(0, int((time.perf_counter() - t0) * 1000))


@dataclass
class TranslationAttempt:
    provider: str
    ok: bool
    ms: int
    error: str = ""


@dataclass
class ChainResult:
    result: TranslateResult | None
    errors: list[str]
    attempts: list[TranslationAttempt] = field(default_factory=list)
    total_ms: int = 0
    all_results: list[TranslateResult] = field(default_factory=list)


@dataclass
class _Health:
    failures: int = 0
    open_until: float = 0.0
    last_error: str = ""
    last_success: float = 0.0


_RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
_NON_RETRYABLE_STATUS = {400, 401, 403, 404, 405, 406, 410, 422}
_RETRYABLE_HINTS = (
    "timeout", "timed out", "connection", "conn refused", "connection refused",
    "refused", "reset by peer", "temporary", "rate limit", "too many requests",
    "overloaded", "service unavailable", "bad gateway", "gateway timeout",
    "network is unreachable", "remote end closed", "try again",
)
_NON_RETRYABLE_HINTS = (
    "api key", "missing api key", "invalid api key", "unauthorized", "forbidden",
    "not found", "model not found", "no model", "model is not set", "invalid endpoint",
    "invalid url", "bad request", "unsupported language", "unsupported",
)


def _classify_error(exc: Exception) -> tuple[bool, float | None]:
    """Return (retryable, retry_after_seconds) for a provider exception."""
    explicit = getattr(exc, "retryable", None)
    retry_after = getattr(exc, "retry_after", None)
    try:
        retry_after = max(0.0, float(retry_after)) if retry_after is not None else None
    except (TypeError, ValueError):
        retry_after = None
    msg = str(exc) or exc.__class__.__name__
    low = msg.lower()
    status = getattr(exc, "status", None) or getattr(exc, "code", None)
    try:
        status = int(status) if status is not None else None
    except (TypeError, ValueError):
        status = None
    if status is None:
        m = re.search(r"\b(?:http|status|error|code)\s*(?:error)?\s*[:=]?\s*([45]\d{2})\b", low)
        if not m:
            m = re.search(r"\b(429|500|502|503|504)\b", low)
        if m:
            status = int(m.group(1))
    if retry_after is None:
        m = re.search(r"retry[- ]after\s*[:=]?\s*(\d+(?:\.\d+)?)", low)
        if m:
            retry_after = parse_retry_after(m.group(1))
    if explicit is not None:
        return bool(explicit), retry_after
    if status in _RETRYABLE_STATUS:
        return True, retry_after
    if status in _NON_RETRYABLE_STATUS:
        return False, retry_after
    if any(h in low for h in _RETRYABLE_HINTS):
        return True, retry_after
    if any(h in low for h in _NON_RETRYABLE_HINTS):
        return False, retry_after
    return False, retry_after


class TranslatorChain:
    def __init__(self, translators: list[Translator], *,
                 cache=None, use_cache: bool = True,
                 request_interval: float = 0.0,
                 max_retries: int = 1,
                 retry_backoff: float = 0.25,
                 max_retry_after: float = 10.0,
                 circuit_threshold: int = 3,
                 circuit_cooldown: float = 30.0,
                 max_inflight: int = 8,
                 sleep_fn=None,
                 clock_fn=None):
        self.translators = list(translators)
        self.cache = cache
        self.use_cache = bool(use_cache)
        self.request_interval = max(0.0, float(request_interval or 0.0))
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff = max(0.0, float(retry_backoff))
        self.max_retry_after = max(0.0, float(max_retry_after))
        self.circuit_threshold = max(1, int(circuit_threshold))
        self.circuit_cooldown = max(0.1, float(circuit_cooldown))
        self.max_inflight = max(1, int(max_inflight))
        self._sleep = sleep_fn or time.sleep
        self._clock = clock_fn or time.monotonic
        self._lock = threading.Lock()
        self._last_call = 0.0
        self._health: dict[str, _Health] = {}
        self._health_lock = threading.Lock()
        self._inflight = threading.BoundedSemaphore(self.max_inflight)

    # -- throttling --------------------------------------------------------
    def _throttle(self, abort: threading.Event | None = None) -> None:
        if self.request_interval <= 0:
            return
        with self._lock:
            now = self._clock()
            wait = self.request_interval - (now - self._last_call)
            if wait > 0:
                if abort is not None:
                    abort.wait(wait)
                else:
                    self._sleep(wait)
            self._last_call = self._clock()

    # -- cache -------------------------------------------------------------
    def _cached(self, key: str, text: str, src: str, dst: str):
        if not self.use_cache or self.cache is None:
            return None
        try:
            return self.cache.get(key, src, dst, text)
        except Exception:
            return None

    def _store(self, key: str, text: str, src: str, dst: str, out: str,
               abort: threading.Event | None = None) -> None:
        if abort is not None and abort.is_set():
            return
        if not self.use_cache or self.cache is None or not out:
            return
        try:
            if abort is not None and abort.is_set():
                return
            self.cache.put(key, src, dst, text, out)
        except Exception:
            pass

    @staticmethod
    def _provider_label(t: Translator) -> str:
        name = getattr(t, "name", type(t).__name__)
        model = str(getattr(t, "model", "") or "").strip()
        return f"{name}:{model}" if model else name

    @classmethod
    def _cache_provider(cls, t: Translator, context: list[str] | None = None) -> str:
        label = cls._provider_label(t)
        ctx = [str(x) for x in (context or []) if str(x or "").strip()]
        prompt_template = str(getattr(t, "prompt_template", "") or "")
        endpoint = ""
        for attr in ("endpoint", "base_url", "host", "api_base"):
            value = str(getattr(t, attr, "") or "").strip().rstrip("/")
            if value:
                endpoint = value
                break
        parts: dict = {
            "provider": label,
            "system_prompt": str(getattr(t, "system_prompt", "") or "").strip(),
            "prompt_template": prompt_template,
            "endpoint": endpoint,
            "game_context": str(getattr(t, "game_context", "") or "").strip(),
            "glossary": getattr(t, "glossary", None) or [],
            "context": [" ".join(c.split()) for c in ctx[-20:]],
        }
        has_extra = bool(
            parts["system_prompt"] or parts["prompt_template"]
            or parts["endpoint"] or parts["game_context"]
            or parts["glossary"] or parts["context"]
        )
        if not has_extra:
            return label
        payload = json.dumps(parts, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":"), default=str)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        return f"{label}#{digest}"

    # -- provider health / circuit breaker ---------------------------------
    def _circuit_open(self, label: str) -> tuple[bool, float]:
        now = self._clock()
        with self._health_lock:
            h = self._health.get(label)
            if h is None or h.open_until <= now:
                return False, 0.0
            return True, max(0.0, h.open_until - now)

    def _record_success(self, label: str,
                        abort: threading.Event | None = None) -> None:
        if abort is not None and abort.is_set():
            return
        now = self._clock()
        with self._health_lock:
            if abort is not None and abort.is_set():
                return
            h = self._health.setdefault(label, _Health())
            h.failures = 0
            h.open_until = 0.0
            h.last_error = ""
            h.last_success = now

    def _record_failure(self, label: str, message: str, *,
                        count: bool = True,
                        abort: threading.Event | None = None) -> None:
        if abort is not None and abort.is_set():
            return
        now = self._clock()
        with self._health_lock:
            if abort is not None and abort.is_set():
                return
            h = self._health.setdefault(label, _Health())
            h.last_error = message
            if count:
                h.failures += 1
                if h.failures >= self.circuit_threshold:
                    extra = h.failures - self.circuit_threshold
                    cooldown = min(self.circuit_cooldown * (2 ** min(extra, 6)), 300.0)
                    h.open_until = now + cooldown

    def health_snapshot(self) -> dict:
        with self._health_lock:
            now = self._clock()
            return {
                label: {
                    "failures": h.failures,
                    "last_error": h.last_error,
                    "open_seconds": max(0.0, h.open_until - now),
                    "last_success": h.last_success,
                }
                for label, h in self._health.items()
            }

    # -- execution helpers -------------------------------------------------
    def _call_translator(self, t: Translator, name: str, label: str,
                         text: str, src: str, dst: str,
                         context: list[str] | None,
                         abort: threading.Event | None = None
                         ) -> tuple[TranslateResult | None, str]:
        """Call one provider with bounded retries/backoff. Returns (result, error)."""
        def aborted() -> bool:
            return abort is not None and abort.is_set()

        last_err = ""
        for attempt in range(self.max_retries + 1):
            if aborted():
                return None, ""
            if self._circuit_open(label)[0]:
                break
            self._throttle(abort)
            if aborted():
                return None, ""
            try:
                res = t.translate(text, src, dst, context)
                if aborted():
                    return None, ""
                if not (res and str(res.text or "").strip()):
                    raise TranslateError(f"{name}: empty translation")
                self._record_success(label, abort=abort)
                if aborted():
                    return None, ""
                return res, ""
            except Exception as exc:
                if aborted():
                    return None, ""
                last_err = str(exc)
                retryable, retry_after = _classify_error(exc)
                self._record_failure(label, last_err, count=retryable, abort=abort)
                if aborted():
                    return None, ""
                is_open, _remaining = self._circuit_open(label)
                if not retryable or attempt >= self.max_retries or is_open:
                    break
                delay = retry_after if retry_after is not None else self.retry_backoff * (2 ** attempt)
                delay = min(max(0.0, delay), self.max_retry_after)
                if delay > 0:
                    if abort is not None:
                        if abort.wait(delay):
                            return None, ""
                    else:
                        self._sleep(delay)
        return None, last_err or "provider unavailable"

    # -- public API --------------------------------------------------------
    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> ChainResult:
        errors: list[str] = []
        attempts: list[TranslationAttempt] = []
        t0 = time.perf_counter()
        if not text.strip():
            return ChainResult(TranslateResult("", "none"), [], [], 0)
        if src == dst:
            return ChainResult(TranslateResult(text, "passthrough"), [], [], 0)
        for t in self.translators:
            name = getattr(t, "name", type(t).__name__)
            label = self._provider_label(t)
            ckey = self._cache_provider(t, context)
            a0 = time.perf_counter()
            hit = self._cached(ckey, text, src, dst)
            if hit is not None:
                cached = TranslateResult(hit, label)
                attempts.append(TranslationAttempt(name, True, _ms(a0)))
                return ChainResult(cached, errors, attempts, _ms(t0), [cached])
            is_open, remaining = self._circuit_open(label)
            if is_open:
                msg = f"circuit open (retry in {remaining:.1f}s)"
                attempts.append(TranslationAttempt(name, False, _ms(a0), msg))
                errors.append(f"{name}: {msg}")
                continue
            res, err = self._call_translator(t, name, label, text, src, dst, context)
            if res is not None:
                attempts.append(TranslationAttempt(name, True, _ms(a0)))
                self._store(ckey, text, src, dst, res.text)
                return ChainResult(res, errors, attempts, _ms(t0), [res])
            attempts.append(TranslationAttempt(name, False, _ms(a0), err))
            errors.append(f"{name}: {err}")
        return ChainResult(None, errors, attempts, _ms(t0))

    def translate_all(self, text: str, src: str = "Japanese", dst: str = "English",
                      context: list[str] | None = None,
                      timeout: float | None = None) -> ChainResult:
        """Run every engine concurrently (Luna simultaneous display)."""
        errors: list[str] = []
        attempts: list[TranslationAttempt] = []
        results: list[TranslateResult] = []
        t0 = time.perf_counter()
        if not text.strip():
            return ChainResult(TranslateResult("", "none"), [], [], 0)
        if not self.translators:
            return ChainResult(None, ["no translators configured"], [], _ms(t0))
        if src == dst:
            r = TranslateResult(text, "passthrough")
            return ChainResult(r, [], [], 0, [r])

        out_q: queue.Queue = queue.Queue()
        pending: dict[int, str] = {}
        abort = threading.Event()
        done: set[int] = set()
        total = len(self.translators)
        deadline = self._clock() + timeout if timeout is not None else None

        def _one(idx: int, t: Translator, name: str, label: str, a0: float,
                 ckey: str) -> None:
            try:
                if abort.is_set():
                    return
                open_now, remaining = self._circuit_open(label)
                if open_now:
                    if not abort.is_set():
                        out_q.put((idx, False, _ms(a0), None,
                                   f"circuit open (retry in {remaining:.1f}s)"))
                    return
                res, err = self._call_translator(
                    t, name, label, text, src, dst, context, abort=abort)
                if abort.is_set():
                    return
                if res is not None:
                    self._store(ckey, text, src, dst, res.text, abort=abort)
                    if abort.is_set():
                        return
                    out_q.put((idx, True, _ms(a0), res, ""))
                else:
                    out_q.put((idx, False, _ms(a0), None, err))
            except Exception as exc:
                if not abort.is_set():
                    out_q.put((idx, False, _ms(a0), None, str(exc)))
            finally:
                self._inflight.release()

        for idx, t in enumerate(self.translators):
            name = getattr(t, "name", type(t).__name__)
            label = self._provider_label(t)
            ckey = self._cache_provider(t, context)
            a0 = time.perf_counter()
            pending[idx] = name
            if deadline is not None and self._clock() >= deadline:
                abort.set()
                done.add(idx)
                attempts.append(TranslationAttempt(name, False, _ms(a0), "timeout"))
                errors.append(f"{name}: timeout")
                continue
            hit = self._cached(ckey, text, src, dst)
            if hit is not None:
                done.add(idx)
                attempts.append(TranslationAttempt(name, True, _ms(a0)))
                results.append(TranslateResult(hit, label))
                continue
            if not self._inflight.acquire(blocking=False):
                done.add(idx)
                msg = "too many in-flight translation calls"
                attempts.append(TranslationAttempt(name, False, _ms(a0), msg))
                errors.append(f"{name}: {msg}")
                continue
            try:
                th = threading.Thread(
                    target=_one, args=(idx, t, name, label, a0, ckey),
                    daemon=True, name=f"crescent-translate-{idx}")
                th.start()
            except Exception as exc:
                self._inflight.release()
                done.add(idx)
                msg = str(exc) or "failed to start translation worker"
                attempts.append(TranslationAttempt(name, False, _ms(a0), msg))
                errors.append(f"{name}: {msg}")

        while len(done) < total:
            wait = None
            if deadline is not None:
                wait = deadline - self._clock()
                if wait <= 0:
                    try:
                        idx, ok, ms, res, err = out_q.get_nowait()
                    except queue.Empty:
                        break
                else:
                    try:
                        idx, ok, ms, res, err = out_q.get(timeout=wait)
                    except queue.Empty:
                        break
            else:
                idx, ok, ms, res, err = out_q.get()
            if idx in done:
                continue
            done.add(idx)
            name = pending.get(idx, "?")
            if ok and res is not None:
                attempts.append(TranslationAttempt(name, True, ms))
                results.append(res)
            else:
                attempts.append(TranslationAttempt(name, False, ms, err))
                errors.append(f"{name}: {err}")

        if len(done) < total:
            abort.set()
            elapsed_ms = _ms(t0)
            for idx, name in pending.items():
                if idx in done:
                    continue
                attempts.append(TranslationAttempt(name, False, elapsed_ms, "timeout"))
                errors.append(f"{name}: timeout")

        # Preserve configured order for display stability.
        name_order: dict[str, int] = {}
        for i, t in enumerate(self.translators):
            name_order.setdefault(getattr(t, "name", type(t).__name__), i)
        results.sort(key=lambda r: name_order.get(r.provider.split(":")[0], 999))
        attempts.sort(key=lambda a: name_order.get(a.provider.split(":")[0], 999))
        first = results[0] if results else None
        return ChainResult(first, errors, attempts, _ms(t0), results)

    def close(self) -> None:
        """Close the underlying SQLite translation cache, if any."""
        cache = self.cache
        self.cache = None
        if cache is not None:
            try:
                cache.close()
            except Exception:
                pass

    @classmethod
    def from_names(cls, names: list[str], *, ollama_host: str = "http://127.0.0.1:11434",
                   ollama_model: str = "", ollama_num_predict: int = 512,
                   deepl_key: str = "",
                   openai_endpoint: str = "", openai_key: str = "",
                   openai_model: str = "", libre_host: str = "", lingva_host: str = "",
                   llm_system_prompt: str = "",
                   game_context: str = "",
                   glossary: list[dict] | None = None,
                   use_cache: bool = True,
                   request_interval: float = 0.0,
                   cache_dir: Path | None = None) -> TranslatorChain:
        from .bing import BingFreeTranslator
        from .deepl import DeepLTranslator
        from .google import GoogleFreeTranslator
        from .libre import LibreTranslator
        from .lingva import LingvaTranslator
        from .mymemory import MyMemoryTranslator
        from .ollama import (
            OllamaGenericTranslator,
            OllamaMilmmtTranslator,
            OllamaTranslateGemmaTranslator,
            is_translategemma,
        )
        from .openai_compat import OpenAICompatTranslator

        num_predict = max(64, int(ollama_num_predict or 512))
        items: list[Translator] = []
        for n in names:
            nl = n.strip().lower()
            if nl == "ollama":
                if is_translategemma(ollama_model):
                    items.append(OllamaTranslateGemmaTranslator(
                        host=ollama_host, model=ollama_model, num_predict=num_predict))
                else:
                    items.append(OllamaGenericTranslator(
                        host=ollama_host, model=ollama_model, num_predict=num_predict,
                        system_prompt=llm_system_prompt, game_context=game_context,
                        glossary=glossary))
            elif nl in ("ollama-milmmt", "milmmt"):
                items.append(OllamaMilmmtTranslator(
                    host=ollama_host, model=ollama_model or "milmmt-46-1b",
                    num_predict=num_predict))
            elif nl in ("ollama-translategemma", "translategemma"):
                model = (ollama_model if is_translategemma(ollama_model)
                         else "translategemma:4b")
                items.append(OllamaTranslateGemmaTranslator(
                    host=ollama_host, model=model, num_predict=num_predict))
            elif nl.startswith("ollama:"):
                model = n.split(":", 1)[1]
                if is_translategemma(model):
                    items.append(OllamaTranslateGemmaTranslator(
                        host=ollama_host, model=model, num_predict=num_predict))
                else:
                    items.append(OllamaGenericTranslator(
                        host=ollama_host, model=model, num_predict=num_predict,
                        system_prompt=llm_system_prompt, game_context=game_context,
                        glossary=glossary))
            elif nl == "ollama-generic":
                items.append(OllamaGenericTranslator(
                    host=ollama_host, model=ollama_model or "qwen2.5:7b",
                    num_predict=num_predict,
                    system_prompt=llm_system_prompt, game_context=game_context,
                    glossary=glossary))
            elif nl == "google":
                items.append(GoogleFreeTranslator())
            elif nl == "deepl":
                items.append(DeepLTranslator(api_key=deepl_key))
            elif nl == "bing":
                items.append(BingFreeTranslator())
            elif nl == "mymemory":
                items.append(MyMemoryTranslator())
            elif nl == "lingva":
                items.append(LingvaTranslator(host=lingva_host or "https://lingva.ml"))
            elif nl == "libre":
                items.append(LibreTranslator(host=libre_host or "http://127.0.0.1:5000"))
            elif nl.startswith(("openai-compat", "llm:")):
                model = (openai_model or "").strip()
                if ":" in n:
                    _, maybe = n.split(":", 1)
                    if maybe.strip():
                        model = maybe.strip()
                items.append(OpenAICompatTranslator(
                    api_key=openai_key, endpoint=openai_endpoint or
                    "https://api.openai.com/v1", model=model,
                    system_prompt=llm_system_prompt, game_context=game_context,
                    glossary=glossary))
        if not items:
            items = [GoogleFreeTranslator()]
        cache = None
        if use_cache:
            try:
                from .cache import TranslationCache
                base = cache_dir or (
                    Path(os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache"))
                    / "crescent"
                )
                cache = TranslationCache(base)
            except Exception:
                cache = None
        return cls(items, cache=cache, use_cache=use_cache,
                   request_interval=request_interval)
