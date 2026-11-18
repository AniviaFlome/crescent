# Crescent — Linux LunaTranslator alternative (OCR-first MVP)

Python + PySide6 game translator. Works for Steam Proton / emulator / native
via screen OCR. No presets, generic profiles.

## Stack

- `Python 3.11–3.12 + PySide6` (system is 3.14 — use `nix develop` for 3.12)
- UI: `Qt Quick / QML` (PySide6, Basic style) with a Catppuccin design system —
  four flavors + 14 accents, custom components, command palette
- Capture: `xdg-desktop-portal ScreenCast` (compositor-agnostic, niri/Hyprland/Sway/KDE/GNOME) + `mss` XWayland fallback + `grim` helper
- OCR: `RapidOCR-ONNX` primary. Speed-tuned Luna-style: detector capped at a
  960px long side, onnxruntime on a few capped threads (the spinning pool
  loses to contention past ~4 cores), no 2x upscale or PNG roundtrips,
  change-gated capture plus a text-similarity gate so jittery OCR doesn't
  retranslate. Recognition model is automatic by source language: a
  multilingual PP-OCRv5 model (downloaded once to the XDG cache) covers
  Japanese/Chinese and reads kana the bundled model drops; a dedicated
  korean model reads hangul (nothing else in the family does); a PP-OCRv5
  English model restores word spaces for Latin scripts, with wide-line
  splitting + stitching. High-precision tiers are one dropdown away:
  `v6-small` (fast, slightly sharper), `v6-medium` (best accuracy, ~2x
  slower), `v5-server`. All measured on VN lines before wiring in.
  Online OCR engines (`ocrspace`, `gvision`) exist for stubborn cases the
  local models cannot read — every capture is a network round trip, so
  pair them with manual OCR or a slow interval. GPU inference is opt-in
  (`ocr_use_cuda`: needs onnxruntime-gpu + NVIDIA, auto-degrades to CPU;
  the diagnostics row shows the active onnxruntime provider)
  (`MangaOCR` fallback stays opt-in: the pip `ocr` extra includes it,
  `nix build .#with-manga` for nix).
  knobs: `ocr_engine`, `ocr_cls_enabled`, `ocr_rec_model`
  (auto/v5/v5-server/v6-small/v6-medium/english/korean/bundled/path),
  `ocr_max_side`, `ocr_det_limit`, `ocr_threads`, `ocr_reuse_threshold`
  (all in OCR settings).
- OCR trigger (Luna parity): `periodic` polls `interval_ms`; `image_update`
  polls `fast_tick_ms` and only OCRs once frames settle (similarity above
  `image_stability_threshold`) and differ from the last OCR'd frame (`image_consistency_threshold`).
  Needs a pinned portal source; otherwise it falls back to periodic.
- Translate: pluggable `google-free / deepl / ollama-milmmt / ollama-generic` with chain fallback
- Ollama is **background-only**: app never installs/pulls/starts models. It only calls `http://127.0.0.1:11434`.
- Overlay: on Wayland a GTK3 + `gtk-layer-shell` surface (`layer=overlay`,
  click-through, bottom-anchored) renders above fullscreen games with **no
  compositor config**; X11 or a missing layer-shell falls back to a frameless
  always-on-top Qt window

## Quick start (NixOS)

Package (stable nixpkgs pin, binary-cached — no source builds):

```bash
./scripts/build.sh           # nix build, capped at 2 cores / 2 jobs
./result/bin/crescent --help-engines
./result/bin/crescent --ui-smoke          # load the QML UI offscreen (CI)
nix run .#default            # launch the GUI

nix build .#checks.x86_64-linux.default   # runs pytest in the sandbox
nix build .#with-manga                    # adds MangaOCR (torch)
```

`scripts/build.sh` keeps the build off 100% CPU (`--option cores 2
--option max-jobs 2`). Override with `CRESCENT_CORES` / `CRESCENT_JOBS`,
or call `nix build` yourself with those flags.

Dev shell (pip wheels, editable):

```bash
nix develop
python -m pytest tests/ -q
python -m crescent --help
python -m crescent
```

The package pins `nixpkgs-stable` (nixos-25.11) because unstable's PySide6
would compile qtwebengine from source. The dev shell stays on unstable.

Without nix (Arch/Ubuntu/Fedora):

```bash
pipx install -e .
# or
pip install -e . --user
python -m crescent
```

## Ollama (user-managed)

