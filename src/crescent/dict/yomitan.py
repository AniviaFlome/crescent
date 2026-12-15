"""Basic Yomitan dictionary ZIP import, storage and lookup.

A Yomitan dictionary archive contains an ``index.json`` metadata document and
one or more term banks (``term_bank_N.json`` or JSONL). This module reads the
archive without extracting member paths to disk, enforces path-traversal,
entry-count and uncompressed-size limits, converts term rows into Crescent's
compatible dictionary row shape and stores a normalized 0600 JSON copy under
the XDG data directory. All failures are fail-soft (``{"ok": False, ...}``).
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import threading
import time
import zipfile
from pathlib import Path

from ..atomicio import atomic_write_json
from . import jmdict

MAX_ZIP_ENTRIES = 512
MAX_ENTRY_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 192 * 1024 * 1024
MAX_TERMS = 500_000
_TERM_BANK_RE = re.compile(
    r"(?:^|/)term_bank_(\d+)\.(json|jsonl)$", re.IGNORECASE)
_TERM_BANK_ANY_RE = re.compile(
    r"(?:^|/)term_bank_[^/]+\.(json|jsonl)$", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def store_dir() -> Path:
    override = (os.environ.get("CRESCENT_YOMITAN_DIR") or "").strip()
    if override:
        return Path(override).expanduser()
    return jmdict.data_dir() / "yomitan"


def _safe_member_name(name: str) -> bool:
    if not name or "\x00" in name:
        return False
    if name.startswith(("/", "\\")):
        return False
    if "\\" in name:
        return False
    if re.match(r"^[A-Za-z]:", name):
        return False
    parts = [part for part in name.split("/") if part not in ("", ".")]
    if not parts:
        return False
    return not any(part == ".." for part in parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == 0o120000


def _clean_text(value) -> str:
    text = _HTML_TAG_RE.sub(" ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split()).strip()


def _glossary_line(value) -> list[str]:
    """Extract plain-text meaning lines from Yomitan glossary structures."""
    out: list[str] = []

    def walk(item, depth: int = 0) -> None:
        if depth > 12 or item is None:
            return
        if isinstance(item, str):
            text = _clean_text(item)
            if text:
                out.append(text)
            return
        if isinstance(item, (int, float, bool)):
            return
        if isinstance(item, list):
            for sub in item:
                walk(sub, depth + 1)
            return
        if isinstance(item, dict):
            if item.get("type") == "image":
                return
            for key in ("text", "content", "glossary", "definitions"):
                if key in item:
                    walk(item.get(key), depth + 1)

    walk(value)
    # Keep concise, de-duplicated meanings up to the row cap.
    result: list[str] = []
    for line in out:
        line = line[:500]
        if line and line not in result:
            result.append(line)
        if len(result) >= 3:
            break
    return result


def _split_tags(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        raw = []
        for item in value:
            raw.extend(_split_tags(item))
        return raw
    text = str(value).strip()
    if not text:
        return []
    parts = [p.strip() for p in re.split(r"[,;\s]+", text) if p.strip()]
    return parts


def _convert_term(entry, title: str) -> dict | None:
    """Convert one Yomitan term-bank row into Crescent's row shape."""
    word = reading = ""
    definition_tags = rules = ""
    glossary = None
    if isinstance(entry, dict):
        word = str(entry.get("term") or entry.get("word") or "").strip()
        reading = str(entry.get("reading") or "").strip()
        definition_tags = entry.get("definitionTags") or entry.get("tags") or ""
        rules = entry.get("rules") or ""
        glossary = entry.get("glossary")
        if glossary is None:
            glossary = entry.get("definitions")
    elif isinstance(entry, (list, tuple)) and len(entry) >= 6:
        word = str(entry[0] or "").strip()
        reading = str(entry[1] or "").strip()
        definition_tags = entry[2] or ""
        rules = entry[3] or ""
        glossary = entry[5]
    else:
        return None
    if not word and not reading:
        return None
    meanings = _glossary_line(glossary)
    if not meanings:
        return None
    tags = []
    for tag in _split_tags(definition_tags) + _split_tags(rules):
        if tag and tag not in tags:
            tags.append(tag)
        if len(tags) >= 2:
            break
    return {
        "word": word or reading,
        "reading": reading or word,
        "meanings": meanings,
        "parts": tags,
        "source": "yomitan",
        "dictionary": title,
    }


