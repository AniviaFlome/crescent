# Crescent

[![CI](https://github.com/AniviaFlome/crescent/actions/workflows/ci.yml/badge.svg)](https://github.com/AniviaFlome/crescent/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/AniviaFlome/crescent)](https://github.com/AniviaFlome/crescent/releases)
[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-blue.svg)](LICENSE)

A Linux-native, OCR-first game translator (LunaTranslator alternative) built with Python and PySide6 (Qt Quick/QML). Works across Steam Proton, Wine, emulators, and native Linux games on Wayland and X11.

## Features

- **Wayland & X11 Capture**: Compositor-agnostic `xdg-desktop-portal` ScreenCast (niri, Hyprland, Sway, KDE, GNOME) with pinned window-local region capture, plus `grim`/`slurp`, Screenshot portal, and X11 `mss` fallbacks.
- **Fast Local & Online OCR**:
  - **RapidOCR (ONNX Runtime)** primary engine tuned for game textboxes, with automatic recognition model selection by source language (`v5`, `v5-server`, `v6-small`, `v6-medium`, English, Korean, bundled, or custom path).
  - Optional **MangaOCR**, **Tesseract**, **OCR.space**, and **Google Cloud Vision** engines, plus opt-in CUDA inference (`ocr_use_cuda`) with automatic CPU fallback.
  - LunaTranslator-style trigger modes: `analysis` (MSSIM settle & change detection), `period` (interval + identical-frame skip), and `trigger` (hotkey/IPC settle burst), plus Levenshtein text-diff deduplication.
- **Pluggable Translation**:
  - Providers: **Google**, **Bing**, **MyMemory**, **Lingva**, **LibreTranslate**, **DeepL**, **Ollama** (user-managed, with automatic official TranslateGemma prompt dispatch), and **OpenAI-compatible LLM** endpoints.
  - Ordered fallback chain, translation cache, throttling, opt-in conversation context & glossary presets, and encrypted API keys at rest.
- **Click-Through Subtitle Overlay**:
  - On Wayland, a separate GTK3 + `gtk-layer-shell` surface (`layer=overlay`, click-through, bottom/top/custom anchored) renders above fullscreen games with no compositor config.
  - Falls back to a frameless always-on-top Qt window on X11 or in the AppImage.
- **Multi-Backend Text Hooking**:
  - Wine/Proton prefix bridge for **LunaHook** and **TextractorCLI** (`crescent-lunabridge`), native Linux `LD_PRELOAD` interposer (`crescent --launch-hook -- <cmd>`), **Frida**, **Chrome DevTools Protocol (CDP)**, `/proc/PID/mem`, continuous clipboard watch, and WebSocket texthookers.
- **Operator Console UI**:
  - Qt Quick/QML interface with bundled fonts (Inter, JetBrains Mono, Space Grotesk), **Graphite** default theme + Catppuccin flavors (Mocha, Macchiato, Frappé, Latte), system tray minimize/close-to-tray, command palette (`Ctrl+K`), Profiles, History (CSV/JSON/SRT/TXT export), TTS/Anki integration, and Diagnostics.

## Installation

### AppImage (x86_64 Linux)

Download `Crescent-x86_64.AppImage` and `SHA256SUMS.txt` from the [GitHub Releases](https://github.com/AniviaFlome/crescent/releases) page:

```bash
sha256sum -c SHA256SUMS.txt
chmod +x Crescent-x86_64.AppImage
./Crescent-x86_64.AppImage
```

> **Note:** The release AppImage is intentionally **lean and CPU-only** — it bundles CPython 3.12, pruned PySide6/QML, and RapidOCR (`onnxruntime` CPU), without CUDA, PyTorch, MangaOCR, or GTK3/`gtk-layer-shell`. On Wayland it falls back to the Qt overlay window, and uses `grim`/`mss` unless `PyGObject` + GStreamer are present. For GTK layer-shell, MangaOCR, or CUDA, use the Nix package or a local Python install.

### Nix / NixOS (Flakes)

Run directly without installing:

```bash
nix run github:AniviaFlome/crescent
```

Or install into your profile:

```bash
nix profile install github:AniviaFlome/crescent
```

Optional flake outputs:
- `github:AniviaFlome/crescent#with-manga` — adds MangaOCR (PyTorch)
- `github:AniviaFlome/crescent#lunabridge` — Windows MinGW bridge binaries for Wine/Proton LunaHook

The Nix package pins `nixpkgs-stable` (`nixos-25.11`, binary-cached) and includes the full GTK3 + `gtk-layer-shell` overlay and `xdg-desktop-portal` / PipeWire GStreamer stack.

### From Source (Python 3.11–3.12)

```bash
git clone https://github.com/AniviaFlome/crescent.git
cd crescent

# With Nix dev shell (recommended on NixOS)
nix develop
source .venv/bin/activate
pip install -e '.[ocr,portal,dev]'
python -m crescent

# Without Nix (Arch / Ubuntu / Fedora, Python 3.11 or 3.12)
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e . rapidocr-onnxruntime==1.4.4 onnxruntime opencv-python-headless
pip install --no-deps --upgrade --force-reinstall 'opencv-python-headless>=4.8'
python -m crescent
```

For CUDA GPU acceleration locally, install `onnxruntime-gpu` in your environment and enable **Use CUDA** in Settings -> OCR.

## Quick Start & Wayland Keybinds

Inside the app: `F7` pick region, `F8` OCR once, `F9` pause/resume, `F10` show/hide overlay, `Ctrl+K` command palette.

On Wayland, global hotkeys work through either:

1. **Compositor keybinds (recommended, no confirmation dialog):**

   ```kdl
   // niri config.kdl
   binds {
       Mod+Shift+T { spawn "crescent" "--trigger"; }
       Mod+Shift+O { spawn "crescent" "--ocr-once"; }
       Mod+Shift+P { spawn "crescent" "--toggle-pause"; }
       Mod+Shift+H { spawn "crescent" "--toggle-overlay"; }
   }
   ```

   `--ocr-once` and `--trigger` message the running GUI instance over local IPC, or run a standalone headless OCR+translate pass with desktop notifications if the GUI is closed (pass `--headless` to force standalone mode).

2. **Portal GlobalShortcuts (opt-in):** Enable `Global hotkey` in Settings -> Hotkeys; the compositor prompts once to confirm the binding.

## Ollama (User-Managed)

Crescent never installs, pulls, or starts Ollama models. Start Ollama yourself and set the host + model in Settings -> Translation:

```bash
ollama serve
ollama pull translategemma:4b   # TranslateGemma models automatically use their official prompt
```

## Text Hooking

- **Native Linux games (`LD_PRELOAD`, no ptrace needed):**
  ```bash
  crescent --launch-hook -- ./your-game
  # Steam launch options: crescent --launch-hook -- %command%
  ```
- **Wine / Proton & CLI attachment:**
  ```bash
  crescent --hook-list
  crescent --hook-attach <PID-or-name> --hook-backend auto
  crescent --hook-scan <PID>      # injection-free /proc/PID/mem scan
  ```

## CLI Reference

| Flag | Description |
| --- | --- |
| `--version` | Print Crescent version |
| `--help-engines` | Show OCR, translator, and portal/GStreamer diagnostics |
| `--ocr-once` | Run one OCR + translate pass (triggers running GUI or runs headless) |
| `--trigger` | Trigger capture/settle burst on running GUI |
| `--toggle-pause` | Pause or resume the running GUI |
| `--toggle-overlay` | Show or hide the running overlay |
| `--launch-hook -- <cmd>` | Launch a native game with the `LD_PRELOAD` text hook |
| `--hook-list` / `--hook-attach` / `--hook-scan` | List, attach to, or scan game processes |
| `--ui-smoke` | Load the QML UI offscreen and fail on any QML warning |
| `--engine-stdio` | Run the engine over a versioned JSON-lines stdio protocol |

## Development & Benchmarks

```bash
# Build Nix package (2-core cap by default)
./scripts/build.sh

# Run lint, unit tests, and Nix sandbox checks
nix develop -c .venv/bin/python -m ruff check src tests scripts
nix develop -c .venv/bin/python -m pytest tests/ -q
nix build .#checks.x86_64-linux.default

# Build lean CPU-only AppImage locally (requires linuxdeploy + linuxdeploy-plugin-appimage)
nix develop -c bash scripts/build-appimage.sh

# OCR & translation benchmarks
nix develop -c .venv/bin/python scripts/benchmark.py
nix develop -c .venv/bin/python scripts/benchmark.py --translate
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for contributor guidelines and [CHANGELOG.md](CHANGELOG.md) for release notes.

## License & Credits

Licensed under the **GNU General Public License v3.0 (`GPL-3.0-only`)** — see [LICENSE](LICENSE).

- [Catppuccin](https://github.com/catppuccin/catppuccin) palette — MIT
- Inter, JetBrains Mono, and Space Grotesk fonts — SIL Open Font License
- [Lucide](https://lucide.dev/) icons — ISC
- PySide6 / Qt — LGPL-3.0