```bash
ollama serve &
ollama pull <your-milmmt-gguf-tag>
# or: ollama create milmmt-46-1b -f Modelfile
curl http://127.0.0.1:11434/api/tags
```

In Crescent settings set `Ollama host` + `model`. App shows
`daemon down` / `model not found` errors only — it never runs install commands.

## Capture modes (all three)

1. Fixed region + auto-poll (drag once, polls 300–800ms, hash-diff handles typewriter)
2. Manual hotkey single-shot
3. Auto-detect textbox (largest horizontal contour, fallback to manual)

On Wayland **Pick region** uses `slurp`: the compositor draws the selection
overlay itself, so there is no window to tile and no compositor config. X11
(or a missing `slurp`) falls back to the in-process Qt rubber-band picker.

## Profiles

`~/.config/crescent/profiles/*.json` — generic `{x,y,w,h,src,dst,interval}`.
No game presets shipped. Empty `src_lang` / `dst_lang` / `interval_ms` /
`ocr_auto_mode` / `fast_tick_ms` inherit the global setting; overlay anchor and
offsets can be overridden per profile.

## User interface

The whole UI is Qt Quick/QML in `src/crescent/ui/qml/`, driven by a single
`AppController` QObject (`ui/controller.py`). Capture, OCR and translation run
on a worker thread (`ui/worker.py`), so the window never freezes.

- **Live** — a reading-first translation workspace with persistent profile,
  region and capture controls; selectable, untruncated source/translation;
  capture preview, pipeline status, recent lines and a compact first-run guide.
  Clipboard, file and multi-region actions live in the region toolbar menu.
- **Profiles** — master/detail CRUD, region picker, languages, interval,
  overlay anchor/offset, test capture.
- **History** — search, provider/session filters, CSV/JSON export, reading pane
  with copy/re-translate.
- **Settings** — General, Capture, OCR, Translation, Overlay, Hotkeys,
  Advanced, About. Changes remain drafts until **Save settings**; **Revert**
  restores the saved configuration. Theme changes preview immediately.
  Profile overrides have their own Save action.
- **Diagnostics** — capabilities, per-stage self-test, provider checks, copyable
  report.
- **Theme** — Catppuccin Mocha (default), Macchiato, Frappé, Latte or System;
  14 accent colors. Flat surfaces, 1px borders, no shadows.
- **Shortcuts** — `F7` pick region, `F8` OCR once, `F9` pause/resume,
  `F10` show/hide overlay, `Ctrl+K` command palette. Pausing hides the
  overlay; toggle it back with the Live-page button, `F10`, or the palette.

Clipboard and file translation use the background worker, keeping the UI
responsive during provider requests. Pausing or changing configuration drops
obsolete results; canceled file jobs leave existing output intact unless the
atomic output replacement has already completed. Closing during a network call
hides the UI normally, but the process can remain alive until that call returns.

`--ui-smoke` loads and settles the QML tree offscreen and fails on any QML warning;
it runs in CI and in the nix check. The UI tests also resize every page, click
navigation/capture controls, and exercise long translations and theme switching. The nix package and the AppImage both ship the QML
modules (Basic style only) and the SVG icon set.

## Layout

```
src/crescent/
  config.py history.py frame_gate.py hotkeys.py session.py textutils.py
  pipeline.py                      shared capture -> OCR -> translate
  capture/portal.py capture/fallback.py capture/region.py capture/screenshot.py
  ocr/preprocess.py ocr/rapid.py ocr/manga.py ocr/pipeline.py
  translate/base.py translate/google.py translate/deepl.py translate/ollama.py translate/chain.py
  ui/app.py ui/controller.py ui/worker.py ui/models.py ui/editors.py
  ui/theme.py ui/icons.py ui/qml/ (Main.qml, components/, pages/, settings/)
  ui/assets/icons/*.svg
  ui/overlay.py ui/overlay_layer.py ui/selector.py
  hook/ (experimental, optional)
```

## Global hotkey

Wayland has no key grab, so there are two supported paths:

1. **Compositor bind (recommended, no dialog).** `--ocr-once` runs one
   capture -> OCR -> translate pass headlessly and prints/notifies the
   result:

   ```nix
   # niri config.kdl
   binds {
       Mod+Shift+T { spawn "crescent" "--ocr-once"; }
   }
   ```

2. **Portal GlobalShortcuts (opt-in).** Set `global_hotkey: true` in
   `~/.config/crescent/config.json`; the compositor asks once to confirm
   the binding (default trigger `F8`).

