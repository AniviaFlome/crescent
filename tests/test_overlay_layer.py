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
