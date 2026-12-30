# Design System — Crescent Qt Widgets + QSS

## Architecture
Hybrid two-window **Operate** surface built with PySide6 **Qt Widgets + QSS**, paired with the existing **GTK layer-shell overlay** (`src/crescent/ui/overlay_layer.py` + `overlay_gtk.py`) for Wayland click-through and in-place game overlays.

- **Default surface:** `FloatingReaderWindow` — frameless, translucent, resizable compact reader with an auto-hiding/lockable 32 px icon toolbar.
- **Expanded surface:** `ControlWindow` — 1180×780 (min 960×640) structured control center with a LunaTranslator-style left icon sidebar (`Console`, `Profiles & Hook`, `History`, `Settings`, `Diagnostics`), top utility strip, and bottom status bar.
- **On-demand popouts:** `HookThreadDialog`, `QuickTranslateDialog`, `CommandPaletteDialog`, `DictionaryDialog`, `OverlayQuickDialog`, `OnboardingDialog`.

## Palette & Flavors
Defined in `src/crescent/ui/theme.py` and compiled to QSS by `src/crescent/ui/widgets/stylesheet.py`:
- **Default flavor:** `graphite` (neutral near-black L* ladder: `crust #080809` → `mantle #0d0d0f` → `base #101012` → `surface0 #16161a` → `surface1 #1e1e23` → `surface2 #26262c`) + **`amber` `#e9a13b`** accent.
- **Supported flavors:** `graphite`, `mocha`, `macchiato`, `frappe`, `latte`, `system`.
- **Floating reader surface tokens:** `readerBg`, `readerBorder`, `toolbarBg`, `sidebarActiveBg`, `focusRing`.
- **Opacity:** Reader background alpha scales smoothly from `0.0` (fully transparent with readable text plate/shadow) to `1.0` (solid).

## Typography
Bundled in `src/crescent/ui/assets/fonts/` and registered by `theme.load_fonts()`:
- **UI:** `Inter` (body 12 px, small 11.5 px, caption 11 px, title3 15 px, title2 18 px, title1 22 px).
- **Mono / Numerics / Shortcuts / Telemetry:** `JetBrains Mono` (10–11.5 px).
- **Wordmark:** `Space Grotesk` (15 px bold, +1.4 px letter-spacing).

## Component States (QSS Craft Floor)
Every interactive control styles all states consistently:
- **Default:** hairline border `border`, surface fill `inputBg`/`cardBg`.
- **Hover:** `cardHover` fill or `accentHover` on primary buttons.
- **Focus:** 2 px solid `accent` (`focusRing`) outline/border.
- **Pressed / Active:** `accentPressed` / `surface1`.
- **Checked / Selected:** `sidebarActiveBg` / `accentSoft` tint + `accent` foreground or icon.
- **Disabled:** muted foreground (`textMuted`), lowered surface contrast.
- **Error:** `[error="true"]` sets `danger` border.

## Floating Reader Toolbar
32 px slim top strip inside `FloatingReaderWindow`:
- **Unlocked:** auto-hides after 250 ms pointer leave grace (instant when `reducedMotion`).
- **Locked:** stays visible while reading.
- **Default actions (customizable via `reader_toolbar_actions`):**
  `toggle_run`, `capture_once`, `pick_region`, `input_mode`, `hook_threads`, `quick_translate`, `toggle_overlay`, `opacity`, `lock_toolbar`, `history`, `settings`, `expand`, `minimize`.

## Motion
- Fast, functional transitions only (100–180 ms).
- Zero animation when `Colors.reducedMotion` is true (`reduce_motion` config or `CRESCENT_REDUCE_MOTION=1`).
