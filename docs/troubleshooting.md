# Troubleshooting, privacy, and network behavior

This page covers diagnostics, common failures, local data locations, and exactly
what Crescent sends over the network. For installation choices see
[install.md](install.md); capture/compositor setup is in [wayland.md](wayland.md),
hooks in [hooks.md](hooks.md), offline models/dictionaries in
[offline.md](offline.md), plugins in [plugins.md](plugins.md), and benchmarks in
[performance.md](performance.md).

## First checks

Run these from the same install you are debugging (inside the dev checkout use
`./scripts/run.sh` instead of `crescent`):

```bash
crescent --version
crescent --help-engines
```

`--help-engines` prints one line per subsystem: RapidOCR/MangaOCR/Tesseract
availability, translator names, Argos availability/error, dictionary
JMdict/Yomitan/tokenizer status, portal stack (`portal screencast: gi=... gst=...
init=... pipewiresrc=...`) with a portal error/hint if the stack is incomplete,
and hook setup summary with exact missing LunaHook/Textractor files. In a
Flatpak it also prints the sandbox summary, host-helper availability/readiness,
`flatpak-spawn` availability, and the Nix fallback command.

The **Diagnostics** page (`Settings → About → Open diagnostics` or the
Diagnostics tab) shows live capability checks split into Core stack and
Optional engines & hooks, the applied provider chain (secrets never shown),
cache stats with Refresh/Clear cache, provider instance test buttons, provider
migration/fallback warnings, and the full read-only report. **Copy report**
copies it; **Export bundle…** writes the redacted ZIP (see below).

Logs are written by default to
`$XDG_STATE_HOME/crescent/logs/crescent.log` (normally
`~/.local/state/crescent/logs/crescent.log`; falls back to
`~/.local/state/crescent/logs` and then a temp `crescent-logs-*` directory when
the primary location is unwritable). Rotation caps each log at 2 MiB with 3
backups; uncaught main/worker-thread exceptions are recorded with tracebacks.
The config folder (with `config.json`, profiles, history, and `history/`) can be
opened from the General/Advanced sections or History's **Config folder** button.

## Capture and Wayland

- **Portal unavailable / falls back to grim or mss.** Check the portal line from
  `--help-engines`. `gi=False` means PyGObject is missing; `Gst namespace
  unavailable` means GStreamer typelibs aren't on `GI_TYPELIB_PATH`; `pipewiresrc
  element is missing` means `GST_PLUGIN_SYSTEM_PATH` lacks GStreamer/PipeWire
  plugins. On Nix use the packaged app (`./result/bin/crescent`), which sets
  these paths. In the dev shell check `nix develop` environment. Restart
  `xdg-desktop-portal` and the compositor portal backend after package changes.
- **Flatpak cannot capture?** Confirm the runtime has `org.gnome.Platform//48`
  and PipeWire portal access (`--filesystem=xdg-run/pipewire-0` is in the
  manifest). Use `Select window…`/`Select monitor…` and approve the portal
  dialog; verify the resulting status (`Pinned window: …` / Diagnostics
  `Portal pin`). If the compositor or portal is missing ScreenCast support,
  pin a window/monitor or use Nix with `grim`/`slurp`.
- **Crescent Lite AppImage “Portal ready” is missing by design.** Lite has no
  portal/PipeWire or GTK layer-shell stack; it uses X11 `mss` or wlroots
  `grim`/`slurp` and the frameless Qt overlay. Use the Flatpak flagship or Nix
  package if you need portal capture/layer-shell.
- **Restore picker keeps appearing / invalid restore token.** The portal
  restore token is per profile and source kind; expired or invalid tokens are
  cleared and Crescent retries the normal picker. Unpin/clear the source, or
  delete `$XDG_CONFIG_HOME/crescent/portal_restore_tokens.json` to reset all
  saved tokens. Some compositors simply require a dialog each time.
- **Region stale or wrong pixels** (`regionStale` banner). The capture source
  changed between window-local and screen-global coordinates, or you switched
  monitors. Re-pick the region or re-pin the window. A pinned window stores
  window-local coordinates; `crescent --ocr-once` refuses a window-local profile
  from a standalone process — run the GUI or choose a screen region.
- **Pinned window streams stop while minimized/occluded.** Some compositors stop
  delivering PipeWire buffers to hidden/occluded windows; keep the game visible
  or pin a monitor. Missing buffers are skipped rather than silently reading a
  different source, especially with `Pinned only` enabled.
