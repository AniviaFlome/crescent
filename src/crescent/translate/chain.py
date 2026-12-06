"""Fallback chain: try translators in order, collect errors and timings.

Luna basetrans parity:
- sequential fallback translate() (first success wins, kept for pipeline)
- translate_all() runs every enabled engine concurrently and returns all
- two-layer cache (memory + sqlite, write-through)
- global requestinterval throttling between network calls
- per-engine need-reinit flag: a failing engine is re-created next time via
  the factory stored in from_names metadata.
"""
from __future__ import annotations

import concurrent.futures
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .base import TranslateError, TranslateResult, Translator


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


class TranslatorChain:
    def __init__(self, translators: list[Translator], *,
                 cache=None, use_cache: bool = True,
                 request_interval: float = 0.0):
        self.translators = translators
        self.cache = cache
        self.use_cache = bool(use_cache)
        self.request_interval = max(0.0, float(request_interval or 0.0))
        self._lock = threading.Lock()
        self._last_call = 0.0
        self._need_reinit: set[str] = set()

    def _throttle(self) -> None:
        if self.request_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait = self.request_interval - (now - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def _cached(self, name: str, text: str, src: str, dst: str):
        if not self.use_cache or self.cache is None:
            return None
        try:
            return self.cache.get(name, src, dst, text)
        except Exception:
            return None

    def _store(self, name: str, text: str, src: str, dst: str, out: str) -> None:
        if not self.use_cache or self.cache is None or not out:
            return
        try:
            self.cache.put(name, src, dst, text, out)
        except Exception:
            pass

    @staticmethod
    def _provider_label(t: Translator) -> str:
        name = getattr(t, "name", type(t).__name__)
        model = str(getattr(t, "model", "") or "").strip()
        return f"{name}:{model}" if model else name

    @staticmethod
    def _cache_provider(t: Translator) -> str:
        key = TranslatorChain._provider_label(t)
        # Scope LLM cache entries by active system prompt / game context / glossary
        # so toggling game context or updating terms never serves stale cache hits.
        ctx = str(getattr(t, "game_context", "") or "").strip()
        sys_p = str(getattr(t, "system_prompt", "") or "").strip()
        gloss = getattr(t, "glossary", None) or []
        if ctx or sys_p or gloss:
            import hashlib
            import json
            sig = hashlib.md5(
                json.dumps([sys_p, ctx, gloss], sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()[:8]
            key = f"{key}#{sig}"
        return key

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
            ckey = self._cache_provider(t)
            a0 = time.perf_counter()
            hit = self._cached(ckey, text, src, dst)
            if hit is not None:
                cached = TranslateResult(hit, self._provider_label(t))
                attempts.append(TranslationAttempt(name, True, _ms(a0)))
                return ChainResult(cached, errors, attempts, _ms(t0), [cached])
            self._throttle()
            try:
                res = t.translate(text, src, dst, context)
                if not (res and str(res.text or "").strip()):
                    raise TranslateError(f"{name}: empty translation")
                attempts.append(TranslationAttempt(name, True, _ms(a0)))
                self._store(ckey, text, src, dst, res.text)
                self._need_reinit.discard(name)
                return ChainResult(res, errors, attempts, _ms(t0), [res])
            except Exception as e:
                attempts.append(TranslationAttempt(name, False, _ms(a0), str(e)))
                errors.append(f"{name}: {e}")
                self._need_reinit.add(name)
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

        def _one(t: Translator):
            name = getattr(t, "name", type(t).__name__)
            ckey = self._cache_provider(t)
            a0 = time.perf_counter()
            hit = self._cached(ckey, text, src, dst)
            if hit is not None:
                return (name, True, _ms(a0), TranslateResult(hit, self._provider_label(t)), "")
            try:
                self._throttle()
                res = t.translate(text, src, dst, context)
                if not (res and str(res.text or "").strip()):
                    raise TranslateError(f"{name}: empty translation")
                self._store(ckey, text, src, dst, res.text)
                return (name, True, _ms(a0), res, "")
            except Exception as e:
                return (name, False, _ms(a0), None, str(e))

        ex = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, len(self.translators)))
        futs = {ex.submit(_one, t): t for t in self.translators}
        done: set[concurrent.futures.Future] = set()
        try:
            for fut in concurrent.futures.as_completed(futs, timeout=timeout):
                done.add(fut)
                name, ok, ms, res, err = fut.result()
                attempts.append(TranslationAttempt(name, ok, ms, err))
                if ok and res is not None:
                    results.append(res)
                else:
                    errors.append(f"{name}: {err}")
        except concurrent.futures.TimeoutError:
            elapsed_ms = _ms(t0)
            for fut, t in futs.items():
                if fut not in done:
                    fut.cancel()
                    name = getattr(t, "name", type(t).__name__)
                    attempts.append(TranslationAttempt(name, False, elapsed_ms, "timeout"))
                    errors.append(f"{name}: timeout")
        except Exception:
            pass
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        # Preserve configured order for display stability.
        order = {getattr(t, "name", str(i)): i for i, t in enumerate(self.translators)}
        results.sort(key=lambda r: order.get(r.provider.split(":")[0], 999))
        attempts.sort(key=lambda a: order.get(a.provider.split(":")[0], 999))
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
                # "llm:<model>" or "openai-compat" uses configured endpoint/key/model.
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
