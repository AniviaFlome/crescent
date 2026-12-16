"""Structure-preserving file translation (TXT, MD, JSON, LRC, SRT, VTT, ASS).

Each format is parsed into translatable entries plus a renderer that keeps
timestamps, cue IDs, styles, headers, JSON shape, ASS fields, and Markdown
prefixes/fences intact.  Output is written to ``luna_<name>`` (or
``ts_<name>`` for JSON) via a same-directory temp file and an atomic commit
callback so cancellation never leaves partial output.
"""
from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile


@dataclass
class FileEntry:
    key: str
    text: str
    locator: str = ""


@dataclass
class ParsedDocument:
    path: Path
    fmt: str
    entries: list[FileEntry] = field(default_factory=list)
    _render: Callable[[Mapping[str, str]], str] | None = None

    def render(self, translations: Mapping[str, str]) -> str:
        if self._render is None:
            raise ValueError("document has no renderer")
        return self._render(translations)

    def locators(self) -> dict[str, str]:
        return {e.key: (e.locator or e.key) for e in self.entries}


def _newline_style(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    return raw.decode("utf-8-sig", errors="replace")


def _reassemble(lines: list[str], newline: str, trailing: bool) -> str:
    text = newline.join(lines)
    return text + (newline if trailing else "")


def _is_blank(line: str) -> bool:
    return not line.strip()


def _scan_blocks(lines: list[str]):
    """Yield ('blank', [line]) or ('block', [nonblank lines])."""
    i = 0
    while i < len(lines):
        if _is_blank(lines[i]):
            j = i + 1
            while j < len(lines) and _is_blank(lines[j]):
                j += 1
            yield "blank", lines[i:j]
            i = j
        else:
            j = i + 1
            while j < len(lines) and not _is_blank(lines[j]):
                j += 1
            yield "block", lines[i:j]
            i = j


# ---------------------------------------------------------------------------
# Plain text / Markdown / LRC / ASS
# ---------------------------------------------------------------------------

def _parse_plain(path: Path, text: str, markdown: bool = False) -> ParsedDocument:
    newline = _newline_style(text)
    lines = text.splitlines()
    trailing = text.endswith(("\n", "\r"))
    entries: list[FileEntry] = []
    slots: dict[str, tuple[int, str, str]] = {}  # key -> (line idx, prefix, suffix)
    fence_char = ""
    fence_len = 0
    frontmatter_end = -1
    if markdown and lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                frontmatter_end = j
                break
    for idx, line in enumerate(lines):
        if markdown:
            if idx <= frontmatter_end:
                continue
            if fence_char:
                closing = re.match(r"^\s*(`{3,}|~{3,})\s*$", line)
                if (closing and closing.group(1)[0] == fence_char
                        and len(closing.group(1)) >= fence_len):
                    fence_char = ""
                    fence_len = 0
                continue
            opening = re.match(r"^\s*(`{3,}|~{3,})", line)
            if opening:
                fence_char = opening.group(1)[0]
                fence_len = len(opening.group(1))
                continue
        if not line.strip():
            continue
        prefix = ""
        body = line
        if markdown:
            fenced = line.lstrip()
            if fenced.startswith(("---", "===")):
                continue
            m = re.match(r"^(\s{0,3}(?:#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)]\s+)+)(.*)$", line)
            if m and m.group(2).strip():
                prefix, body = m.group(1), m.group(2)
        lead = len(body) - len(body.lstrip())
        trail = len(body) - len(body.rstrip())
        core = body.strip()
        if not core:
            continue
        key = str(idx)
        entries.append(FileEntry(key, core, f"line {idx + 1}"))
        slots[key] = (idx, prefix + (" " * lead), " " * trail)
    def render(tr: Mapping[str, str]) -> str:
        return _reassemble_slots_plain(lines, slots, tr, newline, trailing)

    return ParsedDocument(path, "markdown" if markdown else "txt", entries, render)


def _reassemble_slots_plain(lines: list[str], slots: dict[str, tuple[int, str, str]],
                            tr: Mapping[str, str], newline: str, trailing: bool) -> str:
    out: list[str] = []
    for idx, line in enumerate(lines):
        key = next((k for k, v in slots.items() if v[0] == idx), None)
        if key is None or key not in tr:
            out.append(line)
            continue
        _i, lead, trail = slots[key]
        parts = str(tr[key]).replace("\r\n", "\n").split("\n")
        out.append(lead + parts[0].strip() + trail)
        indent = re.match(r"^\s*", lead).group(0) if lead else ""
        for part in parts[1:]:
            out.append(indent + part.strip())
    return _reassemble(out, newline, trailing)


def _single_line(text: str) -> str:
    """Collapse newline-containing translations for single-line formats."""
    return re.sub(r"\s*(?:\r\n|\r|\n)\s*", " ", str(text)).strip()


def _parse_lrc(path: Path, text: str) -> ParsedDocument:
    newline = _newline_style(text)
    lines = text.splitlines()
    trailing = text.endswith(("\n", "\r"))
    tag_re = re.compile(r"^(\s*(?:\[[^\]]+\]\s*)*)(.*)$")
    entries: list[FileEntry] = []
    slots: dict[str, tuple[int, str, str, str]] = {}
    for idx, line in enumerate(lines):
        m = tag_re.match(line)
        if not m:
            continue
        prefix, body = m.group(1), m.group(2)
        # Metadata and timestamp-only lines have no body to translate.
        if not body.strip():
            continue
        # LRC allows untagged continuation lyric lines; keep translating them
        # (prefix is empty) instead of silently dropping content. Tagged
        # lines preserve every leading time tag.
        lead = body[: len(body) - len(body.lstrip())]
        trail = body[len(body.rstrip()):]
        core = body.strip()
        key = str(idx)
        entries.append(FileEntry(key, core, f"line {idx + 1}"))
        slots[key] = (idx, prefix + lead, trail, core)

    def render(tr: Mapping[str, str]) -> str:
        out = list(lines)
        for key, (idx, prefix, trail, _core) in slots.items():
            if key in tr:
                translated = _single_line(tr[key])
                out[idx] = prefix + translated + trail
        return _reassemble(out, newline, trailing)

    return ParsedDocument(path, "lrc", entries, render)


_ASS_DEFAULT_FIELDS = ["Layer", "Start", "End", "Style", "Name", "MarginL", "MarginR",
                       "MarginV", "Effect", "Text"]


def _parse_ass(path: Path, text: str) -> ParsedDocument:
    newline = _newline_style(text)
    lines = text.splitlines()
    trailing = text.endswith(("\n", "\r"))
    entries: list[FileEntry] = []
    slots: dict[str, tuple[int, str, list[str], int, str]] = {}
    section = ""
    fields = list(_ASS_DEFAULT_FIELDS)
    text_idx = len(fields) - 1
    event_num = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped.lower()
            continue
        if section != "[events]":
            continue
        if stripped.lower().startswith("format:"):
            raw_fields = stripped.split(":", 1)[1]
            fields = [f.strip() for f in raw_fields.split(",")]
            if "Text" in fields:
                text_idx = fields.index("Text")
            else:
                text_idx = len(fields) - 1
            continue
        if not stripped.lower().startswith("dialogue:"):
            continue
        kind, payload = line.split(":", 1)
        lead_ws = payload[: len(payload) - len(payload.lstrip())]
        parts = payload.lstrip().split(",", maxsplit=max(0, len(fields) - 1))
        if len(parts) <= text_idx:
            continue
        raw_text = parts[text_idx]
        # ASS uses literal \N for line breaks; translate as real newlines.
        source_text = raw_text.replace("\\N", "\n").replace("\\n", "\n")
        key = str(event_num)
        event_num += 1
        if not source_text.strip():
            continue
        entries.append(FileEntry(key, source_text, f"event {event_num}"))
        slots[key] = (idx, kind + ":" + lead_ws, parts, text_idx, raw_text)

    def render(tr: Mapping[str, str]) -> str:
        out = list(lines)
        for key, (idx, prefix, parts, t_idx, raw_text) in slots.items():
            if key not in tr:
                continue
            new_text = str(tr[key]).replace("\r\n", "\n")
            new_text = new_text.replace("\n", "\\N")
            new_parts = list(parts)
            new_parts[t_idx] = new_text
            out[idx] = prefix + ",".join(new_parts)
        return _reassemble(out, newline, trailing)

    return ParsedDocument(path, "ass", entries, render)


# ---------------------------------------------------------------------------
# Subtitle formats (SRT / VTT)
# ---------------------------------------------------------------------------

def _parse_subtitles(path: Path, text: str, vtt: bool = False) -> ParsedDocument:
    newline = _newline_style(text)
    lines = text.splitlines()
    trailing = text.endswith(("\n", "\r"))
    out_segments: list[tuple] = []
    entries: list[FileEntry] = []
    cue_num = 0
    for kind, block in _scan_blocks(lines):
        if kind == "blank":
            out_segments.append(("blank", block))
            continue
        upper0 = block[0].strip().upper()
        if vtt and re.match(r"^(?:WEBVTT|NOTE|STYLE|REGION)(?:\s|$)", upper0):
            out_segments.append(("raw", block))
            continue
        ts_idx = next((j for j, ln in enumerate(block) if "-->" in ln), None)
        if ts_idx is None or ts_idx + 1 >= len(block):
            out_segments.append(("raw", block))
            continue
        head = block[: ts_idx + 1]
        text_lines = block[ts_idx + 1:]
        key = str(cue_num)
        cue_num += 1
        joined = "\n".join(text_lines)
        entries.append(FileEntry(key, joined, f"cue {cue_num}"))
        out_segments.append(("cue", head, key, text_lines))

    def render(tr: Mapping[str, str]) -> str:
        out_lines: list[str] = []
        for seg in out_segments:
            if seg[0] == "blank" or seg[0] == "raw":
                out_lines.extend(seg[1])
            else:
                _tag, head, key, original_text = seg
                out_lines.extend(head)
                if key in tr:
                    repl = str(tr[key]).replace("\r\n", "\n").rstrip("\n")
                    out_lines.extend(repl.split("\n"))
                else:
                    out_lines.extend(original_text)
        return _reassemble(out_lines, newline, trailing)

    return ParsedDocument(path, "vtt" if vtt else "srt", entries, render)


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def _detect_json_indent(raw: str):
    m = re.search(r"\n([ \t]+)\"", raw)
    if not m:
        return None
    indent = m.group(1)
    if indent.startswith("\t"):
        return "\t"
    return len(indent)


def _parse_json(path: Path, raw: str) -> ParsedDocument:
    data = json.loads(raw)
    entries: list[FileEntry] = []
    used: set[str] = set()

    def unique_key(candidate: str) -> str:
        key = candidate
        n = 2
        while key in used:
            key = f"{candidate}#{n}"
            n += 1
        used.add(key)
        return key

    def walk(value, path: str):
        if isinstance(value, dict):
            for k, v in value.items():
                child_path = str(k) if not path else f"{path}.{k}"
                if isinstance(v, str):
                    if v.strip():
                        key = unique_key(child_path)
                        entries.append(FileEntry(key, v, f"key {child_path}"))
                else:
                    walk(v, child_path)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                child_path = str(i) if not path else f"{path}.{i}"
                if isinstance(v, str):
                    if v.strip():
                        key = unique_key(child_path)
                        entries.append(FileEntry(key, v, f"item {child_path}"))
                else:
                    walk(v, child_path)

    walk(data, "")
    indent = _detect_json_indent(raw)
    trailing = raw.endswith(("\n", "\r"))

    def render(tr: Mapping[str, str]) -> str:
        target = copy.deepcopy(data)
        seen: set[str] = set()

        def uniq(candidate: str) -> str:
            key = candidate
            n = 2
            while key in seen:
                key = f"{candidate}#{n}"
                n += 1
            seen.add(key)
            return key

        def apply(value, path: str):
            if isinstance(value, dict):
                for k in list(value.keys()):
                    child_path = str(k) if not path else f"{path}.{k}"
                    v = value[k]
                    if isinstance(v, str):
                        if v.strip():
                            key = uniq(child_path)
                            if key in tr:
                                value[k] = str(tr[key])
                    else:
                        apply(v, child_path)
            elif isinstance(value, list):
                for i, v in enumerate(value):
                    child_path = str(i) if not path else f"{path}.{i}"
                    if isinstance(v, str):
                        if v.strip():
                            key = uniq(child_path)
                            if key in tr:
                                value[i] = str(tr[key])
                    else:
                        apply(v, child_path)

        apply(target, "")
        rendered = json.dumps(target, ensure_ascii=False, indent=indent)
        return rendered + ("\n" if trailing else "")

    return ParsedDocument(path, "json", entries, render)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_file(path: Path | str) -> ParsedDocument:
    p = Path(path)
    suffix = p.suffix.lower()
    raw = _read_text(p)
    if suffix == ".json":
        return _parse_json(p, raw)
    if suffix == ".srt":
        return _parse_subtitles(p, raw, vtt=False)
    if suffix == ".vtt":
        return _parse_subtitles(p, raw, vtt=True)
    if suffix == ".lrc":
        return _parse_lrc(p, raw)
    if suffix in (".ass", ".ssa"):
        return _parse_ass(p, raw)
    if suffix in (".md", ".markdown"):
        return _parse_plain(p, raw, markdown=True)
    return _parse_plain(p, raw, markdown=False)


def iter_file_texts(path: Path | str) -> list[tuple[str, str]]:
    doc = parse_file(path)
    return [(e.key, e.text) for e in doc.entries]


def entry_locators(path: Path | str) -> dict[str, str]:
    return parse_file(path).locators()


def write_translated(path: Path | str, pairs: list[tuple[str, str]],
                     keep_origin: bool = True, *,
                     commit: Callable[[Path, Path], bool] | None = None) -> Path | None:
    """Render translated entries over the original structure and atomically write.

    ``keep_origin`` is accepted for API compatibility; output naming is
    ``luna_<name>`` (``ts_<name>`` for JSON).
    """
    p = Path(path)
    doc = parse_file(p)
    translations = {str(k): str(v) for k, v in pairs}
    content = doc.render(translations)
    prefix = "ts_" if p.suffix.lower() == ".json" else "luna_"
    out_path = p.parent / f"{prefix}{p.name}"

    temporary: Path | None = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                dir=out_path.parent, prefix=f".{out_path.name}.",
                                suffix=".tmp", delete=False) as f:
            temporary = Path(f.name)
            f.write(content)
        if commit is None:
            temporary.replace(out_path)
        elif not commit(temporary, out_path):
            return None
        return out_path
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
