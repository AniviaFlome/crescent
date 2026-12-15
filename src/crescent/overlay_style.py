"""Pixel-level visual style extraction for native in-place overlay rendering.

Analyzes the original RGB capture around each OCR text block to match:
- Background color / vertical gradient, or OpenCV Telea inpaint patch on textured scenes
- Foreground text color (works for light-on-dark, dark-on-light, and colored text)
- Text outline and drop-shadow
- Ink cap-height (font_px), stroke-width (font_weight), and 5-archetype font class
"""
from __future__ import annotations

import base64
import io
import math

from .inplace import OverlayBlock, TextStyle


def _rgb_to_hex(rgb) -> str:
    r, g, b = (max(0, min(255, round(float(v)))) for v in rgb[:3])
    return f"#{r:02x}{g:02x}{b:02x}"


def _luminance(rgb) -> float:
    return 0.2126 * float(rgb[0]) + 0.7152 * float(rgb[1]) + 0.0722 * float(rgb[2])


def _decode_rgb(image):
    try:
        import numpy as np
        from PIL import Image

        if isinstance(image, (bytes, bytearray)):
            with Image.open(io.BytesIO(bytes(image))) as img:
                return np.asarray(img.convert("RGB"), dtype=np.uint8)
        from .capture.region import image_to_rgb_array
        return image_to_rgb_array(image)
    except Exception:
        return None


def _sample_border_ring(rgb, x0: int, y0: int, x1: int, y1: int, pad: int = 5):
    import numpy as np

    h, w = rgb.shape[:2]
    ox0 = max(0, x0 - pad)
    oy0 = max(0, y0 - pad)
    ox1 = min(w, x1 + pad)
    oy1 = min(h, y1 + pad)
    ring_pixels = []
    top_pixels = []
    bot_pixels = []
    if oy0 < y0:
        strip = rgb[oy0:y0, ox0:ox1].reshape(-1, 3)
        ring_pixels.append(strip)
        top_pixels.append(strip)
    if y1 < oy1:
        strip = rgb[y1:oy1, ox0:ox1].reshape(-1, 3)
        ring_pixels.append(strip)
        bot_pixels.append(strip)
    if ox0 < x0:
        strip = rgb[y0:y1, ox0:x0].reshape(-1, 3)
        ring_pixels.append(strip)
    if x1 < ox1:
        strip = rgb[y0:y1, x1:ox1].reshape(-1, 3)
        ring_pixels.append(strip)
    if not ring_pixels:
        # Box touches all 4 image edges; sample outer 2px inside the box.
        crop = rgb[y0:y1, x0:x1]
        if crop.size == 0:
            z = np.array([17.0, 17.0, 27.0])
            return z, z, z, 0.0
        border = np.concatenate(
            [crop[:2, :].reshape(-1, 3), crop[-2:, :].reshape(-1, 3)], axis=0
        )
        med = np.median(border, axis=0)
        return med, med, med, float(border.std())
    all_px = np.concatenate(ring_pixels, axis=0)
    med = np.median(all_px, axis=0)
    top_med = np.median(np.concatenate(top_pixels, axis=0), axis=0) if top_pixels else med
    bot_med = np.median(np.concatenate(bot_pixels, axis=0), axis=0) if bot_pixels else med
    std = float(all_px.astype(np.float32).std(axis=0).mean())
    return med, top_med, bot_med, std


