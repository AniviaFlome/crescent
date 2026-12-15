"""Offline JMdict / EDICT dictionary cache, parser and search index.

The dictionary is downloaded once into an XDG data directory (or a custom
path), validated, then converted into a compact JSON index. Every failure —
offline, truncated download, checksum mismatch, malformed XML/JSON — is
fail-soft and never raises at the API boundary.

Supported inputs:
* EDICT / EDICT2 text (``word [reading] /meaning/.../``)
* JMdict XML (plain or gzip-compressed; safe stdlib ``ElementTree`` parsing
  with a tolerant fallback for malformed/entity-heavy documents)
* JMdict simplified JSON (``{"words": [...]}`` or a bare entry list)

Downloads and parsing are blocking file/network operations. Callers on the
GUI thread must run them on a worker thread (the UI worker does).
"""
from __future__ import annotations

import bisect
import gzip
import hashlib
import html
import io
import json
import os
import re
import tempfile
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from ..atomicio import atomic_write_json

#: Remote definitions. Compressed sizes are guarded; normalized entry counts
#: provide a cheap sanity check after decompression/parsing.
SOURCES: dict[str, dict] = {
    "jmdict": {
        "url": "https://www.edrdg.org/pub/Nihongo/JMdict_e.gz",
        "filename": "JMdict_e.gz",
        "format": "jmdict",
        "min_bytes": 8,
        "max_bytes": 128 * 1024 * 1024,
    },
    "edict2": {
        "url": "https://www.edrdg.org/pub/Nihongo/edict2.gz",
        "filename": "edict2.gz",
        "format": "edict",
        "min_bytes": 8,
        "max_bytes": 64 * 1024 * 1024,
    },
}
DEFAULT_SOURCE = "jmdict"
_MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
_INDEX_VERSION = 1
_ENTITY_LIMIT = 512 * 1024


def data_dir() -> Path:
    """XDG data/cache directory for offline dictionary files."""
    override = (os.environ.get("CRESCENT_DICT_DIR")
                or os.environ.get("CRESCENT_JMDICT_DIR") or "").strip()
    if override:
        return Path(override).expanduser()
    data_home = (os.environ.get("XDG_DATA_HOME") or "").strip()
    if data_home:
        return Path(data_home) / "crescent" / "dict"
    cache_home = (os.environ.get("XDG_CACHE_HOME") or "").strip()
    if cache_home:
        return Path(cache_home) / "crescent" / "dict"
    return Path.home() / ".local" / "share" / "crescent" / "dict"


def cache_dir() -> Path:
    """XDG cache directory (kept distinct for callers that want raw cache)."""
    override = (os.environ.get("CRESCENT_DICT_CACHE_DIR") or "").strip()
    if override:
        return Path(override).expanduser()
    base = (os.environ.get("XDG_CACHE_HOME") or "").strip()
    if not base:
        base = str(Path.home() / ".cache")
    return Path(base) / "crescent" / "dict"


def normalize_source(source: str | None) -> str:
    low = str(source or "").strip().lower()
    if low in ("", "auto"):
        return DEFAULT_SOURCE
    if low == "edict":
        return "edict2"
    if low in SOURCES:
        return low
    return DEFAULT_SOURCE


def _cap_list(values: list[str], limit: int) -> list[str]:
    out: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def _row(word: str, reading: str, meanings: list[str], parts: list[str],
         source: str = "jmdict") -> dict | None:
    word = str(word or "").strip()
    reading = str(reading or "").strip()
    if not word and not reading:
        return None
    meaning_list = _cap_list(meanings, 3)
    if not meaning_list:
        return None
    return {
        "word": word or reading,
        "reading": reading or word,
        "meanings": meaning_list,
        "parts": _cap_list(parts, 2),
        "source": source,
    }


# ---------------------------------------------------------------------------
# EDICT / EDICT2 parsing
# ---------------------------------------------------------------------------

_EDICT_POS = re.compile(r"^\(([^)]*)\)\s*")
_EDICT_HEAD = re.compile(r"^(?P<surface>.*?)\s*\[(?P<reading>[^\]]+)\]\s*$")


