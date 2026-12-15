"""Text/file workflows use the real worker QThread with a network-free chain."""
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QThread, QTimer
from PySide6.QtTest import QTest


def wait_until(predicate, timeout=3.0):
    deadline = monotonic() + timeout
    while not predicate() and monotonic() < deadline:
        QTest.qWait(5)
    assert predicate(), "Timed out waiting for queued worker/controller signals"


class FakeChain:
    def __init__(self):
        self.calls = []
        self.started = Event()
        self.release = Event()
        self.release.set()
        self.mode = "ok"

    def translate(self, text, src, dst, context):
        import threading as _threading
        self.calls.append((text, src, dst, context, QThread.currentThread(),
                           _threading.current_thread().name))
        self.started.set()
        if not self.release.wait(3):
            raise RuntimeError("Test did not release blocked translator")
        if self.mode == "raise":
            raise RuntimeError("fake network error")
        if self.mode == "fail" or text == "bad":
            return SimpleNamespace(result=None, errors=["fake unavailable"])
        return SimpleNamespace(
            result=SimpleNamespace(text=f"{dst}:{text}", provider="fallback"), errors=[])


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    import crescent.ui.worker as worker_module
    from crescent.ui.controller import AppController

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    chain = FakeChain()

    class FakePipeline:
        def __init__(self, cfg, profile):
            self.chain = chain

        def warmup(self):
            pass

        def run(self, *args, **kwargs):
            pytest.fail("Text input must not run capture/OCR")

    monkeypatch.setattr(worker_module, "TranslationPipeline", FakePipeline)
    ctrl = AppController(headless=True)
    ctrl.cfg.dst_lang = "English"
    ctrl.settings.refresh()
    ctrl.processRequested.disconnect()
    yield ctrl, chain
    chain.release.set()
    ctrl.shutdown()
    qapp.processEvents()


@pytest.mark.parametrize("source", ["manual", "clipboard"])
def test_text_translation_is_async_and_presents_on_gui_thread(controller, monkeypatch, source):
    ctrl, chain = controller
    ctrl._context = ["previous"]
    chain.release.clear()
    gui_thread = QThread.currentThread()
    completion_threads = []
    ctrl.translationReady.connect(lambda: completion_threads.append(QThread.currentThread()))
    ui_ticks = []
    QTimer.singleShot(0, lambda: ui_ticks.append(True))
    if source == "clipboard":
        import crescent.textio.clipboard as clipboard_module
        monkeypatch.setattr(clipboard_module, "read_clipboard", lambda: "  Hello world  ")
        ctrl.readClipboard()
    else:
        ctrl._translate_text("  Hello world  ")
    assert ctrl.busy and ctrl.stage == "translate"
    wait_until(lambda: chain.started.is_set() and ui_ticks)
    assert not chain.release.is_set()
    assert ctrl.lastSrc == ""
    assert ctrl.historyModel.count == 0
    assert chain.calls[0][0] == "Hello world"
    assert chain.calls[0][3] == ["previous"]
    assert chain.calls[0][4] == ctrl._thread
    chain.release.set()
    wait_until(lambda: not ctrl.busy)
    assert ctrl.stage == "idle"
    assert ctrl.lastSrc == "Hello world"
    assert ctrl.lastDst == "English:Hello world"
    assert ctrl.lastProvider == "fallback"
    assert ctrl.lastSrcLang == "English"
    assert ctrl.historyModel.count == 1
    assert ctrl.history_model.entryAt(0).ocr_engine == source.replace("manual", "text")
    assert ctrl._context == ["previous", "Hello world"]
    assert ctrl._history_save_timer.isActive()
    assert completion_threads == [gui_thread]


@pytest.mark.parametrize("mode, message", [("fail", "All translators failed"),
                                            ("raise", "fake network error")])
def test_text_failure_clears_busy_without_history(controller, mode, message):
    ctrl, chain = controller
    chain.mode = mode
    errors = []
    ctrl.errorRaised.connect(lambda *args: errors.append(args))
    ctrl._translate_text("hello")
    wait_until(lambda: not ctrl.busy)
    assert ctrl.stage == "idle"
    assert message in ctrl.errorText
    assert errors[0][0] == "Translation failed"
    assert ctrl.historyModel.count == ctrl.contextCount == 0
    assert ctrl.lastSrc == ""
    chain.mode = "ok"
    ctrl._translate_text("retry")
    wait_until(lambda: not ctrl.busy)
    assert ctrl.errorText == ""
    assert ctrl.historyModel.count == 1


