"""QObject adapter for background capture/OCR/translation/auxiliary work."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QObject, Signal, Slot

from ...config import AppConfig, Profile
from ...frame_gate import FrameGate
from ...pipeline import CaptureService, TranslationPipeline
from . import (
    anki_ops,
    cache_ops,
    dictionary_ops,
    frame,
    provider_ops,
    translation,
    translation_memory,
)
from ._compat import resolve_root_symbol
from .argos_ops import (
    ArgosManager,
    argos_busy_snapshot,
    argos_module,
    argos_snapshot,
)
from .helpers import _get_json, _ms, run_on_dedicated_thread
from .piper_ops import (
    PiperManager,
    piper_busy_snapshot,
    piper_snapshot,
)
from .tts_ops import TtsSpeaker, list_tts_voices


class PipelineWorker(QObject):
    stageChanged = Signal(int, str)
    resultReady = Signal(int, object)
    failed = Signal(int, str)
    skipped = Signal(int)
    providerStatus = Signal(str, bool, str)
    ollamaModels = Signal(list)
    openaiModels = Signal(list)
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
        capture_cls = resolve_root_symbol("CaptureService", CaptureService)
        self.capture = capture_cls(wayland)
        gate_cls = resolve_root_symbol("FrameGate", FrameGate)
        self.gate = gate_cls(stable_ticks=2)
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
        self._shutting_down = False
        self._argos = ArgosManager(
            emit_list=self.argosListReady.emit,
            emit_progress=self.argosProgress.emit,
            emit_install=self.argosInstallReady.emit,
            emit_remove=self.argosRemoveReady.emit,
        )
        self._tts = TtsSpeaker(emit_ready=self.ttsSpeakReady.emit)
        self._piper = PiperManager(
            emit_list=self.piperListReady.emit,
            emit_progress=self.piperProgress.emit,
            emit_download=self.piperDownloadReady.emit,
            emit_import=self.piperImportReady.emit,
            emit_remove=self.piperRemoveReady.emit,
        )

    @Slot(object, object)
    def configure(self, cfg_dict, profile_dict) -> None:
        cfg_cls = resolve_root_symbol("AppConfig", AppConfig)
        profile_cls = resolve_root_symbol("Profile", Profile)
        self.cfg = cfg_cls.from_dict(dict(cfg_dict or {}))
        self.profile = profile_cls.from_dict(dict(profile_dict or {}))
        self._draft_enabled_plugins = None
        self.capture.backend = (self.cfg.capture_backend or "auto").strip().lower()
        pipeline_cls = resolve_root_symbol("TranslationPipeline", TranslationPipeline)
        if self.pipeline is not None and callable(getattr(self.pipeline, "reconfigure", None)):
            need_warmup = self.pipeline.reconfigure(self.cfg, self.profile)
        else:
            self.pipeline = pipeline_cls(self.cfg, self.profile)
            need_warmup = True
        # Luna's three automation methods. Only analysis settles on frame
        # similarity: period must honor "OCR once per poll interval" (the
        # fuzzy gate used to run there too and swallowed real dialogue
        # changes), and trigger only waits for a settled frame.
        self._auto_mode, self._trigger_threshold, self.gate = frame.build_gate(
            self.cfg, self.profile)
        self._last_periodic_hash = None
        self._trigger_last = None
        if (
            need_warmup
            and not self._shutting_down
            and os.environ.get("CRESCENT_SKIP_WARMUP") != "1"
        ):
            try:
                self.pipeline.warmup()
            except Exception:
                pass

    @staticmethod
    def _cap_image(cap):
        return frame.cap_image(cap)

    @staticmethod
    def _combined_hash(caps) -> str:
        """Hash captured regions without forcing a PNG encode for raw frames."""
        return frame.combined_hash(caps)

    def _signature(self, image):
        """MSSIM grayscale array, bytes fallback, or None."""
        return frame.signature(image)

    def _combined_signature(self, caps):
        """Compute a frame signature covering all captured regions."""
        return frame.combined_signature(caps)

    def _allow_frame_sig(self, sig) -> bool:
        """Apply analysis or trigger frame gating to a computed signature."""
        allowed, self._trigger_last = frame.allow_frame_sig(
            sig,
            auto_mode=self._auto_mode,
            gate=self.gate,
            trigger_threshold=self._trigger_threshold,
            trigger_last=self._trigger_last,
        )
        return allowed

    def _invalidate_frame_gate(self) -> None:
        """Re-arm frame gating so a failed frame retries on the next tick."""
        if self._auto_mode == "period":
            self._last_periodic_hash = None
        elif self._auto_mode == "analysis" and self.gate is not None:
            try:
                self.gate._ocr = None
            except Exception:
                try:
                    self.gate.reset()
                except Exception:
                    pass
        elif self._auto_mode == "trigger":
            self._trigger_last = None

    @Slot(int, object, object, bool)
    def process(self, request_id: int, portal_frame, context, force: bool) -> None:
        if self.pipeline is None or self.profile is None:
            self.failed.emit(request_id, "Pipeline not configured")
            return
        gate_touched = False
        try:
            # No region selected yet: stay idle instead of erroring or
            # capturing the desktop.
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
            # at the wrong pixels.
            if (isinstance(portal_frame, dict)
                    and portal_frame.get("frame") is None
                    and portal_frame.get("required", False)):
                self.skipped.emit(request_id)
                return
            self.stageChanged.emit(request_id, "capture")
            fast_sig = None
            caps_sig = None
            capture_cls = resolve_root_symbol("CaptureService", CaptureService)
            if (not force and self._auto_mode in ("analysis", "trigger")
                    and isinstance(portal_frame, dict)
                    and portal_frame.get("frame") is not None
                    and type(self.capture) is capture_cls):
                fast_sig = self.capture.portal_gray_signatures(self.profile, portal_frame)
            if fast_sig is not None:
                if not self._allow_frame_sig(fast_sig):
                    self.skipped.emit(request_id)
                    return
                gate_touched = True
                caps = self.capture.grab_all(self.profile, portal_frame)
                if not caps:
                    self._invalidate_frame_gate()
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
                        gate_touched = True
                    else:
                        # Period: skip only a byte-identical repeat of the last
                        # OCR'd capture — a static screen costs one hash compare.
                        # Any real change OCRs on this very tick; the
                        # text gate keeps identical text from re-translating.
                        combined = self._combined_hash(caps)
                        if combined == self._last_periodic_hash:
                            self.skipped.emit(request_id)
                            return
                        self._last_periodic_hash = combined
                        gate_touched = True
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
            has_error = bool(getattr(res, "error", ""))
            if (force and not has_error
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
            if has_error or partial_errors:
                # A failed translation (single-region error, multi-region
                # partial failure, or exception) must retry on the next tick
                # even when the frame itself is unchanged.
                self._invalidate_frame_gate()
            self.resultReady.emit(request_id, res)
        except Exception as e:  # pragma: no cover - defensive
            if gate_touched:
                self._invalidate_frame_gate()
            self.failed.emit(request_id, str(e))
        finally:
            self.stageChanged.emit(request_id, "idle")

    @staticmethod
    def _job_translation_memory(chain, store_path: str | None = None):
        """Use the chain's shared TM; fall back to a fresh store for stubs."""
        return translation_memory.job_translation_memory(chain, store_path)

    def _memory_lookup(self, chain, src: str, dst: str, text: str,
                       store_path: str | None = None) -> str | None:
        return translation_memory.memory_lookup(
            chain, src, dst, text, store_path,
            tm_getter=self._job_translation_memory)

    @Slot(int, object)
    def translateInput(self, request_id: int, job) -> None:
        """Translate text/files/images using the configured pipeline, off-UI."""
        def oneshot_fn(rid, job_data, cfg, profile, cancel, **kwargs):
            del kwargs
            return self._translate_oneshot(
                rid, job_data, cfg, profile, cancel)

        def file_fn(path, cfg, profile, chain, cancel, **kwargs):
            return self._translate_file(
                path, cfg, profile, chain, cancel,
                memory_path=kwargs.get("memory_path"),
                on_progress=kwargs.get("on_progress"))

        translation.translate_input(
            request_id, job,
            pipeline=self.pipeline,
            capture=self.capture,
            emit_ready=self.inputReady.emit,
            emit_progress=self.inputProgress.emit,
            emit_stage=self.stageChanged.emit,
            cap_image=self._cap_image,
            memory_lookup=self._memory_lookup,
            oneshot_fn=oneshot_fn,
            file_fn=file_fn,
        )

    def _translate_oneshot(self, request_id: int, job: dict, cfg: AppConfig,
                           profile: Profile, cancel):
        """One-shot OCR+translation for a temp screen rect or image file."""
        return translation.translate_oneshot(
            request_id, job, cfg, profile, cancel,
            pipeline=self.pipeline, capture=self.capture,
            emit_stage=self.stageChanged.emit, cap_image=self._cap_image)

    def _translate_file(self, path: str, cfg: AppConfig, profile: Profile, chain, cancel,
                        *, memory_path: str | None = None, on_progress=None):
        return translation.translate_file(
            path, cfg, profile, chain, cancel,
            memory_path=memory_path,
            on_progress=on_progress,
            memory_lookup=self._memory_lookup,
        )

    @Slot(object)
    def setProviderDraft(self, providers) -> None:
        """Remember the unsaved settings draft provider instances."""
        self._draft_providers = provider_ops.normalize_draft_providers(providers)

    @Slot(object)
    def setPluginDraft(self, enabled_plugins) -> None:
        """Remember unsaved settings-draft plugin opt-ins for provider checks."""
        self._draft_enabled_plugins = provider_ops.normalize_draft_plugins(
            enabled_plugins)

    def _effective_enabled_plugins(self) -> list[str]:
        return provider_ops.effective_enabled_plugins(
            self.cfg, self._draft_enabled_plugins)

    @Slot(int, object)
    def listPlugins(self, request_id: int, enabled_plugins) -> None:
        """Worker-thread plugin discovery/validation."""
        snapshot = provider_ops.list_plugins_snapshot(enabled_plugins)
        self.pluginsListReady.emit(int(request_id), snapshot)

    def _provider_instance_for_check(self, name: str):
        return provider_ops.provider_instance_for_check(
            self.cfg, self._draft_providers, name)

    def _check_provider_instance(self, name: str, instance, *,
                                 host: str = "", model: str = "",
                                 key: str = "") -> None:
        """Test one configured provider instance with optional draft overrides."""
        ok, detail = provider_ops.check_provider_instance(
            self.cfg, self._draft_enabled_plugins, name, instance,
            host=host, model=model, key=key)
        self.providerStatus.emit(name, ok, detail)

    @Slot(str, str, str, str)
    def checkProvider(self, name: str, ollama_host: str = "",
                      ollama_model: str = "", deepl_key: str = "") -> None:
        if self.cfg is None:
            self.providerStatus.emit(name, False, "Not configured")
            return
        try:
            ok, detail = provider_ops.check_provider(
                self.cfg, self._draft_providers, self._draft_enabled_plugins,
                name, ollama_host, ollama_model, deepl_key,
                ollama_models_fn=self._ollama_models)
        except Exception as e:
            self.providerStatus.emit(name, False, str(e)[:160])
            return
        self.providerStatus.emit(name, ok, detail)

    @Slot(int, str, str, str, object)
    def compareAll(self, request_id: int, text: str, src: str, dst: str, context) -> None:
        """Run every enabled engine concurrently."""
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

    # -- translation memory exchange / stats ----------
    @Slot(int, str, str, str)
    def importTranslationMemory(self, request_id: int, source_path: str,
                                kind: str = "auto",
                                memory_path: str = "") -> None:
        ok, message, stats = translation_memory.import_translation_memory(
            source_path, kind, memory_path)
        self.translationMemoryImportReady.emit(request_id, ok, message, stats)

    @Slot(int, str, str, str)
    def exportTranslationMemory(self, request_id: int, dest_path: str,
                                kind: str = "auto",
                                memory_path: str = "") -> None:
        ok, message, stats = translation_memory.export_translation_memory(
            dest_path, kind, memory_path)
        self.translationMemoryExportReady.emit(request_id, ok, message, stats)

    @Slot(int, str)
    def translationMemoryStats(self, request_id: int, memory_path: str = "") -> None:
        stats = translation_memory.translation_memory_stats(memory_path)
        self.translationMemoryStatsReady.emit(request_id, stats)

    # -- translation cache controls -------------------
    @staticmethod
    def _default_cache_dir():
        return cache_ops.default_cache_dir()

    def _live_cache(self):
        return cache_ops.live_cache(self.pipeline)

    def _cache_enabled_target(self) -> bool:
        return cache_ops.cache_enabled_target(self.cfg, self.pipeline)

    @staticmethod
    def _disk_cache_stats(base):
        return cache_ops.disk_cache_stats(base)

    def _cache_stats_snapshot(self) -> dict:
        return cache_ops.cache_stats_snapshot(
            self.cfg, self.pipeline,
            default_cache_dir_fn=self._default_cache_dir)

    @Slot(int)
    def cacheStats(self, request_id: int) -> None:
        stats = cache_ops.cache_stats(
            self.cfg, self.pipeline,
            default_cache_dir_fn=self._default_cache_dir)
        self.cacheStatsReady.emit(request_id, stats)

    @Slot(int)
    def clearCache(self, request_id: int) -> None:
        ok, message, stats = cache_ops.clear_cache(
            self.cfg, self.pipeline,
            default_cache_dir_fn=self._default_cache_dir)
        self.cacheClearReady.emit(request_id, ok, message, stats)

    # -- Argos offline model manager --------------------------------------
    @staticmethod
    def _argos_mod():
        return argos_module()

    def _argos_snapshot(self) -> dict:
        return argos_snapshot()

    @staticmethod
    def _argos_busy_snapshot(message: str) -> dict:
        return argos_busy_snapshot(message)

    @Slot(int)
    def listArgos(self, request_id: int) -> None:
        """List installed Argos language packages off the GUI thread."""
        self._argos.list(request_id)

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
        self._argos.start_operation(kind, request_id, runner)

    @Slot(int, str, str)
    def installArgos(self, request_id: int, from_code: str, to_code: str) -> None:
        """Download and install one Argos language package off the UI thread."""
        self._argos.install(request_id, from_code, to_code)

    @Slot(int, str, str)
    def removeArgos(self, request_id: int, from_code: str, to_code: str) -> None:
        """Remove one installed Argos language package off the UI thread."""
        self._argos.remove(request_id, from_code, to_code)

    @Slot()
    def cancelArgos(self) -> None:
        self.cancelAllArgos()

    def cancelAllArgos(self) -> None:
        """Thread-safe cancellation hook used by controller shutdown."""
        self._argos.cancel()

    @Slot(str)
    def listOllamaModels(self, host: str) -> None:
        try:
            self.ollamaModels.emit(self._ollama_models(host))
        except Exception:
            self.ollamaModels.emit([])

    @Slot(str, str)
    def listOpenaiModels(self, endpoint: str, api_key: str = "") -> None:
        try:
            self.openaiModels.emit(provider_ops.openai_models(endpoint, api_key))
        except Exception:
            self.openaiModels.emit([])

    def _ollama_models(self, host: str | None = None) -> list[str]:
        get_json = resolve_root_symbol("_get_json", _get_json)
        return provider_ops.ollama_models(self.cfg, host, get_json)

    @Slot(object)
    def selfTest(self, portal_frame=None) -> None:
        if self.pipeline is None or self.profile is None:
            self.selfTestStage.emit("pipeline", False, 0, "Not configured")
            return
        ms = resolve_root_symbol("_ms", _ms)
        t0 = time.perf_counter()
        if not self.profile.region.valid() and not self.profile.all_regions():
            self.selfTestStage.emit("capture", False, 0, "No capture region set — pick a region first")
            self.selfTestStage.emit("ocr", False, 0, "__skipped__Capture did not run")
            self.selfTestStage.emit("translate", False, 0, "__skipped__Capture did not run")
            return
        try:
            cap = self.capture.grab(self.profile, portal_frame=portal_frame)
            if cap is None:
                self.selfTestStage.emit("capture", False, ms(t0), "No capture backend; check portal, grim, or mss")
                self.selfTestStage.emit("ocr", False, 0, "__skipped__Capture failed")
                self.selfTestStage.emit("translate", False, 0, "__skipped__Capture failed")
                return
            self.selfTestStage.emit("capture", True, ms(t0), f"{cap.backend} · {cap.width}×{cap.height}")

            t1 = time.perf_counter()
            res = self.pipeline.run(self._cap_image(cap), [],
                                    capture_backend=cap.backend, capture_ms=cap.ms)
            stage_detail = " · ".join(
                f"{k}={v}ms" for k, v in res.timings.items() if k.startswith("ocr_"))
            ocr_text = res.src[:60] if res.src else "no text detected"
            self.selfTestStage.emit(
                "ocr", bool(res.src), ms(t1),
                f"{res.ocr_engine} · {len(res.boxes)} boxes · {ocr_text}"
                + (f" · {stage_detail}" if stage_detail else ""))
            if not res.src:
                self.selfTestStage.emit("translate", False, 0, "__skipped__OCR found no text to translate")
                return
            self.selfTestStage.emit(
                "translate", bool(res.dst) and not res.error, int(res.timings.get("translate", 0)),
                f"{res.provider or 'none'} · {res.dst[:60] or res.error[:80]}")
        except Exception as exc:
            self.selfTestStage.emit("pipeline", False, ms(t0), f"Self-test error: {exc}")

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
        from the current pixels."""
        self._trigger_last = None

    def _dict_config(self) -> tuple[str, str, str, bool, bool]:
        return dictionary_ops.dict_config(self.cfg, self.profile)

    def _dict_status_snapshot(self) -> dict:
        return dictionary_ops.dict_status_snapshot(self.cfg)

    @Slot(int, str)
    def lookupWord(self, req_id: int, word: str) -> None:
        """Run unified dictionary lookup off the GUI thread."""
        try:
            rows = dictionary_ops.lookup_word(self.cfg, self.profile, word)
        except Exception as e:
            self.dictReady.emit(req_id, word, [], str(e))
            return
        self.dictReady.emit(req_id, word, rows, "")

    @Slot(int)
    def dictStatus(self, req_id: int) -> None:
        try:
            self.dictStatusReady.emit(req_id, self._dict_status_snapshot(), "")
        except Exception as e:
            self.dictStatusReady.emit(req_id, {}, str(e))

    @Slot(int, bool)
    def downloadJmdict(self, req_id: int, force: bool) -> None:
        ok, message, stats = dictionary_ops.download_jmdict(self.cfg, force)
        self.dictDownloadReady.emit(req_id, ok, message, stats)

    @Slot(int, str)
    def importYomitan(self, req_id: int, path: str) -> None:
        ok, message, stats = dictionary_ops.import_yomitan(self.cfg, path)
        self.dictImportReady.emit(req_id, ok, message, stats)

    @Slot(int, str)
    def removeYomitan(self, req_id: int, identifier: str) -> None:
        ok, message, stats = dictionary_ops.remove_yomitan(self.cfg, identifier)
        self.dictRemoveReady.emit(req_id, ok, message, stats)

    @Slot(int, object)
    def sendAnki(self, req_id: int, payload) -> None:
        """Send one note to AnkiConnect off the GUI thread."""
        ok, message = anki_ops.send_anki(payload)
        self.ankiReady.emit(req_id, ok, message)

    @Slot(int, object)
    def testAnki(self, req_id: int, payload) -> None:
        """Test AnkiConnect connectivity, deck, note type, and fields."""
        ok, message = anki_ops.test_anki(payload)
        self.ankiTestReady.emit(req_id, ok, message)

    # -- TTS / Piper voice manager ----------------------------------------
    def _run_on_dedicated_thread(self, fn, name: str) -> None:
        """Run TTS work off the pipeline QThread; inline without a Qt app."""
        run_on_dedicated_thread(fn, name)

    @Slot(int, str)
    def listTtsVoices(self, request_id: int, engine: str = "") -> None:
        """Return discovered TTS voices and engine availability."""
        list_tts_voices(request_id, engine, self.ttsVoicesReady.emit)

    @Slot(int, str, object)
    def speakTts(self, request_id: int, text: str, options) -> None:
        """Speak on a dedicated daemon thread so capture/OCR stay responsive."""
        self._tts.speak(request_id, text, options)

    @Slot()
    def cancelTtsSpeech(self) -> None:
        """Cancel the active speech request and terminate its subprocess."""
        self._tts.cancel()

    stopTts = cancelTtsSpeech

    @staticmethod
    def _piper_snapshot() -> dict:
        return piper_snapshot()

    @staticmethod
    def _piper_busy_snapshot(message: str) -> dict:
        return piper_busy_snapshot(message)

    @Slot(int)
    def listPiperVoices(self, request_id: int) -> None:
        """List installed/managed Piper voice models off the UI thread."""
        self._piper.list(request_id)

    def _start_piper_operation(self, kind: str, request_id: int, runner) -> None:
        self._piper.start_operation(kind, request_id, runner)

    @Slot(int, str, str)
    def downloadPiperVoice(self, request_id: int, voice_id: str,
                           source: str = "") -> None:
        """Download a Piper voice on demand."""
        self._piper.download(request_id, voice_id, source)

    @Slot(int, str, str)
    def importPiperVoice(self, request_id: int, path: str,
                         voice_id: str = "") -> None:
        """Import a local Piper .onnx model into the managed folder."""
        self._piper.import_voice(request_id, path, voice_id)

    @Slot(int, str)
    def removePiperVoice(self, request_id: int, voice_id: str) -> None:
        """Delete a managed Piper voice model and its config."""
        self._piper.remove(request_id, voice_id)

    @Slot()
    def cancelPiperOperation(self) -> None:
        self._piper.cancel()

    cancelAllPiper = cancelPiperOperation

    def cancelAllTts(self) -> None:
        """Thread-safe shutdown hook: stop speech and cancel Piper operations."""
        self.cancelTtsSpeech()
        self.cancelPiperOperation()
