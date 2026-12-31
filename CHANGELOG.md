# Changelog

All notable changes to Crescent will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.3.1] - 2026-12-31

### Added
- Portable `dist/crescent-linux-x86_64` standalone binary (PyInstaller
  `--onefile`) and `dist/Crescent-x86_64.AppImage` (PyInstaller `--onedir` +
  `appimagetool` `1.9.1`) built and smoke-tested in `release.yml`.
- Automated Nix package update workflow (`.github/workflows/update-nix.yml`)
  running `nix-update --flake crescent` on new releases/tags.

### Changed
- `nix/package.nix` now fetches directly from GitHub Releases via
  `fetchFromGitHub` with no `localSrc` fallback.
- Removed `SHA256SUMS` files from GitHub Release attachments.

## [0.3.0] - 2026-12-31

LunaTranslator-inspired Qt Widgets + QSS frontend redesign, frameless
auto-floating reader, minimal flat Crescent logo, snappy smooth scrolling,
binary-cached Nix overlay, and CI stability fixes.

### Added
- Hybrid PySide6 **Qt Widgets + QSS** frontend (`FloatingReaderWindow` default
  + expandable `ControlWindow` with 5 sidebar pages, replacing QML), bundled
  `Inter` / `JetBrains Mono` / `Space Grotesk` fonts, `graphite` + `amber`
  default theme, and updated `DESIGN.md`.
- Frameless `FloatingReaderWindow` auto-floating on tiling WMs (initial
  fixed-size map unlocked 250 ms after first surface paint), duplicate GTK
  layer-shell overlay suppression while visible, checkable `toggle_source`
  toolbar action, and Wayland-safe hover/menu toolbar auto-hide.
- Subtle, snappy smooth scrolling (`SmoothScrollFilter`, `110 ms` `OutCubic`,
  `64 px`/notch, `ScrollPerPixel` for lists, native trackpad pass-through).
- Minimal flat geometric Crescent logo (`assets/crescent.svg`,
  `src/crescent/ui/assets/crescent.svg`, monochrome `crescent-mark.svg`, and
  `app.setWindowIcon`).
- Binary-cached Nix overlays (`overlays.default` and `overlays.crescent`)
  exposing `pkgs.crescent` and variants directly.

### Changed
- Rectangular `FloatingReaderWindow`, toolbar, and `CapturePreviewWidget`;
  tight `4 px` input/combo corners; header profile selector aligned with the
  sidebar edge; removed header status pill; enlarged and spaced `#profilesList`
  items.
- `Qt.FocusPolicy.TabFocus` on buttons/nav/profile selector, initial
  auto-focus clearing on `ActivationChange`, `-1 px` focus-border padding
  compensation, suppressed focus rings on lists and read-only text views, and
  deduplicated QSS application (`_last_qss`, ~15× faster clicks).
- Upgraded GitHub Actions workflows to Node 24 majors with pip caching,
  explicit timeouts, release concurrency guard, split `test_ui_smoke.py`
  invocation, and Nix overlay evaluation check.

### Fixed
- Diagnostics Wayland portal status check (`gi`, `gst_init`, `pipewiresrc`,
  `not error`).
- Per-setting reset button argument binding (`clicked(bool)` overwriting key).
- `spd-say --cancel` shutdown pipe hang and PySide6/Shiboken6 GC segfaults in
  CI and the Nix sandbox (`CRESCENT_SKIP_WARMUP`, per-test event drain + GC).
- Async capabilities race in `test_e2e_release.py` and sandbox bash shebang
  in `test_audit_round2_packaging.py`.

## [0.2.0] - 2026-12-16

The "Linux LunaTranslator alternative" release: flagship Flatpak, full Nix
variants, offline models/dictionaries, plugin API, accessibility/localization,
and benchmarked performance.

### Added

**Packaging, release, and documentation**
- **Flatpak flagship** (`packaging/flatpak/io.github.aniviaflome.Crescent.yml`,
  `scripts/build-flatpak.sh`, `packaging/flatpak/crescent-host-helper.sh`):
  bundles PySide6/Qt QML, PyGObject/pycairo, GTK layer-shell, GStreamer 1.x +
  PipeWire (`pipewiresrc` verification), RapidOCR/ONNXRuntime/OpenCV CPU,
  compiled translations, desktop/AppStream metadata, preload hook library,
  LunaBridge executables, and a host hook helper invoked through
  `flatpak-spawn --host`; grants portals/network/PipeWire/home/PulseAudio/DRM
  access; runtime sandbox capability detection surfaces host-helper/Nix
  fallback guidance in Profiles, Diagnostics, and `--help-engines`.
