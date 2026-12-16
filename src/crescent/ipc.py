"""Local Unix-socket IPC for instant Wayland compositor keybinds.

On Wayland compositors like niri/Hyprland/sway, compositor keybinds are the
most reliable global trigger. Sending a command over $XDG_RUNTIME_DIR/crescent.sock
wakes the already-running GUI instance in milliseconds — keeping the warm ONNX
session, pinned PipeWire window, layer-shell overlay, history, and LLM context
alive instead of spawning a cold standalone OCR process.
"""
from __future__ import annotations

import errno
import json
import os
import socket
import stat
import tempfile
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None


class _IpcLifecycleLock:
    """Cross-process flock serializing socket probe/bind/listen/unlink.

    The lock file is a sibling of the socket (``<socket>.lock``) so every
    process targeting the same socket path serializes on the same inode. It is
    opened without following symlinks, must be a regular file owned by the
    current user, and is kept at 0600.
    """

    def __init__(self, sock_path: Path):
        self.path = sock_path.with_name(sock_path.name + ".lock")
        self._fd: int | None = None

    def acquire(self) -> None:
        if self._fd is not None:
            return
        flags = os.O_CREAT | os.O_RDWR
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(str(self.path), flags, 0o600)
        try:
            st = os.fstat(fd)
            uid = os.getuid() if hasattr(os, "getuid") else 0
            if not stat.S_ISREG(st.st_mode) or st.st_uid != uid:
                raise PermissionError("unsafe IPC lock file")
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                pass
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        self._fd = fd

    def release(self) -> None:
        fd = self._fd
        self._fd = None
        if fd is None:
            return
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False


def _private_tmp_socket_dir(prefix: str, uid: int) -> Path:
    """Return a 0o700 user-owned directory under /tmp (never a symlink)."""
    d = Path("/tmp") / f"{prefix}-{uid}"
    try:
        d.mkdir(mode=0o700, exist_ok=True)
        st = os.lstat(d)
        if (stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode)
                and st.st_uid == uid and (st.st_mode & 0o077) == 0):
            return d
    except OSError:
        pass
    return Path(tempfile.mkdtemp(prefix=f"{prefix}-{uid}-", dir="/tmp"))


def _is_owned_non_symlink(p: Path) -> bool:
    """True when p does not exist, or is a non-symlink owned by the current user."""
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return False
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return st.st_uid == uid


def socket_path() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or ""
    uid = os.getuid() if hasattr(os, "getuid") else 0
    if base:
        candidate = Path(base) / f"crescent-{uid}.sock"
        # Linux AF_UNIX sun_path is capped at 108 bytes.
        if len(str(candidate).encode("utf-8")) < 100:
            return candidate
    return _private_tmp_socket_dir("crescent", uid) / "ipc.sock"


def _probe_socket_status(sock_path: Path, timeout: float = 0.3) -> str:
    """Classify an existing socket path via a non-destructive connect probe.

    Returns ``"live"`` when a listener accepted the connection (even if it
    never answers a command), ``"busy"`` when connect timed out (a listener is
    present but its accept backlog did not drain in time), ``"stale"`` when the
    kernel definitely refused the connection (bound file with no listener),
    ``"missing"`` when the path vanished, and ``"unknown"`` for anything else.
    Only ``"stale"``/``"missing"`` may be treated as safe to replace.
    """
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(timeout)
            probe.connect(str(sock_path))
        return "live"
    except FileNotFoundError:
        return "missing"
    except ConnectionRefusedError:
        return "stale"
    except TimeoutError:
        return "busy"
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            return "missing"
        if exc.errno == errno.ECONNREFUSED:
            return "stale"
        return "unknown"


def send_command(cmd: str, *, path: Path | None = None,
                 timeout: float = 2.0) -> tuple[bool, str]:
    """Send one command to a running Crescent GUI. Returns (delivered, detail)."""
    sock_path = path or socket_path()
    if not os.path.lexists(sock_path) or not _is_owned_non_symlink(sock_path):
        return False, ""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(str(sock_path))
            s.sendall((json.dumps({"cmd": str(cmd)}) + "\n").encode("utf-8"))
            data = s.recv(4096)
        if not data:
            return False, "empty reply"
        reply = json.loads(data.decode("utf-8", errors="replace").splitlines()[0])
        return bool(reply.get("ok", False)), str(reply.get("detail", "") or "")
    except OSError:
        return False, ""
    except Exception as e:
        return False, str(e)


