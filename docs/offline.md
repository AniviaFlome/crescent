# Offline use

RapidOCR runs locally. Online translation, online OCR, Jisho fallback,
edge-tts, and model downloads run only when selected or enabled. See
[troubleshooting.md](troubleshooting.md) for network details.

## Offline matrix

| Area | Offline core | Optional extras |
| --- | --- | --- |
| Capture and OCR | RapidOCR bundled model | Tesseract, MangaOCR, CUDA |
| Translation | Ollama, local OpenAI-compatible, local LibreTranslate | Argos Translate with installed pairs |
| Dictionary | JMdict/EDICT downloads, Yomitan import | fugashi tokenizer |
| TTS | Host espeak-ng, speech-dispatcher, Piper | Piper voices, online edge-tts |
| Hooks | Native LD_PRELOAD, LunaBridge | Frida |
| History, memory, files, overlay, Anki | Local | Local AnkiConnect |

## OCR models

Set `ocr_rec_model` in `Settings → OCR`:

- `auto` selects `english` for Latin scripts, `v5` for Japanese/Chinese,
  `korean` for Korean, and `bundled` otherwise.
- Presets: `bundled`, `v5`, `v5-server`, `v6-small`, `v6-medium`, `english`,
  `korean`, or a path to a `.onnx` file.
- Downloaded presets cache in `$XDG_CACHE_HOME/crescent/models` and fall back
  to the bundled model on failure.
- MangaOCR is optional via `.[ocr]`, Nix `#with-manga`, or `WITH_MANGA=1`.
- Tesseract uses the system binary and language packs; Nix `#with-tesseract`
  adds it.
- `ocr_use_cuda` is opt-in; Nix `#with-cuda` builds GPU ONNX Runtime.

## Argos Translate

Install via `pip install '.[argos]'`, Nix `#with-argos`, or Lite
`WITH_ARGOS=1`. Open `Settings → Translation → Argos Translate`, install a
language pair, then add an `argos` provider instance. Missing pairs return a
provider error. `crescent --help-engines` reports `argostranslate` status.

## Dictionaries

Configure `Settings → General → Dictionary` or use the Dictionary panel.

- **JMdict/EDICT:** press Download or Update. Files are stored under
  `$XDG_DATA_HOME/crescent/dict`. Supported inputs include EDICT/EDICT2 text,
  JMdict XML, gzip, and JSON. Set `dict_jmdict_path` or `CRESCENT_DICT_DIR` for
  a custom location.
- **Yomitan:** import a ZIP with `index.json` and `term_bank_N.json` or
  `.jsonl`. Imported dictionaries are stored under `$XDG_DATA_HOME/crescent/dict/yomitan`; override with `CRESCENT_YOMITAN_DIR`.
- **Tokenizer:** `fugashi` and `unidic-lite` add tokens and furigana. Install
  via `.[dict]`, Nix `#with-dict`, or Lite `WITH_DICT=1`.
- **Jisho fallback:** queries Jisho only when offline lookup misses, the query
  is Japanese or English, and `dict_online_fallback` is on. Choose `offline` or
  `jmdict` to keep lookup local.

## TTS

Engines: `auto`, `espeak-ng`, `espeak`, `spd-say`, `piper`, and optional
`edge-tts`. Configure in `Settings → General → Speech`.

- Nix default bundles espeak-ng, speech-dispatcher, and Piper. Lite can use
  host engines; the Flatpak base does not bundle TTS binaries.
- Piper voices are `.onnx` models stored in
  `$XDG_DATA_HOME/crescent/tts/piper`; override with `CRESCENT_PIPER_VOICES_DIR`.
- Download Piper voices from `rhasspy/piper-voices` or set `PIPER_BASE_URL`.
- `edge-tts` is online and requires the `tts` extra or `WITH_TTS=1`.
- Playback uses `pw-cat`, `paplay`, `aplay`, `pw-play`, `ffplay`, `mpv`, or
  `mpg123`. Ducking requires `pactl`.

## Translation memory

Edit a line and choose **Edit translation → Save** to store an override in
`$XDG_CONFIG_HOME/crescent/translation_memory.json`. Overrides are checked
before providers and the cache. CSV and TMX import/export are available from
the controller and History UI.

## Quick translate and files

`Console → More actions → Quick translate` translates typed text, clipboard
text, dropped text files, and images. Dropping files routes text to file
translation and images to one-shot OCR.

File translation preserves TXT, Markdown, JSON, LRC, SRT, VTT, and ASS/SSA
structure. Output is written atomically as `luna_<name>`, or `ts_<name>` for
JSON, next to the source. Failed lines are reported and the destination is left
untouched.

## Anki

AnkiConnect defaults to `http://127.0.0.1:8765`. Configure host, deck, note
type, fields, tags, context content, and duplicate policy in
`Settings → General → Anki`. Use **Test Anki** to validate the connection and
fields. AnkiConnect stays local unless configured otherwise.
