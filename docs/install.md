# Installing Crescent 0.2.0

Crescent is a Linux-native, OCR-first game translator for Steam Proton, Wine,
emulators, and native Linux games. This guide covers the three official
artifacts, the **Flatpak flagship**, the full **Nix** package/flake, and the
portable **Crescent Lite AppImage**, plus building and running from source.

All artifacts share the same RapidOCR + Qt Quick core, bundled fonts, compiled
translations (English + Turkish), desktop entry, AppStream metadata, native
`LD_PRELOAD` hook library, and bundled LunaBridge Windows bridge executables.
The important differences are capture, overlay, and which optional stacks are
included by default.

## Capability matrix

| Capability | Flatpak flagship | Nix full (`.#full`, or variants) | Crescent Lite AppImage |
| --- | --- | --- | --- |
| Wayland capture | **Yes**: xdg-desktop-portal ScreenCast/PipeWire pinned window or monitor, plus Screenshot portal fallback | **Default + full**: portal/PipeWire plus `grim`/`slurp` and X11 `mss` | **No xdg-desktop-portal ScreenCast/PipeWire**: X11 `mss` or wlroots Wayland `grim`/`slurp` only |
| Click-through overlay | **Yes**: GTK3 + `gtk-layer-shell` (with frameless Qt fallback) | **Default + full**: GTK3 + `gtk-layer-shell` (with frameless Qt fallback) | **No GTK layer-shell**: frameless always-on-top Qt fallback only |
| OCR core | RapidOCR CPU (ONNX Runtime + OpenCV headless) | RapidOCR CPU (ONNX Runtime + OpenCV), optionally CUDA in `.#with-cuda`/`.#full` | RapidOCR CPU only; no CUDA, PyTorch, MangaOCR, or Tesseract |
| Optional OCR | Heavy extras are on-demand/rebuild only (MangaOCR, Tesseract not in base image) | `#with-manga`, `#with-tesseract`, `#with-cuda`, combined by `#full` | `WITH_MANGA=1` at build time only (still CPU); no Tesseract/CUDA |
| Translation providers | Built-in online providers + local Ollama/OpenAI-compatible/LibreTranslate endpoints; Argos not in base image | Default online + local; `#with-argos`/`#full` adds Argos Translate offline provider | Built-in online + local; Argos only with `WITH_ARGOS=1` at build time |
| Offline dictionary | JMdict/EDICT download + Yomitan ZIP import + online Jisho fallback; tokenizer optional | Same; `#with-dict`/`#full` adds `fugashi` + `unidic-lite` Japanese tokenizer/furigana | Same; `WITH_DICT=1` at build time adds `fugashi` + `unidic-lite` |
| TTS | Offline engine binaries are not bundled in the base image; optional online `edge-tts` not bundled | Default includes `espeak-ng`, `speech-dispatcher` (`spd-say`), and Piper; `#with-tts`/`#full` adds online `edge-tts` | No bundled TTS runtimes; optional `edge-tts` with `WITH_TTS=1` at build time |
| Text hooks | Bundles `libcrescent_hook.so` + LunaBridge exes; **sandbox cannot inspect host games** — use the host hook helper via `flatpak-spawn --host`, or a host/Nix install for full native/Wine hooking | Default bundles preload hook + LunaBridge; `#with-hook`/`#full` adds Frida. Full host `/proc`, Wine/Proton prefixes, and hooks work natively | Bundles preload hook + LunaBridge; native LD_PRELOAD and Wine bridge work with host Wine; no Frida |
| Compiled UI translations | Yes | Yes | Yes |
| GPU/RHI Qt Quick rendering | Yes (software fallback/override) | Yes (software fallback/override) | Yes (software fallback/override) |
| Architecture | x86_64 Flatpak bundle | `x86_64-linux`, `aarch64-linux` | x86_64 AppImage |

> **Crescent Lite limits (intentional):** portable CPU-only artifact with
> RapidOCR + Qt Quick, compiled translations, native preload hook, and bundled
> `crescent-lunabridge32/64.exe`. It is **X11/grim/wlroots-only**: capture uses
> X11 `mss` or wlroots Wayland `grim`/`slurp` and there is **no
> xdg-desktop-portal ScreenCast/PipeWire capture**; the overlay is the frameless
> Qt fallback with **no GTK layer-shell click-through overlay**. It also omits
> CUDA/PyTorch/MangaOCR, Argos offline models, the `fugashi` tokenizer, and
> `edge-tts` by default. Use the Flatpak or Nix package for portal capture and
> GTK layer-shell.

## Flatpak flagship (recommended on Wayland)

