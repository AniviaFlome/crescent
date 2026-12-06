"""Textractor / LunaHook H/R/E hook-code parser and validator. Stdlib only."""
from __future__ import annotations

import re
from dataclasses import dataclass

_HEX_OFF_RE = re.compile(r"^[+-]?(?:0x)?[0-9A-Fa-f]+$")


@dataclass
class ParsedHookCode:
    raw: str
    kind: str  # H | R | E
    encoding: str = "utf-16le"  # shift_jis | utf-16le | utf-16be | utf-8 | utf-32le | ascii
    is_string: bool = True
    no_context: bool = False
    big_endian: bool = False
    codepage: int = 932
    data_offset: int = 0
    data_indirect: int | None = None
    split_offset: int | None = None
    split_indirect: int | None = None
    address: int | None = None
    relative: bool = False
    module: str = ""
    function: str = ""
    native_symbol: bool = False


def _parse_signed_hex(token: str, label: str) -> int:
    s = (token or "").strip()
    if not s or not _HEX_OFF_RE.match(s):
        raise ValueError(f"invalid {label} offset: {token!r}")
    return int(s, 16)


def _parse_offset_pair(part: str, label: str) -> tuple[int, int | None]:
    if "*" in part:
        base_s, ind_s = part.split("*", 1)
        return _parse_signed_hex(base_s, label), _parse_signed_hex(ind_s, f"{label} deref")
    return _parse_signed_hex(part, label), None


def parse_hook_code(raw: str) -> ParsedHookCode:
    """Parse a Textractor / LunaHook H, R, or E code (plus native @lib!sym syntax)."""
    raw_s = raw or ""
    if "\n" in raw_s or "\r" in raw_s or "\x00" in raw_s:
        raise ValueError("hook code cannot contain newlines or NUL bytes")
    text = raw_s.strip()
    if not text:
        raise ValueError("hook code cannot be empty")
    body = text[1:].strip() if text.startswith("/") else text
    if not body:
        raise ValueError("hook code cannot be empty")

    kind = body[0].upper()
    if kind not in ("H", "R", "E"):
        raise ValueError(f"unsupported hook code prefix {body[0]!r} (expected H, R, or E)")

    if kind == "E":
        rest = body[1:].lstrip(":").strip()
        if not rest:
            raise ValueError("E-code must include an engine identifier")
        return ParsedHookCode(raw=text, kind="E", function=rest)

    if "@" not in body:
        raise ValueError(f"{kind}-code missing '@' address/target separator")

    head, addr_part = body[1:].split("@", 1)
    if not addr_part.strip():
        raise ValueError(f"{kind}-code missing target after '@'")

    # Parse flags + optional codepage before offset/split
    encoding = "utf-16le" if kind == "R" else "shift_jis"
    is_string = False
    no_context = False
    big_endian = False
    codepage = 932

    i = 0
    while i < len(head):
        ch = head[i]
        up = ch.upper()
        if up in ("A", "B", "W", "H", "S", "Q", "V", "U", "L", "N", "F", "X", "Z"):
            if up == "A":
                encoding, is_string = "shift_jis", False
            elif up == "B":
                encoding, is_string, big_endian = "utf-16be", False, True
            elif up in ("W", "H"):
                encoding, is_string = "utf-16le", False
            elif up == "S":
                encoding, is_string = "shift_jis", True
            elif up == "Q":
                encoding, is_string = "utf-16le", True
            elif up in ("V", "L"):
                encoding, is_string, codepage = "utf-8", True, 65001
            elif up == "U":
                encoding, is_string = "utf-32le", True
            elif up == "N":
                no_context = True
            i += 1
        elif up == "C":
            i += 1
            j = i
            while j < len(head) and head[j].isdigit():
                j += 1
            if j == i:
                raise ValueError(f"expected numeric codepage after {ch!r}")
            codepage = int(head[i:j])
            if codepage == 65001:
                encoding = "utf-8"
            i = j
        else:
            break

    off_part = head[i:].strip()
    if "#" in off_part:
        cp_left, cp_right = off_part.split("#", 1)
        if cp_left.strip().isdigit():
            codepage = int(cp_left.strip())
            off_part = cp_right.strip()
        elif not cp_left.strip() and cp_right.strip().isdigit():
            codepage = int(cp_right.strip())
            off_part = ""
        else:
            raise ValueError(f"expected numeric codepage around '#' in {off_part!r}")
        if codepage == 65001:
            encoding = "utf-8"
    data_offset = 0
    data_indirect: int | None = None
    split_offset: int | None = None
    split_indirect: int | None = None
    if off_part:
        if ":" in off_part:
            left, right = off_part.split(":", 1)
            if left.strip():
                data_offset, data_indirect = _parse_offset_pair(left, "data")
            if right.strip():
                split_offset, split_indirect = _parse_offset_pair(right, "split")
        else:
            data_offset, data_indirect = _parse_offset_pair(off_part, "data")

    # Parse target after '@'
    addr_s = addr_part.strip()
    address: int | None = None
    relative = False
    module = ""
    function = ""
    native_symbol = False

    if "!" in addr_s and (":" not in addr_s or addr_s.index("!") < addr_s.index(":")):
        mod_s, func_s = addr_s.split("!", 1)
        module = mod_s.strip()
        function = func_s.strip()
        if not module or not function:
            raise ValueError("native symbol hook must specify module!function")
        native_symbol = True
    else:
        parts = addr_s.split(":")
        raw_addr = parts[0].strip()
        if raw_addr:
            if raw_addr.startswith("+"):
                relative = True
                raw_addr = raw_addr[1:].strip()
            if not _HEX_OFF_RE.match(raw_addr):
                raise ValueError(f"invalid address {parts[0]!r}")
            address = int(raw_addr, 16)
        if len(parts) >= 2:
            module = parts[1].strip()
        if len(parts) >= 3:
            function = parts[2].strip()
            if not is_string and encoding == "shift_jis" and not head:
                pass
        if len(parts) > 3:
            raise ValueError("too many ':' segments after '@'")
        if address is None and not (module and function):
            raise ValueError("hook code needs an address or module:function")

    return ParsedHookCode(
        raw=text,
        kind=kind,
        encoding=encoding,
        is_string=is_string,
        no_context=no_context,
        big_endian=big_endian,
        codepage=codepage,
        data_offset=data_offset,
        data_indirect=data_indirect,
        split_offset=split_offset,
        split_indirect=split_indirect,
        address=address,
        relative=relative,
        module=module,
        function=function,
        native_symbol=native_symbol,
    )


def validate_hook_code(raw: str) -> tuple[bool, str]:
    """Return (valid, error_message) for UI/CLI hook-code validation."""
    try:
        parse_hook_code(raw)
        return True, ""
    except ValueError as e:
        return False, str(e)
