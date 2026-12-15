"""xdg-desktop-portal ScreenCast via Gio/GStreamer.

Compositor-agnostic (niri/Hyprland/Sway/KDE/GNOME). The user picks a
window/monitor in the portal dialog. We keep the PipeWire session open
and pull BGRx frames from appsink.

All gi imports are lazy so unit tests and non-Wayland shells still import.
"""
from __future__ import annotations

import os
import time
import uuid
from dataclasses import dataclass


class PortalError(RuntimeError):
    pass


class _FatalStreamError(PortalError):
    """Bus-level ERROR/EOS or sink EOS: the stream is dead for good.

    Buffer-level glitches (map failure, renegotiation hiccup) raise plain
    PortalErrors instead: one bad buffer must not permanently silence a
    pinned session, which surfaced as "Start translated exactly once".
    """


def portal_available() -> bool:
    """True when the ScreenCast stack (PyGObject + GStreamer) imports."""
    try:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst  # noqa: F401 — the import IS the probe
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
    source_type: str = "window"
    position: tuple[int, int] | None = None
    title: str = ""
    name: str = ""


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


def _normalize_restore_token(value) -> str:
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except Exception:
            return ""
    if not isinstance(value, str):
        return ""
    token = value.strip()
    return token if token else ""


def _source_identity(stream: PortalStream) -> str:
    parts = [str(stream.source_type or "")]
    if stream.position is not None:
        try:
            parts.append("position={},{}".format(*stream.position))
        except Exception:
            pass
    if stream.name:
        parts.append(f"name={stream.name}")
    if stream.title:
        parts.append(f"title={stream.title}")
    return "|".join(parts)