- **Auto-detect finds nothing.** Make sure the active region is set and the
  capture contains text (not a blank/scene card); try `Pick region`, adjust
  color mode (`gray`/`color`/`bright`) or cleanup options, and check Diagnostics
  for the capture backend. Auto-detect returns the highest-scoring candidate,
  not a guaranteed dialogue box.
- **Images fail in one-shot OCR.** Accepted formats are PNG, JPEG, WebP, BMP,
  TIFF/TIF, GIF; limits are 32 MiB and 40 megapixels. Corrupt/truncated images
  are rejected with an error instead of being decoded unsafely.

## Hotkeys, overlay, and UI

- **Wayland portal shortcut dialog rejected/failed.** Ensure the
  `io.github.aniviaflome.Crescent.desktop` entry is installed (Nix/Flatpak
  packages install it; dev/AppImage launches create an owned user entry unless a
  packaged one exists). GlobalShortcuts portal availability varies by
  compositor — the compositor-bind snippets in [wayland.md](wayland.md) are the
  recommended fallback. On Wayland the portal binds the Capture/trigger key
  only; X11 uses `XGrabKey` for capture/pause/overlay/region.
- **Shortcut conflict on X11.** Another app may already own the key; Crescent
  reports a `GlobalShortcutError`/`X11 hotkey conflict` message and does not
  leave half-bindings. Choose a different shortcut.
- **Overlay not above fullscreen.** GTK layer-shell is used only on Wayland
  when PyGObject/GTK/`gtk-layer-shell` are importable; GNOME/Mutter does not
  support wlr-layer-shell, and Crescent Lite has no layer-shell bindings, so both
  use the frameless Qt overlay. Verify overlay backend in Diagnostics (
  `Overlay:`). If the overlay hides when you click the game, that's the default
  `overlay_hide_on_blur`; adjust it or use quick controls. On Wayland, Qt window
  opacity is applied as stylesheet alpha.
- **Blank window/warnings/QML smoke failure.** For offscreen/CI/headless runs
  set `QT_QPA_PLATFORM=offscreen`, `QT_QUICK_BACKEND=software`,
  `QML_DISABLE_DISK_CACHE=1`, and run `crescent --ui-smoke`; any QML warning
  makes it exit non-zero. On a real desktop, GPU/RHI rendering is the default;
  force software with `CRESCENT_RENDER_BACKEND=software` (or `gpu` to force
  hardware RHI) if a driver/compositor has rendering issues. `--version` +
  `--help-engines` + `--ui-smoke` are the standard release smoke checks.
- **Second launch exits immediately.** Single-instance behavior is intentional:
  a second GUI launch sends `activate` over the local IPC socket and exits 0;
  the first window is raised/restored from tray/minimized. If a foreign or
  stale socket blocks startup it is ignored/cleaned safely.
- **Fonts/translations look wrong.** The app registers bundled Inter, JetBrains
  Mono, and Space Grotesk fonts; don't assume system fonts. UI language is
  `Settings → General → Language` (`System`, `English`, `Türkçe`); compiled
  `.qm` catalogs are searched in `CRESCENT_TRANSLATIONS_DIR`, bundled package
  data, `$prefix/share/crescent/translations`, `XDG_DATA_DIRS`, and
  `~/.local/share/crescent/translations`. Missing catalogs fall back to English.
- **Accessibility**: Tab focus order, focus rings, screen-reader labels,
  Escape/Enter handling, and reduced motion are supported across the UI. Enable
  `Reduce motion` or `CRESCENT_REDUCE_MOTION=1` to disable transitions/pulses.

## OCR, translation, and providers

- **No OCR engine / missing RapidOCR.** The CPU RapidOCR runtime should be
  bundled in Flatpak/Nix/Lite; in a source checkout install `rapidocr-onnxruntime`,
  `onnxruntime`, and `opencv-python-headless` inside Python 3.11–3.12. Do not
  run `.venv/bin/python` outside the dev shell. Check `--help-engines`/Diagnostics.
- **Recognition model wrong or garbage characters.** Open `Settings → OCR →
  Recognition model`. `Auto` selects `english` for Latin languages, `v5` for
  Japanese/Chinese, `korean` for Korean, and `bundled` otherwise. Downloaded
  presets need first-use network access (cached under
  `$XDG_CACHE_HOME/crescent/models`); failed/offline downloads fall back to the
  bundled model. For Korean, choose `korean`; for Japanese vertical text enable
  `Vertical text (RTL)`; a custom `.onnx` path needs a compatible charset
  (optional sidecar `.txt`).
