# Crescent

[![CI](https://github.com/AniviaFlome/crescent/actions/workflows/ci.yml/badge.svg)](https://github.com/AniviaFlome/crescent/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/AniviaFlome/crescent)](https://github.com/AniviaFlome/crescent/releases)
[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-blue.svg)](LICENSE)

Linux-native, OCR-first game translator (LunaTranslator alternative) for Steam
Proton, Wine, emulators, and native Linux games on Wayland and X11.

![Crescent Console](docs/screenshots/console.png)

## 0.2.0 highlights

- **Flagship Flatpak** for Wayland (portal ScreenCast/PipeWire + GTK layer-shell +
  host hook helper), **Nix** package/flake with full optional variants, and a
  portable **Crescent Lite AppImage** for X11/grim/wlroots setups — see the
  [install and capability matrix](docs/install.md).
- **Capture**: xdg-desktop-portal ScreenCast pinned window/monitor with persisted
  restore tokens, window-local regions, raw BGRx frames through OCR, Screenshot
  portal, `grim`/`slurp`, X11 `mss`, broader auto text-box detection, one-shot
  region/image OCR, and Luna-style trigger modes (`analysis`, `period`,
  `trigger`).
- **OCR**: RapidOCR (ONNX Runtime) with auto recognition presets (`v5`/`v6`,
  English, Korean, CUDA opt-in), optional MangaOCR/Tesseract, online OCR
  engines, and benchmarked raw-frame performance budgets.
- **Translation**: named/ordered provider instances with migration, multi-keys,
  caching, retries/circuit breakers, 30-language Auto routing, glossaries/context
  presets, translation memory overrides, structure-preserving TXT/MD/JSON/LRC/
  SRT/VTT/ASS file translation, Argos offline provider/model manager, and opt-in
  user plugins.
- **Hooks**: Wine/Proton LunaHook/TextractorCLI, native `LD_PRELOAD`
  (`--launch-hook`), Frida, CDP, `/proc/mem`, clipboard watch, WebSocket,
  guided engine setup with bundled LunaBridge, profile auto-switch, and Flatpak
  host-helper guidance.
- **Learning & workflows**: quick translate panel (text/clipboard/files/images),
  online/offline dictionary service (JMdict/EDICT, Yomitan ZIP, fugashi
  tokens/furigana, Jisho fallback), configurable AnkiConnect, TTS voice
  discovery/Piper manager/edge-tts/ducking, resumable onboarding wizard,
  modular profile cards with consistent draft semantics, accessibility
  (keyboard/focus/screen reader/reduced motion), and Turkish UI localization.
- **Observability & quality**: rotating logs, redacted diagnostics bundles,
  single-instance IPC, X11/portal global hotkeys, CI split for fast/slow tests,
  ruff, QML smoke, benchmark/soak budgets, and reproducible Flatpak/Lite
  release artifacts.

## Install

### Flatpak (flagship Wayland build)

```bash
flatpak install --user --noninteractive --bundle Crescent-x86_64.flatpak
flatpak run io.github.aniviaflome.Crescent
```

The Flatpak bundles Qt/QML, PyGObject, GStreamer/PipeWire, GTK layer-shell,
RapidOCR CPU, compiled translations, the preload hook and bundled LunaBridge
executables, and the host hook helper (`flatpak-spawn --host`). Heavy optional
stacks (MangaOCR/Torch, Argos, fugashi, edge-tts, Frida, Tesseract) are not in
the OCR-first base image — use the Nix variants or rebuild the manifest. See
[install.md](docs/install.md) for runtime prerequisites, `scripts/build-flatpak.sh`
build/smoke/checksum commands, and hooks.

### Nix / NixOS

```bash
nix run github:AniviaFlome/crescent
# or install to profile:
nix profile install github:AniviaFlome/crescent
```

The default package includes portal/GStreamer capture, GTK layer-shell, RapidOCR,
bundled lunabridge executables, compiled translations, and offline TTS runtimes
(espeak-ng, speech-dispatcher, Piper). Optional variants: `#with-cuda`,
`#with-manga`, `#with-tesseract`, `#with-hook` (Frida), `#with-argos` (offline
translation), `#with-dict` (fugashi/unidic-lite tokenizer), `#with-tts` (online
edge-tts), and `#full` (or combine via
`packages.default.override { cudaSupport = true; withManga = true; ... }`).
Local builds can use `./scripts/build.sh [variant]`.

### Crescent Lite AppImage (x86_64 Linux; X11/grim/wlroots)

Download `Crescent-Lite-x86_64.AppImage` from
[Releases](https://github.com/AniviaFlome/crescent/releases):

```bash
chmod +x Crescent-Lite-x86_64.AppImage
./Crescent-Lite-x86_64.AppImage
```

> **Crescent Lite limits:** portable CPU-only artifact with RapidOCR + Qt Quick,
> compiled translations, native preload hook, and bundled
> `crescent-lunabridge32/64.exe`. It is **X11/grim/wlroots-only**: capture uses
> X11 `mss` or wlroots Wayland `grim`/`slurp` and there is **no xdg-desktop-portal ScreenCast/PipeWire capture**;
> the overlay is the frameless Qt fallback with **no GTK layer-shell click-through overlay**.
> It also omits CUDA/PyTorch/MangaOCR, Argos offline models, the `fugashi`
> tokenizer, and `edge-tts` by default. Use the Flatpak or Nix package for
> portal capture and GTK layer-shell.

Build it with `bash scripts/build-appimage.sh` inside `nix develop` (optional
`WITH_MANGA=1`, `WITH_ARGOS=1`, `WITH_DICT=1`, `WITH_TTS=1`); see
[install.md](docs/install.md).

### From Source (Python 3.11–3.12)

```bash
git clone https://github.com/AniviaFlome/crescent.git && cd crescent
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e . rapidocr-onnxruntime==1.4.4 onnxruntime opencv-python-headless
pip install --no-deps --upgrade --force-reinstall 'opencv-python-headless>=4.8'
python -m crescent
```

On NixOS, run `nix develop` first; `./scripts/run.sh` launches the dev-shell
venv and passes arguments through (`./scripts/run.sh --ui-smoke`,
`--help-engines`). See [install.md](docs/install.md) for optional extras and
the complete [CLI reference](docs/install.md#cli-reference).

## Documentation

- [Install, capability matrix, and CLI reference](docs/install.md)
- [Wayland, compositor guide, capture, and overlay](docs/wayland.md)
- [Hooks, guided setup, and Flatpak host helper](docs/hooks.md)
- [Offline models, dictionaries, TTS, and local workflows](docs/offline.md)
- [Troubleshooting, privacy, and network behavior](docs/troubleshooting.md)
- [Translator plugin API](docs/plugins.md)
- [Performance benchmarks, budgets, and soak testing](docs/performance.md)
- [0.2.0 release verification summary](docs/release-0.2.0.md)
- [Screenshots](docs/screenshots/console.png) — Profiles, History, Settings, and
  Diagnostics shots are shown in [install.md](docs/install.md#screenshots)
- [Changelog](CHANGELOG.md)

## Quick Usage

- **First run**: the five-step setup wizard walks through capabilities, capture
  source/region, languages, test translation, and hotkeys; it is skippable and
  resumable (`Settings → Advanced → Open setup wizard`).
- **Shortcuts**: `F7` pick region · `F8` OCR once/trigger · `F9` pause/resume ·
  `F10` toggle overlay · `Ctrl+K` command palette · `Ctrl+M` minimize.
- **Wayland global hotkeys**: bind your compositor to `crescent --trigger`,
  `--ocr-once`, `--toggle-pause`, or `--toggle-overlay` (or enable the
  GlobalShortcuts portal in Settings → Hotkeys). Compositor snippets for Niri,
  Hyprland, Sway, KDE, and GNOME are in [wayland.md](docs/wayland.md).
- **Hook setup**: `Profiles → Game & hooks` validates LunaHook/Textractor and
  installs the bundled bridge; Flatpak users should read the host-helper section
  in [hooks.md](docs/hooks.md). Native games:
  `crescent --launch-hook -- <game-command>`.
- **Local/offline**: use local providers/OCR and download JMdict/Yomitan/Argos/
  Piper models once; see [offline.md](docs/offline.md). **Privacy**: no telemetry;
  network calls are limited to features you select, with redacted diagnostics
  bundles and encrypted API keys at rest — details in
  [troubleshooting.md](docs/troubleshooting.md#privacy-local-data-and-network-behavior).
- **Ollama**: start `ollama serve` yourself and configure host/model in
  Settings → Translation. Use `crescent --help` for all CLI flags and
  `crescent --help-engines` for a full runtime self-diagnosis.

## License

See [CHANGELOG.md](CHANGELOG.md) for release notes. Licensed under
**GPL-3.0-only** ([LICENSE](LICENSE)).