def _parse_term_bank_bytes(data: bytes, title: str, *,
                           jsonl: bool = False,
                           max_terms: int = MAX_TERMS) -> list[dict]:
    text = data.decode("utf-8-sig", errors="replace").strip()
    if not text:
        return []
    rows: list[dict] = []

    def add_item(item) -> None:
        if len(rows) >= max_terms:
            return
        if isinstance(item, list) and item and isinstance(item[0], list):
            for sub in item:
                add_item(sub)
                if len(rows) >= max_terms:
                    return
            return
        row = _convert_term(item, title)
        if row is not None:
            rows.append(row)

    use_jsonl = jsonl or (not text.startswith("[") and not text.startswith("{"))
    if use_jsonl:
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except Exception:
                continue
            add_item(item)
        return rows
    try:
        payload = json.loads(text)
    except Exception:
        # Tolerate a JSON array split across lines with a bad trailing line
        # by falling back to line-oriented parsing.
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except Exception:
                continue
            add_item(item)
        return rows
    if isinstance(payload, dict):
        payload = payload.get("terms") or payload.get("entries") or []
    add_item(payload)
    return rows


def _read_zip_text(zf: zipfile.ZipFile, info: zipfile.ZipInfo,
                   limit: int) -> bytes | None:
    try:
        with zf.open(info, "r") as handle:
            data = handle.read(limit + 1)
    except Exception:
        return None
    if len(data) > limit:
        return None
    return data


def _make_id(title: str) -> str:
    slug = "".join(
        ch.lower() if ch.isascii() and ch.isalnum() else "-" for ch in title)
    slug = re.sub(r"-+", "-", slug).strip("-_")[:32] or "dictionary"
    digest = hashlib.sha1(title.casefold().encode("utf-8")).hexdigest()[:8]
    return f"{slug}-{digest}"


def _meta_path(base: Path, dict_id: str) -> Path:
    return base / f"{dict_id}.meta.json"


def _data_path(base: Path, dict_id: str) -> Path:
    return base / f"{dict_id}.json"


