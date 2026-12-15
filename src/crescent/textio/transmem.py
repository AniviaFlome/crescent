"""Editable translation memory / user corrections. Stdlib only.

Entries are keyed by normalized ``(src_lang, dst_lang, source_text)`` and
persisted as a 0600 atomic JSON store under the Crescent config directory.
The store is thread-safe so concurrent file-translation workers can consult
it while the GUI thread edits or imports entries.
"""
from __future__ import annotations

import csv
import io
import json
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .. import config as _config_module
from ..atomicio import atomic_write_json, atomic_write_text
from ..config import config_dir

_ORIGINAL_CONFIG_DIR = config_dir

SCHEMA_VERSION = 1
MAX_IMPORT_BYTES = 16 * 1024 * 1024
MAX_ENTRIES = 100_000
MAX_FIELD_CHARS = 50_000
MAX_TMX_DEPTH = 64
_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
_CSV_COLUMNS = ("src_lang", "dst_lang", "src", "dst")
_CSV_ALIASES = {
    "src_lang": "src_lang", "source_lang": "src_lang", "src_language": "src_lang",
    "from_lang": "src_lang",
    "dst_lang": "dst_lang", "target_lang": "dst_lang", "dst_language": "dst_lang",
    "to_lang": "dst_lang",
    "src": "src", "source": "src", "source_text": "src",
    "dst": "dst", "target": "dst", "translation": "dst", "dst_text": "dst",
}


class TranslationMemoryError(ValueError):
    """Raised by low-level parsers for malformed or unsafe import data."""


def translation_memory_path() -> Path:
    """Default persisted store path (XDG config dir, 0600 on write)."""
    resolver = config_dir
    if resolver is _ORIGINAL_CONFIG_DIR:
        # Honor monkeypatched crescent.config.config_dir as well as XDG env.
        resolver = getattr(_config_module, "config_dir", resolver)
    return resolver() / "translation_memory.json"


def _language_aliases() -> dict[str, str]:
    aliases: dict[str, str] = {"auto": "Auto"}
    try:
        from ..languages import LANGUAGES, provider_code
        providers = ("google", "tesseract", "argos", "deepl", "translategemma")
        for name in LANGUAGES:
            aliases[name.lower()] = name
            for provider in providers:
                try:
                    code = provider_code(provider, name)
                except Exception:
                    code = None
                if code:
                    aliases.setdefault(str(code).lower(), name)
    except Exception:
        pass
    aliases.update({
        "jp": "Japanese", "jpn": "Japanese", "ja-jp": "Japanese",
        "eng": "English", "en-us": "English", "en-gb": "English",
        "zh": "Chinese (Simplified)", "zh-cn": "Chinese (Simplified)",
        "zh-hans": "Chinese (Simplified)", "zh-sg": "Chinese (Simplified)",
        "zh-tw": "Chinese (Traditional)", "zh-hant": "Chinese (Traditional)",
        "zh-hk": "Chinese (Traditional)",
        "fre": "French", "fra": "French", "ger": "German", "deu": "German",
        "spa": "Spanish", "por": "Portuguese", "ita": "Italian",
        "rus": "Russian", "ukr": "Ukrainian", "tur": "Turkish",
        "dut": "Dutch", "nld": "Dutch", "pol": "Polish",
        "cze": "Czech", "ces": "Czech", "swe": "Swedish", "dan": "Danish",
        "nor": "Norwegian", "fin": "Finnish", "gre": "Greek", "ell": "Greek",
        "ara": "Arabic", "heb": "Hebrew", "hin": "Hindi", "tha": "Thai",
        "vie": "Vietnamese", "ind": "Indonesian", "rum": "Romanian",
        "ron": "Romanian", "hun": "Hungarian", "bul": "Bulgarian",
    })
    return aliases


_ALIASES = _language_aliases()


