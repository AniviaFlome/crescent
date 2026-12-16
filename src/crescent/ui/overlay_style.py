"""Pure overlay style/CSS helpers (no GTK imports at module import time)."""
from __future__ import annotations


def _safe_color(value: str, fallback: str) -> str:
    value = str(value or "").strip()
    if len(value) == 7 and value.startswith("#"):
        try:
            int(value[1:], 16)
            return value
        except ValueError:
            pass
    return fallback


def _hex_rgb(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    color = _safe_color(value, f"#{fallback[0]:02x}{fallback[1]:02x}{fallback[2]:02x}")
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _css_string(value: str) -> str:
    # CSS hex escapes need a terminator so following hex digits stay literal.
    return '"' + "".join(
        f"\\{ord(c):x} " if c in '\\"\'' or ord(c) < 32 or ord(c) == 127 else c
        for c in value
    ) + '"'


def apply_line_height(labels, value: float) -> None:
    """GTK3 CSS has no line-height; Pango attributes survive label re-layout."""
    from gi.repository import Pango
    factor = max(1.0, min(2.0, float(value)))
    for label in labels:
        attrs = Pango.AttrList()
        if hasattr(Pango, "attr_line_height_new"):
            attrs.insert(Pango.attr_line_height_new(factor))
            label.set_attributes(attrs)
        else:
            # Pango < 1.50: layout spacing is additional inter-line space.
            label.set_attributes(attrs)
            layout = label.get_layout()
            metrics = layout.get_context().get_metrics(label.get_style_context().get_font(0), None)
            layout.set_spacing(round((factor - 1) * (metrics.get_ascent() + metrics.get_descent())))


def _gtk_css(state: dict) -> bytes:
    plate = max(0.0, min(1.0, float(state["plate_opacity"])))
    text_a = max(0.0, min(1.0, float(state["text_opacity"])))
    try:
        src_a = max(0.0, min(1.0, float(state.get("src_opacity", 0.85))))
    except Exception:
        src_a = 0.85
    size = int(state["font_pt"])
    src_size = max(9, size - 4)
    tr, tg, tb = _hex_rgb(state.get("text_color", ""), (205, 214, 244))
    pr, pg, pb = _hex_rgb(state.get("plate_color", ""), (17, 17, 27))
    sr, sg, sb = _hex_rgb(state.get("src_color", "") or state.get("text_color", ""),
                          (166, 173, 200))
    er, eg, eb = _hex_rgb(state.get("edge_color", "") or state.get("text_color", ""),
                          (205, 214, 244))
    radius = max(0, min(24, int(state.get("radius", 10))))
    try:
        pad_x = max(0, min(48, int(state.get("pad_x", 14))))
    except Exception:
        pad_x = 14
    try:
        pad_y = max(0, min(48, int(state.get("pad_y", 10))))
    except Exception:
        pad_y = 10

    edge = (f"border-width: 1px; border-style: solid; "
            f"border-color: rgba({er}, {eg}, {eb}, 0.35);"
            if state.get("show_edges", False) else "border-width: 0;")
    family = str(state.get("font_family", "") or "").strip()
    family_css = f"font-family: {_css_string(family)}; " if family else ""
    weight = str(state.get("font_weight", "medium") or "medium").lower()
    weight_css = {"regular": "400", "medium": "500", "bold": "700"}.get(weight, "500")
    return f"""
        window {{ background: transparent; }}
        label {{
            color: rgba({tr}, {tg}, {tb}, {text_a:.2f});
            background-color: rgba({pr}, {pg}, {pb}, {plate:.2f});
            border-radius: {radius}px;
            {edge}
            padding: {pad_y}px {pad_x}px;
            font-size: {size}pt;
            {family_css}font-weight: {weight_css};
            text-shadow: 0 1px 2px rgba(0, 0, 0, 0.72);
        }}
        label#src {{
            color: rgba({sr}, {sg}, {sb}, {src_a:.2f});
            font-size: {src_size}pt;
            padding: {max(4, pad_y - 4)}px {pad_x}px;
        }}
    """.encode()
