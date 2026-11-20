"""Pinned portal capture tests: no GI, permission prompts, or real capture."""
import io
import os
import sys
from types import ModuleType
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from crescent.capture.portal import PortalCapture, PortalError, PortalStream
from crescent.config import Profile, Region
from crescent.pipeline import CaptureService


class Variant:
    def __init__(self, signature, value):
        self.value = value

    def unpack(self):
        def unpack(value):
            if isinstance(value, Variant):
                return unpack(value.value)
            if isinstance(value, dict):
                return {k: unpack(v) for k, v in value.items()}
            if isinstance(value, tuple):
                return tuple(unpack(v) for v in value)
            return value
        return unpack(self.value)


@pytest.fixture
def gi(monkeypatch):
    timers = {}
    pending = []

    class Loop:
        runs = 0

        def run(self):
            Loop.runs += 1
            if pending:
                pending.pop(0)()
            elif timers:
                _, callback = timers.popitem()
                callback()

        def quit(self):
            pass

    def timeout_add(ms, callback):
        timers[1] = callback
        return 1

    gst = NS(init=lambda _: None, State=NS(NULL=0, PLAYING=1, PAUSED=2),
             StateChangeReturn=NS(FAILURE=-1), MessageType=NS(ERROR=1, EOS=2),
             MapFlags=NS(READ=1))
    video = NS(VideoInfo=NS(new_from_caps=lambda caps: caps),
               buffer_get_video_meta=lambda buf: buf.meta)
    gio = NS(DBusSignalFlags=NS(NONE=0), DBusCallFlags=NS(NONE=0),
             BusType=NS(SESSION=0))
    glib = NS(Variant=Variant, MainLoop=Loop, timeout_add=timeout_add,
              source_remove=lambda ident: timers.pop(ident),
              VariantType=NS(new=lambda s: s))
    module = ModuleType("gi")
    module.require_version = lambda *args: None
    repository = ModuleType("gi.repository")
    repository.Gst, repository.GstVideo = gst, video
    repository.Gio, repository.GLib = gio, glib
    monkeypatch.setitem(sys.modules, "gi", module)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    return NS(Gst=gst, GstVideo=video, Gio=gio, GLib=glib, timers=timers,
              pending=pending, Loop=Loop)


def frame_capture(gi, data=b"abcdPAD!efgh", stride=8, offset=0, mapped=True, meta=None):
    buf = NS(meta=meta)
    buf.map = lambda flags: (mapped, NS(data=data))
    buf.unmaps = []
    buf.unmap = lambda mi: buf.unmaps.append(mi)
    caps = NS(width=1, height=2, stride=[stride], offset=[offset])
    sample = NS(get_buffer=lambda: buf, get_caps=lambda: caps)
    samples = [sample]
    calls = []

    def emit(*args):
        calls.append(args)
        return samples.pop(0) if samples else None

    messages = []
    cap = PortalCapture()
    cap._sink = NS(emit=emit, get_property=lambda name: False)
    cap._pipe = NS(get_bus=lambda: NS(pop_filtered=lambda mask: messages.pop(0) if messages else None))
    cap.stream = PortalStream(-1, 1, 0, 0)
    return cap, buf, calls, messages


def test_nonblocking_stride_copy_and_idle_reuse(gi):
    cap, buf, calls, _ = frame_capture(gi)
    assert cap.frame() == (b"abcdefgh", 1, 2)
    assert len(buf.unmaps) == 1
    assert cap.frame() == (b"abcdefgh", 1, 2)
    assert calls == [("try-pull-sample", 0)] * 2
    assert (cap.stream.width, cap.stream.height) == (1, 2)


def test_no_initial_sample_returns_none(gi):
    cap, _, _, _ = frame_capture(gi)
    cap._sink.emit = lambda *args: None
    assert cap.frame() is None


def test_video_meta_offset_and_negative_stride(gi):
    cap, _, _, _ = frame_capture(gi, data=b"xxxxefghPAD!abcd", meta=NS(stride=[-8], offset=[12]))
    assert cap.frame() == (b"abcdefgh", 1, 2)


