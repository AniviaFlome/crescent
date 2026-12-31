"""llama.cpp / llama-swap translator backend with optional managed llama-server.

Supports two modes:
- Managed (`managed=True`): launches a local ``llama-server`` subprocess bound
  to ``127.0.0.1`` on an ephemeral port, health-checks ``/health``, reuses it
  across requests when configuration matches, and terminates it on shutdown.
- External (`managed=False`): connects to an already-running ``llama-server``
  or ``llama-swap`` proxy via ``/v1/chat/completions`` (with ``/v1/models``
  discovery when no explicit model ID is configured).

Uses stdlib only; no ``llama-cpp-python`` build dependency is required.
"""
from __future__ import annotations

import atexit
import collections
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .base import (
    TranslateError,
    TranslateResult,
    Translator,
    error_from_http,
    validate_http_url,
)
from .ollama import (
    build_translategemma_prompt,
    format_glossary_hint,
    is_translategemma,
)

_THINK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)


def find_llama_server(binary: str = "") -> str:
    """Resolve an executable ``llama-server`` binary path, or ``""``."""
    raw = str(binary or "").strip()
    if raw:
        expanded = os.path.expanduser(raw)
        if os.sep in raw or (os.altsep and os.altsep in raw) or raw.startswith("~"):
            if os.path.isfile(expanded) and os.access(expanded, os.X_OK):
                return os.path.abspath(expanded)
            return ""
        return shutil.which(raw) or ""
    for candidate in ("llama-server", "llama-cpp-server"):
        found = shutil.which(candidate)
        if found:
            return found
    return ""


def strip_think_tags(text: str) -> str:
    """Strip closed ``<think>...</think>`` blocks emitted by reasoning LLMs."""
    raw = str(text or "").strip()
    if not raw or "<think>" not in raw.lower():
        return raw
    cleaned = _THINK_RE.sub("", raw).strip()
    return cleaned if cleaned else raw


def normalize_v1_endpoint(host: str) -> tuple[str, str]:
    """Validate and return ``(base_url, v1_url)`` for a llama.cpp endpoint."""
    safe = validate_http_url(host, label="llamacpp host").rstrip("/")
    if safe.endswith("/v1"):
        return safe[:-3].rstrip("/"), safe
    return safe, f"{safe}/v1"


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _probe_health(base_url: str, timeout: float = 2.0) -> bool:
    """Return True when ``GET /health`` responds HTTP 200 and is ready."""
    url = f"{base_url.rstrip('/')}/health"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, "status", 200) != 200:
                return False
            body = resp.read().decode("utf-8", errors="ignore").strip()
            if not body:
                return True
            try:
                data = json.loads(body)
            except ValueError:
                return True
            if isinstance(data, dict):
                status = str(data.get("status") or "").strip().lower()
                if status in ("loading model", "loading", "error"):
                    return False
            return True
    except (OSError, ValueError):
        return False


@dataclass(frozen=True)
class LlamaServerConfig:
    """Immutable launch specification for a managed ``llama-server`` process."""

    binary: str = ""
    model_path: str = ""
    ctx_size: int = 4096
    gpu_layers: int = -1
    threads: int = 0


