"""X11 global hotkey backend tests using a fake libX11."""
from __future__ import annotations

import ctypes

import pytest

from crescent.hotkeys import GlobalShortcutError, Shortcut, X11GlobalHotkeys


class FakeXErrorEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("resourceid", ctypes.c_ulong),
        ("serial", ctypes.c_ulong),
        ("error_code", ctypes.c_ubyte),
        ("request_code", ctypes.c_ubyte),
        ("minor_code", ctypes.c_ubyte),
    ]


class FakeXlib:
    def __init__(self):
        self.keysyms = {"F7": 0xFFC0, "F8": 0xFFC1, "F9": 0xFFC2, "F10": 0xFFC3,
                        "T": 0x54, "t": 0x74, "space": 0x20}
        self.keycodes = {0xFFC0: 71, 0xFFC1: 74, 0xFFC2: 75, 0xFFC3: 76,
                         0x54: 28, 0x74: 28, 0x20: 65}
        self.grabs = []
        self.ungrabs = []
        self.selected = []
        self.closed = 0
        self.on_sync = None
        self.handler = None

    def XOpenDisplay(self, _name):
        return 123

    def XCloseDisplay(self, _display):
        self.closed += 1

    def XDefaultRootWindow(self, _display):
        return 1

    def XStringToKeysym(self, data):
        return self.keysyms.get(data.decode("utf-8"), 0)

    def XKeysymToKeycode(self, _display, keysym):
        return self.keycodes.get(int(keysym), 0)

    def XSelectInput(self, _display, window, mask):
        self.selected.append((window, mask))

    def XGrabKey(self, _display, keycode, mask, root, owner, ptr_mode, kbd_mode):
        self.grabs.append((keycode, mask, root, owner, ptr_mode, kbd_mode))
        return 1

    def XUngrabKey(self, _display, keycode, mask, root):
        self.ungrabs.append((keycode, mask, root))

    def XSync(self, _display, _discard):
        if self.on_sync is not None:
            self.on_sync()

    def XSetErrorHandler(self, handler):
        prev = self.handler
        self.handler = handler
        return prev

    def XConnectionNumber(self, _display):
        return -1


def test_x11_bind_maps_shortcuts_with_lock_variants_and_dispatches():
    fake = FakeXlib()
    activated = []
    backend = X11GlobalHotkeys(xlib=fake, pump=False)
    shortcuts = [
        Shortcut("capture", "Capture", "F8"),
        Shortcut("pause", "Pause", "Ctrl+Shift+T"),
    ]
    ids = backend.bind_many(shortcuts, activated.append)
    assert ids == ["capture", "pause"]
    assert len(fake.grabs) == 8  # 2 shortcuts x 4 lock-mask variants
    assert fake.grabs[0][0] == 74 and fake.grabs[0][1] == 0
    assert fake.grabs[0][3:] == (1, 1, 1)
    pause_masks = [g[1] for g in fake.grabs[4:]]
    assert pause_masks == [5, 7, 21, 23]
    assert all(g[0] == 28 for g in fake.grabs[4:])
    assert fake.selected == [(1, 1)]
    # The temporary X error handler is restored after binding finishes.
    assert fake.handler is None

    backend._handle_key_event(74, 0)
    backend._handle_key_event(74, 16)  # NumLock on
    backend._handle_key_event(74, 2)   # CapsLock on
    backend._handle_key_event(28, 5 | 18)
    backend._handle_key_event(99, 0)   # unrelated key
    assert activated == ["capture", "capture", "capture", "pause"]

    backend.close()
    assert backend._display is None
    assert len(fake.ungrabs) == 8
    assert fake.closed == 1
    assert fake.handler is None
    backend._handle_key_event(74, 0)
    assert activated == ["capture", "capture", "capture", "pause"]


def test_x11_conflict_reports_error_and_releases_grabs():
    fake = FakeXlib()
    backend = X11GlobalHotkeys(xlib=fake, pump=False)
    fired = []

    def fire_bad_access():
        if not fake.grabs or fake.handler is None:
            return
        event = FakeXErrorEvent()
        event.error_code = 10  # BadAccess
        fake.handler(None, ctypes.addressof(event))
        fired.append(True)

    fake.on_sync = fire_bad_access
    with pytest.raises(GlobalShortcutError, match="conflict for F8"):
        backend.bind_many([Shortcut("capture", "Capture", "F8")], lambda _s: None)
    assert fired, "installed X error callback was never invoked"
    assert backend._display is None
    assert fake.closed == 1
    assert len(fake.ungrabs) == 4
    assert fake.handler is None


def test_x11_unsupported_modifier_and_key_errors():
    fake = FakeXlib()
    backend = X11GlobalHotkeys(xlib=fake, pump=False)
    with pytest.raises(GlobalShortcutError, match="unsupported X11 modifier"):
        backend.bind_many([Shortcut("x", "X", "Hyper+F8")], lambda _s: None)
    assert fake.closed == 1
    backend = X11GlobalHotkeys(xlib=fake, pump=False)
    with pytest.raises(GlobalShortcutError, match="unsupported X11 key"):
        backend.bind_many([Shortcut("x", "X", "NotAKey")], lambda _s: None)
    assert fake.closed >= 2


def test_x11_parse_aliases_and_function_keys():
    fake = FakeXlib()
    backend = X11GlobalHotkeys(xlib=fake, pump=False)
    backend._display = 123
    assert backend._parse_shortcut("Ctrl+Shift+T")[:2] == (28, 5)
    assert backend._parse_shortcut("F8")[:2] == (74, 0)
    assert backend._parse_shortcut("space")[:2] == (65, 0)
    with pytest.raises(GlobalShortcutError, match="empty shortcut"):
        backend._parse_shortcut("   ")


def test_controller_uses_x11_backend_and_binds_all_actions(qapp, tmp_path, monkeypatch):
    import crescent.hotkeys as hot
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        ctrl.headless = False
        ctrl._wayland = False
        created = []

        class FakeBackend:
            @classmethod
            def available(cls):
                return True

            def __init__(self, *a, **k):
                self.bound = []
                self.closed = False
                created.append(self)

            def bind_many(self, shortcuts, cb):
                self.bound = [s.id for s in shortcuts]
                self.cb = cb
                return self.bound

            def close(self):
                self.closed = True

        monkeypatch.setattr(hot.X11GlobalHotkeys, "available", classmethod(lambda cls: True))
        monkeypatch.setattr(hot, "X11GlobalHotkeys", FakeBackend)
        ctrl.cfg.global_hotkey = True
        ctrl.cfg.hotkey_capture = "F8"
        ctrl.cfg.hotkey_pause = "F9"
        ctrl.cfg.hotkey_overlay = "F10"
        ctrl.cfg.hotkey_region = "F7"
        toasts = []
        ctrl.toastRequested.connect(toasts.append)
        ctrl._apply_global_hotkeys()
        assert len(created) == 1
        backend = created[0]
        assert backend.bound == ["capture", "pause", "overlay", "region"]
        assert ctrl.globalHotkeyBound is True
        assert ctrl.globalHotkeyStatus == "Bound (F8, F9, F10, F7)"
        assert any("X11 global hotkeys bound" in t for t in toasts)
        # Same config does not rebind.
        ctrl._apply_global_hotkeys()
        assert len(created) == 1
        # Disabling releases the grabs.
        ctrl.cfg.global_hotkey = False
        ctrl._apply_global_hotkeys()
        assert backend.closed is True
        assert ctrl.globalHotkeyBound is False
    finally:
        ctrl.shutdown()
        qapp.processEvents()
