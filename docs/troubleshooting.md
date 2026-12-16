# Troubleshooting and privacy

Start with:

```bash
crescent --version
crescent --help-engines
```

`--help-engines` reports OCR, translation, dictionary, portal, and hook status.
The **Diagnostics** page shows live checks, provider tests, cache controls, and
the full report. **Export bundle** writes a redacted ZIP.

Logs live at `$XDG_STATE_HOME/crescent/logs/crescent.log`, capped at 2 MiB per
file with rotated backups.

## Common issues

- **No capture or portal:** check portal status with `--help-engines`;
  restart xdg-desktop-portal. Flatpak needs
  `org.gnome.Platform//48` and PipeWire access. Lite has no portal capture and
  uses X11 mss or wlroots grim/slurp. See [wayland.md](wayland.md).
- **Restore picker repeats:** delete
  `$XDG_CONFIG_HOME/crescent/portal_restore_tokens.json` or re-pin the source.
- **Old region pixels:** re-pick the region after switching monitors or capture
  modes. Window-local profiles cannot be used by headless `--ocr-once`.
- **Blank window or QML warnings:** set `QT_QPA_PLATFORM=offscreen`,
  `QT_QUICK_BACKEND=software`, and `QML_DISABLE_DISK_CACHE=1`, then run
  `crescent --ui-smoke`. Use `CRESCENT_RENDER_BACKEND=software` for rendering
  issues.
- **Hotkey or overlay failure:** install the desktop entry for portal
  shortcuts; bind `crescent --trigger` through your compositor instead. GNOME
  and Lite use the Qt overlay. See [wayland.md](wayland.md).
- **RapidOCR missing or wrong model:** install `rapidocr-onnxruntime`,
  `onnxruntime`, and `opencv-python-headless` in Python 3.11 or 3.12. Choose
  `english`, `v5`, `v6-small`, `v6-medium`, `korean`, or `bundled` in OCR
  settings. MangaOCR and Tesseract are optional. CUDA requires a GPU build.
- **Online OCR:** OCR.space and Google Cloud Vision send captures over the
  network and need API keys. Use them with manual OCR or a slow period.
- **Translation fails:** test providers in Diagnostics, check the active chain
  and settings draft, and clear the cache if stale. Ollama must be running.
  See [plugins.md](plugins.md) for plugin errors.
- **Offline models fail:** check download access, `dict_jmdict_path`,
  Yomitan ZIP limits, `fugashi`/`unidic-lite`, Piper `.onnx` voices, and Anki
  connectivity. See [offline.md](offline.md).
- **Hooks fail:** run Revalidate or `--help-engines`, install bridge files, and
  check host wine. Flatpak needs the host helper. See [hooks.md](hooks.md).
- **Second launch exits:** this is single-instance IPC; the existing window is
  raised.

## Build and release checks

Use `nix develop` for tests, ruff, and the dev shell. Nix checks:

```bash
nix build .#checks.x86_64-linux.default
./scripts/build.sh
bash scripts/build-flatpak.sh --check-manifest
```

Slow benchmarks live in [performance.md](performance.md).

## Local data

| Data | Default location |
| --- | --- |
| Config and profiles | `$XDG_CONFIG_HOME/crescent/` |
| API key encryption | `$XDG_CONFIG_HOME/crescent/secret.key` |
| Portal tokens | `$XDG_CONFIG_HOME/crescent/portal_restore_tokens.json` |
| History | `$XDG_CONFIG_HOME/crescent/history.jsonl` |
| Translation memory | `$XDG_CONFIG_HOME/crescent/translation_memory.json` |
| Cache | `$XDG_CACHE_HOME/crescent/trans_cache.sqlite` |
| Models | `$XDG_CACHE_HOME/crescent/models` |
| Dictionaries | `$XDG_DATA_HOME/crescent/dict/` |
| Piper voices | `$XDG_DATA_HOME/crescent/tts/piper/` |
| Logs | `$XDG_STATE_HOME/crescent/logs/crescent.log` |
| Plugins | `$XDG_CONFIG_HOME/crescent/plugins/` |

API keys are encrypted with Fernet using the `enc:v1:` prefix and `secret.key`.
Without `cryptography`, keys are stored in plaintext. Files containing secrets
use `0600` permissions.

## Privacy and network

Crescent has no telemetry, accounts, or update pings. Diagnostics are redacted:
**Export bundle** removes secret values and keys, strips secret-named fields,
redacts bearer tokens, API keys, and passwords, and caps the ZIP at 2 MiB.
Clipboard contents, history, screenshots, and `secret.key` are excluded.

Network requests happen only for features you select:

- Translation providers send text and configured context or credentials to
  their endpoints, including Ollama or local LibreTranslate when configured.
- Online OCR sends the captured image and key to OCR.space or Cloud Vision.
- Jisho fallback sends the looked-up word when offline lookup misses.
- Online edge-tts sends spoken text to Microsoft.
- Model and dictionary downloads fetch OCR presets, JMdict, Argos pairs, Piper
  voices, and MangaOCR files.
- AnkiConnect talks to `127.0.0.1:8765` by default.
- The local API is off by default. When enabled it binds loopback
  `127.0.0.1:45727` and rejects non-local Host, Origin, and cross-site
  requests.
- Enabled plugins run in-process and can access the network; only enable
  trusted modules.

Choose local providers, local OCR, local TTS, and pre-seeded models for fully
offline use. See [offline.md](offline.md) and [plugins.md](plugins.md).
