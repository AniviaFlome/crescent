"""OCR + translator-chain pipeline with per-stage timings and fallback attempts."""
from __future__ import annotations

import re
import time

from ..capture.region import RawFrame, coerce_raw_frame
from ..config import AppConfig, Profile
from ..ocr.pipeline import OcrPipeline
from ..ocr.rapid import RapidOcrEngine
from ..ocr.recmodels import engine_name_for, prepare_rec_model, select_preset
from ..textutils import levenshtein_distance
from ..translate.chain import ChainResult, TranslationAttempt, TranslatorChain
from ._compat import resolve_root_symbol
from .providers import (
    _effective_cfg_providers,
    _provider_config_key,
    _secret_digest,
    build_chain_from_config,
)
from .types import PipelineResult, _image_size, _ms


class TranslationPipeline:
    """OCR + translator chain with per-stage timings and fallback attempts."""

    def __init__(self, cfg: AppConfig, profile: Profile, *,
                 ocr: OcrPipeline | None = None, chain: TranslatorChain | None = None):
        self.cfg = cfg
        self.profile = profile
        self.ocr = ocr or self._build_ocr()
        self.chain = chain or self._build_chain()
        self._english_ocr: OcrPipeline | None = None  # lazy retry engine
        self._last: tuple[str, str, str] | None = None
        self._ocr_key = self.ocr_config_key(cfg, profile)
        self._chain_key = self.chain_config_key(cfg, profile)

    @staticmethod
    def ocr_config_key(cfg: AppConfig, profile: Profile) -> tuple:
        mode = cfg.ocr_engine if cfg.ocr_engine in (
            "rapid", "manga", "tesseract", "ocrspace", "gvision") else "auto"
        src_lang = cfg.src_for(profile)
        preset = select_preset(getattr(cfg, "ocr_rec_model", ""), src_lang)
        return (
            mode,
            preset,
            bool(getattr(cfg, "ocr_cls_enabled", False)),
            int(getattr(cfg, "ocr_threads", 0) or 0),
            int(getattr(cfg, "ocr_det_limit", 0) or 960),
            bool(getattr(cfg, "ocr_use_cuda", False)),
            int(getattr(cfg, "ocr_max_side", 0) or 1280),
            cfg.ocr_color_mode_for(profile),
            cfg.ocr_vertical_for(profile),
            src_lang if mode in ("tesseract", "auto", "ocrspace") else "",
            str(getattr(cfg, "ocrspace_api_key", "") or "") if mode == "ocrspace" else "",
            str(getattr(cfg, "gvision_api_key", "") or "") if mode == "gvision" else "",
        )

    @staticmethod
    def chain_config_key(cfg: AppConfig, profile: Profile) -> tuple:
        game_ctx, glossary = cfg.effective_game_context(profile)
        providers = resolve_root_symbol(
            "_effective_cfg_providers", _effective_cfg_providers)(cfg)
        provider_key = resolve_root_symbol(
            "_provider_config_key", _provider_config_key)
        secret_digest = resolve_root_symbol("_secret_digest", _secret_digest)
        return (
            tuple(cfg.translators or []),
            tuple(provider_key(p) for p in providers),
            cfg.ollama_host,
            cfg.ollama_model,
            int(getattr(cfg, "ollama_num_predict", 512) or 512),
            bool(getattr(cfg, "llamacpp_managed", True)),
            str(getattr(cfg, "llamacpp_binary", "") or ""),
            str(getattr(cfg, "llamacpp_host", "") or ""),
            str(getattr(cfg, "llamacpp_model_path", "") or ""),
            str(getattr(cfg, "llamacpp_model", "") or ""),
            int(getattr(cfg, "llamacpp_gpu_layers", -1)
                if getattr(cfg, "llamacpp_gpu_layers", -1) is not None else -1),
            int(getattr(cfg, "llamacpp_ctx_size", 4096) or 4096),
            int(getattr(cfg, "llamacpp_threads", 0) or 0),
            secret_digest(getattr(cfg, "deepl_api_key", "")),
            getattr(cfg, "openai_endpoint", ""),
            secret_digest(getattr(cfg, "openai_api_key", "")),
            getattr(cfg, "openai_model", ""),
            getattr(cfg, "libre_host", ""),
            getattr(cfg, "lingva_host", ""),
            str(getattr(cfg, "llm_system_prompt", "") or ""),
            game_ctx,
            tuple((g.get("src", ""), g.get("dst", ""), g.get("note", "")) for g in glossary),
            bool(getattr(cfg, "use_trans_cache", True)),
            float(getattr(cfg, "request_interval", 0.0) or 0.0),
            tuple(getattr(cfg, "enabled_plugins", []) or []),
        )

    def configure(self, cfg: AppConfig, profile: Profile) -> None:
        self.cfg = cfg
        self.profile = profile
        self.ocr = self._build_ocr()
        old_chain = getattr(self, "chain", None)
        self.chain = self._build_chain()
        if old_chain is not None and hasattr(old_chain, "close"):
            old_chain.close()
        self._english_ocr = None
        self._last = None
        self._ocr_key = self.ocr_config_key(cfg, profile)
        self._chain_key = self.chain_config_key(cfg, profile)

    def reconfigure(self, cfg: AppConfig, profile: Profile) -> bool:
        """Update cfg/profile in place; rebuild OCR/chain only when their keys change.

        Returns True when the OCR engine was rebuilt and needs warmup.
        """
        self.cfg = cfg
        self.profile = profile
        self._last = None
        new_ocr_key = self.ocr_config_key(cfg, profile)
        new_chain_key = self.chain_config_key(cfg, profile)
        rebuilt_ocr = False
        if new_ocr_key != getattr(self, "_ocr_key", None):
            self.ocr = self._build_ocr()
            self._english_ocr = None
            self._ocr_key = new_ocr_key
            rebuilt_ocr = True
        if new_chain_key != getattr(self, "_chain_key", None):
            old_chain = getattr(self, "chain", None)
            self.chain = self._build_chain()
            if old_chain is not None and hasattr(old_chain, "close"):
                old_chain.close()
            self._chain_key = new_chain_key
        return rebuilt_ocr

    def warmup(self) -> bool:
        """Pre-load the OCR engine so the first real pass isn't cold."""
        try:
            return bool(self.ocr.warmup())
        except Exception:
            return False

    def _build_ocr(self) -> OcrPipeline:
        mode = self.cfg.ocr_engine if self.cfg.ocr_engine in (
            "rapid", "manga", "tesseract", "ocrspace", "gvision") else "auto"
        src_lang = self.cfg.src_for(self.profile)
        prepare = resolve_root_symbol("prepare_rec_model", prepare_rec_model)
        kind, model_path, keys_path = prepare(
            select_preset(getattr(self.cfg, "ocr_rec_model", ""), src_lang))
        rapid = RapidOcrEngine(
            rec_model_path=model_path,
            rec_keys_path=keys_path,
            use_cls=bool(getattr(self.cfg, "ocr_cls_enabled", False)),
            intra_op_num_threads=int(getattr(self.cfg, "ocr_threads", 0) or 0) or None,
            det_limit_side_len=int(getattr(self.cfg, "ocr_det_limit", 0) or 960),
            # The English CRNN rec model caps input width, so full-width
            # lines get squished and lose their tails; overlapping tiles
            # keep every segment readable. Bundled model needs no splitting.
            split_wide_lines=(kind == "english"),
            use_cuda=bool(getattr(self.cfg, "ocr_use_cuda", False)),
        )
        tesseract = None
        if mode in ("tesseract", "auto"):
            try:
                from ..ocr.tesseract import TesseractEngine
                lang_map = {
                    "Japanese": "jpn+eng",
                    "English": "eng",
                    "Korean": "kor+eng",
                    "Chinese (Simplified)": "chi_sim+eng",
                    "Chinese (Traditional)": "chi_tra+eng",
                    "French": "fra+eng",
                    "German": "deu+eng",
                    "Spanish": "spa+eng",
                    "Portuguese": "por+eng",
                    "Russian": "rus+eng",
                    "Turkish": "tur+eng",
                }
                tesseract = TesseractEngine(lang=lang_map.get(src_lang, "jpn+eng"))
            except Exception:
                tesseract = None
        ocrspace = gvision = None
        if mode in ("ocrspace", "gvision"):
            # Online engines: keyless setups yield an always-empty engine,
            # so a missing key degrades to "no text found", never a crash.
            try:
                if mode == "ocrspace":
                    from ..ocr.online import OcrSpaceEngine
                    ocrspace = OcrSpaceEngine(
                        api_key=str(getattr(self.cfg, "ocrspace_api_key", "") or ""),
                        src_lang=src_lang)
                else:
                    from ..ocr.online import GoogleVisionEngine
                    gvision = GoogleVisionEngine(
                        api_key=str(getattr(self.cfg, "gvision_api_key", "") or ""))
            except Exception:
                pass
        from ..ocr.manga import MangaOcrEngine

        color_mode = self.cfg.ocr_color_mode_for(self.profile)
        vertical_text = self.cfg.ocr_vertical_for(self.profile)
        allow_manga = (src_lang or "").strip().lower() in ("", "auto", "japanese")
        manga = MangaOcrEngine(use_cuda=bool(getattr(self.cfg, "ocr_use_cuda", False)))
        return OcrPipeline(mode=mode, rapid=rapid, manga=manga,
                           tesseract=tesseract,
                           ocrspace=ocrspace, gvision=gvision,
                           max_side=int(getattr(self.cfg, "ocr_max_side", 0) or 1280),
                           engine_name=engine_name_for(kind),
                           color_mode=color_mode,
                           vertical_text=vertical_text,
                           allow_manga_fallback=allow_manga)

    def _ensure_english_ocr(self) -> OcrPipeline | None:
        """Lazy English rec-model pipeline for the spaceless retry.

        Returns None when the primary engine already handles spaces
         or the preset cannot be fetched —
        the caller then keeps the original result. Never raises.
        """
        try:
            if self._english_ocr is not None:
                return self._english_ocr
            if getattr(self.ocr, "engine_name", "") in ("rapid-en", "rapid-custom"):
                return None
            from ..ocr.recmodels import engine_name_for, prepare_rec_model
            kind, model_path, keys_path = prepare_rec_model("english")
            if kind != "english":
                return None
            from ..ocr.rapid import RapidOcrEngine
            rapid = RapidOcrEngine(
                rec_model_path=model_path,
                rec_keys_path=keys_path,
                use_cls=bool(getattr(self.cfg, "ocr_cls_enabled", False)),
                intra_op_num_threads=int(getattr(self.cfg, "ocr_threads", 0) or 0) or None,
                det_limit_side_len=int(getattr(self.cfg, "ocr_det_limit", 0) or 960),
                split_wide_lines=True,
            )
            self._english_ocr = OcrPipeline(
                mode="rapid", rapid=rapid,
                max_side=int(getattr(self.cfg, "ocr_max_side", 0) or 1280),
                engine_name=engine_name_for(kind))
            return self._english_ocr
        except Exception:
            return None

    def _maybe_retry_english(self, image, res):
        """Re-OCR spaceless Latin with the English model."""
        try:
            from ..textutils import looks_spaceless_english
            if not looks_spaceless_english(getattr(res, "text", "")):
                return res
            eng = self._ensure_english_ocr()
            if eng is None:
                return res
            t1 = time.perf_counter()
            retry = eng.run(image)
            try:
                res.stage_ms = {**(getattr(res, "stage_ms", None) or {}),
                                "ocr_retry": (time.perf_counter() - t1) * 1000.0}
            except Exception:
                pass
            new_text = (getattr(retry, "text", "") or "").strip()
            if not new_text:
                return res
            old_letters = len(re.sub(r"[^A-Za-z]", "", getattr(res, "text", "")))
            new_letters = len(re.sub(r"[^A-Za-z]", "", new_text))
            # Accept when the retry restores spaces without losing content:
            # same letter substance, strictly more spaces.
            if (new_text.count(" ") > getattr(res, "text", "").count(" ")
                    and old_letters > 0
                    and abs(new_letters - old_letters) <= 0.3 * old_letters):
                return retry
            return res
        except Exception:
            return res

    def _build_chain(self) -> TranslatorChain:
        return resolve_root_symbol(
            "build_chain_from_config", build_chain_from_config)(
                self.cfg, self.profile)

    def _clean_text(self, text: str) -> str:
        try:
            from ..config import parse_replace_rules
            from ..textprocess import TextProcessor
            tp = TextProcessor(
                remove_controls=bool(getattr(self.cfg, "tp_remove_controls", True)),
                normalize_unicode=bool(getattr(self.cfg, "tp_normalize_unicode", True)),
                strip_html_tags=bool(getattr(self.cfg, "tp_strip_html", True)),
                strip_brace_furigana=bool(getattr(self.cfg, "tp_strip_braces", True)),
                collapse_newlines=bool(getattr(self.cfg, "tp_collapse_newlines", True)),
                dedup_chars=bool(getattr(self.cfg, "tp_dedup", True)),
                dedup_lines=bool(getattr(self.cfg, "tp_dedup", True)),
                dedup_progressive=bool(getattr(self.cfg, "tp_dedup", True)),
                rules=parse_replace_rules(getattr(self.cfg, "replace_rules_text", "")),
            )
            cleaned = tp.process(text)
            return cleaned or text
        except Exception:
            return text

    def _ocr_single(self, image):
        res = self.ocr.run(image)
        if getattr(res, "text", ""):
            res = self._maybe_retry_english(image, res)
        if getattr(res, "text", ""):
            res.text = self._clean_text(res.text)
        return res

    def _translate_cleaned(self, src_text: str, base: PipelineResult,
                           context: list[str] | None, t0: float,
                           on_stage=None) -> PipelineResult:
        # Luna's ocr_text_diff gate: OCR jitter within N edits of the last
        # committed line is not new dialogue — skip the result entirely
        # instead of re-emitting it.
        if self._duplicate_text(src_text):
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        dst_lang = (self.cfg.dst_for(self.profile) or "").strip()
        if not dst_lang:
            base.error = "No target language set — select a target language in the header or Settings → Translation"
            base.timings["total"] = _ms(t0)
            return base
        src_lang, detected = self.cfg.resolve_src_lang(self.profile, src_text)
        if not src_lang:
            base.error = "No source language set — select a source language or enable Auto-detect"
            base.timings["total"] = _ms(t0)
            return base
        base.detected_lang = detected

        if on_stage:
            on_stage("translate")
        t1 = time.perf_counter()
        out: ChainResult = self.chain.translate(src_text, src_lang, dst_lang, context)
        base.timings["translate"] = _ms(t1)
        base.timings["total"] = _ms(t0)
        base.attempts = list(out.attempts)
        if out.result is None:
            base.error = "All translators failed:\n" + "\n".join(out.errors)
            return base
        base.dst = out.result.text
        base.provider = out.result.provider
        if not base.dst.strip():
            base.error = "Translator returned empty text"
            return base
        if base.dst:
            self._last = (src_text, base.dst, base.provider)
        return base

    def _inplace_enabled(self) -> bool:
        try:
            pv = getattr(self.profile, "overlay_anchor", None)
            if isinstance(pv, str) and pv.strip() not in ("", "__inherit__", "inherit"):
                return pv.strip().lower() == "inplace"
        except Exception:
            pass
        return str(getattr(self.cfg, "overlay_anchor", "") or "").strip().lower() == "inplace"

    def _run_inplace_blocks(
        self,
        image,
        raw_lines: list[str],
        boxes: list,
        base: PipelineResult,
        context: list[str] | None,
        t0: float,
        on_stage=None,
    ) -> PipelineResult:
        from ..inplace import cluster_ocr_boxes, is_translatable_block, preserve_casing
        from ..overlay_style import extract_block_styles, extract_line_fg_colors

        line_colors = extract_line_fg_colors(image, boxes)
        blocks = cluster_ocr_boxes(raw_lines, boxes, line_colors=line_colors or None)
        if bool(getattr(self.cfg, "ocr_filter_hud_noise", True)):
            blocks = [b for b in blocks if is_translatable_block(b.src)]
        if not blocks:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        for b in blocks:
            b.src = self._clean_text(b.src)
        blocks = [b for b in blocks if b.src.strip()]
        if not blocks:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        joined_src = "\n".join(b.src for b in blocks)
        base.src = joined_src
        if self._duplicate_text(joined_src):
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        dst_lang = (self.cfg.dst_for(self.profile) or "").strip()
        if not dst_lang:
            base.error = "No target language set — select a target language in the header or Settings → Translation"
            base.timings["total"] = _ms(t0)
            return base

        bg_mode = str(getattr(self.cfg, "overlay_inplace_bg", "auto") or "auto")
        match_font = bool(getattr(self.cfg, "overlay_inplace_match_font", True))
        extract_block_styles(image, blocks, bg_mode=bg_mode, match_font=match_font)

        if on_stage:
            on_stage("translate")
        t1 = time.perf_counter()
        attempts: list[TranslationAttempt] = []
        errors: list[str] = []
        prov = ""
        detected_first = ""
        translated_blocks = []
        for blk in blocks:
            src_lang, detected = self.cfg.resolve_src_lang(self.profile, blk.src)
            if not src_lang:
                errors.append("No source language set — select a source language or enable Auto-detect")
                continue
            detected_first = detected_first or detected
            out: ChainResult = self.chain.translate(blk.src, src_lang, dst_lang, context)
            attempts.extend(out.attempts or [])
            if out.result is None or not out.result.text.strip():
                errors.extend(out.errors or ["empty result"])
                continue
            blk.dst = preserve_casing(blk.src, out.result.text, dst_lang)
            prov = prov or out.result.provider
            translated_blocks.append(blk)

        base.timings["translate"] = _ms(t1)
        base.timings["total"] = _ms(t0)
        base.attempts = attempts
        base.detected_lang = detected_first
        if not translated_blocks:
            base.error = "All translators failed:\n" + "\n".join(errors)
            return base

        base.blocks = [b.to_dict(include_patch=True) for b in translated_blocks]
        base.dst = "\n".join(b.dst for b in translated_blocks)
        base.provider = prov
        self._last = (joined_src, base.dst, prov)
        return base

    def run(self, image, context: list[str] | None = None, *,
            capture_backend: str = "", capture_ms: int = 0,
            on_stage=None) -> PipelineResult:
        t0 = time.perf_counter()
        if not isinstance(image, (bytes, bytearray)) and not isinstance(image, RawFrame):
            try:
                image = coerce_raw_frame(image)
            except Exception:
                pass
        timings = {"capture": int(capture_ms)}
        if on_stage:
            on_stage("ocr")
        res = self._ocr_single(image)
        timings["ocr"] = _ms(t0)
        for stage, ms in (res.stage_ms or {}).items():
            timings[f"ocr_{stage}"] = round(ms)
        base = PipelineResult(
            src=res.text, ocr_engine=res.engine, confidence=res.confidence,
            boxes=list(res.boxes), capture_backend=capture_backend,
            timings=timings, png=b"" if not isinstance(image, (bytes, bytearray)) else image,
            raw_frame=None if isinstance(image, (bytes, bytearray)) else image,
        )
        base.capture_width, base.capture_height = _image_size(image)
        if not res.text:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base
        if (self._inplace_enabled() and getattr(res, "raw_lines", None)
                and res.boxes and len(res.raw_lines) == len(res.boxes)):
            return self._run_inplace_blocks(
                image, list(res.raw_lines), list(res.boxes), base, context, t0, on_stage=on_stage
            )
        return self._translate_cleaned(res.text, base, context, t0, on_stage=on_stage)

    def run_oneshot(self, image, context: list[str] | None = None, *,
                    capture_backend: str = "image", capture_ms: int = 0,
                    on_stage=None) -> PipelineResult:
        """Run the shared OCR+translation path without polluting dedup state.

        One-shot screen crops and dropped/opened images must translate even
        when the text matches the last live capture, and must leave the
        live capture's ``_last`` dedup memory untouched afterwards.
        """
        saved = self._last
        self._last = None
        try:
            return self.run(
                image, context, capture_backend=capture_backend,
                capture_ms=capture_ms, on_stage=on_stage)
        finally:
            self._last = saved

    def run_all(self, images: list, context: list[str] | None = None, *,
                capture_backend: str = "", capture_ms: int = 0,
                on_stage=None) -> PipelineResult:
        """Multi-region: OCR every region, join source lines, dedup & translate once."""
        if not images:
            return PipelineResult(skipped=True, timings={"total": 0})
        normalized: list = []
        for image in images:
            if not isinstance(image, (bytes, bytearray)) and not isinstance(image, RawFrame):
                try:
                    image = coerce_raw_frame(image)
                except Exception:
                    pass
            normalized.append(image)
        images = normalized
        if len(images) == 1:
            return self.run(images[0], context, capture_backend=capture_backend,
                            capture_ms=capture_ms, on_stage=on_stage)
        t0 = time.perf_counter()
        timings: dict = {"capture": int(capture_ms)}
        if on_stage:
            on_stage("ocr")
        srcs: list[tuple[int, str]] = []
        boxes: list = []
        eng = ""
        conf = 0.0
        first_image = images[0]
        for idx, image in enumerate(images):
            res = self._ocr_single(image)
            for stage, ms in (res.stage_ms or {}).items():
                key = f"ocr_{stage}"
                timings[key] = int(timings.get(key, 0)) + round(ms)
            if not res.text:
                continue
            # Keep the original capture index so Region N diagnostics point at
            # the actual capture even when an earlier region had no OCR text.
            srcs.append((idx, res.text))
            eng = eng or res.engine
            conf = max(conf, float(res.confidence or 0.0))
            # Only boxes from the primary capture match the preview dimensions.
            if idx == 0:
                boxes.extend(list(res.boxes or []))
        timings["ocr"] = _ms(t0)
        joined_src = "\n".join(text for _index, text in srcs)
        cw, ch = _image_size(first_image)
        base = PipelineResult(
            src=joined_src, ocr_engine=eng, confidence=conf,
            boxes=boxes, capture_backend=capture_backend,
            capture_width=cw, capture_height=ch,
            timings=timings,
            png=b"" if not isinstance(first_image, (bytes, bytearray)) else first_image,
            raw_frame=None if isinstance(first_image, (bytes, bytearray)) else first_image,
        )
        if not joined_src:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base
        # Check the edit-distance gate ONCE on the combined multi-region text
        #.
        if self._duplicate_text(joined_src):
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base
        if on_stage:
            on_stage("translate")
        t1 = time.perf_counter()
        dst_lang = (self.cfg.dst_for(self.profile) or "").strip()
        if not dst_lang:
            base.error = "No target language set — select a target language in the header or Settings → Translation"
            base.timings["total"] = _ms(t0)
            return base
        dsts: list[str] = []
        attempts: list[TranslationAttempt] = []
        errors: list[str] = []
        partial_errors: list[str] = []
        translated = 0
        prov = ""
        detected_first = ""
        for image_index, src_part in srcs:
            src_lang, detected = self.cfg.resolve_src_lang(self.profile, src_part)
            if not src_lang:
                message = "No source language set — select a source language or enable Auto-detect"
                errors.append(message)
                partial_errors.append(f"Region {image_index + 1}: {message}")
                dsts.append(src_part)
                continue
            detected_first = detected_first or detected
            out: ChainResult = self.chain.translate(src_part, src_lang, dst_lang, context)
            attempts.extend(out.attempts or [])
            if out.result is None or not out.result.text.strip():
                region_errors = [
                    str(err) for err in (out.errors or ["empty result"])
                ]
                errors.extend(region_errors)
                for err in region_errors:
                    partial_errors.append(f"Region {image_index + 1}: {err}")
                dsts.append(src_part)
                continue
            dsts.append(out.result.text)
            translated += 1
            prov = prov or out.result.provider
        base.timings["translate"] = _ms(t1)
        base.timings["total"] = _ms(t0)
        base.attempts = attempts
        base.detected_lang = detected_first
        if translated == 0:
            base.error = "All translators failed:\n" + "\n".join(errors)
            return base
        joined_dst = "\n".join(dsts)
        base.dst = joined_dst
        base.provider = prov
        if partial_errors:
            base.partial_errors = partial_errors
            # Do not commit the dedup memory while any region failed: the next
            # identical frame must retry the failed region instead of skipping.
        else:
            self._last = (joined_src, joined_dst, prov)
        return base

    def _duplicate_text(self, text: str) -> bool:
        """True when `text` is within ocr_text_diff edits of the last
        committed line. 0 disables; a fresh Start
        clears `_last` via resetTranslationState so the first line always
        commits."""
        try:
            diff = self.cfg.text_diff_for(self.profile)
        except Exception:
            return False
        if diff <= 0 or self._last is None:
            return False
        last_src = self._last[0]
        if not last_src:
            return False
        try:
            return levenshtein_distance(text, last_src) < diff
        except Exception:
            return False
