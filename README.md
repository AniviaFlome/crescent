# Crescent

[![CI](https://github.com/AniviaFlome/crescent/actions/workflows/ci.yml/badge.svg)](https://github.com/AniviaFlome/crescent/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/AniviaFlome/crescent)](https://github.com/AniviaFlome/crescent/releases)
[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-blue.svg)](LICENSE)

Linux-native, OCR-first game translator for Steam Proton, Wine, emulators, and
native Linux games on Wayland and X11.

![Crescent Console](docs/screenshots/console.png)

## Install

### Flatpak

Download `Crescent-x86_64.flatpak` from [Releases](https://github.com/AniviaFlome/crescent/releases):

```bash
flatpak install --user --noninteractive --bundle Crescent-x86_64.flatpak
flatpak run io.github.aniviaflome.Crescent
```

### Nix

```bash
nix run github:AniviaFlome/crescent
nix profile install github:AniviaFlome/crescent
```

Variants: `#with-cuda`, `#with-manga`, `#with-tesseract`, `#with-hook`,
`#with-argos`, `#with-dict`, `#with-tts`, and `#full`.

### Crescent Lite AppImage

Download `Crescent-Lite-x86_64.AppImage` from [Releases](https://github.com/AniviaFlome/crescent/releases), then run:

```bash
chmod +x Crescent-Lite-x86_64.AppImage
./Crescent-Lite-x86_64.AppImage
```

> **Crescent Lite limits:** X11/grim/wlroots only. There is **no xdg-desktop-portal**
> capture and **no GTK layer-shell** overlay. The bundle is CPU-only and omits
> CUDA, MangaOCR, Argos, fugashi, and edge-tts by default.

### From source

```bash
git clone https://github.com/AniviaFlome/crescent.git && cd crescent
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e . rapidocr-onnxruntime==1.4.4 onnxruntime opencv-python-headless
python -m crescent
```

See [install.md](docs/install.md) for build steps, optional extras, screenshots,
and the full [CLI reference](docs/install.md#cli-reference).

## Documentation

- [Installation and CLI](docs/install.md)
- [Wayland and capture](docs/wayland.md)
- [Text hooks](docs/hooks.md)
- [Offline models and dictionaries](docs/offline.md)
- [Troubleshooting and privacy](docs/troubleshooting.md)
- [Translator plugins](docs/plugins.md)
- [Performance benchmarks](docs/performance.md)
- [Release verification](docs/release-0.2.0.md)
- [Changelog](CHANGELOG.md)

## Quick usage

- **First run:** the setup wizard configures capture, languages, translation,
  and hotkeys.
- **Shortcuts:** `F7` pick region · `F8` OCR/trigger · `F9` pause · `F10`
  overlay · `Ctrl+K` command palette.
- **Wayland hotkeys:** bind `crescent --trigger`, `--ocr-once`, `--toggle-pause`,
  or `--toggle-overlay` in your compositor. See [wayland.md](docs/wayland.md).
- **Hooks:** configure `Profiles → Game & hooks` or launch native games with
  `crescent --launch-hook -- <command>`. See [hooks.md](docs/hooks.md).
- **Local use:** local providers and OCR work offline; download JMdict,
  Yomitan, Argos, and Piper models from Settings. See [offline.md](docs/offline.md).
- **Diagnostics:** `crescent --help-engines` prints engine availability; no
  telemetry is collected.

## License

GPL-3.0-only. See [LICENSE](LICENSE) and [CHANGELOG.md](CHANGELOG.md).
