# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop-linux-qt

## Users
Linux gamers and visual novel readers playing Japanese, Chinese, Korean, or other foreign-language games on Wayland (niri, Hyprland, Sway, KDE, GNOME) or X11. They also use ad-hoc translation for clipboard text, images, screenshots, and files.

## Product Purpose
Crescent is a Linux LunaTranslator alternative: a fast, low-friction game translator supporting OCR screen capture, Wine/Proton/native Text Hooking, and ad-hoc translation with an interactive floating reader and Wayland-native click-through overlays. Success means players can read dialogue cleanly over their game without losing focus, manage hooks/profiles in seconds, and configure providers without clutter.

## Positioning
Combines a LunaTranslator-style compact floating reader and customizable icon toolbar with Linux-native Wayland support (xdg-desktop-portal PipeWire capture, GTK layer-shell click-through/in-place overlays, Wine/Proton LunaBridge + native hook preload) and a strict no-pixel-over-IPC engine boundary (`--engine-stdio`).

## Operating Context
Desktop Linux gaming sessions alongside full-screen or borderless visual novels and games (Wine/Proton, Steam, emulators, native). Users alternate between reading dialogue in a compact translucent window, clicking through a GTK layer-shell subtitle overlay, selecting hook threads, and occasionally expanding a full control window for settings, profiles, history, or diagnostics.

## Capabilities and Constraints
- Pure PySide6 Qt Widgets + QSS frontend (replacing QML) with GTK3/layer-shell child process preserved for Wayland click-through and in-place overlays.
- Single `AppController` backend shared with `--engine-stdio` and `--ocr-once`.
- Preserves existing themes (Graphite + Amber default, Catppuccin Mocha/Macchiato/Frappé/Latte, System) and bundled fonts (`Inter`, `JetBrains Mono`, `Space Grotesk`).
- Preserves localization (`en`, `tr`, `system` via Qt `.ts`/`.qm` catalogs), keyboard navigation, accessible names/roles, and `reducedMotion`.
- Preserves Nix flake builds/checks, Flatpak packaging, and CLI flags (`--ui-smoke`, `--ui-shot`, `--ui-dump`, `--help-engines`, `--engine-stdio`).

## Brand Commitments
- Name: **Crescent**
- Wordmark: Space Grotesk bold, uppercase tracking with crescent moon mark in amber accent.
- Voice: Concise, operator-clear, game-friendly; errors explain the problem and next action.

## Product Principles
1. **Stay out of the game's way.** The compact floating reader and auto-hiding toolbar disappear into the reading moment; full controls expand on demand.
2. **Earn familiarity.** Standard Qt desktop patterns, crisp states, predictable shortcuts, and LunaTranslator-proven workflows (OCR, Hook, Clipboard).
3. **Wayland first, X11 capable.** Native `startSystemMove`/`startSystemResize`, portal capture, and GTK layer-shell overlays instead of fragile hacks.
4. **Full parity, clean architecture.** Every backend capability stays reachable with zero QML runtime dependency.

## Accessibility & Inclusion
- Keyboard-first navigation across sidebar, tabs, lists, dialogs, and toolbar actions.
- Visible 2 px accent focus rings, WCAG-checked foreground/background contrast (`_pick_on_color`), accessible names/descriptions on interactive controls.
- Respects `reduce_motion` setting and `CRESCENT_REDUCE_MOTION` env var.
