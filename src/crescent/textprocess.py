"""Luna-style text pre/post processing. Stdlib only.

Ordered chain (subset of Luna postprocessconfig):
- strip control chars, normalize unicode, EN punctuation handling
- HOOK dedup filters: repeat-char (AAAABBBB->AB), repeat-line,
  progressive-substring (ABCD...BCD...CD->ABCD)
- newline handling, <>/HTML strip, {furigana} brace strip
- user string-replace table (plain/regex) + OCR/translation error-fix tables
- custom python hook: userconfig/mypost.py::POSTSOLVE

Embed mode only allows a safe subset (mirrors Luna embed restriction).
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field


def _dedup_repeat_chars(text: str) -> str:
    """Collapse uniform hook-style char repetition ('AAABBB' -> 'AB').

    Only collapses when the entire string is made of uniform k-length runs
    of each character (with at least 2 distinct characters), so normal game
    numbers ('1000', '$100,000') and punctuation ('...', '!!!') are never
    mangled.
    """
    n = len(text)
    if n < 4 or len(set(text)) < 2:
        return text
    for k in range(n // 2, 1, -1):
        if n % k != 0:
            continue
        if all(text[i:i + k] == text[i] * k for i in range(0, n, k)):
            return text[::k]
    return text


def _dedup_repeat_lines(text: str) -> str:
    """Collapse immediately repeated substrings: 'ABCDABCD' -> 'ABCD'."""
    n = len(text)
    if n < 8:
        return text
    # Start at 4 chars so common 2-3 char reduplicatives ('ドキドキ', 'haha') survive.
    for size in range(4, n // 2 + 1):
        if n % size == 0:
            unit = text[:size]
            if unit * (n // size) == text:
                return unit
    return text


def _dedup_progressive(text: str) -> str:
    """Typewriter backlog 'ABCD BCD CD D' -> 'ABCD' (suffix chain)."""
    parts = text.split(" ")
    if len(parts) < 2:
        return text
    first = parts[0]
    ok = True
    for p in parts[1:]:
        if not p or not first.endswith(p):
            ok = False
            break
    if ok and len(first) > len(parts[-1]):
        return first
    return text


def strip_controls(text: str) -> str:
    return "".join(c for c in text if c == "\n" or c == "\t" or not unicodedata.category(c).startswith("C"))


def strip_html(text: str) -> str:
    text = re.sub(r"</?[A-Za-z!][^>]*>", "", text)
    return html.unescape(text)


def strip_braces(text: str) -> str:
    """Remove {kanji/kana} furigana braces (keep kanji before /)."""
    def _repl(m: re.Match) -> str:
        inner = m.group(1)
        # Luna {漢字/かんじ} -> 漢字
        if "/" in inner:
            return inner.split("/", 1)[0]
        return inner
    return re.sub(r"\{([^{}]*)\}", _repl, text)


@dataclass
class ReplaceRule:
    pattern: str
    replacement: str
    regex: bool = False

    def apply(self, text: str) -> str:
        if self.regex:
            try:
                return re.sub(self.pattern, self.replacement, text)
            except re.error:
                return text
        return text.replace(self.pattern, self.replacement)


@dataclass
class TextProcessor:
    """Ordered, Luna-compatible text pipeline."""
    remove_controls: bool = True
    normalize_unicode: bool = True
    strip_html_tags: bool = True
    strip_brace_furigana: bool = True
    collapse_newlines: bool = True  # newlines -> space (non-JA behavior default)
    dedup_chars: bool = True
    dedup_lines: bool = True
    dedup_progressive: bool = True
    rules: list[ReplaceRule] = field(default_factory=list)
    embed_mode: bool = False

    def process(self, text: str) -> str:
        t = text or ""
        if self.remove_controls:
            t = strip_controls(t)
        # Embed allows only a safe subset (Luna restriction).
        if self.strip_html_tags and not self.embed_mode:
            t = strip_html(t)
        if self.strip_brace_furigana:
            t = strip_braces(t)
        if self.collapse_newlines and not self.embed_mode:
            t = t.replace("\r\n", " ").replace("\n", " ")
        if self.normalize_unicode:
            t = unicodedata.normalize("NFKC", t)
            t = re.sub(r"[ \t\u3000]+", " ", t).strip()
        if self.dedup_chars:
            t = _dedup_repeat_chars(t)
        if self.dedup_lines:
            t = _dedup_repeat_lines(t)
        if self.dedup_progressive:
            t = _dedup_progressive(t)
        for r in self.rules:
            t = r.apply(t)
        # Custom user hook: userconfig/mypost.py::POSTSOLVE (skipped in embed mode)
        if not self.embed_mode:
            t = _run_mypost(t)
        return t


def _run_mypost(text: str) -> str:
    try:
        import importlib.util
        import os
        from pathlib import Path
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
        p = Path(base) / "crescent" / "mypost.py"
        if not p.exists():
            return text
        spec = importlib.util.spec_from_file_location("crescent_mypost", str(p))
        if spec is None or spec.loader is None:
            return text
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        fn = getattr(mod, "POSTSOLVE", None)
        if callable(fn):
            out = fn(text)
            return str(out) if out is not None else text
    except Exception:
        pass
    return text
