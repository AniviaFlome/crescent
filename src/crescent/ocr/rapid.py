"""RapidOCR wrapper (lazy import, JP rec model override supported).

Speed defaults (LunaTranslator-style): the direction classifier is off —
game text is horizontal, so the classifier only burns a full model pass per
frame — and onnxruntime gets a few worker threads instead of its
single-threaded default. The cap matters: PP-OCR mobile models are small
enough that ORT's spinning thread pool loses more to contention than it
gains, measured 2-4x slower pinned across all 16 cores of a Ryzen box.
Detection/recognition models are unchanged, so accuracy is kept.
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
        cores = int(os.cpu_count() or 1)
    except Exception:
        cores = 1
    # 4 threads is the sweet spot for the mobile det/rec models on many
    # cores; anything past ~8 mostly spins. The game keeps the rest.
    return max(1, min(4, cores))


def runtime_providers() -> list[str]:
    """onnxruntime execution providers available in this process.

    ``["CPUExecutionProvider"]`` on the default pip/nix build; gains CUDA
    entries when onnxruntime-gpu is importable. Never raises — used by
    diagnostics and to gate the CUDA opt-in.
    """
    try:
        import onnxruntime as _ort
        return [str(p) for p in _ort.get_available_providers()]
    except Exception:
        return []


def _cuda_available() -> bool:
    return "CUDAExecutionProvider" in runtime_providers()


class RapidOcrEngine:
    def __init__(self, rec_model_path: str | None = None,
                 rec_keys_path: str | None = None,
                 use_cls: bool = False,
                 intra_op_num_threads: int | None = None,
                 inter_op_num_threads: int = 1,
                 det_limit_type: str = "max",
                 det_limit_side_len: int = 960,
                 split_wide_lines: bool = False,
                 split_ratio: float = 6.0,
                 split_overlap: float = 0.2,
                 use_cuda: bool = False):
        self.rec_model_path = rec_model_path
        self.rec_keys_path = rec_keys_path
        self.use_cls = bool(use_cls)
        # CUDA is opt-in and auto-degrades: without onnxruntime-gpu (and
        # an NVIDIA GPU) the ORT session would fail to build and every
        # read would silently come back empty, so the flag only sticks
        # when the provider is actually present.
        self.use_cuda = bool(use_cuda) and _cuda_available()
        self.intra_op_num_threads = intra_op_num_threads or _default_threads()
        self.inter_op_num_threads = max(1, int(inter_op_num_threads or 1))
        # Detection geometry: limit_type="max" (PaddleOCR/Luna default)
        # scales the long side to det_limit_side_len instead of blowing the
        # short side up to 736. ~10x fewer detector pixels, and small text
        # still resolves because recognition re-normalizes every crop.
        self.det_limit_type = det_limit_type or "max"
        self.det_limit_side_len = max(32, int(det_limit_side_len or 960))
        # Long-line splitting for width-capped recognizers: the rec input
        # holds at most ~6x the line height, so a full-width line gets
        # squished and the tail is dropped. Wide detector boxes are split
        # into overlapping chunks that are recognized separately and
        # stitched back by word overlap. Output boxes stay whole lines.
        self.split_wide_lines = bool(split_wide_lines)
        self.split_ratio = max(3.0, float(split_ratio or 6.0))
        self.split_overlap = min(0.45, max(0.05, float(split_overlap or 0.2)))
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
        if self.use_cuda:
            kwargs.update(det_use_cuda=True, cls_use_cuda=True,
                          rec_use_cuda=True)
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
        if (
            self.split_wide_lines
            and not self.use_cls
            and getattr(arr, "ndim", 0) == 3
            and arr.shape[1] > 320
            and arr.shape[1] / max(1, arr.shape[0]) > 2.0
        ):
            try:
                return self._recognize_split(arr)
            except Exception:
                pass
        return self._recognize_single(arr)

    def _recognize_split(self, arr, _engine=None) -> tuple[list[str], list[tuple], float, dict]:
        """Detect once, split wide boxes, recognize the chunks.

        Line-level boxes wider than ``split_ratio`` x their height are cut
        into overlapping chunks taken from the full-resolution capture, so
        each chunk fits the recognizer's width cap. Chunk texts are stitched
        back by word overlap and the reported boxes stay whole lines.
        Falls back to the plain path on any surprise (caller-safe).
        """
        import time
        engine = _engine if _engine is not None else self._ensure()
        t0 = time.perf_counter()
        raw_h, raw_w = arr.shape[0], arr.shape[1]
        img, ratio_h, ratio_w = engine.preprocess(arr)
        op_record = {"preprocess": {"ratio_h": ratio_h, "ratio_w": ratio_w}}
        img, op_record = engine.maybe_add_letterbox(img, op_record)
        dt_boxes, det_elapse = engine.auto_text_det(img)
        if dt_boxes is None or len(dt_boxes) == 0:
            return [], [], 0.0, {"det": det_elapse * 1000.0}
        polys = engine._get_origin_points(dt_boxes, op_record, raw_h, raw_w)
        try:
            import numpy as _np
            gray = _np.ascontiguousarray(arr[:, :, 0]).astype(_np.float32)
        except Exception:
            gray = None
        # One crop list for the whole image; chunks remember their box.
        crops: list = []
        plan: list[tuple[int, list[tuple[int, int]], tuple]] = []
        for poly in polys:
            xs = [float(p[0]) for p in poly]
            ys = [float(p[1]) for p in poly]
            x0 = max(0, int(min(xs)))
            y0 = max(0, int(min(ys)))
            x1 = min(raw_w, max(x0 + 1, int(max(xs))))
            y1 = min(raw_h, max(y0 + 1, int(max(ys))))
            ink = None
            if gray is not None and y1 > y0 and x1 > x0:
                try:
                    ink = gray[y0:y1, x0:x1].mean(axis=0)
                except Exception:
                    ink = None
            spans = _plan_chunks(x0, x1, y1 - y0, self.split_ratio,
                                 self.split_overlap, ink)
            box = _bbox(poly)
            plan.append((len(crops), spans, box))
            for cx0, cx1 in spans:
                crops.append(arr[y0:y1, cx0:cx1])
        crops = [_maybe_bgr(c) for c in crops]
        rec_res, rec_elapse = engine.text_rec(crops)
        text_score = float(getattr(engine, "text_score", 0.5) or 0.0)
        lines: list[str] = []
        boxes: list[tuple] = []
        scores: list[float] = []
        for start, spans, box in plan:
            parts = []
            chunk_scores = []
            for i in range(len(spans)):
                text, score = rec_res[start + i][0], rec_res[start + i][1]
                parts.append(str(text or ""))
                try:
                    chunk_scores.append(float(score))
                except (TypeError, ValueError):
                    chunk_scores.append(0.0)
            stitched = parts[0].strip()
            for part in parts[1:]:
                stitched = _stitch_text(stitched, part)
            score = sum(chunk_scores) / len(chunk_scores) if chunk_scores else 0.0
            if score < text_score or not stitched:
                continue
            lines.append(stitched)
            boxes.append(box)
            scores.append(score)
        conf = sum(scores) / len(scores) if scores else 0.0
        stages = {"det": det_elapse * 1000.0, "rec": rec_elapse * 1000.0}
        if not lines:
            return [], [], 0.0, stages
        return lines, boxes, conf, stages

    def _recognize_single(self, arr) -> tuple[list[str], list[tuple], float, dict]:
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


def _maybe_bgr(crop):
    """BGR-flip color crops (PaddleOCR trains on BGR); gray is symmetric."""
    try:
        import numpy as _np
        if crop.ndim == 3 and crop.shape[2] == 3:
            sample = _np.ascontiguousarray(crop).reshape(-1, 3)[:256]
            if not (sample[:, 0] == sample[:, 1]).all():
                return _np.ascontiguousarray(crop[:, :, ::-1])
    except Exception:
        pass
    return crop


def _plan_chunks(x0: int, x1: int, height: int, ratio: float,
                 overlap: float, ink: object = None) -> list[tuple[int, int]]:
    """Split ``[x0, x1)`` into overlapping ``(cx0, cx1)`` chunk spans.

    Wide boxes are cut so each chunk's aspect stays near ``ratio`` (the
    recognizer's width cap). Interior boundaries snap to whitespace gaps in
    the column-ink ``ink`` profile when one is given, so chunks never start
    or end mid-glyph (cut glyphs make the recognizer hallucinate). Chunks
    overlap by ``overlap`` fraction so the shared words stitch cleanly.
    Narrow boxes pass through untouched.
    """
    width = max(1, x1 - x0)
    height = max(1, int(height))
    n = max(1, int((width / height + ratio - 1) // ratio))
    if n <= 1:
        return [(x0, x1)]
    step = width / n
    bounds = [x0 + i * step for i in range(n + 1)]
    if ink is not None:
        bounds = _snap_bounds(bounds, ink, x0, step)
    # Snapping can bunch boundaries into slivers with no context to read;
    # drop any boundary that would leave a chunk narrower than ~3 line
    # heights (merged back into its neighbour).
    min_w = max(3.0 * height, step * 0.6)
    bounds = _drop_slivers(bounds, min_w)
    ov = step * overlap
    spans = []
    for i in range(len(bounds) - 1):
        cx0 = int(bounds[i] - (ov if i > 0 else 0))
        cx1 = int(bounds[i + 1] + (ov if i < len(bounds) - 2 else 0))
        spans.append((max(x0, cx0), min(x1, cx1)))
    return spans


def _drop_slivers(bounds: list[float], min_w: float) -> list[float]:
    """Remove interior boundaries that would create too-narrow chunks."""
    out = list(bounds)
    i = 1
    while i < len(out) - 1:
        if out[i] - out[i - 1] < min_w:
            out.pop(i)  # merge the sliver into the next chunk
            continue
        i += 1
    # Re-check from the right for a trailing sliver.
    while len(out) > 2 and out[-1] - out[-2] < min_w:
        out.pop(-2)
    return out


def _snap_bounds(bounds: list[float], ink, x0: int, step: float) -> list[float]:
    """Move interior boundaries to nearby whitespace gaps.

    Word spaces are the widest below-threshold runs in the column-ink
    profile; glyph counters are narrower and usually still carry stroke ink
    in the column. Falls back to the grid point when no gap is near.
    """
    try:
        import numpy as _np
        prof = _np.asarray(ink, dtype=_np.float32)
        n = len(prof)
        if prof.ndim != 1 or n < 8 or float(prof.max()) <= 0:
            return list(bounds)
        thr = float(prof.max()) * 0.35
        runs: list[tuple[int, int]] = []
        start = None
        for i, v in enumerate(prof < thr):
            if v and start is None:
                start = i
            elif not v and start is not None:
                runs.append((start, i))
                start = None
        if start is not None:
            runs.append((start, n))
        runs = [(a, b) for a, b in runs if b - a >= 2]
        if not runs:
            return list(bounds)
        out = [bounds[0]]
        r = max(8.0, min(step * 0.4, n / 8))
        for b in bounds[1:-1]:
            center = b - x0
            cands = [run for run in runs
                     if run[0] - r <= center <= run[1] + r]
            if not cands:
                out.append(b)
                continue
            # Widest gap wins (word spaces beat glyph counters); ties go
            # to the run nearest the ideal grid point.
            cands.sort(key=lambda run: (-(run[1] - run[0]),
                                        abs((run[0] + run[1]) / 2 - center)))
            a, c = cands[0]
            out.append(float(x0 + (a + c) / 2))
        out.append(bounds[-1])
        return out
    except Exception:
        return list(bounds)


def _word_overlap(L: list[str], R: list[str]) -> list[str] | None:
    """Join on the longest suffix-of-L == prefix-of-R word run, if any."""
    for k in range(min(len(L), len(R)), 0, -1):
        if L[-k:] == R[:k]:
            return L + R[k:]
    return None


def _stitch_text(left: str, right: str) -> str:
    """Join two overlapping fragments, de-duplicating the shared part.

    Chunk edges often cut words, leaving ghost fragments (``"b has"``) or
    truncated words (``"go"`` + ``"s good"``) on either side. Matching runs
    from strict to lenient: exact word overlap, then fragment-aware trims
    (a head word duplicating the previous chunk's tail, a tail word that is
    a corrupt fragment of the next chunk's head), then ghost-stripped and
    plain character overlap anchored at the seam. Anchors keep coincidental
    matches from gluing unrelated text.
    """
    left, right = (left or "").strip(), (right or "").strip()
    if not left:
        return right
    if not right:
        return left
    lw, rw = left.split(), right.split()
    hit = _word_overlap(lw, rw)
    if hit is not None:
        return " ".join(hit)
    L, R = lw[:], rw[:]
    r_trimmed = False
    # B's head word duplicates (a fragment of) A's second-to-last word.
    if len(L) >= 2 and R and len(R[0]) >= 2 and (R[0] == L[-2] or L[-2].endswith(R[0])):
        R = R[1:]
        r_trimmed = True
        if not R:
            return " ".join(L)
        hit = _word_overlap(L, R)
        if hit is not None:
            return " ".join(hit)
    l_trimmed = False
    # A's tail word is a corrupt fragment of B's head word ("alv" of
    # "always"). Only trusted when duplication was already seen, so clean
    # seams like "the"|"then" never lose a word.
    if r_trimmed and L and R:
        a, b = L[-1], R[0]
        if len(a) >= 2 and len(b) >= 4 and a != b and b.startswith(a[:2]):
            L = L[:-1]
            l_trimmed = True
            hit = _word_overlap(L, R)
            if hit is not None:
                return " ".join(hit)
    if r_trimmed and l_trimmed:
        return " ".join(L + R)
    spaced = " " in left and " " in right
    # Ghost fragment (1-3 chars from a cut glyph) at the head of right.
    for drop in (1, 2, 3):
        if drop < len(right):
            hit = _char_overlap(left, right[drop:], minimum=3)
            if hit:
                return hit
    hit = _char_overlap(left, right, minimum=3, word_boundary=spaced)
    if hit:
        return hit
    # Last resort for tiny seams; chunks always share source pixels.
    if len(left) > 6 and len(right) > 6:
        hit = _char_overlap(left, right, minimum=2, word_boundary=spaced)
        if hit:
            return hit
    return f"{left} {right}"


def _char_overlap(left: str, right: str, minimum: int,
                  word_boundary: bool = False) -> str | None:
    """Merge when a suffix of ``left`` equals a prefix of ``right``.

    With ``word_boundary`` (spaced text on both sides), the match must end
    at a word boundary on the right, so a complete word like "the" is never
    swallowed into "then". Mid-word reconstruction ("go" + "od") still works
    through the ghost-drop path, which implies edge damage.
    """
    top = min(len(left), len(right))
    for k in range(top, minimum - 1, -1):
        if k < len(right) and word_boundary and right[k] != " ":
            continue
        if left.endswith(right[:k]):
            return (left + right[k:]).strip()
    return None
