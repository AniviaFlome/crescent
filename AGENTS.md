# Crescent — agent notes

Linux LunaTranslator alternative: screen-OCR game translator. Python + PySide6 (Qt Quick/QML UI), Nix packaging, GTK layer-shell overlay. Git repo on `main` — **commit before ending a session** (uncommitted work was once lost to a tree reset). Nix flakes see tracked files including dirty modifications, but **not** untracked files — `git add` new files or builds silently use stale code.

## Python environment (do not guess this)

- Requires Python 3.11–3.12; system python is 3.14 and **will fail** with missing `.so` errors. Always run inside the dev shell:
  `nix develop -c .venv/bin/python -m pytest tests/ -q`
- Never run `.venv/bin/python` directly (outside `nix develop`) — imports fail (`libzstd.so.1`, etc.).
- Single test file: `nix develop -c .venv/bin/python -m pytest tests/test_pipeline.py -q`

## Build / verify order

- `./scripts/build.sh` — nix package build, capped at 2 cores/jobs (override with `CRESCENT_CORES`/`CRESCENT_JOBS`). Package pins `nixpkgs-stable` (nixos-25.11, binary-cached); dev shell is unstable. Keep it that way.
- `nix build .#checks.x86_64-linux.default` — runs pytest in the sandbox (needs the `preCheck` env in `flake.nix`; QML smoke needs `QT_QPA_PLATFORM=offscreen`, `QT_QUICK_BACKEND=software`, `QML_DISABLE_DISK_CACHE=1`, `QML2_IMPORT_PATH`/`QML_IMPORT_PATH`).
- `./result/bin/crescent --ui-smoke` — loads the real QML tree offscreen; **any QML warning fails it** (`ui/app.py` returns 1). Same env vars as above.
- `./result/bin/crescent --help-engines` — also prints the portal self-diagnosis (`gi` → `Gst` namespace → `Gst.init` → `pipewiresrc`) and the `CRESCENT_BUILD_ID` stamp. Use this, not guesswork, to verify which build a portal failure comes from.
- `./result/bin/crescent --ui-shot /tmp/x.png --ui-page N --ui-settings-page M` — screenshot pages 0–4 offscreen for visual check. `--ui-dump` prints named-item geometry instead. Do these **one page at a time** — batch-reading many PNGs hits the model image limit.
- `./scripts/run.sh` — launch the GUI via dev shell. Passes args through to the venv python, so `./scripts/run.sh --ui-smoke` / `--engine-stdio` also work without a package build.

## Architecture (not obvious from filenames)