def import_zip(path: Path | str, *, target_dir: Path | str | None = None,
               max_entries: int = MAX_ZIP_ENTRIES,
               max_entry_bytes: int = MAX_ENTRY_BYTES,
               max_total_bytes: int = MAX_TOTAL_BYTES,
               max_terms: int = MAX_TERMS) -> dict:
    """Import a Yomitan ZIP into the normalized store. Fail-soft."""
    try:
        src = Path(path).expanduser()
        if not src.is_file():
            return {"ok": False, "error": f"Yomitan ZIP not found: {src}"}
        if max_entries < 1 or max_entry_bytes < 1 or max_total_bytes < 1:
            return {"ok": False, "error": "Invalid import limits"}
        try:
            zf = zipfile.ZipFile(src, "r")
        except (zipfile.BadZipFile, OSError) as exc:
            return {"ok": False, "error": f"Invalid Yomitan ZIP: {exc}"}
        with zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                return {
                    "ok": False,
                    "error": f"Yomitan ZIP has too many entries (limit {max_entries})",
                }
            total = 0
            for info in infos:
                if not _safe_member_name(info.filename):
                    return {
                        "ok": False,
                        "error": f"Unsafe path in Yomitan ZIP: {info.filename!r}",
                    }
                if _is_symlink(info):
                    return {
                        "ok": False,
                        "error": f"Symlink entry rejected: {info.filename!r}",
                    }
                if info.file_size > max_entry_bytes:
                    return {
                        "ok": False,
                        "error": f"Yomitan ZIP entry too large: {info.filename!r}",
                    }
                total += int(info.file_size or 0)
                if total > max_total_bytes:
                    return {
                        "ok": False,
                        "error": "Yomitan ZIP exceeds uncompressed size limit",
                    }
            index_candidates = [
                info for info in infos
                if not info.is_dir()
                and (info.filename == "index.json"
                     or info.filename.lower().endswith("/index.json"))
            ]
            if not index_candidates:
                return {"ok": False, "error": "Yomitan ZIP is missing index.json"}
            index_info = min(index_candidates,
                             key=lambda i: i.filename.count("/"))
            read_total = 0
            index_bytes = _read_zip_text(zf, index_info, max_entry_bytes)
            if index_bytes is None:
                return {"ok": False, "error": "Yomitan index.json could not be read"}
            read_total += len(index_bytes)
            if read_total > max_total_bytes:
                return {"ok": False,
                        "error": "Yomitan ZIP exceeds uncompressed size limit"}
            try:
                metadata = json.loads(index_bytes.decode("utf-8-sig",
                                                         errors="replace"))
            except Exception as exc:
                return {"ok": False, "error": f"Invalid Yomitan index.json: {exc}"}
            if not isinstance(metadata, dict):
                return {"ok": False, "error": "Yomitan index.json is not an object"}
            prefix = ""
            if "/" in index_info.filename:
                prefix = index_info.filename.rsplit("/", 1)[0] + "/"
            title = str(metadata.get("title") or src.stem or "Yomitan dictionary").strip()
            if not title:
                title = "Yomitan dictionary"
            revision = str(metadata.get("revision")
                           or metadata.get("version") or "").strip()

            bank_infos = []
            for info in infos:
                if info.is_dir() or not info.filename.startswith(prefix):
                    continue
                relative = info.filename[len(prefix):]
                if "/" in relative:
                    continue
                if _TERM_BANK_ANY_RE.search(relative):
                    bank_infos.append((info, relative))
            if not bank_infos:
                return {
                    "ok": False,
                    "error": "Yomitan ZIP has no term banks",
                }

            def bank_order(pair):
                match = _TERM_BANK_RE.search(pair[1])
                if match:
                    return (0, int(match.group(1)), pair[1])
                return (1, 0, pair[1])

            bank_infos.sort(key=bank_order)
            rows: list[dict] = []
            for info, relative in bank_infos:
                raw = _read_zip_text(zf, info, max_entry_bytes)
                if raw is None:
                    return {
                        "ok": False,
                        "error": f"Yomitan term bank could not be read: {relative}",
                    }
                read_total += len(raw)
                if read_total > max_total_bytes:
                    return {
                        "ok": False,
                        "error": "Yomitan ZIP exceeds uncompressed size limit",
                    }
                is_jsonl = relative.lower().endswith(".jsonl")
                parsed = _parse_term_bank_bytes(
                    raw, title, jsonl=is_jsonl,
                    max_terms=max(0, max_terms - len(rows)))
                rows.extend(parsed)
                if len(rows) >= max_terms:
                    break
            if not rows:
                return {
                    "ok": False,
                    "error": "Yomitan term banks contain no valid entries",
                }
            dict_id = _make_id(title)
            base = Path(target_dir).expanduser() if target_dir else store_dir()
            base.mkdir(parents=True, exist_ok=True)
            imported_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            meta = {
                "version": 1,
                "id": dict_id,
                "title": title,
                "name": title,
                "revision": revision,
                "author": str(metadata.get("author") or ""),
                "format": metadata.get("format"),
                "entries": len(rows),
                "imported_at": imported_at,
                "source": src.name,
            }
            payload = {
                "version": 1,
                "id": dict_id,
                "title": title,
                "revision": revision,
                "imported_at": imported_at,
                "entries": rows,
            }
            atomic_write_json(_data_path(base, dict_id), payload, mode=0o600)
            atomic_write_json(_meta_path(base, dict_id), meta, mode=0o600)
            meta = dict(meta)
            meta["path"] = str(_data_path(base, dict_id))
            return {
                "ok": True,
                "error": "",
                "id": dict_id,
                "title": title,
                "entries": len(rows),
                "dictionary": meta,
            }
    except Exception as exc:
        return {"ok": False, "error": f"Yomitan import failed: {exc}"}


