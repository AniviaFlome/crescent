"""One-shot Screenshot portal (no PipeWire). Best stills path on Wayland.

Falls back gracefully: returns None when gi/portal unavailable so callers
can try grim/mss next.
"""
from __future__ import annotations


class ScreenshotError(RuntimeError):
    pass


def screenshot_available() -> bool:
    try:
        import gi  # noqa: F401 — the import IS the probe
    except Exception:
        return False
    return True


def grab_screenshot() -> bytes | None:
    """Full-screen PNG bytes via org.freedesktop.portal.Screenshot, or None."""
    sub = None
    timer = None
    bus = None
    glib = None
    try:
        import gi
        gi.require_version("Gio", "2.0")
        import uuid

        from gi.repository import Gio, GLib  # type: ignore

        glib = GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        loop = GLib.MainLoop()
        out: dict = {}
        err: list = []
        req = None
        pending: dict = {}
        received = False
        token = "crescent_shot_" + uuid.uuid4().hex[:8]

        def on_response(conn, sender, path, iface, sig, params, user=None):
            nonlocal received
            if req is None:
                # A response can arrive before call_sync returns the request path.
                pending[path] = params
                return
            if path != req or received:
                return
            received = True
            try:
                response, results = params.unpack()
                if response != 0:
                    err.append("screenshot cancelled")
                else:
                    out.update(dict(results))
            except Exception as e:
                err.append(str(e))
            loop.quit()

        def on_timeout():
            nonlocal timer
            timer = None
            loop.quit()
            return False

        sub = bus.signal_subscribe("org.freedesktop.portal.Desktop",
                                   "org.freedesktop.portal.Request", "Response",
                                   None, None, Gio.DBusSignalFlags.NONE,
                                   on_response)
        from ..portal_registry import register_portal_app
        register_portal_app(bus)
        reply = bus.call_sync(
            "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Screenshot", "Screenshot",
            GLib.Variant("(sa{sv})", ("", {"handle_token": GLib.Variant("s", token),
                                           "modal": GLib.Variant("b", False),
                                           "interactive": GLib.Variant("b", False)})),
            None, Gio.DBusCallFlags.NONE, -1, None)
        req = reply.unpack()[0]
        if req in pending:
            on_response(None, None, req, None, None, pending[req])
        pending.clear()
        if not received:
            timer = GLib.timeout_add_seconds(60, on_timeout)
            loop.run()
        if not received and req:
            try:
                bus.call_sync(
                    "org.freedesktop.portal.Desktop", req,
                    "org.freedesktop.portal.Request", "Close", None,
                    None, Gio.DBusCallFlags.NONE, 1000, None)
            except Exception:
                pass
        if err or "uri" not in out:
            return None
        f = Gio.File.new_for_uri(str(out["uri"]))
        ok, data, _ = f.load_contents(None)
        return bytes(data) if ok else None
    except Exception:
        return None
    finally:
        if timer is not None and glib is not None:
            try:
                glib.source_remove(timer)
            except Exception:
                pass
        if sub is not None and bus is not None:
            try:
                bus.signal_unsubscribe(sub)
            except Exception:
                pass