def extract_line_fg_colors(png_bytes: bytes, boxes: list[tuple]) -> list[tuple[int, int, int]]:
    """Fast per-line foreground RGB hint for color-aware block clustering."""
    rgb = _decode_rgb(png_bytes)
    if rgb is None or not boxes:
        return []
    import numpy as np

    h, w = rgb.shape[:2]
    colors: list[tuple[int, int, int]] = []
    for box in boxes:
        try:
            if isinstance(box, dict):
                bx, by, bw, bh = (float(box[k]) for k in ("x", "y", "w", "h"))
            else:
                bx, by, bw, bh = (float(v) for v in box[:4])
            x0 = max(0, math.floor(bx))
            y0 = max(0, math.floor(by))
            x1 = min(w, max(x0 + 1, math.ceil(bx + bw)))
            y1 = min(h, max(y0 + 1, math.ceil(by + bh)))
            bg_med, _, _, _ = _sample_border_ring(rgb, x0, y0, x1, y1, pad=4)
            crop = rgb[y0:y1, x0:x1].astype(np.float32)
            dist = np.linalg.norm(crop - bg_med[None, None, :], axis=2)
            thr = max(25.0, float(np.percentile(dist, 75)))
            fg = crop[dist >= thr]
            if fg.size == 0:
                colors.append((255, 255, 255))
            else:
                med = np.median(fg, axis=0)
                colors.append((int(med[0]), int(med[1]), int(med[2])))
        except Exception:
            colors.append((255, 255, 255))
    return colors


