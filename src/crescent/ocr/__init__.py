"""OCR package."""
from __future__ import annotations

from .preprocess import preprocess_for_ocr
from .pipeline import OcrPipeline, OcrResult

__all__ = ["preprocess_for_ocr", "OcrPipeline", "OcrResult"]