- **Nix variants and metadata**: default package wires filelock/fsspec,
  compiled translations, desktop entry, AppStream metadata, preload hook,
  LunaBridge, and offline TTS runtimes; flake exposes `#with-cuda`,
  `#with-manga`, `#with-tesseract`, `#with-hook` (Frida), `#with-argos`,
  `#with-dict`, `#with-tts`, and `#full`; `scripts/build.sh` supports variant
  names and core/job caps; `scripts/run.sh` remains the dev-shell launcher.
- **Release automation**: GitHub Actions runs the lint/test release gate, then
  builds, smoke-tests (`--smoke`), and SHA256-checksums
  `Crescent-x86_64.flatpak` and publishes it with its checksum file.
- **Release verification**: 0.2.0 version/metadata alignment,
  fast-suite/ruff/QML-smoke/Nix checks, benchmark/soak budget reports,
  release workflow dry-run, regression fixes, and environment-limited Flatpak
  validation notes.

**Observability and release guardrails**
- Rotating structured file logs in new `logging_setup.py` under
  `$XDG_STATE_HOME/crescent/logs` (fallback `~/.local/state/crescent/logs` and
  temp dir) with 2 MiB × 3 rotation, uncaught Python/thread exception hooks, and
  a redacted diagnostics ZIP export (`diagnostics.txt`, `environment.json`,
  whitelisted non-secret `config.json`, recent logs; 2 MiB cap; secret values
  and token patterns redacted; no clipboard/history/capture text, screenshots,
  `secret.key`, or raw environment dump).
- Single-instance GUI behavior via local IPC: a second launch sends `activate`,
  exits 0, and raises/restores the running window from tray/minimized; foreign
  or stale sockets are handled safely and startup races hand off cleanly.
- AppStream metadata (`assets/io.github.aniviaflome.Crescent.metainfo.xml`) and
  shared desktop entry (`assets/crescent.desktop`) with `CaptureOnce` /
  `ToggleOverlay` actions, installed by Nix and Flatpak; package-installed
  entries are not shadowed by user files and foreign user entries are never
  clobbered.
- Fast/slow test split with `slow` and `benchmark` pytest markers and default
  `-m "not slow and not benchmark"`; CI expanded with ruff, Python 3.11/3.12
  matrix, opt-in slow benchmark job, and Nix flake check job.

**Translation reliability, languages, files, and X11 hotkeys**
- Translation cache schema v2 keys (canonical JSON over provider identity,
  model, prompt, glossary, languages, source text, and normalized context
  digest) backed by SQLite WAL with batched commits, bounded in-memory LRU,
  `clear()`/`stats()`, and disposable v1 entries ignored.
- Structured provider errors (`retryable`, `status`, `retry_after`) with HTTP
  status/Retry-After parsing, bounded exponential backoff, per-instance
  health/circuit state, open-circuit skipping, and daemon-thread bounded
  `translate_all` timeouts that discard late results.
- Central 30-language registry with provider codes, explicit Auto handling,
  script-based OCR routing, provider-native auto-detect where supported,
  fallback to configured source language rather than guessing English for
  ambiguous Latin text, and unsupported-language errors instead of silent
  fallbacks.
- Structure-preserving file translation for TXT, Markdown, JSON, LRC, SRT,
  VTT, and ASS/SSA: preserves timestamps, cue IDs, styles, headers, JSON shape,
  ASS fields, and Markdown prefixes/fences/frontmatter; translates with bounded
  concurrency and order preservation; writes `luna_<name>` (`ts_<name>` for
  JSON) atomically and leaves destination untouched on failure/cancel; reports
  failed lines explicitly.
- X11 global hotkeys via ctypes `XGrabKey` (capture/pause/overlay/region,
  CapsLock/NumLock masks, conflict detection, clean `XUngrabKey` unregistration)
  and Wayland GlobalShortcuts portal binding for the capture trigger; in-app
  shortcuts remain the focus-based fallback.

