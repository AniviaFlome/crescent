"""OCR pipeline: preprocess -> rapid (+manga fallback) -> clean."""
from __future__ import annotations

import io
import time
from dataclasses import dataclass, field

from ..textutils import clean_ocr_text
from .manga import MangaOcrEngine
from .preprocess import DEFAULT_MAX_SIDE, preprocess_array, preprocess_for_ocr
from .rapid import RapidOcrEngine


@dataclass
class OcrResult:
    raw_lines: list[str]
    text: str
    engine: str
    boxes: list[tuple[float, float, float, float]] = field(default_factory=list)
    confidence: float = 0.0
    stage_ms: dict = field(default_factory=dict)


def _image_size(image) -> tuple[int, int]:
    from ..capture.region import image_size
    return image_size(image)


def _legacy_png(image) -> bytes | None:
    """Best-effort PNG bytes for the legacy fallback path (raw never raises)."""
    if isinstance(image, (bytes, bytearray)):
        return bytes(image)
    try:
        from ..capture.region import RawFrame, coerce_raw_frame, image_to_png
        if isinstance(image, RawFrame):
            data = image.data
            fmt = image.pixel_format.strip().lower()
            if (fmt in ("bgrx", "bgra")
                    and isinstance(data, (bytes, bytearray, memoryview))):
                # Direct encode rules out recursion through the raw PIL cache
                # when only that conversion failed.
                from PIL import Image
                img = Image.frombytes(
                    "RGB", (image.width, image.height),
                    bytes(data)[:image.width * image.height * 4],
                    "raw", "BGRX")
                buf = io.BytesIO()
                img.save(buf, format="PNG", compress_level=0)
                return buf.getvalue()
        elif isinstance(image, (tuple, dict)) or hasattr(image, "shape"):
            image = coerce_raw_frame(image)
            return _legacy_png(image)
        return image_to_png(image)
    except Exception:
        return None


def _png_from_array(arr) -> bytes | None:
    try:
        import io as _io

        from PIL import Image
        buf = _io.BytesIO()
        if getattr(arr, "ndim", 0) == 3 and arr.shape[2] == 3:
            if (arr[:, :, 0] == arr[:, :, 1]).all() and (arr[:, :, 0] == arr[:, :, 2]).all():
                img = Image.fromarray(arr[:, :, 0])
            else:
                img = Image.fromarray(arr)
        else:
            img = Image.fromarray(arr)
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None


def _scale_boxes(boxes, src_size: tuple[int, int], dst_size: tuple[int, int]):
    sw, sh = src_size
    dw, dh = dst_size
    if not boxes or sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        return boxes
    sx, sy = dw / sw, dh / sh
    return [(x * sx, y * sy, w * sx, h * sy) for (x, y, w, h) in boxes]


def _has_visual_detail(arr) -> bool:
    """True when the frame has enough contrast to possibly contain text.

    Prevents MangaOCR (seq2seq, no empty-box detector) from hallucinating
    Japanese characters on solid/black transition frames.
    """
    try:
        return float(arr.std()) >= 6.0
    except Exception:
        return True


