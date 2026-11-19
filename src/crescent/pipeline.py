"""Shared capture -> OCR -> translate pipeline.

The GUI worker and the headless ``--ocr-once`` path both use this module, so
they cannot drift apart. Everything here is Qt-free and safe to run off the
GUI thread; the only exception is the portal frame pull, which the controller
does on the GUI thread and passes in as ``portal_frame``.
"""
from __future__ import annotations

import io
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .capture.fallback import grab_region_grim, grab_region_mss, list_mss_monitors
from .capture.region import RegionSelector, detect_textbox
from .capture.screenshot import grab_screenshot
from .config import AppConfig, Profile
from .ocr.pipeline import OcrPipeline
from .ocr.rapid import RapidOcrEngine
from .ocr.recmodels import engine_name_for, prepare_rec_model, select_preset
from .textutils import text_similarity
from .translate.chain import ChainResult, TranslationAttempt, TranslatorChain


def _ms(t0: float) -> int:
    return max(0, int((time.perf_counter() - t0) * 1000))


@dataclass
class CaptureResult:
    png: bytes
    backend: str
    width: int = 0
    height: int = 0
    ms: int = 0


@dataclass
class PipelineResult:
    src: str = ""
    dst: str = ""
    provider: str = ""
    detected_lang: str = ""
    ocr_engine: str = ""
    confidence: float = 0.0
    boxes: list = field(default_factory=list)
    capture_backend: str = ""
    capture_width: int = 0
    capture_height: int = 0
    timings: dict = field(default_factory=dict)
    attempts: list[TranslationAttempt] = field(default_factory=list)
    error: str = ""
    png: bytes = b""
    skipped: bool = False
    reused: bool = False  # dst carried over by the similarity gate, no translate call


def _png_from_bgrx(raw: bytes, w: int, h: int) -> bytes:
    from PIL import Image
    # Portal frames are BGRx (the 4th byte is padding, not alpha). Pillow's
    # raw "BGRX" decoder only exists for RGB targets; RGBA rejects it.
    img = Image.frombytes("RGB", (w, h), raw, "raw", "BGRX")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _image_size(png: bytes) -> tuple[int, int]:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(png)) as img:
            return int(img.width), int(img.height)
    except Exception:
        return 0, 0


