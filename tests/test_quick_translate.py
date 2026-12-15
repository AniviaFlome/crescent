"""Quick translate panel: text, clipboard, file, and image inputs."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from threading import Event, Lock
from time import monotonic
from types import SimpleNamespace
from typing import ClassVar

import pytest
from PIL import Image
from PySide6.QtCore import QUrl
from PySide6.QtTest import QTest

from crescent.config import AppConfig, Profile, Region
from crescent.pipeline import PipelineResult
from crescent.ui.worker import InputCancellation, PipelineWorker


def wait_until(predicate, timeout=4.0):
    deadline = monotonic() + timeout
    while not predicate() and monotonic() < deadline:
        QTest.qWait(5)
    assert predicate(), "Timed out waiting for quick translation state"


class FakeChain:
    def __init__(self):
        self.lock = Lock()
        self.calls: list[str] = []
        self.started = Event()
        self.release = Event()
        self.release.set()
        self.mode = "ok"
        self.delay = 0.0
        self.delays: dict[str, float] = {}
        self.active = 0
        self.max_active = 0
        self.translation_memory = None

    def translate(self, text, src, dst, context):
        with self.lock:
            self.calls.append(text)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        self.started.set()
        self.release.wait(4.0)
        delay = self.delays.get(text, self.delay)
        if delay:
            import time
            time.sleep(delay)
        with self.lock:
            self.active -= 1
        if self.mode == "fail" or text == "bad":
            return SimpleNamespace(result=None, errors=["fake unavailable"])
        return SimpleNamespace(
            result=SimpleNamespace(text=f"{dst}:{text}", provider="fallback"),
            errors=[])


class FakePipeline:
    instances: ClassVar[list] = []
    chain: ClassVar[FakeChain | None] = None

    def __init__(self, cfg, profile):
        self.cfg = cfg
        self.profile = profile
        self.chain = FakePipeline.chain
        self.oneshot_calls: list[dict] = []
        type(self).instances.append(self)

    def reconfigure(self, cfg, profile):
        self.cfg = cfg
        self.profile = profile
        return False

    def warmup(self):
        return True

    def run(self, *args, **kwargs):
        raise AssertionError("quick inputs must not run the live capture pipeline")

    def run_oneshot(self, png, context=None, *, capture_backend="image",
                    capture_ms=0, on_stage=None):
        import io
        if on_stage:
            on_stage("ocr")
        with Image.open(io.BytesIO(png)) as im:
            width, height = im.size
        self.oneshot_calls.append({
            "png": png,
            "context": list(context or []),
            "backend": capture_backend,
            "capture_ms": capture_ms,
        })
        return PipelineResult(
            src="Image line", dst="Görsel", provider="stub",
            detected_lang="English", ocr_engine="stubocr",
            confidence=0.77, boxes=[(1.0, 2.0, 30.0, 12.0)],
            capture_backend=capture_backend,
            capture_width=width, capture_height=height,
            timings={"ocr": 1, "translate": 1, "total": 2}, png=png)


class FakeOverlay:
    def __init__(self):
        self.shown: list[tuple] = []

    def show_text(self, src, dst, provider=""):
        self.shown.append((src, dst, provider))

    def show_blocks(self, src, dst, blocks, provider=""):
        self.shown.append((src, dst, provider))

    def show_error(self, src, message):
        self.shown.append((src, message, "err"))

    def hide(self):
        pass


class FakeClipboard:
    def __init__(self):
        self.writes: list[str] = []

    def setText(self, text):
        self.writes.append(text)


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    import crescent.ui.worker as worker_module
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    chain = FakeChain()
    FakePipeline.chain = chain
    FakePipeline.instances.clear()
    monkeypatch.setattr(worker_module, "TranslationPipeline", FakePipeline)
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    ctrl.cfg.src_lang = "English"
    ctrl.cfg.dst_lang = "Turkish"
    ctrl.cfg.auto_detect_lang = False
    ctrl.cfg.history_autosave = False
    ctrl.cfg.tts_auto_read = False
    ctrl.cfg.clipboard_auto_output = "off"
    yield ctrl, chain
    chain.release.set()
    ctrl.shutdown()
    qapp.processEvents()


def _png(path: Path, size=(120, 80)) -> Path:
    Image.new("RGB", size, (240, 240, 240)).save(path)
    return path


def _patch_clipboard(monkeypatch, text: str | None = None,
                     error: Exception | None = None):
    import crescent.textio.clipboard as clipboard_module

    def reader():
        if error is not None:
            raise error
        return text

    monkeypatch.setattr(clipboard_module, "read_clipboard", reader)


# -- QML contract / entry points ---------------------------------------------

def test_quick_translate_qml_contract_and_entry_points():
    from crescent.ui import controller as ctrl_mod

    qml_dir = Path(ctrl_mod.__file__).parent / "qml"
    panel_path = qml_dir / "components" / "QuickTranslatePanel.qml"
    assert panel_path.is_file()
    panel = panel_path.read_text(encoding="utf-8")
    main = (qml_dir / "Main.qml").read_text(encoding="utf-8")
    console = (qml_dir / "pages" / "ConsolePage.qml").read_text(encoding="utf-8")
    palette = (qml_dir / "components" / "CommandPalette.qml").read_text(
        encoding="utf-8")

    for name in (
        "quickTranslatePanel", "quickTranslateDialog", "quickTranslateInput",
        "quickTranslateSubmitButton", "quickTranslatePasteButton",
        "quickTranslateClipboardButton", "quickTranslateFileButton",
        "quickTranslateImageButton", "quickTranslateCancelButton",
        "quickTranslateProgressBar", "quickTranslateStatusText",
        "quickTranslateCountText", "quickTranslateErrorBanner",
        "quickTranslateClearButton", "quickTranslateCopyButton",
        "quickTranslateResultSrc", "quickTranslateResultDst",
        "quickTranslateResultProvider", "quickTranslateResultMessage",
        "quickTranslateCloseButton", "quickTranslateDropArea",
    ):
        assert f'objectName: "{name}"' in panel, name

    for call in (
        "App.quickTranslateText(", "App.quickTranslateClipboard()",
        "App.loadQuickTranslateClipboard()", "App.quickTranslateFileDialog()",
        "App.quickTranslateImageDialog()", "App.quickTranslateDroppedUrls(",
        "App.cancelQuickTranslate()", "App.clearQuickTranslateResult()",
        "App.clearQuickTranslateError()", "App.closeQuickTranslate()",
        "ProgressBar", "DropArea",
        "Accessible.name", "selectedText", "Ctrl+Enter",
    ):
        assert call in panel, call
    assert "visible: App.quickTranslateVisible" in panel
    assert "QuickTranslatePanel {" in main
    assert "enabled: !App.quickTranslateVisible" in main
    assert "App.openQuickTranslate()" in console
    assert "Quick translate…" in console
    assert "Quick translate" in palette
    assert "App.openQuickTranslate()" in palette

    meta = ctrl_mod.AppController.staticMetaObject
    slots = [bytes(meta.method(i).methodSignature()).decode()
             for i in range(meta.methodCount())]
    for name in (
        "openQuickTranslate", "closeQuickTranslate", "cancelQuickTranslate",
        "quickTranslateText", "quickTranslateClipboard",
        "loadQuickTranslateClipboard", "quickTranslateFile",
        "quickTranslateImage", "quickTranslateFileDialog",
        "quickTranslateImageDialog", "quickTranslateDroppedUrls",
        "clearQuickTranslateResult", "clearQuickTranslateError",
    ):
        assert any(s.startswith(f"{name}(") for s in slots), (name, slots)
    props = [str(meta.property(i).name())
             for i in range(meta.propertyOffset(), meta.propertyCount())]
    for prop in (
        "quickTranslateVisible", "quickTranslateBusy",
        "quickTranslateProgress", "quickTranslateCompleted",
        "quickTranslateTotal", "quickTranslateStatus",
        "quickTranslateError", "quickTranslateSrc", "quickTranslateDst",
        "quickTranslateProvider", "quickTranslateMessage",
    ):
        assert prop in props, prop


# -- typed/pasted text result flow -------------------------------------------

def test_quick_typed_text_flows_once_through_live_history_overlay_tts_clipboard(
        controller, monkeypatch):
    import crescent.ui.controller as ctrl_mod

    ctrl, _chain = controller
    overlay = FakeOverlay()
    ctrl.overlay = overlay
    spoken: list[str] = []
    monkeypatch.setattr(ctrl, "speakText", spoken.append)
    ctrl.cfg.tts_auto_read = True
    ctrl.cfg.tts_target = "translation"
    ctrl.cfg.clipboard_auto_output = "translation"
    ignored: list[str] = []
    monkeypatch.setattr(ctrl, "_ignore_clipboard_text", ignored.append)
    clip = FakeClipboard()
    monkeypatch.setattr(ctrl_mod.QGuiApplication, "clipboard", lambda: clip)
    ready: list[bool] = []
    ctrl.translationReady.connect(lambda: ready.append(True))

    ctrl.openQuickTranslate()
    assert ctrl.quickTranslateVisible
    assert not ctrl.quickTranslateBusy
    ctrl.quickTranslateText("  Hello world  ")
    assert ctrl.quickTranslateBusy
    assert ctrl.busy and ctrl.stage == "translate"
    assert ctrl.quickTranslateStatus
    wait_until(lambda: not ctrl.quickTranslateBusy)

    assert not ctrl.busy and ctrl.stage == "idle"
    assert ctrl.quickTranslateSrc == "Hello world"
    assert ctrl.quickTranslateDst == "Turkish:Hello world"
    assert ctrl.quickTranslateProvider == "fallback"
    assert ctrl.quickTranslateError == ""
    assert ctrl.lastSrc == "Hello world"
    assert ctrl.lastDst == "Turkish:Hello world"
    assert ctrl.lastProvider == "fallback"
    assert ctrl.historyModel.count == 1
    entry = ctrl.history_model.entryAt(0)
    assert entry.src == "Hello world"
    assert entry.dst == "Turkish:Hello world"
    assert entry.ocr_engine == "text"
    assert overlay.shown == [("Hello world", "Turkish:Hello world", "fallback")]
    assert spoken == ["Turkish:Hello world"]
    assert ignored == ["Turkish:Hello world"]
    assert clip.writes == ["Turkish:Hello world"]
    assert ready == [True]
    assert ctrl._context == ["Hello world"]

    ctrl.closeQuickTranslate()
    assert not ctrl.quickTranslateVisible
    assert ctrl.quickTranslateSrc == ctrl.quickTranslateDst == ""
    assert ctrl.quickTranslateError == ""


# -- clipboard input ----------------------------------------------------------

def test_quick_clipboard_load_and_translate(controller, monkeypatch):
    ctrl, _chain = controller
    _patch_clipboard(monkeypatch, "  Clipboard line  ")
    assert ctrl.loadQuickTranslateClipboard() == "Clipboard line"
    assert ctrl.quickTranslateError == ""
    spoken: list[str] = []
    monkeypatch.setattr(ctrl, "speakText", spoken.append)
    ctrl.cfg.tts_auto_read = True
    ctrl.quickTranslateClipboard()
    wait_until(lambda: not ctrl.quickTranslateBusy)
    assert ctrl.quickTranslateSrc == "Clipboard line"
    assert ctrl.quickTranslateDst == "Turkish:Clipboard line"
    assert ctrl.historyModel.count == 1
    assert ctrl.history_model.entryAt(0).ocr_engine == "clipboard"
    assert spoken == ["Turkish:Clipboard line"]

    # Empty clipboard shows a visible panel error and never queues a job.
    _patch_clipboard(monkeypatch, "   ")
    assert ctrl.loadQuickTranslateClipboard() == ""
    assert ctrl.quickTranslateError == "Clipboard is empty"
    ctrl.quickTranslateClipboard()
    assert ctrl.quickTranslateError == "Clipboard is empty"
    assert not ctrl.busy

    _patch_clipboard(monkeypatch, error=RuntimeError("no clipboard tool"))
    ctrl.quickTranslateClipboard()
    assert "Clipboard read failed" in ctrl.quickTranslateError
    assert not ctrl.busy


# -- routing of text / file / subtitle / image inputs ------------------------

def test_quick_job_routing_formats_and_profile_capture_state_untouched(
        controller, tmp_path, monkeypatch):
    ctrl, _chain = controller
    _patch_clipboard(monkeypatch, "from clipboard")
    profile_path = ctrl.profile.path()
    ctrl.profile.region = Region(11, 22, 333, 144)
    ctrl.profile.save()
    before_profile = profile_path.read_bytes()

    jobs: list[tuple[int, dict]] = []
    ctrl.inputRequested.disconnect()
    ctrl.inputRequested.connect(lambda rid, job: jobs.append((rid, job)))

    def queue_and_cancel(call):
        call()
        assert jobs, "job was not queued"
        rid, job = jobs[-1]
        assert job["quick_translate"] is True
        assert ctrl.quickTranslateBusy
        ctrl.cancelQuickTranslate()
        assert not ctrl.quickTranslateBusy and not ctrl.busy
        return rid, job

    _rid, job = queue_and_cancel(lambda: ctrl.quickTranslateText("typed"))
    assert job["text"] == "typed" and job["engine"] == "text"
    assert "path" not in job

    _rid, job = queue_and_cancel(ctrl.quickTranslateClipboard)
    assert job["text"] == "from clipboard" and job["engine"] == "clipboard"

    txt = tmp_path / "notes.txt"
    txt.write_text("a\nb\n", encoding="utf-8")
    _rid, job = queue_and_cancel(lambda: ctrl.quickTranslateFile(str(txt)))
    assert job["path"] == str(txt) and "kind" not in job

    for suffix, body in (
        (".md", "# Heading\nbody\n"),
        (".json", '{"a": "hello"}'),
        (".lrc", "[00:01.00]Hello\n"),
        (".srt", "1\n00:00:01,000 --> 00:00:02,000\nHello\n"),
        (".vtt", "WEBVTT\n\n00:01.000 --> 00:02.000\nHello\n"),
        (".ass", "[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hello\n"),
    ):
        path = tmp_path / f"sub{suffix}"
        path.write_text(body, encoding="utf-8")
        _rid, job = queue_and_cancel(
            lambda p=path: ctrl.quickTranslateDroppedUrls(
                [QUrl.fromLocalFile(str(p))]))
        assert job["path"] == str(path)

    img = _png(tmp_path / "shot.png")
    _rid, job = queue_and_cancel(
        lambda: ctrl.quickTranslateDroppedUrls([QUrl.fromLocalFile(str(img))]))
    assert job["kind"] == "image" and job["image_path"] == str(img)
    assert job["profile"]["region"] == asdict(ctrl.profile)["region"]

    # Opening/closing the panel and cancelling never mutate the active region.
    assert ctrl.profile.region.as_tuple() == (11, 22, 333, 144)
    assert profile_path.read_bytes() == before_profile

    # Unsupported drops surface a visible error instead of queueing.
    jobs.clear()
    bad = tmp_path / "notes.bin"
    bad.write_bytes(b"\x00\x01")
    ctrl.quickTranslateDroppedUrls([QUrl.fromLocalFile(str(bad))])
    assert not jobs
    assert "Drop an image" in ctrl.quickTranslateError
    ctrl.clearQuickTranslateError()
    assert ctrl.quickTranslateError == ""

    # Global drop handler also accepts Markdown and ASS subtitle files.
    global_jobs: list[tuple[int, dict]] = []
    ctrl.inputRequested.disconnect()
    ctrl.inputRequested.connect(
        lambda rid, job: global_jobs.append((rid, job)))
    md = tmp_path / "readme.md"
    md.write_text("# Title\n", encoding="utf-8")
    ctrl.handleDroppedUrls([QUrl.fromLocalFile(str(md))])
    assert global_jobs and global_jobs[-1][1]["path"] == str(md)
    ctrl.cancelQuickTranslate()  # inactive quick job: no-op
    ctrl._cancel_input()
    ctrl._request_id += 1
    ctrl._busy = False
    ctrl._stage = "idle"
    ctrl.stateChanged.emit()


# -- file progress and result flow -------------------------------------------

def test_quick_file_job_reports_real_progress_and_flows_result_once(
        controller, tmp_path, monkeypatch):
    import crescent.ui.controller as ctrl_mod

    ctrl, chain = controller
    chain.delays = {"line 1": 0.01, "line 2": 0.04,
                    "line 3": 0.07, "line 4": 0.10}
    path = tmp_path / "progress.txt"
    path.write_text("line 1\nline 2\nline 3\nline 4\n", encoding="utf-8")
    overlay = FakeOverlay()
    ctrl.overlay = overlay
    spoken: list[str] = []
    monkeypatch.setattr(ctrl, "speakText", spoken.append)
    ctrl.cfg.tts_auto_read = True
    ctrl.cfg.tts_target = "translation"
    ctrl.cfg.clipboard_auto_output = "translation"
    ignored: list[str] = []
    monkeypatch.setattr(ctrl, "_ignore_clipboard_text", ignored.append)
    clip = FakeClipboard()
    monkeypatch.setattr(ctrl_mod.QGuiApplication, "clipboard", lambda: clip)

    snapshots: list[tuple[int, int, str]] = []

    def record():
        progress = ctrl.quickTranslateProgress
        snapshots.append((progress.get("completed", 0),
                          progress.get("total", 0),
                          progress.get("stage", "")))

    ctrl.stateChanged.connect(record)
    ctrl.quickTranslateFile(str(path))
    assert ctrl.quickTranslateError == ""
    assert ctrl.quickTranslateBusy
    assert ctrl.quickTranslateStatus.startswith("Translating progress.txt")
    wait_until(lambda: not ctrl.quickTranslateBusy)

    assert ctrl.quickTranslateError == ""
    assert ctrl.quickTranslateTotal == 4
    assert ctrl.quickTranslateCompleted == 4
    assert ctrl.quickTranslateProgress["stage"] == "done"
    assert ctrl.quickTranslateProgress["indeterminate"] is False
    assert ctrl.quickTranslateStatus == "Translated 4 lines → luna_progress.txt"
    assert ctrl.quickTranslateMessage == "Translated 4 lines → luna_progress.txt"
    assert ctrl.quickTranslateSrc == "line 1"
    assert ctrl.quickTranslateDst == "Turkish:line 1"
    assert any(stage == "writing" for _done, _total, stage in snapshots)
    assert any(total == 4 and 0 < completed < 4
               for completed, total, _stage in snapshots)
    assert (tmp_path / "luna_progress.txt").read_text(encoding="utf-8") == (
        "Turkish:line 1\nTurkish:line 2\nTurkish:line 3\nTurkish:line 4\n")
    # File result flows through the shared publication path exactly once.
    assert ctrl.lastSrc == "line 1" and ctrl.lastDst == "Turkish:line 1"
    assert ctrl.historyModel.count == 1
    assert ctrl.history_model.entryAt(0).ocr_engine == "file"
    assert overlay.shown == [("line 1", "Turkish:line 1", "fallback")]
    assert spoken == ["Turkish:line 1"]
    assert ignored == ["Turkish:line 1"]
    assert clip.writes == ["Turkish:line 1"]


def test_worker_file_progress_signal_reports_counts(tmp_path):
    chain = FakeChain()
    path = tmp_path / "worker.txt"
    path.write_text("one\ntwo\nthree\n", encoding="utf-8")
    cfg = AppConfig(src_lang="English", dst_lang="Turkish",
                    auto_detect_lang=False)
    profile = Profile(name="default", region=Region(1, 2, 30, 40))
    worker = PipelineWorker(wayland=False)
    worker.pipeline = SimpleNamespace(chain=chain)
    results: list[tuple[int, dict]] = []
    progress: list[dict] = []
    worker.inputReady.connect(lambda rid, res: results.append((rid, res)))
    worker.inputProgress.connect(
        lambda rid, item: progress.append((rid, dict(item))))
    job = {
        "path": str(path),
        "cfg": asdict(cfg),
        "profile": asdict(profile),
        "context": [],
        "cancel": InputCancellation(),
        "translation_memory_path": "",
    }
    worker.translateInput(77, job)
    assert results and results[0][0] == 77
    assert results[0][1]["message"].startswith("Translated 3 lines")
    assert all(rid == 77 for rid, _item in progress)
    counts = [(item["completed"], item["total"]) for _rid, item in progress]
    assert (0, 3) in counts
    assert (3, 3) in counts
    assert any(0 < done < 3 for done, total in counts if total == 3)
    stages = [item["stage"] for _rid, item in progress]
    assert "translating" in stages and "writing" in stages and "done" in stages
    assert profile.region.as_tuple() == (1, 2, 30, 40)
    assert (tmp_path / "luna_worker.txt").exists()


# -- image input through one-shot OCR path -----------------------------------

def test_quick_image_job_routes_one_shot_and_preserves_profile(
        controller, tmp_path, monkeypatch):
    ctrl, _chain = controller
    img = _png(tmp_path / "dialog.png")
    profile_path = ctrl.profile.path()
    ctrl.profile.region = Region(5, 6, 70, 80)
    ctrl.profile.save()
    before = profile_path.read_bytes()
    overlay = FakeOverlay()
    ctrl.overlay = overlay
    spoken: list[str] = []
    monkeypatch.setattr(ctrl, "speakText", spoken.append)
    ctrl.cfg.tts_auto_read = True

    ctrl.quickTranslateImage(str(img))
    assert ctrl.quickTranslateBusy
    assert ctrl.quickTranslateStatus == "Recognizing image…"
    wait_until(lambda: not ctrl.quickTranslateBusy)

    assert ctrl.quickTranslateError == ""
    assert ctrl.quickTranslateSrc == "Image line"
    assert ctrl.quickTranslateDst == "Görsel"
    assert ctrl.quickTranslateProvider == "stub"
    assert ctrl.lastSrc == "Image line" and ctrl.lastDst == "Görsel"
    assert ctrl.historyModel.count == 1
    assert ctrl.history_model.entryAt(0).ocr_engine == "stubocr"
    assert overlay.shown == [("Image line", "Görsel", "stub")]
    assert spoken == ["Görsel"]
    pipe = FakePipeline.instances[-1]
    assert pipe.oneshot_calls and pipe.oneshot_calls[-1]["backend"] == "image"
    assert ctrl.profile.region.as_tuple() == (5, 6, 70, 80)
    assert profile_path.read_bytes() == before

    # Corrupt image shows a visible panel error and writes no history.
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    ctrl.quickTranslateImage(str(bad))
    wait_until(lambda: not ctrl.quickTranslateBusy)
    assert ctrl.quickTranslateError
    assert "Unsupported or corrupt image" in ctrl.quickTranslateError
    assert ctrl.quickTranslateStatus == "Failed"
    assert ctrl.historyModel.count == 1
    assert ctrl.profile.region.as_tuple() == (5, 6, 70, 80)


# -- cancel / atomic output / clear on new job or close -----------------------

def test_quick_cancel_stops_queued_lines_and_preserves_existing_output(
        controller, tmp_path):
    ctrl, chain = controller
    chain.release.clear()
    path = tmp_path / "canceled.txt"
    path.write_text("\n".join(f"line {i}" for i in range(6)) + "\n",
                    encoding="utf-8")
    destination = tmp_path / "luna_canceled.txt"
    destination.write_bytes(b"previous complete translation")
    ctrl.profile.region = Region(3, 4, 50, 60)
    ctrl.profile.save()
    profile_path = ctrl.profile.path()
    before_profile = profile_path.read_bytes()

    # Old visible error is cleared when a new job starts.
    ctrl.quickTranslateText("")
    assert ctrl.quickTranslateError == "Enter some text to translate"
    ctrl.quickTranslateFile(str(path))
    assert ctrl.quickTranslateError == ""
    assert ctrl.quickTranslateSrc == ctrl.quickTranslateDst == ""
    wait_until(lambda: len(chain.calls) >= 4)
    wait_until(lambda: ctrl.quickTranslateTotal == 6)
    old_id = ctrl._request_id
    assert ctrl.quickTranslateBusy
    assert ctrl.quickTranslateCompleted == 0
    assert "canceled.txt" in ctrl.quickTranslateStatus

    ctrl.cancelQuickTranslate()
    assert not ctrl.quickTranslateBusy
    assert not ctrl.busy and ctrl.stage == "idle"
    assert ctrl._request_id != old_id
    assert ctrl.quickTranslateStatus == "Cancelled"
    assert ctrl.quickTranslateProgress["stage"] == "cancelled"
    assert ctrl.quickTranslateTotal == 0
    assert ctrl.quickTranslateError == ""

    # Late progress/result events for the canceled request are ignored.
    ctrl._on_input_progress(old_id, {"completed": 3, "total": 6,
                                     "stage": "translating"})
    assert ctrl.quickTranslateTotal == 0
    assert ctrl.quickTranslateStatus == "Cancelled"
    ctrl._on_input_result(old_id, {
        "src": "stale", "dst": "stale", "provider": "x",
        "engine": "file", "src_lang": "English"})
    assert ctrl.lastSrc == "" and ctrl.historyModel.count == 0

    chain.release.set()
    # Barrier request proves the worker slot is free and the canceled job has
    # stopped launching queued lines.
    ctrl.quickTranslateText("barrier")
    wait_until(lambda: not ctrl.quickTranslateBusy)
    assert ctrl.lastSrc == "barrier"
    assert chain.calls[-1] == "barrier"
    started_file_lines = [c for c in chain.calls[:-1] if c.startswith("line ")]
    assert len(started_file_lines) == 4
    assert destination.read_bytes() == b"previous complete translation"
    assert not list(tmp_path.glob(".luna_canceled.txt.*.tmp"))
    assert ctrl.historyModel.count == 1
    assert ctrl.profile.region.as_tuple() == (3, 4, 50, 60)
    assert profile_path.read_bytes() == before_profile

    # Closing the panel with an active job cancels it and clears state.
    chain.release.clear()
    ctrl.openQuickTranslate()
    ctrl.quickTranslateFile(str(path))
    wait_until(lambda: len(chain.calls) >= 4)
    ctrl.closeQuickTranslate()
    assert not ctrl.quickTranslateVisible
    assert not ctrl.quickTranslateBusy
    assert not ctrl.busy
    assert ctrl.quickTranslateStatus == ""
    assert ctrl.quickTranslateError == ""
    assert ctrl.quickTranslateProgress["stage"] == "idle"
    assert ctrl.quickTranslateTotal == 0
    chain.release.set()
    ctrl.quickTranslateText("after-close")
    wait_until(lambda: not ctrl.quickTranslateBusy)
    assert ctrl.lastSrc == "after-close"
    assert destination.read_bytes() == b"previous complete translation"


# -- errors, guards, stale/shutdown, and normal capture coexistence -----------

def test_quick_error_display_and_recovery(controller):
    ctrl, chain = controller
    errors: list[tuple[str, str]] = []
    toasts: list[str] = []
    ctrl.errorRaised.connect(lambda title, msg: errors.append((title, msg)))
    ctrl.toastRequested.connect(toasts.append)
    chain.mode = "fail"
    ctrl.quickTranslateText("hello")
    wait_until(lambda: not ctrl.quickTranslateBusy)
    assert "All translators failed" in ctrl.quickTranslateError
    assert ctrl.quickTranslateStatus == "Failed"
    assert ctrl.quickTranslateProgress["stage"] == "error"
    assert ctrl.quickTranslateProgress["indeterminate"] is False
    assert errors and errors[-1][0] == "Translation failed"
    assert any("Translation failed" in t for t in toasts)
    assert ctrl.lastSrc == "" and ctrl.historyModel.count == 0

    chain.mode = "ok"
    ctrl.quickTranslateText("hello again")
    assert ctrl.quickTranslateError == ""
    assert ctrl.quickTranslateSrc == ctrl.quickTranslateDst == ""
    wait_until(lambda: not ctrl.quickTranslateBusy)
    assert ctrl.quickTranslateError == ""
    assert ctrl.lastSrc == "hello again"
    assert ctrl.historyModel.count == 1


def test_quick_guards_stale_shutdown_and_pending_capture(
        controller, monkeypatch):
    ctrl, chain = controller
    profile_path = ctrl.profile.path()
    ctrl.profile.region = Region(9, 8, 200, 100)
    ctrl.profile.save()
    before_profile = profile_path.read_bytes()

    # A normal capture requested while a quick job is busy is deferred, then
    # dispatched with a fresh request id; quick completion must not finish it.
    capture_requests: list[tuple] = []
    ctrl.processRequested.connect(
        lambda rid, frame, context, force:
        capture_requests.append((rid, frame, context, force)))
    chain.release.clear()
    ctrl.quickTranslateText("quick first")
    wait_until(chain.started.is_set)
    quick_id = ctrl._request_id
    ctrl.ocrOnce()
    assert ctrl._pending_once
    chain.release.set()
    wait_until(lambda: bool(capture_requests))
    capture_id = capture_requests[-1][0]
    assert capture_id != quick_id and capture_id == ctrl._request_id
    assert ctrl.busy and ctrl.stage == "capture"
    assert ctrl.lastSrc == "quick first"
    assert ctrl.historyModel.count == 1
    ctrl._on_skipped(capture_id)
    assert not ctrl.busy

    # Stale progress/result after a configuration cancel is ignored.
    chain.release.clear()
    ctrl.quickTranslateText("old quick")
    wait_until(chain.started.is_set)
    old_id = ctrl._request_id
    ctrl.saveSettings()
    assert not ctrl.quickTranslateBusy and not ctrl.busy
    assert ctrl.quickTranslateStatus == "Cancelled"
    ctrl._on_input_progress(old_id, {"completed": 1, "total": 2,
                                     "stage": "translating"})
    assert ctrl.quickTranslateTotal == 0
    ctrl._on_input_result(old_id, {
        "src": "old", "dst": "stale", "provider": "x",
        "engine": "text", "src_lang": "English"})
    assert ctrl.lastSrc == "quick first"
    assert ctrl.historyModel.count == 1
    chain.release.set()
    ctrl.quickTranslateText("after settings")
    wait_until(lambda: not ctrl.quickTranslateBusy)
    assert ctrl.lastSrc == "after settings"

    # Shutdown cancels the active quick job and drops late signals.
    chain.release.clear()
    ctrl.quickTranslateText("shutdown line")
    wait_until(chain.started.is_set)
    shutdown_id = ctrl._request_id
    ctrl.shutdown()
    assert not ctrl.quickTranslateBusy
    assert not ctrl.quickTranslateVisible
    assert ctrl.quickTranslateStatus == ""
    assert not ctrl.busy and ctrl.stage == "idle"
    chain.release.set()
    ctrl._on_input_progress(shutdown_id, {"completed": 1, "total": 1,
                                          "stage": "done"})
    ctrl._on_input_result(shutdown_id, {
        "src": "late", "dst": "late", "provider": "x",
        "engine": "text", "src_lang": "English"})
    assert ctrl.quickTranslateDst == ""
    assert ctrl.lastSrc == "after settings"
    assert ctrl.historyModel.count == 2
    assert ctrl.profile.region.as_tuple() == (9, 8, 200, 100)
    assert profile_path.read_bytes() == before_profile