def parse_edict(text: str | bytes) -> list[dict]:
    """Parse standard EDICT / EDICT2 lines into row dictionaries.

    Malformed lines are skipped; Unicode, BOM, CRLF and ``(P)`` priority
    markers are handled. Output is capped like the online Jisho rows
    (meanings <= 3, parts <= 2).
    """
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    rows: list[dict] = []
    for raw in str(text or "").splitlines():
        line = raw.lstrip("\ufeff").strip()
        if not line or line.startswith("#"):
            continue
        segments = line.split("/")
        if len(segments) < 3:
            continue
        head = segments[0].strip()
        if not head:
            continue
        surface = head
        reading = ""
        match = _EDICT_HEAD.match(head)
        if match:
            surface = match.group("surface").strip()
            reading_raw = match.group("reading")
            readings = []
            for item in reading_raw.split(";"):
                clean = re.sub(r"\([^)]*\)", "", item).strip()
                if clean:
                    readings.append(clean)
            reading = readings[0] if readings else ""
        # Some EDICT entries list surface variants separated by ';'.
        if ";" in surface:
            surface = surface.split(";", 1)[0].strip()
        meanings: list[str] = []
        parts: list[str] = []
        for segment in segments[1:]:
            meaning = segment.strip()
            if not meaning:
                continue
            # Leading part-of-speech markers like "(n)" or "(v1,vt)".
            while True:
                pos_match = _EDICT_POS.match(meaning)
                if not pos_match:
                    break
                for tag in pos_match.group(1).split(","):
                    tag = tag.strip()
                    if tag and not tag.isdigit() and tag not in parts:
                        parts.append(tag)
                meaning = meaning[pos_match.end():].strip()
            if not meaning:
                continue
            meanings.append(meaning)
        row = _row(surface, reading, meanings, parts, source="jmdict")
        if row is not None:
            rows.append(row)
    return rows


parse_edict2 = parse_edict


# ---------------------------------------------------------------------------
# JMdict XML / JSON parsing
# ---------------------------------------------------------------------------

_SAFE_XML_LIMIT = 256 * 1024 * 1024


def _local_name(tag: str) -> str:
    return str(tag or "").rsplit("}", 1)[-1]


def _xml_texts(elem, path: str) -> list[str]:
    out: list[str] = []
    try:
        for node in elem.findall(path):
            text = "".join(node.itertext()).strip()
            if text:
                out.append(text)
    except Exception:
        pass
    return out


def _entry_from_xml_element(elem) -> dict | None:
    kebs = _xml_texts(elem, "./k_ele/keb")
    rebs = _xml_texts(elem, "./r_ele/reb")
    meanings: list[str] = []
    parts: list[str] = []
    senses = []
    try:
        senses = list(elem.findall("./sense"))
    except Exception:
        senses = []
    for sense in senses:
        meanings.extend(_xml_texts(sense, "./gloss"))
        parts.extend(_xml_texts(sense, "./pos"))
    word = kebs[0] if kebs else (rebs[0] if rebs else "")
    reading = rebs[0] if rebs else ""
    return _row(word, reading, meanings, parts, source="jmdict")


def _parse_jmdict_xml_fallback(text: str) -> list[dict]:
    """Tolerant regex fallback for slightly malformed XML documents."""
    rows: list[dict] = []
    for match in re.finditer(r"<entry\b[^>]*>(.*?)</entry>", text, re.DOTALL):
        block = match.group(1)

        def texts(tag: str, block: str = block) -> list[str]:
            out = []
            for m in re.finditer(
                    rf"<{tag}\b[^>]*>(.*?)</{tag}>", block, re.DOTALL):
                raw = re.sub(r"<[^>]+>", "", m.group(1))
                value = html.unescape(raw).strip()
                if value:
                    out.append(value)
            return out

        word = (texts("keb") or texts("reb") or [""])[0]
        reading = (texts("reb") or [""])[0]
        row = _row(word, reading, texts("gloss"), texts("pos"),
                   source="jmdict")
        if row is not None:
            rows.append(row)
    return rows


def parse_jmdict_xml(data: bytes | str) -> list[dict]:
    """Parse JMdict XML safely with stdlib ElementTree.

    External entities are never fetched. ``IterParse`` returns any complete
    entries parsed before a malformed tail; a tolerant regex fallback covers
    documents ElementTree rejects outright (e.g. unknown entity references).
    """
    if isinstance(data, str):
        raw_bytes = data.encode("utf-8", errors="replace")
        text = data
    else:
        raw_bytes = bytes(data or b"")
        text = raw_bytes.decode("utf-8", errors="replace")
    if not raw_bytes or len(raw_bytes) > _SAFE_XML_LIMIT:
        return []
    # Reject external entity declarations outright (XXE/network fetch).
    lower = text[:65536].lower()
    if "<!entity" in lower and ("system" in lower or "public" in lower):
        return []
    if len(text) > _ENTITY_LIMIT and lower.count("<!entity") > 200:
        return []
    rows: list[dict] = []
    try:
        stream = io.BytesIO(raw_bytes)
        for _event, elem in ET.iterparse(stream, events=("end",)):
            if _local_name(elem.tag) != "entry":
                continue
            try:
                row = _entry_from_xml_element(elem)
            except Exception:
                row = None
            if row is not None:
                rows.append(row)
            elem.clear()
        return rows
    except (ET.ParseError, ValueError, RecursionError):
        if rows:
            return rows
        return _parse_jmdict_xml_fallback(text)
    except Exception:
        return rows or _parse_jmdict_xml_fallback(text)


