"""Local Unix-socket IPC for instant Wayland compositor keybinds.

On Wayland compositors like niri/Hyprland/sway, compositor keybinds are the
most reliable global trigger. Sending a command over $XDG_RUNTIME_DIR/crescent.sock
wakes the already-running GUI instance in milliseconds — keeping the warm ONNX
session, pinned PipeWire window, layer-shell overlay, history, and LLM context
alive instead of spawning a cold standalone OCR process.
"""
from __future__ import annotations

import json
import os
import socket
import tempfile
from pathlib import Path


def socket_path() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    uid = os.getuid() if hasattr(os, "getuid") else 0
    candidate = Path(base) / f"crescent-{uid}.sock"
    # Linux AF_UNIX sun_path is capped at 108 bytes.
    if len(str(candidate).encode("utf-8")) >= 100:
        return Path("/tmp") / f"crescent-{uid}.sock"
    return candidate


def send_command(cmd: str, *, path: Path | None = None,
                 timeout: float = 2.0) -> tuple[bool, str]:
    """Send one command to a running Crescent GUI. Returns (delivered, detail)."""
    sock_path = path or socket_path()
    if not sock_path.exists():
        return False, ""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(str(sock_path))
            s.sendall((json.dumps({"cmd": str(cmd)}) + "\n").encode("utf-8"))
            data = s.recv(4096)
        if not data:
            return True, ""
        reply = json.loads(data.decode("utf-8", errors="replace").splitlines()[0])
        return bool(reply.get("ok", False)), str(reply.get("detail", "") or "")
    except OSError:
        return False, ""
    except Exception as e:
        return False, str(e)


class IpcServer:
    """Non-blocking Unix socket listener driven by Qt's QSocketNotifier."""

    def __init__(self, controller, path: Path | None = None):
        self.controller = controller
        self.path = path or socket_path()
        self._sock: socket.socket | None = None
        self._notifier = None

    def start(self) -> bool:
        if self._sock is not None:
            return True
        # Remove stale socket left behind after a hard kill.
        if self.path.exists():
            alive, _ = send_command("ping", path=self.path, timeout=0.3)
            if alive:
                return False
            try:
                self.path.unlink()
            except OSError:
                return False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            old_umask = os.umask(0o177)
            try:
                srv.bind(str(self.path))
                os.chmod(self.path, 0o600)
            finally:
                os.umask(old_umask)
            srv.listen(8)
            srv.setblocking(False)
            self._sock = srv
            try:
                from PySide6.QtCore import QSocketNotifier
                notifier = QSocketNotifier(srv.fileno(), QSocketNotifier.Type.Read)
                notifier.activated.connect(self._accept_once)
                self._notifier = notifier
            except Exception:
                self._notifier = None
            return True
        except Exception:
            self.close()
            return False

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
            if not getattr(ctrl, "regionValid", True):
                return False, "no region set"
            if getattr(ctrl, "regionStale", False):
                return False, "region stale"
            ctrl.triggerCapture()
            return True, "triggered"
        if c == "ocr-once":
            if not getattr(ctrl, "regionValid", True):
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
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
