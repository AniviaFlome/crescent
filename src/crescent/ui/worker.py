"""Background pipeline worker.

All capture/OCR/translation work happens on this QObject's thread. The GUI
thread only pulls a portal frame (a non-blocking buffer pull) and receives
signals.
"""
from __future__ import annotations

import json
import os
import queue
import time
import urllib.request
from pathlib import Path
from threading import Event, Lock, Thread

from PySide6.QtCore import QObject, Signal, Slot

from ..capture.imagefile import is_image_path, load_image_file
from ..capture.region import (
    raw_frame_digest,
    raw_frame_gray,
    raw_frame_signature,
)
from ..config import AppConfig, Profile, Region
from ..frame_gate import FrameGate, frame_gray, frame_signature, frame_similarity
from ..pipeline import CaptureService, TranslationPipeline


class _JobCancelled(Exception):
    """Internal signal: a queued one-shot job observed cancellation."""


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
    stageChanged = Signal(int, str)
    resultReady = Signal(int, object)
    failed = Signal(int, str)
    skipped = Signal(int)
    providerStatus = Signal(str, bool, str)
    ollamaModels = Signal(list)
    selfTestStage = Signal(str, bool, int, str)
    compareReady = Signal(int, object)
    inputReady = Signal(int, object)
    inputProgress = Signal(int, object)
    dictReady = Signal(int, str, object, str)
    dictStatusReady = Signal(int, object, str)
    dictDownloadReady = Signal(int, bool, str, object)
    dictImportReady = Signal(int, bool, str, object)
    dictRemoveReady = Signal(int, bool, str, object)
    ankiReady = Signal(int, bool, str)
    ankiTestReady = Signal(int, bool, str)
    ttsVoicesReady = Signal(int, object)
    ttsSpeakReady = Signal(int, bool, str, str)
    piperListReady = Signal(int, object)
    piperProgress = Signal(int, float, str)
    piperDownloadReady = Signal(int, bool, str, object)
    piperImportReady = Signal(int, bool, str, object)
    piperRemoveReady = Signal(int, bool, str, object)
    cacheStatsReady = Signal(int, object)
    cacheClearReady = Signal(int, bool, str, object)
    argosListReady = Signal(int, object)
    argosInstallReady = Signal(int, bool, str, object)
    argosRemoveReady = Signal(int, bool, str, object)
    argosProgress = Signal(int, float, str)
    pluginsListReady = Signal(int, object)
    translationMemoryImportReady = Signal(int, bool, str, object)
    translationMemoryExportReady = Signal(int, bool, str, object)
    translationMemoryStatsReady = Signal(int, object)

    def __init__(self, wayland: bool | None = None, parent=None):
        super().__init__(parent)
        self.capture = CaptureService(wayland)
        self.gate = FrameGate(stable_ticks=2)
        # Period mode keeps only the exact hash of the last OCR'd capture;
        # analysis replaces this with the FrameGate; trigger keeps the last
        # settle-poll signature instead.
        self._last_periodic_hash: str | None = None
        self._auto_mode = "period"
        self._trigger_threshold = 0.95
        self._trigger_last = None
        self.cfg: AppConfig | None = None
        self.profile: Profile | None = None
        self.pipeline: TranslationPipeline | None = None
        self._draft_providers = None
        self._draft_enabled_plugins: list[str] | None = None
        self._argos_lock = Lock()
        self._argos_active: dict | None = None
        self._tts_lock = Lock()
        self._tts_speak_active: dict | None = None
        self._piper_lock = Lock()
        self._piper_active: dict | None = None

    @Slot(object, object)
    def configure(self, cfg_dict, profile_dict) -> None:
        self.cfg = AppConfig.from_dict(dict(cfg_dict or {}))
        self.profile = Profile.from_dict(dict(profile_dict or {}))
        self._draft_enabled_plugins = None
        self.capture.backend = (self.cfg.capture_backend or "auto").strip().lower()
        if self.pipeline is not None and callable(getattr(self.pipeline, "reconfigure", None)):
            need_warmup = self.pipeline.reconfigure(self.cfg, self.profile)
        else:
            self.pipeline = TranslationPipeline(self.cfg, self.profile)
            need_warmup = True
        # Luna's three automation methods. Only analysis settles on frame
        # similarity: period must honor "OCR once per poll interval" (the
        # fuzzy gate used to run there too and swallowed real dialogue
        # changes), and trigger only waits for a settled frame.
        self._auto_mode = self.cfg.auto_mode_for(self.profile)
        self._trigger_threshold = self.cfg.trigger_stable_for(self.profile)
        if self._auto_mode == "analysis":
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
        self._trigger_last = None
        if need_warmup:
            try:
                self.pipeline.warmup()
            except Exception:
                pass

    @staticmethod
    def _cap_image(cap):
        raw = getattr(cap, "raw_frame", None)
        return raw if raw is not None else cap.png

    @staticmethod
    def _combined_hash(caps) -> str:
        """Hash captured regions without forcing a PNG encode for raw frames."""
        import hashlib
        parts = []
        for cap in caps:
            raw = getattr(cap, "raw_frame", None)
            if raw is not None:
                digest = raw_frame_digest(raw)
                if digest:
                    parts.append(b"raw:" + digest.encode("ascii"))
                    continue
            parts.append(bytes(cap.png))
        return hashlib.sha256(b"".join(parts)).hexdigest()

    def _signature(self, image):
        """MSSIM grayscale array (Luna's metric), bytes fallback, or None."""
        raw = getattr(image, "raw_frame", None)
        if raw is None and not isinstance(image, (bytes, bytearray)) \
                and not hasattr(image, "raw_frame"):
            raw = image
        if raw is not None:
            sig = raw_frame_gray(raw, 48)
            if sig is not None:
                return sig
            sig = raw_frame_signature(raw, 32)
            if sig is not None:
                return sig
        png = getattr(image, "png", image)
        sig = frame_gray(png)
        if sig is None:
            sig = frame_signature(png)
        return sig

    def _combined_signature(self, caps):
        """Compute a frame signature covering all captured regions."""
        if not caps:
            return None
        if len(caps) == 1:
            return self._signature(caps[0])
        sigs = [self._signature(c) for c in caps]
        if any(s is None for s in sigs):
            return None
        return tuple(sigs)

    def _allow_frame_sig(self, sig) -> bool:
        """Apply analysis or trigger frame gating to a computed signature."""
        if sig is None:
            return False
        if self._auto_mode == "analysis" and self.gate is not None:
            return bool(self.gate.offer(sig))
        if self._auto_mode == "trigger":
            if self._trigger_last is None:
                self._trigger_last = sig  # first sighting
                return False
            if frame_similarity(sig, self._trigger_last) >= self._trigger_threshold:
                self._trigger_last = None  # settled: OCR this frame
                return True
            self._trigger_last = sig
            return False
        return True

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
            self.stageChanged.emit(request_id, "capture")
            fast_sig = None
            caps_sig = None
            if (not force and self._auto_mode in ("analysis", "trigger")
                    and isinstance(portal_frame, dict)
                    and portal_frame.get("frame") is not None
                    and type(self.capture) is CaptureService):
                fast_sig = self.capture.portal_gray_signatures(self.profile, portal_frame)
            if fast_sig is not None:
                if not self._allow_frame_sig(fast_sig):
                    self.skipped.emit(request_id)
                    return
                caps = self.capture.grab_all(self.profile, portal_frame)
                if not caps:
                    self.failed.emit(
                        request_id,
                        "No capture backend. Try Pick region, portal, grim or mss.")
                    return
            else:
                caps = self.capture.grab_all(self.profile, portal_frame)
                if not caps:
                    self.failed.emit(
                        request_id,
                        "No capture backend. Try Pick region, portal, grim or mss.")
                    return
                if not force:
                    if self._auto_mode in ("analysis", "trigger"):
                        caps_sig = self._combined_signature(caps)
                        if not self._allow_frame_sig(caps_sig):
                            self.skipped.emit(request_id)
                            return
                    else:
                        # Period: skip only a byte-identical repeat of the last
                        # OCR'd capture — a static screen costs one hash compare.
                        # Any real change (even 1px) OCRs on this very tick; the
                        # text gate keeps identical text from re-translating.
                        combined = self._combined_hash(caps)
                        if combined == self._last_periodic_hash:
                            self.skipped.emit(request_id)
                            return
                        self._last_periodic_hash = combined
            cap0 = caps[0]
            images = [self._cap_image(c) for c in caps]
            if len(images) == 1:
                res = self.pipeline.run(
                    images[0], context,
                    capture_backend=cap0.backend, capture_ms=cap0.ms,
                    on_stage=lambda s: self.stageChanged.emit(request_id, s))
            else:
                res = self.pipeline.run_all(
                    images, context,
                    capture_backend="+".join(sorted({c.backend for c in caps})),
                    capture_ms=sum(c.ms for c in caps),
                    on_stage=lambda s: self.stageChanged.emit(request_id, s))
            partial_errors = list(getattr(res, "partial_errors", None) or [])
            if (force and not getattr(res, "error", "")
                    and not getattr(res, "skipped", False)
                    and not partial_errors):
                if self._auto_mode == "analysis" and self.gate is not None:
                    sig = fast_sig if fast_sig is not None else caps_sig
                    if sig is None:
                        sig = self._combined_signature(caps)
                    if sig is not None:
                        self.gate.seed(sig)
                elif self._auto_mode == "period":
                    self._last_periodic_hash = self._combined_hash(caps)
            if partial_errors:
                # A partial multi-region failure must retry on the next tick
                # even when the frame itself is unchanged.
                if self._auto_mode == "period":
                    self._last_periodic_hash = None
                elif self._auto_mode == "analysis" and self.gate is not None:
                    try:
                        self.gate._ocr = None
                    except Exception:
                        self.gate.reset()
                elif self._auto_mode == "trigger":
                    self._trigger_last = None
            self.resultReady.emit(request_id, res)
        except Exception as e:  # pragma: no cover - defensive
            self.failed.emit(request_id, str(e))
        finally:
            self.stageChanged.emit(request_id, "idle")

    @staticmethod
    def _job_translation_memory(chain, store_path: str | None = None):
        """Use the chain's shared TM; fall back to a fresh store for stubs."""
        if hasattr(chain, "translation_memory"):
            return getattr(chain, "translation_memory", None)
        try:
            from ..textio.transmem import TranslationMemory
            return TranslationMemory(store_path or None)
        except Exception:
            return None

    def _memory_lookup(self, chain, src: str, dst: str, text: str,
                       store_path: str | None = None) -> str | None:
        if hasattr(chain, "translation_memory"):
            return None  # the real chain performs TM lookup before cache/providers
        tm = self._job_translation_memory(chain, store_path)
        if tm is None:
            return None
        try:
            hit = tm.lookup(src, dst, text)
        except Exception:
            return None
        if hit is None or not str(hit).strip():
            return None
        return str(hit)

    @Slot(int, object)
    def translateInput(self, request_id: int, job) -> None:
        """Translate text/files/images using the configured pipeline, off-UI."""
        cancel = job["cancel"]
        if cancel.is_set():
            return
        kind = str(job.get("kind") or "")
        if kind == "image":
            title = "Image translation failed"
        elif kind == "region":
            title = "Screen area translation failed"
        elif "path" in job:
            title = "File translation failed"
        else:
            title = "Translation failed"
        try:
            if self.pipeline is None:
                raise RuntimeError("Pipeline not configured")
            cfg = AppConfig.from_dict(job["cfg"])
            profile = Profile.from_dict(job["profile"])
            chain = self.pipeline.chain
            memory_path = str(job.get("translation_memory_path", "") or "")
            if kind == "" and "path" in job and is_image_path(job["path"]):
                kind = "image"
                title = "Image translation failed"
                job = {**job, "kind": "image",
                       "image_path": job["path"]}
            if kind in ("image", "region"):
                result = self._translate_oneshot(
                    request_id, job, cfg, profile, cancel)
            elif "path" in job:
                result = self._translate_file(
                    job["path"], cfg, profile, chain, cancel,
                    memory_path=memory_path,
                    on_progress=lambda progress: self.inputProgress.emit(
                        request_id, progress))
            else:
                from ..config import parse_replace_rules
                from ..textprocess import TextProcessor

                text = job["text"]
                is_hook = job.get("engine") == "hook"
                try:
                    tp = TextProcessor(
                        remove_controls=bool(getattr(cfg, "tp_remove_controls", True)),
                        normalize_unicode=bool(getattr(cfg, "tp_normalize_unicode", True)),
                        strip_html_tags=bool(getattr(cfg, "tp_strip_html", True)),
                        strip_brace_furigana=bool(getattr(cfg, "tp_strip_braces", True)),
                        collapse_newlines=bool(getattr(cfg, "tp_collapse_newlines", True)),
                        dedup_chars=bool(is_hook or getattr(cfg, "tp_dedup", True)),
                        dedup_lines=bool(is_hook or getattr(cfg, "tp_dedup", True)),
                        dedup_progressive=bool(is_hook or getattr(cfg, "tp_dedup", True)),
                        rules=parse_replace_rules(getattr(cfg, "replace_rules_text", "")),
                    )
                    text = tp.process(text) or text
                except Exception:
                    pass
                dst = (cfg.dst_for(profile) or "").strip()
                if not dst:
                    raise RuntimeError(
                        "No target language set — select a target language in the header or Settings → Translation"
                    )
                src, detected = cfg.resolve_src_lang(profile, text)
                if not src:
                    raise RuntimeError(
                        "No source language set — select a source language or enable Auto-detect"
                    )
                memory_hit = self._memory_lookup(
                    chain, src, dst, text, memory_path)
                if memory_hit is not None:
                    result = {"src": text, "dst": memory_hit,
                              "provider": "memory", "engine": job["engine"],
                              "src_lang": detected, "dst_lang": dst}
                else:
                    out = chain.translate(text, src, dst, list(job["context"]))
                    if out.result is None:
                        raise RuntimeError("All translators failed:\n" + "\n".join(out.errors))
                    result = {"src": text, "dst": out.result.text,
                              "provider": out.result.provider, "engine": job["engine"],
                              "src_lang": detected, "dst_lang": dst}
            if result is not None and not cancel.is_set():
                self.inputReady.emit(request_id, result)
        except Exception as e:
            if not cancel.is_set():
                self.inputReady.emit(request_id, {"error": str(e), "title": title})

    def _translate_oneshot(self, request_id: int, job: dict, cfg: AppConfig,
                           profile: Profile, cancel: InputCancellation):
        """One-shot OCR+translation for a temp screen rect or image file.

        Never touches the active profile region, frame gate, periodic hash or
        the pipeline's live dedup state; cancellation is checked at every
        stage boundary and a cancelled job emits nothing.
        """
        kind = str(job.get("kind") or "")
        title = ("Image translation failed" if kind == "image"
                 else "Screen area translation failed")

        def check_cancel() -> None:
            if cancel.is_set():
                raise _JobCancelled()

        def on_stage(stage: str) -> None:
            check_cancel()
            self.stageChanged.emit(request_id, stage)

        check_cancel()
        if kind == "image":
            path = str(job.get("image_path") or job.get("path") or "")
            png = load_image_file(path)
            check_cancel()
            backend, capture_ms = "image", 0
        elif kind == "region":
            try:
                x, y, w, h = (int(v) for v in (job.get("rect") or ()))
            except Exception as exc:
                raise ValueError("Invalid screen rectangle") from exc
            if w <= 10 or h <= 10:
                raise ValueError("Screen rectangle is too small")
            tmp_profile = Profile.from_dict(dict(job.get("profile") or {}))
            tmp_profile.region = Region(x=x, y=y, w=w, h=h)
            tmp_profile.region_window_local = bool(job.get("window_local", False))
            check_cancel()
            self.stageChanged.emit(request_id, "capture")
            cap = self.capture.grab(tmp_profile, job.get("portal_frame"))
            check_cancel()
            if cap is None:
                raise RuntimeError(
                    "No capture backend. Try Pick region, portal, grim or mss.")
            png = self._cap_image(cap)
            backend, capture_ms = cap.backend, cap.ms
        else:
            raise ValueError("Unknown one-shot job")

        res = self.pipeline.run_oneshot(
            png, list(job.get("context") or []),
            capture_backend=backend, capture_ms=capture_ms,
            on_stage=on_stage)
        check_cancel()
        if getattr(res, "error", ""):
            return {"error": str(res.error), "title": title}
        if not getattr(res, "dst", ""):
            if getattr(res, "src", ""):
                return {"error": "No translatable text detected", "title": title}
            return {"error": "No text detected", "title": title}
        try:
            dst_lang = (cfg.dst_for(profile) or "").strip()
        except Exception:
            dst_lang = ""
        return {
            "src": res.src,
            "dst": res.dst,
            "provider": res.provider,
            "engine": res.ocr_engine or ("image" if kind == "image" else "region"),
            "src_lang": getattr(res, "detected_lang", "") or "",
            "dst_lang": dst_lang,
            "confidence": float(getattr(res, "confidence", 0.0) or 0.0),
            "latency_ms": int((getattr(res, "timings", None) or {}).get("total", 0)),
            "timings": dict(getattr(res, "timings", None) or {}),
            "boxes": list(getattr(res, "boxes", None) or []),
            "capture_png": bytes(getattr(res, "png", b"") or b""),
            "capture_width": int(getattr(res, "capture_width", 0) or 0),
            "capture_height": int(getattr(res, "capture_height", 0) or 0),
            "ocr": True,
            "kind": kind,
        }

    def _translate_file(self, path: str, cfg: AppConfig, profile: Profile, chain, cancel,
                        *, memory_path: str | None = None, on_progress=None):
        from ..textio.filetrans import entry_locators, iter_file_texts, write_translated

        def report_progress(completed: int, total: int, stage: str) -> None:
            if on_progress is None or cancel.is_set():
                return
            try:
                on_progress({
                    "completed": max(0, int(completed)),
                    "total": max(0, int(total)),
                    "stage": str(stage or ""),
                })
            except Exception:
                pass

        if cancel.is_set():
            return {}
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        pairs = iter_file_texts(p)
        if not pairs:
            raise ValueError("No translatable lines found")
        _, detected = cfg.resolve_src_lang(profile, "\n".join(t for _, t in pairs[:3]))
        dst = (cfg.dst_for(profile) or "").strip()
        if not dst:
            raise ValueError(
                "No target language set — select a target language in the header or Settings → Translation"
            )
        if not cfg.auto_detect_lang and not (cfg.src_for(profile) or "").strip():
            raise ValueError(
                "No source language set — select a source language or enable Auto-detect"
            )
        locators = entry_locators(p)

        def _one(index: int, key: str, line: str):
            if cancel.is_set():
                return None
            try:
                src, _ = cfg.resolve_src_lang(profile, line)
                if cancel.is_set():
                    return None
                if not src:
                    raise ValueError(
                        "No source language set — select a source language or enable Auto-detect"
                    )
                memory_hit = self._memory_lookup(
                    chain, src, dst, line, memory_path)
                if cancel.is_set():
                    return None
                if memory_hit is not None:
                    return index, key, memory_hit, True, "", "memory"
                # TranslatorChain.translate has no cancellation token, so an
                # in-flight provider request (and its cache store inside the
                # chain) cannot be interrupted. Check before each line and
                # after it returns so cancelled work is discarded and no new
                # line starts once cancellation is set.
                out = chain.translate(line, src, dst, None)
                if cancel.is_set():
                    return None
                if out.result is not None and str(out.result.text or "").strip():
                    return index, key, str(out.result.text), True, "", out.result.provider
                errs = getattr(out, "errors", None) or []
                return index, key, line, False, "; ".join(str(e) for e in errs) or "empty result", ""
            except Exception as exc:
                if cancel.is_set():
                    return None
                return index, key, line, False, str(exc), ""

        total = len(pairs)
        if cancel.is_set():
            return {}
        report_progress(0, total, "translating")
        results: list[tuple | None] = [None] * total
        max_workers = min(4, total) if total > 1 else 1
        task_q: queue.Queue = queue.Queue()
        for i, (key, line) in enumerate(pairs):
            task_q.put((i, key, line))
        done_q: queue.Queue = queue.Queue()

        def _worker() -> None:
            # Daemon threads keep a cancelled batch from blocking process
            # shutdown while an in-flight provider call waits on a timeout.
            # Queued lines are never started after cancel is set.
            while not cancel.is_set():
                try:
                    index, key, line = task_q.get_nowait()
                except queue.Empty:
                    return
                if cancel.is_set():
                    return
                res = _one(index, key, line)
                if res is not None and not cancel.is_set():
                    done_q.put((index, res))

        threads = [
            Thread(target=_worker, name=f"crescent-filetrans-{n}", daemon=True)
            for n in range(max_workers)
        ]
        for thread in threads:
            thread.start()

        completed = 0
        while completed < total:
            if cancel.is_set():
                break
            try:
                index, res = done_q.get(timeout=0.05)
            except queue.Empty:
                if not any(thread.is_alive() for thread in threads):
                    break
                continue
            results[index] = res
            completed += 1
            report_progress(completed, total, "translating")
        if cancel.is_set() or completed < total:
            return {}
        for thread in threads:
            thread.join()

        translated: list[tuple[str, str]] = []
        failures: list[tuple[str, str]] = []
        first_provider = "file"
        for i, (key, line) in enumerate(pairs):
            res = results[i]
            if res is None:
                translated.append((key, line))
                failures.append((locators.get(key, key), "missing result"))
                continue
            _idx, _key, text, ok, err, provider = res
            if ok:
                translated.append((key, text))
                if first_provider == "file" and provider:
                    first_provider = provider
            else:
                translated.append((key, line))
                failures.append((locators.get(key, key), err))
        if len(failures) == total:
            details = "; ".join(f"{loc}: {err}" for loc, err in failures[:8])
            raise RuntimeError(f"All {total} lines failed: {details}")
        if cancel.is_set():
            return {}
        report_progress(completed, total, "writing")
        dest = write_translated(p, translated, commit=cancel.commit_file)
        if dest is None:
            return {}
        if not failures:
            message = f"Translated {total} lines → {dest.name}"
        else:
            ids = ", ".join(loc for loc, _err in failures[:8])
            if len(failures) > 8:
                ids += f", +{len(failures) - 8} more"
            message = (f"Translated {total - len(failures)}/{total} lines → {dest.name} — "
                       f"{len(failures)} failed: {ids}")
        report_progress(total, total, "done")
        return {"src": pairs[0][1], "dst": translated[0][1],
                "provider": first_provider, "engine": "file", "src_lang": detected,
                "dst_lang": dst, "failed": len(failures), "message": message}

    @Slot(object)
    def setProviderDraft(self, providers) -> None:
        """Remember the unsaved settings draft provider instances."""
        try:
            from ..config import normalize_provider_instances
            self._draft_providers = normalize_provider_instances(
                providers or [], warnings=[])
        except Exception:
            self._draft_providers = []

    @Slot(object)
    def setPluginDraft(self, enabled_plugins) -> None:
        """Remember unsaved settings-draft plugin opt-ins for provider checks."""
        try:
            from ..config import _normalize_enabled_plugin_ids
            self._draft_enabled_plugins = _normalize_enabled_plugin_ids(
                enabled_plugins)
        except Exception:
            self._draft_enabled_plugins = None

    def _effective_enabled_plugins(self) -> list[str]:
        if self._draft_enabled_plugins is not None:
            return list(self._draft_enabled_plugins)
        try:
            return list(getattr(self.cfg, "enabled_plugins", None) or [])
        except Exception:
            return []

    @Slot(int, object)
    def listPlugins(self, request_id: int, enabled_plugins) -> None:
        """Worker-thread plugin discovery/validation (never on the GUI thread)."""
        try:
            from ..plugins import plugin_snapshot
            snapshot = plugin_snapshot(enabled_plugins)
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            try:
                from ..plugins import _safe_error, plugins_dir
                directory = str(plugins_dir())
                detail = _safe_error(exc)
            except Exception:
                directory = ""
                detail = type(exc).__name__
            snapshot = {
                "plugins": [],
                "diagnostics": [f"plugin discovery failed: {detail}"],
                "directory": directory,
                "enabled": [],
            }
        self.pluginsListReady.emit(int(request_id), snapshot)

    def _provider_instance_for_check(self, name: str):
        wanted = str(name or "").strip()
        if not wanted:
            return None
        sources = []
        if self._draft_providers is not None:
            sources = [self._draft_providers]
        else:
            try:
                providers = self.cfg.effective_providers()
            except Exception:
                providers = []
            sources = [providers]
        for providers in sources:
            for p in providers or []:
                if p.name == wanted or p.name.lower() == wanted.lower():
                    return p
        return None

    def _check_provider_instance(self, name: str, instance, *,
                                 host: str = "", model: str = "",
                                 key: str = "") -> None:
        """Test one configured provider instance with optional draft overrides."""
        from ..translate.chain import TranslatorChain

        inst = instance.clone()
        inst.enabled = True
        itype = str(inst.type or "").strip().lower()
        endpoint_types = ("openai-compat", "libre", "lingva",
                          "milmmt", "translategemma")
        model_types = ("openai-compat", "milmmt", "translategemma")
        if host and (
                itype.startswith(("ollama", "llm:", "openai-compat:"))
                or itype in endpoint_types) and host != inst.endpoint:
            inst.endpoint = host
        if model and (
                itype.startswith(("ollama", "llm:", "openai-compat:"))
                or itype in model_types) and model != inst.model:
            inst.model = model
        if key and (
                itype in ("deepl", "openai-compat")
                or itype.startswith(("llm:", "openai-compat:"))) and (
                not inst.keys or inst.keys[0] != key):
            inst.keys = [key]
        chain = TranslatorChain.from_providers(
            [inst],
            ollama_num_predict=int(getattr(self.cfg, "ollama_num_predict", 512) or 512),
            llm_system_prompt=str(getattr(self.cfg, "llm_system_prompt", "") or ""),
            enabled_plugins=self._effective_enabled_plugins(),
            use_cache=False)
        if not chain.translators:
            self.providerStatus.emit(name, False, "Provider disabled")
            return
        out = chain.translators[0].translate("hello", "English", "Japanese")
        sample = (out.text or "").strip().replace("\n", " ")[:40]
        self.providerStatus.emit(
            name, bool(sample), f"OK · {sample}" if sample else "Empty reply")

    @Slot(str, str, str, str)
    def checkProvider(self, name: str, ollama_host: str = "",
                      ollama_model: str = "", deepl_key: str = "") -> None:
        if self.cfg is None:
            self.providerStatus.emit(name, False, "Not configured")
            return
        nl = (name or "").lower()
        try:
            instance = self._provider_instance_for_check(name)
            if instance is not None:
                # Instance identity/type wins over legacy-looking name prefixes.
                self._check_provider_instance(
                    name, instance,
                    host=ollama_host, model=ollama_model, key=deepl_key)
                return
            if nl.startswith("ollama"):
                models = self._ollama_models(
                    ollama_host or self.cfg.ollama_host)
                wanted = ollama_model or self.cfg.ollama_model
                if nl.startswith("ollama:"):
                    wanted = name.split(":", 1)[1]
                if not wanted:
                    self.providerStatus.emit(name, False, "No model selected")
                    return
                if not models:
                    self.providerStatus.emit(name, False, "Daemon unreachable")
                    return
                if any(m == wanted or m.split(":")[0] == wanted for m in models):
                    self.providerStatus.emit(name, True, f"Model ready · {wanted}")
                else:
                    self.providerStatus.emit(name, False, f"Model not found · {wanted}")
                return
            if nl == "deepl":
                key = deepl_key or self.cfg.deepl_api_key
                if not key:
                    self.providerStatus.emit(name, False, "API key missing")
                    return
                from ..translate.deepl import DeepLTranslator
                out = DeepLTranslator(api_key=key).translate(
                    "hello", "English", "Japanese")
                sample = (out.text or "").strip().replace("\n", " ")[:40]
                self.providerStatus.emit(
                    name, bool(sample), f"OK · {sample}" if sample else "Empty reply")
                return
            if nl in ("bing", "mymemory", "lingva", "libre", "openai-compat") or nl.startswith(("llm:", "openai-compat:")):
                from ..translate.chain import TranslatorChain
                is_openai = nl == "openai-compat" or nl.startswith(("llm:", "openai-compat:"))
                is_libre = nl == "libre"
                is_lingva = nl == "lingva"
                resolved_endpoint = (ollama_host if is_openai and ollama_host
                                     else getattr(self.cfg, "openai_endpoint", ""))
                resolved_model = (ollama_model if is_openai and ollama_model
                                  else getattr(self.cfg, "openai_model", ""))
                if is_openai:
                    if not (resolved_endpoint or "").strip():
                        self.providerStatus.emit(name, False, "Endpoint missing")
                        return
                    if not (resolved_model or "").strip() and ":" not in nl:
                        self.providerStatus.emit(name, False, "Model not set")
                        return
                chain = TranslatorChain.from_names(
                    [name],
                    ollama_host=self.cfg.ollama_host,
                    ollama_model=self.cfg.ollama_model,
                    deepl_key=self.cfg.deepl_api_key,
                    openai_endpoint=resolved_endpoint,
                    openai_key=(deepl_key if is_openai and deepl_key
                                else getattr(self.cfg, "openai_api_key", "")),
                    openai_model=resolved_model,
                    libre_host=(ollama_host if is_libre and ollama_host
                                else getattr(self.cfg, "libre_host", "")),
                    lingva_host=(ollama_host if is_lingva and ollama_host
                                 else getattr(self.cfg, "lingva_host", "")),
                    enabled_plugins=self._effective_enabled_plugins(),
                    use_cache=False)
                if not chain.translators:
                    self.providerStatus.emit(name, False, "Unknown provider")
                    return
                out = chain.translators[0].translate("hello", "English", "Japanese")
                sample = (out.text or "").strip().replace("\n", " ")[:40]
                self.providerStatus.emit(
                    name, bool(sample), f"OK · {sample}" if sample else "Empty reply")
                return
            from ..translate.google import GoogleFreeTranslator
            out = GoogleFreeTranslator().translate("hello", "English", "Japanese")
            sample = (out.text or "").strip().replace("\n", " ")[:40]
            self.providerStatus.emit(
                name, bool(sample), f"OK · {sample}" if sample else "Empty reply")
        except Exception as e:
            self.providerStatus.emit(name, False, str(e)[:160])

    @Slot(int, str, str, str, object)
    def compareAll(self, request_id: int, text: str, src: str, dst: str, context) -> None:
        """Run every enabled engine concurrently (Luna simultaneous display)."""
        if self.pipeline is None:
            self.failed.emit(request_id, "Pipeline not configured")
            return
        try:
            self.stageChanged.emit(request_id, "translate")
            src_clean = (src or "").strip()
            dst_clean = (dst or "").strip()
            if not dst_clean:
                self.failed.emit(
                    request_id,
                    "No target language set — select a target language in the header or Settings → Translation",
                )
                return
            if not src_clean:
                self.failed.emit(
                    request_id,
                    "No source language set — select a source language or enable Auto-detect",
                )
                return
            chain = self.pipeline.chain
            out = chain.translate_all(text or "", src_clean, dst_clean,
                                      list(context or []), timeout=30.0)
            rows = [{"provider": r.provider, "text": r.text} for r in out.all_results]
            self.compareReady.emit(request_id, rows)
        except Exception as e:  # pragma: no cover - defensive
            self.failed.emit(request_id, str(e))
        finally:
            self.stageChanged.emit(request_id, "idle")

    # -- translation memory exchange / stats (worker-thread safe) ----------
    @Slot(int, str, str, str)
    def importTranslationMemory(self, request_id: int, source_path: str,
                                kind: str = "auto",
                                memory_path: str = "") -> None:
        try:
            from ..textio.transmem import TranslationMemory
            tm = TranslationMemory(memory_path or None)
            k = str(kind or "auto").strip().lower()
            if k == "csv":
                count = tm.import_csv(source_path)
            elif k == "tmx":
                count = tm.import_tmx(source_path)
            else:
                count = tm.import_auto(source_path)
            errors = list(getattr(tm, "last_import_errors", []) or [])
            stats = tm.stats()
            stats["imported"] = int(count)
            if errors and count == 0:
                self.translationMemoryImportReady.emit(
                    request_id, False, errors[0], stats)
                return
            self.translationMemoryImportReady.emit(
                request_id, True,
                f"Imported {count} translation memory entr"
                f"{'y' if count == 1 else 'ies'}", stats)
        except Exception as exc:
            self.translationMemoryImportReady.emit(
                request_id, False, str(exc)[:240], {})

    @Slot(int, str, str, str)
    def exportTranslationMemory(self, request_id: int, dest_path: str,
                                kind: str = "auto",
                                memory_path: str = "") -> None:
        try:
            from ..textio.transmem import TranslationMemory
            tm = TranslationMemory(memory_path or None)
            k = str(kind or "auto").strip().lower()
            if k == "auto":
                low = str(dest_path or "").lower()
                k = "tmx" if low.endswith((".tmx", ".xml")) else "csv"
            if k == "tmx":
                count = tm.export_tmx(dest_path)
            else:
                count = tm.export_csv(dest_path)
            stats = tm.stats()
            stats["exported"] = int(count)
            self.translationMemoryExportReady.emit(
                request_id, True,
                f"Exported {count} translation memory entr"
                f"{'y' if count == 1 else 'ies'}", stats)
        except Exception as exc:
            self.translationMemoryExportReady.emit(
                request_id, False, str(exc)[:240], {})

    @Slot(int, str)
    def translationMemoryStats(self, request_id: int, memory_path: str = "") -> None:
        try:
            from ..textio.transmem import TranslationMemory
            tm = TranslationMemory(memory_path or None)
            stats = tm.stats()
        except Exception as exc:
            stats = {"entries": 0, "count": 0, "lookups": 0, "hits": 0,
                     "misses": 0, "error": str(exc)[:200]}
        self.translationMemoryStatsReady.emit(request_id, stats)

    # -- translation cache controls (worker-thread safe) -------------------
    @staticmethod
    def _default_cache_dir() -> Path:
        return (Path(os.environ.get("XDG_CACHE_HOME")
                     or str(Path.home() / ".cache")) / "crescent")

    def _live_cache(self):
        pipeline = self.pipeline
        if pipeline is None:
            return None
        chain = getattr(pipeline, "chain", None)
        cache = getattr(chain, "cache", None)
        return cache

    def _cache_enabled_target(self) -> bool:
        if self.cfg is not None:
            try:
                return bool(self.cfg.use_trans_cache)
            except Exception:
                pass
        chain = getattr(self.pipeline, "chain", None)
        return bool(getattr(chain, "use_cache", True))

    @staticmethod
    def _disk_cache_stats(base: Path) -> dict:
        from ..translate.cache import KEY_SCHEMA_VERSION, TranslationCache

        sqlite_path = base / "trans_cache.sqlite"
        disk_present = sqlite_path.exists()
        disk_entries = None
        disk_bytes = 0
        for path in (sqlite_path, Path(f"{sqlite_path}-wal"),
                     Path(f"{sqlite_path}-shm")):
            try:
                disk_bytes += path.stat().st_size
            except OSError:
                continue
        if disk_present:
            cache = None
            try:
                cache = TranslationCache(base)
                stats = cache.stats()
                disk_entries = stats.get("disk_entries")
                disk_present = bool(stats.get("disk_present"))
                disk_bytes = int(stats.get("disk_bytes", disk_bytes) or 0)
            except Exception:
                pass
            finally:
                if cache is not None:
                    try:
                        cache.close()
                    except Exception:
                        pass
        return {
            "memory_entries": 0,
            "memory_limit": 2000,
            "disk_entries": disk_entries,
            "disk_present": disk_present,
            "disk_bytes": disk_bytes,
            "hits": 0,
            "misses": 0,
            "schema_version": KEY_SCHEMA_VERSION,
        }

    def _cache_stats_snapshot(self) -> dict:
        cache = self._live_cache()
        if cache is not None:
            try:
                stats = dict(cache.stats())
            except Exception:
                stats = self._disk_cache_stats(self._default_cache_dir())
            stats["enabled"] = True
            stats["available"] = True
            stats["status"] = "ready"
            return stats
        stats = self._disk_cache_stats(self._default_cache_dir())
        enabled = self._cache_enabled_target()
        stats["enabled"] = False
        stats["available"] = False
        stats["status"] = "unavailable" if enabled else "disabled"
        return stats

    @Slot(int)
    def cacheStats(self, request_id: int) -> None:
        try:
            stats = self._cache_stats_snapshot()
        except Exception as exc:
            stats = {
                "memory_entries": 0, "memory_limit": 2000,
                "disk_entries": None, "disk_present": False, "disk_bytes": 0,
                "hits": 0, "misses": 0, "schema_version": 0,
                "enabled": False, "available": False, "status": "error",
                "error": str(exc)[:160],
            }
        self.cacheStatsReady.emit(request_id, stats)

    @Slot(int)
    def clearCache(self, request_id: int) -> None:
        try:
            cache = self._live_cache()
            if cache is not None:
                cache.clear()
                self.cacheClearReady.emit(
                    request_id, True, "Translation cache cleared",
                    self._cache_stats_snapshot())
                return
            base = self._default_cache_dir()
            sqlite_path = base / "trans_cache.sqlite"
            if sqlite_path.exists():
                from ..translate.cache import TranslationCache
                disk_cache = TranslationCache(base)
                try:
                    disk_cache.clear()
                finally:
                    disk_cache.close()
                message = ("On-disk translation cache cleared"
                           if self._cache_enabled_target()
                           else "Translation cache disabled — cleared on-disk cache")
                self.cacheClearReady.emit(
                    request_id, True, message,
                    self._cache_stats_snapshot())
                return
            self.cacheClearReady.emit(
                request_id, True, "Translation cache is disabled — nothing to clear",
                self._cache_stats_snapshot())
        except Exception as exc:
            self.cacheClearReady.emit(
                request_id, False, f"Cache clear failed: {str(exc)[:160]}",
                self._cache_stats_snapshot())

    # -- Argos offline model manager --------------------------------------
    @staticmethod
    def _argos_mod():
        from ..translate import argos as argos_mod
        return argos_mod

    def _argos_snapshot(self) -> dict:
        try:
            return dict(self._argos_mod().manager_snapshot())
        except Exception as exc:
            return {
                "available": False,
                "installed": False,
                "status": "error",
                "error": str(exc)[:300],
                "installed_pairs": [],
                "installed_packages": [],
            }

    @staticmethod
    def _argos_busy_snapshot(message: str) -> dict:
        return {
            "available": True,
            "installed": True,
            "status": "busy",
            "busy": True,
            "error": message,
            "installed_pairs": [],
            "installed_packages": [],
        }

    @Slot(int)
    def listArgos(self, request_id: int) -> None:
        """List installed Argos language packages off the GUI thread."""
        with self._argos_lock:
            busy = self._argos_active is not None
        if busy:
            self.argosListReady.emit(
                request_id,
                self._argos_busy_snapshot(
                    "Another Argos model operation is already running"),
            )
            return
        self.argosListReady.emit(request_id, self._argos_snapshot())

    @Slot(int)
    def listArgosModels(self, request_id: int) -> None:
        self.listArgos(request_id)

    @Slot(int, str, str)
    def installArgosPackage(self, request_id: int, from_code: str,
                            to_code: str) -> None:
        self.installArgos(request_id, from_code, to_code)

    @Slot(int, str, str)
    def removeArgosPackage(self, request_id: int, from_code: str,
                           to_code: str) -> None:
        self.removeArgos(request_id, from_code, to_code)

    def _start_argos_operation(self, kind: str, request_id: int, runner) -> None:
        with self._argos_lock:
            if self._argos_active is not None:
                busy = True
                cancel = None
            else:
                busy = False
                cancel = Event()
                self._argos_active = {
                    "id": request_id, "kind": kind, "cancel": cancel,
                }
        if busy:
            message = "Another Argos model operation is already running"
            snapshot = self._argos_busy_snapshot(message)
            if kind == "install":
                self.argosInstallReady.emit(request_id, False, message, snapshot)
            else:
                self.argosRemoveReady.emit(request_id, False, message, snapshot)
            return

        def progress(fraction, message) -> None:
            if cancel.is_set():
                return
            with self._argos_lock:
                active = self._argos_active
                if active is None or active.get("id") != request_id:
                    return
            try:
                self.argosProgress.emit(
                    request_id, max(0.0, min(1.0, float(fraction))), str(message))
            except Exception:
                pass

        def run() -> None:
            try:
                ok, message = runner(cancel, progress)
            except Exception as exc:
                argos_mod = self._argos_mod()
                cancelled_cls = getattr(argos_mod, "ArgosCancelled", None)
                if isinstance(cancelled_cls, type) and isinstance(exc, cancelled_cls):
                    ok = False
                    message = str(exc) or "Argos model operation cancelled"
                else:
                    ok = False
                    message = str(exc)[:300] or "Argos model operation failed"
            snapshot = self._argos_snapshot()
            with self._argos_lock:
                active = self._argos_active
                if active is not None and active.get("id") == request_id:
                    self._argos_active = None
            if kind == "install":
                self.argosInstallReady.emit(
                    request_id, bool(ok), str(message), snapshot)
            else:
                self.argosRemoveReady.emit(
                    request_id, bool(ok), str(message), snapshot)

        # Model downloads/installs run on their own daemon thread so they
        # never block the pipeline's worker thread or delay cancellation.
        # Without a Qt application (direct unit-test calls) run synchronously
        # so signals are delivered immediately on the calling thread.
        from PySide6.QtCore import QCoreApplication
        if QCoreApplication.instance() is None:
            run()
            return
        Thread(
            target=run,
            name=f"crescent-argos-{kind}-{request_id}",
            daemon=True,
        ).start()

    @Slot(int, str, str)
    def installArgos(self, request_id: int, from_code: str, to_code: str) -> None:
        """Download and install one Argos language package off the UI thread."""
        def runner(cancel, progress):
            argos_mod = self._argos_mod()
            info = argos_mod.install_language_package(
                from_code, to_code, progress=progress, cancel=cancel)
            label = str((info or {}).get("label") or f"{from_code} → {to_code}")
            return True, f"Installed Argos {label}"
        self._start_argos_operation("install", request_id, runner)

    @Slot(int, str, str)
    def removeArgos(self, request_id: int, from_code: str, to_code: str) -> None:
        """Remove one installed Argos language package off the UI thread."""
        def runner(cancel, progress):
            argos_mod = self._argos_mod()
            if cancel.is_set():
                raise argos_mod.ArgosCancelled("Argos model operation cancelled")
            info = argos_mod.remove_language_package(from_code, to_code)
            label = str((info or {}).get("label") or f"{from_code} → {to_code}")
            return True, f"Removed Argos {label}"
        self._start_argos_operation("remove", request_id, runner)

    @Slot()
    def cancelArgos(self) -> None:
        self.cancelAllArgos()

    def cancelAllArgos(self) -> None:
        """Thread-safe cancellation hook used by controller shutdown."""
        with self._argos_lock:
            active = self._argos_active
        if active is not None:
            try:
                active["cancel"].set()
            except Exception:
                pass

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

    @Slot(object)
    def selfTest(self, portal_frame=None) -> None:
        if self.pipeline is None or self.profile is None:
            self.selfTestStage.emit("pipeline", False, 0, "Not configured")
            return
        t0 = time.perf_counter()
        if not self.profile.region.valid() and not self.profile.all_regions():
            self.selfTestStage.emit("capture", False, 0, "No capture region set — pick a region first")
            self.selfTestStage.emit("ocr", False, 0, "__skipped__Capture did not run")
            self.selfTestStage.emit("translate", False, 0, "__skipped__Capture did not run")
            return
        try:
            cap = self.capture.grab(self.profile, portal_frame=portal_frame)
            if cap is None:
                self.selfTestStage.emit("capture", False, _ms(t0), "No capture backend (check portal / grim / mss)")
                self.selfTestStage.emit("ocr", False, 0, "__skipped__Capture failed")
                self.selfTestStage.emit("translate", False, 0, "__skipped__Capture failed")
                return
            self.selfTestStage.emit("capture", True, _ms(t0), f"{cap.backend} · {cap.width}×{cap.height}")

            t1 = time.perf_counter()
            res = self.pipeline.run(self._cap_image(cap), [],
                                    capture_backend=cap.backend, capture_ms=cap.ms)
            stage_detail = " · ".join(
                f"{k}={v}ms" for k, v in res.timings.items() if k.startswith("ocr_"))
            ocr_text = res.src[:60] if res.src else "no text detected"
            self.selfTestStage.emit(
                "ocr", bool(res.src), _ms(t1),
                f"{res.ocr_engine} · {len(res.boxes)} boxes · {ocr_text}"
                + (f" · {stage_detail}" if stage_detail else ""))
            if not res.src:
                self.selfTestStage.emit("translate", False, 0, "__skipped__OCR found no text to translate")
                return
            self.selfTestStage.emit(
                "translate", bool(res.dst) and not res.error, int(res.timings.get("translate", 0)),
                f"{res.provider or 'none'} · {res.dst[:60] or res.error[:80]}")
        except Exception as exc:
            self.selfTestStage.emit("pipeline", False, _ms(t0), f"Self-test error: {exc}")

    @Slot()
    def resetTranslationState(self) -> None:
        """Drop the dedup memory so the next OCR retranslates.

        Also resets the frame gate, the periodic hash and the trigger
        settle memory: pause/resume must not leave a static scene
        permanently "already OCR'd", and a new capture source makes the
        previous pixels meaningless.
        """
        try:
            if self.gate is not None:
                self.gate.reset()
        except Exception:
            pass
        self._last_periodic_hash = None
        self._trigger_last = None
        try:
            if self.pipeline is not None:
                self.pipeline._last = None
        except Exception:
            pass

    @Slot()
    def resetTriggerState(self) -> None:
        """Forget the last settle-poll frame so a new trigger burst starts
        from the current pixels (Luna re-waits for stability each trigger)."""
        self._trigger_last = None

    def _dict_config(self) -> tuple[str, str, str, bool, bool]:
        cfg = self.cfg
        source = str(getattr(cfg, "dict_source", "auto") or "auto")
        path = str(getattr(cfg, "dict_jmdict_path", "") or "")
        online = bool(getattr(cfg, "dict_online_fallback", True))
        use_tokenizer = bool(getattr(cfg, "dict_tokenizer", True))
        language = ""
        if self.profile is not None:
            language = str(getattr(self.profile, "src_lang", "") or "")
        if not language and cfg is not None:
            language = str(getattr(cfg, "src_lang", "") or "")
        return source, language or "auto", path, online, use_tokenizer

    def _dict_status_snapshot(self) -> dict:
        from ..dict import service as dict_service
        path = str(getattr(self.cfg, "dict_jmdict_path", "") or "") or None
        return dict_service.diagnostics(jmdict_path=path)

    @Slot(int, str)
    def lookupWord(self, req_id: int, word: str) -> None:
        """Run unified dictionary lookup off the GUI thread."""
        try:
            from ..dict import service as dict_service
            source, language, path, online, use_tokenizer = self._dict_config()
            rows = dict_service.lookup(
                word,
                language=language,
                source=source,
                timeout=10.0,
                limit=5,
                online=online,
                use_tokenizer=use_tokenizer,
                jmdict_path=path or None,
            )[:5]
            self.dictReady.emit(req_id, word, rows, "")
        except Exception as e:
            self.dictReady.emit(req_id, word, [], str(e))

    @Slot(int)
    def dictStatus(self, req_id: int) -> None:
        try:
            self.dictStatusReady.emit(req_id, self._dict_status_snapshot(), "")
        except Exception as e:
            self.dictStatusReady.emit(req_id, {}, str(e))

    @Slot(int, bool)
    def downloadJmdict(self, req_id: int, force: bool) -> None:
        try:
            from ..dict import service as dict_service
            path = str(getattr(self.cfg, "dict_jmdict_path", "") or "") or None
            result = dict_service.download_jmdict(
                source="jmdict", force=bool(force), jmdict_path=path)
            ok = bool(result.get("ok"))
            if ok:
                entries = result.get("entries")
                detail = f" ({entries} entries)" if entries else ""
                message = ("Offline dictionary updated" if force
                           else "Offline dictionary ready") + detail
            else:
                message = str(result.get("error") or "Dictionary download failed")
            self.dictDownloadReady.emit(
                req_id, ok, message, self._dict_status_snapshot())
        except Exception as e:
            self.dictDownloadReady.emit(req_id, False, str(e), {})

    @Slot(int, str)
    def importYomitan(self, req_id: int, path: str) -> None:
        try:
            from ..dict import service as dict_service
            result = dict_service.import_yomitan(path)
            ok = bool(result.get("ok"))
            if ok:
                title = str(result.get("title") or "dictionary")
                entries = result.get("entries")
                detail = f" ({entries} entries)" if entries else ""
                message = f"Imported Yomitan dictionary: {title}{detail}"
            else:
                message = str(result.get("error") or "Yomitan import failed")
            self.dictImportReady.emit(
                req_id, ok, message, self._dict_status_snapshot())
        except Exception as e:
            self.dictImportReady.emit(req_id, False, str(e), {})

    @Slot(int, str)
    def removeYomitan(self, req_id: int, identifier: str) -> None:
        try:
            from ..dict import service as dict_service
            result = dict_service.remove_yomitan(identifier)
            ok = bool(result.get("ok"))
            if ok:
                title = str(result.get("title") or result.get("id")
                            or identifier)
                message = f"Removed Yomitan dictionary: {title}"
            else:
                message = str(result.get("error") or "Yomitan remove failed")
            self.dictRemoveReady.emit(
                req_id, ok, message, self._dict_status_snapshot())
        except Exception as e:
            self.dictRemoveReady.emit(req_id, False, str(e), {})

    @Slot(int, object)
    def sendAnki(self, req_id: int, payload) -> None:
        """Send one note to AnkiConnect off the GUI thread."""
        try:
            from ..anki.connect import add_note
            data = dict(payload or {})
            tags = data.get("tags") if "tags" in data else None
            if isinstance(tags, str):
                tags = [s.strip() for s in tags.split(",") if s.strip()]
            elif tags is not None:
                tags = [str(t) for t in tags]
            extra_fields = data.get("extra_fields")
            allow_duplicate = data.get("allow_duplicate")
            if allow_duplicate is None and data.get("duplicate_policy"):
                allow_duplicate = (
                    str(data.get("duplicate_policy")).strip().lower() == "allow")
            duplicate_scope = data.get("duplicate_scope")
            if not duplicate_scope and allow_duplicate is not None:
                duplicate_scope = "deck"
            add_note(
                deck=str(data.get("deck") or "Default"),
                model=str(data.get("model") or "Basic"),
                front=str(data.get("front") or ""),
                back=str(data.get("back") or ""),
                tags=tags,
                host=str(data.get("host") or "http://127.0.0.1:8765"),
                front_field=str(data.get("front_field") or "Front"),
                back_field=str(data.get("back_field") or "Back"),
                extra_fields=(extra_fields
                              if isinstance(extra_fields, dict) else None),
                allow_duplicate=(bool(allow_duplicate)
                                 if allow_duplicate is not None else None),
                duplicate_scope=(str(duplicate_scope)
                                 if duplicate_scope else None),
                timeout=float(data.get("timeout") or 10.0),
            )
            self.ankiReady.emit(req_id, True, "Sent to Anki")
        except Exception as e:
            message = str(e) or "Anki failed"
            if "anki" not in message.lower():
                message = f"Anki failed: {message}"
            self.ankiReady.emit(req_id, False, message)

    @Slot(int, object)
    def testAnki(self, req_id: int, payload) -> None:
        """Test AnkiConnect connectivity, deck, note type, and fields."""
        try:
            from ..anki.connect import test_connection
            data = dict(payload or {})
            extra_fields = data.get("extra_fields")
            result = test_connection(
                host=str(data.get("host") or "http://127.0.0.1:8765"),
                deck=str(data.get("deck") or ""),
                model=str(data.get("model") or ""),
                front_field=str(data.get("front_field") or "Front"),
                back_field=str(data.get("back_field") or "Back"),
                extra_fields=extra_fields,
                timeout=float(data.get("timeout") or 10.0),
            )
            message = str((result or {}).get("message")
                          or "Anki connection OK")
            self.ankiTestReady.emit(req_id, True, message)
        except Exception as e:
            message = str(e) or "Anki connection test failed"
            if "anki" not in message.lower():
                message = f"Anki test failed: {message}"
            self.ankiTestReady.emit(req_id, False, message)

    # -- TTS / Piper voice manager ----------------------------------------
    def _run_on_dedicated_thread(self, fn, name: str) -> None:
        """Run TTS work off the pipeline QThread; inline without a Qt app."""
        from PySide6.QtCore import QCoreApplication
        if QCoreApplication.instance() is None:
            fn()
            return
        Thread(target=fn, name=name, daemon=True).start()

    @Slot(int, str)
    def listTtsVoices(self, request_id: int, engine: str = "") -> None:
        """Return discovered TTS voices and engine availability."""
        def run():
            try:
                from ..tts import voices as voices_mod
                snapshot = dict(voices_mod.voice_snapshot(str(engine or "")))
            except Exception as exc:
                snapshot = {
                    "voices": [],
                    "engines": [],
                    "available_engines": [],
                    "optional": {},
                    "errors": {},
                    "error": str(exc)[:300],
                }
            try:
                self.ttsVoicesReady.emit(int(request_id), snapshot)
            except Exception:
                pass

        self._run_on_dedicated_thread(
            run, f"crescent-tts-voices-{request_id}")

    @Slot(int, str, object)
    def speakTts(self, request_id: int, text: str, options) -> None:
        """Speak on a dedicated daemon thread so capture/OCR stay responsive."""
        opts = dict(options or {}) if isinstance(options, dict) else {}
        cancel = Event()
        with self._tts_lock:
            previous = self._tts_speak_active
            self._tts_speak_active = {
                "id": int(request_id),
                "cancel": cancel,
            }
        if previous is not None:
            try:
                previous["cancel"].set()
            except Exception:
                pass
            try:
                from ..tts.speak import stop as stop_speech
                stop_speech()
            except Exception:
                pass

        engine = str(opts.get("engine", "auto") or "auto")
        voice = str(opts.get("voice", "") or "")
        try:
            rate = int(opts.get("rate", 175) or 175)
        except (TypeError, ValueError):
            rate = 175
        duck = bool(opts.get("duck", False))
        try:
            duck_volume = int(opts.get("duck_volume", 30) or 30)
        except (TypeError, ValueError):
            duck_volume = 30

        def run():
            ok = False
            used_engine = ""
            error = ""
            try:
                from ..tts.speak import speak_with_result
                result = speak_with_result(
                    str(text or ""),
                    engine=engine,
                    voice=voice,
                    rate=rate,
                    duck=duck,
                    duck_volume=duck_volume,
                    cancel=cancel,
                )
                ok = bool(result.ok)
                used_engine = str(result.engine or "")
                error = str(result.error or "")
            except Exception as exc:
                error = (
                    f"Speech failed: {str(exc).strip() or type(exc).__name__}")
            with self._tts_lock:
                active = self._tts_speak_active
                if active is not None and active.get("id") == int(request_id):
                    self._tts_speak_active = None
            try:
                self.ttsSpeakReady.emit(
                    int(request_id), bool(ok), str(used_engine), str(error))
            except Exception:
                pass

        self._run_on_dedicated_thread(
            run, f"crescent-tts-speak-{request_id}")

    @Slot()
    def cancelTtsSpeech(self) -> None:
        """Cancel the active speech request and terminate its subprocess."""
        with self._tts_lock:
            active = self._tts_speak_active
        if active is not None:
            try:
                active["cancel"].set()
            except Exception:
                pass
        try:
            from ..tts.speak import stop as stop_speech
            stop_speech()
        except Exception:
            pass

    stopTts = cancelTtsSpeech

    @staticmethod
    def _piper_snapshot() -> dict:
        try:
            from ..tts import voices as voices_mod
            return dict(voices_mod.piper_manager_snapshot())
        except Exception as exc:
            return {
                "available": False,
                "installed": False,
                "status": "error",
                "error": str(exc)[:300] or "Piper voice manager failed",
                "voices": [],
                "installed_voices": [],
                "managed_dir": "",
                "cache_dir": "",
                "base_url": "",
            }

    @staticmethod
    def _piper_busy_snapshot(message: str) -> dict:
        return {
            "available": True,
            "installed": True,
            "status": "busy",
            "busy": True,
            "error": message,
            "voices": [],
            "installed_voices": [],
            "managed_dir": "",
            "cache_dir": "",
            "base_url": "",
        }

    @Slot(int)
    def listPiperVoices(self, request_id: int) -> None:
        """List installed/managed Piper voice models off the UI thread."""
        with self._piper_lock:
            busy = self._piper_active is not None
        if busy:
            self.piperListReady.emit(
                request_id,
                self._piper_busy_snapshot(
                    "Another Piper voice operation is already running"),
            )
            return

        def run():
            try:
                self.piperListReady.emit(int(request_id), self._piper_snapshot())
            except Exception:
                pass

        self._run_on_dedicated_thread(
            run, f"crescent-piper-list-{request_id}")

    def _start_piper_operation(self, kind: str, request_id: int, runner) -> None:
        signals = {
            "download": self.piperDownloadReady,
            "import": self.piperImportReady,
            "remove": self.piperRemoveReady,
        }
        ready_signal = signals.get(kind, self.piperDownloadReady)
        with self._piper_lock:
            if self._piper_active is not None:
                busy = True
                cancel = None
            else:
                busy = False
                cancel = Event()
                self._piper_active = {
                    "id": int(request_id),
                    "kind": kind,
                    "cancel": cancel,
                }
        if busy:
            message = "Another Piper voice operation is already running"
            ready_signal.emit(
                int(request_id), False, message,
                self._piper_busy_snapshot(message))
            return

        def progress(fraction, message) -> None:
            if cancel.is_set():
                return
            with self._piper_lock:
                active = self._piper_active
                if active is None or active.get("id") != int(request_id):
                    return
            try:
                self.piperProgress.emit(
                    int(request_id),
                    max(0.0, min(1.0, float(fraction))),
                    str(message),
                )
            except Exception:
                pass

        def run() -> None:
            try:
                ok, message = runner(cancel, progress)
            except Exception as exc:
                try:
                    from ..tts import voices as voices_mod
                    cancelled_cls = (
                        getattr(voices_mod, "PiperCancelled", None)
                        or getattr(voices_mod, "PiperVoiceCancelled", None)
                    )
                except Exception:
                    cancelled_cls = None
                if isinstance(cancelled_cls, type) and isinstance(exc, cancelled_cls):
                    ok = False
                    message = str(exc) or "Piper voice operation cancelled"
                else:
                    ok = False
                    message = (
                        str(exc).strip()[:300]
                        or "Piper voice operation failed")
            snapshot = self._piper_snapshot()
            with self._piper_lock:
                active = self._piper_active
                if active is not None and active.get("id") == int(request_id):
                    self._piper_active = None
            try:
                ready_signal.emit(
                    int(request_id), bool(ok), str(message), snapshot)
            except Exception:
                pass

        # Downloads/imports must never block the pipeline QThread.
        self._run_on_dedicated_thread(
            run, f"crescent-piper-{kind}-{request_id}")

    @Slot(int, str, str)
    def downloadPiperVoice(self, request_id: int, voice_id: str,
                           source: str = "") -> None:
        """Download a Piper voice on demand (off the UI/pipeline threads)."""
        raw_source = str(source or "").strip()

        def runner(cancel, progress):
            from ..tts import voices as voices_mod
            if cancel.is_set():
                raise voices_mod.PiperCancelled(
                    "Piper voice download cancelled")
            url = ""
            base_url = ""
            local_source = ""
            if raw_source.startswith(("http://", "https://")):
                if raw_source.endswith((".onnx", ".onnx.json")):
                    url = raw_source
                else:
                    base_url = raw_source
            elif raw_source:
                local_source = raw_source
            info = voices_mod.download_piper_voice(
                voice_id,
                url=url,
                source=local_source,
                base_url=base_url,
                progress=progress,
                cancel=cancel,
            )
            info = info if isinstance(info, dict) else {}
            label = str(info.get("name") or info.get("id") or voice_id)
            return True, f"Downloaded Piper voice {label}"

        self._start_piper_operation("download", request_id, runner)

    @Slot(int, str, str)
    def importPiperVoice(self, request_id: int, path: str,
                         voice_id: str = "") -> None:
        """Import a local Piper .onnx model into the managed folder."""
        def runner(cancel, progress):
            from ..tts import voices as voices_mod
            if cancel.is_set():
                raise voices_mod.PiperCancelled(
                    "Piper voice import cancelled")
            info = voices_mod.import_piper_voice(
                path,
                voice_id=str(voice_id or ""),
                progress=progress,
                cancel=cancel,
            )
            info = info if isinstance(info, dict) else {}
            label = str(info.get("name") or info.get("id") or voice_id
                        or "voice")
            return True, f"Imported Piper voice {label}"

        self._start_piper_operation("import", request_id, runner)

    @Slot(int, str)
    def removePiperVoice(self, request_id: int, voice_id: str) -> None:
        """Delete a managed Piper voice model and its config."""
        def runner(cancel, progress):
            from ..tts import voices as voices_mod
            if cancel.is_set():
                raise voices_mod.PiperCancelled(
                    "Piper voice operation cancelled")
            info = voices_mod.remove_piper_voice(voice_id)
            info = info if isinstance(info, dict) else {}
            label = str(info.get("id") or voice_id or "voice")
            return True, f"Removed Piper voice {label}"

        self._start_piper_operation("remove", request_id, runner)

    @Slot()
    def cancelPiperOperation(self) -> None:
        with self._piper_lock:
            active = self._piper_active
        if active is not None:
            try:
                active["cancel"].set()
            except Exception:
                pass

    cancelAllPiper = cancelPiperOperation

    def cancelAllTts(self) -> None:
        """Thread-safe shutdown hook: stop speech and cancel Piper operations."""
        self.cancelTtsSpeech()
        self.cancelPiperOperation()
