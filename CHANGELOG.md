# Changelog

All notable changes to Crescent will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-11-26

Initial public release of Crescent — a Linux-native, OCR-first game translator built with Python and PySide6 (Qt Quick/QML).

### Added
- **Capture**: Wayland `xdg-desktop-portal` ScreenCast (with pinned window-local region support), `grim`/`slurp` helpers, Screenshot portal, and X11 `mss` fallback.
- **OCR**:
  - RapidOCR (ONNX Runtime) with LunaTranslator-style speed tuning and automatic recognition model selection (`v5`, `v5-server`, `v6-small`, `v6-medium`, English, Korean, bundled, or custom path).
  - Optional MangaOCR (`nix build .#with-manga` or `pip install '.[ocr]'`), Tesseract, OCR.space, and Google Cloud Vision engines.
  - Opt-in CUDA acceleration (`ocr_use_cuda`) with automatic CPU fallback.
  - LunaTranslator-style trigger modes: `period` (interval + byte-identical skip), `analysis` (MSSIM settle & change detection), and `trigger` (hotkey/IPC settle burst).
- **Translation**:
  - Pluggable providers with fallback chain, caching, and throttling: Google, Bing, MyMemory, Lingva, LibreTranslate, DeepL, Ollama (user-managed, with automatic official TranslateGemma prompting), and OpenAI-compatible LLM endpoints.
  - Opt-in translation context history, glossary/presets, and encrypted API keys at rest.
- **Overlay**:
  - Wayland GTK3 + `gtk-layer-shell` click-through overlay (renders above fullscreen games without compositor config).
  - Frameless always-on-top Qt overlay fallback for X11 and AppImage environments.
- **Text Hooking**:
  - Multi-thread hook workbench with H/R/E code parser.
  - Backends for Wine/Proton (`LunaHook` / `TextractorCLI` via `crescent-lunabridge`), native Linux `LD_PRELOAD` (`--launch-hook`), Frida, Chrome DevTools Protocol (CDP), `/proc/PID/mem`, continuous clipboard watch, and WebSocket texthookers.
- **UI & CLI**:
  - Dense Qt Quick/QML operator console with bundled fonts (Inter, JetBrains Mono, Space Grotesk), Graphite default theme + Catppuccin flavors, system tray minimize/close-to-tray, command palette (`Ctrl+K`), Profiles, History (CSV/JSON/SRT/TXT export), Settings, and Diagnostics.
  - Headless & compositor-bind CLI commands (`--ocr-once`, `--trigger`, `--toggle-pause`, `--toggle-overlay`, `--help-engines`, `--ui-smoke`, `--engine-stdio`).
  - Packaging via Nix Flake (`packages.default`, `packages.with-manga`, `packages.lunabridge`) and lean CPU-only `x86_64` AppImage.

[0.1.0]: https://github.com/AniviaFlome/crescent/releases/tag/v0.1.0
