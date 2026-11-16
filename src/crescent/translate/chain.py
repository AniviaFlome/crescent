"""Fallback chain: try translators in order, collect errors and timings."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .base import TranslateResult, Translator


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


class TranslatorChain:
    def __init__(self, translators: list[Translator]):
        self.translators = translators

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> ChainResult:
        errors: list[str] = []
        attempts: list[TranslationAttempt] = []
        t0 = time.perf_counter()
        if not text.strip():
            return ChainResult(TranslateResult("", "none"), [], [], 0)
        for t in self.translators:
            name = getattr(t, "name", type(t).__name__)
            a0 = time.perf_counter()
            try:
                res = t.translate(text, src, dst, context)
                attempts.append(TranslationAttempt(name, True, _ms(a0)))
                return ChainResult(res, errors, attempts, _ms(t0))
            except Exception as e:
                attempts.append(TranslationAttempt(name, False, _ms(a0), str(e)))
                errors.append(f"{name}: {e}")
        return ChainResult(None, errors, attempts, _ms(t0))

    @classmethod
    def from_names(cls, names: list[str], *, ollama_host: str = "http://127.0.0.1:11434",
                   ollama_model: str = "milmmt-46-1b", deepl_key: str = "") -> "TranslatorChain":
        from .deepl import DeepLTranslator
        from .google import GoogleFreeTranslator
        from .ollama import OllamaGenericTranslator, OllamaMilmmtTranslator

        items: list[Translator] = []
        for n in names:
            nl = n.strip().lower()
            if nl in ("ollama-milmmt", "milmmt"):
                items.append(OllamaMilmmtTranslator(host=ollama_host, model=ollama_model))
            elif nl.startswith("ollama:"):
                items.append(OllamaGenericTranslator(host=ollama_host, model=n.split(":", 1)[1]))
            elif nl == "ollama-generic":
                items.append(OllamaGenericTranslator(host=ollama_host))
            elif nl == "google":
                items.append(GoogleFreeTranslator())
            elif nl == "deepl":
                items.append(DeepLTranslator(api_key=deepl_key))
        if not items:
            items = [GoogleFreeTranslator()]
        return cls(items)