def test_busy_input_does_not_overlap_and_pending_ocr_resumes(controller):
    ctrl, chain = controller
    chain.release.clear()
    requested = []
    ctrl.processRequested.connect(lambda *args: requested.append(args))
    ctrl._translate_text("first")
    request_id = ctrl._request_id
    ctrl._translate_text("second")
    ctrl.translateFile("ignored.txt")
    assert ctrl._request_id == request_id
    ctrl.ocrOnce()
    assert ctrl._pending_once
    chain.release.set()
    wait_until(lambda: bool(requested))
    assert len(chain.calls) == 1
    assert ctrl.busy and ctrl.stage == "capture"
    assert not ctrl._pending_once
    assert ctrl.historyModel.count == 1
    ctrl._on_skipped(ctrl._request_id)


@pytest.mark.parametrize("action", ["pause", "settings", "profile"])
def test_obsolete_text_results_do_not_mutate_ui_history_or_new_request(controller, action):
    ctrl, chain = controller
    chain.release.clear()
    ctrl._translate_text("old")
    wait_until(chain.started.is_set)
    stale_id = ctrl._request_id
    if action == "pause":
        ctrl.pause()  # Also cancels one-shot input while continuous capture is off.
    elif action == "settings":
        ctrl.saveSettings()
    else:
        ctrl.createProfile("other")
    assert not ctrl.busy
    assert ctrl.stage == "idle"
    ctrl.ocrOnce()
    ctrl._on_input_result(stale_id, {"error": "old failure", "title": "Translation failed"})
    assert ctrl.busy
    chain.release.set()
    ctrl._on_input_result(stale_id, {"src": "old", "dst": "stale",
                                     "provider": "fallback", "engine": "text",
                                     "src_lang": "English"})
    assert ctrl.lastSrc == ctrl.errorText == ""
    assert ctrl.historyModel.count == ctrl.contextCount == 0
    assert ctrl.busy  # Stale input completion cannot finish the newer capture.
    ctrl._on_skipped(ctrl._request_id)


def test_input_configuration_and_context_are_snapshots(controller):
    ctrl, chain = controller
    ctrl.cfg.dst_lang = "French"
    ctrl._context = ["context at dispatch"]
    ctrl._translate_text("hello")
    ctrl.cfg.dst_lang = "German"
    ctrl.profile.dst_lang = "Spanish"
    ctrl._context.append("later")
    wait_until(lambda: not ctrl.busy)
    assert chain.calls[0][2:4] == ("French", ["context at dispatch"])
    assert ctrl.lastDst == "French:hello"


def test_file_translation_runs_read_network_and_write_on_worker(controller, tmp_path, monkeypatch):
    import crescent.textio.filetrans as file_module

    ctrl, chain = controller
    chain.release.clear()
    path = tmp_path / "dialogue.txt"
    path.write_text("hello\nworld\n", encoding="utf-8")
    read_threads, write_threads = [], []
    original_read, original_write = file_module.iter_file_texts, file_module.write_translated

    def read(path):
        read_threads.append(QThread.currentThread())
        return original_read(path)

    def write(path, pairs, **kwargs):
        write_threads.append(QThread.currentThread())
        return original_write(path, pairs, **kwargs)

    monkeypatch.setattr(file_module, "iter_file_texts", read)
    monkeypatch.setattr(file_module, "write_translated", write)
    messages = []
    ctrl.toastRequested.connect(messages.append)
    ctrl.translateFile(str(path))
    assert ctrl.busy and ctrl.stage == "translate"
    wait_until(chain.started.is_set)
    assert not (tmp_path / "luna_dialogue.txt").exists()
    chain.release.set()
    wait_until(lambda: not ctrl.busy)
    assert read_threads == write_threads == [ctrl._thread]
    # File lines are translated on bounded worker-pool threads, never the GUI thread.
    assert all(call[5].startswith("crescent-filetrans") for call in chain.calls)
    assert sorted(call[0] for call in chain.calls) == ["hello", "world"]
    assert (tmp_path / "luna_dialogue.txt").read_text() == "English:hello\nEnglish:world\n"
    assert ctrl.lastSrc == "hello"
    assert ctrl.lastDst == "English:hello"
    assert ctrl.lastProvider == "fallback"  # Actual winner, not first chain entry.
    assert ctrl.historyModel.count == ctrl.contextCount == 1
    assert ctrl.history_model.entryAt(0).ocr_engine == "file"
    assert messages[-1] == "Translated 2 lines → luna_dialogue.txt"


