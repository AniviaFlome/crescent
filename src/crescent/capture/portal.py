"""xdg-desktop-portal ScreenCast via Gio/GStreamer.

Compositor-agnostic (niri/Hyprland/Sway/KDE/GNOME). The user picks a
window/monitor in the portal dialog. We keep the PipeWire session open
and pull BGRx frames from appsink.

All gi imports are lazy so unit tests and non-Wayland shells still import.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass


class PortalError(RuntimeError):
    pass


def portal_available() -> bool:
    """True when the ScreenCast stack (PyGObject + GStreamer) imports."""
    try:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst  # noqa: F401
    except Exception:
        return False
    return True


def _typelib_path_entries() -> list[str]:
    import os
    return [p for p in os.environ.get("GI_TYPELIB_PATH", "").split(":") if p]


def find_typelib(name: str = "Gst-1.0.typelib") -> list[str]:
    """Absolute paths where a typelib resolves (empty when unresolvable)."""
    import os
    found = []
    for d in _typelib_path_entries() + [
        "/usr/lib64/girepository-1.0", "/usr/lib/girepository-1.0",
    ]:
        try:
            candidate = os.path.join(d, name)
            if os.path.isfile(candidate):
                found.append(candidate)
        except Exception:
            pass
    return found


def diagnose() -> dict:
    """Structured portal-stack status for Diagnostics / --help-engines.

    Each stage is checked in order; ``error`` names the first failure so a
    broken setup is self-explaining instead of a bare False.
    """
    info: dict = {
        "gi": False,
        "gst_namespace": False,
        "gst_init": False,
        "pipewiresrc": False,
        "typelibs": find_typelib(),
        "error": "",
    }
    try:
        import gi
        info["gi"] = True
    except Exception as e:
        info["error"] = f"gi import failed: {e}"
        return info
    try:
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        info["gst_namespace"] = True
    except Exception as e:
        info["error"] = f"Gst namespace unavailable: {e}"
        return info
    try:
        Gst.init(None)
        info["gst_init"] = True
    except Exception as e:
        info["error"] = f"Gst.init failed: {e}"
        return info
    try:
        factory = Gst.Registry.get().find_feature("pipewiresrc", Gst.ElementFactory)
        info["pipewiresrc"] = factory is not None
        if not info["pipewiresrc"]:
            info["error"] = "Gst works but pipewiresrc element is missing (check GST_PLUGIN_SYSTEM_PATH)"
    except Exception as e:
        info["error"] = f"plugin scan failed: {e}"
    return info


@dataclass
class PortalStream:
    fd: int
    node_id: int
    width: int
    height: int


def _pipeline_description(fd: int, node_id: int) -> str:
    """Gst-launch pipeline for a portal PipeWire stream.

    Deliberately no ``videorate``: pipewiresrc can emit buffers without a
    valid PTS (stream start, renegotiation after a window resize), and
    videorate answers that with ``g_assert (GST_BUFFER_PTS_IS_VALID)`` —
    a SIGABRT that kills the whole app. The appsink already keeps only the
    latest buffer (``max-buffers=1 drop=true``) and frames are pulled on
    demand, so rate-capping buys nothing here.
    """
    return (f"pipewiresrc fd={fd} path={node_id} ! videoconvert ! "
            "video/x-raw,format=BGRx ! "
            "appsink name=sink max-buffers=1 drop=true emit-signals=false sync=false")


class PortalCapture:
    """Blocking portal session. Call select() once (shows picker), then frame()."""

    def __init__(self) -> None:
        self._pipe = None
        self._sink = None
        self.stream: PortalStream | None = None

    def select(self, want_window: bool = True, timeout_s: int = 120) -> PortalStream:
        try:
            import gi
            gi.require_version("Gst", "1.0")
            gi.require_version("Gio", "2.0")
        except Exception as e:
            raise PortalError(f"portal backend needs PyGObject+GStreamer: {e}") from e
        from gi.repository import Gio, GLib, Gst  # type: ignore

        Gst.init(None)
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        base = "crescent" + uuid.uuid4().hex[:8]
        session = self._request(bus, "CreateSession",
                                GLib.Variant("(a{sv})", ({"handle_token": GLib.Variant("s", base + "h"),
                                                          "session_handle_token": GLib.Variant("s", base + "s")},)),
                                timeout_s=timeout_s)
        session_path = session.get("session_handle")
        if not session_path:
            raise PortalError("portal CreateSession returned no session_handle")
        want = 2 if want_window else 1
        self._request(bus, "SelectSources",
                      GLib.Variant("(oa{sv})", (session_path,
                                               {"handle_token": GLib.Variant("s", base + "2"),
                                                "types": GLib.Variant("u", want),
                                                "multiple": GLib.Variant("b", False),
                                                "cursor_mode": GLib.Variant("u", 2)})),
                      timeout_s=timeout_s)
        res = self._request(bus, "Start",
                            GLib.Variant("(osa{sv})", (session_path, "",
                                                       {"handle_token": GLib.Variant("s", base + "3")})),
                            timeout_s=timeout_s)
        streams = res.get("streams", [])
        if not streams:
            raise PortalError("portal picker cancelled or returned no streams")
        node_id, props = streams[0]
        fd = self._open_pipewire_remote(bus, session_path)
        size = props.get("size", (1280, 720))
        width, height = int(size[0]), int(size[1])
        self.stream = PortalStream(fd=fd, node_id=int(node_id), width=width, height=height)
        self._start_pipeline(fd, int(node_id))
        return self.stream

    def _request(self, bus, method: str, params, timeout_s: int = 60) -> dict:
        from gi.repository import Gio, GLib  # type: ignore
        loop = GLib.MainLoop()
        result: dict = {}
        error: list = []
        holder: dict = {}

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
            return None

        Sub = bus.signal_subscribe("org.freedesktop.portal.Desktop",
                                   "org.freedesktop.portal.Request", "Response",
                                   None, None, Gio.DBusSignalFlags.NO_MATCH_RULE,
                                   on_response)
        try:
            reply = bus.call_sync("org.freedesktop.portal.Desktop",
                                  "/org/freedesktop/portal/desktop",
                                  "org.freedesktop.portal.ScreenCast", method,
                                  params, None, Gio.DBusCallFlags.NONE, -1, None)
            req_path = reply.unpack()[0]
            holder["req"] = req_path
            bus.signal_unsubscribe(Sub)
            sub2 = bus.signal_subscribe("org.freedesktop.portal.Desktop",
                                        "org.freedesktop.portal.Request", "Response",
                                        req_path, None, Gio.DBusSignalFlags.NO_MATCH_RULE,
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
                bus.signal_unsubscribe(Sub)
            except Exception:
                pass
        if error:
            raise PortalError(error[0])
        return result

    def _open_pipewire_remote(self, bus, session_path: str) -> int:
        from gi.repository import Gio, GLib  # type: ignore
        res, fd_list = bus.call_with_unix_fd_list_sync(
            "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.ScreenCast", "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (session_path, {})),
            GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, -1, None, None)
        idx = res.unpack()[0]
        return fd_list.get(idx)

    def _start_pipeline(self, fd: int, node_id: int) -> None:
        from gi.repository import Gst  # type: ignore
        self._pipe = Gst.parse_launch(_pipeline_description(fd, node_id))
        self._pipe.set_state(Gst.State.PLAYING)
        self._sink = self._pipe.get_by_name("sink")

    def pause(self) -> None:
        """Pause the stream (no frames flow). Safe to call anytime."""
        try:
            if self._pipe is not None:
                from gi.repository import Gst  # type: ignore
                self._pipe.set_state(Gst.State.PAUSED)
        except Exception:
            pass

    def resume(self) -> None:
        """Resume a paused stream. Safe to call anytime."""
        try:
            if self._pipe is not None:
                from gi.repository import Gst  # type: ignore
                self._pipe.set_state(Gst.State.PLAYING)
        except Exception:
            pass

    def frame(self):
        """Return (bytes_bgrx, w, h) or None on timeout. Lazy Gst import."""
        if self._sink is None:
            raise PortalError("call select() first")
        from gi.repository import Gst  # type: ignore
        sample = self._sink.emit("pull-sample")
        if sample is None:
            return None
        buf = sample.get_buffer()
        caps = sample.get_caps().get_structure(0)
        w = caps.get_value("width")
        h = caps.get_value("height")
        ok, mi = buf.map(Gst.MapFlags.READ)
        try:
            return (bytes(mi.data), int(w), int(h))
        finally:
            buf.unmap(mi)

    def close(self) -> None:
        try:
            if self._pipe is not None:
                from gi.repository import Gst  # type: ignore
                self._pipe.set_state(Gst.State.NULL)
        except Exception:
            pass
