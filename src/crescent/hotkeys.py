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


class GlobalShortcutsPortal:
    """Minimal GlobalShortcuts client: CreateSession -> BindShortcuts -> Activated."""

    def __init__(self, app_id: str = "crescent"):
        self.app_id = app_id
        self._session = None
        self._bus = None
        self._sub = None
        self._callback = None
        self._pump_thread: threading.Thread | None = None
        self._pump_stop = threading.Event()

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
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except Exception as e:
            raise GlobalShortcutError(f"no D-Bus session available: {e}") from e
        self._bus = bus
        self._callback = on_activated
        token = "crescent" + uuid.uuid4().hex[:8]

        session = self._request(bus, "CreateSession",
                                GLib.Variant("(a{sv})", ({
                                    "handle_token": GLib.Variant("s", token + "h"),
                                    "session_handle_token": GLib.Variant("s", token + "s"),
                                },)))
        session_path = session.get("session_handle")
        if not session_path:
            raise GlobalShortcutError("GlobalShortcuts CreateSession failed")
        self._session = session_path

        entries = [
            (s.id, {
                "description": GLib.Variant("s", s.description),
                "preferred_trigger": GLib.Variant("s", s.preferred_trigger),
            })
            for s in shortcuts
        ]
        self._request(bus, "BindShortcuts",
                      GLib.Variant("(oa(sa{sv})sa{sv})", (
                          session_path,
                          entries,
                          "",
                          {"handle_token": GLib.Variant("s", token + "b")},
                      )))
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
                ctx = GLib.MainContext.default()
                while not self._pump_stop.is_set():
                    while ctx.pending():
                        ctx.iteration(False)
                    time.sleep(0.02)
            except Exception:
                pass

        self._pump_thread = threading.Thread(target=run, name="crescent-glib", daemon=True)
        self._pump_thread.start()

    def _subscribe_activated(self, bus) -> None:
        from gi.repository import Gio  # type: ignore

        def on_activated(conn, sender, path, iface, sig, params, user=None):
            try:
                _session, shortcut_id, _ts, _opts = params.unpack()
                if self._callback is not None:
                    self._callback(str(shortcut_id))
            except Exception:
                pass

        self._sub = bus.signal_subscribe(
            "org.freedesktop.portal.Desktop",
            "org.freedesktop.portal.GlobalShortcuts", "Activated",
            self._session, None, Gio.DBusSignalFlags.NO_MATCH_RULE, on_activated)

    def _request(self, bus, method: str, params, timeout_s: int = 120) -> dict:
        from gi.repository import Gio, GLib  # type: ignore
        loop = GLib.MainLoop()
        result: dict = {}
        error: list = []

        def on_response(conn, sender, path, iface, sig, p, user=None):
            try:
                response, results = p.unpack()
                if response != 0:
                    error.append(f"portal {method} cancelled (response={response})")
                else:
                    result.update(dict(results))
            except Exception as e:  # pragma: no cover
                error.append(str(e))
            loop.quit()

        sub = bus.signal_subscribe("org.freedesktop.portal.Desktop",
                                   "org.freedesktop.portal.Request", "Response",
                                   None, None, Gio.DBusSignalFlags.NO_MATCH_RULE,
                                   on_response)
        try:
            reply = bus.call_sync("org.freedesktop.portal.Desktop",
                                  "/org/freedesktop/portal/desktop",
                                  "org.freedesktop.portal.GlobalShortcuts", method,
                                  params, None, Gio.DBusCallFlags.NONE, -1, None)
            req = reply.unpack()[0]
            bus.signal_unsubscribe(sub)
            sub2 = bus.signal_subscribe("org.freedesktop.portal.Desktop",
                                        "org.freedesktop.portal.Request", "Response",
                                        req, None, Gio.DBusSignalFlags.NO_MATCH_RULE,
                                        on_response)
            try:
                GLib.timeout_add_seconds(int(timeout_s), loop.quit)
                loop.run()
            finally:
                try:
                    bus.signal_unsubscribe(sub2)
                except Exception:
                    pass
        finally:
            try:
                bus.signal_unsubscribe(sub)
            except Exception:
                pass
        if error:
            raise GlobalShortcutError(error[0])
        return result

    def close(self) -> None:
        self._pump_stop.set()
        try:
            if self._bus is not None and self._sub is not None:
                self._bus.signal_unsubscribe(self._sub)
        except Exception:
            pass
        self._sub = None
