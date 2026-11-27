from crescent import APP_ID
from crescent.hotkeys import GlobalShortcutError, GlobalShortcutsPortal, Shortcut
from crescent.portal_registry import _reset_registry_cache, register_portal_app


def test_shortcut_dataclass():
    s = Shortcut(id="ocr-once", description="OCR once", preferred_trigger="F8")
    assert s.id == "ocr-once" and s.preferred_trigger == "F8"


def test_portal_default_app_id_is_reverse_dns():
    app_id = GlobalShortcutsPortal().app_id
    assert app_id == APP_ID
    assert "." in app_id


def test_register_portal_app_calls_host_registry_once(monkeypatch):
    import sys
    import types

    calls = []

    class FakeBus:
        def get_unique_name(self):
            return ":1.42"

        def call_sync(self, bus_name, obj_path, iface, method, params, *rest):
            calls.append((bus_name, obj_path, iface, method, params))

    fake_gi = types.ModuleType("gi")
    fake_gi.require_version = lambda *_a, **_k: None
    fake_repo = types.ModuleType("gi.repository")
    fake_repo.Gio = types.SimpleNamespace(DBusCallFlags=types.SimpleNamespace(NONE=0))
    fake_repo.GLib = types.SimpleNamespace(Variant=lambda sig, val: (sig, val))
    fake_gi.repository = fake_repo

    monkeypatch.setitem(sys.modules, "gi", fake_gi)
    monkeypatch.setitem(sys.modules, "gi.repository", fake_repo)
    _reset_registry_cache()

    bus = FakeBus()
    assert register_portal_app(bus, APP_ID) is True
    assert register_portal_app(bus, APP_ID) is True  # cached per connection
    assert len(calls) == 1
    assert calls[0][:4] == (
        "org.freedesktop.portal.Desktop",
        "/org/freedesktop/portal/desktop",
        "org.freedesktop.host.portal.Registry",
        "Register",
    )
    assert calls[0][4] == ("(sa{sv})", (APP_ID, {}))


def test_register_portal_app_tolerates_already_registered_and_missing_iface(monkeypatch):
    import sys
    import types

    fake_gi = types.ModuleType("gi")
    fake_gi.require_version = lambda *_a, **_k: None
    fake_repo = types.ModuleType("gi.repository")
    fake_repo.Gio = types.SimpleNamespace(DBusCallFlags=types.SimpleNamespace(NONE=0))
    fake_repo.GLib = types.SimpleNamespace(Variant=lambda sig, val: (sig, val))
    fake_gi.repository = fake_repo
    monkeypatch.setitem(sys.modules, "gi", fake_gi)
    monkeypatch.setitem(sys.modules, "gi.repository", fake_repo)
    _reset_registry_cache()

    class AlreadyBus:
        def get_unique_name(self):
            return ":1.100"

        def call_sync(self, *args):
            raise RuntimeError("GDBus.Error: Already registered")

    class OldPortalBus:
        def get_unique_name(self):
            return ":1.101"

        def call_sync(self, *args):
            raise RuntimeError("GDBus.Error: UnknownInterface")

    assert register_portal_app(AlreadyBus(), APP_ID) is True
    assert register_portal_app(OldPortalBus(), APP_ID) is False


def test_bind_without_gi_raises_cleanly(monkeypatch):
    import sys

    import crescent.hotkeys as H
    # Simulate a missing PyGObject regardless of what the dev shell provides.
    monkeypatch.setitem(sys.modules, "gi", None)
    monkeypatch.setattr(H, "portal_available", lambda: False)
    p = GlobalShortcutsPortal()
    try:
        p.bind(Shortcut("x", "d", "F8"), lambda _id: None)
    except GlobalShortcutError as e:
        msg = str(e).lower()
        assert "pygobject" in msg or "portal" in msg or "d-bus" in msg or "dbus" in msg
    else:
        raise AssertionError("expected GlobalShortcutError")


def test_desktop_entry_uses_existing_executable_and_app_id():
    import os
    import shlex
    from pathlib import Path

    from crescent.ui.app import _desktop_entry_text, _desktop_exec

    exec_cmd = _desktop_exec()
    first = shlex.split(exec_cmd)[0]
    assert Path(first).is_file() and os.access(first, os.X_OK), exec_cmd
    entry = _desktop_entry_text()
    assert f"StartupWMClass={APP_ID}" in entry
    assert f"Exec={exec_cmd}" in entry
