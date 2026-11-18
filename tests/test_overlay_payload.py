"""Overlay wire protocol: legacy keys stay, new keys are additive."""
import json

from crescent.ui.overlay_layer import LayerOverlay


def _overlay(monkeypatch, **kwargs):
    sent = []
    overlay = LayerOverlay(**kwargs)
    monkeypatch.setattr(overlay, "_send", sent.append)
    return overlay, sent


def test_payload_keeps_legacy_keys(monkeypatch):
    overlay, sent = _overlay(monkeypatch, opacity=0.9, font_pt=15)
    overlay.show_text("異議あり!", "Objection!", "google")
    message = sent[-1]
    assert message["src"] == "異議あり!"
    assert message["dst"] == "Objection!"
    assert message["provider"] == "google"
    assert message["opacity"] == 0.9
    assert message["font_pt"] == 15
    assert message["hide"] is False


def test_payload_carries_new_geometry_keys(monkeypatch):
    overlay, sent = _overlay(monkeypatch)
    overlay.set_mode("bilingual")
    overlay.set_anchor("below")
    overlay.set_offsets(4, -8)
    overlay.set_max_lines(6)
    overlay.set_max_width(45)
    overlay.set_plate_opacity(0.6)
    overlay.set_text_opacity(0.95)
    overlay.set_click_through(False)
    overlay.set_monitor("DP-1")
    overlay.set_fade(200)
    overlay.set_region(10, 20, 640, 360)
    overlay.show_text("a", "b", "deepl")

    message = sent[-1]
    assert message["mode"] == "bilingual"
    assert message["anchor"] == "below"
    assert message["offset_x"] == 4
    assert message["offset_y"] == -8
    assert message["max_lines"] == 6
    assert message["max_width_pct"] == 45
    assert message["plate_opacity"] == 0.6
    assert message["text_opacity"] == 0.95
    assert message["click_through"] is False
    assert message["monitor"] == "DP-1"
    assert message["fade_ms"] == 200
    assert message["region"] == {"x": 10, "y": 20, "w": 640, "h": 360}
    json.loads(json.dumps(message, ensure_ascii=False))


def test_setters_clamp_values(monkeypatch):
    overlay, sent = _overlay(monkeypatch)
    overlay.show_text("a", "b")

    overlay.set_max_lines(0)
    assert sent[-1]["max_lines"] == 1
    overlay.set_max_width(0)
    assert sent[-1]["max_width_pct"] == 10
    overlay.set_max_width(500)
    assert sent[-1]["max_width_pct"] == 100
    overlay.set_fade(-5)
    assert sent[-1]["fade_ms"] == 0


def test_invalid_mode_and_anchor_fall_back(monkeypatch):
    overlay, sent = _overlay(monkeypatch)
    overlay.show_text("a", "b")
    overlay.set_mode("hologram")
    assert sent[-1]["mode"] == "translation"
    overlay.set_anchor("sideways")
    assert sent[-1]["anchor"] == "above"


def test_hide_message_keeps_text(monkeypatch):
    overlay, sent = _overlay(monkeypatch)
    overlay.show_text("a", "b", "google")
    overlay.hide()
    assert sent[-1]["hide"] is True
    assert sent[-1]["src"] == "a"


def test_without_process_sends_nothing_and_does_not_raise():
    overlay = LayerOverlay()
    overlay.show_text("a", "b")
    overlay.set_mode("source")
    overlay.hide()
    overlay.close()


def test_capture_edges_are_additive_and_independent_of_subtitle_hide(monkeypatch):
    overlay, sent = _overlay(monkeypatch)
    regions = [{"x": -100, "y": 20, "w": 300, "h": 80}]
    overlay.set_capture_regions(regions, True, "#ff8800", 3)
    assert sent[-1]["hide"] is True  # no subtitle placeholder
    assert sent[-1]["capture_regions"] == regions
    assert sent[-1]["capture_show_edges"] is True
    assert sent[-1]["capture_edge_color"] == "#ff8800"
    assert sent[-1]["capture_edge_width"] == 3
    assert sent[-1]["show_edges"] is False  # not the subtitle plate border
    regions[0]["x"] = 999
    overlay.show_text("src", "dst", "p")
    overlay.hide()
    overlay.set_font(22)
    assert sent[-1]["hide"] is True
    assert sent[-1]["capture_show_edges"] is True
    assert sent[-1]["capture_regions"][0]["x"] == -100
    overlay.set_capture_regions([], False)
    assert sent[-1]["hide"] is True
    assert sent[-1]["capture_show_edges"] is False
    overlay.show()
    assert sent[-1]["hide"] is False
    assert sent[-1]["dst"] == "dst"
    json.loads(json.dumps(sent[-1]))


def test_capture_edges_validation(monkeypatch):
    overlay, sent = _overlay(monkeypatch)
    overlay.set_capture_regions([{}, {"x": 0, "y": 0, "w": 0, "h": 10},
                                 {"x": 1, "y": 2, "w": 3, "h": 4}], True,
                                "red; background: black", 0)
    assert sent[-1]["capture_regions"] == [{"x": 1, "y": 2, "w": 3, "h": 4}]
    assert sent[-1]["capture_edge_color"] == "#cba6f7"
    assert sent[-1]["capture_edge_width"] == 1


def test_capture_edge_strips_clip_to_monitors_without_seam_border():
    from crescent.ui.overlay_layer import _capture_edge_rects
    regions = [{"x": -10, "y": 10, "w": 30, "h": 20}]
    assert list(_capture_edge_rects(regions, 2, (0, 0, 100, 100))) == [
        (0, 10, 20, 2), (0, 28, 20, 2), (18, 10, 2, 20)]
    assert list(_capture_edge_rects(regions, 2, (-100, 0, 100, 100))) == [
        (-10, 10, 10, 2), (-10, 28, 10, 2), (-10, 10, 2, 20)]