def test_file_keeps_original_lines_when_a_translation_fails(controller, tmp_path):
    ctrl, _ = controller
    path = tmp_path / "partial.txt"
    path.write_text("hello\nbad\nworld", encoding="utf-8")
    ctrl.translateFile(str(path))
    wait_until(lambda: not ctrl.busy)
    assert (tmp_path / "luna_partial.txt").read_text() == "English:hello\nbad\nEnglish:world"
    assert ctrl.historyModel.count == 1


@pytest.mark.parametrize("content", [None, ""])
def test_file_errors_clear_busy_and_do_not_add_history(controller, tmp_path, content):
    ctrl, _ = controller
    path = tmp_path / "input.txt"
    if content is not None:
        path.write_text(content)
    messages = []
    ctrl.toastRequested.connect(messages.append)
    ctrl.translateFile(str(path))
    wait_until(lambda: not ctrl.busy)
    assert ctrl.stage == "idle"
    assert ctrl.errorText
    assert messages[-1].startswith("File translation failed:")
    assert ctrl.historyModel.count == ctrl.contextCount == 0
    assert not (tmp_path / "luna_input.txt").exists()


@pytest.mark.parametrize("action", ["pause", "settings", "profile", "shutdown"])
def test_canceled_file_stops_before_next_line_and_output(controller, tmp_path, action):
    ctrl, chain = controller
    chain.release.clear()
    path = tmp_path / "canceled.txt"
    path.write_text("hello\nworld", encoding="utf-8")
    ctrl.translateFile(str(path))
    wait_until(chain.started.is_set)
    if action == "pause":
        ctrl.pause()
    elif action == "settings":
        ctrl.saveSettings()
    elif action == "profile":
        ctrl.createProfile("other")
    else:
        # Release the mock network call only after shutdown sets cancellation.
        cancel = ctrl._input_cancel

        def release_after_cancel():
            cancel.wait(3)
            chain.release.set()

        releaser = Thread(target=release_after_cancel)
        releaser.start()
        ctrl.shutdown()
        releaser.join(timeout=3)
        assert not releaser.is_alive()
    chain.release.set()
    if action != "shutdown":
        ctrl._translate_text("barrier")
        wait_until(lambda: not ctrl.busy)
        # Bounded file concurrency may have started 1-2 file lines before
        # cancellation; the barrier request must be the last call.
        assert len(chain.calls) >= 2
        assert chain.calls[-1][0] == "barrier"
        assert ctrl.lastSrc == "barrier"
        assert ctrl.historyModel.count == 1
    else:
        QTest.qWait(20)
        assert ctrl.lastSrc == ""
        assert ctrl.historyModel.count == 0
    assert not (tmp_path / "luna_canceled.txt").exists()


def test_ollama_models_property_notifies_with_models_changed(controller):
    ctrl, _ = controller
    prop = ctrl.metaObject().property(ctrl.metaObject().indexOfProperty("ollamaModels"))
    assert prop.notifySignal().name().data().decode() == "ollamaModelsChanged"
    notifications = []
    ctrl.ollamaModelsChanged.connect(lambda: notifications.append(ctrl.ollamaModels))
    ctrl._on_ollama_models(["qwen", "milmmt"])
    assert notifications == [["qwen", "milmmt"]]


def test_comparison_failure_uses_the_same_request_sequence_as_text(controller):
    ctrl, _ = controller
    ctrl.compareRequested.disconnect()
    ctrl._last_src = "compare me"
    ctrl._request_id = 50
    ctrl.compareAllProviders()
    assert ctrl._compare_id == ctrl._request_id == 51
    ctrl._on_failed(ctrl._compare_id, "comparison failed")
    assert not ctrl.busy
    assert ctrl.errorText == "comparison failed"
    old_id = ctrl._compare_id
    ctrl._translate_text("new text")
    ctrl._on_failed(old_id, "late comparison error")
    ctrl._on_compare(old_id, [{"provider": "old", "text": "old"}])
    assert ctrl.busy
    wait_until(lambda: not ctrl.busy)
    assert ctrl.lastSrc == "new text"
    assert ctrl.errorText == ""


def test_pending_capture_is_not_dispatched_after_reconfiguration(controller):
    ctrl, _ = controller
    ctrl.inputRequested.disconnect()
    dispatched = []
    ctrl.processRequested.connect(lambda *args: dispatched.append(args))
    ctrl._translate_text("hello")
    request_id = ctrl._request_id
    ctrl.ocrOnce()
    ctrl._on_input_result(request_id, {"src": "hello", "dst": "bonjour",
                                       "provider": "fallback", "engine": "text",
                                       "src_lang": "English"})
    ctrl.saveSettings()  # Invalidates the pending callback before the next UI turn.
    QTest.qWait(20)
    assert dispatched == []
    assert not ctrl.busy


