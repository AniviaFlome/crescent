"""Ollama translators — background-only, never manages install/pull.

Only calls GET /api/tags (probe) and POST /api/generate.
Errors are surfaced as TranslateError with actionable text.
"""
from __future__ import annotations

import json
import urllib.request

from .base import TranslateError, TranslateResult, Translator


def build_milmmt_prompt(text: str, src: str = "Japanese", dst: str = "English",
                        context: list[str] | None = None) -> str:
    """MiLMMT prompt. Previous lines are prepended as context only when given."""
    body = f"Translate this from {src} to {dst}:\n"
    if context:
        body += f"Previous lines:\n" + "\n".join(context[-5:]) + "\n"
    return body + f"{src}: {text}\n{dst}:"


def _post_generate(host: str, model: str, prompt: str, num_predict: int, timeout: float, dst: str = "English") -> str:
    url = host.rstrip("/") + "/api/generate"
    body = json.dumps({"model": model, "prompt": prompt, "stream": False,
                       "options": {"temperature": 0, "num_predict": num_predict}}).encode()
    try:
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except OSError as e:
        raise TranslateError(
            f"ollama daemon down at {host} ({e}). Start it yourself: `ollama serve`") from e
    except Exception as e:
        msg = str(e)
        if "404" in msg or "not found" in msg.lower():
            raise TranslateError(
                f"ollama model not found '{model}'. Install it yourself, e.g. `ollama pull {model}`, then `curl {host}/api/tags`") from e
        raise TranslateError(f"ollama request failed: {e}") from e
    resp = str(data.get("response", "")).strip()
    # MiLMMT echoes prompt; strip echo if present
    marker = f"{prompt}"
    if resp.startswith(marker):
        resp = resp[len(marker):].strip()
    # common echo pattern: "...English:" prefix
    for prefix in (f"{dst}:", "English:", "Translation:"):
        if resp.startswith(prefix):
            resp = resp[len(prefix):].strip()
    return resp


class OllamaMilmmtTranslator(Translator):
    name = "ollama-milmmt"

    def __init__(self, host: str = "http://127.0.0.1:11434",
                 model: str = "milmmt-46-1b", num_predict: int = 512, timeout: float = 120.0):
        self.host = host
        self.model = model
        self.num_predict = num_predict
        self.timeout = timeout

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        out = _post_generate(self.host, self.model, build_milmmt_prompt(text, src, dst, context),
                             self.num_predict, self.timeout, dst)
        if not out:
            raise TranslateError("ollama-milmmt: empty response")
        return TranslateResult(out, f"{self.name}:{self.model}")


class OllamaGenericTranslator(Translator):
    """Any other Ollama chat model (qwen, llama, sugoi...)."""
    name = "ollama-generic"

    def __init__(self, host: str = "http://127.0.0.1:11434",
                 model: str = "qwen2.5:7b", num_predict: int = 512, timeout: float = 120.0):
        self.host = host
        self.model = model
        self.num_predict = num_predict
        self.timeout = timeout

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        ctx = ""
        if context:
            ctx = "Previous lines for context:\n" + "\n".join(context[-5:]) + "\n"
        prompt = (f"You are a game translator. Translate {src} to {dst}. "
                  f"Return translation only.\n{ctx}{src}: {text}\n{dst}:")
        out = _post_generate(self.host, self.model, prompt, self.num_predict, self.timeout, dst)
        if not out:
            raise TranslateError("ollama-generic: empty response")
        return TranslateResult(out, f"{self.name}:{self.model}")