def parse_jmdict_json(data: bytes | str | dict | list) -> list[dict]:
    """Parse simplified JMdict JSON (or a Jisho-like variant). Fail-soft."""
    try:
        if isinstance(data, (bytes, bytearray)):
            obj = json.loads(bytes(data).decode("utf-8", errors="replace"))
        elif isinstance(data, str):
            obj = json.loads(data)
        else:
            obj = data
    except Exception:
        return []
    if isinstance(obj, dict):
        raw_entries = obj.get("words")
        if raw_entries is None:
            raw_entries = obj.get("entries")
        if raw_entries is None:
            raw_entries = []
    elif isinstance(obj, list):
        raw_entries = obj
    else:
        return []
    if not isinstance(raw_entries, list):
        return []
    rows: list[dict] = []
    for entry in raw_entries:
        if not isinstance(entry, dict):
            continue
        try:
            kanji = entry.get("kanji") or entry.get("kana") or []
            kana = entry.get("kana") or []
            word = _first_text(kanji) or str(entry.get("word") or "").strip()
            reading = (_first_text(kana)
                       or str(entry.get("reading") or "").strip())
            if not word:
                jp = (entry.get("japanese") or [{}])
                if isinstance(jp, list) and jp and isinstance(jp[0], dict):
                    word = str(jp[0].get("word") or jp[0].get("reading") or "")
                    reading = reading or str(jp[0].get("reading") or "")
            sense_list = entry.get("sense")
            if sense_list is None:
                sense_list = entry.get("senses")
            if sense_list is None and ("meanings" in entry or "gloss" in entry):
                sense_list = [{
                    "gloss": entry.get("meanings", entry.get("gloss", [])),
                    "partOfSpeech": entry.get("parts", []),
                }]
            if isinstance(sense_list, dict):
                sense_list = [sense_list]
            if not isinstance(sense_list, list):
                sense_list = []
            meanings: list[str] = []
            parts: list[str] = []
            for sense in sense_list:
                if not isinstance(sense, dict):
                    continue
                gloss = sense.get("gloss")
                if gloss is None:
                    gloss = sense.get("english_definitions") or []
                meanings.extend(_text_list(gloss))
                pos = sense.get("partOfSpeech")
                if pos is None:
                    pos = sense.get("parts_of_speech") or []
                parts.extend(_text_list(pos))
            row = _row(word, reading, meanings, parts, source="jmdict")
            if row is not None:
                rows.append(row)
        except Exception:
            continue
    return rows


def _first_text(items) -> str:
    if isinstance(items, (str, int, float)):
        return str(items).strip()
    if not isinstance(items, list):
        return ""
    for item in items:
        if isinstance(item, dict):
            candidate = item.get("text") or item.get("word") or item.get("reading")
            if candidate:
                return str(candidate).strip()
        elif isinstance(item, (str, int, float)):
            text = str(item).strip()
            if text:
                return text
    return ""


def _text_list(items) -> list[str]:
    if isinstance(items, (str, int, float)):
        text = str(items).strip()
        return [text] if text else []
    if not isinstance(items, list):
        return []
    out: list[str] = []
    for item in items:
        if isinstance(item, dict):
            candidate = item.get("text") or item.get("word") or item.get("reading")
            if candidate:
                out.append(str(candidate).strip())
        elif isinstance(item, (str, int, float)):
            text = str(item).strip()
            if text:
                out.append(text)
    return out


def _maybe_gunzip(data: bytes, max_bytes: int = _MAX_UNCOMPRESSED_BYTES) -> bytes | None:
    if not data.startswith(b"\x1f\x8b"):
        return data if len(data) <= max_bytes else None
    try:
        out = bytearray()
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as gz:
            while True:
                chunk = gz.read(65536)
                if not chunk:
                    break
                out.extend(chunk)
                if len(out) > max_bytes:
                    return None
        return bytes(out)
    except Exception:
        return None


