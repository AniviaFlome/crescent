"""Background pipeline worker.

All capture/OCR/translation work happens on this QObject's thread. The GUI
thread only pulls a portal frame (a non-blocking buffer pull) and receives
signals.
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path
from threading import Event, Lock

from PySide6.QtCore import QObject, Signal, Slot

from ..config import AppConfig, Profile
from ..frame_gate import FrameGate, frame_signature
from ..pipeline import CaptureService, TranslationPipeline


def _ms(t0: float) -> int:
    return max(0, int((time.perf_counter() - t0) * 1000))


def _get_json(url: str, timeout: float = 4.0) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class InputCancellation:
    """Serialize cancellation with the file job's final atomic replacement."""

    def __init__(self):
        self._event = Event()
        self._lock = Lock()
        self._committed = False

    def set(self) -> None:
        with self._lock:
            if not self._committed:
                self._event.set()

    def is_set(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout=None) -> bool:
        return self._event.wait(timeout)

    def commit_file(self, temporary: Path, destination: Path) -> bool:
        # Only the atomic rename holds the lock, never serialization or file
        # writes. If cancellation wins this lock, leave the destination intact.
        # Successful replacement is the commit point; cancellation after it
        # cannot revoke the completed file operation.
        with self._lock:
            if self._event.is_set():
                return False
            temporary.replace(destination)
            self._committed = True
            return True