@pytest.mark.parametrize("mapped,data", [(False, b"abcdefgh"), (True, b"short")])
def test_bad_buffer_is_transient_not_fatal(gi, mapped, data):
    """One glitchy buffer must not kill the session after a single OCR.

    Poisoning here surfaced as "Start translated exactly once": every
    later tick skipped forever because the pinned window failed closed.
    """
    cap, buf, _, _ = frame_capture(gi, mapped=mapped, data=data)
    cap._latest = (b"old", 1, 1)
    with pytest.raises(PortalError):
        cap.frame()
    assert cap._latest == (b"old", 1, 1), "cached frame survives a glitch"
    assert len(buf.unmaps) == int(mapped)
    # No poisoning: the next pull falls back to the cached frame instead
    # of raising forever.
    assert cap.frame() == (b"old", 1, 1)
    assert cap._stream_error is None


@pytest.mark.parametrize("message_type", [1, 2])
def test_stream_error_or_eos_never_reuses_old_frame(gi, message_type):
    cap, _, calls, messages = frame_capture(gi)
    cap.frame()
    messages.append(NS(type=message_type, parse_error=lambda: ("broken", None)))
    with pytest.raises(PortalError):
        cap.frame()
    with pytest.raises(PortalError):
        cap.frame()
    assert cap._latest is None
    assert len(calls) == 1


def test_sink_eos_invalidates_cached_frame(gi):
    cap, _, _, _ = frame_capture(gi)
    cap.frame()
    cap._sink.get_property = lambda name: True
    with pytest.raises(PortalError):
        cap.frame()
    assert cap._latest is None


class RequestBus:
    def __init__(self, gi, mode="early", response=0):
        self.gi, self.mode, self.response = gi, mode, response
        self.subscriptions = {}
        self.calls = []

    def get_unique_name(self):
        return ":1.42"

    def signal_subscribe(self, *args):
        assert args[5] == self.gi.Gio.DBusSignalFlags.NONE
        self.subscriptions[1] = args[-1]
        return 1

    def signal_unsubscribe(self, ident):
        del self.subscriptions[ident]

    def call_sync(self, *args):
        self.calls.append(args)
        if args[3] == "Close":
            return None
        if self.mode == "call-error":
            raise RuntimeError("D-Bus failed")
        path = "/request/actual"

        def deliver():
            callback = self.subscriptions[1]
            callback(None, None, "/request/unrelated", None, None, Variant("", (2, {})))
            callback(None, None, path, None, None, Variant("", (self.response, {"ok": True})))
        if self.mode == "early":
            deliver()
        elif self.mode == "later":
            self.gi.pending.append(deliver)
        return Variant("", (path,))


@pytest.mark.parametrize("mode", ["early", "later"])
def test_request_race_and_unrelated_signals(gi, mode):
    bus = RequestBus(gi, mode)
    params = Variant("", ({"handle_token": "token"},))
    assert PortalCapture()._request(bus, "Start", params) == {"ok": True}
    assert not bus.subscriptions and not gi.timers
    assert gi.Loop.runs == int(mode == "later")
    assert bus.calls[0][7] == 60000


@pytest.mark.parametrize("mode,response", [("timeout", 0), ("early", 1), ("call-error", 0)])
def test_failed_request_cleans_subscription_timer_and_request(gi, mode, response):
    bus = RequestBus(gi, mode, response)
    with pytest.raises((PortalError, RuntimeError)):
        PortalCapture()._request(bus, "Start", Variant("", ({"handle_token": "token"},)))
    assert not bus.subscriptions and not gi.timers
    close = bus.calls[-1]
    assert close[2:4] == ("org.freedesktop.portal.Request", "Close")
    assert close[1] == ("/org/freedesktop/portal/desktop/request/1_42/token"
                        if mode == "call-error" else "/request/actual")


