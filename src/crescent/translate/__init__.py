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
from .llamacpp import (
    LlamaCppTranslator,
    LlamaServerConfig,
    LlamaServerManager,
    find_llama_server,
    get_default_manager,
    stop_default_manager,
)
from .mymemory import MyMemoryTranslator
from .ollama import (
    OllamaGenericTranslator,
    OllamaMilmmtTranslator,
    OllamaTranslateGemmaTranslator,
    build_milmmt_prompt,
    build_translategemma_prompt,
    is_translategemma,
)
from .openai_compat import PRESETS, OpenAICompatTranslator, list_openai_models

__all__ = [
    "PRESETS",
    "BingFreeTranslator",
    "DeepLTranslator",
    "GoogleFreeTranslator",
    "LibreTranslator",
    "LingvaTranslator",
    "LlamaCppTranslator",
    "LlamaServerConfig",
    "LlamaServerManager",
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
    "find_llama_server",
    "get_default_manager",
    "is_translategemma",
    "list_openai_models",
    "stop_default_manager",
]
