# Crescent

Linux-native, Game translator for Steam Proton, and
native Linux games.

## Install

### Flatpak

Download `Crescent-x86_64.flatpak` from [Releases](https://github.com/AniviaFlome/crescent/releases):

```bash
flatpak install --user --noninteractive --bundle Crescent-x86_64.flatpak
flatpak run io.github.aniviaflome.Crescent
```

### AppImage & standalone binary

Download `Crescent-x86_64.AppImage` or `crescent-linux-x86_64` from [Releases](https://github.com/AniviaFlome/crescent/releases):

```bash
chmod +x Crescent-x86_64.AppImage && ./Crescent-x86_64.AppImage
# or
chmod +x crescent-linux-x86_64 && ./crescent-linux-x86_64
```

### Nix

Try it without installing:

```bash
nix run github:AniviaFlome/crescent
```

Or install declaratively from a flake input using its overlay (`overlays.default` or `overlays.crescent`, which builds against your consuming `nixpkgs` to reuse its Python/Qt/OpenCV stack; the flake's own `packages` and `checks` use the pinned binary-cached `nixpkgs-stable` set):

```nix
# flake.nix
inputs.crescent.url = "github:AniviaFlome/crescent";

# NixOS configuration
nixpkgs.overlays = [ inputs.crescent.overlays.default ]; # or overlays.crescent
environment.systemPackages = [ pkgs.crescent ];
```

The overlay also exposes `pkgs.crescent-with-cuda`, `pkgs.crescent-full`, and `pkgs.crescent-lunabridge`, and supports custom combinations via `.override` (for example `pkgs.crescent.override { cudaSupport = true; withDict = true; }`). `pkgs.crescent` / `.#default` builds from the latest pinned GitHub Release.

#### Variants

| Flake package | Override flag(s) | What it adds |
| --- | --- | --- |
| `default` / `crescent` | *(none)* | Core: Qt Widgets UI, RapidOCR + CPU `onnxruntime`, Wayland portal/PipeWire + GTK layer-shell overlay, `grim`/`slurp`/`wl-clipboard`, `espeak-ng`/`speechd`, `libcrescent_hook.so`, LunaBridge |
| `with-cuda` | `cudaSupport = true` | GPU-accelerated `onnxruntime-gpu` + CUDA runtime libs (`x86_64-linux`) |
| `with-manga` | `withManga = true` | `manga-ocr` + `torch` (vertical/manga OCR) |
| `with-tesseract` | `withTesseract = true` | `tesseract` OCR backend |
| `with-hook` | `withHook = true` | `frida-python` (Frida text-hooking backend) |
| `with-argos` | `withArgos = true` | `argostranslate` (offline neural translation) |
| `with-dict` | `withDict = true` | `fugashi` + `unidic-lite` (Japanese tokenizer & furigana) |
| `with-tts` | `withTts = true` | `edge-tts` (online neural TTS) |
| `full` | All 7 flags `= true` | Everything above combined |
| `lunabridge` | *(standalone)* | Just the Windows `crescent-lunabridge32.exe` / `64.exe` bridge executables |

Example: `nix run github:AniviaFlome/crescent#with-cuda` or `nix build .#full`.

### From source

```bash
git clone https://github.com/AniviaFlome/crescent.git && cd crescent
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e . rapidocr-onnxruntime==1.4.4 onnxruntime opencv-python-headless
python -m crescent
```

## Quick usage

- **First run:** the setup wizard configures capture, languages, translation,
  and hotkeys.
- **Shortcuts:** `F7` pick region · `F8` OCR/trigger · `F9` pause · `F10`
  overlay · `Ctrl+K` command palette.
- **Wayland hotkeys:** bind `crescent --trigger`, `--ocr-once`, `--toggle-pause`,
  or `--toggle-overlay` in your compositor.
- **Hooks:** configure `Profiles → Game & hooks` or launch native games with
  `crescent --launch-hook -- <command>`.
- **Local use:** local providers and OCR work offline; download JMdict,
  Yomitan, Argos, and Piper models from Settings.
- **Diagnostics:** `crescent --help-engines` prints engine availability; no
  telemetry is collected.

## License

GPL-3.0-only. See [LICENSE](LICENSE) and [CHANGELOG.md](CHANGELOG.md).
