"""LD_PRELOAD Unix-socket hook backend for native Linux games. Stdlib only.

Zero Frida, zero ptrace_scope issues: works with Steam Launch Options
 by setting LD_PRELOAD=libcrescent_hook.so
and CRESCENT_HOOK_SOCK=<socket_path>.
"""
from __future__ import annotations

import json
import os
import selectors
import shutil
import socket
import stat
import subprocess
import threading
from pathlib import Path

from .base import HookBackend, HookEvent, HookStatus
from .frida_backend import _looks_like_game_text


def hook_socket_path() -> Path:
    from ..ipc import _private_tmp_socket_dir

    base = os.environ.get("XDG_RUNTIME_DIR") or ""
    uid = os.getuid() if hasattr(os, "getuid") else 0
    if base:
        candidate = Path(base) / f"crescent-hook-{uid}.sock"
        if len(str(candidate).encode("utf-8")) < 100:
            return candidate
    return _private_tmp_socket_dir("crescent-hook", uid) / "hook.sock"


def _csrc_path() -> Path:
    return Path(__file__).resolve().parents[3] / "csrc" / "crescent_hook_preload.c"


def _cache_preload_path() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "crescent" / "libcrescent_hook.so"


def find_preload_library() -> Path | None:
    """Locate a prebuilt libcrescent_hook.so if present."""
    env_path = (os.environ.get("CRESCENT_HOOK_PRELOAD_LIB") or "").strip()
    if env_path:
        p = Path(env_path)
        if p.is_file():
            return p
    candidates = [
        Path(__file__).resolve().parents[3] / "build" / "libcrescent_hook.so",
        _cache_preload_path(),
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def ensure_preload_library(compile_if_missing: bool = True) -> Path | None:
    """Return path to libcrescent_hook.so, compiling into XDG cache in dev runs."""
    found = find_preload_library()
    src = _csrc_path()
    cache_path = _cache_preload_path()
    if found is not None:
        if src.is_file() and found == cache_path:
            try:
                if found.stat().st_mtime >= src.stat().st_mtime:
                    return found
            except OSError:
                return found
        else:
            return found
    if not compile_if_missing or not src.is_file():
        return None
    cc = shutil.which("cc") or shutil.which("gcc")
    if not cc:
        return None
    out_dir = cache_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    out = cache_path
    tmp = out_dir / f".libcrescent_hook.{os.getpid()}.so"
    res = subprocess.run(
        [cc, "-shared", "-fPIC", "-O2", str(src), "-ldl", "-pthread", "-o", str(tmp)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    if res.returncode != 0 or not tmp.is_file():
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    tmp.replace(out)
    return out


class PreloadSocketBackend(HookBackend):
    """Unix-socket listener receiving JSON-lines events from libcrescent_hook.so."""

    name = "ldpreload"

    def __init__(self, sock_path: Path | str | None = None, min_len: int = 2):
        self.sock_path = Path(sock_path) if sock_path else hook_socket_path()
        self.min_len = min_len
        self._srv: socket.socket | None = None
        self._bound_identity: tuple[int, int] | None = None
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_text = None
        self._status = HookStatus(backend=self.name)
        self._clients: dict[socket.socket, bytearray] = {}

    def available(self) -> bool:
        return find_preload_library() is not None or (
            _csrc_path().is_file() and bool(shutil.which("cc") or shutil.which("gcc"))
        )

    def list_processes(self) -> list[dict]:
        from .wine_env import list_processes
        return [p.to_dict() for p in list_processes() if p.kind == "native"]

    def _prepare_socket_path(self) -> None:
        """Remove only a stale, user-owned socket; never clobber live/foreign paths."""
        from ..ipc import _is_owned_non_symlink, _probe_socket_status

        if not os.path.lexists(self.sock_path):
            return
        try:
            before = os.lstat(self.sock_path)
        except FileNotFoundError:
            return
        if (not stat.S_ISSOCK(before.st_mode)
                or not _is_owned_non_symlink(self.sock_path)):
            raise OSError(
                f"refusing to replace unsafe hook socket path {self.sock_path}")
        status = _probe_socket_status(self.sock_path, timeout=0.2)
        if status == "missing":
            return
        if status != "stale":
            raise OSError(
                f"hook socket {self.sock_path} is already in use or "
                f"unprobeable ({status})")
        try:
            after = os.lstat(self.sock_path)
        except FileNotFoundError:
            return
        if (not stat.S_ISSOCK(after.st_mode)
                or (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino)
                or not _is_owned_non_symlink(self.sock_path)):
            raise OSError(f"hook socket {self.sock_path} changed while preparing")
        try:
            self.sock_path.unlink()
        except FileNotFoundError:
            pass

    def attach(self, pid_or_name: int | str = "preload", on_text=None) -> HookStatus:
        from ..ipc import _IpcLifecycleLock

        self.detach()
        self._on_text = on_text
        self._stop_ev.clear()
        self.sock_path.parent.mkdir(parents=True, exist_ok=True)
        with _IpcLifecycleLock(self.sock_path):
            self._prepare_socket_path()
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            identity: tuple[int, int] | None = None
            try:
                srv.bind(str(self.sock_path))
                st = os.lstat(self.sock_path)
                if not stat.S_ISSOCK(st.st_mode):
                    raise OSError("bound hook path is not a socket")
                identity = (st.st_dev, st.st_ino)
                os.chmod(self.sock_path, 0o600)
                srv.listen(16)
                st_after = os.lstat(self.sock_path)
                if (not stat.S_ISSOCK(st_after.st_mode)
                        or (st_after.st_dev, st_after.st_ino) != identity):
                    raise OSError("bound hook path changed before listen completed")
                srv.setblocking(False)
            except Exception:
                try:
                    srv.close()
                except OSError:
                    pass
                try:
                    cur = os.lstat(self.sock_path)
                    if (identity is not None and stat.S_ISSOCK(cur.st_mode)
                            and (cur.st_dev, cur.st_ino) == identity):
                        self.sock_path.unlink()
                except Exception:
                    pass
                raise
            self._bound_identity = identity
            self._srv = srv
        self._thread = threading.Thread(
            target=self._serve_loop, name="crescent-preload-hook", daemon=True
        )
        self._thread.start()
        self._status = HookStatus(
            attached=True,
            process=str(pid_or_name or "LD_PRELOAD listener"),
            pid=0,
            detail=f"listening on {self.sock_path.name}",
            backend=self.name,
            kind="native",
        )
        return self._status

    def _serve_loop(self) -> None:
        srv = self._srv
        if srv is None:
            return
        sel = selectors.DefaultSelector()
        sel.register(srv, selectors.EVENT_READ, data="accept")
        try:
            while not self._stop_ev.is_set():
                events = sel.select(timeout=0.1)
                for key, _ in events:
                    if key.data == "accept":
                        try:
                            conn, _ = srv.accept()
                            conn.setblocking(False)
                            self._clients[conn] = bytearray()
                            sel.register(conn, selectors.EVENT_READ, data="client")
                        except OSError:
                            pass
                    else:
                        conn = key.fileobj
                        assert isinstance(conn, socket.socket)
                        try:
                            chunk = conn.recv(16384)
                        except OSError:
                            chunk = b""
                        if not chunk:
                            try:
                                sel.unregister(conn)
                            except Exception:
                                pass
                            self._clients.pop(conn, None)
                            try:
                                conn.close()
                            except OSError:
                                pass
                            continue
                        buf = self._clients.get(conn)
                        if buf is None:
                            continue
                        buf.extend(chunk)
                        if len(buf) > 65536 and b"\n" not in buf:
                            try:
                                sel.unregister(conn)
                            except Exception:
                                pass
                            self._clients.pop(conn, None)
                            try:
                                conn.close()
                            except OSError:
                                pass
                            continue
                        while b"\n" in buf:
                            idx = buf.index(b"\n")
                            raw = bytes(buf[:idx])
                            del buf[: idx + 1]
                            self._handle_line(raw.decode("utf-8", "replace"))
        finally:
            for conn in list(self._clients):
                try:
                    sel.unregister(conn)
                    conn.close()
                except Exception:
                    pass
            self._clients.clear()
            try:
                sel.close()
            except Exception:
                pass

    def _handle_line(self, line: str) -> None:
        s = line.strip()
        if not s:
            return
        try:
            msg = json.loads(s)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        text = str(msg.get("text") or "")
        fragment = bool(msg.get("fragment", False))
        if not fragment and not _looks_like_game_text(text, self.min_len):
            return
        sym = str(msg.get("sym") or "preload")
        ctx_s = str(msg.get("ctx") or "0x0")
        try:
            ctx = int(ctx_s, 16)
        except ValueError:
            ctx = 0
        try:
            pid = int(msg.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        if pid and not self._status.pid:
            self._status.pid = pid
        ev = HookEvent(
            text=text,
            address=ctx_s,
            info=sym,
            thread_name=sym,
            hook_code=f"H@preload!{sym}",
            ctx=ctx,
            pid=pid,
            fragment=fragment,
        )
        cb = self._on_text
        if cb is not None:
            try:
                cb(ev)
            except Exception:
                pass

    def detach(self) -> None:
        self._stop_ev.set()
        t = self._thread
        self._thread = None
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.0)
        srv = self._srv
        self._srv = None
        identity = self._bound_identity
        self._bound_identity = None
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
            try:
                st = os.lstat(self.sock_path)
                if (identity is not None and stat.S_ISSOCK(st.st_mode)
                        and (st.st_dev, st.st_ino) == identity):
                    self.sock_path.unlink()
            except OSError:
                pass
        self._status = HookStatus(backend=self.name)

    @property
    def status(self) -> HookStatus:
        return self._status


def _looks_like_nwjs_or_electron(argv: list[str]) -> bool:
    if not argv:
        return False
    base = os.path.basename(argv[0]).lower()
    if base in ("nw", "nwjs", "electron", "game"):
        parent = Path(argv[0]).resolve().parent
        if (parent / "package.json").is_file() or (parent / "www").is_dir():
            return True
    return base in ("nw", "nwjs")


def launch_with_hook(
    argv: list[str],
    *,
    sock_path: Path | None = None,
    freetype: bool = False,
    cdp_port: int = 9222,
) -> int:
    """Launch a native Linux game with LD_PRELOAD."""
    if not argv:
        raise ValueError("launch_with_hook requires a command to run")
    cmd = list(argv)
    env = dict(os.environ)

    if _looks_like_nwjs_or_electron(cmd) and not any(
        a.startswith("--remote-debugging-port") for a in cmd
    ):
        cmd.append(f"--remote-debugging-port={int(cdp_port)}")
    else:
        lib = ensure_preload_library(compile_if_missing=True)
        if lib is None:
            raise RuntimeError(
                "libcrescent_hook.so unavailable; no prebuilt library and no C compiler found"
            )
        prev = env.get("LD_PRELOAD", "").strip()
        env["LD_PRELOAD"] = f"{lib}:{prev}" if prev else str(lib)
        env["CRESCENT_HOOK_SOCK"] = str(sock_path or hook_socket_path())
        if freetype:
            env["CRESCENT_HOOK_FREETYPE"] = "1"

    res = subprocess.run(cmd, env=env, check=False)
    return int(res.returncode)
