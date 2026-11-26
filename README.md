# Crescent

[![CI](https://github.com/AniviaFlome/crescent/actions/workflows/ci.yml/badge.svg)](https://github.com/AniviaFlome/crescent/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/AniviaFlome/crescent)](https://github.com/AniviaFlome/crescent/releases)
[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-blue.svg)](LICENSE)

Linux-native, OCR-first game translator (LunaTranslator alternative) for Steam Proton, Wine, emulators, and native Linux games on Wayland and X11.

## Features

- **Capture**: Wayland `xdg-desktop-portal` ScreenCast (pinned window or monitor), `grim`/`slurp`, and X11 `mss`.
- **OCR**: RapidOCR (ONNX Runtime) with auto language model selection (`v5`/`v6`, EN, KO), optional MangaOCR, Tesseract, online OCR, and opt-in CUDA. Luna-style trigger modes (`analysis`, `period`, `trigger`).
- **Translation**: Google, Bing, MyMemory, Lingva, LibreTranslate, DeepL, Ollama (user-managed, with TranslateGemma auto-prompting), and OpenAI-compatible LLMs — with fallback chains, caching, context, and glossaries.
- **Overlay**: Click-through Wayland `gtk-layer-shell` overlay above fullscreen games, with a frameless Qt fallback.
- **Text Hooking**: Wine/Proton (`LunaHook` / `TextractorCLI`), native `LD_PRELOAD` (`--launch-hook`), Frida, CDP, `/proc/mem`, clipboard watch, and WebSocket.

## Install

### AppImage (x86_64 Linux)

Download `Crescent-x86_64.AppImage` from [Releases](https://github.com/AniviaFlome/crescent/releases):

```bash
chmod +x Crescent-x86_64.AppImage
./Crescent-x86_64.AppImage
```

> Lean CPU-only build (RapidOCR + Qt Quick; no CUDA, PyTorch, MangaOCR, or GTK layer-shell). Use Nix or a local Python install for GTK layer-shell, MangaOCR, or CUDA.

### Nix / NixOS

```bash
nix run github:AniviaFlome/crescent
# or install to profile:
nix profile install github:AniviaFlome/crescent
```

Includes GTK layer-shell and portal/GStreamer support. Optional variants: `#with-cuda`, `#with-manga`, `#with-tesseract`, `#with-hook`, `#full` (or combine via `packages.default.override { cudaSupport = true; withManga = true; ... }`).

### From Source (Python 3.11–3.12)

```bash
git clone https://github.com/AniviaFlome/crescent.git && cd crescent
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e . rapidocr-onnxruntime==1.4.4 onnxruntime opencv-python-headless
pip install --no-deps --upgrade --force-reinstall 'opencv-python-headless>=4.8'
python -m crescent
```

On NixOS, run `nix develop` first.

## Quick Usage

- **Shortcuts**: `F7` pick region · `F8` OCR once · `F9` pause/resume · `F10` toggle overlay · `Ctrl+K` command palette.
- **Wayland global hotkeys**: bind your compositor to `crescent --trigger`, `--ocr-once`, `--toggle-pause`, or `--toggle-overlay` (or enable the GlobalShortcuts portal in Settings -> Hotkeys).
- **Ollama**: start `ollama serve` yourself and configure host/model in Settings -> Translation.
- **Native text hook**: `crescent --launch-hook -- <game-command>` (or `crescent --help` for all CLI flags).

## License

See [CHANGELOG.md](CHANGELOG.md) for release notes. Licensed under **GPL-3.0-only** ([LICENSE](LICENSE)).