def normalize_language(lang) -> str:
    """Canonicalize language names/codes for stable keys and TMX exchange."""
    raw = str(lang or "").strip()
    if not raw:
        return ""
    low = raw.lower().replace("_", "-")
    if low in _ALIASES:
        return _ALIASES[low]
    # Match BCP-47 regional variants such as ja-JP or fr-CA.
    if "-" in low:
        base = low.split("-", 1)[0]
        if base in _ALIASES:
            return _ALIASES[base]
    return raw


def language_code(lang) -> str:
    """Return a BCP-47-ish code for TMX xml:lang attributes."""
    canonical = normalize_language(lang)
    if not canonical:
        return "und"
    try:
        from ..languages import provider_code
        code = provider_code("google", canonical)
        if code:
            return str(code)
    except Exception:
        pass
    low = canonical.lower().replace("_", "-")
    if low in _ALIASES:
        # Prefer a short code when the input was a canonical language name.
        return {
            "Japanese": "ja", "English": "en", "French": "fr",
            "German": "de", "Spanish": "es", "Portuguese": "pt",
            "Italian": "it", "Russian": "ru", "Korean": "ko",
            "Turkish": "tr", "Dutch": "nl", "Polish": "pl",
            "Chinese (Simplified)": "zh-CN",
            "Chinese (Traditional)": "zh-TW",
        }.get(canonical, low)
    return low


def normalize_source_text(text) -> str:
    """Normalize source text while preserving meaningful line breaks.

    Unicode NFC, CRLF/CR -> LF, whitespace collapsed per line, outer
    whitespace stripped. Identical to what OCR/text/file callers send.
    """
    raw = str(text or "")
    raw = unicodedata.normalize("NFC", raw)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in raw.split("\n")]
    return "\n".join(lines).strip()


def normalize_key(src_lang, dst_lang, source_text) -> tuple[str, str, str]:
    return (
        normalize_language(src_lang).casefold(),
        normalize_language(dst_lang).casefold(),
        normalize_source_text(source_text),
    )


def _clean_dst(text) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()


@dataclass
class TranslationMemoryEntry:
    src_lang: str
    dst_lang: str
    src: str
    dst: str
    provider: str = "memory"
    note: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    uses: int = 0
    metadata: dict = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str, str]:
        return normalize_key(self.src_lang, self.dst_lang, self.src)

    def to_dict(self) -> dict:
        return {
            "src_lang": self.src_lang,
            "dst_lang": self.dst_lang,
            "src": self.src,
            "dst": self.dst,
            "provider": self.provider,
            "note": self.note,
            "created_at": float(self.created_at),
            "updated_at": float(self.updated_at),
            "uses": int(self.uses),
            "metadata": dict(self.metadata or {}),
        }

    @classmethod
    def from_dict(cls, data: dict) -> TranslationMemoryEntry | None:
        if not isinstance(data, dict):
            return None
        src_lang = normalize_language(data.get("src_lang", ""))
        dst_lang = normalize_language(data.get("dst_lang", ""))
        src = normalize_source_text(data.get("src", ""))
        dst = _clean_dst(data.get("dst", ""))
        if not src_lang or not dst_lang or not src or not dst:
            return None
        if (len(src) > MAX_FIELD_CHARS or len(dst) > MAX_FIELD_CHARS):
            return None
        try:
            created = float(data.get("created_at", 0.0) or 0.0)
        except (TypeError, ValueError):
            created = 0.0
        try:
            updated = float(data.get("updated_at", created) or created)
        except (TypeError, ValueError):
            updated = created
        try:
            uses = max(0, int(data.get("uses", 0) or 0))
        except (TypeError, ValueError):
            uses = 0
        metadata = data.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        now = time.time()
        return cls(
            src_lang=src_lang, dst_lang=dst_lang, src=src, dst=dst,
            provider=str(data.get("provider", "") or "memory"),
            note=str(data.get("note", "") or ""),
            created_at=created or now, updated_at=updated or created or now,
            uses=uses, metadata=dict(metadata),
        )


