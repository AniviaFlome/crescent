"""Region helpers: hashing, equality, auto textbox detect (stdlib+numpy-optional)."""
from __future__ import annotations

import hashlib


def hash_frame(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frames_equal(a: bytes | None, b: bytes | None) -> bool:
    return a is not None and b is not None and hash_frame(a) == hash_frame(b)


class RegionSelector:
    """Pure-math region handling so UI stays thin."""

    def __init__(self, x: int = 0, y: int = 0, w: int = 800, h: int = 200):
        self.x, self.y, self.w, self.h = int(x), int(y), int(w), int(h)

    def normalized(self, p0: tuple[int, int], p1: tuple[int, int]) -> RegionSelector:
        x0, y0 = p0
        x1, y1 = p1
        self.x, self.y = min(x0, x1), min(y0, y1)
        self.w, self.h = abs(x1 - x0), abs(y1 - y0)
        return self

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.w, self.h)

    def crop_png(self, png_bytes: bytes) -> bytes:
        """Crop PNG bytes to region without hard dep: Pillow if present else raw."""
        try:
            import io

            from PIL import Image
        except Exception:
            return png_bytes
        try:
            img = Image.open(io.BytesIO(png_bytes))
            iw, ih = img.size
            x = max(0, min(self.x, iw - 1))
            y = max(0, min(self.y, ih - 1))
            w = max(1, min(self.w, iw - x))
            h = max(1, min(self.h, ih - y))
            out = img.crop((x, y, x + w, y + h))
            buf = io.BytesIO()
            out.save(buf, format="PNG")
            return buf.getvalue()
        except Exception:
            return png_bytes


def detect_textbox(png_bytes: bytes) -> tuple[int, int, int, int] | None:
    """Heuristic: largest dark horizontal band in lower half. Needs Pillow+cv2; None if unavailable."""
    try:
        import io  # noqa: F401 — availability probes; the body re-imports

        import numpy as np  # noqa: F401 — under private aliases below
        from PIL import Image  # noqa: F401
    except Exception:
        return None
    try:
        import cv2
    except Exception:
        cv2 = None
    try:
        import io as _io

        from PIL import Image as _I
        img = _I.open(_io.BytesIO(png_bytes)).convert("L")
        import numpy as _np
        a = _np.array(img)
        h, w = a.shape
        lower = a[h // 2:, :]
        if cv2 is not None:
            _, th = cv2.threshold(lower, 60, 255, cv2.THRESH_BINARY_INV)
            contours, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            best = None
            best_area = 0
            for c in contours:
                x, y, cw, ch = cv2.boundingRect(c)
                if cw > w * 0.4 and h * 0.08 < ch < h * 0.4:
                    area = cw * ch
                    if area > best_area:
                        best_area = area
                        best = (x, y + h // 2, cw, ch)
            return best
        # pure-numpy fallback: darkest full-width strip
        row_mean = lower.mean(axis=1)
        dark = row_mean < 60
        if not dark.any():
            return None
        ys = dark.nonzero()[0]
        y0, y1 = int(ys.min()) + h // 2, int(ys.max()) + h // 2
        return (0, y0, w, max(10, y1 - y0))
    except Exception:
        return None