Inside the app, `F8` still works while the window has focus.

## Translation context

The last 5 source lines are kept and sent to LLM translators
(`ollama-milmmt`, `ollama-generic`) as context for pronoun/honorific
continuity. Google/DeepL ignore it (their APIs are single-sentence).

## Textractor-style hook (experimental)

`src/crescent/hook/` — Frida attach-only backend for the Proton Unity build:
`il2cpp_string_new` / `mono_string_new` agents plus a UTF-16LE scanner
fallback. Nothing is validated against the live game yet; OCR stays the
supported v1 path. Needs the `hook` extra (`pip install -e '.[hook]'`), then
`python -m crescent --hook-list`.

Injection-free fallback: `python -m crescent --hook-scan PID` reads UTF-16LE
strings straight from `/proc/PID/mem` (no Frida, no game patches). Note
Linux yama `ptrace_scope=1` only permits reading **descendant** processes:
launch the game from Crescent, or relax with
`sudo sysctl -w kernel.yama.ptrace_scope=0`.

TTS / Anki / in-game embed remain out of scope for v1 by design
(OCR + translate overlay MVP).

## Benchmarks

`scripts/benchmark.py` measures what the tests only budget — OCR quality
and speed per recognition model, and live translation provider behavior.
It reports, it does not pass/fail:

```console
$ nix develop -c .venv/bin/python scripts/benchmark.py            # OCR, offline
$ nix develop -c .venv/bin/python scripts/benchmark.py --download  # fetch missing presets
$ nix develop -c .venv/bin/python scripts/benchmark.py --full-pipeline
$ nix develop -c .venv/bin/python scripts/benchmark.py --translate  # network
```

- **OCR**: every rec-model preset (bundled through v6-medium, korean,
  english) on rendered VN lines (JP/KO/EN, dark textbox + white-text-with-
  outline styles) — char similarity, 1−CER, exact rate, confidence, plus
  cold load and warm det/rec latency. `--models`/`--sets`/`--runs` narrow
  it; `--full-pipeline` measures the real product path (detect → portal
  crop → pipeline, including the slow MangaOCR fallback on languages the
  bundled model cannot read).
- **Translation** (`--translate`): keyless providers (google, bing,
  mymemory, lingva; deepl joins when keyed) on JP→EN / EN→TR / KO→EN
  reference pairs — success rate, latency, chrF. Live endpoint state is
  data: a 429 from google today is a row, not an error.
- `--json out.json` keeps every per-line read and sample for diffing.

An offline smoke (`tests/test_benchmark_script.py`) pins the script's
bundled-model path so the harness itself cannot rot silently.

## AppImage notes

Capture order is session-aware: on Wayland `portal -> grim -> screenshot
portal -> mss`; on X11 `mss -> screenshot portal` (grim would capture the
host Wayland screen from an XWayland process).

`dist/Crescent-x86_64.AppImage` is self-contained: it
bundles CPython 3.12 (stdlib + `libpython3.12.so` + glibc loader/libc),
Qt6, RapidOCR, MangaOCR, onnxruntime and CPU torch. `usr/bin/crescent`
execs the bundled loader with `--library-path` and rewrites rpaths to
`$ORIGIN`-relative paths, so no host Python and no `/nix/store` paths are
needed at runtime. `QT_QPA_PLATFORM` defaults to `wayland;xcb`.

The image ships **RapidOCR only** (primary engine) to stay small: the
MangaOCR fallback needs torch + transformers (~700MB). Build with
`WITH_MANGA=1 bash scripts/build-appimage.sh` to include it. Dead Qt
modules (WebEngine, 3D, Charts, Multimedia, Pdf, Sql, ...) are pruned
automatically, but **Qt Quick/QML is kept** (QtQuick core, Controls.Basic,
Layouts, Window, Effects, renderers plugin) because the UI is QML. The
duplicate non-headless OpenCV wheel is pruned too. Ollama stays external:
start `ollama serve` yourself and set host/model in Settings. Portal capture
needs `PyGObject+GStreamer` on the host; otherwise `grim`/`mss` fallback is
used.

The AppImage bundles Qt only, not GTK3/`gtk-layer-shell`, so on Wayland it
falls back to the Qt overlay window. The layer-shell overlay (above
fullscreen, click-through, no compositor config) comes with the nix package
and the `nix develop` shell.