- **CUDA not used.** `ocr_use_cuda` is opt-in and silently falls back to CPU if
  GPU ONNX Runtime/CUDA libraries are unavailable; the base Flatpak and Lite
  AppImage are CPU-only. Use Nix `#with-cuda`/`#full` on a supported NVIDIA
  setup. Check Diagnostics for the ONNX Runtime provider.
- **MangaOCR or Tesseract missing.** Both are optional (`pip install '.[ocr]'`
  for MangaOCR, Nix `#with-manga`/`#with-tesseract`, Flatpak rebuild, or Lite
  `WITH_MANGA=1` for MangaOCR only). MangaOCR is a Japanese fallback; Tesseract requires the system binary
  and language data. `--help-engines` lists detected Tesseract languages.
- **Online OCR**: OCR.space (`ocrspace`) and Google Cloud Vision (`gvision`)
  send captures to the network and require keys in `Settings → OCR` (encrypted
  at rest when cryptography is available).
  OCR.space free tier is rate-limited (~500/day); use manual OCR/Trigger or a
  slow period, not fast analysis polling. Keys show in plaintext only in the
  settings field; use Diagnostics for share-safe status.
- **Translation fails / providers skipped.** The provider chain tries configured
  enabled instances in order. Retryable errors (HTTP 429/5xx/timeouts) use
  bounded exponential backoff and per-instance health/circuit state; auth,
  configuration, and 404 errors are non-retryable and skip the instance with an
  actionable message. Check Diagnostics → Providers → **Test** per instance,
  and the active chain card for applied vs. draft provider changes (Settings
  drafts apply only on **Save**). Provider instance migration warnings (legacy
  flat settings that could not map) are listed in Diagnostics and config
  diagnostics.
- **Ollama**: start `ollama serve` yourself and set the host/model in a provider
  instance / Settings → Translation (default `http://127.0.0.1:11434`). Models
  with names matching TranslateGemma automatically use the official translation
  prompt; other models use the generic prompt or your custom system prompt.
- **Cache stale or disk full.** Translation cache schema v2 keys include
  provider-instance identity, model, prompt, glossary, languages, text, and
  context digest; old v1 entries are intentionally ignored. Clear cache from
  Settings → Translation or Diagnostics → Clear cache. Cache DB lives at
  `$XDG_CACHE_HOME/crescent/trans_cache.sqlite` (+ `-wal`/`-shm`). If you turn
  `use_trans_cache` off, cache controls report disabled.
- **Translation memory override not applied / file job failed.** Overrides key
  on normalized source/target language and source text and are checked before
  providers/cache. If the profile languages are unset, select source/target so
  the override can be scoped. File translation supports TXT/MD/JSON/LRC/SRT/VTT/
  ASS/SSA; it writes `luna_<name>` (`ts_<name>` for JSON) atomically and leaves
  the destination untouched on failure/cancel. Failed lines are reported
  explicitly. CSV/TMX exchange validates headers/sizes/DTD safety and rejects
  malformed input with a clear error.

## Offline models, dictionaries, TTS, and Anki

- **Argos “Not installed”.** Install the `argos` extra / Nix `#with-argos` /
  `#full` / Lite `WITH_ARGOS=1`, then Refresh. If the card shows an error,
  check the installed-pairs list and remove/reinstall the failing pair. A pair
  must exist for your source→target languages; adding the Argos provider does
  not download models automatically.
- **JMdict download/import fails.** Check network access to
  `https://www.edrdg.org/pub/Nihongo/JMdict_e.gz` or set `dict_jmdict_path` to
  a local EDICT/JMdict XML/gzip/JSON file or directory. Release builds perform
  downloads/parsing off the GUI thread; failures report actionable errors and
  leave prior data intact. If you use a custom path, it must be non-empty and
  readable.
- **Yomitan import rejected.** Only Yomitan ZIP archives with `index.json` and
  `term_bank_N.json`/`.jsonl` are supported; path traversal, symlinks, entries
  over 512/64 MiB/192 MiB/500k limits, and corrupt JSON are rejected. Imported
  dictionaries live under `$XDG_DATA_HOME/crescent/dict/yomitan` and can be
  removed from the card.
