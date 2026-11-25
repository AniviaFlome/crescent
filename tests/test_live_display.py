"""Live display: pause clears, no refocus re-show while paused, OCR boxes flow."""
from crescent.config import AppConfig
from crescent.pipeline import PipelineResult


def _controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    return ctrl


def test_pause_clears_live_display(qapp, tmp_path, monkeypatch):
    ctrl = _controller(qapp, tmp_path, monkeypatch)
    try:
        hidden = []
        ctrl.overlay = _FakeOverlay(hidden)
        ctrl._running = True
        ctrl.history_model.add("src1", "dst1", "google", "rapid")
        ctrl._last_src, ctrl._last_dst, ctrl._last_provider = "s", "d", "google"
        ctrl._ocr_boxes = [{"x": 1, "y": 2, "w": 3, "h": 4}]
        ctrl._error_text = "boom"
        assert ctrl.recent_history.rowCount() == 1
        ctrl.pause()
        assert ctrl._running is False
        assert ctrl._last_src == "" and ctrl._last_dst == "" and ctrl._last_provider == ""
        assert ctrl._ocr_boxes == []
        assert ctrl._error_text == ""
        assert ctrl.recent_history.rowCount() == 0
        assert hidden == ["hide"]  # overlay hidden on pause
        # Full history is untouched — only the session display is cleared.
        assert ctrl.history_model.rowCount() == 1
    finally:
        ctrl.shutdown()


def test_refocus_does_not_reshow_overlay_while_paused(qapp, tmp_path, monkeypatch):
    ctrl = _controller(qapp, tmp_path, monkeypatch)
    try:
        shown = []
        ctrl.overlay = _FakeOverlay(shown, record_show=True)
        ctrl.cfg.overlay_hide_on_blur = True
        ctrl._shown = ("s", "d", "google")
        ctrl._overlay_visible = False
        ctrl._running = False  # paused: offscreen has no focused window
        ctrl._on_focus_window(None)
        assert shown == [], "overlay must stay hidden while paused"
        ctrl._running = True
        ctrl._on_focus_window(None)
        assert shown == [("s", "d", "google")]
    finally:
        ctrl.shutdown()


def test_on_result_coerces_tuple_and_dict_boxes(qapp, tmp_path, monkeypatch):
    ctrl = _controller(qapp, tmp_path, monkeypatch)
    try:
        ctrl.overlay = _FakeOverlay([])
        ctrl._request_id += 1
        rid = ctrl._request_id
        res = PipelineResult(
            src="text", dst="translation", provider="google",
            ocr_engine="rapid", confidence=0.9,
            boxes=[(1, 2, 30, 12), {"x": 5, "y": 6, "w": 7, "h": 8},
                   "junk", (1, 2), None],
            capture_backend="grim", capture_width=100, capture_height=50,
            timings={"total": 10}, png=b"fakepng")
        ctrl._on_result(rid, res)
        assert ctrl._ocr_boxes == [
            {"x": 1.0, "y": 2.0, "w": 30.0, "h": 12.0,
             "text": "text", "score": 0.9},
            {"x": 5.0, "y": 6.0, "w": 7.0, "h": 8.0,
             "text": "text", "score": 0.9},
        ]
    finally:
        ctrl.shutdown()


def test_live_view_settings_defaults():
    cfg = AppConfig()
    assert cfg.live_translation_pt == 24
    assert cfg.live_src_pt == 15
    assert cfg.live_show_source is True
    assert cfg.live_show_meta is True
    assert cfg.live_show_preview is True
    assert cfg.live_show_pipeline is True


class _FakeOverlay:
    def __init__(self, log, record_show=False):
        self._log = log
        self._record_show = record_show

    def hide(self):
        self._log.append("hide")

    def show_text(self, src, dst, provider=""):
        if self._record_show:
            self._log.append((src, dst, provider))


def test_capture_image_decoded_only_where_the_preview_is_visible(
        qapp, tmp_path, monkeypatch):
    """The Live page no longer shows screenshots; only the Profiles preview
    (or a paused capture) should pay the GUI-thread PNG decode."""
    import io

    from PIL import Image

    ctrl = _controller(qapp, tmp_path, monkeypatch)
    try:
        buf = io.BytesIO()
        Image.new("RGB", (8, 6), (1, 2, 3)).save(buf, format="PNG")
        png = buf.getvalue()

        def result():
            return PipelineResult(src="s", dst="d", provider="g",
                                  capture_width=8, capture_height=6, png=png)

        ctrl._running = True
        ctrl.setCurrentPage(0)
        before = ctrl.lastCaptureRevision
        ctrl._on_result(ctrl._request_id, result())
        assert ctrl.lastCaptureRevision == before, \
            "no decode while the Live page runs"
        assert ctrl.captureWidth == 0

        ctrl.setCurrentPage(1)  # Profiles: flushes the pending capture lazily
        assert ctrl.lastCaptureRevision == before + 1
        assert (ctrl.captureWidth, ctrl.captureHeight) == (8, 6)
        ctrl._on_result(ctrl._request_id, result())
        assert ctrl.lastCaptureRevision == before + 2
        assert (ctrl.captureWidth, ctrl.captureHeight) == (8, 6)

        ctrl._running = False
        ctrl.setCurrentPage(0)
        ctrl._on_result(ctrl._request_id, result())
        assert ctrl.lastCaptureRevision == before + 3, \
            "paused captures stay preview-able"
    finally:
        ctrl.shutdown()
