import io
import json
import os
import struct
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from crescent.hook.wine_env import (
    build_in_prefix_command,
    discover_wine_engines,
    inspect_process,
    parse_pe_arch,
    resolve_wine_path,
)
from crescent.hook.wine_lunahook import LunaHookBridgeBackend
from crescent.hook.wine_textractor import (
    TextractorCliBackend,
    decode_textractor_chunk,
    parse_textractor_line,
)


def _make_pe(path: Path, machine: int) -> Path:
    buf = bytearray(0x100)
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, 0x80)
    buf[0x80:0x84] = b"PE\x00\x00"
    struct.pack_into("<H", buf, 0x84, machine)
    path.write_bytes(bytes(buf))
    return path


def test_parse_pe_arch_32_64_and_invalid(tmp_path):
    p32 = _make_pe(tmp_path / "vn32.exe", 0x014C)
    p64 = _make_pe(tmp_path / "vn64.exe", 0x8664)
    elf = tmp_path / "native"
    elf.write_bytes(b"\x7fELF" + b"\x00" * 64)
    assert parse_pe_arch(p32) == 32
    assert parse_pe_arch(p64) == 64
    assert parse_pe_arch(elf) is None


def test_inspect_wine_and_proton_proc_tree(tmp_path):
    pfx = tmp_path / "compatdata" / "787480" / "pfx"
    game_dir = pfx / "dosdevices" / "c:" / "Games"
    game_dir.mkdir(parents=True)
    exe = _make_pe(game_dir / "PWAAT.exe", 0x8664)

    # Fake /proc/4242
    pdir = tmp_path / "proc" / "4242"
    pdir.mkdir(parents=True)
    (pdir / "comm").write_text("PWAAT.exe\n", encoding="utf-8")
    (pdir / "cmdline").write_bytes(b"C:\\Games\\PWAAT.exe\x00")
    (pdir / "maps").write_text("7f0000-7f1000 r-xp 0000 00:00 0 /games/GameAssembly.dll\n", encoding="utf-8")
    env_bytes = (
        f"WINEPREFIX={pfx}\x00"
        f"STEAM_COMPAT_APP_ID=787480\x00"
        f"PRESSURE_VESSEL_RUNTIME=sniper\x00"
    ).encode()
    (pdir / "environ").write_bytes(env_bytes)

    assert resolve_wine_path("C:\\Games\\PWAAT.exe", str(pfx)) == exe
    info = inspect_process(4242, proc_root=tmp_path / "proc")
    assert info is not None
    assert info.kind == "proton64"
    assert info.arch == 64
    assert info.steam_appid == "787480"
    assert info.wine_prefix == str(pfx)
    assert info.engine_hint == "unity-il2cpp"
    assert info.in_pressure_vessel is True

    argv, env = build_in_prefix_command(info, "bridge.exe", ["--dll", "LunaHost64.dll"], use_pressure_vessel=False)
    assert argv[-3:] == ["bridge.exe", "--dll", "LunaHost64.dll"]
    assert env["WINEPREFIX"] == str(pfx)
    assert env["WINEDEBUG"] == "-all"


def test_discover_wine_engines(tmp_path):
    luna = tmp_path / "luna"
    tr = tmp_path / "tr"
    (luna / "x86").mkdir(parents=True)
    (tr / "x86").mkdir(parents=True)
    (tr / "x64").mkdir(parents=True)
    (luna / "LunaHost32.dll").write_bytes(b"x")
    (luna / "crescent-lunabridge32.exe").write_bytes(b"x")
    (tr / "x86" / "TextractorCLI.exe").write_bytes(b"x")
    (tr / "x64" / "TextractorCLI.exe").write_bytes(b"x")

    found = discover_wine_engines(str(luna), str(tr))
    assert found["lunahook"]["host32"].endswith("LunaHost32.dll")
    assert found["lunahook"]["bridge32"].endswith("crescent-lunabridge32.exe")
    assert found["textractor"]["cli32"].endswith("TextractorCLI.exe")
    assert found["textractor"]["cli64"].endswith("TextractorCLI.exe")


