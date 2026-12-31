"""Fallback chain with context-safe caching, retries, and circuit breaking.

- sequential fallback translate()
- translate_all() runs enabled engines concurrently with a hard wall-clock
  timeout; timed-out calls run in daemon workers whose late results are dropped
- cache keys include normalized context, prompt, glossary, model and provider
  identity so contextual LLM lines never collide with different context
- transient provider failures retry with bounded exponential backoff and open a per-provider circuit after repeated failures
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

from ..config import (
    _PROVIDER_KNOWN_TYPES,
    ProviderConfig,
    _json_safe,
    _legacy_provider_instance_for_name,
    normalize_provider_instances,
)
from .base import TranslateError, TranslateResult, Translator, parse_retry_after


def _ms(t0: float) -> int:
    return max(0, int((time.perf_counter() - t0) * 1000))


_AUTO_TM = object()


class UnsupportedProviderTranslator(Translator):
    """Placeholder for preserved unknown provider types.

    Chain construction stays valid and other providers still run; invoking
    the unknown instance yields an actionable non-retryable error instead of
    crashing startup or silently dropping the configured entry.
    """

    def __init__(self, instance_name: str, provider_type: str):
        self.name = instance_name or provider_type or "unsupported"
        self.provider_type = provider_type
        self.model = ""

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        raise TranslateError(
            f"provider instance '{self.name}': unsupported provider type "
            f"'{self.provider_type}' — update it in Settings → Translation "
            "or keep using the other configured providers",
            retryable=False,
        )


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
    """Return for a provider exception."""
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
                 clock_fn=None,
                 translation_memory=_AUTO_TM,
                 tm=None,
                 memory=None):
        self.translators = list(translators)
        self.cache = cache
        resolved_tm = tm if tm is not None else memory
        if resolved_tm is not None:
            self.translation_memory = resolved_tm
        elif translation_memory is _AUTO_TM:
            try:
                from ..textio.transmem import TranslationMemory
                self.translation_memory = TranslationMemory()
            except Exception:
                self.translation_memory = None
        else:
            self.translation_memory = translation_memory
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

    @property
    def tm(self):
        return getattr(self, "translation_memory", None)

    @tm.setter
    def tm(self, value) -> None:
        self.translation_memory = value

    def _memory_lookup(self, text: str, src: str, dst: str) -> str | None:
        """Exact translation-memory override lookup."""
        memo = getattr(self, "translation_memory", None)
        if memo is None:
            return None
        try:
            hit = memo.lookup(src, dst, text)
        except Exception:
            return None
        if hit is None:
            return None
        hit_text = str(hit)
        return hit_text if hit_text.strip() else None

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

    @staticmethod
    def _instance_id(t: Translator) -> str:
        for attr in ("provider_instance_id", "provider_instance_name",
                     "instance_id", "instance_name"):
            value = getattr(t, attr, "")
            if value:
                return str(value)
        return ""

    @classmethod
    def _health_key(cls, t: Translator) -> str:
        # Named instances keep independent circuit/health state even when
        # their display labels are identical. Raw Translator
        # objects retain the historical label-keyed health snapshot.
        instance_id = cls._instance_id(t)
        return instance_id or cls._provider_label(t)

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
        model_path = str(getattr(t, "model_path", "") or "").strip()
        parts: dict = {
            "provider": label,
            "system_prompt": str(getattr(t, "system_prompt", "") or "").strip(),
            "prompt_template": prompt_template,
            "endpoint": endpoint,
            "game_context": str(getattr(t, "game_context", "") or "").strip(),
            "glossary": getattr(t, "glossary", None) or [],
            "context": [" ".join(c.split()) for c in ctx[-20:]],
        }
        if model_path:
            parts["model_path"] = model_path
            parts["managed"] = bool(getattr(t, "managed", False))
        instance_id = cls._instance_id(t)
        if instance_id:
            # Task 3.1: named provider-instance identity scopes the cache,
            # so two instances with the same backend type/model/endpoint but
            # different names/options/credentials never collide.
            parts["key_version"] = 3
            parts["instance"] = {
                "id": instance_id,
                "type": str(getattr(t, "provider_instance_type", "") or ""),
                "fingerprint": str(
                    getattr(t, "provider_instance_fingerprint", "") or ""),
            }
        has_extra = bool(
            parts["system_prompt"] or parts["prompt_template"]
            or parts["endpoint"] or parts["game_context"]
            or parts["glossary"] or parts["context"] or model_path
            or instance_id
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
        """Call one provider with bounded retries/backoff. Returns."""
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
        memory_hit = self._memory_lookup(text, src, dst)
        if memory_hit is not None:
            result = TranslateResult(memory_hit, "memory")
            attempt = TranslationAttempt("memory", True, _ms(t0))
            return ChainResult(result, errors, [attempt], _ms(t0), [result])
        if not self.translators:
            return ChainResult(None, ["no translators configured"], [], _ms(t0))
        for t in self.translators:
            name = getattr(t, "name", type(t).__name__)
            label = self._provider_label(t)
            health_key = self._health_key(t)
            ckey = self._cache_provider(t, context)
            a0 = time.perf_counter()
            hit = self._cached(ckey, text, src, dst)
            if hit is not None:
                cached = TranslateResult(hit, label)
                attempts.append(TranslationAttempt(name, True, _ms(a0)))
                return ChainResult(cached, errors, attempts, _ms(t0), [cached])
            is_open, remaining = self._circuit_open(health_key)
            if is_open:
                msg = f"circuit open (retry in {remaining:.1f}s)"
                attempts.append(TranslationAttempt(name, False, _ms(a0), msg))
                errors.append(f"{name}: {msg}")
                continue
            res, err = self._call_translator(t, name, health_key, text, src, dst, context)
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
        """Run every engine concurrently."""
        errors: list[str] = []
        attempts: list[TranslationAttempt] = []
        results: list[TranslateResult] = []
        t0 = time.perf_counter()
        if not text.strip():
            return ChainResult(TranslateResult("", "none"), [], [], 0)
        if src == dst:
            r = TranslateResult(text, "passthrough")
            return ChainResult(r, [], [], 0, [r])
        memory_hit = self._memory_lookup(text, src, dst)
        if memory_hit is not None:
            r = TranslateResult(memory_hit, "memory")
            attempt = TranslationAttempt("memory", True, _ms(t0))
            return ChainResult(r, [], [attempt], _ms(t0), [r])
        if not self.translators:
            return ChainResult(None, ["no translators configured"], [], _ms(t0))

        out_q: queue.Queue = queue.Queue()
        pending: dict[int, str] = {}
        abort = threading.Event()
        done: set[int] = set()
        total = len(self.translators)
        deadline = self._clock() + timeout if timeout is not None else None

        def _one(idx: int, t: Translator, name: str, health_key: str,
                 a0: float, ckey: str) -> None:
            try:
                if abort.is_set():
                    return
                open_now, remaining = self._circuit_open(health_key)
                if open_now:
                    if not abort.is_set():
                        out_q.put((idx, False, _ms(a0), None,
                                   f"circuit open (retry in {remaining:.1f}s)"))
                    return
                res, err = self._call_translator(
                    t, name, health_key, text, src, dst, context, abort=abort)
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
            health_key = self._health_key(t)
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
                    target=_one, args=(idx, t, name, health_key, a0, ckey),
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

    @staticmethod
    def _instance_fingerprint(instance: ProviderConfig) -> str:
        keys = [str(k) for k in (instance.keys or []) if str(k)]
        payload = {
            "name": instance.name,
            "type": instance.type,
            "enabled": bool(instance.enabled),
            "endpoint": instance.endpoint,
            "model": instance.model,
            "keys_digest": (hashlib.sha256("\n".join(keys).encode("utf-8")).hexdigest()
                            if keys else ""),
            "options": _json_safe(instance.options or {}),
            "extra": _json_safe(instance.extra or {}),
        }
        encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":"), default=str)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]

    @classmethod
    def _stamp_provider(cls, translator: Translator,
                        instance: ProviderConfig) -> Translator:
        # Only non-secret identity metadata is attached to the runtime object.
        fingerprint = cls._instance_fingerprint(instance)
        translator.provider_instance_id = instance.name
        translator.provider_instance_name = instance.name
        translator.provider_instance_type = instance.type
        translator.provider_instance_fingerprint = fingerprint
        translator.instance_id = instance.name
        translator.instance_name = instance.name
        return translator

    @staticmethod
    def _opt_float(options: dict, key: str, default: float) -> float:
        if key not in options or options.get(key) in (None, ""):
            return default
        try:
            return float(options.get(key))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _opt_int(options: dict, key: str, default: int) -> int:
        if key not in options or options.get(key) in (None, ""):
            return default
        try:
            return int(float(options.get(key)))
        except (TypeError, ValueError):
            return default

    @classmethod
    def _build_translator_for_instance(
        cls,
        instance: ProviderConfig,
        *,
        ollama_host: str = "http://127.0.0.1:11434",
        ollama_model: str = "",
        ollama_num_predict: int = 512,
        llamacpp_managed: bool = True,
        llamacpp_binary: str = "",
        llamacpp_host: str = "http://127.0.0.1:8080",
        llamacpp_model_path: str = "",
        llamacpp_model: str = "",
        llamacpp_gpu_layers: int = -1,
        llamacpp_ctx_size: int = 4096,
        llamacpp_threads: int = 0,
        deepl_key: str = "",
        openai_endpoint: str = "",
        openai_key: str = "",
        openai_model: str = "",
        libre_host: str = "",
        lingva_host: str = "",
        llm_system_prompt: str = "",
        game_context: str = "",
        glossary: list[dict] | None = None,
        enabled_plugins: list[str] | None = None,
    ) -> Translator | None:
        from .argos import ArgosTranslator
        from .bing import BingFreeTranslator
        from .deepl import DeepLTranslator
        from .google import GoogleFreeTranslator
        from .libre import LibreTranslator
        from .lingva import LingvaTranslator
        from .llamacpp import LlamaCppTranslator
        from .mymemory import MyMemoryTranslator
        from .ollama import (
            OllamaGenericTranslator,
            OllamaMilmmtTranslator,
            OllamaTranslateGemmaTranslator,
            is_translategemma,
        )
        from .openai_compat import OpenAICompatTranslator

        options = dict(instance.options or {})
        ptype = str(instance.type or "").strip()
        low = ptype.lower()
        if low.startswith("ollama:"):
            suffix = ptype.split(":", 1)[1].strip()
            ptype, low = "ollama", "ollama"
            if suffix and not instance.model:
                instance = instance.clone()
                instance.model = suffix
        elif low.startswith(("llm:", "openai-compat:")):
            suffix = ptype.split(":", 1)[1].strip()
            ptype, low = "openai-compat", "openai-compat"
            if suffix and not instance.model:
                instance = instance.clone()
                instance.model = suffix

        keys = [str(k) for k in (instance.keys or []) if str(k)]
        option_key = options.get("api_key") or options.get("key") or ""

        def resolve_system_prompt() -> str:
            if "system_prompt" in options:
                return str(options.get("system_prompt") or "")
            return str(llm_system_prompt or "")

        if "game_context" in options and options.get("game_context") is not None:
            inst_context = str(options.get("game_context") or "").strip()
        else:
            inst_context = game_context
        if "glossary" in options and isinstance(options.get("glossary"), list):
            inst_glossary = list(options.get("glossary") or [])
        else:
            inst_glossary = glossary
        prompt_template = str(options.get("prompt_template") or "")

        if low == "google":
            t: Translator = GoogleFreeTranslator(
                timeout=cls._opt_float(options, "timeout", 15.0))
        elif low == "bing":
            t = BingFreeTranslator(
                timeout=cls._opt_float(options, "timeout", 15.0))
        elif low == "mymemory":
            t = MyMemoryTranslator(
                timeout=cls._opt_float(options, "timeout", 15.0),
                email=str(options.get("email") or ""))
        elif low in ("ollama", "ollama-generic", "ollama-milmmt",
                     "milmmt", "ollama-translategemma", "translategemma"):
            host = (instance.endpoint.strip() or str(ollama_host or "")
                    or "http://127.0.0.1:11434")
            num_predict = max(64, cls._opt_int(
                options, "num_predict", int(ollama_num_predict or 512)))
            base_model = (instance.model.strip()
                          or str(ollama_model or "").strip())
            timeout = cls._opt_float(options, "timeout", 120.0)
            if low == "ollama":
                if is_translategemma(base_model):
                    t = OllamaTranslateGemmaTranslator(
                        host=host, model=base_model,
                        num_predict=num_predict, timeout=timeout)
                else:
                    t = OllamaGenericTranslator(
                        host=host, model=base_model, num_predict=num_predict,
                        timeout=timeout, system_prompt=resolve_system_prompt(),
                        game_context=inst_context, glossary=inst_glossary)
            elif low in ("ollama-milmmt", "milmmt"):
                t = OllamaMilmmtTranslator(
                    host=host, model=base_model or "milmmt-46-1b",
                    num_predict=num_predict, timeout=timeout)
            elif low in ("ollama-translategemma", "translategemma"):
                model = (base_model if is_translategemma(base_model)
                         else "translategemma:4b")
                t = OllamaTranslateGemmaTranslator(
                    host=host, model=model, num_predict=num_predict,
                    timeout=timeout)
            else:
                t = OllamaGenericTranslator(
                    host=host, model=base_model or "qwen2.5:7b",
                    num_predict=num_predict, timeout=timeout,
                    system_prompt=resolve_system_prompt(),
                    game_context=inst_context, glossary=inst_glossary)
        elif low == "llamacpp":
            managed_opt = options.get("managed", llamacpp_managed)
            if isinstance(managed_opt, str):
                managed_val = managed_opt.strip().lower() not in ("0", "false", "no", "off", "")
            else:
                managed_val = bool(managed_opt)
            binary = str(options.get("binary") or llamacpp_binary or "").strip()
            model_path = str(options.get("model_path") or llamacpp_model_path or "").strip()
            endpoint = (instance.endpoint.strip() or str(llamacpp_host or "")
                        or "http://127.0.0.1:8080")
            model = (instance.model.strip() or str(llamacpp_model or "").strip())
            t = LlamaCppTranslator(
                managed=managed_val,
                model_path=model_path,
                binary=binary,
                endpoint=endpoint,
                model=model,
                gpu_layers=cls._opt_int(options, "gpu_layers", int(llamacpp_gpu_layers)),
                ctx_size=max(512, cls._opt_int(options, "ctx_size", int(llamacpp_ctx_size or 4096))),
                threads=max(0, cls._opt_int(options, "threads", int(llamacpp_threads or 0))),
                temperature=cls._opt_float(options, "temperature", 0.0),
                max_tokens=cls._opt_int(options, "max_tokens", 512),
                timeout=cls._opt_float(options, "timeout", 120.0),
                system_prompt=resolve_system_prompt(),
                prompt_template=prompt_template,
                game_context=inst_context,
                glossary=inst_glossary,
            )
        elif low == "deepl":
            key = keys[0] if keys else (str(option_key) or str(deepl_key or ""))
            free_opt = None
            if "free" in options:
                free_opt = bool(options.get("free"))
            t = DeepLTranslator(
                api_key=key, free=free_opt,
                timeout=cls._opt_float(options, "timeout", 15.0))
        elif low == "lingva":
            host = (instance.endpoint.strip() or str(lingva_host or "")
                    or "https://lingva.ml")
            t = LingvaTranslator(
                host=host, timeout=cls._opt_float(options, "timeout", 15.0))
        elif low == "libre":
            host = (instance.endpoint.strip() or str(libre_host or "")
                    or "http://127.0.0.1:5000")
            key = keys[0] if keys else str(option_key or "")
            t = LibreTranslator(
                host=host, api_key=key,
                timeout=cls._opt_float(options, "timeout", 20.0))
        elif low == "openai-compat":
            endpoint = (instance.endpoint.strip() or str(openai_endpoint or "")
                        or "https://api.openai.com/v1")
            model = (instance.model.strip()
                     or str(openai_model or "").strip())
            all_keys = keys or ([str(openai_key)] if openai_key else [])
            if not all_keys and option_key:
                all_keys = [str(option_key)]
            t = OpenAICompatTranslator(
                keys=all_keys,
                endpoint=endpoint,
                model=model,
                timeout=cls._opt_float(options, "timeout", 60.0),
                temperature=cls._opt_float(options, "temperature", 0.0),
                max_tokens=cls._opt_int(options, "max_tokens", 1024),
                system_prompt=resolve_system_prompt(),
                prompt_template=prompt_template,
                game_context=inst_context,
                glossary=inst_glossary,
            )
        elif low == "argos":
            source_fallback = str(
                options.get("source_lang")
                or options.get("source")
                or instance.model
                or "").strip()
            t = ArgosTranslator(source_lang=source_fallback)
        elif low.startswith("plugin:"):
            from ..plugins import build_plugin_translator
            t = build_plugin_translator(
                instance, enabled_plugins=enabled_plugins)
        else:
            t = UnsupportedProviderTranslator(
                instance.name, instance.type or "missing type")
        return cls._stamp_provider(t, instance)

    @staticmethod
    def _build_cache(use_cache: bool, cache_dir: Path | None):
        if not use_cache:
            return None
        try:
            from .cache import TranslationCache
            base = cache_dir or (
                Path(os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache"))
                / "crescent"
            )
            return TranslationCache(base)
        except Exception:
            return None

    @classmethod
    def from_providers(
        cls,
        providers: list,
        *,
        ollama_host: str = "http://127.0.0.1:11434",
        ollama_model: str = "",
        ollama_num_predict: int = 512,
        llamacpp_managed: bool = True,
        llamacpp_binary: str = "",
        llamacpp_host: str = "http://127.0.0.1:8080",
        llamacpp_model_path: str = "",
        llamacpp_model: str = "",
        llamacpp_gpu_layers: int = -1,
        llamacpp_ctx_size: int = 4096,
        llamacpp_threads: int = 0,
        deepl_key: str = "",
        openai_endpoint: str = "",
        openai_key: str = "",
        openai_model: str = "",
        libre_host: str = "",
        lingva_host: str = "",
        llm_system_prompt: str = "",
        game_context: str = "",
        glossary: list[dict] | None = None,
        enabled_plugins: list[str] | None = None,
        use_cache: bool = True,
        request_interval: float = 0.0,
        cache_dir: Path | None = None,
        cache=None,
        translation_memory=_AUTO_TM,
        tm=None,
        memory=None,
    ) -> TranslatorChain:
        """Build a chain from named, ordered provider instances.

        Empty/no configured instances preserve the legacy default-Google
        contract. A non-empty list whose instances are all disabled yields an
        explicit empty chain. Unknown
        instance types become per-instance error placeholders so other
        providers keep working. Plugin provider types resolve only ids in the
        explicit ``enabled_plugins`` opt-in list; disabled/unknown plugins are
        never imported and become non-retryable error placeholders.
        """
        normalized = normalize_provider_instances(providers, warnings=[])
        if not normalized:
            normalized = [ProviderConfig(name="google", type="google", enabled=True)]
        enabled = [p for p in normalized if p.enabled]
        items: list[Translator] = []
        for instance in enabled:
            translator = cls._build_translator_for_instance(
                instance,
                ollama_host=ollama_host,
                ollama_model=ollama_model,
                ollama_num_predict=ollama_num_predict,
                llamacpp_managed=llamacpp_managed,
                llamacpp_binary=llamacpp_binary,
                llamacpp_host=llamacpp_host,
                llamacpp_model_path=llamacpp_model_path,
                llamacpp_model=llamacpp_model,
                llamacpp_gpu_layers=llamacpp_gpu_layers,
                llamacpp_ctx_size=llamacpp_ctx_size,
                llamacpp_threads=llamacpp_threads,
                deepl_key=deepl_key,
                openai_endpoint=openai_endpoint,
                openai_key=openai_key,
                openai_model=openai_model,
                libre_host=libre_host,
                lingva_host=lingva_host,
                llm_system_prompt=llm_system_prompt,
                game_context=game_context,
                glossary=glossary,
                enabled_plugins=enabled_plugins,
            )
            if translator is not None:
                items.append(translator)
        if cache is None:
            cache = cls._build_cache(use_cache, cache_dir)
        return cls(items, cache=cache, use_cache=use_cache,
                   request_interval=request_interval,
                   translation_memory=translation_memory, tm=tm, memory=memory)

    @classmethod
    def from_names(cls, names: list[str], *, ollama_host: str = "http://127.0.0.1:11434",
                   ollama_model: str = "", ollama_num_predict: int = 512,
                   llamacpp_managed: bool = True, llamacpp_binary: str = "",
                   llamacpp_host: str = "http://127.0.0.1:8080",
                   llamacpp_model_path: str = "", llamacpp_model: str = "",
                   llamacpp_gpu_layers: int = -1, llamacpp_ctx_size: int = 4096,
                   llamacpp_threads: int = 0,
                   deepl_key: str = "",
                   openai_endpoint: str = "", openai_key: str = "",
                   openai_model: str = "", libre_host: str = "", lingva_host: str = "",
                   llm_system_prompt: str = "",
                   game_context: str = "",
                   glossary: list[dict] | None = None,
                   enabled_plugins: list[str] | None = None,
                   use_cache: bool = True,
                   request_interval: float = 0.0,
                   cache_dir: Path | None = None,
                   cache=None,
                   translation_memory=_AUTO_TM,
                   tm=None,
                   memory=None) -> TranslatorChain:
        """Legacy name-list constructor retained for callers and tests."""
        flat = {
            "ollama_host": ollama_host,
            "ollama_model": ollama_model,
            "ollama_num_predict": ollama_num_predict,
            "llamacpp_managed": llamacpp_managed,
            "llamacpp_binary": llamacpp_binary,
            "llamacpp_host": llamacpp_host,
            "llamacpp_model_path": llamacpp_model_path,
            "llamacpp_model": llamacpp_model,
            "llamacpp_gpu_layers": llamacpp_gpu_layers,
            "llamacpp_ctx_size": llamacpp_ctx_size,
            "llamacpp_threads": llamacpp_threads,
            "deepl_api_key": deepl_key,
            "openai_endpoint": openai_endpoint,
            "openai_api_key": openai_key,
            "openai_model": openai_model,
            "libre_host": libre_host,
            "lingva_host": lingva_host,
            "llm_system_prompt": llm_system_prompt,
        }
        items: list[Translator] = []
        for raw_name in names or []:
            n = str(raw_name or "").strip()
            if not n:
                continue
            instance = _legacy_provider_instance_for_name(
                n, [n], flat, warnings=None)
            itype_low = str(instance.type or "").strip().lower()
            if (itype_low not in _PROVIDER_KNOWN_TYPES
                    and not itype_low.startswith("plugin:")):
                continue
            translator = cls._build_translator_for_instance(
                instance,
                ollama_host=ollama_host,
                ollama_model=ollama_model,
                ollama_num_predict=ollama_num_predict,
                llamacpp_managed=llamacpp_managed,
                llamacpp_binary=llamacpp_binary,
                llamacpp_host=llamacpp_host,
                llamacpp_model_path=llamacpp_model_path,
                llamacpp_model=llamacpp_model,
                llamacpp_gpu_layers=llamacpp_gpu_layers,
                llamacpp_ctx_size=llamacpp_ctx_size,
                llamacpp_threads=llamacpp_threads,
                deepl_key=deepl_key,
                openai_endpoint=openai_endpoint,
                openai_key=openai_key,
                openai_model=openai_model,
                libre_host=libre_host,
                lingva_host=lingva_host,
                llm_system_prompt=llm_system_prompt,
                game_context=game_context,
                glossary=glossary,
                enabled_plugins=enabled_plugins,
            )
            if translator is not None:
                items.append(translator)
        if not items:
            default_instance = ProviderConfig(name="google", type="google", enabled=True)
            translator = cls._build_translator_for_instance(
                default_instance,
                ollama_host=ollama_host,
                ollama_model=ollama_model,
                ollama_num_predict=ollama_num_predict,
                llamacpp_managed=llamacpp_managed,
                llamacpp_binary=llamacpp_binary,
                llamacpp_host=llamacpp_host,
                llamacpp_model_path=llamacpp_model_path,
                llamacpp_model=llamacpp_model,
                llamacpp_gpu_layers=llamacpp_gpu_layers,
                llamacpp_ctx_size=llamacpp_ctx_size,
                llamacpp_threads=llamacpp_threads,
                deepl_key=deepl_key,
                openai_endpoint=openai_endpoint,
                openai_key=openai_key,
                openai_model=openai_model,
                libre_host=libre_host,
                lingva_host=lingva_host,
                llm_system_prompt=llm_system_prompt,
                game_context=game_context,
                glossary=glossary,
                enabled_plugins=enabled_plugins,
            )
            if translator is not None:
                items = [translator]
        if cache is None:
            cache = cls._build_cache(use_cache, cache_dir)
        return cls(items, cache=cache, use_cache=use_cache,
                   request_interval=request_interval,
                   translation_memory=translation_memory, tm=tm, memory=memory)
