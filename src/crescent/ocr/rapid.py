"""RapidOCR wrapper (lazy import, JP rec model override supported)."""
from __future__ import annotations


def _bbox(box) -> tuple[float, float, float, float]:
    """Axis-aligned bbox from RapidOCR's 4-point polygon."""
    try:
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    except Exception:
        return (0.0, 0.0, 0.0, 0.0)


class RapidOcrEngine:
    def __init__(self, rec_model_path: str | None = None, rec_keys_path: str | None = None):
        self.rec_model_path = rec_model_path
        self.rec_keys_path = rec_keys_path
        self._engine = None
        self._error: str | None = None

    def available(self) -> bool:
        try:
            import rapidocr_onnxruntime  # noqa: F401
            return True
        except Exception as e:
            self._error = str(e)
            return False

    def _ensure(self):
        if self._engine is not None:
            return self._engine
        from rapidocr_onnxruntime import RapidOCR
        kwargs: dict = {}
        if self.rec_model_path:
            kwargs["rec_model_path"] = self.rec_model_path
        if self.rec_keys_path:
            kwargs["rec_keys_path"] = self.rec_keys_path
        self._engine = RapidOCR(**kwargs)
        return self._engine

    def recognize(self, png_bytes: bytes) -> list[str]:
        """Return list of text lines. Empty list on failure/no-text."""
        lines, _boxes, _conf = self.recognize_with_boxes(png_bytes)
        return lines

    def recognize_with_boxes(self, png_bytes: bytes) -> tuple[list[str], list[tuple], float]:
        try:
            import io
            import numpy as np
            from PIL import Image
        except Exception:
            return [], [], 0.0
        if not self.available():
            return [], [], 0.0
        try:
            engine = self._ensure()
            img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
            arr = np.array(img)[:, :, ::-1]  # RGB->BGR for rapidocr
            result, _ = engine(arr)
            if not result:
                return [], [], 0.0
            lines: list[str] = []
            boxes: list[tuple] = []
            scores: list[float] = []
            for item in result:
                try:
                    box, text, score = item[0], item[1], item[2]
                except Exception:
                    continue
                text = str(text).strip()
                if not text:
                    continue
                lines.append(text)
                boxes.append(_bbox(box))
                try:
                    scores.append(float(score))
                except (TypeError, ValueError):
                    pass
            conf = sum(scores) / len(scores) if scores else 0.0
            return lines, boxes, conf
        except Exception:
            return [], [], 0.0
