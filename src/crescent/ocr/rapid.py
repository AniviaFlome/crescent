"""RapidOCR wrapper (lazy import, JP rec model override supported).

Speed defaults (LunaTranslator-style): the direction classifier is off —
game text is horizontal, so the classifier only burns a full model pass per
frame — and onnxruntime uses all CPU cores instead of its single-threaded
default. Detection/recognition models are unchanged, so accuracy is kept.
"""
from __future__ import annotations

import os


def _bbox(box) -> tuple[float, float, float, float]:
    """Axis-aligned bbox from RapidOCR's 4-point polygon."""
    try:
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    except Exception:
        return (0.0, 0.0, 0.0, 0.0)


def _default_threads() -> int:
    try:
        return max(1, int(os.cpu_count() or 1))
    except Exception:
        return 1


class RapidOcrEngine:
    def __init__(self, rec_model_path: str | None = None,
                 rec_keys_path: str | None = None,
                 use_cls: bool = False,
                 intra_op_num_threads: int | None = None,
                 inter_op_num_threads: int = 1,
                 det_limit_type: str = "max",
                 det_limit_side_len: int = 960):
        self.rec_model_path = rec_model_path
        self.rec_keys_path = rec_keys_path
        self.use_cls = bool(use_cls)
        self.intra_op_num_threads = intra_op_num_threads or _default_threads()
        self.inter_op_num_threads = max(1, int(inter_op_num_threads or 1))
        # Detection geometry: limit_type="max" (PaddleOCR/Luna default)
        # scales the long side to det_limit_side_len instead of blowing the
        # short side up to 736. ~10x fewer detector pixels, and small text
        # still resolves because recognition re-normalizes every crop.
        self.det_limit_type = det_limit_type or "max"
        self.det_limit_side_len = max(32, int(det_limit_side_len or 960))
        self._engine = None
        self._error: str | None = None
        self._custom_rec_failed = False

    def available(self) -> bool:
        try:
            import rapidocr_onnxruntime  # noqa: F401
            return True
        except Exception as e:
            self._error = str(e)
            return False

    def _kwargs(self, with_custom_rec: bool) -> dict:
        kwargs: dict = {
            "use_cls": self.use_cls,
            "intra_op_num_threads": self.intra_op_num_threads,
            "inter_op_num_threads": self.inter_op_num_threads,
        }
        if with_custom_rec and self.rec_model_path:
            kwargs["rec_model_path"] = self.rec_model_path
        if self.rec_keys_path:
            kwargs["rec_keys_path"] = self.rec_keys_path
        kwargs["det_limit_type"] = self.det_limit_type
        kwargs["det_limit_side_len"] = self.det_limit_side_len
        return kwargs

    def _ensure(self):
        if self._engine is not None:
            return self._engine
        from rapidocr_onnxruntime import RapidOCR
        wants_custom = bool(self.rec_model_path) and not self._custom_rec_failed
        try:
            self._engine = RapidOCR(**self._kwargs(wants_custom))
        except Exception:
            if wants_custom:
                # Custom rec model (bad path, incompatible dict, no
                # network): fall back to the bundled model, never crash.
                self._custom_rec_failed = True
                self._engine = RapidOCR(**self._kwargs(False))
            else:
                raise
        return self._engine

    def warmup(self) -> bool:
        """Load models + run one tiny inference so first OCR isn't cold.

        Call once from the worker thread after configure. Returns False
        (never raises) when the engine is unavailable.
        """
        try:
            if not self.available():
                return False
            engine = self._ensure()
            import numpy as np
            dummy = np.zeros((64, 64, 3), dtype=np.uint8) + 128
            try:
                engine(dummy)
            except Exception:
                pass
            return True
        except Exception as e:
            self._error = str(e)
            return False

    def recognize(self, png_bytes: bytes) -> list[str]:
        """Return list of text lines. Empty list on failure/no-text."""
        lines, _boxes, _conf, _stages = self.recognize_with_boxes(png_bytes)
        return lines

    def recognize_with_boxes(self, png_bytes) -> tuple[list[str], list[tuple], float, dict]:
        """Accept PNG bytes or a numpy array. Returns (lines, boxes, conf, stage_ms).

        ``stage_ms`` maps detector/classifier/recognizer seconds->ms as
        reported by the engine (``{"ocr": ms}`` fallback when the engine
        does not break them out). Boxes are in input-image coordinates.
        """
        try:
            import time
            import numpy as np
        except Exception:
            return [], [], 0.0, {}
        if isinstance(png_bytes, np.ndarray):
            arr = png_bytes
        else:
            from .preprocess import preprocess_array
            t0 = time.perf_counter()
            arr, _ = preprocess_array(png_bytes)
            pre_ms = (time.perf_counter() - t0) * 1000.0
            if arr is None:
                return [], [], 0.0, {}
            lines, boxes, conf, stages = self.recognize_array(arr)
            stages = {"preprocess": pre_ms, **stages}
            return lines, boxes, conf, stages
        return self.recognize_array(arr)

    def recognize_array(self, arr) -> tuple[list[str], list[tuple], float, dict]:
        try:
            import time
        except Exception:
            return [], [], 0.0, {}
        if not self.available():
            return [], [], 0.0, {}
        try:
            engine = self._ensure()
            t0 = time.perf_counter()
            # Stacked grayscale is channel-symmetric, so the old explicit
            # RGB->BGR flip is unnecessary; keep it for true-color inputs
            # (PaddleOCR models train on BGR).
            if arr.ndim == 3 and arr.shape[2] == 3:
                import numpy as _np
                sample = _np.ascontiguousarray(arr).reshape(-1, 3)[:1024]
                if not (sample[:, 0] == sample[:, 1]).all():
                    arr = _np.ascontiguousarray(arr[:, :, ::-1])
            result, elapses = engine(arr)
            total_ms = (time.perf_counter() - t0) * 1000.0
            stages = _stage_ms(elapses, total_ms)
            if not result:
                return [], [], 0.0, stages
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
            return lines, boxes, conf, stages
        except Exception:
            return [], [], 0.0, {}


def _stage_ms(elapses, total_ms: float) -> dict:
    """Map the engine's elapse list to named stage timings (ms)."""
    try:
        parts = [float(e) * 1000.0 for e in (elapses or [])]
    except (TypeError, ValueError):
        return {"ocr": total_ms}
    if len(parts) == 3:
        det, cls, rec = parts
        out = {"det": det, "rec": rec}
        if cls > 0:
            out["cls"] = cls
        return out
    if len(parts) == 1:
        return {"ocr": parts[0]}
    return {"ocr": total_ms}