class LlamaServerManager:
    """Thread-safe lifecycle manager for a single managed ``llama-server``."""

    def __init__(self, *, health_poll_interval: float = 0.25):
        self._lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._config: LlamaServerConfig | None = None
        self._endpoint: str = ""
        self._binary: str = ""
        self._error: str = ""
        self._stderr_lines: collections.deque[str] = collections.deque(maxlen=50)
        self._reader: threading.Thread | None = None
        self._health_poll_interval = max(0.01, float(health_poll_interval))

    def _drain_stderr(self, pipe) -> None:
        try:
            for line in iter(pipe.readline, ""):
                text = line.rstrip("\r\n")
                if text:
                    self._stderr_lines.append(text)
        except Exception:
            pass
        finally:
            try:
                pipe.close()
            except Exception:
                pass

    def _stop_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._config = None
        self._endpoint = ""
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=2.0)
                    except Exception:
                        pass
        except Exception:
            pass

    def stop(self) -> None:
        """Stop the managed ``llama-server`` process if running."""
        with self._lock:
            self._stop_locked()
            self._error = ""

    def status(self) -> dict:
        """Return a safe status snapshot for UI / diagnostics."""
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            pid = self._proc.pid if running and self._proc is not None else None
            return {
                "running": running,
                "pid": pid,
                "endpoint": self._endpoint if running else "",
                "model_path": self._config.model_path if self._config else "",
                "binary": self._binary,
                "error": self._error,
                "stderr_tail": list(self._stderr_lines),
            }

    def ensure_running(self, cfg: LlamaServerConfig,
                       startup_timeout: float = 120.0) -> str:
        """Ensure a managed ``llama-server`` matches ``cfg`` and is healthy."""
        with self._lock:
            resolved_bin = find_llama_server(cfg.binary)
            if not resolved_bin:
                msg = (
                    "llama-server binary not found on PATH — install llama.cpp "
                    "or set llama-server binary in Settings → Translation"
                )
                self._error = msg
                raise TranslateError(msg, retryable=False)

            raw_model = str(cfg.model_path or "").strip()
            if not raw_model:
                msg = (
                    "no GGUF model selected — choose a .gguf file in "
                    "Settings → Translation"
                )
                self._error = msg
                raise TranslateError(msg, retryable=False)

            model_path = str(Path(raw_model).expanduser())
            if not Path(model_path).is_file():
                msg = f"GGUF model file not found: {model_path}"
                self._error = msg
                raise TranslateError(msg, retryable=False)

            norm_cfg = LlamaServerConfig(
                binary=resolved_bin,
                model_path=model_path,
                ctx_size=max(512, int(cfg.ctx_size or 4096)),
                gpu_layers=int(cfg.gpu_layers if cfg.gpu_layers is not None else -1),
                threads=max(0, int(cfg.threads or 0)),
            )

            if (self._proc is not None and self._proc.poll() is None
                    and self._config == norm_cfg and self._endpoint):
                return self._endpoint

            self._stop_locked()
            self._stderr_lines.clear()
            self._error = ""
            self._binary = resolved_bin

            port = _pick_free_port()
            endpoint = f"http://127.0.0.1:{port}"
            argv = [
                resolved_bin,
                "-m", model_path,
                "--host", "127.0.0.1",
                "--port", str(port),
                "-c", str(norm_cfg.ctx_size),
                "-ngl", str(norm_cfg.gpu_layers),
                "--no-webui",
            ]
            if norm_cfg.threads > 0:
                argv.extend(["-t", str(norm_cfg.threads)])

            try:
                proc = subprocess.Popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                    errors="replace",
                )
            except OSError as exc:
                msg = f"failed to launch llama-server ({resolved_bin}): {exc}"
                self._error = msg
                raise TranslateError(msg, retryable=False) from exc

            self._proc = proc
            self._config = norm_cfg
            self._endpoint = endpoint
            if proc.stderr is not None:
                reader = threading.Thread(
                    target=self._drain_stderr,
                    args=(proc.stderr,),
                    name="crescent-llamacpp-stderr",
                    daemon=True,
                )
                self._reader = reader
                reader.start()

            deadline = time.monotonic() + max(1.0, float(startup_timeout))
            while True:
                rc = proc.poll()
                if rc is not None:
                    if self._reader is not None:
                        self._reader.join(timeout=0.5)
                    tail = " | ".join(list(self._stderr_lines)[-5:])
                    self._stop_locked()
                    msg = f"llama-server exited early (code {rc})"
                    if tail:
                        msg += f": {tail}"
                    self._error = msg
                    raise TranslateError(msg, retryable=False)
                if _probe_health(endpoint):
                    self._error = ""
                    return endpoint
                if time.monotonic() >= deadline:
                    self._stop_locked()
                    msg = f"llama-server did not become healthy within {startup_timeout:.0f}s"
                    self._error = msg
                    raise TranslateError(msg, retryable=True)
                time.sleep(self._health_poll_interval)


_DEFAULT_MANAGER: LlamaServerManager | None = None
_DEFAULT_MANAGER_LOCK = threading.Lock()


def get_default_manager() -> LlamaServerManager:
    """Return the process-wide default ``LlamaServerManager``."""
    global _DEFAULT_MANAGER
    with _DEFAULT_MANAGER_LOCK:
        if _DEFAULT_MANAGER is None:
            _DEFAULT_MANAGER = LlamaServerManager()
        return _DEFAULT_MANAGER


def stop_default_manager() -> None:
    """Stop the process-wide managed ``llama-server`` if started."""
    with _DEFAULT_MANAGER_LOCK:
        mgr = _DEFAULT_MANAGER
    if mgr is not None:
        try:
            mgr.stop()
        except Exception:
            pass


atexit.register(stop_default_manager)