class PipelineWorker(QObject):
    stageChanged = Signal(str)
    resultReady = Signal(int, object)
    failed = Signal(int, str)
    skipped = Signal(int)
    providerStatus = Signal(str, bool, str)
    ollamaModels = Signal(list)
    selfTestStage = Signal(str, bool, int, str)
    compareReady = Signal(int, object)
    inputReady = Signal(int, object)

    def __init__(self, wayland: bool | None = None, parent=None):
        super().__init__(parent)
        self.capture = CaptureService(wayland)
        self.gate = FrameGate(stable_ticks=2)
        # Periodic mode keeps only the exact hash of the last OCR'd capture;
        # image_update replaces this with the FrameGate below.
        self._last_periodic_hash: str | None = None
        self.cfg: AppConfig | None = None
        self.profile: Profile | None = None
        self.pipeline: TranslationPipeline | None = None

    @Slot(object, object)
    def configure(self, cfg_dict, profile_dict) -> None:
        self.cfg = AppConfig.from_dict(dict(cfg_dict or {}))
        self.profile = Profile.from_dict(dict(profile_dict or {}))
        self.pipeline = TranslationPipeline(self.cfg, self.profile)
        # Only image_update settles on frame similarity. Periodic mode must
        # honor its settings text ("OCR once per poll interval"): the fuzzy
        # gate used to run there too, and a small text region's 32x32
        # signature stays within the thresholds on a dialogue change, so
        # Start translated exactly once and never again.
        if self.cfg.auto_mode_for(self.profile) == "image_update":
            stability = self.cfg.stability_for(self.profile)
            consistency = self.cfg.consistency_for(self.profile)
            fuzzy = stability < 1.0 or consistency < 1.0
            self.gate = FrameGate(
                # Luna's rule: a frame is settled as soon as it matches the
                # previous one, so fuzzy needs 2 frames. Exact hashing keeps
                # the stricter 3-frame settle.
                stable_ticks=1 if fuzzy else 2,
                stability_threshold=stability,
                consistency_threshold=consistency,
            )
            self.gate.reset()
        else:
            self.gate = None
        self._last_periodic_hash = None
        try:
            self.pipeline.warmup()
        except Exception:
            pass

    @Slot(int, object, object, bool)
    def process(self, request_id: int, portal_frame, context, force: bool) -> None:
        if self.pipeline is None or self.profile is None:
            self.failed.emit(request_id, "Pipeline not configured")
            return
        try:
            # No region selected yet: stay idle instead of erroring or
            # capturing the desktop (which would OCR our own window).
            try:
                main_valid = bool(self.profile.region.valid())
            except Exception:
                main_valid = False
            try:
                extra_valid = any(
                    int((r or {}).get("w", 0)) > 10 and int((r or {}).get("h", 0)) > 10
                    for r in (getattr(self.profile, "extra_regions", None) or []))
            except Exception:
                extra_valid = False
            if not main_valid and not extra_valid and not force:
                self.skipped.emit(request_id)
                return
            if not main_valid and not extra_valid and force:
                self.failed.emit(
                    request_id,
                    "Pick a region first — draw a box around the game text.")
                return
            # A pinned source with no buffer yet must not silently fall back
            # to a desktop crop: window-local region coordinates would point
            # at the wrong pixels (often Crescent's own window).
            if (isinstance(portal_frame, dict)
                    and portal_frame.get("frame") is None
                    and portal_frame.get("required", False)):
                self.skipped.emit(request_id)
                return
            self.stageChanged.emit("capture")
            caps = self.capture.grab_all(self.profile, portal_frame)
            if not caps:
                self.failed.emit(
                    request_id,
                    "No capture backend. Try Pick region, portal, grim or mss.")
                return
            if not force:
                import hashlib
                if self.gate is not None:
                    if self.gate.fuzzy:
                        sig = frame_signature(b"".join(c.png for c in caps))
                        offer = sig is not None and self.gate.offer(sig)
                    else:
                        combined = hashlib.sha256(b"".join(c.png for c in caps)).hexdigest()
                        offer = self.gate.offer(combined)
                    if not offer:
                        self.skipped.emit(request_id)
                        return
                else:
                    # Periodic: skip only a byte-identical repeat of the last
                    # OCR'd capture — a static screen costs one hash compare.
                    # Any real change (even 1px) OCRs on this very tick; the
                    # text reuse gate keeps identical text from re-translating.
                    combined = hashlib.sha256(b"".join(c.png for c in caps)).hexdigest()
                    if combined == self._last_periodic_hash:
                        self.skipped.emit(request_id)
                        return
                    self._last_periodic_hash = combined
            cap0 = caps[0]
            pngs = [c.png for c in caps]
            if len(pngs) == 1:
                res = self.pipeline.run(
                    pngs[0], context,
                    capture_backend=cap0.backend, capture_ms=cap0.ms,
                    on_stage=self.stageChanged.emit)
            else:
                res = self.pipeline.run_all(
                    pngs, context,
                    capture_backend="+".join(sorted({c.backend for c in caps})),
                    capture_ms=sum(c.ms for c in caps),
                    on_stage=self.stageChanged.emit)
            self.resultReady.emit(request_id, res)
        except Exception as e:  # pragma: no cover - defensive
            self.failed.emit(request_id, str(e))
        finally:
            self.stageChanged.emit("idle")

    @Slot(int, object)
    def translateInput(self, request_id: int, job) -> None:
        """Translate text/files using the configured chain, without capture/OCR."""
        cancel = job["cancel"]
        if cancel.is_set():
            return
        title = "File translation failed" if "path" in job else "Translation failed"
        try:
            if self.pipeline is None:
                raise RuntimeError("Pipeline not configured")
            cfg = AppConfig.from_dict(job["cfg"])
            profile = Profile.from_dict(job["profile"])
            chain = self.pipeline.chain
            if "path" in job:
                result = self._translate_file(job["path"], cfg, profile, chain, cancel)
            else:
                from ..textprocess import TextProcessor

                text = job["text"]
                try:
                    text = TextProcessor().process(text) or text
                except Exception:
                    pass
                src, detected = cfg.resolve_src_lang(profile, text)
                out = chain.translate(text, src, cfg.dst_for(profile), list(job["context"]))
                if out.result is None:
                    raise RuntimeError("All translators failed:\n" + "\n".join(out.errors))
                result = {"src": text, "dst": out.result.text,
                          "provider": out.result.provider, "engine": job["engine"],
                          "src_lang": detected}
            if not cancel.is_set():
                self.inputReady.emit(request_id, result)
        except Exception as e:
            if not cancel.is_set():
                self.inputReady.emit(request_id, {"error": str(e), "title": title})

    def _translate_file(self, path: str, cfg: AppConfig, profile: Profile, chain, cancel):
        from ..textio.filetrans import iter_file_texts, write_translated

        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        pairs = iter_file_texts(p)
        if not pairs:
            raise ValueError("No translatable lines found")
        _, detected = cfg.resolve_src_lang(profile, "\n".join(t for _, t in pairs[:3]))
        dst = cfg.dst_for(profile)
        translated: list[tuple[str, str]] = []
        first_provider = "file"
        for key, line in pairs:
            if cancel.is_set():
                return {}
            try:
                src, _ = cfg.resolve_src_lang(profile, line)
                out = chain.translate(line, src, dst, None)
                text = out.result.text if out.result else line
                if not translated and out.result:
                    first_provider = out.result.provider
            except Exception:
                text = line
            translated.append((key, text))
        if cancel.is_set():
            return {}
        dest = write_translated(p, translated, commit=cancel.commit_file)
        if dest is None:
            return {}
        return {"src": pairs[0][1], "dst": translated[0][1],
                "provider": first_provider, "engine": "file", "src_lang": detected,
                "message": f"Translated {len(translated)} lines → {dest.name}"}

    @Slot(str)
    def checkProvider(self, name: str) -> None:
        if self.cfg is None:
            self.providerStatus.emit(name, False, "Not configured")
            return
        nl = (name or "").lower()
        try:
            if nl.startswith("ollama"):
                models = self._ollama_models()
                wanted = self.cfg.ollama_model
                if nl.startswith("ollama:"):
                    wanted = name.split(":", 1)[1]
                if not models:
                    self.providerStatus.emit(name, False, "Daemon unreachable")
                    return
                if any(m == wanted or m.split(":")[0] == wanted for m in models):
                    self.providerStatus.emit(name, True, f"Model ready · {wanted}")
                else:
                    self.providerStatus.emit(name, False, f"Model not found · {wanted}")
                return
            if nl == "deepl":
                if not self.cfg.deepl_api_key:
                    self.providerStatus.emit(name, False, "API key missing")
                    return
                from ..translate.deepl import DeepLTranslator
                out = DeepLTranslator(api_key=self.cfg.deepl_api_key).translate(
                    "hello", "English", "Japanese")
                self.providerStatus.emit(name, bool(out.text), "OK" if out.text else "Empty reply")
                return
            if nl in ("bing", "mymemory", "lingva", "libre", "openai-compat") or nl.startswith("llm:"):
                from ..translate.chain import TranslatorChain
                chain = TranslatorChain.from_names(
                    [name],
                    ollama_host=self.cfg.ollama_host,
                    ollama_model=self.cfg.ollama_model,
                    deepl_key=self.cfg.deepl_api_key,
                    openai_endpoint=getattr(self.cfg, "openai_endpoint", ""),
                    openai_key=getattr(self.cfg, "openai_api_key", ""),
                    openai_model=getattr(self.cfg, "openai_model", ""),
                    libre_host=getattr(self.cfg, "libre_host", ""),
                    use_cache=False)
                if not chain.translators:
                    self.providerStatus.emit(name, False, "Unknown provider")
                    return
                out = chain.translators[0].translate("hello", "English", "Japanese")
                self.providerStatus.emit(name, bool(out.text), "OK" if out.text else "Empty reply")
                return
            from ..translate.google import GoogleFreeTranslator
            out = GoogleFreeTranslator().translate("hello", "English", "Japanese")
            self.providerStatus.emit(name, bool(out.text), "OK" if out.text else "Empty reply")
        except Exception as e:
            self.providerStatus.emit(name, False, str(e)[:160])

    @Slot(int, str, str, str, object)
    def compareAll(self, request_id: int, text: str, src: str, dst: str, context) -> None:
        """Run every enabled engine concurrently (Luna simultaneous display)."""
        if self.pipeline is None:
            self.failed.emit(request_id, "Pipeline not configured")
            return
        try:
            self.stageChanged.emit("translate")
            chain = self.pipeline.chain
            out = chain.translate_all(text or "", src or "Japanese", dst or "English",
                                      list(context or []), timeout=30.0)
            rows = [{"provider": r.provider, "text": r.text} for r in out.all_results]
            self.compareReady.emit(request_id, rows)
        except Exception as e:  # pragma: no cover - defensive
            self.failed.emit(request_id, str(e))
        finally:
            self.stageChanged.emit("idle")

    @Slot(str)
    def listOllamaModels(self, host: str) -> None:
        try:
            self.ollamaModels.emit(self._ollama_models(host))
        except Exception:
            self.ollamaModels.emit([])

    def _ollama_models(self, host: str | None = None) -> list[str]:
        base = (host or (self.cfg.ollama_host if self.cfg else "http://127.0.0.1:11434")).rstrip("/")
        data = _get_json(base + "/api/tags")
        models = data.get("models", []) if isinstance(data, dict) else []
        out: list[str] = []
        for m in models:
            if isinstance(m, dict):
                name = m.get("name") or m.get("model")
                if name:
                    out.append(str(name))
        return sorted(out)

    @Slot()
    def selfTest(self) -> None:
        if self.pipeline is None or self.profile is None:
            self.selfTestStage.emit("pipeline", False, 0, "Not configured")
            return
        t0 = time.perf_counter()
        cap = self.capture.grab(self.profile)
        if cap is None:
            self.selfTestStage.emit("capture", False, _ms(t0), "No capture backend")
            return
        self.selfTestStage.emit("capture", True, _ms(t0), f"{cap.backend} · {cap.width}×{cap.height}")

        t1 = time.perf_counter()
        res = self.pipeline.run(cap.png, [], capture_backend=cap.backend, capture_ms=cap.ms)
        stage_detail = " · ".join(
            f"{k}={v}ms" for k, v in res.timings.items() if k.startswith("ocr_"))
        self.selfTestStage.emit(
            "ocr", bool(res.src), _ms(t1),
            f"{res.ocr_engine} · {len(res.boxes)} boxes · {res.src[:60]}"
            + (f" · {stage_detail}" if stage_detail else ""))
        self.selfTestStage.emit(
            "translate", bool(res.dst) and not res.error, int(res.timings.get("translate", 0)),
            f"{res.provider or 'none'} · {res.dst[:60] or res.error[:80]}")

    @Slot()
    def resetTranslationState(self) -> None:
        """Drop the dedup memory so the next OCR retranslates.

        Also resets the frame gate and the periodic hash: pause/resume must
        not leave a static scene permanently "already OCR'd", and a new
        capture source makes the previous pixels meaningless.
        """
        try:
            if self.gate is not None:
                self.gate.reset()
        except Exception:
            pass
        self._last_periodic_hash = None
        try:
            if self.pipeline is not None:
                self.pipeline._last = None
        except Exception:
            pass