class PortalCapture:
    """Picker-backed pinned session with nonblocking frame reads.

    Delivery while minimized/occluded depends on the compositor.
    """

    def __init__(self, restore_store=None) -> None:
        self._pipe = None
        self._sink = None
        self.stream: PortalStream | None = None
        self._bus = None
        self._session_path = None
        self._latest = None
        self._stream_error = None
        self._restore_store = restore_store
        self._restore_profile = "default"

    def set_restore_profile(self, profile: str, store=None) -> None:
        """Scope restore-token persistence to one profile."""
        self._restore_profile = str(profile or "default").strip() or "default"
        if store is not None:
            self._restore_store = store

    def _get_restore_store(self):
        if self._restore_store is None:
            from ..config import PortalRestoreTokenStore
            self._restore_store = PortalRestoreTokenStore()
        return self._restore_store

    def clear_restore_token(self, profile: str | None = None,
                            source: str | None = None) -> None:
        try:
            self._get_restore_store().clear(
                self._restore_profile if profile is None else profile, source)
        except Exception:
            pass

    def select(self, want_window: bool = True, timeout_s: int = 120, *,
               profile: str | None = None, restore_store=None,
               persist: bool = True) -> PortalStream:
        self.close()
        try:
            import gi
            gi.require_version("Gst", "1.0")
            gi.require_version("GstVideo", "1.0")
            gi.require_version("Gio", "2.0")
        except Exception as e:
            raise PortalError(f"portal backend needs PyGObject+GStreamer: {e}") from e
        from gi.repository import Gio, Gst  # type: ignore

        if restore_store is not None:
            self._restore_store = restore_store
        if profile is not None:
            self._restore_profile = str(profile or "default").strip() or "default"
        store = self._get_restore_store()
        source_kind = "window" if want_window else "monitor"
        saved_token = None
        if persist:
            try:
                saved_token = _normalize_restore_token(store.get(
                    self._restore_profile, source_kind))
            except Exception:
                saved_token = None
        try:
            Gst.init(None)
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            from ..portal_registry import register_portal_app
            register_portal_app(bus)
            attempts = ([(saved_token, True), (None, False)]
                        if saved_token else [(None, False)])
            last_error: Exception | None = None
            for token, is_restore in attempts:
                try:
                    stream, returned = self._select_once(
                        bus, want_window, timeout_s,
                        restore_token=token, persist=persist)
                    if persist:
                        self._save_restore_token(
                            store, source_kind, returned, stream,
                            restored=is_restore)
                    return stream
                except Exception as e:
                    # A failed restore attempt leaves no half-open session;
                    # clean up and retry once with a fresh picker flow.
                    self.close()
                    if is_restore:
                        try:
                            store.clear(self._restore_profile, source_kind)
                        except Exception:
                            pass
                        last_error = e
                        continue
                    raise
            raise last_error or PortalError("portal selection failed")
        except Exception as e:
            self.close()
            if isinstance(e, PortalError):
                raise
            raise PortalError(f"portal selection failed: {e}") from e

    def _select_once(self, bus, want_window: bool, timeout_s: int, *,
                     restore_token: str | None,
                     persist: bool) -> tuple[PortalStream, str]:
        from gi.repository import GLib  # type: ignore
        base = "crescent" + uuid.uuid4().hex[:8]
        # The token gives us a cleanup path even if CreateSession times out.
        sender = bus.get_unique_name().lstrip(":").replace(".", "_")
        self._bus = bus
        self._session_path = f"/org/freedesktop/portal/desktop/session/{sender}/{base}s"
        session = self._request(bus, "CreateSession",
                                GLib.Variant("(a{sv})", ({
                                    "handle_token": GLib.Variant("s", base + "h"),
                                    "session_handle_token": GLib.Variant("s", base + "s")},)),
                                timeout_s=timeout_s)
        session_path = session.get("session_handle")
        if not session_path:
            raise PortalError("portal CreateSession returned no session_handle")
        self._session_path = session_path
        options = {
            "handle_token": GLib.Variant("s", base + "2"),
            "types": GLib.Variant("u", 2 if want_window else 1),
            "multiple": GLib.Variant("b", False),
            # 1 = Hidden: never bake the mouse cursor into OCR/MSSIM frames.
            "cursor_mode": GLib.Variant("u", 1),
        }
        if persist:
            # 2 = persistent: portal may return a restore_token on Start.
            options["persist_mode"] = GLib.Variant("u", 2)
            if restore_token:
                options["restore_token"] = GLib.Variant("s", restore_token)
        self._request(bus, "SelectSources",
                      GLib.Variant("(oa{sv})", (session_path, options)),
                      timeout_s=timeout_s)
        res = self._request(bus, "Start",
                            GLib.Variant("(osa{sv})", (session_path, "", {
                                "handle_token": GLib.Variant("s", base + "3")})),
                            timeout_s=timeout_s)
        streams = res.get("streams", [])
        if not streams:
            raise PortalError("portal picker cancelled or returned no streams")
        node_id, props = streams[0]
        source = {1: "monitor", 2: "window"}.get(
            props.get("source_type"), "window" if want_window else "monitor")
        size = props.get("size", (0, 0))
        position = props.get("position") if source == "monitor" else None
        stream = PortalStream(
            fd=-1, node_id=int(node_id), width=int(size[0]), height=int(size[1]),
            source_type=source,
            position=tuple(map(int, position)) if position is not None else None,
            title=str(props.get("title", "")), name=str(props.get("name", "")))
        self.stream = stream
        self.stream.fd = self._open_pipewire_remote(bus, session_path)
        self._start_pipeline(self.stream.fd, self.stream.node_id)
        return stream, _normalize_restore_token(res.get("restore_token"))

    def _save_restore_token(self, store, source_kind: str, returned: str,
                            stream: PortalStream, *, restored: bool) -> None:
        source = stream.source_type or source_kind
        identity = _source_identity(stream)
        try:
            if source != source_kind:
                store.clear(self._restore_profile, source_kind)
            if returned:
                store.set(
                    self._restore_profile, source, returned,
                    source_type=source, identity=identity,
                    title=stream.title, name=stream.name,
                    position=list(stream.position) if stream.position is not None else None)
                return
            if source != source_kind:
                return
            if restored:
                entry = store.entry(self._restore_profile, source_kind) or {}
                old_identity = str(entry.get("identity", "") or "")
                if old_identity and old_identity != identity:
                    # The picker returned a different source despite the
                    # stored token: do not keep a token for the old source.
                    store.clear(self._restore_profile, source_kind)
        except Exception:
            pass

    def _request(self, bus, method: str, params, timeout_s: int = 60) -> dict:
        from gi.repository import Gio, GLib  # type: ignore
        loop = GLib.MainLoop()
        responses = {}
        req_path = None
        timer = None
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
            nonlocal expired, timer
            timer = None
            expired = True
            loop.quit()
            return False

        sub = bus.signal_subscribe("org.freedesktop.portal.Desktop",
                                   "org.freedesktop.portal.Request", "Response",
                                   None, None, Gio.DBusSignalFlags.NONE, on_response)
        try:
            reply = bus.call_sync("org.freedesktop.portal.Desktop",
                                  "/org/freedesktop/portal/desktop",
                                  "org.freedesktop.portal.ScreenCast", method,
                                  params, None, Gio.DBusCallFlags.NONE,
                                  max(1, int(timeout_s * 1000)), None)
            req_path = reply.unpack()[0]
            if req_path not in responses:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise PortalError(f"portal {method} timed out")
                timer = GLib.timeout_add(max(1, int(remaining * 1000)), on_timeout)
                loop.run()
            if expired or req_path not in responses:
                raise PortalError(f"portal {method} timed out")
            response, results = responses[req_path].unpack()
            if response != 0:
                raise PortalError(f"portal {method} cancelled (response={response})")
            return dict(results)
        except Exception:
            self._close_remote(bus, req_path or predicted, "Request")
            raise
        finally:
            bus.signal_unsubscribe(sub)
            if timer is not None:
                GLib.source_remove(timer)

    @staticmethod
    def _close_remote(bus, path, kind):
        from gi.repository import Gio  # type: ignore
        try:
            bus.call_sync("org.freedesktop.portal.Desktop", path,
                          f"org.freedesktop.portal.{kind}", "Close", None,
                          None, Gio.DBusCallFlags.NONE, 1000, None)
        except Exception:
            pass

    def _open_pipewire_remote(self, bus, session_path: str) -> int:
        from gi.repository import Gio, GLib  # type: ignore
        res, fd_list = bus.call_with_unix_fd_list_sync(
            "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.ScreenCast", "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (session_path, {})),
            GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, 10000, None, None)
        idx = res.unpack()[0]
        return fd_list.get(idx)

    def _start_pipeline(self, fd: int, node_id: int) -> None:
        from gi.repository import Gst  # type: ignore
        self._pipe = Gst.parse_launch(_pipeline_description(fd, node_id))
        self._sink = self._pipe.get_by_name("sink")
        if self._sink is None or self._pipe.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise PortalError("portal pipeline failed to start")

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
        """Return tightly packed BGRx, reusing the latest frame while idle.

        Never wait for a sample on the GUI thread. The mapped GStreamer
        buffer is copied out before unmapping (``bytes``), so the cached
        frame stays valid when the compositor reuses its backing storage.
        Fatal stream end (bus ERROR/EOS, sink EOS) invalidates the cache
        permanently; a new selection is required to recover. Buffer-level
        glitches (map failure, short data after a renegotiation) raise
        without poisoning: the caller skips that tick and the next good
        frame recovers, instead of the session dying after one bad buffer.
        """
        if self._sink is None:
            raise PortalError("call select() first")
        from gi.repository import Gst, GstVideo  # type: ignore
        if self._stream_error:
            raise PortalError(self._stream_error)
        try:
            message = self._pipe.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if message is not None:
                if message.type == Gst.MessageType.ERROR:
                    error, _ = message.parse_error()
                    raise _FatalStreamError(f"portal stream failed: {error}")
                raise _FatalStreamError("portal stream ended")
            sample = self._sink.emit("try-pull-sample", 0)
            if self._sink.get_property("eos"):
                raise _FatalStreamError("portal stream ended")
            if sample is None:
                return self._latest
            buf = sample.get_buffer()
            info = GstVideo.VideoInfo.new_from_caps(sample.get_caps())
            if info is None:
                raise PortalError("portal frame has invalid video caps")
            w, h = int(info.width), int(info.height)
            meta = GstVideo.buffer_get_video_meta(buf)
            stride = int(meta.stride[0] if meta else info.stride[0])
            offset = int(meta.offset[0] if meta else info.offset[0])
            ok, mi = buf.map(Gst.MapFlags.READ)
            if not ok:
                raise PortalError("portal frame buffer could not be mapped")
            try:
                row_bytes = w * 4
                last = offset + (h - 1) * stride
                if (w <= 0 or h <= 0 or abs(stride) < row_bytes
                        or min(offset, last) < 0
                        or max(offset, last) + row_bytes > len(mi.data)):
                    raise PortalError("portal frame has invalid row layout")
                if offset == 0 and stride == row_bytes and len(mi.data) >= h * row_bytes:
                    # Tightly packed buffer: one C-level copy instead of a
                    # per-row Python join (~10x faster at 1440p, and the fast
                    # image-update poll pulls a frame every few hundred ms).
                    raw = bytes(mi.data[:h * row_bytes])
                else:
                    raw = b"".join(bytes(mi.data[offset + y * stride:offset + y * stride + row_bytes])
                                   for y in range(h))
            finally:
                buf.unmap(mi)
            self._latest = (raw, w, h)
            if self.stream is not None:
                self.stream.width, self.stream.height = w, h
            return self._latest
        except _FatalStreamError as e:
            self._latest = None
            self._stream_error = str(e)
            raise PortalError(str(e)) from e
        except Exception as e:
            # Transient: keep the cached frame and the session alive so the
            # next delivered buffer recovers without a re-pin.
            raise PortalError(f"portal frame unavailable: {e}") from e

    def frame_raw(self):
        """Return the latest frame as a structured raw ``RawFrame`` (no PNG)."""
        frame = self.frame()
        if frame is None:
            return None
        from .region import RawFrame
        raw, width, height = frame
        return RawFrame(raw, width, height, "BGRx")

    def close(self) -> None:
        try:
            if self._pipe is not None:
                from gi.repository import Gst  # type: ignore
                self._pipe.set_state(Gst.State.NULL)
        except Exception:
            pass
        finally:
            self._pipe = self._sink = None
            self._latest = self._stream_error = None
        if self.stream is not None and self.stream.fd >= 0:
            try:
                os.close(self.stream.fd)
            except OSError:
                pass
        self.stream = None
        if self._bus is not None and self._session_path:
            self._close_remote(self._bus, self._session_path, "Session")
        self._bus = self._session_path = None