def _check_text_lengths(*values: str) -> None:
    for value in values:
        if len(value) > MAX_FIELD_CHARS:
            raise TranslationMemoryError(
                f"translation memory field exceeds {MAX_FIELD_CHARS} characters")


def export_csv_text(entries) -> str:
    """Serialize entries to UTF-8 CSV with canonical header order."""
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(_CSV_COLUMNS)
    for entry in entries or []:
        writer.writerow([
            entry.src_lang, entry.dst_lang, entry.src, entry.dst,
        ])
    return out.getvalue()


def parse_csv_text(text: str) -> list[TranslationMemoryEntry]:
    """Parse CSV memory rows, skipping malformed rows fail-soft."""
    raw = str(text or "")
    if "\ufeff" in raw[:1]:
        raw = raw[1:]
    if len(raw.encode("utf-8", errors="replace")) > MAX_IMPORT_BYTES:
        raise TranslationMemoryError("CSV exceeds size limit")
    reader = csv.reader(io.StringIO(raw, newline=""))
    entries: list[TranslationMemoryEntry] = []
    try:
        rows = iter(reader)
        header = next(rows, None)
    except csv.Error as exc:
        raise TranslationMemoryError(f"malformed CSV: {exc}") from exc
    if header is None:
        return entries
    normalized = [str(col or "").strip().lower() for col in header]
    columns: dict[str, int] = {}
    for idx, name in enumerate(normalized):
        canonical = _CSV_ALIASES.get(name)
        if canonical and canonical not in columns:
            columns[canonical] = idx
    if any(col not in columns for col in _CSV_COLUMNS):
        raise TranslationMemoryError(
            "CSV header must contain src_lang,dst_lang,src,dst")
    max_index = max(columns.values())
    try:
        for row in rows:
            if not row or all(not str(cell or "").strip() for cell in row):
                continue
            if len(row) != len(header) or len(row) <= max_index:
                continue
            src_lang = normalize_language(row[columns["src_lang"]])
            dst_lang = normalize_language(row[columns["dst_lang"]])
            src = normalize_source_text(row[columns["src"]])
            dst = _clean_dst(row[columns["dst"]])
            if not src_lang or not dst_lang or not src or not dst:
                continue
            if len(src) > MAX_FIELD_CHARS or len(dst) > MAX_FIELD_CHARS:
                continue
            entries.append(TranslationMemoryEntry(
                src_lang=src_lang, dst_lang=dst_lang, src=src, dst=dst))
            if len(entries) >= MAX_ENTRIES:
                break
    except csv.Error:
        # Keep all rows parsed before the malformed tail.
        pass
    return entries


def _local_name(tag: str) -> str:
    return str(tag or "").split("}", 1)[-1]


def _attr_local(element: ET.Element, name: str) -> str:
    for key, value in element.attrib.items():
        if key == name or key.endswith(f"}}{name}"):
            return str(value or "")
    return ""


