# Installing Crescent

Crescent runs on Wayland and X11 as a Flatpak, Nix package, or Python
source install.

## Capability matrix

| Capability | Flatpak flagship | Nix full |
| --- | --- | --- |
| Wayland capture | Yes: xdg-desktop-portal ScreenCast + PipeWire, Screenshot fallback | Portal + PipeWire, grim/slurp, X11 mss |
| Overlay | GTK3 + gtk-layer-shell, Qt fallback | GTK3 + gtk-layer-shell, Qt fallback |
| OCR | RapidOCR CPU | RapidOCR CPU; CUDA via `#with-cuda` |
| Optional OCR | Rebuild only | `#with-manga`, `#with-tesseract` |
| Translation | Online, Ollama, OpenAI-compatible, LibreTranslate | Adds Argos via `#with-argos` |
| Dictionary | JMdict/EDICT, Yomitan, Jisho | Adds fugashi tokenizer via `#with-dict` |
| TTS | Online edge-tts optional | espeak-ng, speech-dispatcher, Piper; edge-tts via `#with-tts` |
| Hooks | Preload + LunaBridge; sandbox uses host helper | Preload + LunaBridge; Frida via `#with-hook` |
| Architecture | x86_64 | x86_64-linux, aarch64-linux |

## Flatpak

The Flatpak app id is `io.github.aniviaflome.Crescent` and targets
`org.gnome.Platform` / `org.gnome.Sdk` version **48**.

```bash
flatpak remote-add --if-not-exists --user flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user -y flathub org.gnome.Platform//48 org.gnome.Sdk//48
flatpak install --user --noninteractive --bundle Crescent-x86_64.flatpak
flatpak run io.github.aniviaflome.Crescent
```

The base image includes Qt/QML, PyGObject, GStreamer/PipeWire, GTK layer-shell,
RapidOCR CPU, compiled translations, the preload hook, LunaBridge, and the host
hook helper. Build with `bash scripts/build-flatpak.sh`; helper modes include
`--check-manifest`, `--smoke`, `--checksum`, and `--install`.
See [hooks.md](hooks.md) for Flatpak hooking.

## Nix

Try the default build without installing:

```bash
nix run github:AniviaFlome/crescent
```

For a declarative install, add Crescent as a flake input:

```nix
# flake.nix
{
  inputs.crescent.url = "github:AniviaFlome/crescent";
}
```

The flake exposes an overlay for `pkgs.crescent`. Enable it and add the
package to your NixOS or Home Manager configuration:

```nix
# NixOS (configuration.nix or a module)
{ inputs, pkgs, ... }:
{
  nixpkgs.overlays = [ inputs.crescent.overlays.default ];
  environment.systemPackages = [ pkgs.crescent ];
}

# Home Manager
{ inputs, pkgs, ... }:
{
  nixpkgs.overlays = [ inputs.crescent.overlays.default ];
  home.packages = [ pkgs.crescent ];
}
```

When using `nixosSystem` or `homeManagerConfiguration`, pass your flake
`inputs` through `specialArgs` (or reference the `crescent` output directly)
so `inputs` is available in modules.

Variants can be built from the overlay with `pkgs.crescent.override`, for
example:

```nix
(pkgs.crescent.override { withHook = true; })
```

They are also package attributes under the flake (`with-cuda`, `with-manga`,
`with-tesseract`, `with-hook`, `with-argos`, `with-dict`, `with-tts`, and
`full`):

```nix
inputs.crescent.packages.${pkgs.stdenv.hostPlatform.system}.full
```

The default package includes portal capture, GTK layer-shell, RapidOCR,
LunaBridge, translations, espeak-ng, speech-dispatcher, and Piper.

```bash
./scripts/build.sh
./scripts/build.sh full
nix build .#checks.x86_64-linux.default
./result/bin/crescent --ui-smoke
./result/bin/crescent --help-engines
```

Add new files with `git add` before building; flakes ignore untracked files.

## From source

Crescent requires Python 3.11 or 3.12. On NixOS use `nix develop` and
`./scripts/run.sh`.

```bash
git clone https://github.com/AniviaFlome/crescent.git && cd crescent
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e . rapidocr-onnxruntime==1.4.4 onnxruntime opencv-python-headless
pip install --no-deps --upgrade --force-reinstall 'opencv-python-headless>=4.8'
python -m crescent
```

Optional extras from `pyproject.toml`: `ocr`, `portal`, `hook`, `argos`, `dict`,
`tts`, `edge-tts`, and `dev`.

```bash
./scripts/run.sh --ui-smoke
./scripts/run.sh --help-engines
./scripts/run.sh --ocr-once
nix develop -c .venv/bin/python -m pytest tests/ -q
nix develop -c .venv/bin/ruff check src tests scripts
```

## First run

The setup wizard configures capture, languages, test translation, and hotkeys.
Afterward:

1. Pick a region or pin a window in `Profiles → Capture & Region`.
2. Set languages and a translation provider in `Settings → Translation`.
3. Press **Start translating** or bind `--trigger`/`--ocr-once` in your
   compositor. See [wayland.md](wayland.md).
4. For text hooks see [hooks.md](hooks.md); for offline models see
   [offline.md](offline.md).

## Screenshots

| Console | Profiles |
| --- | --- |
| ![Console](screenshots/console.png) | ![Profiles](screenshots/profiles.png) |

| History | Settings | Diagnostics |
| --- | --- | --- |
| ![History](screenshots/history.png) | ![Settings](screenshots/settings.png) | ![Diagnostics](screenshots/diagnostics.png) |

## CLI reference

| Flag | Description |
| --- | --- |
| `-h`, `--help` | Show help. |
| `--version` | Print version. |
| `--help-engines` | Print OCR, translator, dictionary, portal, and hook availability. |
| `--hook-list` | List attachable Proton and native processes. |
| `--hook-attach TARGET` | Headless texthooker for a PID or process name. |
| `--hook-backend NAME` | Hook backend: `auto`, `lunahook`, `textractor`, `frida`, `ldpreload`, `cdp`, `procmem`. |
| `--hook-code CODE` | Add an H/R/E hook code in `--hook-attach` mode. |
| `--hook-json` | Emit JSON lines in `--hook-attach` mode. |
| `--launch-hook ...` | Launch a native command with the `LD_PRELOAD` hook. |
| `--hook-scan PID` | Read-only `/proc/PID/mem` UTF-16LE text scan. |
| `--ocr-once` | One-shot OCR and translation, sent to the GUI or run headless. |
| `--trigger` | Trigger capture on the running GUI. |
| `--toggle-pause` | Pause or resume the running GUI. |
| `--toggle-overlay` | Show or hide the running overlay. |
| `--headless` | Force a standalone headless pass for `--ocr-once`/`--trigger`. |
| `--ui-smoke` | Load the QML UI offscreen and fail on QML warnings. |
| `--engine-stdio` | Run the translation engine JSON-lines protocol on stdio. |
| `--ui-shot PATH` | Developer screenshot to `PATH`. |
| `--ui-dump` | Developer QML geometry dump. |
| `--ui-page N` | Select page 0–4 for `--ui-shot`/`--ui-dump`. |
| `--ui-settings-page M` | Select settings category 0–7 with `--ui-page 3`. |

Related scripts: `scripts/run.sh`, `scripts/build.sh`,
`scripts/build-translations.sh`, `scripts/benchmark.py`,
`scripts/soak_test.py`, and `scripts/build-flatpak.sh`. See
[troubleshooting.md](troubleshooting.md) for diagnostics and privacy details.
