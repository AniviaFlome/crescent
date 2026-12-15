"""Region helpers: hashing, equality, raw frames, auto textbox detect."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


def hash_frame(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frames_equal(a: bytes | None, b: bytes | None) -> bool:
    return a is not None and b is not None and hash_frame(a) == hash_frame(b)


_FORMAT_CHANNELS = {
    "bgrx": 4, "bgra": 4, "bgr": 3, "rgb": 3, "rgba": 4,
    "l": 1, "gray": 1, "grey": 1, "g": 1,
}


def _channels_for_format(fmt: str) -> int:
    return _FORMAT_CHANNELS.get(str(fmt or "").strip().lower(), 0)


@dataclass
class RawFrame:
    """Raw pixel frame with dimensions and pixel format.

    ``data`` is tightly-packed BGRx/BGRA/BGR/RGB/RGBA/gray bytes (the portal's
    native layout is BGRx) or a numpy ``(h, w[, c])`` array. Conversion to PIL
    and grayscale signatures is cached on the frame so capture, frame gating,
    preprocessing and OCR can share one decode without a PNG roundtrip.
    """

    data: object
    width: int
    height: int
    pixel_format: str = "BGRx"
    _cache: dict = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.width = int(self.width)
        self.height = int(self.height)
        self.pixel_format = str(self.pixel_format or "BGRx")
        if isinstance(self.data, memoryview):
            self.data = self.data.tobytes()
        elif isinstance(self.data, bytearray):
            self.data = bytes(self.data)
        elif not isinstance(self.data, bytes):
            try:
                import numpy as np
                arr = np.asarray(self.data)
                self.data = np.array(arr, copy=True, order="C")
            except Exception:
                pass
        self.validate()

    def validate(self) -> RawFrame:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("raw frame has invalid dimensions")
        fmt = self.pixel_format.strip().lower()
        if isinstance(self.data, (bytes, bytearray, memoryview)):
            channels = _channels_for_format(fmt)
            if channels <= 0:
                raise ValueError(f"unsupported raw pixel format: {self.pixel_format}")
            expected = self.width * self.height * channels
            if len(self.data) < expected:
                raise ValueError(
                    f"raw frame too short: {len(self.data)} < {expected} bytes")
            return self
        shape = getattr(self.data, "shape", None)
        if shape is None or len(shape) < 2:
            raise ValueError("raw frame data must be bytes or an ndarray")
        if int(shape[0]) != self.height or int(shape[1]) != self.width:
            raise ValueError(
                f"raw frame array shape {tuple(shape)} does not match "
                f"{self.width}x{self.height}")
        if len(shape) == 3:
            channels = _channels_for_format(fmt)
            if channels and int(shape[2]) != channels:
                # Bare 3-channel ndarrays are RGB by convention; 4-channel
                # ndarrays are portal BGRx unless a format was specified.
                raise ValueError(
                    f"raw frame array channels {int(shape[2])} do not match "
                    f"{self.pixel_format}")
        elif len(shape) != 2:
            raise ValueError("raw frame array must be 2D or 3D")
        return self

    def to_pil(self):
        """Return (and cache) an RGB PIL image without any PNG roundtrip."""
        cached = self._cache.get("pil_rgb")
        if cached is not None:
            return cached
        from PIL import Image

        fmt = self.pixel_format.strip().lower()
        data = self.data
        is_array = not isinstance(data, (bytes, bytearray, memoryview))
        w, h = self.width, self.height
        if is_array:
            import numpy as np

            arr = np.asarray(data)
            if arr.dtype != np.uint8:
                arr = arr.astype(np.uint8)
            if arr.ndim == 2:
                arr = arr[:, :, None]
            if fmt in ("bgrx", "bgra"):
                rgb = np.ascontiguousarray(arr[:, :, 2::-1])
                img = Image.fromarray(rgb, "RGB")
            elif fmt == "bgr":
                rgb = np.ascontiguousarray(arr[:, :, ::-1])
                img = Image.fromarray(rgb, "RGB")
            elif fmt == "rgba":
                img = Image.fromarray(np.ascontiguousarray(arr[:, :, :3]), "RGB")
            elif fmt in ("l", "gray", "grey", "g"):
                gray = arr[:, :, 0] if arr.ndim == 3 else arr
                img = Image.fromarray(np.ascontiguousarray(gray), "L").convert("RGB")
            else:
                img = Image.fromarray(np.ascontiguousarray(arr[:, :, :3]), "RGB")
            if img.mode != "RGB":
                img = img.convert("RGB")
        else:
            raw = bytes(data)
            pixels = w * h
            if fmt in ("bgrx", "bgra"):
                img = Image.frombytes(
                    "RGB", (w, h), raw[:pixels * 4], "raw", "BGRX")
            elif fmt == "bgr":
                img = Image.frombytes(
                    "RGB", (w, h), raw[:pixels * 3], "raw", "BGR")
            elif fmt == "rgb":
                img = Image.frombytes(
                    "RGB", (w, h), raw[:pixels * 3], "raw", "RGB")
            elif fmt == "rgba":
                img = Image.frombytes("RGBA", (w, h), raw[:pixels * 4]).convert("RGB")
            elif fmt in ("l", "gray", "grey", "g"):
                img = Image.frombytes("L", (w, h), raw[:pixels]).convert("RGB")
            else:
                raise ValueError(f"unsupported raw pixel format: {self.pixel_format}")
        self._cache["pil_rgb"] = img
        return img

    def rgb_array(self):
        cached = self._cache.get("rgb_array")
        if cached is not None:
            return cached
        try:
            import numpy as np
            arr = np.asarray(self.to_pil(), dtype=np.uint8)
        except Exception:
            return None
        self._cache["rgb_array"] = arr
        return arr

    def gray_array(self, side: int = 48):
        side = int(side)
        key = ("gray", side)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        try:
            import numpy as np
            small = self.to_pil().convert("L").resize((side, side))
            arr = np.asarray(small, dtype=np.float64)
        except Exception:
            return None
        self._cache[key] = arr
        return arr

    def signature_bytes(self, side: int = 32) -> bytes | None:
        side = int(side)
        key = ("sig_bytes", side)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        try:
            small = self.to_pil().convert("L").resize((side, side))
            out = small.tobytes()
        except Exception:
            return None
        self._cache[key] = out
        return out

    def to_png(self, compress_level: int = 0) -> bytes:
        key = ("png", int(compress_level))
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        import io

        from PIL import Image

        fmt = self.pixel_format.strip().lower()
        data = self.data
        if (fmt in ("bgrx", "bgra")
                and isinstance(data, (bytes, bytearray, memoryview))):
            img = Image.frombytes(
                "RGB", (self.width, self.height),
                bytes(data)[:self.width * self.height * 4], "raw", "BGRX")
        else:
            img = self.to_pil()
        buf = io.BytesIO()
        img.save(buf, format="PNG", compress_level=int(compress_level))
        out = buf.getvalue()
        self._cache[key] = out
        return out

    def digest(self) -> str:
        key = "digest"
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        data = self.data
        if not isinstance(data, (bytes, bytearray, memoryview)):
            try:
                import numpy as np
                data = np.ascontiguousarray(data).tobytes()
            except Exception:
                data = bytes(data)
        h = hashlib.sha256()
        h.update(f"{self.pixel_format}:{self.width}x{self.height}:".encode())
        h.update(bytes(data))
        out = h.hexdigest()
        self._cache[key] = out
        return out


def _default_format_for_data(data) -> str:
    if isinstance(data, (bytes, bytearray, memoryview)):
        return "BGRx"
    shape = getattr(data, "shape", None)
    if shape is not None:
        if len(shape) == 2 or (len(shape) == 3 and int(shape[2]) == 1):
            return "L"
        if len(shape) == 3:
            return "BGRx" if int(shape[2]) == 4 else "RGB"
    return "BGRx"


def coerce_raw_frame(image) -> RawFrame:
    """Normalize a tuple/dict/ndarray/structured raw frame to ``RawFrame``."""
    if isinstance(image, RawFrame):
        return image
    if image is None:
        raise ValueError("no frame")
    if isinstance(image, dict):
        data = image.get("data")
        if data is None:
            data = image.get("bytes", image.get("raw"))
        width = image.get("width", image.get("w"))
        height = image.get("height", image.get("h"))
        fmt = image.get("pixel_format", image.get("format"))
        if data is None or width is None or height is None:
            raise ValueError("raw frame mapping is missing fields")
        return RawFrame(data, width, height, fmt or _default_format_for_data(data))
    if isinstance(image, tuple):
        if len(image) == 3:
            data, width, height = image
            fmt = _default_format_for_data(data)
        elif len(image) == 4:
            data, width, height, fmt = image
        else:
            raise ValueError("raw frame tuple must be (data, width, height)")
        return RawFrame(data, width, height, fmt)
    shape = getattr(image, "shape", None)
    if shape is not None and len(shape) >= 2:
        if len(shape) == 2:
            height, width = int(shape[0]), int(shape[1])
            fmt = getattr(image, "pixel_format", "L")
        elif len(shape) == 3:
            height, width, channels = (int(v) for v in shape[:3])
            default_fmt = "BGRx" if channels == 4 else "L" if channels == 1 else "RGB"
            fmt = getattr(image, "pixel_format", default_fmt)
        else:
            raise ValueError("raw frame array must be 2D or 3D")
        return RawFrame(image, width, height, fmt)
    raise ValueError(f"unsupported raw frame type: {type(image).__name__}")


def crop_raw_frame(frame, x: int, y: int, w: int, h: int) -> RawFrame | None:
    """Clamp and slice a raw frame, copying the crop away from its source."""
    try:
        raw = coerce_raw_frame(frame)
    except Exception:
        return None
    fw, fh = raw.width, raw.height
    left, top = max(0, int(x)), max(0, int(y))
    right, bottom = min(fw, int(x) + int(w)), min(fh, int(y) + int(h))
    if right <= left or bottom <= top:
        return None
    if left == 0 and top == 0 and right == fw and bottom == fh:
        return raw
    fmt = raw.pixel_format
    data = raw.data
    fmt_key = fmt.strip().lower()
    channels = _channels_for_format(fmt_key)
    if isinstance(data, (bytes, bytearray, memoryview)):
        stride = fw * channels
        source = memoryview(data)
        if left == 0 and right == fw:
            start = top * stride
            out = source[start:bottom * stride].tobytes()
        else:
            rows = []
            for row in range(top, bottom):
                start = row * stride + left * channels
                rows.append(source[start:start + (right - left) * channels].tobytes())
            out = b"".join(rows)
        return RawFrame(out, right - left, bottom - top, fmt)
    try:
        import numpy as np
        arr = np.asarray(data)
        crop = arr[top:bottom, left:right]
        return RawFrame(crop, right - left, bottom - top, fmt)
    except Exception:
        return None


def image_to_pil(image):
    """Open PNG/image bytes, PIL image, ndarray or RawFrame as a PIL image."""
    if isinstance(image, RawFrame):
        return image.to_pil()
    if isinstance(image, (bytes, bytearray, memoryview)):
        import io

        from PIL import Image
        with Image.open(io.BytesIO(bytes(image))) as img:
            img.load()
            return img.copy()
    if isinstance(image, (tuple, dict)) or hasattr(image, "shape"):
        return coerce_raw_frame(image).to_pil()
    # PIL.Image.Image
    if hasattr(image, "convert") and hasattr(image, "size") and hasattr(image, "mode"):
        return image
    raise ValueError(f"unsupported image type: {type(image).__name__}")


def image_to_rgb_array(image):
    """Decode any supported image form to a uint8 RGB ndarray."""
    try:
        import numpy as np
    except Exception:
        return None
    try:
        if isinstance(image, RawFrame):
            return image.rgb_array()
        if isinstance(image, (bytes, bytearray, memoryview)):
            import io

            from PIL import Image
            with Image.open(io.BytesIO(bytes(image))) as img:
                return np.asarray(img.convert("RGB"), dtype=np.uint8)
        if isinstance(image, (tuple, dict)) or hasattr(image, "shape"):
            return coerce_raw_frame(image).rgb_array()
        if hasattr(image, "convert") and hasattr(image, "size"):
            return np.asarray(image.convert("RGB"), dtype=np.uint8)
    except Exception:
        return None
    return None


def image_to_png(image, compress_level: int = 0) -> bytes | None:
    """Return PNG bytes, encoding lazily from raw/ndarray when needed."""
    try:
        if isinstance(image, RawFrame):
            return image.to_png(compress_level=compress_level)
        if isinstance(image, (bytes, bytearray)):
            return bytes(image)
        if isinstance(image, (tuple, dict)) or hasattr(image, "shape"):
            return coerce_raw_frame(image).to_png(compress_level=compress_level)
        if hasattr(image, "save"):
            import io

            buf = io.BytesIO()
            if getattr(image, "mode", "") not in ("RGB", "L"):
                image = image.convert("RGB")
            image.save(buf, format="PNG", compress_level=int(compress_level))
            return buf.getvalue()
    except Exception:
        return None
    return None


def image_size(image) -> tuple[int, int]:
    """Width/height for any supported image form without decoding pixels."""
    try:
        if isinstance(image, RawFrame):
            return int(image.width), int(image.height)
        if isinstance(image, tuple) and len(image) in (3, 4):
            return int(image[1]), int(image[2])
        if isinstance(image, dict):
            return int(image.get("width", image.get("w", 0))), \
                int(image.get("height", image.get("h", 0)))
        shape = getattr(image, "shape", None)
        if shape is not None and len(shape) >= 2:
            return int(shape[1]), int(shape[0])
        if hasattr(image, "size") and not isinstance(image, (bytes, bytearray)):
            w, h = image.size
            return int(w), int(h)
        if isinstance(image, (bytes, bytearray)):
            import io

            from PIL import Image
            with Image.open(io.BytesIO(bytes(image))) as img:
                return int(img.width), int(img.height)
    except Exception:
        return 0, 0
    return 0, 0


def raw_frame_gray(image, side: int = 48):
    """MSSIM grayscale signature straight from a raw frame (no PNG)."""
    try:
        frame = image if isinstance(image, RawFrame) else coerce_raw_frame(image)
        return frame.gray_array(side)
    except Exception:
        return None


def raw_frame_signature(image, side: int = 32) -> bytes | None:
    try:
        frame = image if isinstance(image, RawFrame) else coerce_raw_frame(image)
        return frame.signature_bytes(side)
    except Exception:
        return None


def raw_frame_digest(image) -> str | None:
    try:
        frame = image if isinstance(image, RawFrame) else coerce_raw_frame(image)
        return frame.digest()
    except Exception:
        return None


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


def detect_textbox_candidates(image) -> list[dict]:
    """Diagnostic view of region candidates: scored boxes + source metadata.

    Accepts PNG bytes, a raw ``RawFrame``/tuple/ndarray, or a PIL image.
    Returns an empty list when Pillow/numpy are unavailable or no text-like
    region exists. Kept public for diagnostics/tests; ``detect_textbox`` is
    the stable production entry point.
    """
    try:
        import numpy as np
    except Exception:
        return []
    try:
        if isinstance(image, RawFrame):
            img = image.to_pil()
            a = np.asarray(img.convert("L"), dtype=np.float32)
        elif isinstance(image, (bytes, bytearray, memoryview)):
            import io

            from PIL import Image
            with Image.open(io.BytesIO(bytes(image))) as img:
                a = np.asarray(img.convert("L"), dtype=np.float32)
        else:
            img = image_to_pil(image)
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
