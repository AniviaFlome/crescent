"""OCR package."""
from __future__ import annotations

from .pipeline import OcrPipeline, OcrResult
from .preprocess import preprocess_for_ocr

__all__ = ["OcrPipeline", "OcrResult", "preprocess_for_ocr"]