- **Tokenizer/furigana unavailable.** Install `fugashi` + `unidic-lite` (`dict`
  extra, Nix `#with-dict`/`#full`, or Lite `WITH_DICT=1`). Without them lookups
  still work; token/furigana metadata is omitted and diagnostics explain why.
- **TTS silent or “failed”.** The Speech card shows the actual engine/playback
  error. Verify the selected engine is installed (Nix default has espeak-ng,
  spd-say, Piper; Flatpak/Lite do not bundle binaries) and that an audio player
  (`pw-cat`/`pw-play`, `paplay`, `aplay`, or `ffplay`/`mpv`/`mpg123` for
  encoded audio) exists. Piper requires a `.onnx` voice path; the Piper manager
  shows managed voices and download/import errors. edge-tts requires the
  optional extra and network; without `edge_tts` the message says how to
  enable the `tts` extra/Nix variant. Ducking requires `pactl` and
  PipeWire-Pulse/PulseAudio.
- **Anki error.** Start Anki with the AnkiConnect add-on (code `2055492159`),
  verify host/port (default `http://127.0.0.1:8765`), deck, note type, and
  field names; use **Test Anki** to validate all of them. Messages explain
  duplicates, missing deck/note type/fields, connection refused, timeouts, and
  invalid responses; the configured duplicate policy can be changed between
  `prevent` and `allow`.

## Hooks and Flatpak

- **LunaHook/Textractor missing or invalid.** Run `Profiles → Game & hooks →
  Revalidate` or `crescent --help-engines` for exact missing paths and PE
  architecture errors. Use **Install bundled bridge** to copy
  `crescent-lunabridge32/64.exe`, place upstream DLLs/CLI in the documented
  layouts, and ensure host `wine`/`wine64` exists. See [hooks.md](hooks.md).
- **Flatpak cannot see the game process / hooks blocked.** That is a sandbox
  limitation, not a bug. Use the host hook helper commands (`status`,
  `install-bridge`, `launch-native -- …`, `launch-wine --prefix … -- …`) or run
  Crescent on the host with Nix `#with-hook`/`#full`. If the helper reports
  `flatpak-spawn` unavailable, use the host/Nix fallback; no bridge files means
  the Flatpak was built without them — set `CRESCENT_LUNABRIDGE_DIR` or use the
  Nix package/AppImage and run the helper on the host.
- **Frida/procmem attach permission denied.** Linux `yama.ptrace_scope` may
  restrict attach to descendant processes. Prefer `crescent --launch-hook` (no
  ptrace) or launch the game from the same user session; `--hook-scan` also
  needs `/proc/PID/mem` access and is read-only/no-injection.
- **Hook attaches but no text.** Check selected thread filter, `hook_flush_ms`,
  saved hook codes, and whether the game engine needs a specific backend/H-code
  — use **Find hooks** after typing visible on-screen text, or switch to
  `auto`/CDP for NW.js/Electron or `procmem` for injection-free scanning.

## Plugins

- Plugins live in `$XDG_CONFIG_HOME/crescent/plugins/<id>.py` and are **never
  imported while disabled**. If a plugin shows a syntax/register/contract error,
  fix the module, press Refresh, and re-enable it; errors are isolated per
  plugin and never crash the chain. Only enable plugins whose code you trust
  (they run in-process with your privileges). Plugin provider instances use
  type `plugin:<plugin-id>:<translator-id>`; see [plugins.md](plugins.md).
- Plugin secrets/options are encrypted/redacted like built-in provider keys;
  diagnostics never include key material. `--engine-stdio` rejects pixel keys
  regardless of plugins.

## Build, packaging, and release checks

- **Dev shell/Python errors.** Requires Python 3.11–3.12; use `nix develop`
  and run tests with `nix develop -c .venv/bin/python -m pytest tests/ -q`
  (never bare `.venv/bin/python` outside the dev shell). `./scripts/run.sh`
  wraps the dev-shell venv and passes args through (`--ui-smoke`,
  `--help-engines`, etc.).
- **Nix flakes ignore untracked files.** Run `git add` on new files before
  `nix build .#default`/`#full` or `nix flake check`. Nix checks:
  `nix build .#checks.x86_64-linux.default` (pytest in sandbox) and
  `nix build .#checks.x86_64-linux.ui-smoke`; `./scripts/build.sh [variant]`
  caps cores/jobs to 2.