class CaptureService:
    """Ordered capture backends, chosen by session type."""

    def __init__(self, wayland: bool | None = None):
        self.wayland = wayland

    def _is_wayland(self) -> bool:
        if self.wayland is not None:
            return bool(self.wayland)
        from .session import is_wayland_session
        return is_wayland_session()

    # -- region ------------------------------------------------------------
    def grab(self, profile: Profile, portal_frame=None) -> CaptureResult | None:
        x, y, w, h = profile.region.as_tuple()
        t0 = time.perf_counter()
        if portal_frame is not None:
            try:
                png = self._portal_png(portal_frame, profile)
                if png is not None:
                    cw, ch = _image_size(png)
                    return CaptureResult(png, "portal", cw, ch, _ms(t0))
            except Exception:
                pass
            if isinstance(portal_frame, dict) and portal_frame.get("required", False):
                return None
        if self._is_wayland():
            for backend, fn in (
                ("grim", lambda: grab_region_grim(x, y, w, h)),
                ("screenshot", lambda: self._crop_screenshot(x, y, w, h)),
                ("mss", lambda: grab_region_mss(x, y, w, h)),
            ):
                png = fn()
                if png:
                    return CaptureResult(png, backend, w, h, _ms(t0))
        else:
            for backend, fn in (
                ("mss", lambda: grab_region_mss(x, y, w, h)),
                ("screenshot", lambda: self._crop_screenshot(x, y, w, h)),
                ("grim", lambda: grab_region_grim(x, y, w, h)),
            ):
                png = fn()
                if png:
                    return CaptureResult(png, backend, w, h, _ms(t0))
        return None

    def grab_all(self, profile: Profile, portal_frame=None) -> list:
        """Main region + extra_regions (Luna multi-region)."""
        out = []
        main = self.grab(profile, portal_frame)
        if main is not None:
            out.append(main)
        for r in (getattr(profile, "extra_regions", None) or []):
            try:
                from .config import Region as _R
                tmp = _R(x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                         w=int(r.get("w", 0)), h=int(r.get("h", 0)))
                if not tmp.valid():
                    continue
                # Temporarily swap region for reuse of grab().
                orig = profile.region
                profile.region = tmp
                try:
                    cap = self.grab(profile, portal_frame)
                finally:
                    profile.region = orig
                if cap is not None:
                    out.append(cap)
            except Exception:
                continue
        return out

    # -- full screen -------------------------------------------------------
    def grab_full(self, portal_frame=None) -> CaptureResult | None:
        t0 = time.perf_counter()
        if portal_frame is not None:
            try:
                png = self._portal_png(portal_frame)
                if png is not None:
                    fw, fh = _image_size(png)
                    return CaptureResult(png, "portal", fw, fh, _ms(t0))
            except Exception:
                pass
            if isinstance(portal_frame, dict) and portal_frame.get("required", False):
                return None
        if self._is_wayland():
            for backend, fn in (
                ("grim", self._grab_grim_full),
                ("screenshot", grab_screenshot),
                ("mss", self._grab_mss_full),
            ):
                png = fn()
                if png:
                    w, h = _image_size(png)
                    return CaptureResult(png, backend, w, h, _ms(t0))
        else:
            for backend, fn in (
                ("mss", self._grab_mss_full),
                ("screenshot", grab_screenshot),
                ("grim", self._grab_grim_full),
            ):
                png = fn()
                if png:
                    w, h = _image_size(png)
                    return CaptureResult(png, backend, w, h, _ms(t0))
        return None

    def detect(self, profile: Profile, portal_frame=None) -> tuple[int, int, int, int] | None:
        """Detect window-local coords, or global coords for a positioned monitor."""
        if (isinstance(portal_frame, dict)
                and portal_frame.get("frame") is not None
                and portal_frame.get("source_type") == "monitor"
                and portal_frame.get("position") is None):
            return None  # A global origin cannot be inferred from frame dimensions.
        full = self.grab_full(portal_frame)
        if full is None:
            return None
        region = detect_textbox(full.png)
        if (region is not None and full.backend == "portal"
                and isinstance(portal_frame, dict)
                and portal_frame.get("source_type") == "monitor"):
            px, py = portal_frame["position"]
            x, y, w, h = region
            return x + px, y + py, w, h
        return region

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _crop_bgrx(raw: bytes, fw: int, fh: int,
                   x: int, y: int, w: int, h: int) -> bytes | None:
        """Crop tightly packed BGRx pixels and PNG-encode only the crop.

        The old path encoded the full frame to PNG, then decoded it again to
        crop — hundreds of ms per capture at 1440p, which made any sub-second
        poll interval meaningless. Slicing rows out of the raw buffer keeps
        the expensive work proportional to the region, not the screen.
        """
        left, top = max(0, x), max(0, y)
        right, bottom = min(fw, x + w), min(fh, y + h)
        if right <= left or bottom <= top:
            return None
        try:
            import io

            from PIL import Image
            row_bytes = fw * 4
            if left == 0 and right == fw:
                data = raw[top * row_bytes:bottom * row_bytes]
            else:
                data = b"".join(
                    raw[top * row_bytes + r * row_bytes + left * 4:
                        top * row_bytes + r * row_bytes + right * 4]
                    for r in range(bottom - top))
            img = Image.frombytes("RGB", (right - left, bottom - top), data,
                                  "raw", "BGRX")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
        except Exception:
            return None

    @staticmethod
    def _portal_png(portal_frame, profile: Profile | None = None) -> bytes | None:
        """Decode legacy tuples or the pinned-source integration envelope.

        Required envelopes fail closed in the callers, including malformed data
        and unmappable regions, rather than capturing a different desktop source.
        """
        metadata = portal_frame if isinstance(portal_frame, dict) else None
        frame = metadata.get("frame") if metadata is not None else portal_frame
        if frame is None:
            return None
        raw, fw, fh = frame
        if profile is None:
            return _png_from_bgrx(raw, fw, fh)
        x, y, w, h = profile.region.as_tuple()
        source = metadata.get("source_type") if metadata is not None else None
        if metadata is not None and source == "window":
            if not profile.region.valid():
                return _png_from_bgrx(raw, fw, fh)
        elif metadata is not None and source == "monitor":
            position = metadata.get("position")
            if position is None:
                return None
            px, py = position
            x, y = x - px, y - py
        elif metadata is not None:
            return None
        png = CaptureService._crop_bgrx(raw, fw, fh, x, y, w, h)
        if png is not None:
            return png
        # Window source may legitimately crop to nothing (unpicked region):
        # fall back to the whole window, never a different source. Legacy
        # tuples and monitors fail closed rather than OCR the wrong pixels.
        if metadata is not None and source == "window":
            return _png_from_bgrx(raw, fw, fh)
        return None

    @staticmethod
    def _crop_screenshot(x: int, y: int, w: int, h: int) -> bytes | None:
        shot = grab_screenshot()
        if shot is None:
            return None
        return RegionSelector(x, y, w, h).crop_png(shot)

    @staticmethod
    def _grab_grim_full() -> bytes | None:
        import shutil
        if shutil.which("grim") is None:
            return None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
                tmp = f.name
            subprocess.run(["grim", tmp], check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)
            data = Path(tmp).read_bytes()
            Path(tmp).unlink(missing_ok=True)
            return data
        except Exception:
            return None

    @staticmethod
    def _grab_mss_full() -> bytes | None:
        monitors = list_mss_monitors()
        if not monitors:
            return None
        mon = monitors[1] if len(monitors) > 1 else monitors[0]
        return grab_region_mss(mon["left"], mon["top"], mon["width"], mon["height"])