def _check_xml_depth(root: ET.Element) -> None:
    stack = [(root, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_TMX_DEPTH:
            raise TranslationMemoryError("TMX nesting exceeds safety limit")
        for child in list(node):
            stack.append((child, depth + 1))


def parse_tmx_text(text: str) -> list[TranslationMemoryEntry]:
    """Parse TMX safely (no DTD/entities, bounded size/depth)."""
    raw = str(text or "")
    if "\ufeff" in raw[:1]:
        raw = raw[1:]
    if len(raw.encode("utf-8", errors="replace")) > MAX_IMPORT_BYTES:
        raise TranslationMemoryError("TMX exceeds size limit")
    lowered = raw.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise TranslationMemoryError(
            "TMX DTD/entity declarations are not allowed")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise TranslationMemoryError(f"malformed TMX: {exc}") from exc
    if _local_name(root.tag).lower() != "tmx":
        raise TranslationMemoryError("TMX root element must be <tmx>")
    _check_xml_depth(root)
    header_src = ""
    for child in list(root):
        if _local_name(child.tag).lower() == "header":
            header_src = normalize_language(
                _attr_local(child, "srclang") or child.attrib.get("srclang", ""))
            break
    entries: list[TranslationMemoryEntry] = []
    for tu in root.iter():
        if _local_name(tu.tag).lower() != "tu":
            continue
        provider = "memory"
        note = ""
        for child in list(tu):
            if _local_name(child.tag).lower() == "prop":
                ptype = _attr_local(child, "type").lower()
                ptext = str(child.text or "").strip()
                if ptype == "provider" and ptext:
                    provider = ptext[:80]
                elif ptype == "note" and ptext:
                    note = ptext[:400]
        variants: list[tuple[str, str]] = []
        for child in tu.iter():
            if _local_name(child.tag).lower() != "tuv":
                continue
            lang = normalize_language(
                _attr_local(child, "lang") or _attr_local(child, "xml:lang"))
            seg_text = ""
            for seg in child.iter():
                if _local_name(seg.tag).lower() == "seg":
                    seg_text = "".join(seg.itertext())
                    break
            if not lang or not seg_text.strip():
                continue
            variants.append((lang, seg_text))
        if len(variants) < 2:
            continue
        if header_src:
            matching = next(
                (i for i, (lang, _text) in enumerate(variants)
                 if lang.casefold() == header_src.casefold()), None)
            if matching is not None and matching != 0:
                variants.insert(0, variants.pop(matching))
        src_lang, src_raw = variants[0]
        src = normalize_source_text(src_raw)
        if not src or len(src) > MAX_FIELD_CHARS:
            continue
        for dst_lang, dst_raw in variants[1:]:
            if dst_lang == src_lang:
                continue
            dst = _clean_dst(dst_raw)
            if not dst or len(dst) > MAX_FIELD_CHARS:
                continue
            entries.append(TranslationMemoryEntry(
                src_lang=src_lang, dst_lang=dst_lang, src=src, dst=dst,
                provider=provider, note=note))
            if len(entries) >= MAX_ENTRIES:
                return entries
    return entries


def export_tmx_text(entries) -> str:
    """Serialize entries as valid TMX 1.4 XML (ElementTree escapes text)."""
    entries = list(entries or [])
    root = ET.Element("tmx", {"version": "1.4"})
    srclang = "und"
    if entries:
        srclang = language_code(entries[0].src_lang)
    ET.SubElement(root, "header", {
        "creationtool": "Crescent",
        "creationtoolversion": "0.2.0",
        "datatype": "plaintext",
        "segtype": "sentence",
        "adminlang": "en",
        "srclang": srclang or "und",
        "o-tmf": "Crescent Translation Memory",
    })
    body = ET.SubElement(root, "body")
    for idx, entry in enumerate(entries, 1):
        tu = ET.SubElement(body, "tu", {"tuid": f"crescent-{idx}"})
        if entry.provider:
            prop = ET.SubElement(tu, "prop", {"type": "provider"})
            prop.text = str(entry.provider)
        if entry.note:
            prop = ET.SubElement(tu, "prop", {"type": "note"})
            prop.text = str(entry.note)
        for lang, text in (
                (entry.src_lang, entry.src), (entry.dst_lang, entry.dst)):
            tuv = ET.SubElement(tu, "tuv", {_XML_LANG: language_code(lang)})
            seg = ET.SubElement(tuv, "seg")
            seg.text = str(text)
    try:
        ET.indent(root, space="  ")
    except Exception:
        pass
    xml = ET.tostring(root, encoding="unicode", xml_declaration=False)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + xml + "\n"


class TranslationMemory:
    """Thread-safe, persisted translation-memory override store."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else translation_memory_path()
        self._lock = threading.RLock()
        self._entries: dict[tuple[str, str, str], TranslationMemoryEntry] = {}
        self._hits = 0
        self._misses = 0
        self._lookups = 0
        self._load_error = ""
        self._stat_sig: tuple[int, int, int] | None = None
        self._loaded = False
        self.last_import_errors: list[str] = []
        self._load()

    # -- persistence -------------------------------------------------------
    def _file_sig(self) -> tuple[int, int, int] | None:
        try:
            st = self.path.stat()
            return (int(st.st_mtime_ns), int(st.st_size), int(st.st_ino))
        except OSError:
            return None

    def _load(self) -> None:
        with self._lock:
            entries: dict[tuple[str, str, str], TranslationMemoryEntry] = {}
            self._load_error = ""
            sig = self._file_sig()
            if sig is not None:
                try:
                    raw = self.path.read_text(encoding="utf-8")
                    data = json.loads(raw)
                    rows = (data.get("entries") if isinstance(data, dict)
                            else data)
                    if not isinstance(rows, list):
                        raise TypeError("translation memory store is not a list")
                    for row in rows[:MAX_ENTRIES]:
                        entry = TranslationMemoryEntry.from_dict(row)
                        if entry is not None:
                            entries[entry.key] = entry
                except Exception as exc:
                    self._load_error = f"{type(exc).__name__}: {exc}"[:200]
            self._entries = entries
            self._stat_sig = sig
            self._loaded = True

    def _refresh_if_changed(self) -> None:
        sig = self._file_sig()
        if sig != self._stat_sig:
            self._load()

    def reload(self) -> None:
        with self._lock:
            self._load()

    def save(self) -> bool:
        with self._lock:
            payload = {
                "version": SCHEMA_VERSION,
                "updated_at": time.time(),
                "entries": [e.to_dict() for e in self._entries.values()],
            }
            try:
                atomic_write_json(self.path, payload, mode=0o600)
                self._stat_sig = self._file_sig()
                self._loaded = True
                self._load_error = ""
                return True
            except Exception:
                return False

    def flush(self) -> bool:
        return self.save()

    # -- CRUD / lookup -----------------------------------------------------
    def add(self, src_lang: str, dst_lang: str, src: str, dst: str, *,
            provider: str = "memory", note: str = "", metadata: dict | None = None,
            overwrite: bool = True) -> TranslationMemoryEntry | None:
        sl = normalize_language(src_lang)
        dl = normalize_language(dst_lang)
        st = normalize_source_text(src)
        dt = _clean_dst(dst)
        if not sl or not dl or not st or not dt:
            return None
        _check_text_lengths(st, dt)
        key = (sl.casefold(), dl.casefold(), st)
        now = time.time()
        with self._lock:
            self._refresh_if_changed()
            existing = self._entries.get(key)
            if existing is not None and not overwrite:
                return existing
            entry = TranslationMemoryEntry(
                src_lang=sl, dst_lang=dl, src=st, dst=dt,
                provider=str(provider or "memory"),
                note=str(note or ""),
                created_at=existing.created_at if existing is not None else now,
                updated_at=now,
                uses=existing.uses if existing is not None else 0,
                metadata=dict(existing.metadata if existing is not None else
                              (metadata or {})),
            )
            if metadata:
                entry.metadata.update(metadata)
            self._entries[key] = entry
            if len(self._entries) > MAX_ENTRIES:
                # Drop the least-recently updated entry deterministically.
                oldest_key = min(
                    self._entries, key=lambda k: self._entries[k].updated_at)
                if oldest_key != key:
                    self._entries.pop(oldest_key, None)
            self.save()
            return entry

    def store(self, src_lang: str, dst_lang: str, src: str, dst: str, **kwargs):
        """Alias for add/upsert."""
        return self.add(src_lang, dst_lang, src, dst, **kwargs)

    def update(self, src_lang: str, dst_lang: str, src: str, dst: str, *,
               provider: str | None = None, note: str | None = None,
               metadata: dict | None = None) -> TranslationMemoryEntry | None:
        sl = normalize_language(src_lang)
        dl = normalize_language(dst_lang)
        st = normalize_source_text(src)
        dt = _clean_dst(dst)
        if not sl or not dl or not st or not dt:
            return None
        _check_text_lengths(st, dt)
        key = (sl.casefold(), dl.casefold(), st)
        with self._lock:
            self._refresh_if_changed()
            entry = self._entries.get(key)
            if entry is None:
                return None
            entry.dst = dt
            entry.updated_at = time.time()
            if provider is not None:
                entry.provider = str(provider or "memory")
            if note is not None:
                entry.note = str(note or "")
            if metadata:
                entry.metadata.update(metadata)
            self.save()
            return entry

    def get(self, src_lang: str, dst_lang: str,
            src: str) -> TranslationMemoryEntry | None:
        key = normalize_key(src_lang, dst_lang, src)
        if not key[0] or not key[1] or not key[2]:
            return None
        with self._lock:
            self._refresh_if_changed()
            return self._entries.get(key)

    def lookup(self, src_lang: str, dst_lang: str, src: str) -> str | None:
        key = normalize_key(src_lang, dst_lang, src)
        if not key[0] or not key[1] or not key[2]:
            return None
        with self._lock:
            self._refresh_if_changed()
            self._lookups += 1
            entry = self._entries.get(key)
            if entry is None:
                self._misses += 1
                return None
            self._hits += 1
            entry.uses += 1
            return entry.dst

    def remove(self, src_lang: str, dst_lang: str, src: str) -> bool:
        key = normalize_key(src_lang, dst_lang, src)
        with self._lock:
            self._refresh_if_changed()
            removed = self._entries.pop(key, None) is not None
            if removed:
                self.save()
            return removed

    def clear(self) -> int:
        with self._lock:
            self._refresh_if_changed()
            count = len(self._entries)
            self._entries.clear()
            self._hits = self._misses = self._lookups = 0
            self.save()
            return count

    def __len__(self) -> int:
        with self._lock:
            self._refresh_if_changed()
            return len(self._entries)

    def __contains__(self, item) -> bool:
        if isinstance(item, tuple) and len(item) == 3:
            return self.get(item[0], item[1], item[2]) is not None
        return False

    @property
    def entries(self) -> list[TranslationMemoryEntry]:
        with self._lock:
            self._refresh_if_changed()
            return list(self._entries.values())

    def list(self, src_lang: str | None = None, dst_lang: str | None = None,
             query: str | None = None, *, limit: int | None = None,
             offset: int = 0) -> list[TranslationMemoryEntry]:
        with self._lock:
            self._refresh_if_changed()
            items = list(self._entries.values())
        if src_lang:
            wanted = normalize_language(src_lang).casefold()
            items = [e for e in items if e.src_lang.casefold() == wanted]
        if dst_lang:
            wanted = normalize_language(dst_lang).casefold()
            items = [e for e in items if e.dst_lang.casefold() == wanted]
        if query:
            needle = str(query).casefold()
            items = [
                e for e in items
                if needle in e.src.casefold()
                or needle in e.dst.casefold()
                or needle in e.note.casefold()
            ]
        start = max(0, int(offset or 0))
        if limit is not None:
            return items[start:start + max(0, int(limit))]
        return items[start:]

    def search(self, query: str, *, src_lang: str | None = None,
               dst_lang: str | None = None, limit: int = 100,
               case_sensitive: bool = False) -> list[TranslationMemoryEntry]:
        needle = str(query or "")
        if not needle:
            return []
        with self._lock:
            self._refresh_if_changed()
            items = list(self._entries.values())
        if src_lang:
            wanted = normalize_language(src_lang).casefold()
            items = [e for e in items if e.src_lang.casefold() == wanted]
        if dst_lang:
            wanted = normalize_language(dst_lang).casefold()
            items = [e for e in items if e.dst_lang.casefold() == wanted]
        hay = needle if case_sensitive else needle.casefold()
        out: list[TranslationMemoryEntry] = []
        for entry in items:
            fields = (entry.src, entry.dst, entry.note, entry.provider)
            if not case_sensitive:
                fields = tuple(str(f).casefold() for f in fields)
            if any(hay in str(f) for f in fields):
                out.append(entry)
                if len(out) >= max(0, int(limit)):
                    break
        return out

    def stats(self) -> dict:
        with self._lock:
            self._refresh_if_changed()
            entries = list(self._entries.values())
            pairs: dict[str, int] = {}
            languages: set[str] = set()
            for entry in entries:
                label = f"{entry.src_lang}→{entry.dst_lang}"
                pairs[label] = pairs.get(label, 0) + 1
                languages.add(entry.src_lang)
                languages.add(entry.dst_lang)
            try:
                disk_bytes = int(self.path.stat().st_size)
            except OSError:
                disk_bytes = 0
            total = self._lookups
            return {
                "entries": len(entries),
                "count": len(entries),
                "lookups": total,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": (self._hits / total) if total else 0.0,
                "pairs": pairs,
                "languages": sorted(languages),
                "disk_bytes": disk_bytes,
                "disk_present": self.path.exists(),
                "path": str(self.path),
                "load_error": self._load_error,
                "schema_version": SCHEMA_VERSION,
            }

    # -- CSV / TMX exchange ------------------------------------------------
    def _read_source_text(self, source, *, encoding: str = "utf-8") -> str:
        if hasattr(source, "read"):
            data = source.read()
            if isinstance(data, bytes):
                if len(data) > MAX_IMPORT_BYTES:
                    raise TranslationMemoryError("import exceeds size limit")
                return data.decode(encoding)
            text = str(data or "")
            if len(text.encode("utf-8", errors="replace")) > MAX_IMPORT_BYTES:
                raise TranslationMemoryError("import exceeds size limit")
            return text
        if isinstance(source, (Path,)):
            path = source
            try:
                if path.stat().st_size > MAX_IMPORT_BYTES:
                    raise TranslationMemoryError("import file exceeds size limit")
                return path.read_text(encoding=encoding)
            except TranslationMemoryError:
                raise
            except Exception as exc:
                raise TranslationMemoryError(f"cannot read {path}: {exc}") from exc
        raw = str(source or "")
        # Existing-path strings are files; strings containing newlines or a
        # CSV/XML marker are literal content.
        looks_like_text = ("\n" in raw or "\r" in raw or raw.lstrip().startswith("<")
                           or raw.lstrip().lower().startswith("src_lang,"))
        if not looks_like_text:
            path = Path(raw)
            try:
                if path.exists() and path.is_file():
                    if path.stat().st_size > MAX_IMPORT_BYTES:
                        raise TranslationMemoryError(
                            "import file exceeds size limit")
                    return path.read_text(encoding=encoding)
            except TranslationMemoryError:
                raise
            except OSError:
                pass
        encoded_len = len(raw.encode("utf-8", errors="replace"))
        if encoded_len > MAX_IMPORT_BYTES:
            raise TranslationMemoryError("import exceeds size limit")
        return raw

    def _import_entries(self, entries: list[TranslationMemoryEntry],
                        *, replace: bool) -> int:
        if not entries and not replace:
            return 0
        now = time.time()
        with self._lock:
            self._refresh_if_changed()
            if replace:
                self._entries.clear()
            count = 0
            for parsed in entries:
                key = parsed.key
                existing = self._entries.get(key)
                self._entries[key] = TranslationMemoryEntry(
                    src_lang=parsed.src_lang, dst_lang=parsed.dst_lang,
                    src=parsed.src, dst=parsed.dst,
                    provider=parsed.provider or "memory",
                    note=parsed.note,
                    created_at=existing.created_at if existing is not None else now,
                    updated_at=now,
                    uses=existing.uses if existing is not None else 0,
                    metadata=dict(existing.metadata if existing is not None else {}),
                )
                count += 1
            while len(self._entries) > MAX_ENTRIES:
                oldest_key = min(
                    self._entries, key=lambda k: self._entries[k].updated_at)
                self._entries.pop(oldest_key, None)
            self.save()
            return count

    def export_csv(self, path: Path | str, *,
                   src_lang: str | None = None,
                   dst_lang: str | None = None) -> int:
        entries = self.list(src_lang=src_lang, dst_lang=dst_lang)
        text = export_csv_text(entries)
        atomic_write_text(Path(path), text, 0o600)
        return len(entries)

    def export_csv_text(self, *, src_lang: str | None = None,
                        dst_lang: str | None = None) -> str:
        return export_csv_text(self.list(src_lang=src_lang, dst_lang=dst_lang))

    def import_csv(self, source, *, replace: bool = False) -> int:
        self.last_import_errors = []
        try:
            text = self._read_source_text(source, encoding="utf-8-sig")
            parsed = parse_csv_text(text)
        except Exception as exc:
            self.last_import_errors.append(
                f"CSV import failed: {exc}"[:240])
            return 0
        count = self._import_entries(parsed, replace=replace)
        if not parsed:
            self.last_import_errors.append("CSV import contained no valid rows")
        return count

    def export_tmx(self, path: Path | str, *,
                   src_lang: str | None = None,
                   dst_lang: str | None = None) -> int:
        entries = self.list(src_lang=src_lang, dst_lang=dst_lang)
        text = export_tmx_text(entries)
        atomic_write_text(Path(path), text, 0o600)
        return len(entries)

    def export_tmx_text(self, *, src_lang: str | None = None,
                        dst_lang: str | None = None) -> str:
        return export_tmx_text(self.list(src_lang=src_lang, dst_lang=dst_lang))

    def import_tmx(self, source, *, replace: bool = False) -> int:
        self.last_import_errors = []
        try:
            text = self._read_source_text(source, encoding="utf-8-sig")
            parsed = parse_tmx_text(text)
        except Exception as exc:
            self.last_import_errors.append(
                f"TMX import failed: {exc}"[:240])
            return 0
        count = self._import_entries(parsed, replace=replace)
        if not parsed:
            self.last_import_errors.append("TMX import contained no valid units")
        return count

    def import_auto(self, source, *, replace: bool = False) -> int:
        """Choose CSV vs TMX from extension/content."""
        name = ""
        if isinstance(source, (Path, str)):
            name = str(source).lower()
        if name.endswith((".tmx", ".xml")):
            return self.import_tmx(source, replace=replace)
        if name.endswith(".csv"):
            return self.import_csv(source, replace=replace)
        try:
            text = self._read_source_text(source)
        except Exception:
            text = str(source or "")
        if "<tmx" in text.lower() or "<tu" in text.lower():
            return self.import_tmx(text, replace=replace)
        return self.import_csv(text, replace=replace)


def export_csv(memory_or_entries, path, **kwargs) -> int:
    if hasattr(memory_or_entries, "export_csv"):
        return memory_or_entries.export_csv(path, **kwargs)
    entries = list(memory_or_entries or [])
    atomic_write_text(Path(path), export_csv_text(entries), 0o600)
    return len(entries)


def import_csv(memory, source, *, replace: bool = False) -> int:
    return memory.import_csv(source, replace=replace)


def export_tmx(memory_or_entries, path, **kwargs) -> int:
    if hasattr(memory_or_entries, "export_tmx"):
        return memory_or_entries.export_tmx(path, **kwargs)
    entries = list(memory_or_entries or [])
    atomic_write_text(Path(path), export_tmx_text(entries), 0o600)
    return len(entries)


def import_tmx(memory, source, *, replace: bool = False) -> int:
    return memory.import_tmx(source, replace=replace)


# Convenience aliases used by callers that prefer shorter names.
TransMem = TranslationMemory
TranslationMemoryStore = TranslationMemory
