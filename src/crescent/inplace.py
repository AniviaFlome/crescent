"""Spatial block clustering, HUD noise filtering, and casing helpers for in-place overlay."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

# Font families mapped from detected game typography archetypes.
# Uses Crescent's bundled fonts (Inter, Space Grotesk, JetBrains Mono) plus
# system fontconfig fallbacks for serif and condensed styles.
ARCHETYPE_FONTS: dict[str, str] = {
    "sans": "Inter, Sans",
    "serif": "Serif",
    "condensed": "DejaVu Sans Condensed, Liberation Sans Narrow, Inter, Sans",
    "scifi": "Space Grotesk, Inter, Sans",
    "mono": "JetBrains Mono, Monospace",
}

_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uac00-\ud7af]")
_TIMER_RE = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*$")
_NUM_RATIO_RE = re.compile(
    r"^\s*[+\-$€£¥₺]?\s*\d[\d,.\s]*(?:[/\\x×-]\s*\d[\d,.\s]*)?\s*[%°]?\s*$"
)
_TELEMETRY_RE = re.compile(
    r"^\s*\d+(?:\.\d+)?\s*(?:fps|hz|ms|kb|mb|gb|kbps|mbps|px|deg)\s*$",
    re.IGNORECASE,
)
_PUNCT_ONLY_RE = re.compile(r"^[\W_]+$", re.UNICODE)
_SPEAKER_RE = re.compile(r"^([A-Z][\w'.-]{1,24}(?:\s+[A-Z][\w'.-]{1,24})?)\s*:\s+(.+)$")


@dataclass
class TextStyle:
    fg_color: str = "#ffffff"
    bg_color: str = "#11111b"
    bg_color_bottom: str = ""
    bg_mode: str = "solid"  # solid | gradient | inpaint
    bg_patch_b64: str = ""  # internal overlay IPC only; never sent over engine_stdio
    outline_color: str = ""
    outline_width: float = 0.0
    shadow_dx: float = 0.0
    shadow_dy: float = 0.0
    shadow_color: str = ""
    font_px: int = 18
    font_weight: int = 500
    font_archetype: str = "sans"  # sans | serif | condensed | scifi | mono
    is_uppercase: bool = False

    def to_dict(self, include_patch: bool = True) -> dict:
        d = {
            "fg_color": str(self.fg_color or "#ffffff"),
            "bg_color": str(self.bg_color or "#11111b"),
            "bg_color_bottom": str(self.bg_color_bottom or ""),
            "bg_mode": str(self.bg_mode or "solid"),
            "outline_color": str(self.outline_color or ""),
            "outline_width": float(self.outline_width or 0.0),
            "shadow_dx": float(self.shadow_dx or 0.0),
            "shadow_dy": float(self.shadow_dy or 0.0),
            "shadow_color": str(self.shadow_color or ""),
            "font_px": int(self.font_px or 18),
            "font_weight": int(self.font_weight or 500),
            "font_archetype": str(self.font_archetype or "sans"),
            "is_uppercase": bool(self.is_uppercase),
        }
        if include_patch and self.bg_patch_b64:
            d["bg_patch_b64"] = str(self.bg_patch_b64)
        return d

    @classmethod
    def from_dict(cls, data: dict | None) -> TextStyle:
        if not isinstance(data, dict):
            return cls()
        return cls(
            fg_color=str(data.get("fg_color", "#ffffff") or "#ffffff"),
            bg_color=str(data.get("bg_color", "#11111b") or "#11111b"),
            bg_color_bottom=str(data.get("bg_color_bottom", "") or ""),
            bg_mode=str(data.get("bg_mode", "solid") or "solid"),
            bg_patch_b64=str(data.get("bg_patch_b64", "") or ""),
            outline_color=str(data.get("outline_color", "") or ""),
            outline_width=float(data.get("outline_width", 0.0) or 0.0),
            shadow_dx=float(data.get("shadow_dx", 0.0) or 0.0),
            shadow_dy=float(data.get("shadow_dy", 0.0) or 0.0),
            shadow_color=str(data.get("shadow_color", "") or ""),
            font_px=int(data.get("font_px", 18) or 18),
            font_weight=int(data.get("font_weight", 500) or 500),
            font_archetype=str(data.get("font_archetype", "sans") or "sans"),
            is_uppercase=bool(data.get("is_uppercase", False)),
        )


@dataclass
class OverlayBlock:
    x: float
    y: float
    w: float
    h: float
    src: str
    dst: str = ""
    alignment: str = "left"  # left | center | right
    line_count: int = 1
    style: TextStyle = field(default_factory=TextStyle)

    def to_dict(self, include_patch: bool = True) -> dict:
        return {
            "x": float(self.x),
            "y": float(self.y),
            "w": float(self.w),
            "h": float(self.h),
            "src": str(self.src or ""),
            "dst": str(self.dst or ""),
            "alignment": str(self.alignment or "left"),
            "line_count": max(1, int(self.line_count or 1)),
            "style": self.style.to_dict(include_patch=include_patch),
        }

    @classmethod
    def from_dict(cls, data: dict) -> OverlayBlock:
        return cls(
            x=float(data.get("x", 0.0)),
            y=float(data.get("y", 0.0)),
            w=float(data.get("w", 0.0)),
            h=float(data.get("h", 0.0)),
            src=str(data.get("src", "") or ""),
            dst=str(data.get("dst", "") or ""),
            alignment=str(data.get("alignment", "left") or "left"),
            line_count=max(1, int(data.get("line_count", 1) or 1)),
            style=TextStyle.from_dict(data.get("style")),
        )


def is_translatable_block(text: str) -> bool:
    """True when a detected text block looks like real dialogue/UI text, not HUD noise."""
    s = (text or "").strip()
    if not s:
        return False
    if _PUNCT_ONLY_RE.match(s):
        return False
    if _TIMER_RE.match(s) or _NUM_RATIO_RE.match(s) or _TELEMETRY_RE.match(s):
        return False
    # Single isolated ASCII letter (e.g. button prompt "E" or "X") is not prose,
    # whereas a single CJK/kana/hangul glyph can be a meaningful word.
    return not (len(s) == 1 and ord(s) < 128)


def _turkish_upper(text: str) -> str:
    return text.replace("i", "İ").replace("ı", "I").upper()


def preserve_casing(src: str, dst: str, dst_lang: str = "") -> str:
    """Preserve ALL-CAPS headers and clean speaker prefixes in translated blocks."""
    s = (src or "").strip()
    d = (dst or "").strip()
    if not s or not d:
        return dst
    alpha_count = sum(1 for c in s if c.isalpha())
    cased = [c for c in s if c.isalpha() and c.lower() != c.upper()]
    if len(cased) >= 2 and len(cased) == alpha_count and all(c == c.upper() for c in cased):
        if (dst_lang or "").strip().lower().startswith("turk"):
            return _turkish_upper(d)
        return d.upper()
    m = _SPEAKER_RE.match(s)
    if m and ":" not in d:
        speaker = m.group(1)
        if not d.lower().startswith(speaker.lower()):
            return f"{speaker}: {d}"
    return d


def _rgb_dist(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    return math.sqrt(
        (c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2
    )


def _join_lines(lines: list[str]) -> str:
    if not lines:
        return ""
    if len(lines) == 1:
        return lines[0].strip()
    out = lines[0].strip()
    for nxt in lines[1:]:
        nxt_s = nxt.strip()
        if not nxt_s:
            continue
        if out and _CJK_RE.search(out[-1]) and _CJK_RE.search(nxt_s[0]):
            out += nxt_s
        else:
            out += " " + nxt_s
    return out


def _infer_alignment(group_boxes: list[tuple[float, float, float, float]]) -> str:
    if len(group_boxes) < 2:
        return "left"
    lefts = [b[0] for b in group_boxes]
    rights = [b[0] + b[2] for b in group_boxes]
    centers = [b[0] + b[2] * 0.5 for b in group_boxes]
    left_spread = max(lefts) - min(lefts)
    right_spread = max(rights) - min(rights)
    center_spread = max(centers) - min(centers)
    ref_h = max(8.0, sum(b[3] for b in group_boxes) / len(group_boxes))
    tol = ref_h * 0.6
    if center_spread <= tol and center_spread < left_spread * 0.7 and left_spread > tol * 0.5:
        return "center"
    if right_spread <= tol and right_spread < left_spread * 0.7 and left_spread > tol * 0.5:
        return "right"
    return "left"


def cluster_ocr_boxes(
    lines: list[str],
    boxes: list[tuple],
    *,
    line_colors: list[tuple[int, int, int]] | None = None,
) -> list[OverlayBlock]:
    """Group spatially adjacent OCR lines into coherent paragraph/UI blocks."""
    items: list[tuple[str, tuple[float, float, float, float], tuple[int, int, int] | None]] = []
    for idx, (line, box) in enumerate(zip(lines, boxes)):
        text = str(line or "").strip()
        if not text:
            continue
        try:
            if isinstance(box, dict):
                x, y, w, h = (float(box[k]) for k in ("x", "y", "w", "h"))
            else:
                x, y, w, h = (float(v) for v in box[:4])
        except (TypeError, ValueError, KeyError):
            continue
        if w <= 1.0 or h <= 1.0:
            continue
        col = line_colors[idx] if (line_colors and idx < len(line_colors)) else None
        items.append((text, (x, y, w, h), col))

    if not items:
        return []

    items.sort(key=lambda it: (it[1][1], it[1][0]))

    groups: list[list[tuple[str, tuple[float, float, float, float], tuple[int, int, int] | None]]] = []
    for item in items:
        text, (x, y, w, h), col = item
        placed = False
        for grp in reversed(groups):
            _pt, (_px, py, _pw, ph), pcol = grp[-1]
            ref_h = max(8.0, (ph + h) * 0.5)
            v_gap = y - (py + ph)
            if v_gap < -0.35 * ref_h or v_gap > 0.65 * ref_h:
                continue
            h_ratio = h / max(1.0, ph)
            if h_ratio < 0.65 or h_ratio > 1.55:
                continue
            # Horizontal compatibility: overlapping x-spans, aligned left, or aligned center
            gx0 = min(g[1][0] for g in grp)
            gx1 = max(g[1][0] + g[1][2] for g in grp)
            gcx = (gx0 + gx1) * 0.5
            cx = x + w * 0.5
            overlap = min(gx1, x + w) - max(gx0, x)
            horiz_ok = (
                overlap > -0.25 * ref_h
                or abs(x - gx0) <= 0.8 * ref_h
                or abs(cx - gcx) <= 0.8 * ref_h
            )
            if not horiz_ok:
                continue
            if col is not None and pcol is not None and _rgb_dist(col, pcol) > 95.0:
                continue
            grp.append(item)
            placed = True
            break
        if not placed:
            groups.append([item])

    blocks: list[OverlayBlock] = []
    for grp in groups:
        g_boxes = [g[1] for g in grp]
        min_x = min(b[0] for b in g_boxes)
        min_y = min(b[1] for b in g_boxes)
        max_x = max(b[0] + b[2] for b in g_boxes)
        max_y = max(b[1] + b[3] for b in g_boxes)
        joined = _join_lines([g[0] for g in grp])
        align = _infer_alignment(g_boxes)
        avg_lh = sum(b[3] for b in g_boxes) / len(g_boxes)
        style = TextStyle(font_px=max(10, min(72, round(avg_lh * 0.85))))
        blocks.append(
            OverlayBlock(
                x=min_x,
                y=min_y,
                w=max_x - min_x,
                h=max_y - min_y,
                src=joined,
                alignment=align,
                line_count=len(grp),
                style=style,
            )
        )
    return blocks
