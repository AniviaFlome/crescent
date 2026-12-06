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
