"""Frame gate: decide when a captured frame is worth OCR'ing.

The naive loop OCRs on every timer tick, which pegs a core while a textbox
sits still. This gate only lets a frame through when it is *new* and has
settled for `stable_ticks` consecutive polls, and never OCRs the same frame
twice. Idle scenes cost one comparison per tick and nothing else.

Two comparison modes (LunaTranslator "periodic" vs "analyze image update"):

* Exact (default): callers feed a hash string; only byte-identical frames
  count as stable/same. Cheap, but any 1px jitter on a live2D background
  re-triggers OCR + translate.
* Fuzzy: callers feed a `frame_signature()` (downscaled grayscale bytes) and
  set the thresholds below 1.0. A frame counts as *stable* once consecutive
  screenshots are similar enough (typewriter text has settled) and as
  *changed* once it differs enough from the last OCR'd frame. That lets the
  poll run fast without OCR running on every tick.
"""
from __future__ import annotations

_SIG_SIDE = 32  # downscaled signature edge; 32x32 gray = 1 KiB
_MSSIM_SIDE = 48  # Luna MSSIM comparison size; 48x48 keeps blocks cheap
_MSSIM_BLOCK = 8


def frame_signature(png: bytes) -> bytes | None:
    """Downscale a PNG to a small grayscale signature for fuzzy comparison.

    Never raises: on any decode failure the caller can fall back to exact
    hashing (returns None).
    """
    if not png:
        return None
    try:
        import io

        from PIL import Image
        with Image.open(io.BytesIO(png)) as img:
            small = img.convert("L").resize((_SIG_SIDE, _SIG_SIDE))
            return small.tobytes()
    except Exception:
        return None


def frame_gray(png: bytes, side: int = _MSSIM_SIDE):
    """Downscaled grayscale array for SSIM comparison, or None on failure."""
    if not png:
        return None
    try:
        import io

        import numpy as np
        from PIL import Image
        with Image.open(io.BytesIO(png)) as img:
            small = img.convert("L").resize((side, side))
            return np.asarray(small, dtype=np.float64)
    except Exception:
        return None