def parse_dictionary_bytes(data: bytes, *, source: str | None = None,
                          max_uncompressed: int = _MAX_UNCOMPRESSED_BYTES) -> list[dict]:
    """Detect format and parse raw/gzip dictionary bytes. Fail-soft."""
    try:
        unpacked = _maybe_gunzip(bytes(data or b""), max_uncompressed)
        if unpacked is None or not unpacked:
            return []
        text = unpacked.decode("utf-8", errors="replace").lstrip("\ufeff").lstrip()
        if not text:
            return []
        if text.startswith("<"):
            return parse_jmdict_xml(unpacked)
        if text.startswith(("{", "[")):
            return parse_jmdict_json(unpacked)
        return parse_edict(text)
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Search index
# ---------------------------------------------------------------------------

class JmdictIndex:
    """Thread-safe in-memory exact/prefix/reading index over parsed entries."""

    def __init__(self, entries: list[dict] | None = None, source: str = "jmdict"):
        self.source = source or "jmdict"
        self._entries: list[dict] = []
        self._lock = threading.RLock()
        self._by_word: dict[str, list[int]] = {}
        self._by_reading: dict[str, list[int]] = {}
        self._word_keys: list[str] = []
        self._reading_keys: list[str] = []
        self._built = False
        if entries:
            self.set_entries(entries)

    def set_entries(self, entries: list[dict]) -> None:
        clean: list[dict] = []
        for actual in entries or []:
            if actual is None:
                continue
            actual = actual if isinstance(actual, dict) else None
            if actual is None:
                continue
            word = str(actual.get("word") or actual.get("reading") or "").strip()
            reading = str(actual.get("reading") or "").strip()
            meanings = actual.get("meanings") or []
            parts = actual.get("parts") or []
            row = _row(word, reading,
                       [str(x) for x in meanings] if isinstance(meanings, list) else [],
                       [str(x) for x in parts] if isinstance(parts, list) else [],
                       source=str(actual.get("source") or self.source))
            if row is not None:
                clean.append(row)
        with self._lock:
            self._entries = clean
            self._built = False
            self._by_word = {}
            self._by_reading = {}
            self._word_keys = []
            self._reading_keys = []

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def entries(self) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._entries]

    def _ensure_built(self) -> None:
        if self._built:
            return
        by_word: dict[str, list[int]] = {}
        by_reading: dict[str, list[int]] = {}
        for index, row in enumerate(self._entries):
            word = str(row.get("word") or "").casefold()
            reading = str(row.get("reading") or "").casefold()
            if word:
                by_word.setdefault(word, []).append(index)
            if reading:
                by_reading.setdefault(reading, []).append(index)
        self._by_word = by_word
        self._by_reading = by_reading
        self._word_keys = sorted(by_word)
        self._reading_keys = sorted(by_reading)
        self._built = True

    def _copy(self, idx: int) -> dict | None:
        try:
            row = dict(self._entries[idx])
            row["meanings"] = list(row.get("meanings") or [])
            row["parts"] = list(row.get("parts") or [])
            return row
        except Exception:
            return None

    def _prefix_indices(self, keys: list[str], mapping: dict[str, list[int]],
                        prefix: str) -> list[int]:
        if not prefix:
            return []
        out: list[int] = []
        seen: set[int] = set()
        pos = bisect.bisect_left(keys, prefix)
        while pos < len(keys) and keys[pos].startswith(prefix):
            for idx in mapping.get(keys[pos], []):
                if idx not in seen:
                    seen.add(idx)
                    out.append(idx)
            pos += 1
        return out

    def search(self, query: str, *, mode: str = "auto",
               limit: int = 10) -> list[dict]:
        """Search entries bounded by ``limit``.

        Modes: ``exact`` (word or reading), ``reading`` (reading match),
        ``prefix`` (word/reading prefix) and ``auto`` (exact word/reading
        first, then prefixes).
        """
        q = str(query or "").strip()
        if not q:
            return []
        try:
            limit = max(1, min(int(limit or 10), 100))
        except (TypeError, ValueError):
            limit = 10
        needle = q.casefold()
        mode_low = str(mode or "auto").strip().lower()
        with self._lock:
            self._ensure_built()
            ordered: list[int] = []
            seen: set[int] = set()

            def add(indices) -> None:
                for idx in indices:
                    if idx not in seen:
                        seen.add(idx)
                        ordered.append(idx)

            word_exact = self._by_word.get(needle, [])
            reading_exact = self._by_reading.get(needle, [])
            if mode_low == "reading":
                add(reading_exact)
            elif mode_low == "exact":
                add(word_exact)
                add(reading_exact)
            elif mode_low == "prefix":
                add(self._prefix_indices(self._word_keys, self._by_word, needle))
                add(self._prefix_indices(self._reading_keys, self._by_reading, needle))
            else:  # auto
                add(word_exact)
                add(reading_exact)
                add(self._prefix_indices(self._word_keys, self._by_word, needle))
                add(self._prefix_indices(self._reading_keys, self._by_reading, needle))
            out: list[dict] = []
            for idx in ordered[:limit]:
                row = self._copy(idx)
                if row is not None:
                    out.append(row)
            return out

    def exact(self, query: str, *, limit: int = 10) -> list[dict]:
        return self.search(query, mode="exact", limit=limit)

    def prefix(self, query: str, *, limit: int = 10) -> list[dict]:
        return self.search(query, mode="prefix", limit=limit)

    def reading(self, query: str, *, limit: int = 10) -> list[dict]:
        return self.search(query, mode="reading", limit=limit)

    by_reading = reading