def test_busy_hook_is_retried_instead_of_marked_as_translated(controller):
    ctrl, chain = controller
    ctrl._hook = SimpleNamespace(last_text="hook line")
    chain.release.clear()
    ctrl._translate_text("busy")
    ctrl._poll_hook()
    assert ctrl._hook_last_translated == ""
    chain.release.set()
    wait_until(lambda: not ctrl.busy)
    ctrl._poll_hook()
    wait_until(lambda: not ctrl.busy)
    assert [call[0] for call in chain.calls] == ["busy", "hook line"]
    assert ctrl._hook_last_translated == "hook line"
    assert ctrl.historyModel.count == 2


def test_canceled_queued_file_does_not_start_translation(controller, tmp_path):
    ctrl, chain = controller
    chain.release.clear()
    ctrl._translate_text("blocking")
    wait_until(chain.started.is_set)
    ctrl.saveSettings()
    path = tmp_path / "queued.txt"
    path.write_text("must not translate", encoding="utf-8")
    ctrl.translateFile(str(path))
    ctrl.pause()
    chain.release.set()
    ctrl._translate_text("barrier")
    wait_until(lambda: not ctrl.busy)
    assert [call[0] for call in chain.calls] == ["blocking", "barrier"]
    assert not (tmp_path / "luna_queued.txt").exists()
    assert ctrl.historyModel.count == 1


def test_shutdown_retains_blocked_worker_after_controller_destruction(controller, monkeypatch):
    import gc
    import weakref

    import shiboken6

    ctrl, chain = controller
    monkeypatch.setattr(ctrl, "_WORKER_SHUTDOWN_WAIT_MS", 10)
    chain.release.clear()
    ctrl._translate_text("still blocked")
    wait_until(chain.started.is_set)
    thread_ref, worker_ref = weakref.ref(ctrl._thread), weakref.ref(ctrl._worker)
    destroyed = []
    ctrl._thread.destroyed.connect(lambda: destroyed.append("thread"))
    ctrl._worker.destroyed.connect(lambda: destroyed.append("worker"))

    start = monotonic()
    ctrl.shutdown()
    assert monotonic() - start < 1
    assert not chain.release.is_set()
    assert ctrl._thread.isRunning()
    assert ctrl._thread.parent() is None
    # Exercise native QObject destruction, not just Python refcount changes.
    shiboken6.delete(ctrl)
    del ctrl._thread
    del ctrl._worker
    gc.collect()
    ticks = []
    QTimer.singleShot(0, lambda: ticks.append(True))
    wait_until(lambda: bool(ticks))
    QTest.qWait(30)  # Worker outlives the actual shutdown wait budget.
    assert shiboken6.isValid(thread_ref())
    assert shiboken6.isValid(worker_ref())
    assert thread_ref().isRunning()
    assert destroyed == []

    chain.release.set()
    wait_until(lambda: sorted(destroyed) == ["thread", "worker"])


@pytest.mark.parametrize("stage", ["write", "before_commit"])
def test_cancel_during_file_output_preserves_prior_file(controller, tmp_path, monkeypatch, stage):
    from contextlib import contextmanager

    import crescent.textio.filetrans as file_module
    from crescent.ui.worker import InputCancellation

    ctrl, _ = controller
    source = tmp_path / "dialogue.txt"
    destination = tmp_path / "luna_dialogue.txt"
    source.write_text("hello", encoding="utf-8")
    destination.write_bytes(b"previous complete translation")
    reached, release = Event(), Event()
    messages = []
    ctrl.toastRequested.connect(messages.append)
    original_temp = file_module.NamedTemporaryFile
    original_commit = InputCancellation.commit_file

    def gate():
        reached.set()
        assert release.wait(3), "Test did not release output writer"

    @contextmanager
    def stalled_temp(**kwargs):
        with original_temp(**kwargs) as f:
            def write(content):
                f.write(content)
                f.flush()
                gate()
            yield SimpleNamespace(name=f.name, write=write)

    def stalled_commit(self, temporary, target):
        gate()
        return original_commit(self, temporary, target)

    if stage == "write":
        monkeypatch.setattr(file_module, "NamedTemporaryFile", stalled_temp)
    else:
        monkeypatch.setattr(InputCancellation, "commit_file", stalled_commit)
    try:
        ctrl.translateFile(str(source))
        wait_until(reached.is_set)
        assert destination.read_bytes() == b"previous complete translation"
        ctrl.pause()
        assert destination.read_bytes() == b"previous complete translation"
        assert ctrl.historyModel.count == 0
        release.set()
        ctrl._translate_text("barrier")
        wait_until(lambda: not ctrl.busy)
        assert destination.read_bytes() == b"previous complete translation"
        assert not list(tmp_path.glob(".luna_dialogue.txt.*.tmp"))
        assert ctrl.lastSrc == "barrier"
        assert ctrl.historyModel.count == 1
        assert not any(message.startswith("Translated ") for message in messages)
    finally:
        release.set()