- **Flatpak build fails.** Install `flatpak` and `flatpak-builder`, add flathub
  and `org.gnome.Platform//48`/`org.gnome.Sdk//48`, then run
  `bash scripts/build-flatpak.sh`; `--check-manifest` validates syntax/metadata
  without Flatpak tools. Build/smoke/install print actionable errors when tools
  are missing.
- **Lite AppImage build fails.** Run inside `nix develop` with `linuxdeploy`
  and `linuxdeploy-plugin-appimage` on `PATH`; set `SKIP_PIP=1` to reuse
  `dist/AppDir`; missing MingW cross-compilers trigger Nix/`CRESCENT_LUNABRIDGE_DIR`
  bridge fallback and warn if bridges are absent. `PATHELF`/rpath issues require
  `patchelf` (in dev shell). The release workflow builds, smoke-tests
  (`--version`, `--help-engines`, `--ui-smoke`), and writes SHA256 sums for both
  the Flatpak and Lite AppImage.
- **Slow tests / benchmarks.** Default pytest excludes `slow` and `benchmark`
  markers; run `pytest -m slow tests/test_benchmark_script.py -q` explicitly.
  Use `scripts/benchmark.py --suite perf --check-budgets --json bench.json` and
  `scripts/soak_test.py --short` for budget checks; see
  [performance.md](performance.md).

## Privacy, local data, and network behavior

### Local data locations

Crescent is a local desktop app with no account or telemetry. Everything below
is stored under your user's XDG directories unless overridden (`config.json`,
profiles, history, and translation memory are written atomically; secret-bearing
files use `0600` permissions):

| Data | Default location |
| --- | --- |
| Config (`config.json`) and profiles | `$XDG_CONFIG_HOME/crescent/` (`profiles/<name>.json`) |
| Encryption key for API keys | `$XDG_CONFIG_HOME/crescent/secret.key` (`0600`) |
| Portal ScreenCast restore tokens | `$XDG_CONFIG_HOME/crescent/portal_restore_tokens.json` (`0600`) |
| History transcript + daily autosave | `$XDG_CONFIG_HOME/crescent/history.jsonl`; daily text under `history/YYYY-MM-DD.txt` when `history_autosave` is on |
| Translation memory overrides | `$XDG_CONFIG_HOME/crescent/translation_memory.json` (or `translation_memory_path`) |
| Translation cache | `$XDG_CACHE_HOME/crescent/trans_cache.sqlite` (+ WAL/SHM) |
| OCR recognition model cache | `$XDG_CACHE_HOME/crescent/models` |
| JMdict/EDICT + Yomitan dictionaries | `$XDG_DATA_HOME/crescent/dict/` (`yomitan/` subdir) |
| Piper voices | `$XDG_DATA_HOME/crescent/tts/piper/` (cache in `$XDG_CACHE_HOME/crescent/tts/piper`) |
| Logs | `$XDG_STATE_HOME/crescent/logs/crescent.log` (rotating, fallback `~/.local/state/crescent/logs`) |
| Optional user translator plugins | `$XDG_CONFIG_HOME/crescent/plugins/` |
| Runtime sockets | `$XDG_RUNTIME_DIR/crescent-<uid>.sock` (IPC, mode `0600`) and `crescent-hook-<uid>.sock` (preload listener, mode `0600`; private `/tmp` fallback) |

`Settings → Advanced → Copy config JSON` copies the config representation and
warns that it includes API keys — treat config files and `secret.key` as
private. API keys are encrypted at rest in `config.json` with Fernet
(`enc:v1:` prefix) using a separate `0600` `secret.key`; if the optional
`cryptography` package is unavailable, keys are stored in plaintext in
`config.json` and the UI says so. Provider-instance `keys` and secret-named
nested `options`/`extra` fields (snake_case or camelCase such as `apiKey`,
`access_token`, `password`) use the same at-rest encryption and are redacted
from reprs/logs/diagnostics. Portal restore tokens are never included in
diagnostics or reprs.

### Diagnostics redaction and logs

**Export bundle…** writes a ZIP containing `diagnostics.txt`,
`environment.json` (whitelisted platform/Python/Qt/Crescent versions, session
type, desktop name, and XDG-set booleans — not a raw environment dump),
`config.json` (only whitelisted non-secret settings and secret-free provider
summaries with key counts), and recent `crescent.log` tail, with total
uncompressed size capped at **2 MiB**. Before writing, Crescent collects secret
values from the config (flat keys, provider instance keys, and secret-named
options/extras), replaces them with `[REDACTED]`, strips secret-named keys, and
applies pattern redaction for bearer tokens, query `key`/`token` parameters,
`api_key`/`secret`/`password` assignments, OpenAI-style `sk-...` keys, and
Google `AIza...` keys. Plugin error text and provider diagnostics use the same
redaction. Clipboard contents, history/capture text, screenshots, `secret.key`,
and raw environment dumps are never included in the diagnostics archive. Logs
themselves are local files under the state directory and can still contain
operational details (for example paths or error text); review them before
sharing manually, and prefer the exported bundle.

