import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from crescent.hook.manager import HookManager
from crescent.hook.preload_backend import PreloadSocketBackend


def test_preload_backend_refuses_live_socket_and_preserves_it(tmp_path):
    import socket

    sock_path = tmp_path / "hook.sock"
    live = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    live.bind(str(sock_path))
    live.listen(1)
    try:
        before = os.lstat(sock_path)
        be = PreloadSocketBackend(sock_path=sock_path)
        with pytest.raises(OSError, match="already in use"):
            be.attach("", on_text=lambda ev: None)
        after = os.lstat(sock_path)
        assert (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
        assert not be.status.attached
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            probe.settimeout(1.0)
            probe.connect(str(sock_path))
        finally:
            probe.close()
    finally:
        live.close()


def test_preload_backend_refuses_symlink_and_replaces_stale_socket(tmp_path):
    import socket

    target = tmp_path / "target.txt"
    target.write_text("keep", encoding="utf-8")
    sock_path = tmp_path / "hook.sock"
    sock_path.symlink_to(target)
    be = PreloadSocketBackend(sock_path=sock_path)
    with pytest.raises(OSError, match="unsafe"):
        be.attach("", on_text=lambda ev: None)
    assert sock_path.is_symlink()
    assert target.read_text(encoding="utf-8") == "keep"
    sock_path.unlink()

    stale_path = tmp_path / "stale.sock"
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(str(stale_path))
    stale.close()
    be2 = PreloadSocketBackend(sock_path=stale_path)
    try:
        st = be2.attach("", on_text=lambda ev: None)
        assert st.attached
        assert stale_path.exists()
    finally:
        be2.detach()
    assert not stale_path.exists()


def test_ld_preload_end_to_end_pango_and_harfbuzz(tmp_path):
    cc = shutil.which("cc") or shutil.which("gcc")
    if not cc:
        pytest.skip("no C compiler available")

    repo_root = Path(__file__).resolve().parents[1]
    src_c = repo_root / "csrc" / "crescent_hook_preload.c"
    assert src_c.is_file()

    preload_so = tmp_path / "libcrescent_hook.so"
    subprocess.run(
        [cc, "-shared", "-fPIC", "-O2", "-Wall", "-Wextra", str(src_c), "-ldl", "-pthread", "-o", str(preload_so)],
        check=True,
    )

    # Dummy shared lib exporting pango_layout_set_text and hb_buffer_add_utf8
    dummy_lib_c = tmp_path / "dummy_lib.c"
    dummy_lib_c.write_text(
        "void pango_layout_set_text(void *l, const char *t, int n) { (void)l; (void)t; (void)n; }\n"
        "void hb_buffer_add_utf8(void *b, const char *t, int l, unsigned o, int il) "
        "{ (void)b; (void)t; (void)l; (void)o; (void)il; }\n",
        encoding="utf-8",
    )
    dummy_so = tmp_path / "libdummy_text.so"
    subprocess.run([cc, "-shared", "-fPIC", str(dummy_lib_c), "-o", str(dummy_so)], check=True)

    # Tiny native "game" calling both APIs with Japanese UTF-8 text
    game_c = tmp_path / "fake_game.c"
    game_c.write_text(
        '#include <unistd.h>\n'
        'extern void pango_layout_set_text(void *l, const char *t, int n);\n'
        'extern void hb_buffer_add_utf8(void *b, const char *t, int l, unsigned o, int il);\n'
        '__attribute__((noinline)) static void draw_pango(void) {\n'
        '  pango_layout_set_text((void*)0, "\\xe7\\x95\\xb0\\xe8\\xad\\xb0\\xe3\\x81\\x82\\xe3\\x82\\x8a!", -1);\n'
        '}\n'
        '__attribute__((noinline)) static void draw_hb(void) {\n'
        '  const char *s = "\\xe3\\x81\\x93\\xe3\\x82\\x93\\xe3\\x81\\xab\\xe3\\x81\\xa1\\xe3\\x81\\xaf\\xe4\\xb8\\x96\\xe7\\x95\\x8c";\n'
        '  hb_buffer_add_utf8((void*)0, s, -1, 0, -1);\n'
        '}\n'
        'int main(void) {\n'
        '  draw_pango();\n'
        '  draw_hb();\n'
        '  usleep(50000);\n'
        '  return 0;\n'
        '}\n',
        encoding="utf-8",
    )
    game_bin = tmp_path / "fake_game"
    subprocess.run(
        [cc, str(game_c), f"-L{tmp_path}", "-ldummy_text", f"-Wl,-rpath,{tmp_path}", "-o", str(game_bin)],
        check=True,
    )

    sock_path = tmp_path / "hook.sock"
    be = PreloadSocketBackend(sock_path=sock_path)
    mgr = HookManager(backend=be, flush_ms=0)
    mgr.start("fake_game")
    try:
        env = dict(os.environ)
        env["LD_PRELOAD"] = str(preload_so)
        env["CRESCENT_HOOK_SOCK"] = str(sock_path)
        res = subprocess.run([str(game_bin)], env=env, check=True, timeout=10)
        assert res.returncode == 0

        for _ in range(50):
            if len(mgr.threads()) >= 2:
                break
            time.sleep(0.02)

        threads = mgr.threads()
        names = {t.name for t in threads}
        texts = {t.last_text for t in threads}
        assert "pango_layout_set_text" in names
        assert "hb_buffer_add_utf8" in names
        assert "異議あり!" in texts
        assert "こんにちは世界" in texts
    finally:
        mgr.stop()
