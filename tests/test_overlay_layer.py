import json

from crescent.ui.overlay_layer import LayerOverlay, available


def test_available_is_bool():
    assert isinstance(available(), bool)


def test_layer_overlay_payload_shape(monkeypatch):
    """The child protocol must carry the fields the GTK side reads."""
    sent = []

    ov = LayerOverlay(opacity=0.9, font_pt=15)
    monkeypatch.setattr(ov, "_send", sent.append)

    ov.show_text("異議あり!", "Objection!", "google")
    assert sent, "show_text must send a payload"
    msg = sent[-1]
    assert msg["src"] == "異議あり!"
    assert msg["dst"] == "Objection!"
    assert msg["provider"] == "google"
    assert msg["opacity"] == 0.9
    assert msg["font_pt"] == 15
    assert msg["hide"] is False
    # must be JSON-serialisable (sent as a line)
    json.loads(json.dumps(msg, ensure_ascii=False))


def test_layer_overlay_updates(monkeypatch):
    sent = []
    ov = LayerOverlay(opacity=0.9, font_pt=14)
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.show_text("a", "b", "p")
    ov.set_opacity(0.5)
    assert sent[-1]["opacity"] == 0.5
    ov.set_font(22)
    assert sent[-1]["font_pt"] == 22


def test_layer_overlay_without_process_is_safe():
    ov = LayerOverlay()
    ov.show_text("a", "b")          # no process started: must not raise
    ov.set_opacity(0.4)
    ov.set_font(18)
    ov.close()


def test_hide_before_show_still_emits(monkeypatch):
    """Pause before the first translation must remove the startup surface."""
    sent = []
    ov = LayerOverlay()
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.hide()
    assert sent and sent[-1]["hide"] is True


def test_empty_region_helper_never_raises():
    from crescent.ui.overlay_layer import _empty_region
    # Either an empty region or None (cairo missing) — must not raise.
    _empty_region()


def test_apply_input_shape_uses_offsets(monkeypatch):
    """GDK3 needs (region, 0, 0): the old 1-arg call always raised."""
    from crescent.ui import overlay_layer as layer

    sentinel = object()
    monkeypatch.setattr(layer, "_empty_region", lambda: sentinel)

    calls = []

    class FakeWin:
        def input_shape_combine_region(self, *args):
            calls.append(args)

    assert layer.apply_input_shape(FakeWin(), True) is True
    assert calls == [(sentinel, 0, 0)]


def test_apply_input_shape_clear_uses_offsets():
    from crescent.ui.overlay_layer import apply_input_shape

    calls = []

    class FakeWin:
        def input_shape_combine_region(self, *args):
            calls.append(args)

    assert apply_input_shape(FakeWin(), False) is True
    assert calls == [(None, 0, 0)]


def test_apply_input_shape_no_backend(monkeypatch):
    from crescent.ui import overlay_layer as layer

    monkeypatch.setattr(layer, "_empty_region", lambda: None)

    class FakeWin:
        def input_shape_combine_region(self, *args):
            raise AssertionError("must not be called without a region")

    assert layer.apply_input_shape(FakeWin(), True) is False
    assert layer.apply_input_shape(None, True) is False