@pytest.mark.parametrize("want_window", [True, False])
@pytest.mark.parametrize("fail", [None, "SelectSources", "Start", "pipeline"])
def test_selection_metadata_masks_and_cleanup(gi, monkeypatch, want_window, fail):
    cap = PortalCapture()
    bus = NS(get_unique_name=lambda: ":1.42")
    gi.Gio.bus_get_sync = lambda *args: bus
    requests, closed, fds = [], [], []

    def request(bus, method, params, **kwargs):
        requests.append((method, params.unpack()))
        if fail == method:
            raise PortalError("cancelled")
        if method == "CreateSession":
            return {"session_handle": "/session/test"}
        return {"streams": [(17, {"size": (640, 480), "position": (-640, 10),
                                  "source_type": 2 if want_window else 1,
                                  "title": "Game", "name": "Display"})]}

    def open_fd(*args):
        fd = os.open(os.devnull, os.O_RDONLY)
        fds.append(fd)
        return fd

    def start(*args):
        if fail == "pipeline":
            raise PortalError("pipeline failed")

    monkeypatch.setattr(cap, "_request", request)
    monkeypatch.setattr(cap, "_open_pipewire_remote", open_fd)
    monkeypatch.setattr(cap, "_start_pipeline", start)
    monkeypatch.setattr(cap, "_close_remote", lambda *args: closed.append(args))
    if fail:
        with pytest.raises(PortalError):
            cap.select(want_window=want_window)
        assert cap.stream is None
    else:
        stream = cap.select(want_window=want_window)
        assert stream.source_type == ("window" if want_window else "monitor")
        assert stream.position == (None if want_window else (-640, 10))
        assert (stream.title, stream.name) == ("Game", "Display")
        cap.close()
        cap.close()
    assert requests[1][1][1]["types"] == (2 if want_window else 1)
    assert len(closed) == 1
    assert closed[0][1:] == ("/session/test", "Session")
    for fd in fds:
        with pytest.raises(OSError):
            os.fstat(fd)


def test_close_releases_every_resource_even_if_pipeline_stop_fails(gi, monkeypatch):
    cap = PortalCapture()
    fd = os.open(os.devnull, os.O_RDONLY)
    cap.stream = PortalStream(fd, 1, 1, 1)
    cap._bus = object()
    cap._session_path = "/session/test"
    cap._sink = object()
    cap._latest = (b"old", 1, 1)
    states, closed = [], []

    def set_state(state):
        states.append(state)
        raise RuntimeError("stop failed")

    cap._pipe = NS(set_state=set_state)
    monkeypatch.setattr(cap, "_close_remote", lambda *args: closed.append(args))
    cap.close()
    cap.close()
    assert states == [gi.Gst.State.NULL]
    assert len(closed) == 1
    assert cap._pipe is cap._sink is cap._latest is cap.stream is None
    with pytest.raises(OSError):
        os.fstat(fd)


def test_create_session_failure_closes_predicted_session(gi, monkeypatch):
    cap = PortalCapture()
    gi.Gio.bus_get_sync = lambda *args: NS(get_unique_name=lambda: ":1.42")
    closed = []

    def request(*args, **kwargs):
        raise PortalError("timed out")

    monkeypatch.setattr(cap, "_request", request)
    monkeypatch.setattr(cap, "_close_remote", lambda *args: closed.append(args))
    with pytest.raises(PortalError):
        cap.select()
    assert len(closed) == 1
    assert closed[0][1].startswith("/org/freedesktop/portal/desktop/session/1_42/crescent")
    assert closed[0][2] == "Session"
    assert cap._bus is cap._session_path is None


def envelope(source="window", position=None, frame=True):
    # Distinct columns make coordinate assertions meaningful.
    raw = b"".join(bytes((x, y, 100, 0)) for y in range(40) for x in range(80))
    return {"frame": (raw, 80, 40) if frame else None, "source_type": source,
            "position": position, "required": True}


@pytest.fixture
def service(monkeypatch):
    def forbidden(*args):
        pytest.fail("required portal capture must not fall back to desktop")
    for name in ("grab_region_grim", "grab_region_mss", "grab_screenshot"):
        monkeypatch.setattr(f"crescent.pipeline.{name}", forbidden)
    monkeypatch.setattr(CaptureService, "_grab_grim_full", staticmethod(forbidden))
    monkeypatch.setattr(CaptureService, "_grab_mss_full", staticmethod(forbidden))
    return CaptureService(wayland=True)


def test_required_missing_or_malformed_frame_fails_closed(service):
    profile = Profile(name="test", region=Region(0, 0, 20, 20),
                      extra_regions=[{"x": 10, "y": 10, "w": 20, "h": 20}])
    for value in (envelope(frame=False), {**envelope(), "frame": (b"bad", 80, 40)}):
        assert service.grab(profile, value) is None
        assert service.grab_all(profile, value) == []
        assert service.grab_full(value) is None
        assert service.detect(profile, value) is None