- `src/crescent/pipeline.py` — the shared capture → OCR → translate pipeline. GUI worker and headless `--ocr-once` both use it; never duplicate that logic.
- `ui/controller.py` (`AppController`, GUI thread) + `ui/worker.py` (`PipelineWorker` on `QThread`). Portal frame pull stays on the GUI thread; bytes go to the worker. Stale `request_id` results are dropped — preserve this in tests via `ctrl.processRequested.disconnect()`.
- Capture source invariant: a pinned **window** uses `region_window_local=True`; a monitor or no pin uses global screen coordinates. `AppController.regionStale` refuses to capture on a mismatch (Wayland clients cannot map between the two), and the worker skips a pinned tick with no PipeWire buffer instead of falling back to grim. `resume()` resets the frame gate and forces one immediate OCR — a static frame paused-on must translate again.
- `ui/qml/` — 5 pages + `components/` + `settings/`, driven only through `App.*` singleton properties/slots. `ui/theme.py` owns the token system: Catppuccin flavors plus the **graphite** default (neutral L\* ladder, amber accent; config defaults are `theme=graphite`/`accent=amber` — their pins in `test_theme`/`test_config_ui`/`test_controller` move in lockstep); `ui/models.py` the list models; `ui/editors.py` the settings/profile property bags.
- Fonts are **bundled** in `ui/assets/fonts/*.ttf` and registered by `theme.load_fonts()` (Inter UI / JetBrains Mono numerics / Space Grotesk wordmark via `Colors.displayFamily`). Without it every "Inter" binding silently renders in fontconfig fallbacks — never assume the system provides the families.
- Dev-shell PyGObject is wired through the flake `shellHook` (pygobject3's site-packages on `PYTHONPATH`). Without `gi` the GTK layer-shell overlay and PipeWire portal capture silently fall back to grim/mss + the Qt overlay — check that first when portal/overlay behavior looks wrong in a dev run. The Qt overlay refuses region-edge windows on Wayland by design (niri tiles them into giant panels).
- `ui/tray.py` — `QSystemTrayIcon` + StatusNotifierItem menu. Minimize and opt-in close-to-tray hide the QML window, which works on compositors without a minimize concept (niri/sway); `showMinimized()` is only the fallback when no tray host exists. `close_to_tray` is off by default, and QML owns the actual show/hide calls.
- `ui/overlay_layer.py` — spawns a **separate GTK process** speaking JSON lines on stdin. New payload keys must be **additive only**; legacy keys (`src/dst/provider/opacity/font_pt/hide`) are pinned by `tests/test_overlay_layer.py`. `pause()` hides the overlay; `toggleOverlay` re-shows the last line (`overlayVisible` property drives the Live button label).
- `capture/portal.py:diagnose()` returns the portal stack status dict; `--help-engines` and Diagnostics surface its `error` string. `portal_available()` requires working `Gst`, not just `import gi`.
- `ui/stats.py` (`StatsTracker`) feeds the Console telemetry: rolling 60 s per-stage timings (p50/p95/p99), sparkline, readability/session counters. `pause()` resets it — paused means off. `HistoryEntry.latency_ms` (additive, default 0) drives the per-line session log.
- `ui/engine_stdio.py` (`crescent --engine-stdio`) is the frontend hedge: the AppController driven over versioned JSON lines on stdio (envelope `{"v":1,"type":...,"id":...}`, `ready` handshake, acks/events echo request ids, exit on stdin EOF, client-PID watchdog). **No pixel data may cross the wire** — frames stay in the engine; send commands, receive derived results. The rule is enforced in code (`_find_forbidden`) and pinned by `tests/test_engine_stdio.py`; extend both together.
- The QML smoke test (`tests/test_qml_smoke.py`) pins objectNames and fails on **any** QML warning: keep `navigationPage{N}`, `livePage`, `captureOnceButton`, `startCaptureButton`, `pickRegionButton`, `liveSourceText`, `liveTranslationText`, `ocrBoxLayer`, `commandPalette` when touching QML. Shell is header + tab bar (`HeaderBar`/`AppTabBar`), no sidebar. It also owns the golden-image regression: re-bake deliberately with `CRESCENT_UPDATE_GOLDENS=1` when a restyle is intended, never delete goldens to make it pass. QML gotcha the smoke will catch: names like `right` or `baseline` collide with FINAL Item members ("Cannot override FINAL property") — rename the property.
- `tests/conftest.py` **assigns** `QT_QPA_PLATFORM=offscreen` (not setdefault). Keep it that way: a session env exporting `QT_QPA_PLATFORM=wayland` otherwise makes every QML test open a real, compositor-tiled window — nondeterministic geometry, goldens flake, and windows flash on the user's desktop.
- The sandbox (nixpkgs-stable PySide6 6.11) is stricter than the dev shell (6.12): test code that rapidly creates/destroys full `AppController`s can corrupt Qt timer state locally-benignly and segfault the *next* QML test in the sandbox. Prefer stub QObjects for protocol/fake-driven tests (see `tests/test_engine_stdio.py`); churn real controllers only where the controller itself is the subject.
- Tests use `XDG_CONFIG_HOME` monkeypatched to tmp (see `tests/test_controller.py`); `tests/conftest.py` provides the single session `qapp` fixture.

## AppImage (`scripts/build-appimage.sh`)

- Needs `linuxdeploy` + `linuxdeploy-plugin-appimage` on PATH (currently in `/tmp`): `PATH=/tmp:$PATH SKIP_PIP=1 nix develop -c bash scripts/build-appimage.sh`. Output is collected to `dist/Crescent-x86_64.AppImage`.
- QML is intentionally kept (QtQuick core + Controls.Basic + Effects + `renderers` plugin); everything else stays pruned. If linuxdeploy fails on a missing `libQt6*.so.6`, check whether the matching `PySide6/Qt*.abi3.so` binding still exists in the AppDir — stale AppDirs from before the QML pivot lack `QtQml/QtQuick/QtQuickControls2` bindings (restore from `.venv/.../PySide6/`).
- `rapidocr-onnxruntime` drags in GUI `opencv-python` (Qt5 deps); the script force-reinstalls `opencv-python-headless` after pip install. Keep that line.
- `flake.nix` `appimageLibs` feeds linuxdeploy's `LD_LIBRARY_PATH`. New "Could not find dependency" failures mean a package is missing there (previously: krb5, brotli tree, harfbuzz, libpng, wayland, vulkan-loader).
- `lib.makeSearchPath` resolves `gst_all_1.gstreamer` to its **`-bin` output (no typelibs)** — always pin GStreamer packages to `.out` in `GI_TYPELIB_PATH` / `GST_PLUGIN_SYSTEM_PATH` / `LD_LIBRARY_PATH` entries.
- The wrapper sets `FONTCONFIG_FILE` to a generated conf (nix `conf.d` + host font dirs). Never point fontconfig back at host `/etc/fonts/conf.d` — its newer syntax spams warnings on every launch.