import_dictionary = import_zip


def _load_meta_file(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    dict_id = str(data.get("id") or path.name[:-len(".meta.json")])
    title = str(data.get("title") or data.get("name") or dict_id)
    data = dict(data)
    data["id"] = dict_id
    data["title"] = title
    data["name"] = title
    try:
        size = _data_path(path.parent, dict_id).stat().st_size
    except OSError:
        size = 0
    data["size_bytes"] = size
    data["path"] = str(_data_path(path.parent, dict_id))
    return data


def list_dictionaries(target_dir: Path | str | None = None) -> list[dict]:
    """List imported dictionaries from metadata sidecars (cheap, no parsing)."""
    base = Path(target_dir).expanduser() if target_dir else store_dir()
    out: list[dict] = []
    try:
        metas = sorted(base.glob("*.meta.json"))
    except Exception:
        return []
    for meta_path in metas:
        meta = _load_meta_file(meta_path)
        if meta is None:
            continue
        if not _SAFE_ID_RE.match(str(meta.get("id") or "")):
            continue
        if not _data_path(base, str(meta["id"])).is_file():
            continue
        try:
            meta["entries"] = int(meta.get("entries") or 0)
        except (TypeError, ValueError):
            meta["entries"] = 0
        out.append(meta)
    out.sort(key=lambda item: (str(item.get("title") or "").casefold(),
                               str(item.get("id") or "")))
    return out


def remove_dictionary(identifier: str,
                      target_dir: Path | str | None = None) -> dict:
    """Remove an imported dictionary by id or title. Fail-soft."""
    ident = str(identifier or "").strip()
    if not ident:
        return {"ok": False, "error": "No dictionary specified"}
    base = Path(target_dir).expanduser() if target_dir else store_dir()
    matches = []
    for meta in list_dictionaries(base):
        if ident == meta.get("id") or ident.casefold() == str(
                meta.get("title") or "").casefold():
            matches.append(meta)
    if not matches:
        return {"ok": False, "error": f"Dictionary not found: {ident}"}
    removed: list[str] = []
    try:
        for meta in matches:
            dict_id = str(meta.get("id") or "")
            if not _SAFE_ID_RE.match(dict_id):
                continue
            _data_path(base, dict_id).unlink(missing_ok=True)
            _meta_path(base, dict_id).unlink(missing_ok=True)
            removed.append(dict_id)
    except Exception as exc:
        return {"ok": False, "error": f"Could not remove dictionary: {exc}"}
    if not removed:
        return {"ok": False, "error": f"Dictionary not found: {ident}"}
    return {"ok": True, "error": "", "removed": removed,
            "id": removed[0], "title": matches[0].get("title", "")}


remove = remove_dictionary


class YomitanStore:
    """Thread-safe lazy lookup cache over the imported dictionary store."""

    def __init__(self, target_dir: Path | str | None = None):
        self._explicit_dir = Path(target_dir).expanduser() if target_dir else None
        self._lock = threading.RLock()
        self._cache_sig: tuple | None = None
        self._entries: list[dict] = []
        self._by_word: dict[str, list[int]] = {}
        self._by_reading: dict[str, list[int]] = {}

    @property
    def directory(self) -> Path:
        return self._explicit_dir if self._explicit_dir is not None else store_dir()

    def list(self) -> list[dict]:
        return list_dictionaries(self.directory)

    def remove(self, identifier: str) -> dict:
        result = remove_dictionary(identifier, self.directory)
        if result.get("ok"):
            self.invalidate()
        return result

    def import_zip(self, path: Path | str, **kwargs) -> dict:
        result = import_zip(path, target_dir=self.directory, **kwargs)
        if result.get("ok"):
            self.invalidate()
        return result

    def import_dictionary(self, path: Path | str, **kwargs) -> dict:
        return self.import_zip(path, **kwargs)

    def invalidate(self) -> None:
        with self._lock:
            self._cache_sig = None
            self._entries = []
            self._by_word = {}
            self._by_reading = {}

    def _signature(self) -> tuple:
        base = self.directory
        sig = []
        try:
            metas = sorted(base.glob("*.meta.json"))
        except Exception:
            return ()
        for meta_path in metas:
            try:
                mst = meta_path.stat()
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                dict_id = str((meta or {}).get("id") or "")
                data_path = _data_path(base, dict_id)
                dst = data_path.stat()
                sig.append((str(meta_path), mst.st_mtime_ns, mst.st_size,
                            dict_id, dst.st_mtime_ns, dst.st_size))
            except Exception:
                continue
        return tuple(sig)

    def _ensure_loaded(self) -> None:
        with self._lock:
            sig = self._signature()
            if sig == self._cache_sig:
                return
            entries: list[dict] = []
            by_word: dict[str, list[int]] = {}
            by_reading: dict[str, list[int]] = {}
            base = self.directory
            for meta_path in sorted(base.glob("*.meta.json")):
                meta = _load_meta_file(meta_path)
                if not meta or not _SAFE_ID_RE.match(str(meta.get("id") or "")):
                    continue
                data_path = _data_path(base, str(meta["id"]))
                try:
                    payload = json.loads(data_path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                raw_entries = (payload.get("entries")
                               if isinstance(payload, dict) else payload)
                if not isinstance(raw_entries, list):
                    continue
                title = str(meta.get("title") or "")
                for raw in raw_entries:
                    if not isinstance(raw, dict):
                        continue
                    row = {
                        "word": str(raw.get("word") or ""),
                        "reading": str(raw.get("reading") or ""),
                        "meanings": list(raw.get("meanings") or [])[:3],
                        "parts": list(raw.get("parts") or [])[:2],
                        "source": "yomitan",
                        "dictionary": title,
                    }
                    if not row["word"] and not row["reading"]:
                        continue
                    if not row["meanings"]:
                        continue
                    idx = len(entries)
                    entries.append(row)
                    by_word.setdefault(row["word"].casefold(), []).append(idx)
                    by_reading.setdefault(row["reading"].casefold(), []).append(idx)
            self._entries = entries
            self._by_word = by_word
            self._by_reading = by_reading
            self._cache_sig = sig

    def lookup(self, word: str, *, limit: int = 5,
               exact_only: bool = False) -> list[dict]:
        query = str(word or "").strip()
        if not query:
            return []
        try:
            limit = max(1, min(int(limit or 5), 100))
        except (TypeError, ValueError):
            limit = 5
        needle = query.casefold()
        with self._lock:
            self._ensure_loaded()
            order: list[int] = []
            seen: set[int] = set()

            def add(indices) -> None:
                for idx in indices:
                    if idx not in seen:
                        seen.add(idx)
                        order.append(idx)

            add(self._by_word.get(needle, []))
            add(self._by_reading.get(needle, []))
            if not exact_only:
                for key, mapping in (("word", self._by_word),
                                     ("reading", self._by_reading)):
                    for token, indices in sorted(mapping.items()):
                        if len(order) >= limit:
                            break
                        if token.startswith(needle):
                            add(indices)
            out: list[dict] = []
            for idx in order[:limit]:
                row = dict(self._entries[idx])
                row["meanings"] = list(row.get("meanings") or [])
                row["parts"] = list(row.get("parts") or [])
                out.append(row)
            return out

    def entries(self) -> list[dict]:
        with self._lock:
            self._ensure_loaded()
            return [dict(row) for row in self._entries]


_default_store = YomitanStore()


def get_store(target_dir: Path | str | None = None) -> YomitanStore:
    if target_dir is not None:
        return YomitanStore(target_dir)
    return _default_store


def lookup(word: str, *, limit: int = 5,
           target_dir: Path | str | None = None,
           exact_only: bool = False) -> list[dict]:
    try:
        store = get_store(target_dir)
        return store.lookup(word, limit=limit, exact_only=exact_only)
    except Exception:
        return []
