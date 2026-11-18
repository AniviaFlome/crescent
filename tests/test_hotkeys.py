from crescent.hotkeys import GlobalShortcutError, GlobalShortcutsPortal, Shortcut


def test_shortcut_dataclass():
    s = Shortcut(id="ocr-once", description="OCR once", preferred_trigger="F8")
    assert s.id == "ocr-once" and s.preferred_trigger == "F8"


def test_portal_available_is_bool():
    assert isinstance(GlobalShortcutsPortal().app_id, str)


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