The Flatpak app id is `io.github.aniviaflome.Crescent`. It targets
`org.gnome.Platform` / `org.gnome.Sdk` version **48** and bundles PySide6/Qt QML,
PyGObject/pycairo, GTK layer-shell, GStreamer/PipeWire (with `pipewiresrc`),
RapidOCR/ONNXRuntime/OpenCV CPU, compiled translations, the preload hook
library, LunaBridge executables, the host hook helper, the desktop entry, and
AppStream metadata.

### Install the release bundle

Download `Crescent-x86_64.flatpak` and `SHA256SUMS.flatpak.txt` (or the combined
`SHA256SUMS`) from [Releases](https://github.com/AniviaFlome/crescent/releases):

```bash
# If the GNOME 48 runtime is not installed yet:
flatpak remote-add --if-not-exists --user flathub \
  https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user -y flathub org.gnome.Platform//48 org.gnome.Sdk//48

sha256sum -c SHA256SUMS.flatpak.txt
flatpak install --user --noninteractive --bundle Crescent-x86_64.flatpak
flatpak run io.github.aniviaflome.Crescent
```

The manifest grants network, Wayland/X11, PulseAudio, DRM, home filesystem
access, PipeWire, desktop portals (ScreenCast/Screenshot/GlobalShortcuts), the
host Flatpak portal/`flatpak-spawn`, and notifications. Heavy optional stacks
(MangaOCR/Torch, Argos, fugashi/unidic-lite, edge-tts, Frida, Tesseract) are
intentionally **not** in the OCR-first base image; use the Nix package/flake
variants for those, or rebuild a local Flatpak with added modules.

### Build and test the Flatpak

Requires `flatpak` and `flatpak-builder` (the helper modes `--check-manifest`,
`--checksum`, and `--help` do not). From the repo root, inside `nix develop` or
on a normal Linux host:

```bash
bash scripts/build-flatpak.sh --check-manifest   # validate manifest + helper
bash scripts/build-flatpak.sh                    # build dist/Crescent-x86_64.flatpak
bash scripts/build-flatpak.sh --smoke dist/Crescent-x86_64.flatpak
bash scripts/build-flatpak.sh --checksum dist/Crescent-x86_64.flatpak
bash scripts/build-flatpak.sh --install dist/Crescent-x86_64.flatpak
```

Environment overrides: `ARCH` (default `x86_64`), `CRESCENT_DIST_DIR` (default
`dist`), `CRESCENT_FLATPAK_BUNDLE`, `CRESCENT_FLATPAK_MANIFEST`,
`CRESCENT_LUNABRIDGE_DIR` (prebuilt bridge `.exe` directory), and
`CRESCENT_BUILD_ID`. Smoke mode installs the bundle for the user and runs
`--version`, `--help-engines`, and offscreen `--ui-smoke`.

### Flatpak hooking

The sandbox cannot see host game processes or host Wine/Proton prefixes. For
native/Wine hooks use the bundled host helper or run Crescent on the host
(Nix `#with-hook`/`#full` recommended); see [hooks.md](hooks.md) for setup,
commands, and host fallback guidance. Inside the Flatpak, OCR-first capture,
translation, dictionaries, and overlay work normally.

## Nix / NixOS (full feature set)

The flake exposes packages for `x86_64-linux` and `aarch64-linux`. The default
package is the core build; optional stacks are flake variants:

```bash
nix run github:AniviaFlome/crescent
nix profile install github:AniviaFlome/crescent

# Variants
nix profile install github:AniviaFlome/crescent#with-cuda
nix profile install github:AniviaFlome/crescent#with-manga
nix profile install github:AniviaFlome/crescent#with-tesseract
nix profile install github:AniviaFlome/crescent#with-hook    # Frida
nix profile install github:AniviaFlome/crescent#with-argos   # Argos offline
nix profile install github:AniviaFlome/crescent#with-dict    # fugashi/unidic-lite
nix profile install github:AniviaFlome/crescent#with-tts     # edge-tts
nix profile install github:AniviaFlome/crescent#full         # every optional stack
```

Or combine overrides directly:

```bash
nix build .#packages.default.override {
  cudaSupport = true;
  withManga = true;
  withTesseract = true;
  withHook = true;
  withArgos = true;
  withDict = true;
  withTts = true;
}
```

The **default** Nix package includes portal/GStreamer capture, GTK layer-shell,
RapidOCR, bundled LunaBridge executables, compiled translations, and offline
TTS runtime binaries (`espeak-ng`, `speech-dispatcher`/`spd-say`, and Piper).
The **`#full`** variant combines CUDA (`cudaSupport`), MangaOCR, Tesseract,
Frida, Argos Translate, the Japanese tokenizer, and online `edge-tts`. CUDA
packages come from `nixpkgs-stable` with `cache.nixos-cuda.org` configured in
the flake; package builds pin stable nixpkgs while the dev shell uses unstable.

Local builds in this repository are CPU-capped to two cores/jobs through
`scripts/build.sh` (override with `CRESCENT_CORES` / `CRESCENT_JOBS`):

```bash
./scripts/build.sh              # nix build .#default
./scripts/build.sh full         # nix build .#full
nix build .#checks.x86_64-linux.default   # pytest inside the Nix sandbox
./result/bin/crescent --ui-smoke
./result/bin/crescent --help-engines
```

Flakes only see tracked files plus dirty modifications; `git add` new files
before building.

## Crescent Lite AppImage (portable, x86_64)

Download `Crescent-Lite-x86_64.AppImage` and its `SHA256SUMS.txt` (or combined
`SHA256SUMS`) from
[Releases](https://github.com/AniviaFlome/crescent/releases):

```bash
sha256sum -c SHA256SUMS.txt
chmod +x Crescent-Lite-x86_64.AppImage
./Crescent-Lite-x86_64.AppImage
```

The bundle is self-contained (bundled CPython 3.12, Qt Quick/QML, RapidOCR,
compiled translations, desktop metadata, preload hook library, and
`crescent-lunabridge32/64.exe`). It deliberately strips the portal/layer-shell
GTK/GStreamer bindings and GPU blobs. See the capability matrix and limits
above.

### Build the Lite AppImage

Build inside `nix develop` with `linuxdeploy` and
`linuxdeploy-plugin-appimage` on `PATH` (the dev shell provides `linuxdeploy`;
see `.github/workflows/release.yml` for the AppImage plugin download):

```bash
bash scripts/build-appimage.sh
# → dist/Crescent-Lite-x86_64.AppImage
```

Optional build flags are environment variables, all off by default:

| Variable | Effect |
| --- | --- |
| `WITH_MANGA=1` | Include CPU PyTorch + MangaOCR (`.[ocr]`) |
| `WITH_ARGOS=1` | Include Argos Translate runtime (models still installed on demand) |
| `WITH_DICT=1` | Include `fugashi` + `unidic-lite` tokenizer |
| `WITH_TTS=1` | Include optional online `edge-tts` |
| `SKIP_PIP=1` | Reuse the existing `dist/AppDir` Python tree (re-stage files only) |
| `CRESCENT_LUNABRIDGE_DIR` | Directory containing prebuilt bridge `.exe` files |

The wrapper sets `CRESCENT_ARTIFACT=Crescent Lite`, exposes `CRESCENT_BUILD_ID`,
`CRESCENT_HOOK_PRELOAD_LIB`, and `CRESCENT_LUNABRIDGE_DIR`, and defaults
`QT_QPA_PLATFORM` to `wayland;xcb`.

## From source (Python 3.11–3.12)

The project requires Python 3.11 or 3.12 (system Python 3.14 is unsupported).
On NixOS use the dev shell (`nix develop`, which also wires PyGObject and
GStreamer typelibs); launch through `./scripts/run.sh`, which runs the venv
Python inside the dev shell (falling back to `python3 -m crescent` without
Nix):

```bash
git clone https://github.com/AniviaFlome/crescent.git && cd crescent
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e . rapidocr-onnxruntime==1.4.4 onnxruntime opencv-python-headless
pip install --no-deps --upgrade --force-reinstall 'opencv-python-headless>=4.8'
python -m crescent
```

Optional extras from `pyproject.toml`:

| Extra | Adds |
| --- | --- |
| `ocr` | RapidOCR, ONNX Runtime, MangaOCR, filelock/fsspec |
| `portal` | `PyGObject`, `pycairo`, `dbus-next` (portal capture/overlay) |
| `hook` | `frida` |
| `argos` | `argostranslate` offline provider |
| `dict` | `fugashi`, `unidic-lite` Japanese tokenizer/furigana |
| `tts` / `edge-tts` | optional online `edge-tts` |
| `dev` | `pytest`, `ruff`, `PyYAML` |

Example: `pip install -e '.[portal,argos,dict,tts]'`.

Development helpers:

```bash
./scripts/run.sh --ui-smoke          # real QML tree offscreen; any warning fails
./scripts/run.sh --help-engines      # OCR/translator/argos/dictionary/portal/hook diagnostics
./scripts/run.sh --ocr-once          # one-shot headless capture→OCR→translate
nix develop -c .venv/bin/python -m pytest tests/ -q
nix develop -c .venv/bin/ruff check src tests scripts
```

The pytest default selection excludes `slow` and `benchmark` markers; run the
slow benchmark smoke with `nix develop -c .venv/bin/python -m pytest -m slow
tests/test_benchmark_script.py -q`. See [performance.md](performance.md).

## First run

A fresh profile opens the **five-step setup wizard** (Capabilities, Capture
source, Languages, Test translation, Hotkeys). It is skippable and resumable,
and Settings → Advanced → Open setup wizard reopens it. After setup:

1. Pick a capture region or pin a window/monitor (Profiles → Capture & Region,
   or Console → **Pick region** / More actions → **Pin window…**).
2. Choose source/target languages and configure a translation provider in
   Settings → Translation.
3. Press **Start translating** (default trigger mode: `analysis`), or bind
   `--trigger`/`--ocr-once` in your compositor; see [wayland.md](wayland.md).
4. For Windows/Proton games you can also attach a text hook; see
   [hooks.md](hooks.md). For local/offline operation see [offline.md](offline.md).

## Screenshots

Current offscreen renders at the default 1180×780 window (Graphite theme, fresh
profile, onboarding dismissed):

| Console | Profiles |
| --- | --- |
| ![Console](screenshots/console.png) | ![Profiles](screenshots/profiles.png) |

| History | Settings | Diagnostics |
| --- | --- | --- |
| ![History](screenshots/history.png) | ![Settings](screenshots/settings.png) | ![Diagnostics](screenshots/diagnostics.png) |

## CLI reference

`crescent --help` lists the public options; every option from
`src/crescent/__main__.py` is listed here. `--launch-hook` is handled before
argument parsing so it can sit before a game command (including `%command%` in
Steam launch options).

| Flag | Description |
| --- | --- |
| `-h`, `--help` | Show argument help. |
| `--version` | Print the package version and exit. |
| `--help-engines` | Print OCR/translator/Argos/dictionary/portal/hook-setup availability; on Flatpak also prints sandbox capability, host-helper readiness, and Nix fallback guidance. |
| `--hook-list` | List attachable Proton and native processes: `pid`, `kind`, engine hint, name, Wine prefix. |
| `--hook-attach TARGET` | Headless CLI texthooker; `TARGET` is a PID or process name. Prints selected thread lines. |
| `--hook-backend NAME` | Backend for `--hook-attach`: `auto`, `lunahook`, `textractor`, `frida`, `ldpreload`, `cdp`, `procmem` (default `auto`). |
| `--hook-code CODE` | Insert an H/R/E hook code in `--hook-attach` mode (repeatable). |
| `--hook-json` | Emit JSON lines (`thread_id`, `name`, `hook_code`, `text`) in `--hook-attach` mode. |
| `--launch-hook ...` | Launch a native command with the `LD_PRELOAD` hook; e.g. `crescent --launch-hook -- ./game` or Steam `crescent --launch-hook %command%`. Wakes a running GUI listener first; NW.js/Electron commands get `--remote-debugging-port=9222` for CDP. |
| `--hook-scan PID` | One-shot read-only `/proc/PID/mem` UTF-16LE text scan (no injection); prints up to 20 hits and `hits=N`. |
| `--ocr-once` | One-shot OCR+translate: sends to the running GUI if present, else runs standalone headless and prints source/translation (plus `notify-send` when available). |
| `--trigger` | Trigger capture/settle on the running GUI (compositor keybind); falls back to headless `--ocr-once` if no GUI is running. |
| `--toggle-pause` | Pause or resume the running GUI (fails with exit code 1 if no GUI). |
| `--toggle-overlay` | Show or hide the running overlay (fails with exit code 1 if no GUI). |
| `--headless` | With `--ocr-once`/`--trigger`, force a standalone headless pass even when a GUI is running. |
| `--ui-smoke` | Load the real QML UI offscreen and exit; any QML warning fails (CI). Set `QT_QPA_PLATFORM=offscreen`, `QT_QUICK_BACKEND=software`, `QML_DISABLE_DISK_CACHE=1` for deterministic headless use. |
| `--engine-stdio` | Run the translation engine as the v1 JSON-lines protocol on stdin/stdout (frontend hedge; enforces no pixel data on the wire). |
| `--ui-shot PATH` | Developer/CI: offscreen screenshot to `PATH` (hidden from `--help`). |
| `--ui-dump` | Developer/CI: print named QML item geometry and exit (hidden). |
| `--ui-page N` | With `--ui-shot`/`--ui-dump`, select main page 0–4 (Console, Profiles, History, Settings, Diagnostics). |
| `--ui-settings-page M` | With `--ui-page 3`, select Settings category 0–7 (General, Capture, OCR, Translation, Overlay, Hotkeys, Advanced, About). |

Related scripts: `scripts/run.sh` (dev launcher), `scripts/build.sh` (Nix build),
`scripts/build-translations.sh` (compile `.ts` → `.qm`), `scripts/benchmark.py`,
`scripts/soak_test.py`, `scripts/build-flatpak.sh`, and
`scripts/build-appimage.sh`. See [troubleshooting.md](troubleshooting.md) for
diagnostics, privacy/network behavior, and common failures.
