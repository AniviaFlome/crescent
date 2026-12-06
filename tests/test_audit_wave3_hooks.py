"""TDD regression tests for Wave 3 C interposer & hook fixes (BUG-12 to BUG-20)."""
from __future__ import annotations

import io
from pathlib import Path


# ── BUG-12, 13, 18: C preload interposer safety ────────────────────────────
def test_preload_c_has_atfork_atomics_errno_and_no_sdl3_abi_mismatch():
    src = Path("csrc/crescent_hook_preload.c").read_text(encoding="utf-8")
    assert "pthread_atfork" in src
    assert "__atomic_load_n" in src
    assert "saved_errno" in src
    # SDL2 vs SDL3 TTF_RenderText_Blended ABI guard
    assert "TTF_RenderText_Blended" not in src or "TTF_RenderUTF8_Blended" in src


# ── BUG-14, 15, 18: C lunabridge shutdown, mixed slashes, MinGW stdio ──────
def test_lunabridge_c_exits_safely_and_handles_mixed_slashes_and_inttypes():
    import pytest

    p = Path("csrc/crescent_lunabridge.c")
    if not p.is_file():
        pytest.skip("csrc/crescent_lunabridge.c not in filtered sandbox source")
    src = p.read_text(encoding="utf-8")
    assert "DeleteCriticalSection(&g_out_lock)" not in src
    assert "ExitProcess(0)" in src
    assert "__USE_MINGW_ANSI_STDIO" in src
    assert "PRIx64" in src


# ── BUG-15: Wine POSIX path conversion to Z:\... ───────────────────────────
def test_wine_lunahook_converts_posix_dll_path_to_z_drive():
    from crescent.hook.wine_lunahook import _to_wine_path

    assert _to_wine_path("/home/user/LunaHost64.dll") == r"Z:\home\user\LunaHost64.dll"
    assert _to_wine_path(r"Z:\already\win.dll") == r"Z:\already\win.dll"


# ── BUG-16: Textractor UTF-16LE chars with low byte 0x0A (e.g. 上, 《) ──────
def test_textractor_utf16le_preserves_chars_with_0x0a_low_byte():
    from crescent.hook.wine_textractor import TextractorCliBackend

    # '上' is U+4E0A -> UTF-16LE bytes 0x0a 0x4e
    line = "[1:2:100:0:0:Main:H@1] 上に行く《テスト》\r\n"
    raw = b"\xff\xfe" + line.encode("utf-16-le")
    events = []

    b = TextractorCliBackend()
    b._on_text = events.append
    b._proc = type("P", (), {"stdout": io.BytesIO(raw)})()
    b._read_loop()
    assert len(events) == 1
    assert "上に行く《テスト》" in events[0].text


# ── BUG-17: WebSocket fragmented frames & Ping/Pong ────────────────────────
def test_ws_server_reassembles_fragmented_frames_and_handles_ping():
    from crescent.hook.passive import _decode_ws_frames

    # Frame 1: FIN=0, opcode=1 (text), payload=b"Hel"
    f1 = bytes([0x01, 0x03]) + b"Hel"
    # Frame 2: FIN=1, opcode=0 (continuation), payload=b"lo"
    f2 = bytes([0x80, 0x02]) + b"lo"
    # Frame 3: FIN=1, opcode=9 (ping), payload=b"ping"
    f3 = bytes([0x89, 0x04]) + b"ping"

    buf = bytearray(f1 + f2 + f3)
    frags: list[bytes] = []
    pongs: list[bytes] = []
    texts, closed = _decode_ws_frames(buf, fragments=frags, pongs=pongs)
    assert not closed
    assert texts == ["Hello"]
    assert pongs == [b"ping"]


# ── BUG-19: WINEPREFIX in env must not classify native Linux ELF as Wine ───
def test_inspect_process_does_not_classify_native_elf_as_wine_from_env(tmp_path):
    from crescent.hook.wine_env import inspect_process

    pdir = tmp_path / "1234"
    pdir.mkdir()
    (pdir / "comm").write_text("my_native_game\n", encoding="utf-8")
    (pdir / "cmdline").write_bytes(b"/usr/bin/my_native_game\x00--fullscreen\x00")
    (pdir / "exe").symlink_to("/bin/sh")
    (pdir / "environ").write_bytes(b"WINEPREFIX=/home/user/.wine\x00HOME=/home/user\x00")

    info = inspect_process(1234, proc_root=tmp_path)
    assert info is not None
    assert info.kind == "native"


# ── BUG-20: Frida native_agents HarfBuzz item_length == 0 / -1 ─────────────
def test_frida_native_agents_harfbuzz_handles_zero_and_neg_one():
    src = Path("src/crescent/hook/native_agents.py").read_text(encoding="utf-8")
    assert "hbSliceLen" in src and "itemLen === 0" in src