@pytest.mark.parametrize("region,size", [(Region(), (80, 40)),
                                         (Region(100, 100, 20, 20), (80, 40)),
                                         (Region(10, 5, 20, 15), (20, 15)),
                                         (Region(70, 30, 20, 20), (10, 10))])
def test_window_full_or_local_crop(service, region, size):
    result = service.grab(Profile(name="test", region=region), envelope())
    assert (result.width, result.height) == size
    with Image.open(io.BytesIO(result.png)) as image:
        assert image.size == size
        assert image.getpixel((0, 0)) == ((100, 5, 10) if region.x == 10 else
                                        (100, 30, 70) if region.x == 70 else (100, 0, 0))


def test_monitor_maps_global_origin_and_reports_actual_crop_size(service):
    profile = Profile(name="test", region=Region(-190, 105, 20, 15))
    result = service.grab(profile, envelope("monitor", (-200, 100)))
    assert (result.width, result.height) == (20, 15)
    with Image.open(io.BytesIO(result.png)) as image:
        assert image.getpixel((0, 0)) == (100, 5, 10)
    assert service.grab(profile, envelope("monitor")) is None
    assert service.grab(profile, envelope("monitor", (0, 0))) is None


def test_detect_uses_source_coordinate_space(service, monkeypatch):
    monkeypatch.setattr("crescent.pipeline.detect_textbox", lambda png: (10, 5, 20, 15))
    profile = Profile(name="test")
    assert service.detect(profile, envelope()) == (10, 5, 20, 15)
    assert service.detect(profile, envelope("monitor", (-200, 100))) == (-190, 105, 20, 15)
    assert service.detect(profile, envelope("monitor")) is None


def test_grab_all_keeps_window_local_regions_and_restores_profile(service):
    region = Region(10, 5, 20, 15)
    profile = Profile(name="test", region=region,
                      extra_regions=[{"x": 30, "y": 10, "w": 25, "h": 20}])
    results = service.grab_all(profile, envelope())
    assert [(r.width, r.height) for r in results] == [(20, 15), (25, 20)]
    assert profile.region is region


def test_stream_constructor_compatibility():
    stream = PortalStream(1, 2, 3, 4)
    assert stream.source_type == "window"
    assert stream.position is None
    assert stream.title == stream.name == ""


def test_tightly_packed_frame_copies_without_padding(gi):
    """stride == width*4 and offset 0: one contiguous copy, no row slicing."""
    cap = PortalCapture()
    data = b"ABCDEFGHIJKLMNOP"
    buf = NS(meta=None)
    buf.map = lambda flags: (True, NS(data=data))
    buf.unmap = lambda mi: None
    caps = NS(width=4, height=1, stride=[16], offset=[0])  # 4 * 4 bytes
    sample = NS(get_buffer=lambda: buf, get_caps=lambda: caps)
    cap._sink = NS(emit=lambda *a: sample, get_property=lambda name: False)
    cap._pipe = NS(get_bus=lambda: NS(pop_filtered=lambda mask: None))
    cap.stream = PortalStream(-1, 4, 1, 0)
    assert cap.frame() == (data, 4, 1)


def test_crop_bgrx_matches_png_crop_roundtrip():
    """The raw-slice fast path must preserve pixels exactly."""
    from crescent.capture.region import RegionSelector
    from crescent.pipeline import _png_from_bgrx

    w, h = 96, 48
    raw = b"".join(bytes(((x * 3 + y) % 256, (y * 7) % 256, (x ^ y) % 256, 0))
                   for y in range(h) for x in range(w))
    svc = CaptureService(wayland=True)
    full = _png_from_bgrx(raw, w, h)
    for box in ((0, 0, w, h), (7, 5, 21, 13), (0, 10, w, 9), (90, 40, 50, 50)):
        got = svc._crop_bgrx(raw, w, h, *box)
        expected = RegionSelector(*box).crop_png(full)
        with Image.open(io.BytesIO(got)) as a, Image.open(io.BytesIO(expected)) as b:
            assert a.size == b.size, box
            assert a.tobytes() == b.tobytes(), box


def test_crop_bgrx_outside_frame_returns_none():
    svc = CaptureService(wayland=True)
    raw = bytes(4 * 4 * 2)
    assert svc._crop_bgrx(raw, 4, 2, 10, 10, 5, 5) is None
