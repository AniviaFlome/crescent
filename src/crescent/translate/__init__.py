"""Translators."""
from __future__ import annotations

from .base import TranslateError, Translator
from .bing import BingFreeTranslator
from .cache import TranslationCache
from .chain import TranslatorChain
from .deepl import DeepLTranslator
from .google import GoogleFreeTranslator
from .libre import LibreTranslator
from .lingva import LingvaTranslator
from .mymemory import MyMemoryTranslator
from .ollama import (OllamaGenericTranslator, OllamaMilmmtTranslator,
                     OllamaTranslateGemmaTranslator,
                     build_milmmt_prompt, build_translategemma_prompt,
                     is_translategemma)
from .openai_compat import PRESETS, OpenAICompatTranslator

__all__ = [
    "PRESETS",
    "BingFreeTranslator",
    "DeepLTranslator",
    "GoogleFreeTranslator",
    "LibreTranslator",
    "LingvaTranslator",
    "MyMemoryTranslator",
    "OllamaGenericTranslator",
    "OllamaMilmmtTranslator",
    "OllamaTranslateGemmaTranslator",
    "OpenAICompatTranslator",
    "TranslateError",
    "TranslationCache",
    "Translator",
    "TranslatorChain",
    "build_milmmt_prompt",
    "build_translategemma_prompt",
    "is_translategemma",
]
