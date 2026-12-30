"""Catppuccin theme tokens for the QML UI.

Four official flavors plus a ``system``
mode that follows the desktop color scheme. Colors are exposed as a single
``colors`` map so QML can bind ``Colors.colors.base`` and re-evaluate when the
theme changes.
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

# Official Catppuccin palettes. Keys are shared across all flavors.
_PALETTES: dict[str, dict[str, str]] = {
    "mocha": {
        "rosewater": "#f5e0dc", "flamingo": "#f2cdcd", "pink": "#f5c2e7",
        "mauve": "#cba6f7", "red": "#f38ba8", "maroon": "#eba0ac",
        "peach": "#fab387", "yellow": "#f9e2af", "green": "#a6e3a1",
        "teal": "#94e2d5", "sky": "#89dceb", "sapphire": "#74c7ec",
        "blue": "#89b4fa", "lavender": "#b4befe", "text": "#cdd6f4",
        "subtext1": "#bac2de", "subtext0": "#a6adc8", "overlay2": "#9399b2",
        "overlay1": "#7f849c", "overlay0": "#6c7086", "surface2": "#585b70",
        "surface1": "#45475a", "surface0": "#313244", "base": "#1e1e2e",
        "mantle": "#181825", "crust": "#11111b", "amber": "#f9e2af",
    },
    "macchiato": {
        "rosewater": "#f4dbd6", "flamingo": "#f0c6c6", "pink": "#f5bde6",
        "mauve": "#c6a0f6", "red": "#ed8796", "maroon": "#ee99a0",
        "peach": "#f5a97f", "yellow": "#eed49f", "green": "#a6da95",
        "teal": "#8bd5ca", "sky": "#91d7e3", "sapphire": "#7dc4e4",
        "blue": "#8aadf4", "lavender": "#b7bdf8", "text": "#cad3f5",
        "subtext1": "#b8c0e0", "subtext0": "#a5adcb", "overlay2": "#939ab7",
        "overlay1": "#8087a2", "overlay0": "#6e738d", "surface2": "#5b6078",
        "surface1": "#494d64", "surface0": "#363a4f", "base": "#24273a",
        "mantle": "#1e2030", "crust": "#181926", "amber": "#eed49f",
    },
    "frappe": {
        "rosewater": "#f2d5cf", "flamingo": "#eebebe", "pink": "#f4b8e4",
        "mauve": "#ca9ee6", "red": "#e78284", "maroon": "#ea999c",
        "peach": "#ef9f76", "yellow": "#e5c890", "green": "#a6d189",
        "teal": "#81c8be", "sky": "#99d1db", "sapphire": "#85c1dc",
        "blue": "#8caaee", "lavender": "#babbf1", "text": "#c6d0f5",
        "subtext1": "#b5bfe2", "subtext0": "#a5adce", "overlay2": "#949cbb",
        "overlay1": "#838ba7", "overlay0": "#737994", "surface2": "#626880",
        "surface1": "#51576d", "surface0": "#414559", "base": "#303446",
        "mantle": "#292c3c", "crust": "#232634", "amber": "#e5c890",
    },
    "latte": {
        "rosewater": "#dc8a78", "flamingo": "#dd7878", "pink": "#ea76cb",
        "mauve": "#8839ef", "red": "#d20f39", "maroon": "#e64553",
        "peach": "#fe640b", "yellow": "#df8e1d", "green": "#40a02b",
        "teal": "#179299", "sky": "#04a5e5", "sapphire": "#209fb5",
        "blue": "#1e66f5", "lavender": "#7287fd", "text": "#4c4f69",
        "subtext1": "#5c5f77", "subtext0": "#6c6f85", "overlay2": "#7c7f93",
        "overlay1": "#8c8fa1", "overlay0": "#9ca0b0", "surface2": "#acb0be",
        "surface1": "#bcc0cc", "surface0": "#ccd0da", "base": "#eff1f5",
        "mantle": "#e6e9ef", "crust": "#dce0e8", "amber": "#df8e1d",
    },
    # Reference look: neutral near-black on an even ~2-3 L* ladder with a
    # mid-lightness amber state accent (professional consoles: OBS Yami,
    # Linear). Semantic colors are desaturated and quieter than body text.
    "graphite": {
        "rosewater": "#d9c4b2", "flamingo": "#cf9d8d", "pink": "#c98fb5",
        "mauve": "#a58fd1", "red": "#c95c53", "maroon": "#b26a5f",
        "peach": "#e0955a", "yellow": "#cdb87e", "green": "#7fc98c",
        "teal": "#6fbfae", "sky": "#7fb3cc", "sapphire": "#6e9dc0",
        "blue": "#7f9fd1", "lavender": "#9c9cd8", "text": "#e8e8ea",
        "subtext1": "#bcbcc4", "subtext0": "#a8a8b0", "overlay2": "#8a8a92",
        "overlay1": "#75757e", "overlay0": "#62626a", "surface2": "#26262c",
        "surface1": "#1e1e23", "surface0": "#16161a", "base": "#101012",
        "mantle": "#0d0d0f", "crust": "#080809", "amber": "#e9a13b",
    },
}

ACCENTS = [
    "rosewater", "flamingo", "pink", "mauve", "red", "maroon", "peach",
    "yellow", "green", "teal", "sky", "sapphire", "blue", "lavender",
    "amber",
]

FLAVORS = ["graphite", "mocha", "macchiato", "frappe", "latte", "system"]

_FLAVOR_LABELS = {
    "graphite": "Graphite",
    "mocha": "Mocha",
    "macchiato": "Macchiato",
    "frappe": "Frappé",
    "latte": "Latte",
    "system": "System",
}


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _mix(a: str, b: str, amount: float) -> str:
    ar, ag, ab = _hex_to_rgb(a)
    br, bg, bb = _hex_to_rgb(b)
    return _rgb_to_hex((
        ar + (br - ar) * amount,
        ag + (bg - ag) * amount,
        ab + (bb - ab) * amount,
    ))


def _alpha(hex_color: str, alpha: int) -> str:
    """#RRGGBB -> #AARRGGBB for QML."""
    return f"#{max(0, min(255, alpha)):02x}{hex_color.lstrip('#')}"


