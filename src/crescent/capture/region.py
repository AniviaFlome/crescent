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


def _legacy_dark_band(a, cv2=None):
    """Original lower-half dark-band heuristic (kept for VN plates)."""
    h, w = a.shape
    lower = a[h // 2:, :]
    if cv2 is not None:
        import numpy as _np
        _, th = cv2.threshold(lower.astype(_np.uint8), 60, 255,
                              cv2.THRESH_BINARY_INV)
        contours, _ = cv2.findContours(th, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        best = None
        best_area = 0
        for c in contours:
            x, y, cw, ch = cv2.boundingRect(c)
            if cw > w * 0.4 and h * 0.08 < ch < h * 0.4:
                # findContours follows a bright interior's outline too; the
                # candidate must actually be dark inside to be a dark band.
                try:
                    if float(lower[y:y + ch, x:x + cw].mean()) >= 140.0:
                        continue
                except Exception:
                    continue
                area = cw * ch
                if area > best_area:
                    best_area = area
                    best = (int(x), int(y + h // 2), int(cw), int(ch))
        return best
    # pure-numpy fallback: darkest full-width strip
    row_mean = lower.mean(axis=1)
    dark = row_mean < 60
    if not dark.any():
        return None
    ys = dark.nonzero()[0]
    y0, y1 = int(ys.min()) + h // 2, int(ys.max()) + h // 2
    return (0, y0, w, max(10, y1 - y0))


def _dilate_grid(mask, rx: int, ry: int):
    """Small binary dilation on a coarse grid (cv2-free)."""
    out = mask.copy()
    for dy in range(-ry, ry + 1):
        for dx in range(-rx, rx + 1):
            if dx == 0 and dy == 0:
                continue
            y_src0 = max(0, -dy)
            y_src1 = mask.shape[0] - max(0, dy)
            x_src0 = max(0, -dx)
            x_src1 = mask.shape[1] - max(0, dx)
            y_dst0 = max(0, dy)
            y_dst1 = y_dst0 + (y_src1 - y_src0)
            x_dst0 = max(0, dx)
            x_dst1 = x_dst0 + (x_src1 - x_src0)
            if y_dst1 <= y_dst0 or x_dst1 <= x_dst0:
                continue
            out[y_dst0:y_dst1, x_dst0:x_dst1] |= mask[
                y_src0:y_src1, x_src0:x_src1]
    return out


def _grid_components(mask):
    """4-connected components of a small boolean grid -> bboxes (r0,c0,r1,c1)."""
    gh, gw = mask.shape
    seen = mask.copy()
    boxes = []
    for r in range(gh):
        for c in range(gw):
            if not seen[r, c]:
                continue
            stack = [(r, c)]
            seen[r, c] = False
            r0 = r1 = r
            c0 = c1 = c
            cells = 0
            while stack:
                cr, cc = stack.pop()
                cells += 1
                r0 = min(r0, cr)
                r1 = max(r1, cr)
                c0 = min(c0, cc)
                c1 = max(c1, cc)
                for nr, nc in ((cr - 1, cc), (cr + 1, cc),
                               (cr, cc - 1), (cr, cc + 1)):
                    if 0 <= nr < gh and 0 <= nc < gw and seen[nr, nc]:
                        seen[nr, nc] = False
                        stack.append((nr, nc))
            boxes.append((r0, c0, r1, c1, cells))
    return boxes


def _candidate_boxes(np, a):
    """Text-density/edge candidates across the frame (light/low-contrast safe)."""
    h, w = a.shape
    if h < 16 or w < 16:
        return []
    # Local gradient magnitude. The adaptive threshold keeps faint text
    # above the noise floor while uniform noise folds into a flat high baseline.
    gx = np.zeros_like(a)
    gy = np.zeros_like(a)
    gx[:, 1:] = np.abs(a[:, 1:] - a[:, :-1])
    gy[1:, :] = np.abs(a[1:, :] - a[:-1, :])
    grad = np.maximum(gx, gy)
    p50 = float(np.median(grad))
    p90 = float(np.percentile(grad, 90))
    thr = max(3.0, min(24.0, max(p50 * 2.5, p90 * 0.35)))
    edge = grad >= thr
    global_density = float(edge.mean())
    if global_density <= 0.0 or global_density > 0.55:
        return []  # blank or noise-like frame
    cell = max(8, min(32, round(min(h, w) / 40.0)))
    gh = h // cell
    gw = w // cell
    if gh < 2 or gw < 2:
        return []
    cells = edge[:gh * cell, :gw * cell].reshape(
        gh, cell, gw, cell).mean(axis=(1, 3))
    med = float(np.median(cells))
    cell_thr = max(0.035, med + 0.06)
    active = cells > cell_thr
    if not active.any():
        return []
    active = _dilate_grid(active, 3, 1)
    boxes = []
    for r0, c0, r1, c1, ncells in _grid_components(active):
        if ncells < 2:
            continue
        x0 = c0 * cell
        y0 = r0 * cell
        x1 = min(w, (c1 + 1) * cell)
        y1 = min(h, (r1 + 1) * cell)
        # Refine from dilated cells to the actual edge-pixel bbox.
        sub = edge[y0:y1, x0:x1]
        ys, xs = np.nonzero(sub)
        if xs.size == 0:
            continue
        rx0, rx1 = int(xs.min()), int(xs.max()) + 1
        ry0, ry1 = int(ys.min()), int(ys.max()) + 1
        x0, x1 = x0 + rx0, x0 + rx1
        y0, y1 = y0 + ry0, y0 + ry1
        bw, bh = x1 - x0, y1 - y0
        if bw < max(24, int(w * 0.18)) or bh < max(8, int(h * 0.02)):
            continue
        if bh > int(h * 0.72) or bw > int(w * 0.97):
            continue
        if bw / max(1, bh) < 1.25:
            continue
        # Flat blocks/outlines have edges only at the perimeter; require
        # text-like activity inside so a solid rectangle is not a "textbox".
        mx = max(2, round(bw * 0.05))
        my = max(2, round(bh * 0.08))
        ix0, iy0 = x0 + mx, y0 + my
        ix1, iy1 = x1 - mx, y1 - my
        if ix1 <= ix0 or iy1 <= iy0:
            continue
        interior = edge[iy0:iy1, ix0:ix1]
        int_density = float(interior.mean()) if interior.size else 0.0
        if int_density < 0.025 or int_density > 0.65:
            continue
        cy = (y0 + y1) * 0.5 / max(1, h)
        score = (bw * bh) * (0.25 + min(0.75, int_density * 3.0)) * (0.9 + 0.35 * cy)
        boxes.append((float(score), (int(x0), int(y0), int(bw), int(bh)),
                      {"source": "text_density", "interior_density": int_density}))
    return boxes


def detect_textbox_candidates(png_bytes: bytes) -> list[dict]:
    """Diagnostic view of region candidates: scored boxes + source metadata.

    Returns an empty list when Pillow/numpy are unavailable or no text-like
    region exists. Kept public for diagnostics/tests; ``detect_textbox`` is
    the stable production entry point.
    """
    try:
        import io

        import numpy as np
        from PIL import Image
    except Exception:
        return []
    try:
        with Image.open(io.BytesIO(png_bytes)) as img:
            a = np.asarray(img.convert("L"), dtype=np.float32)
    except Exception:
        return []
    if a.ndim != 2 or a.shape[0] < 2 or a.shape[1] < 2:
        return []
    try:
        import cv2
    except Exception:
        cv2 = None
    cands: list[dict] = []
    legacy = _legacy_dark_band(a, cv2)
    if legacy is not None:
        _lx, _ly, lw, lh = legacy
        cands.append({
            "box": legacy,
            "score": float(lw * lh) * 1.2,
            "source": "dark_band",
            "interior_density": 0.0,
        })
    try:
        for score, box, meta in _candidate_boxes(np, a):
            cands.append({"box": box, "score": float(score), **meta})
    except Exception:
        pass
    cands.sort(key=lambda c: c["score"], reverse=True)
    return cands


def detect_textbox(png_bytes: bytes) -> tuple[int, int, int, int] | None:
    """Detect a text region from edges/text density plus legacy dark bands.

    Combines the historical lower-half dark-band heuristic (classic VN
    plates) with edge/contrast/text-density candidates that also find light
    panels, outlined text and low-contrast scenes anywhere in the frame.
    Returns image-relative ``(x, y, w, h)`` or ``None`` when nothing
    text-like is present; degrades cleanly without Pillow/numpy/cv2.
    """
    cands = detect_textbox_candidates(png_bytes)
    if not cands:
        return None
    box = cands[0]["box"]
    try:
        x, y, bw, bh = (int(v) for v in box)
    except Exception:
        return None
    if bw <= 0 or bh <= 0:
        return None
    return (max(0, x), max(0, y), bw, bh)