def _classify_archetype(fg_mask, line_h: float) -> str:
    """Lightweight geometric font archetype classifier (<2 ms)."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return "sans"
    try:
        n_labels, _labels, stats, centroids = cv2.connectedComponentsWithStats(
            fg_mask, connectivity=8
        )
        if n_labels <= 2:
            return "sans"
        glyphs = []
        min_gh = max(4.0, line_h * 0.35)
        for i in range(1, n_labels):
            gx, gy, gw, gh, area = stats[i]
            if gh >= min_gh and gw >= 2 and area >= 6 and gw < line_h * 2.5:
                glyphs.append((gx, gy, gw, gh, float(centroids[i][0])))
        if len(glyphs) < 3:
            return "sans"

        ratios = sorted(g[2] / max(1.0, float(g[3])) for g in glyphs)
        med_ratio = ratios[len(ratios) // 2]

        # Monospace: uniform horizontal center-to-center pitch across >= 5 glyphs
        if len(glyphs) >= 5:
            glyphs_x = sorted(glyphs, key=lambda g: g[4])
            diffs = [
                glyphs_x[i + 1][4] - glyphs_x[i][4]
                for i in range(len(glyphs_x) - 1)
                if 2.0 < (glyphs_x[i + 1][4] - glyphs_x[i][4]) < line_h * 1.4
            ]
            if len(diffs) >= 4:
                arr_d = np.asarray(diffs, dtype=np.float32)
                mean_d = float(arr_d.mean())
                if mean_d > 0 and float(arr_d.std()) / mean_d < 0.14:
                    return "mono"

        if med_ratio < 0.46:
            return "condensed"

        # Serif heuristic: top/bottom 18% horizontal ink wider than middle 40%
        serif_votes = 0
        checked = 0
        for gx, gy, gw, gh, _cx in glyphs[:24]:
            if gh < 10 or gw < 4:
                continue
            sub = fg_mask[gy : gy + gh, gx : gx + gw] > 0
            band = max(1, int(gh * 0.18))
            mid0 = int(gh * 0.3)
            mid1 = max(mid0 + 1, int(gh * 0.7))
            top_w = float(sub[:band, :].any(axis=0).sum())
            bot_w = float(sub[-band:, :].any(axis=0).sum())
            mid_w = float(sub[mid0:mid1, :].mean(axis=0).sum())
            checked += 1
            if mid_w > 0 and ((top_w + bot_w) * 0.5) / mid_w > 1.38:
                serif_votes += 1
        if checked >= 4 and serif_votes / checked >= 0.45:
            return "serif"

        if med_ratio > 0.74:
            return "scifi"
        return "sans"
    except Exception:
        return "sans"


def _make_inpaint_patch(rgb, fg_mask, x0: int, y0: int, x1: int, y1: int) -> str:
    """Erase text inside the block crop using OpenCV Telea inpainting and return base64 PNG."""
    try:
        import cv2
        import numpy as np
        from PIL import Image
    except Exception:
        return ""
    try:
        h, w = rgb.shape[:2]
        pad = 6
        px0 = max(0, x0 - pad)
        py0 = max(0, y0 - pad)
        px1 = min(w, x1 + pad)
        py1 = min(h, y1 + pad)
        crop = rgb[py0:py1, px0:px1]
        ch, cw = crop.shape[:2]
        if ch < 4 or cw < 4:
            return ""
        full_mask = np.zeros((ch, cw), dtype=np.uint8)
        full_mask[y0 - py0 : y1 - py0, x0 - px0 : x1 - px0] = fg_mask
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        dilated = cv2.dilate(full_mask, kernel, iterations=1)

        # Downscale wide crops 2x for fast CPU inpainting (<8 ms)
        scale = 1.0
        if max(cw, ch) > 400:
            scale = 0.5
            sw = max(4, int(cw * scale))
            sh = max(4, int(ch * scale))
            work_bgr = cv2.cvtColor(
                cv2.resize(crop, (sw, sh), interpolation=cv2.INTER_AREA),
                cv2.COLOR_RGB2BGR,
            )
            work_mask = cv2.resize(dilated, (sw, sh), interpolation=cv2.INTER_NEAREST)
        else:
            work_bgr = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
            work_mask = dilated

        inpainted_bgr = cv2.inpaint(work_bgr, work_mask, 3, cv2.INPAINT_TELEA)
        inpainted_rgb = cv2.cvtColor(inpainted_bgr, cv2.COLOR_BGR2RGB)
        if scale < 1.0:
            inpainted_rgb = cv2.resize(
                inpainted_rgb, (cw, ch), interpolation=cv2.INTER_LINEAR
            )

        buf = io.BytesIO()
        Image.fromarray(inpainted_rgb).save(buf, format="PNG", optimize=False)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def extract_block_styles(
    png_bytes: bytes,
    blocks: list[OverlayBlock],
    *,
    bg_mode: str = "auto",
    match_font: bool = True,
) -> list[OverlayBlock]:
    """Populate `block.style` for every OverlayBlock from the original RGB capture."""
    if not blocks:
        return blocks
    rgb = _decode_rgb(png_bytes)
    if rgb is None:
        return blocks

    import numpy as np

    try:
        import cv2
    except Exception:
        cv2 = None

    h, w = rgb.shape[:2]
    eff_bg_pref = (bg_mode or "auto").strip().lower()

    for block in blocks:
        x0 = max(0, math.floor(block.x))
        y0 = max(0, math.floor(block.y))
        x1 = min(w, max(x0 + 1, math.ceil(block.x + block.w)))
        y1 = min(h, max(y0 + 1, math.ceil(block.y + block.h)))
        crop = rgb[y0:y1, x0:x1]
        if crop.size == 0:
            continue

        # 1. Background sampling
        bg_med, bg_top, bg_bot, bg_std = _sample_border_ring(rgb, x0, y0, x1, y1, pad=5)
        grad_dist = float(np.linalg.norm(bg_top - bg_bot))
        if grad_dist >= 18.0 and bg_std < 18.0:
            bg_mode_out = "gradient"
            bg_color_hex = _rgb_to_hex(bg_top)
            bg_bottom_hex = _rgb_to_hex(bg_bot)
        else:
            bg_mode_out = "solid"
            bg_color_hex = _rgb_to_hex(bg_med)
            bg_bottom_hex = ""

        # 2. Foreground color & binary mask
        crop_f = crop.astype(np.float32)
        dist = np.linalg.norm(crop_f - bg_med[None, None, :], axis=2)
        p75 = float(np.percentile(dist, 75))
        p98 = float(np.percentile(dist, 98))
        thr = max(28.0, p75)
        fg_sel = (dist >= thr) & (dist <= max(thr + 1.0, p98))
        if int(fg_sel.sum()) < 4:
            fg_sel = dist >= max(18.0, float(np.percentile(dist, 65)))
        if int(fg_sel.sum()) >= 4:
            fg_med = np.median(crop_f[fg_sel], axis=0)
        else:
            fg_med = np.array([255.0, 255.0, 255.0])
        fg_hex = _rgb_to_hex(fg_med)
        fg_mask = (dist >= thr).astype(np.uint8) * 255

        # 3. Outline & drop-shadow detection
        outline_color = ""
        outline_width = 0.0
        shadow_dx = 0.0
        shadow_dy = 0.0
        shadow_color = ""
        fg_lum = _luminance(fg_med)
        bg_lum = _luminance(bg_med)
        if cv2 is not None and int(fg_mask.sum()) > 0:
            k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
            ring = cv2.subtract(cv2.dilate(fg_mask, k3, iterations=1), fg_mask)
            ring_px = crop_f[ring > 0]
            if ring_px.shape[0] >= 8:
                ring_lum = float(
                    np.median(
                        0.2126 * ring_px[:, 0]
                        + 0.7152 * ring_px[:, 1]
                        + 0.0722 * ring_px[:, 2]
                    )
                )
                # Dark outline around bright text (classic game subtitle)
                if fg_lum > 140.0 and ring_lum < min(fg_lum - 70.0, bg_lum - 25.0) or fg_lum < 90.0 and ring_lum > max(fg_lum + 70.0, bg_lum + 25.0):
                    outline_color = _rgb_to_hex(np.median(ring_px, axis=0))
                    outline_width = 1.5
                elif fg_lum > 140.0 and crop.shape[0] > 4 and crop.shape[1] > 4:
                    # Check directional drop shadow (bottom-right darker than top-left)
                    br = np.roll(np.roll(fg_mask, 2, axis=0), 2, axis=1)
                    tl = np.roll(np.roll(fg_mask, -2, axis=0), -2, axis=1)
                    br_only = (br > 0) & (fg_mask == 0)
                    tl_only = (tl > 0) & (fg_mask == 0)
                    if int(br_only.sum()) >= 6 and int(tl_only.sum()) >= 6:
                        br_lum = float(crop_f[br_only].mean())
                        tl_lum = float(crop_f[tl_only].mean())
                        if br_lum < tl_lum - 28.0 and br_lum < bg_lum - 18.0:
                            shadow_dx = 1.5
                            shadow_dy = 1.5
                            shadow_color = "#000000"

        # 4. Font size & weight
        line_h = float(block.h) / max(1, int(block.line_count or 1))
        rows_with_ink = np.where(fg_mask.any(axis=1))[0]
        if rows_with_ink.size >= 2 and block.line_count == 1:
            cap_h = float(rows_with_ink[-1] - rows_with_ink[0] + 1)
        else:
            cap_h = line_h * 0.78
        font_px = max(10, min(72, round(cap_h * 1.15)))

        font_weight = 500
        if cv2 is not None and int(fg_mask.sum()) > 0:
            try:
                dt = cv2.distanceTransform(fg_mask, cv2.DIST_L2, 3)
                nz = dt[dt > 0]
                if nz.size >= 4:
                    radius = float(np.percentile(nz, 90))
                    ratio = (2.0 * radius) / max(8.0, cap_h)
                    if ratio < 0.08:
                        font_weight = 400
                    elif ratio < 0.12:
                        font_weight = 500
                    elif ratio < 0.16:
                        font_weight = 600
                    else:
                        font_weight = 700
            except Exception:
                pass

        # 5. Font archetype
        archetype = _classify_archetype(fg_mask, line_h) if match_font else "sans"

        # 6. Optional inpaint patch for textured backgrounds
        bg_patch_b64 = ""
        if eff_bg_pref == "inpaint" or (eff_bg_pref == "auto" and bg_std >= 14.0):
            bg_patch_b64 = _make_inpaint_patch(rgb, fg_mask, x0, y0, x1, y1)
            if bg_patch_b64:
                bg_mode_out = "inpaint"

        cased = [c for c in block.src if c.isalpha() and c.lower() != c.upper()]
        is_upper = len(cased) >= 2 and all(c == c.upper() for c in cased)

        block.style = TextStyle(
            fg_color=fg_hex,
            bg_color=bg_color_hex,
            bg_color_bottom=bg_bottom_hex,
            bg_mode=bg_mode_out,
            bg_patch_b64=bg_patch_b64,
            outline_color=outline_color,
            outline_width=outline_width,
            shadow_dx=shadow_dx,
            shadow_dy=shadow_dy,
            shadow_color=shadow_color,
            font_px=font_px,
            font_weight=font_weight,
            font_archetype=archetype,
            is_uppercase=is_upper,
        )

    return blocks