def _luminance(hex_color: str) -> float:
    r, g, b = (c / 255.0 for c in _hex_to_rgb(hex_color))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _pick_on_color(bg: str, dark_fg: str, light_fg: str) -> str:
    """Return whichever foreground gives stronger WCAG contrast against bg."""
    return dark_fg if _contrast(bg, dark_fg) >= _contrast(bg, light_fg) else light_fg


def _env_reduced_motion() -> bool:
    raw = (os.environ.get("CRESCENT_REDUCE_MOTION") or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


class Colors(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._requested = "graphite"
        self._flavor = "graphite"
        self._accent = "amber"
        self._font_family = "Inter"
        self._mono_family = "JetBrains Mono"
        self._display_family = "Space Grotesk"
        self._env_reduced_motion = _env_reduced_motion()
        self._user_reduced_motion = False
        self._colors = self._build_colors()

    # -- properties --------------------------------------------------------
    @Property("QVariantMap", notify=changed)
    def colors(self):
        return self._colors

    @Property("QVariantMap", notify=changed)
    def metrics(self):
        return {
            "spacing2": 2, "spacing4": 4, "spacing8": 8, "spacing12": 12,
            "spacing16": 16, "spacing20": 20, "spacing24": 24, "spacing32": 32,
            "spacing40": 40,
            "radiusSm": 4, "radiusMd": 8, "radiusLg": 10, "radiusPill": 999,
            "fontMicro": 10, "fontChip": 10.5, "fontBody": 12,
            "fontCaption": 11, "fontSmall": 11.5, "fontBodyLarge": 14,
            "fontTitle3": 15, "fontTitle2": 18,
            "fontTitle1": 22, "fontDisplay": 28,
            "sidebarWidth": 208, "sidebarCollapsed": 64,
            "headerHeight": 56, "statusBarHeight": 26,
            # Dense operator-console tokens.
            "fontValue": 20,
            "appHeaderHeight": 42, "tabBarHeight": 36, "sessionBarHeight": 44,
            "chipHeight": 22, "tabUnderlineHeight": 3,
            "denseSpacing": 12, "denseCardPadding": 12,
        }

    @Property(str, notify=changed)
    def flavor(self):
        return self._requested

    @Property(str, notify=changed)
    def resolvedFlavor(self):
        return self._flavor

    @Property(str, notify=changed)
    def accentName(self):
        return self._accent

    @Property(bool, notify=changed)
    def isDark(self):
        return self._flavor != "latte"

    @Property(bool, notify=changed)
    def reducedMotion(self):
        """True when motion should be suppressed."""
        return self._env_reduced_motion or self._user_reduced_motion

    @Property(bool, notify=changed)
    def envReducedMotion(self):
        return self._env_reduced_motion

    @Property(str, notify=changed)
    def fontFamily(self):
        return self._font_family

    @Property(str, notify=changed)
    def monoFamily(self):
        return self._mono_family

    @Property("QStringList", notify=changed)
    def fontFamilies(self):
        return [self._font_family, "Cantarell", "Noto Sans", "DejaVu Sans"]

    @Property("QStringList", notify=changed)
    def monoFamilies(self):
        return [self._mono_family, "Noto Sans Mono", "DejaVu Sans Mono", "monospace"]

    @Property(str, notify=changed)
    def displayFamily(self):
        return self._display_family

    @Property("QStringList", notify=changed)
    def displayFamilies(self):
        return [self._display_family, "Space Grotesk", "Noto Sans", "DejaVu Sans"]

    @Slot(str)
    def setDisplayFamily(self, family: str) -> None:
        if family:
            self._display_family = family
            self.changed.emit()

    @Property("QStringList", constant=True)
    def availableFlavors(self):
        return FLAVORS

    @Property("QStringList", constant=True)
    def availableAccents(self):
        return ACCENTS

    @Slot(str, result=str)
    def flavorLabel(self, name: str) -> str:
        """Display name for a stored flavor id."""
        return _FLAVOR_LABELS.get((name or "").lower(), (name or "").capitalize())

    @Slot(str, result=str)
    def accentLabel(self, name: str) -> str:
        return (name or "").replace("-", " ").title()

    # -- slots -------------------------------------------------------------
    @Slot(str)
    def setFlavor(self, name: str) -> None:
        name = (name or "graphite").lower()
        if name not in FLAVORS:
            name = "graphite"
        self._requested = name
        resolved = name
        if name == "system":
            resolved = "latte" if _system_is_light() else "graphite"
        self._flavor = resolved
        self._colors = self._build_colors()
        self.changed.emit()

    @Slot(str)
    def setAccent(self, name: str) -> None:
        name = (name or "amber").lower()
        self._accent = name if name in ACCENTS else "amber"
        self._colors = self._build_colors()
        self.changed.emit()

    @Slot(str)
    def setFontFamily(self, family: str) -> None:
        if family:
            self._font_family = family
            self.changed.emit()

    @Slot(bool)
    def setReducedMotion(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._user_reduced_motion != enabled:
            self._user_reduced_motion = enabled
            self.changed.emit()

    @Slot(int, result=int)
    def motionDuration(self, ms: int) -> int:
        """Animation duration in ms; 0 when reduced motion is active."""
        return 0 if self.reducedMotion else max(0, int(ms))

    @Slot(str)
    def setMonoFamily(self, family: str) -> None:
        if family:
            self._mono_family = family
            self.changed.emit()

    # -- internals ---------------------------------------------------------
    def _build_colors(self) -> dict:
        p = dict(_PALETTES[self._flavor])
        accent = p.get(self._accent, p["mauve"])
        dark = self._flavor != "latte"
        dark_fg = p["crust"] if dark else "#1e1e2e"
        light_fg = p["text"] if dark else "#ffffff"
        on_accent = _pick_on_color(accent, dark_fg, light_fg)
        on_danger = _pick_on_color(p["red"], dark_fg, light_fg)
        p.update({
            "accent": accent,
            "accentHover": _mix(accent, "#ffffff" if dark else "#000000", 0.12),
            "accentPressed": _mix(accent, "#000000", 0.14),
            "accentSoft": _alpha(accent, 0x28),
            "accentFaint": _alpha(accent, 0x14),
            "onAccent": on_accent,
            "onDanger": on_danger,
            "windowBg": p["base"],
            "sidebarBg": p["mantle"],
            "cardBg": _mix(p["base"], p["surface0"], 0.45),
            "cardHover": p["surface0"],
            "inputBg": _mix(p["base"], p["surface0"], 0.7),
            "inputBorder": p["surface2"],
            "divider": _mix(p["base"], p["surface0"], 0.55),
            # Reference-style hairline: panels separate by fill + subtle edge.
            "border": _mix(p["base"], p["surface0"], 0.8),
            "borderStrong": p["surface1"],
            "textPrimary": p["text"],
            "textSecondary": p["subtext0"],
            "textMuted": p["overlay1"] if dark else p["subtext0"],
            "success": p["green"],
            "warning": p["peach"],
            "danger": p["red"],
            "info": p["blue"],
            "successSoft": _alpha(p["green"], 0x28),
            "warningSoft": _alpha(p["peach"], 0x28),
            "dangerSoft": _alpha(p["red"], 0x28),
            "infoSoft": _alpha(p["blue"], 0x28),
            "dangerHover": _mix(p["red"], "#ffffff" if dark else "#000000", 0.10),
            "dangerPressed": _mix(p["red"], "#000000" if dark else "#ffffff", 0.14),
            "mutedSoft": _alpha(p["overlay1"], 0x28),
            "overlayPlate": p["crust"],
            "overlayText": p["text"],
            "readerBg": p["crust"] if dark else p["base"],
            "readerBorder": p["surface2"] if dark else p["surface1"],
            "toolbarBg": _mix(p["crust"], p["surface0"], 0.65) if dark else p["mantle"],
            "sidebarActiveBg": _alpha(accent, 0x26),
            "focusRing": accent,
            "shadow": "#66000000",
        })
        return p


def _system_is_light() -> bool:
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is None:
            return False
        return app.styleHints().colorScheme() == Qt.ColorScheme.Light
    except Exception:
        return False


def load_fonts() -> list[str]:
    """Load bundled Inter/JetBrains Mono if present; return loaded families."""
    try:
        from PySide6.QtGui import QFontDatabase
    except Exception:
        return []
    families: list[str] = []
    font_dir = Path(__file__).parent / "assets" / "fonts"
    if not font_dir.is_dir():
        return families
    for path in sorted(font_dir.glob("*.ttf")):
        try:
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id >= 0:
                families.extend(QFontDatabase.applicationFontFamilies(font_id))
        except Exception:
            continue
    return families
