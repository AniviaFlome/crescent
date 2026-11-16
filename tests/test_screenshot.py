"""Screenshot portal regressions; GI, D-Bus and the main loop are fully mocked."""
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from crescent.capture.screenshot import grab_screenshot


REQUEST = "/org/freedesktop/portal/desktop/request/test/screenshot"
URI = "file:///tmp/screenshot.png"
PNG = b"mock PNG bytes"


@pytest.fixture
def portal(monkeypatch):
    gi = ModuleType("gi")
    gi.require_version = Mock()
    repository = ModuleType("gi.repository")
    bus = Mock()
    loop = Mock()
    subscriptions = {}
    timers = {}
    state = SimpleNamespace(bus=bus, loop=loop, subscriptions=subscriptions, timers=timers)

    def variant(signature, value):
        return SimpleNamespace(unpack=lambda: value)

    def subscribe(sender, iface, signal, path, arg0, flags, callback):
        sub = len(subscriptions) + 1
        subscriptions[sub] = (path, callback)
        return sub

    def emit(path=REQUEST, response=0, results=None, params=None):
        if params is None:
            params = variant("(ua{sv})", (response, {"uri": URI} if results is None else results))
        for subscribed_path, callback in list(subscriptions.values()):
            if subscribed_path is None or subscribed_path == path:
                callback(bus, "org.freedesktop.portal.Desktop", path,
                         "org.freedesktop.portal.Request", "Response", params)

    def add_timeout(seconds, callback):
        timers[42] = callback
        return 42

    def expire():
        callback = timers.pop(42)
        assert callback() is False

    bus.signal_subscribe.side_effect = subscribe
    bus.signal_unsubscribe.side_effect = lambda sub: subscriptions.pop(sub)
    bus.call_sync.return_value = variant("(o)", (REQUEST,))
    loop.run.side_effect = emit
    gio = SimpleNamespace(
        bus_get_sync=Mock(return_value=bus),
        BusType=SimpleNamespace(SESSION=0),
        DBusSignalFlags=SimpleNamespace(NONE=0, NO_MATCH_RULE=1),
        DBusCallFlags=SimpleNamespace(NONE=0),
        File=SimpleNamespace(new_for_uri=Mock()),
    )
    gio.File.new_for_uri.return_value.load_contents.return_value = (True, PNG, None)
    glib = SimpleNamespace(
        MainLoop=Mock(return_value=loop),
        Variant=variant,
        timeout_add_seconds=Mock(side_effect=add_timeout),
        source_remove=Mock(side_effect=lambda timer: timers.pop(timer)),
    )
    repository.Gio = gio
    repository.GLib = glib
    gi.repository = repository
    monkeypatch.setitem(sys.modules, "gi", gi)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    state.gi = gi
    state.gio = gio
    state.glib = glib
    state.emit = emit
    state.expire = expire
    return state


def assert_clean(portal, *, timer_removed=True):
    portal.bus.signal_unsubscribe.assert_called_once_with(1)
    assert not portal.subscriptions
    assert not portal.timers
    if timer_removed:
        portal.glib.source_remove.assert_called_once_with(42)
    else:
        portal.glib.source_remove.assert_not_called()


def test_missing_session_bus_returns_none(portal):
    portal.gio.bus_get_sync.side_effect = RuntimeError("no session bus")

    assert grab_screenshot() is None

    portal.bus.call_sync.assert_not_called()
    portal.bus.signal_subscribe.assert_not_called()
    portal.glib.timeout_add_seconds.assert_not_called()


def test_gi_setup_failure_returns_none(portal):
    portal.gi.require_version.side_effect = ValueError("Gio unavailable")

    assert grab_screenshot() is None

    portal.gio.bus_get_sync.assert_not_called()


def test_call_failure_returns_none_for_fallback(portal):
    portal.bus.call_sync.side_effect = RuntimeError("portal unavailable")

    assert grab_screenshot() is None

    portal.loop.run.assert_not_called()
    portal.glib.timeout_add_seconds.assert_not_called()
    assert_clean(portal, timer_removed=False)


def test_subscription_failure_returns_none(portal):
    portal.bus.signal_subscribe.side_effect = RuntimeError("subscription failed")

    assert grab_screenshot() is None

    portal.bus.call_sync.assert_not_called()
    portal.bus.signal_unsubscribe.assert_not_called()


def test_success_unsubscribes_and_removes_timeout(portal):
    assert grab_screenshot() == PNG

    portal.gio.File.new_for_uri.assert_called_once_with(URI)
    portal.glib.timeout_add_seconds.assert_called_once()
    assert portal.glib.timeout_add_seconds.call_args.args[0] == 60
    assert_clean(portal)


def test_timeout_returns_none_without_removing_expired_source(portal):
    portal.loop.run.side_effect = portal.expire

    assert grab_screenshot() is None

    portal.gio.File.new_for_uri.assert_not_called()
    assert_clean(portal, timer_removed=False)


def test_response_during_call_is_not_lost_or_followed_by_loop_run(portal):
    reply = portal.bus.call_sync.return_value

    def call(*args):
        assert portal.subscriptions
        portal.emit(path="/unrelated", results={"uri": "file:///wrong.png"})
        portal.emit()
        return reply

    portal.bus.call_sync.side_effect = call

    assert grab_screenshot() == PNG

    portal.loop.run.assert_not_called()
    portal.glib.timeout_add_seconds.assert_not_called()
    portal.bus.signal_subscribe.assert_called_once()
    assert_clean(portal, timer_removed=False)


def test_keeps_one_matching_subscription_until_response(portal):
    def respond():
        portal.emit(path="/unrelated", response=1)
        portal.loop.quit.assert_not_called()
        portal.emit()

    portal.loop.run.side_effect = respond

    assert grab_screenshot() == PNG

    portal.bus.signal_subscribe.assert_called_once()
    # NONE installs a D-Bus match rule; NO_MATCH_RULE can miss portal signals.
    assert portal.bus.signal_subscribe.call_args.args[5] == portal.gio.DBusSignalFlags.NONE
    assert_clean(portal)


@pytest.mark.parametrize("response,results", [(1, {}), (0, {})])
def test_cancelled_or_missing_uri_returns_none_and_cleans_up(portal, response, results):
    portal.loop.run.side_effect = lambda: portal.emit(response=response, results=results)

    assert grab_screenshot() is None

    portal.gio.File.new_for_uri.assert_not_called()
    assert_clean(portal)


def test_malformed_response_returns_none_and_cleans_up(portal):
    params = Mock()
    params.unpack.side_effect = ValueError("malformed response")
    portal.loop.run.side_effect = lambda: portal.emit(params=params)

    assert grab_screenshot() is None

    assert_clean(portal)


def test_loop_failure_returns_none_and_cleans_up(portal):
    portal.loop.run.side_effect = RuntimeError("loop failed")

    assert grab_screenshot() is None

    assert_clean(portal)


@pytest.mark.parametrize("raises", [False, True])
def test_file_load_failure_returns_none_and_cleans_up(portal, raises):
    load = portal.gio.File.new_for_uri.return_value.load_contents
    if raises:
        load.side_effect = OSError("file unavailable")
    else:
        load.return_value = (False, b"", None)

    assert grab_screenshot() is None

    assert_clean(portal)