def _sort_vertical_rtl(lines: list[str], boxes: list[tuple]) -> tuple[list[str], list[tuple]]:
    """Sort Japanese vertical-text boxes right-to-left, then top-to-bottom."""
    if not lines or len(lines) != len(boxes):
        return lines, boxes
    # Quantize x-center into columns by median box width so slightly jittered
    # vertical columns stay grouped while reading strictly right -> left.
    widths = sorted(max(1.0, float(b[2])) for b in boxes)
    col_w = max(8.0, widths[len(widths) // 2])
    paired = list(zip(lines, boxes))
    paired.sort(key=lambda item: (-round((float(item[1][0]) + float(item[1][2]) / 2.0) / col_w),
                                  float(item[1][1])))
    return [p[0] for p in paired], [p[1] for p in paired]


class OcrPipeline:
    def __init__(self, mode: str = "auto", rapid: RapidOcrEngine | None = None,
                 manga: MangaOcrEngine | None = None,
                 tesseract=None,
                 ocrspace=None, gvision=None,
                 max_side: int = DEFAULT_MAX_SIDE,
                 engine_name: str = "rapid",
                 color_mode: str = "gray",
                 vertical_text: bool = False,
                 allow_manga_fallback: bool = True):
        self.mode = mode  # auto | rapid | manga | tesseract | ocrspace | gvision
        self.rapid = rapid or RapidOcrEngine()
        self.manga = manga or MangaOcrEngine()
        self.tesseract = tesseract
        self.ocrspace = ocrspace
        self.gvision = gvision
        self.max_side = max_side or DEFAULT_MAX_SIDE
        self.engine_name = engine_name or "rapid"
        self.color_mode = color_mode or "gray"
        self.vertical_text = bool(vertical_text)
        self.allow_manga_fallback = bool(allow_manga_fallback)

    def warmup(self) -> bool:
        """Pre-load the active engine so the first real OCR isn't cold."""
        mode = (self.engine_name or "rapid").strip().lower()
        try:
            if mode in ("auto", "rapid"):
                return bool(self.rapid.warmup())
            if mode == "tesseract" and self.tesseract is not None:
                return bool(getattr(self.tesseract, "warmup", lambda: True)())
            return True
        except Exception:
            return False

    def run(self, image) -> OcrResult:
        """OCR encoded PNG/image bytes, a raw frame, ndarray, or PIL image."""
        t0 = time.perf_counter()
        online_mode = self.mode in ("ocrspace", "gvision")
        if online_mode:
            # Online engines take the original PNG (the service does its own
            # preprocessing) and fail soft. Raw/ndarray frames are encoded to
            # PNG lazily only when an available engine is actually called.
            eng = self.ocrspace if self.mode == "ocrspace" else self.gvision
            t1 = time.perf_counter()
            if eng is None:
                lines, boxes, conf = [], [], 0.0
            else:
                available = getattr(eng, "available", None)
                if callable(available):
                    try:
                        usable = bool(available())
                    except Exception:
                        usable = False
                else:
                    usable = True
                if not usable:
                    lines, boxes, conf = [], [], 0.0
                else:
                    if isinstance(image, (bytes, bytearray)):
                        payload = bytes(image)
                    else:
                        from ..capture.region import image_to_png
                        payload = image_to_png(image) or b""
                    lines, boxes, conf = eng.recognize(payload)
            stages = {"online": (time.perf_counter() - t1) * 1000.0}
            engine = self.mode
            pre_ms = 0.0
            arr_w = arr_h = orig_w = orig_h = 0
        else:
            arr, (orig_w, orig_h) = preprocess_array(image, self.max_side,
                                                     color_mode=self.color_mode)
            pre_ms = (time.perf_counter() - t0) * 1000.0
            if arr is None:
                # Raw conversion failed: fall back to the legacy PNG path
                # automatically (image files/one-shot keep using PNG too).
                legacy = _legacy_png(image)
                if legacy is not None and not isinstance(image, (bytes, bytearray)):
                    return self._run_legacy(legacy, pre_ms)
                return self._run_legacy(
                    legacy if legacy is not None else image, pre_ms)
            arr_h, arr_w = arr.shape[0], arr.shape[1]
            if self.mode == "tesseract":
                lines, boxes, conf = self._run_tesseract(arr)
                engine = "tesseract"
                stages: dict = {}
            elif self.mode == "manga":
                lines, boxes, conf = self.manga.recognize_with_boxes(arr)
                engine = "manga"
                stages: dict = {}
            else:
                lines, boxes, conf, stages = self.rapid.recognize_array(arr)
                engine = self.engine_name
                if (not lines and self.mode == "auto"
                        and self.allow_manga_fallback and _has_visual_detail(arr)):
                    lines, boxes, conf = self.manga.recognize_with_boxes(arr)
                    engine = "manga-fallback" if lines else self.engine_name
            # Local engines run on the preprocessed (possibly downscaled)
            # array, so their boxes map back to original coordinates.
            boxes = _scale_boxes(boxes, (arr_w, arr_h), (orig_w, orig_h))
        if self.vertical_text and lines and boxes:
            lines, boxes = _sort_vertical_rtl(lines, boxes)
        stages = {"preprocess": pre_ms, **stages}
        return OcrResult(lines, clean_ocr_text(lines), engine, boxes, conf, stages)

    def _run_tesseract(self, png_bytes: bytes):
        try:
            if self.tesseract is None:
                from .tesseract import TesseractEngine
                self.tesseract = TesseractEngine()
            return self.tesseract.recognize(png_bytes)
        except Exception:
            return [], [], 0.0

    def _run_legacy(self, png_bytes: bytes, pre_ms: float) -> OcrResult:
        stages = {"preprocess": pre_ms}
        if self.mode in ("ocrspace", "gvision"):
            eng = self.ocrspace if self.mode == "ocrspace" else self.gvision
            t1 = time.perf_counter()
            if eng is None:
                lines, boxes, conf = [], [], 0.0
            else:
                lines, boxes, conf = eng.recognize(png_bytes)
            stages["online"] = (time.perf_counter() - t1) * 1000.0
            if self.vertical_text and lines and boxes:
                lines, boxes = _sort_vertical_rtl(lines, boxes)
            return OcrResult(lines, clean_ocr_text(lines), self.mode, boxes, conf, stages)
        proc = preprocess_for_ocr(png_bytes)
        orig_size = _image_size(png_bytes)
        proc_size = _image_size(proc)
        if self.mode == "tesseract":
            lines, boxes, conf = self._run_tesseract(proc)
            engine = "tesseract"
        elif self.mode == "manga":
            lines, boxes, conf = self.manga.recognize_with_boxes(proc)[:3]
            engine = "manga"
        else:
            if callable(getattr(self.rapid, "recognize_with_boxes", None)):
                out = self.rapid.recognize_with_boxes(proc)
                lines, boxes, conf, rapid_stages = out[0], out[1], out[2], out[3]
            else:
                legacy_arr, _ = preprocess_array(proc)
                if legacy_arr is None:
                    lines, boxes, conf, rapid_stages = [], [], 0.0, {}
                else:
                    lines, boxes, conf, rapid_stages = self.rapid.recognize_array(
                        legacy_arr)
            stages.update(rapid_stages or {})
            engine = self.engine_name
            if not lines and self.mode == "auto" and self.allow_manga_fallback:
                lines, boxes, conf = self.manga.recognize_with_boxes(proc)
                engine = "manga-fallback" if lines else self.engine_name
        boxes = _scale_boxes(boxes, proc_size, orig_size)
        if self.vertical_text and lines and boxes:
            lines, boxes = _sort_vertical_rtl(lines, boxes)
        return OcrResult(lines, clean_ocr_text(lines), engine, boxes, conf, stages)