def _block_ssim(a, b):
    """Per-8x8-block SSIM matrix in 0..1, or None if unavailable/invalid."""
    try:
        import numpy as np  # noqa: F401 — the import IS the probe
    except Exception:
        return None
    try:
        if a is None or b is None:
            return None
        if tuple(a.shape) != tuple(b.shape):
            return None
        h, w = a.shape
        block = _MSSIM_BLOCK
        if h < block or w < block:
            return None
        hb, wb = h // block, w // block
        ma = a[:hb * block, :wb * block].reshape(hb, block, wb, block)
        mb = b[:hb * block, :wb * block].reshape(hb, block, wb, block)
        mu_a = ma.mean(axis=(1, 3))
        mu_b = mb.mean(axis=(1, 3))
        va = ma.var(axis=(1, 3))
        vb = mb.var(axis=(1, 3))
        cov = ((ma - mu_a[:, None, :, None])
               * (mb - mu_b[:, None, :, None])).mean(axis=(1, 3))
        lim = 255.0
        c1 = (0.01 * lim) ** 2
        c2 = (0.03 * lim) ** 2
        return ((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / (
            (mu_a ** 2 + mu_b ** 2 + c1) * (va + vb + c2))
    except Exception:
        return None


def mssim(a, b) -> float:
    """Mean block SSIM in 0..1 — Luna's frame comparison metric.

    Uniform 8x8 blocks with the standard C1/C2 stabilization, so Luna's
    thresholds (0.5 settled, 0.95 changed) carry the same meaning.
    Never raises; mismatched shapes or missing numpy score 0.0.
    """
    score = _block_ssim(a, b)
    if score is None:
        return 0.0
    try:
        return float(score.mean())
    except Exception:
        return 0.0


def change_similarity(a, b) -> float:
    """Localized similarity in 0..1 for detecting dialogue changes in wide boxes.

    For 2D grayscale arrays, averages the lowest 25% of 8x8 block SSIM scores
    so a short line changing inside a mostly dark dialogue box is not diluted
    past the consistency threshold by unchanged background blocks, while
    uniform noise/compression keeps every block high.
    """
    if a is None or b is None:
        return 0.0
    if isinstance(a, tuple) and isinstance(b, tuple):
        if not a or len(a) != len(b):
            return 0.0
        return min(change_similarity(x, y) for x, y in zip(a, b))
    if hasattr(a, "shape") and hasattr(b, "shape"):
        score = _block_ssim(a, b)
        if score is None:
            return 0.0
        try:
            flat = score.ravel()
            k = max(1, flat.size // 4)
            flat.sort()
            return float(flat[:k].mean())
        except Exception:
            return 0.0
    return frame_similarity(a, b)


def frame_similarity(a, b) -> float:
    """Similarity of two signatures in 0..1, whatever form they take.

    MSSIM arrays (Luna's metric) win; byte signatures fall back to the old
    mean-absolute-difference; anything else is equality.
    """
    if a is None or b is None:
        return 0.0
    if isinstance(a, tuple) and isinstance(b, tuple):
        if not a or len(a) != len(b):
            return 0.0
        return min(frame_similarity(x, y) for x, y in zip(a, b))
    if hasattr(a, "shape") and hasattr(b, "shape"):
        return mssim(a, b)
    if isinstance(a, (bytes, bytearray)) and isinstance(b, (bytes, bytearray)):
        return signature_similarity(bytes(a), bytes(b))
    return 1.0 if a == b else 0.0


def signature_similarity(a: bytes | None, b: bytes | None) -> float:
    """Mean-absolute-difference similarity of two signatures, 0.0..1.0.

    Identical signatures score 1.0, unrelated ones near 0.0. Handles PIL's
    occasional differing buffer lengths by treating that as "not similar".
    """
    if not a or not b or len(a) != len(b):
        return 0.0
    diff = 0
    for x, y in zip(a, b):
        d = x - y
        diff += d if d >= 0 else -d
    return 1.0 - (diff / (len(a) * 255.0))


class FrameGate:
    def __init__(self, stable_ticks: int = 2,
                 stability_threshold: float = 1.0,
                 consistency_threshold: float = 1.0):
        self.stable_ticks = max(1, int(stable_ticks))
        # 1.0 means "must be identical" (exact hash mode).
        self.stability_threshold = _clamp01(stability_threshold, 1.0)
        self.consistency_threshold = _clamp01(consistency_threshold, 1.0)
        self._last: object | None = None
        self._stable = 0
        self._ocr: object | None = None

    @property
    def fuzzy(self) -> bool:
        return (self.stability_threshold < 1.0
                or self.consistency_threshold < 1.0)

    def _similarity(self, a, b) -> float:
        return frame_similarity(a, b)

    def offer(self, frame) -> bool:
        """Feed a frame hash (exact mode) or signature (fuzzy). True = OCR it."""
        if frame is None:
            return False
        if self._last is None:
            self._last = frame
            self._stable = 0
            return False
        if self._similarity(self._last, frame) >= self.stability_threshold:
            self._stable += 1
            self._last = frame
        else:
            self._last = frame
            self._stable = 0
            return False
        if self._stable < self.stable_ticks:
            return False
        if self._ocr is not None and change_similarity(self._ocr, frame) >= self.consistency_threshold:
            return False
        self._ocr = frame
        return True

    def seed(self, frame) -> None:
        """Record a forced-capture frame as settled and already OCR'd."""
        if frame is None:
            return
        self._last = frame
        self._ocr = frame
        self._stable = self.stable_ticks

    def reset(self) -> None:
        self._last = None
        self._stable = 0
        self._ocr = None


def _clamp01(value, default: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, v))
