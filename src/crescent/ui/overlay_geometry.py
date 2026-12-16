"""Pure overlay geometry, region-normalization, and text-format helpers."""
from __future__ import annotations


def _normalize_regions(regions: list[dict]) -> list[dict]:
    result = []
    for region in regions:
        try:
            rect = {k: int(region[k]) for k in ("x", "y", "w", "h")}
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if rect["w"] > 0 and rect["h"] > 0:
            result.append(rect)
    return result


def _capture_edge_rects(regions: list[dict], width: int, bounds=None):
    """Thin strips, clipped per output without inventing borders at seams."""
    for r in _normalize_regions(regions):
        x, y, w, h = (r[k] for k in ("x", "y", "w", "h"))
        t = min(width, w, h)
        strips = ((x, y, w, t), (x, y + h - t, w, t),
                  (x, y, t, h), (x + w - t, y, t, h))
        for sx, sy, sw, sh in strips:
            if bounds is not None:
                bx, by, bw, bh = bounds
                right, bottom = min(sx + sw, bx + bw), min(sy + sh, by + bh)
                sx, sy = max(sx, bx), max(sy, by)
                sw, sh = right - sx, bottom - sy
            if sw > 0 and sh > 0:
                yield sx, sy, sw, sh


def format_provider_tag(provider: str) -> str:
    """Compact display tag for an overlay provider prefix.

    Strips redundant ollama backend prefixes like 'ollama-translategemma:' when
    followed by a model name so the badge reads 'translategemma:4b' instead of
    'ollama-translategemma:translategemma:4b'.
    """
    p = str(provider or "").strip()
    for prefix in ("ollama-translategemma:", "ollama-generic:", "ollama-milmmt:"):
        if p.lower().startswith(prefix) and len(p) > len(prefix):
            return p[len(prefix):]
    return p


def format_overlay_dst(dst: str, provider: str = "", show_provider: bool = False) -> str:
    """Format translated overlay line, adding [provider] only when enabled."""
    if provider and show_provider:
        tag = format_provider_tag(provider)
        return f"[{tag}] {dst}" if tag else dst
    return dst


def compute_layer_geometry(state: dict, mon_x: int, mon_y: int,
                           mon_w: int, mon_h: int) -> dict:
    """Compute layer-shell anchors, margins, wrap width, and horizontal box margin."""
    anchor = str(state.get("anchor", "above") or "above")
    region = state.get("region") or {}
    rx = int(region.get("x", 0))
    ry = int(region.get("y", 0))
    rh = int(region.get("h", 0))
    ox = int(state.get("offset_x", 0))
    oy = int(state.get("offset_y", 0))
    pct = max(10, min(100, int(state.get("max_width_pct", 60))))
    target_w = max(320, int(mon_w * pct / 100))
    side = max(0, (mon_w - target_w) // 2)
    rel_y = ry - mon_y
    max_v = max(12, mon_h - 40)
    max_x = max(0, mon_w - 80)
    if anchor == "above":
        return {
            "anchors": {"left": True, "right": True, "bottom": True},
            "margins": {"left": side, "right": side,
                        "bottom": max(12, min(max_v, mon_h - rel_y + 12 + oy))},
            "box_margin_h": 40,
            "wrap_width": max(200, target_w - 80),
        }
    if anchor == "below":
        return {
            "anchors": {"left": True, "right": True, "top": True},
            "margins": {"left": side, "right": side,
                        "top": max(12, min(max_v, rel_y + rh + 12 + oy))},
            "box_margin_h": 40,
            "wrap_width": max(200, target_w - 80),
        }
    if anchor == "top":
        return {
            "anchors": {"left": True, "right": True, "top": True},
            "margins": {"left": side, "right": side,
                        "top": max(12, min(max_v, 24 + oy))},
            "box_margin_h": 40,
            "wrap_width": max(200, target_w - 80),
        }
    if anchor == "bottom":
        return {
            "anchors": {"left": True, "right": True, "bottom": True},
            "margins": {"left": side, "right": side,
                        "bottom": max(12, min(max_v, 24 + oy))},
            "box_margin_h": 40,
            "wrap_width": max(200, target_w - 80),
        }
    return {
        "anchors": {"left": True, "top": True},
        "margins": {"left": max(0, min(max_x, rx - mon_x + ox)),
                    "top": max(0, min(max_v, rel_y + oy))},
        "box_margin_h": 0,
        "wrap_width": max(200, target_w),
    }
