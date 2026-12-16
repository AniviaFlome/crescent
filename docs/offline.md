# Offline models, dictionaries, and local workflows

Crescent is built around local screen OCR, but "offline" depends on which
optional components you install. The core RapidOCR engine runs on CPU on your
machine; online translation providers, online OCR engines, Jisho dictionary
fallback, online `edge-tts`, and model downloads only happen when you select or
trigger them. See [troubleshooting.md](troubleshooting.md#privacy-local-data-and-network-behavior)
for the full network/privacy table.

## What works without a network

| Area | Works offline out of the box? | Optional install for more offline coverage |
| --- | --- | --- |
| Screen capture + OCR | Yes — RapidOCR bundled recognition model | Downloaded recognition presets (cache once online), Tesseract, MangaOCR, CUDA |
| Translation | Only local providers: Ollama (`ollama serve`), OpenAI-compatible/LibreTranslate on localhost, or Argos when installed | Argos Translate offline provider (`argos` extra / Nix `#with-argos` / `#full` / Lite `WITH_ARGOS=1`) and its language-pair models |
| Dictionary | Yes after downloading JMdict/EDICT or importing a Yomitan ZIP | `fugashi` + `unidic-lite` tokenizer/furigana (`dict` extra / Nix `#with-dict` / `#full` / Lite `WITH_DICT=1`) |
| TTS | eSpeak NG / speech-dispatcher (`spd-say`) / Piper if installed on the host (Nix default bundles them; Lite can use host engines; base Flatpak does not include them) | Piper `.onnx` voices; online `edge-tts` is optional and network-only |
| Hooking | Native LD_PRELOAD and bundled LunaBridge work locally; Wine/Textractor need host Wine/engines | Frida (`hook` extra / Nix `#with-hook` / `#full`) |
| History, translation memory, files, overlay, Anki | Yes — all local; AnkiConnect defaults to `127.0.0.1:8765` | AnkiConnect add-on running locally |
| Local API | Off by default; when enabled listens on `127.0.0.1:<network_port>` (default 45727) | — |

The Flatpak base image is OCR-first and intentionally does **not** bundle the
heavy offline extras (Argos, Torch/MangaOCR, fugashi/unidic-lite, edge-tts,
Tesseract, Frida runtime). Use the Nix variants (`.#with-argos`, `#with-dict`,
`#with-tts`, `#with-manga`, `#with-hook`, `#full`) or rebuild the Flatpak/Lite
artifact with the corresponding modules/`WITH_*=1` flags if you need them. See
[install.md](install.md) for the capability matrix.

## OCR models (RapidOCR + optional engines)

`Settings → OCR → Recognition model` (`ocr_rec_model`) controls the RapidOCR
recognition model:

- **Auto** (`""`) picks by source language: `english` for Latin-script
  languages, `v5` multilingual for Japanese / Chinese, `korean` for Korean, and
  `bundled` otherwise.
- Explicit presets: `bundled` (default Chinese PP-OCRv4), `v5` (multilingual
  mobile), `v5-server` (precision tier, slower), `v6-small` (newer mobile
  precision), `v6-medium` (highest precision, slower), `english` (word spaces),
  `korean` (Hangul), or a custom path to a `.onnx` file (an optional sidecar
  `<stem>.txt` dictionary is used when present).
- Downloaded presets are fetched once on first use from the upstream PaddleOCR
  / HuggingFace URLs into `$XDG_CACHE_HOME/crescent/models` (default
  `~/.cache/crescent/models`) and validated by minimum size/dictionary line
  count. Every failure — offline, truncated download, bad file — falls back
  safely to the bundled model instead of raising or blocking startup. To
  pre-seed an air-gapped machine, run OCR once online for the target language
  to populate that cache, copy the cache directory, or point `ocr_rec_model` at
  a custom `.onnx` path.
- **MangaOCR** is optional: install `pip install '.[ocr]'`, Nix
  `#with-manga`/`#full`, Flatpak rebuild, or Lite `WITH_MANGA=1` (CPU-only
  torch wheels in the script). It is Japanese-only and used as a fallback when
  RapidOCR finds no text in `auto` mode. Its model is managed by the upstream
  `manga-ocr` library/HuggingFace cache; if it has never been downloaded, the
  first use needs a network connection.
- **Tesseract** is optional via the system `tesseract` binary and language
  packs (`ocr_engine=tesseract`); Nix `#with-tesseract`/`#full` adds it. Use
  `crescent --help-engines` to see detected Tesseract languages.
- **CUDA**: `ocr_use_cuda` is opt-in and automatically falls back to CPU when
  CUDA is unavailable. Nix `#with-cuda`/`#full` builds with GPU ONNX Runtime;
  Flatpak base and Lite AppImage are CPU-only.
- Optimization tips: leave the direction classifier off unless you OCR rotated
  text, prefer the default `analysis` mode (frame-gated, settled changes only),
  and use raw portal frames (Fast Path) where possible. See
  [performance.md](performance.md) for the budgets.

## Argos Translate (offline translation)

`argostranslate` is an optional dependency (`pip install '.[argos]'`, Nix
`#with-argos`/`#full`, or Lite built with `WITH_ARGOS=1`). Without it Crescent
still starts and shows an actionable "not installed" message in the Argos card
and `crescent --help-engines`; nothing is auto-installed.

1. Open `Settings → Translation → Argos Translate (offline)`.
2. The card shows **Available** or **Not installed**, installed language pairs,
   a progress bar/status, error text, and **Refresh**. Choose a source and
   target language (the app language list maps to Argos codes) and press
   **Install pair**. Installs run on a background worker thread and can be
   cancelled with **Cancel**; **Remove** deletes an installed pair. The model
   package download uses the network once; translation with installed pairs is
   then local.
3. Add an **argos** provider instance in the provider chain above and save
   settings. Pairs are chosen per source/target language at translate time, so
   the installed pair list is what matters. `crescent --help-engines` prints
   `argos translate: available=... installed=...` and errors.

Argos packages are stored by the upstream `argostranslate` package manager in
its own data directory. A missing pair at translation time returns a clear
provider error; the chain can fall back to other providers.

## Dictionaries: JMdict/EDICT, Yomitan, tokenizer, Jisho

Crescent's unified dictionary service (`crescent.dict.service`) is
language-aware and offline-first. It is reachable from:

- `Console → More actions → Dictionary & offline…` (Dictionary panel) and the
  `History` line panel;
- the command palette actions `Open dictionary & offline dictionaries` and
  `Look up word (dictionary)`;
- `Settings → General → Dictionary` for source, tokenizer, local path,
  online fallback, download/import, and installed Yomitan lists;
- the local API `GET /api/dictionary?word=&source=&lang=` when the API is
  enabled.

Source choices are `auto` (default), `offline`, `jmdict`, `yomitan`, `jisho`,
and `all` where applicable. In `auto`, Japanese queries try the offline
JMdict/EDICT index and imported Yomitan dictionaries first; if neither returns
rows and online fallback is enabled, Jisho.org is queried for Japanese/English.
Other languages try imported Yomitan dictionaries first and fail soft to an
empty list rather than guessing. Results merge duplicate word/reading rows
(meanings capped at 3, parts at 2) and include `source`, optional `dictionary`,
`tokens`, and `furigana` metadata.

### JMdict / EDICT offline dictionary

- Press **Download** (or **Update**) in the Dictionary card/panel. It downloads
  `JMdict_e.gz` from `https://www.edrdg.org/pub/Nihongo/JMdict_e.gz` (the
  service also knows `edict2.gz` from the same site) into
  `$XDG_DATA_HOME/crescent/dict` (default `~/.local/share/crescent/dict`),
  validates size/format, parses XML/EDICT safely on a worker thread, and writes
  a compact index (`jmdict_index.json` + metadata). Downloads and parsing never
  block the GUI thread.
- Supported custom input formats: EDICT/EDICT2 text (`word [reading] /meaning/…`),
  JMdict XML (plain or gzip), and simplified JMdict JSON (`{"words": [...]}` or
  a bare entry list). Point `dict_jmdict_path` at a file or directory to use a
  local dictionary instead of the XDG default; an explicit missing/empty file
  reports that in the card and diagnostics.
- Path/environment overrides: `CRESCENT_DICT_DIR` or `CRESCENT_JMDICT_DIR`
  (data directory), `CRESCENT_DICT_CACHE_DIR` (cache directory). Entries are
  parsed lazily into an exact/reading/prefix index with bounded results.
- `crescent --help-engines` and Diagnostics show `JMdict ready|missing`, entry
  count, and the path.

### Yomitan ZIP import

- `Import Yomitan ZIP…` (Dictionary panel or Settings → General → Dictionary)
  accepts a Yomitan dictionary archive containing `index.json` metadata and one
  or more `term_bank_N.json` / `.jsonl` term banks. The archive is read
  in-memory without extracting member paths to disk, rejects path traversal,
  symlinks, and oversized archives (limits: 512 archive members, 64 MiB per
  member, 192 MiB total, 500,000 terms), converts glossary HTML to plain meanings, and
  stores a normalized `0600` JSON copy under
  `$XDG_DATA_HOME/crescent/dict/yomitan` (override `CRESCENT_YOMITAN_DIR`).
- Imported dictionaries are listed with entry counts and can be removed from
  the same card. Empty/invalid archives return an actionable error and leave
  existing dictionaries intact.

### Japanese tokens & furigana

`fugashi` + `unidic-lite` are optional (`pip install '.[dict]'`, Nix
`#with-dict`/`#full`, or Lite `WITH_DICT=1`). When installed, the Japanese
tokenizer toggle adds token `surface`/`reading`/`lemma`/POS metadata and
furigana to dictionary rows in the Dictionary panel (`Tokens` switch). When
absent it degrades to no tokens and diagnostics explain the optional install;
`crescent --help-engines` reports `tokenizer available=True/False`.

### Jisho online fallback

Jisho (`https://jisho.org/api/v1/search/words?keyword=…`) is only queried when
the selected source allows online lookup (`auto`/`jisho`/`all` with online
fallback on) and the query is Japanese or English. Disable
`Settings → General → Dictionary → Online Jisho fallback`
(`dict_online_fallback=false`) or choose `offline`/`jmdict`/`yomitan` to keep
dictionary lookup fully local. A network failure returns no rows, not an error
banner.

## Piper TTS voices and local speech

Text-to-speech engines: `auto`, `espeak-ng`, `espeak`, `spd-say` (speech
dispatcher), `piper`, and optional `edge-tts`. Configure in `Settings → General
→ Speech (TTS)`: **Auto-read**, **Speak text** (translation/source), engine,
rate (words per minute for eSpeak/Piper, percent for edge-tts), voice, **Speak
test**, **Stop**, and optional audio ducking.

- The Nix default package bundles `espeak-ng`, `speech-dispatcher`, and
  `piper-tts`. Flatpak base and Lite AppImage do not bundle TTS binaries; Lite
  can use engines installed on the host `PATH`, while the base Flatpak sandbox
  only sees binaries inside its runtime/app (use Nix for bundled offline TTS in
  a sandbox). `edge-tts` is
  optional online: `pip install '.[tts]'` (or `.[edge-tts]`), Nix
  `#with-tts`/`#full`, Lite `WITH_TTS=1`; it needs a network connection and
  shows a clear missing-dependency message otherwise.
- **Voices**: `Refresh` discovers installed eSpeak voices, speech-dispatcher
  voices, Piper `.onnx` models, and (when the optional package is present) a
  known offline list of edge-tts voice ids. **Speak test** surfaces actual
  synthesis/playback errors (missing engine, bad model path, no audio player)
  instead of failing silently.
- **Piper voice models**: the `Piper voice models` card lists local models in
  `$XDG_DATA_HOME/crescent/tts/piper` (default
  `~/.local/share/crescent/tts/piper`; override `CRESCENT_PIPER_VOICES_DIR`).
  Enter a voice id such as `en_US-lessac-medium` to download the `.onnx` +
  `.onnx.json` from `https://huggingface.co/rhasspy/piper-voices/resolve/main`
  (override base URL with `CRESCENT_PIPER_BASE_URL`), or enter a direct
  `.onnx`/`.onnx.json` URL or local path to import/copy it. **Import** copies a
  local `.onnx` and optional adjacent `.onnx.json` config into the managed
  folder; **Remove** deletes only managed voices. Operations run off the GUI
  thread with progress, cancellation, and size/config validation.
- **Playback**: Piper raw PCM is played through the first available of
  `pw-cat`, `paplay`, or `aplay`; edge-tts/encoded audio uses `pw-play`,
  `paplay`, `ffplay`, `mpv`, `mpg123`, or `aplay`. Optional ducking uses
  `pactl` to lower non-TTS sink inputs to the configured percentage while
  speaking and restores them afterward.
- **edge-tts** text is sent to Microsoft's online speech service. Use a local
  engine if the text must stay offline.

## Translation memory (user corrections)

You can edit a translated line in the Console or History and save it as an
override (`Edit translation` → Save). Overrides are stored per normalized
`(src_lang, dst_lang, source_text)` in
`$XDG_CONFIG_HOME/crescent/translation_memory.json` (or the configured
`translation_memory_path`), atomically with `0600` permissions, and are
checked before providers and the translation cache on future matches,
including file translation. The `TranslationMemory` API
(`crescent.textio.transmem`) supports CSV and TMX 1.4 import/export
(`import_csv`, `export_csv`, `import_tmx`, `export_tmx`, bounded and
DTD/entity-safe), and the controller exposes
`importTranslationMemoryDialog` / `exportTranslationMemoryDialog` slots for the
same exchange. History edits mark the row as edited and update live
display/overlay/TTS/clipboard consistently. The controller also exposes
`removeTranslationMemoryOverride` and `clearTranslationMemory` slots for
automation/manual cleanup and `translationMemoryEntries` for listing entries;
removing all overrides clears the persisted store.

## Quick translate, images, and file translation

`Console → More actions → Quick translate…` (or command palette) opens a panel
for typed/pasted text (`Ctrl+Enter` translates, `Esc` closes), clipboard text,
dropped/opened text or subtitle files, and image files. Results flow through
the same live display, history, overlay, TTS auto-read, clipboard output, and
Anki actions. Dropping files onto the main window routes text/subtitle files to
file translation and images to one-shot OCR.

Structure-preserving file translation supports **TXT, Markdown, JSON, LRC,
SRT, VTT, and ASS/SSA** (plus `.ssa`/`.ass` and `.markdown` in dialogs). Cues,
timestamps, IDs, styles, headers, Markdown prefixes/fences/frontmatter, JSON
shape, and ASS fields are preserved; entries are translated with bounded
concurrency and order preserved. Output is written atomically to
`luna_<name>` next to the source (`ts_<name>` for JSON), so cancellation or a
provider failure leaves the destination untouched and failed lines are reported
instead of silently copied. Image files are decoded safely (PNG, JPEG, WebP,
BMP, TIFF/TIF, GIF; max 32 MiB / 40 megapixels) and routed through one-shot
OCR without overwriting your profile region.

## Anki integration (local AnkiConnect)

Anki export uses the local AnkiConnect add-on (`http://127.0.0.1:8765` by
default; Anki add-on code `2055492159`). Configure host, deck, note type,
Front/Back/Context field names, tags, optional context/sentence content
(`both`/`context`/`sentence`), and duplicate policy (`prevent` default or
`allow`) in `Settings → General → Anki`. `Add to Anki` is available from the
Console, History, and Quick translate panels; `Test Anki`
validates connectivity, the configured deck, note type, and field names and
reports actionable errors for refused connections, missing decks/models/fields,
or duplicates. AnkiConnect stays local unless you point the host at a remote
URL you control.
