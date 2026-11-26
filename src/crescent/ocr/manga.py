"""MangaOCR wrapper (Japanese-only fallback). Lazy import."""
from __future__ import annotations


def _torch_cuda_available() -> bool:
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


class MangaOcrEngine:
    def __init__(self, force_cpu: bool | None = None,
                 model: str = "kha-white/manga-ocr-base",
                 use_cuda: bool = False):
        if force_cpu is None:
            self.use_cuda = bool(use_cuda) and _torch_cuda_available()
            self.force_cpu = not self.use_cuda
        else:
            self.force_cpu = bool(force_cpu)
            self.use_cuda = (not self.force_cpu) and _torch_cuda_available()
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