def test_textractor_cli_line_parsing_and_backend(tmp_path):
    utf16 = "[1A:100:401000:12:0:TextOutW:HW-4@401000] 異議あり!\r\n".encode("utf-16-le")
    assert "異議あり!" in decode_textractor_chunk(utf16)

    ev = parse_textractor_line("[1A:100:401000:12:0:TextOutW:HW-4@401000] 異議あり!")
    assert ev is not None
    assert ev.text == "異議あり!"
    assert ev.thread_name == "TextOutW"
    assert ev.hook_code == "HW-4@401000"
    assert ev.ctx == 0x12
    assert parse_textractor_line("[0:0:0:0:0:Console:HB0@0] noise") is None

    # Mock TextractorCLI subprocess
    r_fd, w_fd = os.pipe()
    stdin_buf = io.BytesIO()

    class FakeStdin:
        def write(self, b):
            stdin_buf.write(b)
            return len(b)

        def flush(self):
            pass

        def close(self):
            pass

    class FakeProc:
        def __init__(self):
            self.stdin = FakeStdin()
            self.stdout = os.fdopen(r_fd, "rb", buffering=0)
            self.stderr = io.BytesIO()

        def terminate(self):
            try:
                os.close(w_fd)
            except OSError:
                pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self.terminate()

    def fake_run(argv, **kwargs):
        return SimpleNamespace(returncode=0, stdout='"vn.exe","308","Console","1","50,000 K"\r\n')

    got = []
    be = TextractorCliBackend(popen_fn=lambda *a, **k: FakeProc(), run_fn=fake_run, proc_root=tmp_path)
    st = be.attach(555, got.append)
    assert st.attached is True
    assert be.insert_hook_code("HS4@401000") is True
    os.write(w_fd, "[2:134:402000:5:0:Kirikiri:HQ@402000] こんにちは世界\n".encode())
    for _ in range(40):
        if got:
            break
        time.sleep(0.02)
    assert len(got) == 1
    assert got[0].text == "こんにちは世界"
    assert got[0].thread_name == "Kirikiri"
    sent = stdin_buf.getvalue().decode()
    assert "attach -P" in sent
    assert "HS4@401000 -P" in sent
    be.detach()
    assert not be.status.attached


def test_lunahook_bridge_json_protocol(tmp_path):
    r_out, w_out = os.pipe()
    r_in, w_in = os.pipe()

    def fake_bridge_thread():
        with os.fdopen(r_in, "rb", buffering=0) as fin, os.fdopen(w_out, "wb", buffering=0) as fout:
            fout.write(b'{"v":1,"type":"ready","arch":32,"dll_loaded":true}\n')
            while True:
                line = fin.readline()
                if not line:
                    break
                req = json.loads(line.decode("utf-8"))
                cmd = req.get("cmd")
                rid = req.get("id", 0)
                if cmd == "list_procs":
                    fout.write((json.dumps({"v": 1, "type": "procs", "id": rid, "procs": [{"pid": 777, "name": "555"}]}) + "\n").encode())
                elif cmd == "attach":
                    fout.write((json.dumps({"v": 1, "type": "ack", "id": rid, "ok": True, "error": ""}) + "\n").encode())
                    fout.write((json.dumps({
                        "v": 1, "type": "text", "pid": req["pid"], "addr": "0x401234",
                        "ctx": 16, "ctx2": 0, "name": "Artemis", "hcode": "HQ@401234",
                        "text": "テスト台詞",
                    }) + "\n").encode())
                elif cmd == "insert_hook":
                    fout.write((json.dumps({"v": 1, "type": "ack", "id": rid, "ok": True, "error": ""}) + "\n").encode())
                elif cmd == "find_hooks":
                    fout.write((json.dumps({"v": 1, "type": "found_hook", "hcode": "HS4@405000", "text": "テスト台詞"}) + "\n").encode())
                    fout.write((json.dumps({"v": 1, "type": "ack", "id": rid, "ok": True, "error": ""}) + "\n").encode())
                elif cmd in ("detach", "quit"):
                    fout.write((json.dumps({"v": 1, "type": "ack", "id": rid, "ok": True, "error": ""}) + "\n").encode())
                    if cmd == "quit":
                        break

    class FakeBridgeProc:
        def __init__(self):
            self.stdin = os.fdopen(w_in, "wb", buffering=0)
            self.stdout = os.fdopen(r_out, "rb", buffering=0)
            self.stderr = io.BytesIO()
            self._t = threading.Thread(target=fake_bridge_thread, daemon=True)
            self._t.start()

        def terminate(self):
            pass

        def wait(self, timeout=None):
            self._t.join(timeout=1.0)
            return 0

        def kill(self):
            pass

    got = []
    be = LunaHookBridgeBackend(popen_fn=lambda *a, **k: FakeBridgeProc(), proc_root=tmp_path)
    st = be.attach(555, got.append)
    assert st.attached is True
    assert "winpid=777" in st.detail
    for _ in range(40):
        if got:
            break
        time.sleep(0.02)
    assert len(got) == 1
    assert got[0].text == "テスト台詞"
    assert got[0].thread_name == "Artemis"
    assert be.insert_hook_code("HS4@405000") is True
    hits = be.search_hooks("テスト台詞")
    assert hits and hits[0]["hook_code"] == "HS4@405000"
    be.detach()
    assert not be.status.attached