**Provider instances, offline translation, plugins, and translation memory**
- Named, ordered provider instances (`ProviderConfig`: type, enabled, endpoint,
  model, multi-key `keys`, options, preserved `extra`) with lossless migration
  from legacy flat settings/translator lists, actionable migration fallback
  diagnostics, encrypted provider secrets, instance-scoped cache/circuit
  identity, and secret-free `provider_details`/`provider_warnings` in
  engine_stdio snapshots.
- Provider-instance management UI: add/remove/reorder/enable instances, edit
  endpoint/model/multi-key/options, test individual instances, inspect cache
  size and clear cache; applied chain surfaces in Console and Diagnostics with
  draft/unsaved indicators.
- Optional **Argos Translate** offline provider (`crescent.translate.argos`)
  and background model manager: list installed pairs, install/remove language
  packages off the GUI thread with progress/cancel/error reporting, actionable
  missing-dependency message, `argos` pip extra, Nix `#with-argos`/`#full`, and
  Argos provider UI integration.
- Opt-in **translator plugin API** (`crescent.plugins`):
  static AST discovery of `<config>/plugins/*.py`, documented `register()` /
  `Translator` contract, explicit `enabled_plugins` opt-in (default empty;
  never imported while disabled), provider type
  `plugin:<plugin-id>[:<translator-id>]`, settings enable/disable and add
  provider, per-call/load failure isolation, secret redaction, and
  engine_stdio no-pixel enforcement unchanged.
- Editable **translation memory** (`crescent.textio.transmem`): normalized
  `(src_lang, dst_lang, source_text)` overrides stored 0600, checked before
  providers/cache, inline Console/History translation editing, history/file
  translation integration, bounded CSV and TMX 1.4 import/export with DTD/entity
  safety, and controller import/export/clear/list slots.

**Capture, hooks, dictionaries, Anki, and TTS**
- Portal ScreenCast restore tokens persisted per profile/source in atomic 0600
  `portal_restore_tokens.json`, passed on `SelectSources`, expired/invalid
  tokens cleared and retried with the normal picker, and tokens cleared on
  unpin/source change.
- Broader auto text-region detection (legacy dark band plus edge, contrast, and
  text-density candidates supporting light and low-contrast scenes) and
  one-shot OCR for temporary screen rectangles and dropped/opened image files
  (PNG/JPEG/WebP/BMP/TIFF/GIF with 32 MiB / 40 MP safety limits) through the
  shared pipeline without overwriting the active profile region.
- Hook engine provisioning: bundled `crescent-lunabridge32/64.exe` in Nix and
  Flatpak; guided setup/validation (`hook/setup.py`) reports exact
  missing files and PE bitness/arch mismatches for LunaHook/Textractor layouts,
  Profiles hook card with Revalidate/Install bundled bridge/sandbox guidance,
  Flatpak host helper/host-fallback detection, and profile auto-switch when a
  watched `game_exe` process starts (basename matching, opt-out, skips
  unsaved edits, ignores PIDs).
- Unified language-aware **dictionary service** (`crescent.dict.service`):
  offline-first JMdict/EDICT download/cache/parser (XML/gzip/JSON/EDICT, safe
  bounded parsing, worker thread), Yomitan ZIP import with path-traversal/size
  limits and normalized 0600 storage, Jisho online fallback with toggle,
  optional `fugashi`/`unidic-lite` tokens/furigana, diagnostics/capabilities,
  and Dictionary panel/Settings UI with progress/errors/import/remove.
- Enhanced **AnkiConnect** integration: configurable deck, note type, Front/Back
  field names, tags, optional context content (`both`/`context`/`sentence`),
  duplicate policy, connection/note-type test action, and actionable
  duplicate/missing-deck/model/field/refused/timeout/invalid-response errors.
- Upgraded **TTS**: installed-engine voice discovery (eSpeak NG/eSpeak/spd-say/
  Piper and known optional edge-tts voices), visible synthesis/playback errors,
  Piper voice model manager (download by id/URL from HuggingFace, local import,
  remove, progress/cancel, validation), optional online `edge-tts` extra with
  clear missing-dependency messaging, rate/voice/auto-read/target controls, and
  optional `pactl` audio ducking while speaking.

**UI/UX workflows, accessibility, and localization**
- Five-step skippable/resumable **onboarding wizard** (capabilities, capture
  source/region, languages, test translation, hotkeys) with persisted step
  state and terminal completion/skip markers; legacy configs with
  `onboarding_done` remain dismissed.