# ---------------------------------------------------------------------------
# Cache / download manager
# ---------------------------------------------------------------------------

def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _read_text_file(path: Path, max_bytes: int = _MAX_UNCOMPRESSED_BYTES) -> bytes:
    try:
        raw = path.read_bytes()
    except OSError:
        return b""
    if len(raw) > max_bytes:
        return b""
    return raw


class JmdictManager:
    """Manage one downloaded/local offline dictionary and its parsed index."""

    def __init__(self, data_dir_path: Path | str | None = None,
                 source: str = DEFAULT_SOURCE,
                 local_file: Path | str | None = None):
        self._explicit_dir = Path(data_dir_path).expanduser() if data_dir_path else None
        self.source = normalize_source(source)
        self.local_file = Path(local_file).expanduser() if local_file else None
        self._lock = threading.RLock()
        self._index: JmdictIndex | None = None
        self._index_sig: tuple | None = None

    @property
    def data_dir(self) -> Path:
        if self.local_file is not None and self._explicit_dir is None:
            return self.local_file.parent
        if self._explicit_dir is not None:
            return self._explicit_dir
        return data_dir()

    def _spec(self, source: str | None = None) -> dict:
        return SOURCES[normalize_source(source or self.source)]

    def raw_path(self, source: str | None = None) -> Path:
        if self.local_file is not None:
            return self.local_file
        return self.data_dir / self._spec(source)["filename"]

    def index_path(self, source: str | None = None) -> Path:
        key = normalize_source(source or self.source)
        return self.data_dir / f"{key}_index.json"

    def meta_path(self, source: str | None = None) -> Path:
        key = normalize_source(source or self.source)
        return self.data_dir / f"{key}_meta.json"

    def _read_meta(self, source: str | None = None) -> dict:
        try:
            raw = json.loads(self.meta_path(source).read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}

    def status(self, source: str | None = None) -> dict:
        """Cheap status snapshot (no decompression or parsing)."""
        src = normalize_source(source or self.source)
        raw_path = self.raw_path(src)
        index_path = self.index_path(src)
        meta = self._read_meta(src)
        info: dict = {
            "available": False,
            "installed": False,
            "ok": False,
            "source": src,
            "format": meta.get("format", ""),
            "path": str(raw_path),
            "index_path": str(index_path),
            "data_dir": str(self.data_dir),
            "entries": meta.get("entries"),
            "bytes": 0,
            "sha256": str(meta.get("sha256") or ""),
            "updated_at": str(meta.get("updated_at") or ""),
            "error": "",
        }
        if self.local_file is not None:
            if not raw_path.is_file():
                info["error"] = f"Dictionary file not found: {raw_path}"
                return info
            try:
                info["bytes"] = raw_path.stat().st_size
            except OSError:
                pass
            info["available"] = info["installed"] = info["ok"] = bool(info["bytes"] > 0)
            info["source"] = "local"
            if info["bytes"] <= 0:
                info["error"] = "Dictionary file is empty"
            with self._lock:
                if self._index is not None:
                    info["entries"] = len(self._index)
            return info
        try:
            exists = raw_path.is_file()
            size = raw_path.stat().st_size if exists else 0
        except OSError:
            exists, size = False, 0
        info["bytes"] = size
        if exists and size > 0:
            info["available"] = True
            info["installed"] = True
            info["ok"] = True
            if not meta:
                info["format"] = "unknown"
            with self._lock:
                if self._index is not None:
                    info["entries"] = len(self._index)
            return info
        info["error"] = "Offline dictionary is not downloaded"
        return info

    def _cache_matches_meta(self, source: str | None = None) -> bool:
        raw_path = self.raw_path(source)
        meta = self._read_meta(source)
        if not raw_path.is_file() or not meta:
            return False
        try:
            stat = raw_path.stat()
        except OSError:
            return False
        if stat.st_size <= 0:
            return False
        if meta.get("bytes") is not None and int(meta.get("bytes") or -1) != stat.st_size:
            return False
        return bool(meta.get("entries") is not None)

    def _write_with_temp(self, dest: Path, data: bytes) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(dest.parent), prefix=f".{dest.name}.", suffix=".part")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, dest)
        except BaseException:
            _safe_unlink(tmp)
            raise

    def _download(self, url: str, temp_dest: Path, *, timeout: float,
                  max_bytes: int) -> tuple[bool, str, str, int]:
        try:
            temp_dest.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                dir=str(temp_dest.parent), prefix=f".{temp_dest.name}.",
                suffix=".part")
            tmp = Path(tmp_name)
        except OSError as exc:
            return False, f"Could not create download temp file: {exc}", "", 0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "crescent"})
            hasher = hashlib.sha256()
            total = 0
            with os.fdopen(fd, "wb") as handle:
                os.fchmod(handle.fileno(), 0o600)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_bytes:
                            handle.close()
                            _safe_unlink(tmp)
                            return (False, f"Download exceeded size limit ({max_bytes} bytes)",
                                    "", total)
                        handle.write(chunk)
                        hasher.update(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            # Move validated temp into place only after the caller accepts it;
            # hand back the temp path via temp_dest? We replace temp_dest with
            # the final name here so the caller can parse before replacing raw.
            os.replace(tmp, temp_dest)
            _safe_unlink(tmp)
            return True, "", hasher.hexdigest(), total
        except Exception as exc:
            _safe_unlink(tmp)
            return False, f"Download failed: {exc}", "", 0

    def ensure(self, source: str | None = None, *, url: str | None = None,
               timeout: float = 90.0, force: bool = False,
               expected_sha256: str = "", max_bytes: int | None = None,
               min_bytes: int | None = None,
               entries: list[dict] | None = None) -> dict:
        """Download/refresh and validate the offline dictionary. Never raises.

        Returns a snapshot containing at least ``ok``, ``error``, ``entries``
        and ``status``. Existing files are preserved when a refresh fails.
        """
        src = normalize_source(source or self.source)
        try:
            spec = self._spec(src)
            if self.local_file is not None:
                # A local custom file is read/parsed directly; never overwrite
                # user-provided dictionaries.
                loaded = self.load()
                ok = len(loaded) > 0
                return {
                    "ok": ok,
                    "error": "" if ok else "No entries parsed from local dictionary",
                    "entries": len(loaded),
                    "status": self.status(src),
                }
            with self._lock:
                if not force and self._cache_matches_meta(src):
                    status = self.status(src)
                    return {
                        "ok": True,
                        "error": "",
                        "entries": status.get("entries"),
                        "cached": True,
                        "status": status,
                    }
                raw_path = self.raw_path(src)
                if not force and raw_path.is_file() and raw_path.stat().st_size > 0:
                    # Raw file present but no sidecar: parse it before deciding.
                    parsed = entries if entries is not None else self._parse_path(raw_path)
                    if parsed:
                        self._store_parsed(src, raw_path, parsed, sha256="",
                                           url=url or spec["url"])
                        status = self.status(src)
                        return {
                            "ok": True,
                            "error": "",
                            "entries": len(parsed),
                            "cached": True,
                            "status": status,
                        }
                target_url = str(url or spec["url"])
                max_size = int(max_bytes if max_bytes is not None
                               else spec.get("max_bytes", 64 * 1024 * 1024))
                min_size = int(min_bytes if min_bytes is not None
                               else spec.get("min_bytes", 16))
                temp_download = Path(str(raw_path) + ".download")
                _safe_unlink(temp_download)
                ok, error, digest, total = self._download(
                    target_url, temp_download, timeout=timeout,
                    max_bytes=max_size)
                if not ok:
                    _safe_unlink(temp_download)
                    return {
                        "ok": False,
                        "error": error,
                        "entries": 0,
                        "status": self.status(src),
                    }
                try:
                    if total < min_size:
                        return {
                            "ok": False,
                            "error": f"Download too small ({total} bytes)",
                            "entries": 0,
                            "status": self.status(src),
                        }
                    expected = str(expected_sha256 or "").strip().lower()
                    if expected and digest.lower() != expected:
                        return {
                            "ok": False,
                            "error": "Checksum mismatch",
                            "entries": 0,
                            "status": self.status(src),
                        }
                    parsed = entries if entries is not None else self._parse_path(temp_download)
                    if not parsed:
                        return {
                            "ok": False,
                            "error": "Dictionary validation failed (no valid entries)",
                            "entries": 0,
                            "status": self.status(src),
                        }
                    # Persist normalized index and metadata, then atomically
                    # replace the raw dictionary. On any failure the previous
                    # cache remains intact.
                    index_path = self.index_path(src)
                    meta_path = self.meta_path(src)
                    atomic_write_json(index_path, {
                        "version": _INDEX_VERSION,
                        "source": src,
                        "entries": parsed,
                    }, mode=0o600)
                    os.replace(temp_download, raw_path)
                    _chmod_0600(raw_path)
                    updated_at = time.strftime(
                        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    atomic_write_json(meta_path, {
                        "version": _INDEX_VERSION,
                        "source": src,
                        "format": spec.get("format", "auto"),
                        "url": target_url,
                        "bytes": total,
                        "sha256": digest,
                        "entries": len(parsed),
                        "updated_at": updated_at,
                    }, mode=0o600)
                    self._index = JmdictIndex(parsed, source=src)
                    self._index_sig = self._sig(raw_path, index_path)
                    status = self.status(src)
                    return {
                        "ok": True,
                        "error": "",
                        "entries": len(parsed),
                        "cached": False,
                        "status": status,
                    }
                finally:
                    _safe_unlink(temp_download)
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Dictionary update failed: {exc}",
                "entries": 0,
                "status": self.status(src),
            }

    def download(self, source: str | None = None, **kwargs) -> dict:
        return self.ensure(source, **kwargs)

    def refresh(self, source: str | None = None, **kwargs) -> dict:
        kwargs["force"] = True
        return self.ensure(source, **kwargs)

    def _store_parsed(self, src: str, raw_path: Path, parsed: list[dict],
                      *, sha256: str, url: str) -> None:
        try:
            stat = raw_path.stat()
            size = stat.st_size
        except OSError:
            size = 0
        atomic_write_json(self.index_path(src), {
            "version": _INDEX_VERSION,
            "source": src,
            "entries": parsed,
        }, mode=0o600)
        atomic_write_json(self.meta_path(src), {
            "version": _INDEX_VERSION,
            "source": src,
            "format": self._spec(src).get("format", "auto"),
            "url": url,
            "bytes": size,
            "sha256": sha256,
            "entries": len(parsed),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }, mode=0o600)
        self._index = JmdictIndex(parsed, source=src)
        self._index_sig = self._sig(raw_path, self.index_path(src))

    def _parse_path(self, path: Path) -> list[dict]:
        try:
            raw = _read_text_file(path)
        except Exception:
            return []
        if not raw:
            return []
        return parse_dictionary_bytes(raw, source=self.source)

    def _sig(self, raw_path: Path, index_path: Path) -> tuple:
        def stat_sig(p: Path):
            try:
                st = p.stat()
                return (st.st_mtime_ns, st.st_size)
            except OSError:
                return None
        return (str(raw_path), stat_sig(raw_path),
                str(index_path), stat_sig(index_path))

    def load(self, source: str | None = None) -> JmdictIndex:
        """Lazily load the parsed index (or parse raw data) under a lock."""
        src = normalize_source(source or self.source)
        with self._lock:
            if self.local_file is not None:
                raw_path = self.local_file
                index_path = None
            else:
                raw_path = self.raw_path(src)
                index_path = self.index_path(src)
            sig = self._sig(raw_path, index_path) if index_path else (
                str(raw_path), self._raw_sig(raw_path))
            if self._index is not None and self._index_sig == sig:
                return self._index
            entries: list[dict] = []
            use_index = index_path is not None and index_path.is_file()
            if use_index and raw_path.is_file():
                try:
                    if raw_path.stat().st_mtime_ns > index_path.stat().st_mtime_ns:
                        use_index = False
                except OSError:
                    use_index = False
            if use_index:
                entries = self._load_index_file(index_path)
            if not entries and raw_path.is_file():
                entries = self._parse_path(raw_path)
            self._index = JmdictIndex(entries, source="local" if self.local_file else src)
            self._index_sig = sig
            return self._index

    @staticmethod
    def _raw_sig(path: Path) -> tuple:
        try:
            st = path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return (0, 0)

    def _load_index_file(self, path: Path) -> list[dict]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
        raw_entries = payload
        if isinstance(payload, dict):
            raw_entries = payload.get("entries")
        if not isinstance(raw_entries, list):
            return []
        return [row for row in raw_entries if isinstance(row, dict)]

    def search(self, query: str, *, mode: str = "auto",
               limit: int = 10, source: str | None = None) -> list[dict]:
        try:
            return self.load(source).search(query, mode=mode, limit=limit)
        except Exception:
            return []

    def lookup(self, word: str, *, limit: int = 10,
               source: str | None = None) -> list[dict]:
        return self.search(word, mode="auto", limit=limit, source=source)

    def exact(self, word: str, *, limit: int = 10,
              source: str | None = None) -> list[dict]:
        return self.search(word, mode="exact", limit=limit, source=source)

    def prefix(self, word: str, *, limit: int = 10,
               source: str | None = None) -> list[dict]:
        return self.search(word, mode="prefix", limit=limit, source=source)

    def reading(self, word: str, *, limit: int = 10,
                source: str | None = None) -> list[dict]:
        return self.search(word, mode="reading", limit=limit, source=source)

    by_reading = reading

    def invalidate(self) -> None:
        with self._lock:
            self._index = None
            self._index_sig = None


def _chmod_0600(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Module-level convenience API (lazy, thread-safe cached manager)
# ---------------------------------------------------------------------------

_managers_lock = threading.RLock()
_managers: dict[tuple[str, str, str], JmdictManager] = {}


def get_manager(data_dir_path: Path | str | None = None, *,
                source: str = DEFAULT_SOURCE,
                local_file: Path | str | None = None) -> JmdictManager:
    key = (str(data_dir_path or ""), normalize_source(source),
           str(local_file or ""))
    with _managers_lock:
        manager = _managers.get(key)
        if manager is None:
            manager = JmdictManager(
                data_dir_path=data_dir_path, source=source,
                local_file=local_file)
            _managers[key] = manager
        return manager


def reset() -> None:
    """Drop cached managers/indexes (used after tests or path changes)."""
    with _managers_lock:
        _managers.clear()


def status(source: str | None = None, *,
           data_dir_path: Path | str | None = None,
           local_file: Path | str | None = None) -> dict:
    try:
        return get_manager(data_dir_path, source=source or DEFAULT_SOURCE,
                           local_file=local_file).status()
    except Exception as exc:
        return {
            "available": False, "installed": False, "ok": False,
            "source": source or DEFAULT_SOURCE, "entries": None,
            "bytes": 0, "error": str(exc),
        }


def ensure(source: str | None = None, **kwargs) -> dict:
    try:
        manager_kwargs = {}
        if "data_dir_path" in kwargs:
            manager_kwargs["data_dir_path"] = kwargs.pop("data_dir_path")
        if "local_file" in kwargs:
            manager_kwargs["local_file"] = kwargs.pop("local_file")
        return get_manager(source=source or DEFAULT_SOURCE,
                           **manager_kwargs).ensure(source, **kwargs)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "entries": 0, "status": {}}


def download(source: str | None = None, **kwargs) -> dict:
    return ensure(source, **kwargs)


def refresh(source: str | None = None, **kwargs) -> dict:
    kwargs["force"] = True
    return ensure(source, **kwargs)


def lookup(word: str, *, limit: int = 10, source: str | None = None,
           data_dir_path: Path | str | None = None,
           local_file: Path | str | None = None) -> list[dict]:
    try:
        return get_manager(data_dir_path, source=source or DEFAULT_SOURCE,
                           local_file=local_file).lookup(word, limit=limit)
    except Exception:
        return []


def search(query: str, *, mode: str = "auto", limit: int = 10,
           source: str | None = None,
           data_dir_path: Path | str | None = None,
           local_file: Path | str | None = None) -> list[dict]:
    try:
        return get_manager(data_dir_path, source=source or DEFAULT_SOURCE,
                           local_file=local_file).search(
            query, mode=mode, limit=limit)
    except Exception:
        return []


def available(local_file: Path | str | None = None,
              data_dir_path: Path | str | None = None) -> bool:
    return bool(status(local_file=local_file,
                       data_dir_path=data_dir_path).get("available"))
