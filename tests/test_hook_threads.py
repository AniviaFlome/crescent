import time

from crescent.hook.base import HookEvent
from crescent.hook.threads import ThreadRegistry, compute_signature, compute_thread_id


def test_thread_ids_and_signatures():
    id1 = compute_thread_id(100, "0x401000", 0x11, 0x22, "TextOutW")
    id2 = compute_thread_id(200, "0x401000", 0x11, 0x22, "TextOutW")
    assert id1 != id2
    sig1 = compute_signature("TextOutW", "HQ4@401000", 0x11, 0x22)
    sig2 = compute_signature("TextOutW", "HQ4@401000", 0x11, 0x22)
    assert sig1 == sig2


def test_immediate_mode_auto_selects_first_and_splits_callers():
    lines = []
    reg = ThreadRegistry(flush_ms=0, on_selected_line=lambda t, s: lines.append((t.name, s)))

    t1 = reg.offer(HookEvent(text="こんにちは", address="0x1000", ctx=0x1000, thread_name="il2cpp", pid=42))
    t2 = reg.offer(HookEvent(text="UI noise", address="0x2000", ctx=0x2000, thread_name="il2cpp", pid=42))
    assert t1.thread_id != t2.thread_id
    assert t1.selected is True
    assert t2.selected is False
    assert lines == [("il2cpp", "こんにちは")]

    # Switch selection to t2
    reg.select(t2.thread_id, multi=False)
    reg.offer(HookEvent(text="新しいセリフ", address="0x2000", ctx=0x2000, thread_name="il2cpp", pid=42))
    assert lines[-1] == ("il2cpp", "新しいセリフ")
    reg.close()


def test_multi_thread_selection_and_saved_signature_restore():
    lines = []
    reg = ThreadRegistry(flush_ms=0, on_selected_line=lambda t, s: lines.append((t.name, s)))
    sig_dialogue = compute_signature("TextOutW", "HS@401000", 0xAB, 0)
    reg.set_saved_signatures([sig_dialogue])

    # Unrelated UI thread arrives first -> must NOT be auto-selected
    t_ui = reg.offer(HookEvent(text="File", address="0x11", ctx=0x11, thread_name="DrawTextW", pid=9))
    assert t_ui.selected is False
    assert lines == []

    # Saved dialogue thread arrives -> auto-selected
    t_dlg = reg.offer(HookEvent(
        text="異議あり!", address="0x401000", ctx=0xAB, thread_name="TextOutW", hook_code="HS@401000", pid=9
    ))
    assert t_dlg.selected is True
    assert lines == [("TextOutW", "異議あり!")]

    # Multi-select adds speaker thread too
    t_spk = reg.offer(HookEvent(text="成歩堂", address="0x402000", ctx=0xCD, thread_name="Speaker", pid=9))
    reg.select(t_spk.thread_id, multi=True)
    assert len(reg.selected_threads()) == 2
    assert len(reg.selected_signatures()) == 2
    reg.close()


def test_coalescing_progressive_and_glyph_fragments():
    lines = []
    reg = ThreadRegistry(flush_ms=80, on_selected_line=lambda t, s: lines.append(s))
    try:
        # Typewriter progressive expansion
        for partial in ("あ", "あり", "ありが", "ありがとう"):
            reg.offer(HookEvent(text=partial, address="0x1", ctx=1, thread_name="dlg", pid=1))
        assert lines == []  # still buffered
        reg.flush_now()
        assert lines == ["ありがとう"]

        # Single-glyph fragment mode (e.g. FT_Load_Char) on the selected thread
        for ch in ("お", "は", "よ", "う"):
            reg.offer(HookEvent(text=ch, address="0x1", ctx=1, thread_name="dlg", pid=1, fragment=True))
        time.sleep(0.16)
        assert lines == ["ありがとう", "おはよう"]
    finally:
        reg.close()


def test_lru_eviction_keeps_selected_threads():
    reg = ThreadRegistry(flush_ms=0, max_threads=16)
    try:
        first = reg.offer(HookEvent(text="keep", address="0x0", ctx=0, thread_name="keep", pid=1))
        assert first.selected is True
        for i in range(1, 25):
            reg.offer(HookEvent(text=f"line {i}", address=hex(i), ctx=i, thread_name=f"t{i}", pid=1))
        threads = reg.threads()
        assert len(threads) == 16
        assert any(t.thread_id == first.thread_id and t.selected for t in threads)
    finally:
        reg.close()