class TranslationPipeline:
    """OCR + translator chain with per-stage timings and fallback attempts."""

    def __init__(self, cfg: AppConfig, profile: Profile, *,
                 ocr: OcrPipeline | None = None, chain: TranslatorChain | None = None):
        self.cfg = cfg
        self.profile = profile
        self.ocr = ocr or self._build_ocr()
        self.chain = chain or self._build_chain()
        self._english_ocr: OcrPipeline | None = None  # lazy retry engine
        self._last: tuple[str, str, str] | None = None  # (src, dst, provider)

    def configure(self, cfg: AppConfig, profile: Profile) -> None:
        self.cfg = cfg
        self.profile = profile
        self.ocr = self._build_ocr()
        self.chain = self._build_chain()
        self._english_ocr = None
        self._last = None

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
        kind, model_path, keys_path = prepare_rec_model(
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
                from .ocr.tesseract import TesseractEngine
                lang_map = {"Japanese": "jpn+eng", "English": "eng",
                            "Korean": "kor+eng", "Chinese (Simplified)": "chi_sim+eng",
                            "Chinese (Traditional)": "chi_tra+eng",
                            "Turkish": "tur+eng"}
                tesseract = TesseractEngine(lang=lang_map.get(src_lang, "jpn+eng"))
            except Exception:
                tesseract = None
        ocrspace = gvision = None
        if mode in ("ocrspace", "gvision"):
            # Online engines: keyless setups yield an always-empty engine,
            # so a missing key degrades to "no text found", never a crash.
            try:
                if mode == "ocrspace":
                    from .ocr.online import OcrSpaceEngine
                    ocrspace = OcrSpaceEngine(
                        api_key=str(getattr(self.cfg, "ocrspace_api_key", "") or ""),
                        src_lang=src_lang)
                else:
                    from .ocr.online import GoogleVisionEngine
                    gvision = GoogleVisionEngine(
                        api_key=str(getattr(self.cfg, "gvision_api_key", "") or ""))
            except Exception:
                pass
        return OcrPipeline(mode=mode, rapid=rapid,
                            tesseract=tesseract,
                            ocrspace=ocrspace, gvision=gvision,
                            max_side=int(getattr(self.cfg, "ocr_max_side", 0) or 1280),
                            engine_name=engine_name_for(kind))

    def _ensure_english_ocr(self) -> OcrPipeline | None:
        """Lazy English rec-model pipeline for the spaceless retry.

        Returns None when the primary engine already handles spaces
        (english/custom) or the preset cannot be fetched (offline) —
        the caller then keeps the original result. Never raises.
        """
        try:
            if self._english_ocr is not None:
                return self._english_ocr
            if getattr(self.ocr, "engine_name", "") in ("rapid-en", "rapid-custom"):
                return None
            from .ocr.recmodels import engine_name_for, prepare_rec_model
            kind, model_path, keys_path = prepare_rec_model("english")
            if kind != "english":
                return None
            from .ocr.rapid import RapidOcrEngine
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

    def _maybe_retry_english(self, png: bytes, res):
        """Re-OCR spaceless Latin with the English model (never raises)."""
        try:
            from .textutils import looks_spaceless_english
            if not looks_spaceless_english(getattr(res, "text", "")):
                return res
            eng = self._ensure_english_ocr()
            if eng is None:
                return res
            t1 = time.perf_counter()
            retry = eng.run(png)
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
            # same letter substance (within 30%), strictly more spaces.
            if (new_text.count(" ") > getattr(res, "text", "").count(" ")
                    and old_letters > 0
                    and abs(new_letters - old_letters) <= 0.3 * old_letters):
                return retry
            return res
        except Exception:
            return res
    def _build_chain(self) -> TranslatorChain:
        from pathlib import Path
        try:
            cache_dir = Path.home() / ".cache" / "crescent"
        except Exception:
            cache_dir = None
        return TranslatorChain.from_names(
            self.cfg.translators,
            ollama_host=self.cfg.ollama_host,
            ollama_model=self.cfg.ollama_model,
            deepl_key=self.cfg.deepl_api_key,
            openai_endpoint=getattr(self.cfg, "openai_endpoint", ""),
            openai_key=getattr(self.cfg, "openai_api_key", ""),
            openai_model=getattr(self.cfg, "openai_model", ""),
            libre_host=getattr(self.cfg, "libre_host", ""),
            use_cache=bool(getattr(self.cfg, "use_trans_cache", True)),
            request_interval=float(getattr(self.cfg, "request_interval", 0.0) or 0.0),
            cache_dir=cache_dir,
        )

    def run(self, png: bytes, context: list[str] | None = None, *,
            capture_backend: str = "", capture_ms: int = 0,
            on_stage=None) -> PipelineResult:
        t0 = time.perf_counter()
        timings = {"capture": int(capture_ms)}
        if on_stage:
            on_stage("ocr")
        res = self.ocr.run(png)
        # Bundled CJK rec model has no space class: English captured with a
        # Japanese src setting comes back spaceless ("loveHyprland"). Retry
        # with the English model when the text looks spaceless.
        if getattr(res, "text", ""):
            res = self._maybe_retry_english(png, res)
        timings["ocr"] = _ms(t0)
        for stage, ms in (res.stage_ms or {}).items():
            timings[f"ocr_{stage}"] = round(ms)
        base = PipelineResult(
            src=res.text, ocr_engine=res.engine, confidence=res.confidence,
            boxes=list(res.boxes), capture_backend=capture_backend,
            timings=timings, png=png,
        )
        base.capture_width, base.capture_height = _image_size(png)
        if not res.text:
            base.skipped = True
            base.timings["total"] = _ms(t0)
            return base

        # Luna-style text preprocessing before the reuse gate / translate.
        try:
            from .textprocess import TextProcessor
            tp = TextProcessor(
                remove_controls=bool(getattr(self.cfg, "tp_remove_controls", True)),
                normalize_unicode=bool(getattr(self.cfg, "tp_normalize_unicode", True)),
                strip_html_tags=bool(getattr(self.cfg, "tp_strip_html", True)),
                strip_brace_furigana=bool(getattr(self.cfg, "tp_strip_braces", True)),
                collapse_newlines=bool(getattr(self.cfg, "tp_collapse_newlines", True)),
                dedup_chars=bool(getattr(self.cfg, "tp_dedup", True)),
                dedup_lines=bool(getattr(self.cfg, "tp_dedup", True)),
                dedup_progressive=bool(getattr(self.cfg, "tp_dedup", True)),
            )
            cleaned = tp.process(res.text)
            if cleaned:
                res.text = cleaned
                base.src = cleaned
        except Exception:
            pass

        reused = self._reuse(res.text)
        if reused is not None:
            dst, provider = reused
            base.dst = dst
            base.provider = provider
            base.reused = True
            base.timings["translate"] = 0
            base.timings["total"] = _ms(t0)
            return base

        src_lang, detected = self.cfg.resolve_src_lang(self.profile, res.text)
        base.detected_lang = detected
        dst_lang = self.cfg.dst_for(self.profile)

        if on_stage:
            on_stage("translate")
        t1 = time.perf_counter()
        out: ChainResult = self.chain.translate(res.text, src_lang, dst_lang, context)
        timings["translate"] = _ms(t1)
        timings["total"] = _ms(t0)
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
            self._last = (res.text, base.dst, base.provider)
        return base

    def run_all(self, pngs: list[bytes], context: list[str] | None = None, *,
                capture_backend: str = "", capture_ms: int = 0,
                on_stage=None) -> PipelineResult:
        """Multi-region: run each PNG, join non-empty src/dst with newlines."""
        if not pngs:
            return PipelineResult(skipped=True, timings={"total": 0})
        if len(pngs) == 1:
            return self.run(pngs[0], context, capture_backend=capture_backend,
                            capture_ms=capture_ms, on_stage=on_stage)
        t0 = time.perf_counter()
        srcs: list[str] = []
        dsts: list[str] = []
        boxes: list = []
        prov = ""
        eng = ""
        conf = 0.0
        attempts: list = []
        timings: dict = {"capture": int(capture_ms)}
        first_png = pngs[0]
        for png in pngs:
            r = self.run(png, context, capture_backend=capture_backend,
                         capture_ms=0, on_stage=None)
            for k, v in (r.timings or {}).items():
                if k != "capture":
                    timings[k] = int(v)
            attempts.extend(r.attempts or [])
            if r.error or r.skipped or not r.src:
                continue
            srcs.append(r.src)
            dsts.append(r.dst)
            prov = prov or r.provider
            eng = eng or r.ocr_engine
            conf = max(conf, float(r.confidence or 0.0))
            boxes.extend(list(r.boxes or []))
        if not srcs:
            return PipelineResult(skipped=True, timings={**timings, "total": _ms(t0)},
                                  png=first_png, capture_backend=capture_backend)
        # Update reuse cache to the joined text.
        joined_src = "\n".join(srcs)
        joined_dst = "\n".join(dsts)
        if joined_dst:
            self._last = (joined_src, joined_dst, prov)
        return PipelineResult(
            src=joined_src, dst=joined_dst, provider=prov, ocr_engine=eng,
            confidence=conf, boxes=boxes, capture_backend=capture_backend,
            timings={**timings, "total": _ms(t0)}, attempts=attempts,
            png=first_png,
        )

    def _reuse(self, text: str) -> tuple[str, str] | None:
        """Return (dst, provider) when the new text is near-identical to the
        last translated line (Luna-style similarity gate). Skips a network
        roundtrip when OCR jitters on a static textbox."""
        try:
            threshold = float(getattr(self.cfg, "ocr_reuse_threshold", 0) or 0)
        except (TypeError, ValueError):
            return None
        if threshold <= 0 or self._last is None:
            return None
        last_src, last_dst, last_provider = self._last
        if not last_dst:
            return None
        try:
            if text_similarity(text, last_src) >= threshold:
                return last_dst, last_provider
        except Exception:
            pass
        return None


def _grab_png(profile: Profile, portal=None) -> bytes | None:
    """Backward-compatible helper used by older callers/CLI paths."""
    frame = None
    if portal is not None and getattr(portal, "stream", None) is not None:
        try:
            frame = portal.frame()
        except Exception:
            frame = None
    res = CaptureService().grab(profile, frame)
    return res.png if res else None
