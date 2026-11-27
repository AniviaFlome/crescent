"""Host portal Registry registration for unsandboxed Linux apps.

xdg-desktop-portal >= 1.20 requires non-sandboxed applications to register a
valid reverse-DNS application ID on their D-Bus session connection via
``org.freedesktop.host.portal.Registry.Register`` *before* invoking any other
portal interface (notably ``GlobalShortcuts``).
"""
from __future__ import annotations

from threading import Lock

from . import APP_ID

_lock = Lock()
_registered_buses: set[str] = set()


def _reset_registry_cache() -> None:
    """Clear the per-bus registration cache (for tests)."""
    with _lock:
        _registered_buses.clear()


def register_portal_app(bus, app_id: str = APP_ID) -> bool:
    """Register ``app_id`` with ``org.freedesktop.host.portal.Registry``.

    Safe to call before every Gio portal request: runs at most once per
    D-Bus connection and never raises on older portals or repeat calls.
    """
    if bus is None or not app_id:
        return False
    try:
        unique = str(bus.get_unique_name() or "")
    except Exception:
        unique = ""
    key = f"{unique}:{app_id}"
    with _lock:
        if key in _registered_buses:
            return True
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib  # type: ignore
    except Exception:
        return False
    ok = False
    try:
        bus.call_sync(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.host.portal.Registry",
            "Register",
            GLib.Variant("(sa{sv})", (app_id, {})),
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )
        ok = True
    except Exception as exc:
        # Older xdg-desktop-portal versions lack host.portal.Registry, or
        # the connection was already registered earlier in this process.
        if "already" in str(exc).lower():
            ok = True
    with _lock:
        _registered_buses.add(key)
    return ok