- **Quick translate** panel for typed/pasted text, clipboard content,
  drag-and-drop/opened text or subtitle files, and images; file translation
  jobs with progress/cancel; results flow through live display, history,
  overlay, TTS, clipboard output, and Anki consistently.
- Modular profile cards (`ProfileBasicsCard`, `ProfileOverlayCard`,
  `ProfileHookCard`, `ProfileLearningCard`) and consistent settings draft
  semantics: committed settings apply on Save with explicit discard/reset,
  theme/accent may live-preview and revert on Discard, unsaved-changes bars and
  dirty indicators remain visible.
- Learning/editing UI: `DictionaryPanel` with source selection, tokenization/
  furigana, JMdict download, Yomitan import/remove; inline translation edit in
  Console and History saving a TM override; Anki actions in Console/History/
  Quick translate; and `OverlayQuickControls` for live font size, anchor,
  presets, and style from Console/Hotkeys.
- Accessibility audit/fixes across interactive QML: logical tab/focus order,
  visible focus rings, keyboard activation for custom controls, screen-reader
  roles/labels/descriptions, Escape/Enter dialog/popup handling, and reduced
  motion (`Settings → General → Reduce motion` / `CRESCENT_REDUCE_MOTION`).
- Runtime Qt localization foundation (`crescent.i18n`): System/English/Turkish
  locale preference, `QTranslator` loading with fail-soft English fallback,
  Python `tr()` and QML `qsTr()` conversion across the UI, new
  `scripts/build-translations.sh` compiling `.ts` to `.qm`, English source and
  Turkish pilot catalogs packaged in Nix and Flatpak.

**Performance, benchmarks, and soak testing**
- Raw-frame capture path: portal BGRx/ndarray frames flow through capture,
  FrameGate, preprocessing, and OCR without PNG encode/decode roundtrips; region
  crops/signatures are memoized per frame; the legacy PNG path remains an
  automatic fallback and image-file inputs still convert PNG safely.
- Responsive UI: blocking subprocess/network work moved off the GUI thread,
  high-frequency model/property updates coalesced (`coalesce.py`, coalesced
  emitters), QML pages lazily loaded and cached, desktop entry work
  backgrounded, overlay updates asynchronously acknowledged, and Qt Quick GPU/
  RHI rendering is the desktop default with deterministic software fallback for
  offscreen/CI/headless and a `CRESCENT_RENDER_BACKEND` override.
- Extended `scripts/benchmark.py` with `startup`, `latency`, `cache`, and `ui`
  suites (`perf` shorthand, `all` union), `--suite`, `--json`, `--check-budgets`
  / `--enforce-budgets`, repeatable `--budget KEY=VALUE` overrides, and
  machine-readable budget reports; added `scripts/soak_test.py` long-running
  capture/translate/history/overlay/config cycle driver with `--short`,
  `--json`, warmup/baseline growth thresholds, and exit-code budget failures.
- Concrete pass/fail budgets are enforced by `scripts/benchmark.py` and
  `scripts/soak_test.py` (startup target ≤ 5 s, static-scene CPU ≤ 5%,
  capture-to-OCR latency, cache/UI latency, 1-hour RSS ≤ 64 MiB / FD ≤ 8 /
  thread ≤ 2 growth), with measured before/after baselines and JSON result
  schemas; CI adds an opt-in slow benchmark job.

### Changed
- Default new-install OCR trigger mode remains `analysis`; legacy `periodic` /
  `image_update` ids continue to migrate to `period`/`analysis`.
- Provider configuration now stores named instances authoritatively while
  keeping legacy flat fields and `translators` projections synchronized for
  older callers/rollback; legacy configs migrate without data loss and
  unmappable fields are preserved under `extra` and reported in diagnostics.
- Settings/Profiles edits use explicit draft semantics with dedicated Save/
  Discard/Reset actions and dirty indicators instead of silently applying
  fields piecemeal; theme/accent remain the live-preview exception.
- The worker reuses the pipeline when OCR/chain configuration keys are
  unchanged instead of rebuilding and re-warming engines on every apply, and GUI
  updates no longer block on overlay acknowledgements or synchronous probes.
- `--help-engines` now also reports Argos, dictionary/tokenizer, hook setup,
  and Flatpak sandbox host-helper/Nix fallback status; `--launch-hook` wakes a
  running GUI listener first.
- File translation output is written atomically next to the source (`luna_`
  prefix, `ts_` for JSON) instead of modifying the source directory in place
  with partial results on failure.

