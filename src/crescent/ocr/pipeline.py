"""OCR pipeline: preprocess -> rapid (+manga fallback) -> clean."""
from __future__ import annotations

import io
from dataclasses import dataclass, field

from ..textutils import clean_ocr_text
from .manga import MangaOcrEngine
from .preprocess import preprocess_for_ocr
from .rapid import RapidOcrEngine


@dataclass
class OcrResult:
    raw_lines: list[str]
    text: str
    engine: str
    boxes: list[tuple[float, float, float, float]] = field(default_factory=list)
    confidence: float = 0.0


def _image_size(png: bytes) -> tuple[int, int]:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(png)) as img:
            return int(img.width), int(img.height)
    except Exception:
        return 0, 0


def _scale_boxes(boxes, src_size: tuple[int, int], dst_size: tuple[int, int]):
    sw, sh = src_size
    dw, dh = dst_size
    if not boxes or sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        return boxes
    sx, sy = dw / sw, dh / sh
    return [(x * sx, y * sy, w * sx, h * sy) for (x, y, w, h) in boxes]


class OcrPipeline:
    def __init__(self, mode: str = "auto", rapid: RapidOcrEngine | None = None,
                 manga: MangaOcrEngine | None = None):
        self.mode = mode  # auto | rapid | manga
        self.rapid = rapid or RapidOcrEngine()
        self.manga = manga or MangaOcrEngine()

    def run(self, png_bytes: bytes) -> OcrResult:
        proc = preprocess_for_ocr(png_bytes)
        orig_size = _image_size(png_bytes)
        proc_size = _image_size(proc)
        if self.mode == "manga":
            lines, boxes, conf = self.manga.recognize_with_boxes(proc)
            engine = "manga"
        else:
            lines, boxes, conf = self.rapid.recognize_with_boxes(proc)
            engine = "rapid"
            if not lines and self.mode == "auto":
                lines, boxes, conf = self.manga.recognize_with_boxes(proc)
                engine = "manga-fallback" if lines else "rapid"
        boxes = _scale_boxes(boxes, proc_size, orig_size)
        return OcrResult(lines, clean_ocr_text(lines), engine, boxes, conf)
