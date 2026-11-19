"""MangaOCR wrapper (Japanese-only fallback). Lazy import."""
from __future__ import annotations


class MangaOcrEngine:
    def __init__(self, force_cpu: bool = True, model: str = "kha-white/manga-ocr-base"):
        self.force_cpu = force_cpu
        self.model = model
        self._engine = None

    def available(self) -> bool:
        try:
            import manga_ocr  # noqa: F401 — the import IS the probe
            return True
        except Exception:
            return False

    def _ensure(self):
        if self._engine is not None:
            return self._engine
        from manga_ocr import MangaOcr
        self._engine = MangaOcr(pretrained_model_name_or_path=self.model, force_cpu=self.force_cpu)
        return self._engine

    def recognize(self, png_bytes: bytes) -> list[str]:
        lines, _boxes, _conf = self.recognize_with_boxes(png_bytes)
        return lines

    def recognize_with_boxes(self, png_bytes: bytes) -> tuple[list[str], list[tuple], float]:
        if not self.available():
            return [], [], 0.0
        try:
            import io

            from PIL import Image
            engine = self._ensure()
            img = Image.open(io.BytesIO(png_bytes))
            text = engine(img)
            text = (text or "").strip()
            return ([text] if text else []), [], 0.0
        except Exception:
            return [], [], 0.0
