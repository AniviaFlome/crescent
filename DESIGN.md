# Design System — Crescent Qt Widgets + QSS

## Architecture
Hybrid two-window **Operate** surface built with PySide6 **Qt Widgets + QSS**, paired with the existing **GTK layer-shell overlay** (`src/crescent/ui/overlay_layer.py` + `overlay_gtk.py`) for Wayland click-through and in-place game overlays.

- **Default surface:** `FloatingReaderWindow` — rectangular, frameless, translucent, resizable compact reader with an auto-hiding/lockable 32 px icon toolbar. Uses `Dialog | FramelessWindowHint` (title `Crescent Reader`, role `crescent-reader`), maps initially at a fixed size (`min == max`) so tiling WMs auto-float it, and unlocks free resizing 250 ms after the first surface paint. Suppresses duplicate GTK layer-shell overlay output while visible (manual `toggleOverlay` overrides).
- **Expanded surface:** `ControlWindow` — 1180×780 (min 960×640) structured control center with a LunaTranslator-style 168 px left icon sidebar (`Console`, `Profiles & Hook`, `History`, `Settings`, `Diagnostics`), top utility strip, and bottom status bar. The header uses a 167 px brand zone + full-height vertical divider so `liveProfileSelector` aligns with the sidebar edge, alongside the language chip and the `"Floating reader"` return button (`Ctrl+Shift+M`). Status lives in the bottom status bar and Console toolbar (no header status pill).
- **Preview & input geometry:** `CapturePreviewWidget` is rectangular; inputs and combo boxes use tight `4 px` (`r_sm`) corners.
- **On-demand popouts:** `HookThreadDialog`, `QuickTranslateDialog`, `CommandPaletteDialog`, `DictionaryDialog`, `OverlayQuickDialog`, `OnboardingDialog`.

## Brand & Iconography
- **App icon:** Flat minimal geometric amber crescent (`#e9a13b`) on a dark graphite rounded square (`#16161c`, `rx="56"`), duplicated identically at `assets/crescent.svg` (installed to `$out/share/icons/hicolor/scalable/apps/crescent.svg`) and `src/crescent/ui/assets/crescent.svg` (used by the tray icon and `app.setWindowIcon()`).
- **Header mark:** Matching single-path monochrome `currentColor` glyph at `src/crescent/ui/assets/icons/crescent-mark.svg`, rendered at 18×18 in `HeaderBar` and tinted dynamically to the active `accent`.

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
- **Focus:** 2 px solid `accent` (`focusRing`) border with `-1 px` padding compensation so button/input text never shifts.
  - Buttons, nav items, `liveProfileSelector`, and reader toolbar actions use `Qt.FocusPolicy.TabFocus` so mouse clicks never leave stuck focus rings.
  - Both `ControlWindow` and `FloatingReaderWindow` clear Qt's initial auto-focus once per `showEvent` (via `QTimer.singleShot(0, ...)` scheduled after `QEvent.Type.ActivationChange`).
  - Focus rings are suppressed on list views and read-only text views (`QLineEdit[readOnly="true"]`, `QPlainTextEdit[readOnly="true"]`, `QTextEdit[readOnly="true"]`) such as the Diagnostics system report.
- **Pressed / Active:** `accentPressed` / `surface1`.
- **Checked / Selected:** `sidebarActiveBg` / `accentSoft` tint + `accent` foreground or icon.
- **Disabled:** muted foreground (`textMuted`), lowered surface contrast.
- **Error:** `[error="true"]` sets `danger` border.
- **Combo boxes:** `combobox-popup: 0;` disables native top/bottom popup scroller bars.
- **Profiles list (`#profilesList`):** `setSpacing(3)` with `padding: 9px 12px` and `14 px` text for clear separation and comfortable click targets.

## Floating Reader Toolbar
32 px slim rectangular top strip inside `FloatingReaderWindow`:
- **Unlocked:** auto-hides after 250 ms pointer leave grace (instant when `reducedMotion`). Wayland-safe: tracks widget hover and open-menu state instead of `QCursor.pos()`.
- **Locked:** stays visible while reading.
- **Default actions (customizable via `reader_toolbar_actions`):**
  `toggle_run`, `capture_once`, `pick_region`, `input_mode`, `hook_threads`, `quick_translate`, `toggle_source`, `toggle_overlay`, `opacity`, `lock_toolbar`, `history`, `settings`, `expand`, `minimize`.

## Motion & Scrolling
- **Transitions:** Fast, functional transitions only (100–180 ms); zero animation when `Colors.reducedMotion` is true (`reduce_motion` config or `CRESCENT_REDUCE_MOTION=1`).
- **Smooth scrolling:** `SmoothScrollFilter` (`src/crescent/ui/widgets/components/smooth_scroll.py`) installed on `QApplication` softens notched mouse-wheel steps (`110 ms` `OutCubic`, `64 px`/notch). Lazily sets `ScrollPerPixel` on `QAbstractItemView` lists, passes trackpad `pixelDelta` and `Ctrl`/`Alt` events through natively, accumulates rapid same-direction ticks, resets immediately on reversal, bubbles boundary wheel events to outer scroll areas, and cancels on `sliderPressed`.
- **Theme performance:** `UiShell.apply_theme()` deduplicates compiled QSS via `_last_qss` to avoid redundant full-app stylesheet reparses.
