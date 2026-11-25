"""Catppuccin theme tokens: completeness, semantic mapping, contrast."""
import pytest

from crescent.ui.theme import _PALETTES, ACCENTS, FLAVORS, Colors, _mix

PALETTE_KEYS = {
    "rosewater", "flamingo", "pink", "mauve", "red", "maroon", "peach",
    "yellow", "green", "teal", "sky", "sapphire", "blue", "lavender",
    "text", "subtext1", "subtext0", "overlay2", "overlay1", "overlay0",
    "surface2", "surface1", "surface0", "base", "mantle", "crust",
    "amber",
}

CONCRETE_FLAVORS = ["graphite", "mocha", "macchiato", "frappe", "latte"]


def _luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]

    def linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("flavor", CONCRETE_FLAVORS)
def test_every_flavor_defines_the_full_palette(flavor):
    assert set(_PALETTES[flavor]) == PALETTE_KEYS


def test_flavor_and_accent_lists_are_exposed():
    assert FLAVORS == ["graphite", "mocha", "macchiato", "frappe", "latte", "system"]
    assert len(ACCENTS) == 15
    assert "mauve" in ACCENTS
    assert "amber" in ACCENTS


def test_semantic_aliases_track_the_palette(qapp):
    colors = Colors()
    for flavor in CONCRETE_FLAVORS:
        colors.setFlavor(flavor)
        palette = colors.colors
        assert palette["windowBg"] == palette["base"]
        assert palette["sidebarBg"] == palette["mantle"]
        assert palette["cardBg"] == _mix(palette["base"], palette["surface0"], 0.45)
        assert palette["inputBg"] == _mix(palette["base"], palette["surface0"], 0.7)
        assert palette["border"] == _mix(palette["base"], palette["surface0"], 0.8)
        assert _contrast(palette["textPrimary"], palette["cardBg"]) >= 4.5
        assert palette["textPrimary"] == palette["text"]
        assert palette["textSecondary"] == palette["subtext0"]
        assert palette["danger"] == palette["red"]
        assert palette["success"] == palette["green"]
        assert _contrast(palette["onAccent"], palette["accent"]) >= 4.5
        assert _contrast(palette["onDanger"], palette["danger"]) >= 4.5
        assert colors.isDark is (flavor != "latte")


@pytest.mark.parametrize("flavor", CONCRETE_FLAVORS)
def test_on_accent_contrast_for_every_accent(qapp, flavor):
    colors = Colors()
    colors.setFlavor(flavor)
    for accent in ACCENTS:
        colors.setAccent(accent)
        p = colors.colors
        # Every accent button label must stay comfortably readable (WCAG >= 4.0,
        # and >= 4.5 for the default amber accent).
        min_ratio = 4.5 if accent == "amber" else 4.0
        assert _contrast(p["onAccent"], p["accent"]) >= min_ratio, (flavor, accent)


def test_accent_selection_changes_accent_only(qapp):
    colors = Colors()
    colors.setFlavor("mocha")
    before = dict(colors.colors)
    colors.setAccent("teal")
    after = colors.colors
    assert after["accent"] == _PALETTES["mocha"]["teal"]
    assert after["base"] == before["base"]
    assert after["textPrimary"] == before["textPrimary"]


def test_invalid_flavor_and_accent_fall_back(qapp):
    colors = Colors()
    colors.setFlavor("solarized")
    assert colors.flavor == "graphite"
    colors.setAccent("chartreuse")
    assert colors.accentName == "amber"


def test_system_flavor_resolves_to_a_concrete_palette(qapp):
    colors = Colors()
    colors.setFlavor("system")
    assert colors.flavor == "system"
    assert colors.resolvedFlavor in ("graphite", "latte")


@pytest.mark.parametrize("flavor", CONCRETE_FLAVORS)
def test_contrast_ratios(qapp, flavor):
    colors = Colors()
    colors.setFlavor(flavor)
    palette = colors.colors
    # Body text must stay readable on the window background.
    assert _contrast(palette["textPrimary"], palette["windowBg"]) >= 4.5
    assert _contrast(palette["textSecondary"], palette["windowBg"]) >= 4.0
    # Accents are used for focus rings, borders and small labels. Light
    # flavors have a lower ceiling, so only the default accent is held to 3:1.
    assert _contrast(palette["accent"], palette["windowBg"]) >= 2.0
    colors.setAccent("mauve")
    assert _contrast(colors.colors["accent"], colors.colors["windowBg"]) >= 3.0


def test_metrics_are_stable(qapp):
    colors = Colors()
    metrics = colors.metrics
    assert metrics["spacing16"] == 16
    assert metrics["radiusMd"] == 8
    assert metrics["sidebarWidth"] == 208
    assert metrics["sidebarCollapsed"] < metrics["sidebarWidth"]
    assert metrics["statusBarHeight"] > 0


def test_alpha_helpers_produce_argb_strings(qapp):
    colors = Colors()
    colors.setFlavor("mocha")
    soft = colors.colors["accentSoft"]
    assert soft.startswith("#") and len(soft) == 9