### Fixed
- Provider instance secret detection now catches camelCase and separator
  variants (for example `apiKey`, `access_token`, `accessToken`) and secret-named
  nested option/extra fields, encrypting them at rest and excluding/redacting
  them from diagnostics, reprs, and error messages. (This also fixed secret
  redaction for plugin options/errors.)
- Secret/key material is never rendered in `ProviderConfig.__repr__`, provider
  diagnostics, plugin error messages, or exported diagnostics bundles; the
  `secret.key` file is written 0600 and missing/corrupt keys fail without
  leaking blobs.
- Portal restore-token failures, stale/foreign IPC sockets, stale regions, and
  startup single-instance races now recover cleanly instead of hanging,
  crashing, or capturing the wrong pixels.
- File translation failures/cancellation no longer silently copy source text
  as "translated" output or leave partial destination files.
- Provider chains skip open circuits and classify auth/config/404 failures as
  non-retryable while honoring `Retry-After`/backoff for transient 429/5xx/
  timeout failures, preventing wasted retries on dead instances.
- Auto language detection no longer mislabels ambiguous Latin-script text as
  English; it falls back to the configured source language and chooses OCR
  recognition models by script/source language.
- Release smoke tests verify the Flatpak bundle before publishing checksums.
- QML/layout regressions across minimum/default/viewport sizes, tab/nav focus,
  duplicate shortcut warnings, and settings reset/discard flows are covered by
  the expanded offscreen smoke/accessibility/golden tests.
- Stable-Qt 6.10 compatibility: app switches expose the portable
  `Accessible.CheckBox` role instead of Qt 6.12's `Accessible.Switch`, and
  provider key add/remove/edit actions use scalar controller slots instead of
  JS-array `QVariant` arguments that the stable Qt QML bridge dropped.

### Security
- Diagnostics export redacts configured secrets and token patterns, caps total
  archive size at 2 MiB, whitelists config/environment fields, and excludes
  clipboard/history/capture text, screenshots, `secret.key`, and raw env dumps;
  logs rotate locally under the state directory.
- Plugin modules are never imported unless explicitly enabled; disabled/unknown
  plugin providers resolve to actionable non-retryable errors. Enabled plugins
  are documented as in-process/unsandboxed and should only be trusted code.
- Yomitan ZIP import rejects path traversal, symlinks, and oversized entries/
  archives; TMX import rejects DTD/entity declarations and enforces depth/size
  bounds; image-file OCR enforces 32 MiB / 40 MP limits; HTTP endpoints reject
  non-http(s) URLs; local API rejects non-loopback Host/Origin/cross-site
  requests.
- Engine-stdio v1 keeps its no-pixel-data wire rule with forbidden-key
  enforcement; plugins cannot add pixel payloads. Portal restore tokens and IPC
  sockets are user-only (0600).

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
  - Frameless always-on-top Qt overlay fallback for X11 environments.
- **Text Hooking**:
  - Multi-thread hook workbench with H/R/E code parser.
  - Backends for Wine/Proton (`LunaHook` / `TextractorCLI` via `crescent-lunabridge`), native Linux `LD_PRELOAD` (`--launch-hook`), Frida, Chrome DevTools Protocol (CDP), `/proc/PID/mem`, continuous clipboard watch, and WebSocket texthookers.
- **UI & CLI**:
  - Dense Qt Quick/QML operator console with bundled fonts (Inter, JetBrains Mono, Space Grotesk), Graphite default theme + Catppuccin flavors, system tray minimize/close-to-tray, command palette (`Ctrl+K`), Profiles, History (CSV/JSON/SRT/TXT export), Settings, and Diagnostics.
  - Headless & compositor-bind CLI commands (`--ocr-once`, `--trigger`, `--toggle-pause`, `--toggle-overlay`, `--help-engines`, `--ui-smoke`, `--engine-stdio`).
  - Packaging via Nix Flake (`packages.default`, `packages.with-manga`, `packages.lunabridge`).

[0.3.1]: https://github.com/AniviaFlome/crescent/releases/tag/v0.3.1
[0.3.0]: https://github.com/AniviaFlome/crescent/releases/tag/v0.3.0
[0.2.0]: https://github.com/AniviaFlome/crescent/releases/tag/v0.2.0
[0.1.0]: https://github.com/AniviaFlome/crescent/releases/tag/v0.1.0
