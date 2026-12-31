"""OpenAI-compatible LLM translator.

Endpoint presets, multi-key rotation, streaming-capable non-streaming calls,
context lines, and custom prompt template. Stdlib urllib only.
"""
from __future__ import annotations

import itertools
import json
import urllib.error
import urllib.request

from .base import (
    TranslateError,
    TranslateResult,
    Translator,
    error_from_http,
    validate_http_url,
)
from .llamacpp import strip_think_tags
from .ollama import format_glossary_hint

PRESETS = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "mistral": "https://api.mistral.ai/v1",
    "xai": "https://api.x.ai/v1",
    "moonshot": "https://api.moonshot.cn/v1",
    "zhipu": "https://open.bigmodel.cn/api/paas/v4",
    "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "ollama-openai": "http://127.0.0.1:11434/v1",
    "llamacpp": "http://127.0.0.1:8080/v1",
    "llama-swap": "http://127.0.0.1:8080/v1",
    "lm-studio": "http://127.0.0.1:1234/v1",
    "koboldcpp": "http://127.0.0.1:5001/v1",
    "vllm": "http://127.0.0.1:8000/v1",
    "tabbyapi": "http://127.0.0.1:5000/v1",
}


def list_openai_models(endpoint: str, api_key: str = "",
                       timeout: float = 4.0) -> list[str]:
    """Query ``GET <endpoint>/models`` and return sorted model IDs."""
    safe = validate_http_url(endpoint, label="openai endpoint").rstrip("/")
    if safe.endswith("/models"):
        url = safe
    elif safe.endswith(("/v1", "/v4", "/openai")):
        url = f"{safe}/models"
    else:
        url = f"{safe}/v1/models"
    headers = {"Accept": "application/json"}
    key = str(api_key or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items = data.get("data", []) if isinstance(data, dict) else []
    out: list[str] = []
    for item in items:
        if isinstance(item, dict):
            mid = item.get("id")
            if mid:
                out.append(str(mid))
    return sorted(set(out))


class OpenAICompatTranslator(Translator):
    name = "openai-compat"

    def __init__(self, *, api_key: str = "", keys: list[str] | None = None,
                 endpoint: str = "https://api.openai.com/v1",
                 model: str = "", timeout: float = 60.0,
                 temperature: float = 0.0, max_tokens: int = 1024,
                 system_prompt: str = "", prompt_template: str = "",
                 game_context: str = "", glossary: list[dict] | None = None):
        all_keys = [k for k in [*(keys or []), api_key] if k]
        self.keys = all_keys
        self.endpoint = (endpoint or "").strip().rstrip("/")
        self.model = (model or "").strip()
        self.timeout = timeout
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.system_prompt = system_prompt
        self.prompt_template = prompt_template
        self.game_context = (game_context or "").strip()
        self.glossary = list(glossary or [])
        self._rot = itertools.cycle(all_keys) if all_keys else None

    def _key(self) -> str:
        if self._rot is None:
            return ""
        return next(self._rot)

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        if not self.endpoint:
            raise TranslateError("openai-compat: endpoint is not set")
        safe_endpoint = validate_http_url(self.endpoint, label="openai endpoint").rstrip("/")
        if not self.model:
            raise TranslateError("openai-compat: model is not set")
        ctx = ""
        if context:
            ctx = "\nPrevious lines:\n" + "\n".join(context[-5:])
        hint = format_glossary_hint(self.glossary, self.game_context)
        is_auto = (src or "").strip().lower() in ("", "auto")
        if self.prompt_template:
            try:
                user = self.prompt_template.format(
                    sentence=text, src=src, dst=dst,
                    srclang=src, tgtlang=dst, context=ctx, glossary=hint)
            except (KeyError, IndexError, ValueError) as e:
                raise TranslateError(
                    f"openai-compat: invalid prompt_template: {e}", retryable=False) from e
        elif is_auto:
            prefix = f"{hint}" if hint else ""
            user = (f"{prefix}Detect the source language and translate this game line "
                    f"to {dst}. Return translation only.{ctx}\nText: {text}\n{dst}:")
        else:
            prefix = f"{hint}" if hint else ""
            user = (f"{prefix}Translate this {src} game line to {dst}. "
                    f"Return translation only.{ctx}\n{src}: {text}\n{dst}:")
        if self.system_prompt:
            system = self.system_prompt
        elif is_auto:
            system = (
                f"You are a game translator. Detect the source language and translate "
                f"the line to {dst}. Return the translation only, no explanations.")
        else:
            system = (
                f"You are a game translator. Translate {src} to {dst}. "
                "Return the translation only, no explanations.")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        body = json.dumps(payload).encode()
        last_err: Exception | None = None
        attempts = max(1, len(self.keys))
        for _ in range(attempts):
            key = self._key()
            headers = {"Content-Type": "application/json"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            try:
                req = urllib.request.Request(
                    safe_endpoint + "/chat/completions", data=body, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    data = json.loads(r.read().decode("utf-8"))
                choices = data.get("choices") or []
                content = strip_think_tags(str(
                    ((choices[0].get("message") or {}) if choices else {}).get(
                        "content") or ""))
                if not content:
                    raise TranslateError("openai-compat: empty response")
                return TranslateResult(content, f"{self.name}:{self.model}")
            except TranslateError:
                raise
            except Exception as e:
                last_err = e
                if isinstance(e, urllib.error.HTTPError) and e.code in (400, 401, 403, 404):
                    raise error_from_http(
                        e, "openai-compat", f"openai-compat failed: {e}") from e
                continue
        if isinstance(last_err, urllib.error.HTTPError):
            raise error_from_http(
                last_err, "openai-compat", f"openai-compat failed: {last_err}") from last_err
        raise TranslateError(f"openai-compat failed: {last_err}")