@pytest.mark.parametrize("stage", ["write", "close", "replace"])
@pytest.mark.parametrize("suffix", [".txt", ".json"])
def test_transactional_file_failure_preserves_prior_file(
        controller, tmp_path, monkeypatch, stage, suffix):
    from contextlib import contextmanager
    from pathlib import Path

    import crescent.textio.filetrans as file_module

    ctrl, _ = controller
    source = tmp_path / f"dialogue{suffix}"
    prefix = "ts_" if suffix == ".json" else "luna_"
    destination = tmp_path / f"{prefix}{source.name}"
    source.write_text('{"a": "hello"}' if suffix == ".json" else "hello", encoding="utf-8")
    destination.write_bytes(b"previous complete translation")
    original_temp, original_replace = file_module.NamedTemporaryFile, Path.replace

    @contextmanager
    def broken_temp(**kwargs):
        with original_temp(**kwargs) as f:
            if stage == "write":
                def broken_write(content):
                    f.write("partial")
                    f.flush()
                    raise OSError("mock write failure")
                yield SimpleNamespace(name=f.name, write=broken_write)
            else:
                yield f
                raise OSError("mock close failure")

    def broken_replace(self, target):
        if target == destination:
            raise OSError("mock replace failure")
        return original_replace(self, target)

    if stage == "replace":
        monkeypatch.setattr(Path, "replace", broken_replace)
    else:
        monkeypatch.setattr(file_module, "NamedTemporaryFile", broken_temp)
    ctrl.translateFile(str(source))
    wait_until(lambda: not ctrl.busy)
    assert f"mock {stage} failure" in ctrl.errorText
    assert destination.read_bytes() == b"previous complete translation"
    assert not list(tmp_path.glob(f".{destination.name}.*.tmp"))
    assert ctrl.historyModel.count == ctrl.contextCount == 0


def test_atomic_replacement_wins_over_concurrent_late_cancellation(controller, tmp_path, monkeypatch):
    from pathlib import Path

    ctrl, _ = controller
    source = tmp_path / "committed.txt"
    destination = tmp_path / "luna_committed.txt"
    source.write_text("hello", encoding="utf-8")
    destination.write_text("previous", encoding="utf-8")
    replaced, cancel_attempted = Event(), Event()
    original_replace = Path.replace

    def observed_replace(self, target):
        result = original_replace(self, target)
        if target == destination:
            replaced.set()
            assert cancel_attempted.wait(3), "Cancellation contender did not run"
        return result

    monkeypatch.setattr(Path, "replace", observed_replace)
    ctrl.translateFile(str(source))
    cancel = ctrl._input_cancel

    def cancel_after_replacement():
        if replaced.wait(3):
            cancel_attempted.set()
            cancel.set()  # Waits for the commit lock, then observes success.

    contender = Thread(target=cancel_after_replacement)
    contender.start()
    try:
        wait_until(lambda: not ctrl.busy)
        contender.join(timeout=3)
        assert not contender.is_alive()
        assert cancel_attempted.is_set()
        assert not cancel.is_set()
        assert destination.read_text() == "English:hello"
        assert not list(tmp_path.glob(".luna_committed.txt.*.tmp"))
        assert ctrl.lastSrc == "hello"
        assert ctrl.historyModel.count == 1
    finally:
        cancel_attempted.set()
        contender.join(timeout=3)


def test_self_test_clear_notifies_before_queued_results(controller):
    ctrl, _ = controller
    ctrl.selfTestRequested.disconnect()
    ctrl._self_test = {"capture": {"ok": True}}
    notifications = []
    ctrl.stateChanged.connect(lambda: notifications.append(dict(ctrl.selfTest)))
    ctrl.runSelfTest()
    assert notifications == [{}]
