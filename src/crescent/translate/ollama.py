"""Ollama translators — background-only, never manages install/pull.

Only calls GET /api/tags (probe) and POST /api/generate.
Errors are surfaced as TranslateError with actionable text.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from ..languages import TRANSLATEGEMMA_LANG as _TG_LANG
from .base import (
    TranslateError,
    TranslateResult,
    Translator,
    error_from_http,
    validate_http_url,
)


def format_glossary_hint(glossary: list[dict] | None = None,
                         game_context: str = "") -> str:
    """Optional generic context/glossary block for LLM game translation."""
    parts: list[str] = []
    ctx = (game_context or "").strip()
    if ctx:
        parts.append(f"Context:\n{ctx}" if "\n" in ctx else f"Context: {ctx}")
    entries: list[str] = []
    for item in (glossary or []):
        if not isinstance(item, dict):
            continue
        src = str(item.get("src", "") or "").strip()
        dst = str(item.get("dst", "") or "").strip()
        if src and dst:
            note = str(item.get("note", "") or "").strip()
            entries.append(f"{src} -> {dst}" + (f" ({note})" if note else ""))
    if entries:
        parts.append("Glossary (keep these terms/names consistent):\n" + "\n".join(entries[:40]))
    return ("\n".join(parts) + "\n") if parts else ""


def build_milmmt_prompt(text: str, src: str = "Japanese", dst: str = "English",
                        context: list[str] | None = None) -> str:
    """MiLMMT prompt. Previous lines are prepended as context only when given."""
    if (src or "").strip().lower() in ("", "auto"):
        body = f"Detect the source language and translate this to {dst}:\n"
        if context:
            body += "Previous lines:\n" + "\n".join(context[-5:]) + "\n"
        return body + f"Text: {text}\n{dst}:"
    body = f"Translate this from {src} to {dst}:\n"
    if context:
        body += "Previous lines:\n" + "\n".join(context[-5:]) + "\n"
    return body + f"{src}: {text}\n{dst}:"


def build_translategemma_prompt(text: str, src: str = "Japanese",
                                dst: str = "English") -> str:
    """TranslateGemma's official prompt template.

    The model is SFT/RL-tuned on exactly this shape; the two blank lines
    before the text are part of the spec (wrong formats fall back into
    chat behavior: multiple candidates, commentary). No context slot
    exists in the official template, so previous lines are not supported
    here — unlike the milmmt/generic prompts. Auto source detection is not
    supported by the official template; callers fall back to another engine.
    """
    if (src or "").strip().lower() in ("", "auto"):
        raise TranslateError(
            "translategemma needs an explicit source language — Auto detection "
            "is not supported by its official prompt template; pick a source "
            "language or use the ollama-generic/other provider")
    if src not in _TG_LANG or dst not in _TG_LANG:
        missing = src if src not in _TG_LANG else dst
        raise TranslateError(
            f"no TranslateGemma code for {missing!r} — extend languages.py "
            f"or use the ollama-generic provider")
    s, d = _TG_LANG[src], _TG_LANG[dst]
    return (f"You are a professional {src} ({s}) to {dst} ({d}) translator. "
            f"Your goal is to accurately convey the meaning and nuances of "
            f"the original {src} text while adhering to {dst} grammar, "
            f"vocabulary, and cultural sensitivities.\n"
            f"Produce only the {dst} translation, without any additional "
            f"explanations or commentary. Please translate the following "
            f"{src} text into {dst}:\n\n\n{text}")


def is_translategemma(model: str) -> bool:
    """True when an Ollama model name is a TranslateGemma release
    (translategemma, translategemma:4b/12b/27b, hf.co/... variants)."""
    return "translategemma" in str(model or "").lower()


def _post_generate(host: str, model: str, prompt: str, num_predict: int, timeout: float, dst: str = "English") -> str:
    if not model:
        raise TranslateError(
            "no ollama model selected — pick one in Settings → Translation → "
            "Ollama (or `ollama pull <model>`)")
    safe_host = validate_http_url(host, label="ollama host").rstrip("/")
    url = safe_host + "/api/generate"
    body = json.dumps({"model": model, "prompt": prompt, "stream": False,
                       "options": {"temperature": 0, "num_predict": num_predict}}).encode()
    try:
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # HTTPError subclasses OSError, so handle HTTP status codes BEFORE
        # connection errors or a 404 model-not-found is misreported as daemon down.
        detail = ""
        try:
            detail = e.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        if e.code == 404 or "not found" in (str(e) + detail).lower():
            raise TranslateError(
                f"ollama model not found '{model}'. Install it yourself, e.g. `ollama pull {model}`, then `curl {host}/api/tags`",
                retryable=False, status=404) from e
        raise error_from_http(
            e, "ollama", f"ollama request failed (HTTP {e.code}): {detail or e}") from e
    except OSError as e:
        raise TranslateError(
            f"ollama daemon down at {host} ({e}). Start it yourself: `ollama serve`",
            retryable=True) from e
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
                 model: str = "qwen2.5:7b", num_predict: int = 512, timeout: float = 120.0,
                 system_prompt: str = "", game_context: str = "",
                 glossary: list[dict] | None = None):
        self.host = host
        self.model = model
        self.num_predict = num_predict
        self.timeout = timeout
        self.system_prompt = (system_prompt or "").strip()
        self.game_context = (game_context or "").strip()
        self.glossary = list(glossary or [])

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        ctx = ""
        if context:
            ctx = "Previous lines for context:\n" + "\n".join(context[-5:]) + "\n"
        hint = format_glossary_hint(self.glossary, self.game_context)
        is_auto = (src or "").strip().lower() in ("", "auto")
        if self.system_prompt:
            lead = self.system_prompt
        elif is_auto:
            lead = (
                f"You are a game translator. Detect the source language and translate "
                f"the line to {dst}. Return translation only."
            )
        else:
            lead = f"You are a game translator. Translate {src} to {dst}. Return translation only."
        source_prefix = "Text" if is_auto else src
        prompt = f"{lead}\n{hint}{ctx}{source_prefix}: {text}\n{dst}:"
        out = _post_generate(self.host, self.model, prompt, self.num_predict, self.timeout, dst)
        if not out:
            raise TranslateError("ollama-generic: empty response")
        return TranslateResult(out, f"{self.name}:{self.model}")


class OllamaTranslateGemmaTranslator(Translator):
    """Google's TranslateGemma via Ollama, using its official prompt.

    Selected automatically by TranslatorChain.from_names when the
    configured ollama model is a translategemma release; also available
    explicitly as the "ollama-translategemma" provider id. Context lines
    are ignored: the official template has no context slot.
    """
    name = "ollama-translategemma"

    def __init__(self, host: str = "http://127.0.0.1:11434",
                 model: str = "translategemma:4b", num_predict: int = 512, timeout: float = 120.0):
        self.host = host
        self.model = model
        self.num_predict = num_predict
        self.timeout = timeout

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        out = _post_generate(self.host, self.model,
                             build_translategemma_prompt(text, src, dst),
                             self.num_predict, self.timeout, dst)
        if not out:
            raise TranslateError("ollama-translategemma: empty response")
        return TranslateResult(out, f"{self.name}:{self.model}")
