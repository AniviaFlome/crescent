"""One-shot Screenshot portal (no PipeWire). Best stills path on Wayland.

Falls back gracefully: returns None when gi/portal unavailable so callers
can try grim/mss next.
"""
from __future__ import annotations


class ScreenshotError(RuntimeError):
    pass


def screenshot_available() -> bool:
    try:
        import gi  # noqa: F401
    except Exception:
        return False
    return True


def grab_screenshot() -> bytes | None:
    """Full-screen PNG bytes via org.freedesktop.portal.Screenshot, or None."""
    try:
        import gi
        gi.require_version("Gio", "2.0")
    except Exception:
        return None
    from gi.repository import Gio, GLib  # type: ignore
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()
    out: dict = {}
    err: list = []
    token = "crescent_shot1"

    def on_response(conn, sender, path, iface, sig, params, user=None):
        try:
            response, results = params.unpack()
            if response != 0:
                err.append("screenshot cancelled")
            else:
                out.update(dict(results))
        except Exception as e:  # pragma: no cover
            err.append(str(e))
        loop.quit()

    sub = bus.signal_subscribe("org.freedesktop.portal.Desktop",
                               "org.freedesktop.portal.Request", "Response",
                               None, None, Gio.DBusSignalFlags.NO_MATCH_RULE,
                               on_response)
    try:
        reply = bus.call_sync(
            "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Screenshot", "Screenshot",
            GLib.Variant("(sa{sv})", ("", {"handle_token": GLib.Variant("s", token),
                                           "modal": GLib.Variant("b", False),
                                           "interactive": GLib.Variant("b", False)})),
            None, Gio.DBusCallFlags.NONE, -1, None)
        req = reply.unpack()[0]
        bus.signal_unsubscribe(sub)
        bus.signal_subscribe("org.freedesktop.portal.Desktop",
                             "org.freedesktop.portal.Request", "Response",
                             req, None, Gio.DBusSignalFlags.NO_MATCH_RULE,
                             on_response)
        GLib.timeout_add_seconds(60, loop.quit)
        loop.run()
    finally:
        try:
            bus.signal_unsubscribe(sub)
        except Exception:
            pass
    if err or "uri" not in out:
        return None
    uri = str(out["uri"])
    try:
        from gi.repository import Gio as _Gio  # type: ignore
        f = _Gio.File.new_for_uri(uri)
        ok, data, _ = f.load_contents(None)
        return bytes(data) if ok else None
    except Exception:
        return None