### Network behavior by feature

Crescent has **no telemetry, analytics, auto-update pings, or user accounts**.
Network traffic occurs only for features you choose or explicitly enable, with
the exception that a non-bundled OCR recognition preset downloads on first use
when the source language auto-selects it:

| Feature | Network destination / trigger | What is sent |
| --- | --- | --- |
| Online translation providers | Google (`translate.googleapis.com`), Bing (`bing.com`), MyMemory (`api.mymemory.translated.net`), Lingva (`lingva.ml`, fallback public instances, or configured host), LibreTranslate (configured host, default localhost), DeepL (`api.deepl.com` / `api-free.deepl.com`), OpenAI-compatible endpoints (OpenAI, DeepSeek, Gemini, OpenRouter, Groq, Mistral, xAI, Moonshot, Zhipu, Qwen, or custom; default `api.openai.com`), Ollama (configured host, default localhost) | Text to translate, language pair, context/glossary/prompt as configured, and credentials where required. Local Ollama/LibreTranslate/self-hosted endpoints keep text on your network when the host is local. |
| Online OCR (`ocrspace`, `gvision`) | `api.ocr.space/parse/image` or `vision.googleapis.com/v1/images:annotate` only when you select that engine | The captured region image and API key. They are opt-in engines; do not use fast polling with them. |
| Online dictionary fallback | `jisho.org/api/v1/search/words?keyword=…` only when offline lookup yields nothing, the query is Japanese/English, and `dict_online_fallback` is on | The looked-up word. Disable the fallback or choose offline/JMdict/Yomitan to keep lookups local. |
| Online TTS (`edge-tts`) | Microsoft online speech service when `tts_engine=edge-tts` and the optional package is installed | The spoken line text. Use eSpeak/spd-say/Piper for offline speech. |
| Model/dictionary downloads | OCR presets (PaddleOCR/HuggingFace + GitHub dictionaries, first use when auto-selected), JMdict/EDICT (edrdg.org, explicit Download/Update), Argos language packages (explicit Install pair), Piper voices (HuggingFace `rhasspy/piper-voices` or your URL, explicit Download), MangaOCR model (upstream library on first use if enabled) | Standard HTTP GET requests; no user text/keys are sent with model downloads (except any auth embedded in a custom URL you supply). |
| AnkiConnect | Configured host, default `http://127.0.0.1:8765` | New note fields/context/tags and test queries. |
| Local API (`network_enabled`) | Off by default; when enabled binds `127.0.0.1:<network_port>` (default 45727) and serves `/health`, `/api/list/translator`, `/api/translate`, `/api/dictionary` | Only local requests are accepted: non-local `Host`, cross-site `Sec-Fetch-Site`, and cross-origin `Origin` are rejected with HTTP 403. Translation requests still use the configured provider (which may be online). |
| CDP / WebSocket hooks | Local CDP port (default 9222) or `hook_ws_url` (default `ws://127.0.0.1:6677`); server mode listens locally | Only the hook traffic you configure; custom non-local URLs are your choice. |
| Hooks / overlay / IPC / engine-stdio | Local processes and Unix sockets; engine-stdio JSON-lines on stdio rejects pixel payload keys by contract | Nothing leaves the machine unless you point a provider/endpoint elsewhere. |
| Enabled translator plugins | Whatever the plugin module itself does (in-process, unsandboxed) | Only enable plugins whose network behavior you trust; Crescent does not sandbox them. |

The local HTTP API is not an authentication boundary: it restricts Host/Origin
to loopback and is intended for local tools on the same machine, not exposed
networks. Firewall or disable it (`network_enabled=false`) if you don't need it.
For a fully offline setup choose local translation (Argos/Ollama/local
LibreTranslate), local OCR (RapidOCR/Tesseract/MangaOCR with cached models),
disable online dictionary fallback, use local TTS, and fetch/pre-seed model
files beforehand; see [offline.md](offline.md).