def _capture_region_available(ctrl) -> bool:
    """Prefer the controller's captureRegionAvailable (includes extra regions).

    Falls back to regionValid for lightweight controller stubs.
    """
    marker = object()
    value = getattr(ctrl, "captureRegionAvailable", marker)
    if value is not marker:
        try:
            if callable(value):
                value = value()
            return bool(value)
        except Exception:
            pass
    return bool(getattr(ctrl, "regionValid", True))


class IpcServer:
    """Non-blocking Unix socket listener driven by Qt's QSocketNotifier."""

    def __init__(self, controller, path: Path | None = None):
        self.controller = controller
        self.path = path or socket_path()
        self._sock: socket.socket | None = None
        self._notifier = None
        self._bound_identity: tuple[int, int] | None = None
        # True when start() refused to take over because a listener already
        # owns the socket path (including a live peer that is still starting).
        self.existing_instance = False
        self.peer_detail = ""

    def start(self) -> bool:
        if self._sock is not None:
            return True
        self.existing_instance = False
        self.peer_detail = ""
        self._bound_identity = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with _IpcLifecycleLock(self.path):
                return self._start_locked()
        except Exception:
            self.peer_detail = self.peer_detail or "lock-failed"
            return False

    def _start_locked(self) -> bool:
        # Caller holds the cross-process lifecycle lock for self.path.
        # Reject symlinks or sockets owned by another user.
        if os.path.lexists(self.path):
            if not _is_owned_non_symlink(self.path):
                self.peer_detail = "foreign"
                return False
            try:
                before = os.lstat(self.path)
            except FileNotFoundError:
                before = None
            except OSError:
                self.peer_detail = "unreadable"
                return False
            if before is not None:
                status = _probe_socket_status(self.path, timeout=0.3)
                if status in ("live", "busy"):
                    self.existing_instance = True
                    self.peer_detail = status
                    return False
                if status == "stale":
                    # Re-check identity before unlinking so we never remove a
                    # socket another process just replaced.
                    try:
                        after = os.lstat(self.path)
                    except FileNotFoundError:
                        after = None
                    except OSError:
                        self.peer_detail = "unreadable"
                        return False
                    if after is not None:
                        changed = (
                            stat.S_ISLNK(after.st_mode)
                            or not stat.S_ISSOCK(after.st_mode)
                            or (after.st_dev, after.st_ino)
                            != (before.st_dev, before.st_ino)
                            or not _is_owned_non_symlink(self.path)
                        )
                        if changed:
                            if (not stat.S_ISLNK(after.st_mode)
                                    and stat.S_ISSOCK(after.st_mode)
                                    and _is_owned_non_symlink(self.path)):
                                status_after = _probe_socket_status(
                                    self.path, timeout=0.1)
                                self.existing_instance = True
                                self.peer_detail = (
                                    status_after
                                    if status_after in ("live", "busy")
                                    else "changed")
                            else:
                                self.peer_detail = "changed"
                            return False
                        try:
                            self.path.unlink()
                        except FileNotFoundError:
                            pass
                        except OSError:
                            self.peer_detail = "unlink-failed"
                            return False
                elif status == "unknown":
                    self.peer_detail = "probe-failed"
                    return False
                # "missing": path vanished after lstat; proceed to bind.
        srv: socket.socket | None = None
        bound_identity: tuple[int, int] | None = None
        try:
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(str(self.path))
            st = os.lstat(self.path)
            if not stat.S_ISSOCK(st.st_mode):
                raise OSError("bound IPC path is not a socket")
            bound_identity = (st.st_dev, st.st_ino)
            os.chmod(self.path, 0o600)
            srv.listen(8)
            st_after = os.lstat(self.path)
            if (not stat.S_ISSOCK(st_after.st_mode)
                    or (st_after.st_dev, st_after.st_ino) != bound_identity):
                raise OSError("bound IPC path changed before listen completed")
            # Record the identity only after the listener is active; while the
            # lifecycle lock is held no cooperating peer can replace the path.
            self._bound_identity = bound_identity
            srv.setblocking(False)
            self._sock = srv
            srv = None
            try:
                from PySide6.QtCore import QSocketNotifier
                notifier = QSocketNotifier(self._sock.fileno(), QSocketNotifier.Type.Read)
                notifier.activated.connect(self._accept_once)
                self._notifier = notifier
            except Exception:
                self._notifier = None
            return True
        except Exception as exc:
            had_bound = (
                self._bound_identity is not None or bound_identity is not None)
            if self._bound_identity is None and bound_identity is not None:
                self._bound_identity = bound_identity
            self._unlink_bound_path()
            if srv is not None:
                try:
                    srv.close()
                except OSError:
                    pass
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
                self._sock = None
            if (not had_bound and not self.existing_instance
                    and os.path.lexists(self.path)):
                status = _probe_socket_status(self.path, timeout=0.1)
                if status in ("live", "busy"):
                    self.existing_instance = True
                    self.peer_detail = status
                elif (getattr(exc, "errno", None) == errno.EADDRINUSE
                        and status != "missing"):
                    # Lost a bind race to another instance that is still
                    # between bind() and listen().
                    self.existing_instance = True
                    self.peer_detail = "busy"
            return False

    def _unlink_bound_path(self) -> None:
        """Unlink path only if it still refers to our bound socket inode.

        Caller must hold the IPC lifecycle lock.
        """
        identity = self._bound_identity
        self._bound_identity = None
        if identity is None:
            return
        try:
            st = os.lstat(self.path)
        except OSError:
            return
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISSOCK(st.st_mode):
            return
        if (st.st_dev, st.st_ino) != identity:
            return
        try:
            self.path.unlink()
        except OSError:
            pass

    def _accept_once(self) -> None:
        if self._sock is None:
            return
        while True:
            try:
                conn, _ = self._sock.accept()
            except BlockingIOError:
                return
            except OSError:
                return
            try:
                conn.settimeout(0.5)
                raw = conn.recv(4096).decode("utf-8", errors="replace").strip()
                cmd = ""
                if raw:
                    try:
                        cmd = str(json.loads(raw.splitlines()[0]).get("cmd", "")).strip()
                    except Exception:
                        cmd = raw.splitlines()[0].strip()
                ok, detail = self._dispatch(cmd)
                conn.sendall((json.dumps({"ok": ok, "detail": detail}) + "\n").encode("utf-8"))
            except Exception:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def _dispatch(self, cmd: str) -> tuple[bool, str]:
        c = (cmd or "").strip().lower()
        ctrl = self.controller
        if c == "ping":
            return True, "pong"
        if c == "trigger":
            if not _capture_region_available(ctrl):
                return False, "no region set"
            if getattr(ctrl, "regionStale", False):
                return False, "region stale"
            ctrl.triggerCapture()
            return True, "triggered"
        if c == "ocr-once":
            if not _capture_region_available(ctrl):
                return False, "no region set"
            if getattr(ctrl, "regionStale", False):
                return False, "region stale"
            ctrl.ocrOnce()
            return True, "ocr-once"
        if c == "toggle-pause":
            ctrl.togglePause()
            return True, "running" if ctrl.running else "paused"
        if c == "toggle-overlay":
            ctrl.toggleOverlay()
            return True, "shown" if ctrl.overlayVisible else "hidden"
        if c == "toggle-window":
            ctrl.toggleWindow()
            return True, "toggled"
        if c == "activate":
            fn = getattr(ctrl, "requestActivate", None)
            if callable(fn):
                fn()
                return True, "activated"
            return False, "activate unavailable"
        if c == "hook-listen-preload":
            ctrl.hookListenPreload()
            return True, "listening"
        return False, f"unknown command: {cmd}"

    def close(self) -> None:
        if self._notifier is not None:
            try:
                self._notifier.setEnabled(False)
                self._notifier.deleteLater()
            except Exception:
                pass
            self._notifier = None
        try:
            with _IpcLifecycleLock(self.path):
                self._unlink_bound_path()
        except OSError:
            # If the lifecycle lock cannot be opened, leave the path alone
            # rather than risk removing a peer's replacement.
            self._bound_identity = None
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
