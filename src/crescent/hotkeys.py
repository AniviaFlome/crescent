"""Global shortcuts via org.freedesktop.portal.GlobalShortcuts.

Wayland has no X11-style global key grab; the portal is the sanctioned way.
The compositor shows a confirmation dialog the first time and remembers the
binding. When the portal is unavailable, callers fall back to a normal
in-app QShortcut plus a compositor keybind that runs `crescent --ocr-once`.

All gi imports are lazy so this module imports anywhere.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from typing import ClassVar

from . import APP_ID
from .portal_registry import register_portal_app


class GlobalShortcutError(RuntimeError):
    pass


@dataclass
class Shortcut:
    id: str
    description: str
    preferred_trigger: str


def portal_available() -> bool:
    try:
        import gi  # noqa: F401 — the import IS the probe
    except Exception:
        return False
    return True


_XDG_MODS = {
    "ctrl": "CTRL",
    "control": "CTRL",
    "alt": "ALT",
    "shift": "SHIFT",
    "meta": "LOGO",
    "super": "LOGO",
    "logo": "LOGO",
}


def qt_to_xdg_trigger(sequence: str) -> str:
    """Convert a Qt shortcut sequence ('Ctrl+Shift+T') to XDG shortcuts spec."""
    raw = (sequence or "").strip()
    if not raw:
        return ""
    parts = [p.strip() for p in raw.split("+") if p.strip()]
    out: list[str] = []
    for i, part in enumerate(parts):
        low = part.lower()
        if i < len(parts) - 1 and low in _XDG_MODS:
            out.append(_XDG_MODS[low])
        elif len(part) == 1 and part.isalpha():
            out.append(part.lower())
        else:
            out.append(part)
    return "+".join(out)


class GlobalShortcutsPortal:
    """Minimal GlobalShortcuts client: CreateSession -> BindShortcuts -> Activated."""

    def __init__(self, app_id: str = APP_ID):
        self.app_id = app_id
        self._session = None
        self._bus = None
        self._sub = None
        self._callback = None
        self._pump_thread: threading.Thread | None = None
        self._pump_stop = threading.Event()
        self._ctx = None

    def _require(self):
        try:
            import gi
            gi.require_version("Gio", "2.0")
        except Exception as e:
            raise GlobalShortcutError(f"needs PyGObject: {e}") from e
        from gi.repository import Gio, GLib  # type: ignore
        return Gio, GLib

    def bind(self, shortcut: Shortcut, on_activated) -> str:
        """Bind one shortcut; returns the portal shortcut id."""
        ids = self.bind_many([shortcut], on_activated)
        return ids[0] if ids else shortcut.id

    def bind_many(self, shortcuts: list[Shortcut], on_activated) -> list[str]:
        """Bind several shortcuts in one portal session."""
        Gio, GLib = self._require()
        if not shortcuts:
            return []
        self.close()
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except Exception as e:
            raise GlobalShortcutError(f"no D-Bus session available: {e}") from e
        self._bus = bus
        self._callback = on_activated
        register_portal_app(bus, self.app_id)
        token = "crescent" + uuid.uuid4().hex[:8]
        sender = bus.get_unique_name().lstrip(":").replace(".", "_")
        self._session = f"/org/freedesktop/portal/desktop/session/{sender}/{token}s"

        session = self._request(bus, "CreateSession",
                                GLib.Variant("(a{sv})", ({
                                    "handle_token": GLib.Variant("s", token + "h"),
                                    "session_handle_token": GLib.Variant("s", token + "s"),
                                },)))
        session_path = session.get("session_handle")
        if not session_path:
            self.close()
            raise GlobalShortcutError("GlobalShortcuts CreateSession failed")
        self._session = session_path

        entries = [
            (s.id, {
                "description": GLib.Variant("s", s.description),
                "preferred_trigger": GLib.Variant("s", qt_to_xdg_trigger(s.preferred_trigger)),
            })
            for s in shortcuts
        ]
        try:
            self._request(bus, "BindShortcuts",
                          GLib.Variant("(oa(sa{sv})sa{sv})", (
                              session_path,
                              entries,
                              "",
                              {"handle_token": GLib.Variant("s", token + "b")},
                          )))
        except Exception:
            self.close()
            raise
        self._subscribe_activated(bus)
        self._start_pump()
        return [s.id for s in shortcuts]

    def _start_pump(self) -> None:
        """Qt does not iterate the GLib context; do it on a daemon thread."""
        if self._pump_thread is not None and self._pump_thread.is_alive():
            return
        self._pump_stop.clear()

        def run():
            try:
                from gi.repository import GLib  # type: ignore
                ctx = self._ctx or GLib.MainContext.default()
                while not self._pump_stop.is_set():
                    while ctx.pending():
                        ctx.iteration(False)
                    time.sleep(0.02)
            except Exception:
                pass

        self._pump_thread = threading.Thread(target=run, name="crescent-glib", daemon=True)
        self._pump_thread.start()

    def _subscribe_activated(self, bus) -> None:
        from gi.repository import Gio, GLib  # type: ignore

        def on_activated(conn, sender, path, iface, sig, params, user=None):
            try:
                session_handle, shortcut_id, _ts, _opts = params.unpack()
                if self._session and str(session_handle) != str(self._session):
                    return
                if self._callback is not None:
                    self._callback(str(shortcut_id))
            except Exception:
                pass

        # Bind signal delivery to a dedicated GLib MainContext so the pump
        # thread never contends with PortalCapture on the default context.
        ctx = GLib.MainContext.new()
        self._ctx = ctx
        ctx.push_thread_default()
        try:
            # GlobalShortcuts emits Activated on /org/freedesktop/portal/desktop
            # (with the session path as the first argument), not on the session
            # object path. Gio.DBusSignalFlags.NONE adds the D-Bus match rule.
            self._sub = bus.signal_subscribe(
                "org.freedesktop.portal.Desktop",
                "org.freedesktop.portal.GlobalShortcuts", "Activated",
                "/org/freedesktop/portal/desktop", None,
                Gio.DBusSignalFlags.NONE, on_activated)
        finally:
            ctx.pop_thread_default()

    def _request(self, bus, method: str, params, timeout_s: int = 120) -> dict:
        from gi.repository import Gio, GLib  # type: ignore
        ctx = GLib.MainContext.new()
        loop = GLib.MainLoop(ctx)
        responses: dict = {}
        req_path = None
        timeout_source = None
        expired = False
        deadline = time.monotonic() + timeout_s
        options = params.unpack()[-1]
        sender = bus.get_unique_name().lstrip(":").replace(".", "_")
        predicted = f"/org/freedesktop/portal/desktop/request/{sender}/{options['handle_token']}"

        def on_response(conn, sender, path, iface, sig, p, user=None):
            # Subscribe before the call, retain early replies, and never replace
            # the subscription: Response may precede the method return.
            responses[path] = p
            if path == req_path:
                loop.quit()

        def on_timeout():
            nonlocal expired
            expired = True
            loop.quit()
            return False

        ctx.push_thread_default()
        sub = bus.signal_subscribe("org.freedesktop.portal.Desktop",
                                   "org.freedesktop.portal.Request", "Response",
                                   None, None, Gio.DBusSignalFlags.NONE,
                                   on_response)
        try:
            reply = bus.call_sync("org.freedesktop.portal.Desktop",
                                  "/org/freedesktop/portal/desktop",
                                  "org.freedesktop.portal.GlobalShortcuts", method,
                                  params, None, Gio.DBusCallFlags.NONE,
                                  max(1, int(timeout_s * 1000)), None)
            req_path = reply.unpack()[0]
            if req_path not in responses:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise GlobalShortcutError(f"portal {method} timed out")
                timeout_source = GLib.timeout_source_new(max(1, int(remaining * 1000)))
                timeout_source.set_callback(on_timeout)
                timeout_source.attach(ctx)
                loop.run()
            if expired or req_path not in responses:
                raise GlobalShortcutError(f"portal {method} timed out")
            response, results = responses[req_path].unpack()
            if response != 0:
                raise GlobalShortcutError(f"portal {method} cancelled (response={response})")
            return dict(results)
        except Exception as exc:
            self._close_remote(bus, req_path or predicted, "Request")
            msg = str(exc)
            if "NotAllowed" in msg and "app id" in msg.lower():
                raise GlobalShortcutError(
                    f"GlobalShortcuts portal rejected app id '{self.app_id}' — "
                    f"ensure {self.app_id}.desktop is installed or use a "
                    f"compositor bind in Settings → Hotkeys ({msg})"
                ) from exc
            raise
        finally:
            try:
                bus.signal_unsubscribe(sub)
            except Exception:
                pass
            if timeout_source is not None:
                try:
                    timeout_source.destroy()
                except Exception:
                    pass
            ctx.pop_thread_default()

    @staticmethod
    def _close_remote(bus, path: str, kind: str) -> None:
        from gi.repository import Gio  # type: ignore
        try:
            bus.call_sync("org.freedesktop.portal.Desktop", path,
                          f"org.freedesktop.portal.{kind}", "Close", None,
                          None, Gio.DBusCallFlags.NONE, 1000, None)
        except Exception:
            pass

    def close(self) -> None:
        self._pump_stop.set()
        t = self._pump_thread
        if t is not None and t.is_alive() and threading.current_thread() is not t:
            t.join(timeout=0.5)
        self._pump_thread = None
        try:
            if self._bus is not None and self._sub is not None:
                self._bus.signal_unsubscribe(self._sub)
        except Exception:
            pass
        if self._bus is not None and self._session:
            self._close_remote(self._bus, self._session, "Session")
        self._sub = None
        self._session = None
        self._bus = None
        self._ctx = None
        self._callback = None


# ---------------------------------------------------------------------------
# X11 global hotkeys (XGrabKey via libX11 ctypes)
# ---------------------------------------------------------------------------

class X11GlobalHotkeys:
    """Grab system-wide hotkeys on X11 via ``XGrabKey``.

    Uses libX11 through ctypes (no extra Python package).  Bindings are
    server-side grabs on the root window and stay active while the game has
    focus.  Conflicts (BadAccess) are reported as GlobalShortcutError.
    """

    _MODS: ClassVar[dict[str, int]] = {
        "ctrl": 4, "control": 4, "shift": 1, "alt": 8, "mod1": 8,
        "meta": 64, "super": 64, "logo": 64, "mod4": 64,
    }
    _KEYSYM_ALIASES: ClassVar[dict[str, str]] = {
        "esc": "Escape", "escape": "Escape", "enter": "Return", "return": "Return",
        "tab": "Tab", "space": "space", "spacebar": "space",
        "backspace": "BackSpace", "backtab": "ISO_Left_Tab",
        "del": "Delete", "delete": "Delete", "ins": "Insert", "insert": "Insert",
        "home": "Home", "end": "End",
        "pgup": "Prior", "pageup": "Prior", "prior": "Prior",
        "pgdown": "Next", "pagedown": "Next", "next": "Next",
        "up": "Up", "down": "Down", "left": "Left", "right": "Right",
        "print": "Print", "printscreen": "Print", "prtsc": "Print",
        "pause": "Pause", "menu": "Menu", "capslock": "Caps_Lock",
    }
    _LOCK_MASKS = (0, 2, 16, 18)  # none, CapsLock, NumLock, both
    _GRAB_MODE_ASYNC = 1
    _KEY_PRESS = 2

    def __init__(self, xlib=None, *, pump: bool = True):
        self._xlib = xlib
        self._pump_enabled = pump
        self._display = None
        self._root = None
        self._callback = None
        self._grabs: list[tuple[int, int]] = []
        self._keymap: dict[tuple[int, int], str] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._error_handler = None
        self._prev_error_handler = None
        self._errors: list[int] = []
        self._lock = threading.Lock()

    # -- library / display -------------------------------------------------
    @staticmethod
    def _load_xlib():
        import ctypes
        lib = ctypes.CDLL("libX11.so.6")
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        lib.XDefaultRootWindow.restype = ctypes.c_ulong
        lib.XStringToKeysym.argtypes = [ctypes.c_char_p]
        lib.XStringToKeysym.restype = ctypes.c_ulong
        lib.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XKeysymToKeycode.restype = ctypes.c_uint
        lib.XGrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                                 ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        lib.XGrabKey.restype = ctypes.c_int
        lib.XUngrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                                   ctypes.c_ulong]
        lib.XSelectInput.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long]
        lib.XSelectInput.restype = ctypes.c_int
        lib.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XSync.restype = ctypes.c_int
        lib.XConnectionNumber.argtypes = [ctypes.c_void_p]
        lib.XConnectionNumber.restype = ctypes.c_int
        lib.XPending.argtypes = [ctypes.c_void_p]
        lib.XPending.restype = ctypes.c_int
        lib.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.XNextEvent.restype = ctypes.c_int
        try:
            lib.XInitThreads.argtypes = []
            lib.XInitThreads.restype = ctypes.c_int
            lib.XInitThreads()
        except Exception:
            pass
        try:
            lib.XSetErrorHandler.argtypes = [ctypes.c_void_p]
            lib.XSetErrorHandler.restype = ctypes.c_void_p
        except Exception:
            pass
        return lib

    @classmethod
    def available(cls) -> bool:
        import os
        if not (os.environ.get("DISPLAY") or "").strip():
            return False
        try:
            return cls._load_xlib() is not None
        except Exception:
            return False

    def _open(self):
        if self._xlib is None:
            self._xlib = self._load_xlib()
        display = self._xlib.XOpenDisplay(None)
        if not display:
            raise GlobalShortcutError("cannot open X11 display (check DISPLAY)")
        return display

    def _install_error_handler(self):
        import ctypes
        if not hasattr(self._xlib, "XSetErrorHandler"):
            return
        errors = self._errors

        class _XErrorEvent(ctypes.Structure):
            _fields_ = [
                ("type", ctypes.c_int),
                ("display", ctypes.c_void_p),
                ("resourceid", ctypes.c_ulong),
                ("serial", ctypes.c_ulong),
                ("error_code", ctypes.c_ubyte),
                ("request_code", ctypes.c_ubyte),
                ("minor_code", ctypes.c_ubyte),
            ]

        handler_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

        def _handler(_display, event_ptr):
            try:
                if event_ptr:
                    ev = ctypes.cast(event_ptr, ctypes.POINTER(_XErrorEvent)).contents
                    errors.append(int(ev.error_code))
            except Exception:
                errors.append(1)
            return 0

        cb = handler_type(_handler)
        self._error_handler = (handler_type, cb)
        try:
            self._prev_error_handler = self._xlib.XSetErrorHandler(cb)
        except Exception:
            self._prev_error_handler = None

    def _restore_error_handler(self):
        if self._error_handler is None or not hasattr(self._xlib, "XSetErrorHandler"):
            return
        try:
            self._xlib.XSetErrorHandler(self._prev_error_handler)
        except Exception:
            pass
        self._error_handler = None

    # -- shortcut parsing --------------------------------------------------
    def _parse_shortcut(self, sequence: str) -> tuple[int, int, str]:
        raw = (sequence or "").strip()
        if not raw:
            raise GlobalShortcutError("empty shortcut")
        parts = [p.strip() for p in raw.split("+") if p.strip()]
        if not parts:
            raise GlobalShortcutError(f"invalid shortcut {sequence!r}")
        key_part = parts[-1]
        mods = 0
        for part in parts[:-1]:
            low = part.lower()
            if low not in self._MODS:
                raise GlobalShortcutError(f"unsupported X11 modifier {part!r} in {sequence!r}")
            mods |= self._MODS[low]
        low_key = key_part.lower()
        name = self._KEYSYM_ALIASES.get(low_key, key_part)
        keysym = 0
        for candidate in (name, name.lower(), name.upper()):
            keysym = int(self._xlib.XStringToKeysym(str(candidate).encode("utf-8")) or 0)
            if keysym:
                break
        if not keysym:
            raise GlobalShortcutError(f"unsupported X11 key {key_part!r} in {sequence!r}")
        keycode = int(self._xlib.XKeysymToKeycode(self._display, keysym) or 0)
        if not keycode:
            raise GlobalShortcutError(f"X11 key {key_part!r} has no keycode on this layout")
        return keycode, mods, raw

    # -- binding -----------------------------------------------------------
    def bind_many(self, shortcuts: list[Shortcut], on_activated) -> list[str]:
        if not shortcuts:
            return []
        self.close()
        self._display = self._open()
        self._callback = on_activated
        # Keep the same list object: the ctypes error handler captures it.
        self._errors.clear()
        self._install_error_handler()
        try:
            self._root = self._xlib.XDefaultRootWindow(self._display)
            self._xlib.XSelectInput(self._display, self._root, 1)  # KeyPressMask
            self._xlib.XSync(self._display, 0)
            parsed = [(s.id, *self._parse_shortcut(s.preferred_trigger), s.preferred_trigger)
                      for s in shortcuts]
            for sid, keycode, mods, raw, _seq in parsed:
                self._errors.clear()
                combos = []
                for extra in self._LOCK_MASKS:
                    mask = mods | extra
                    self._xlib.XGrabKey(self._display, keycode, mask, self._root,
                                        1, self._GRAB_MODE_ASYNC, self._GRAB_MODE_ASYNC)
                    combos.append((keycode, mask))
                    self._keymap[(keycode, mask)] = sid
                self._grabs.extend(combos)
                self._xlib.XSync(self._display, 0)
                if self._errors:
                    code = self._errors[0]
                    self.close()
                    if code == 10:  # BadAccess
                        raise GlobalShortcutError(
                            f"X11 hotkey conflict for {raw}: already grabbed by another application")
                    raise GlobalShortcutError(
                        f"X11 failed to grab {raw} (X error {code})")
        except Exception:
            self._restore_error_handler()
            if self._display is not None and self._thread is None:
                self.close()
            raise
        if self._pump_enabled:
            self._start_pump()
        self._restore_error_handler()
        return [s.id for s in shortcuts]

    def _start_pump(self) -> None:
        self._stop.clear()

        def run():
            import select
            fd = None
            try:
                fd = int(self._xlib.XConnectionNumber(self._display))
            except Exception:
                fd = None
            while not self._stop.is_set():
                try:
                    if fd is not None and fd >= 0:
                        try:
                            ready, _, _ = select.select([fd], [], [], 0.1)
                        except (OSError, ValueError):
                            ready = []
                            time.sleep(0.05)
                    else:
                        time.sleep(0.05)
                        ready = [1]
                    if not ready:
                        continue
                    with self._lock:
                        while self._xlib.XPending(self._display):
                            self._pump_one_event()
                except Exception:
                    if self._stop.is_set():
                        break
                    time.sleep(0.05)

        self._thread = threading.Thread(target=run, name="crescent-x11-hotkeys", daemon=True)
        self._thread.start()

    def _pump_one_event(self) -> None:
        import ctypes

        class _XKeyEvent(ctypes.Structure):
            _fields_ = [
                ("type", ctypes.c_int), ("serial", ctypes.c_ulong),
                ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
                ("window", ctypes.c_ulong), ("root", ctypes.c_ulong),
                ("subwindow", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("x_root", ctypes.c_int), ("y_root", ctypes.c_int),
                ("state", ctypes.c_uint), ("keycode", ctypes.c_uint),
                ("same_screen", ctypes.c_int),
            ]

        class _XEvent(ctypes.Union):
            _fields_ = [("type", ctypes.c_int), ("xkey", _XKeyEvent),
                        ("pad", ctypes.c_long * 24)]

        ev = _XEvent()
        self._xlib.XNextEvent(self._display, ctypes.byref(ev))
        if int(ev.type) == self._KEY_PRESS:
            self._handle_key_event(int(ev.xkey.keycode), int(ev.xkey.state))

    def _handle_key_event(self, keycode: int, state: int) -> None:
        state = int(state) & ~(2 | 16)
        sid = self._keymap.get((int(keycode), state))
        if sid is not None and self._callback is not None:
            try:
                self._callback(sid)
            except Exception:
                pass

    def close(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.5)
        self._thread = None
        display = self._display
        if display is not None and self._xlib is not None:
            for keycode, mask in self._grabs:
                try:
                    self._xlib.XUngrabKey(display, keycode, mask, self._root)
                except Exception:
                    pass
            try:
                self._xlib.XSync(display, 0)
            except Exception:
                pass
            try:
                self._xlib.XCloseDisplay(display)
            except Exception:
                pass
        self._display = None
        self._root = None
        self._grabs = []
        self._keymap = {}
        self._callback = None
        self._restore_error_handler()