class LlamaCppTranslator(Translator):
    """Translate via managed ``llama-server`` or external ``llama-server`` / ``llama-swap``."""

    name = "llamacpp"

    def __init__(
        self,
        *,
        managed: bool = True,
        model_path: str = "",
        binary: str = "",
        endpoint: str = "http://127.0.0.1:8080",
        model: str = "",
        gpu_layers: int = -1,
        ctx_size: int = 4096,
        threads: int = 0,
        temperature: float = 0.0,
        max_tokens: int = 512,
        timeout: float = 120.0,
        system_prompt: str = "",
        prompt_template: str = "",
        game_context: str = "",
        glossary: list[dict] | None = None,
        manager: LlamaServerManager | None = None,
    ):
        self.managed = bool(managed)
        self.model_path = str(model_path or "").strip()
        self.binary = str(binary or "").strip()
        self.endpoint = str(endpoint or "http://127.0.0.1:8080").strip()
        self.model = str(model or "").strip()
        self.gpu_layers = int(gpu_layers if gpu_layers is not None else -1)
        self.ctx_size = max(512, int(ctx_size or 4096))
        self.threads = max(0, int(threads or 0))
        self.temperature = float(temperature)
        self.max_tokens = max(16, int(max_tokens or 512))
        self.timeout = float(timeout or 120.0)
        self.system_prompt = str(system_prompt or "").strip()
        self.prompt_template = str(prompt_template or "")
        self.game_context = str(game_context or "").strip()
        self.glossary = list(glossary or [])
        self._manager = manager

    def _resolve_endpoint_and_model(self) -> tuple[str, str, str]:
        """Return ``(v1_url, request_model, display_model)``."""
        if self.managed:
            mgr = self._manager or get_default_manager()
            base_url = mgr.ensure_running(
                LlamaServerConfig(
                    binary=self.binary,
                    model_path=self.model_path,
                    ctx_size=self.ctx_size,
                    gpu_layers=self.gpu_layers,
                    threads=self.threads,
                ),
                startup_timeout=max(30.0, self.timeout),
            )
            display = self.model or Path(self.model_path).name or "local-model"
            return f"{base_url.rstrip('/')}/v1", display, display

        _base_url, v1_url = normalize_v1_endpoint(
            self.endpoint or "http://127.0.0.1:8080")
        req_model = self.model.strip()
        if not req_model:
            from .openai_compat import list_openai_models
            try:
                discovered = list_openai_models(v1_url, timeout=3.0)
            except Exception:
                discovered = []
            req_model = discovered[0] if discovered else "local-model"
        return v1_url, req_model, req_model

    def _build_messages(self, text: str, src: str, dst: str,
                        context: list[str] | None,
                        model_label: str) -> list[dict[str, str]]:
        if (is_translategemma(model_label)
                and not self.system_prompt
                and not self.prompt_template):
            return [{
                "role": "user",
                "content": build_translategemma_prompt(text, src, dst),
            }]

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
            except (KeyError, IndexError, ValueError) as exc:
                raise TranslateError(
                    f"llamacpp: invalid prompt_template: {exc}",
                    retryable=False) from exc
        elif is_auto:
            user = (f"{hint}Detect the source language and translate this game "
                    f"line to {dst}. Return translation only.{ctx}\n"
                    f"Text: {text}\n{dst}:")
        else:
            user = (f"{hint}Translate this {src} game line to {dst}. "
                    f"Return translation only.{ctx}\n"
                    f"{src}: {text}\n{dst}:")
        if self.system_prompt:
            system = self.system_prompt
        elif is_auto:
            system = (
                f"You are a game translator. Detect the source language and "
                f"translate the line to {dst}. Return the translation only, "
                "no explanations.")
        else:
            system = (
                f"You are a game translator. Translate {src} to {dst}. "
                "Return the translation only, no explanations.")
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        if not text.strip():
            return TranslateResult("", self.name)
        v1_url, req_model, display_model = self._resolve_endpoint_and_model()
        messages = self._build_messages(text, src, dst, context, display_model)
        payload = {
            "model": req_model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{v1_url}/chat/completions",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="ignore")
            except Exception:
                pass
            if exc.code in (400, 404) and detail:
                raise TranslateError(
                    f"llamacpp request failed (HTTP {exc.code}) for model "
                    f"'{req_model}': {detail.strip()[:240]}",
                    retryable=False, status=exc.code) from exc
            raise error_from_http(
                exc, "llamacpp",
                f"llamacpp request failed (HTTP {exc.code}): {detail or exc}") from exc
        except OSError as exc:
            raise TranslateError(
                f"llamacpp server unreachable at {v1_url} ({exc})",
                retryable=True) from exc
        except Exception as exc:
            raise TranslateError(f"llamacpp request failed: {exc}") from exc

        choices = data.get("choices") or []
        content = str(
            ((choices[0].get("message") or {}) if choices else {}).get("content") or ""
        ).strip()
        out = strip_think_tags(content)
        for prefix in (f"{dst}:", "English:", "Translation:"):
            if out.startswith(prefix):
                out = out[len(prefix):].strip()
        if not out:
            raise TranslateError("llamacpp: empty response")
        return TranslateResult(out, f"{self.name}:{display_model}")
