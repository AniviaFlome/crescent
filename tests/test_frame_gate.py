from crescent.frame_gate import FrameGate


def test_static_frame_ocrs_once():
    g = FrameGate(stable_ticks=2)
    calls = sum(1 for _ in range(100) if g.offer("h1"))
    assert calls == 1, "static screen must not re-OCR"


def test_new_frame_needs_settle():
    g = FrameGate(stable_ticks=2)
    assert g.offer("a") is False  # first sighting
    assert g.offer("a") is False  # stable=1 < 2
    assert g.offer("a") is True   # stable=2 -> OCR
    assert g.offer("a") is False  # same frame again -> no OCR
    assert g.offer("b") is False  # new frame, not settled
    assert g.offer("b") is False
    assert g.offer("b") is True


def test_typewriter_frames_do_not_thrash():
    g = FrameGate(stable_ticks=2)
    for i in range(20):
        assert g.offer(f"t{i}") is False
    assert g.offer("done") is False
    assert g.offer("done") is False
    assert g.offer("done") is True


def test_burst_cost_is_bounded():
    g = FrameGate(stable_ticks=1)
    hashes = ["x"] * 50 + ["y"] * 50
    assert sum(1 for h in hashes if g.offer(h)) == 2


def test_reset_allows_reocr():
    g = FrameGate(stable_ticks=1)
    assert g.offer("z") is False
    assert g.offer("z") is True
    assert g.offer("z") is False
    g.reset()
    assert g.offer("z") is False
    assert g.offer("z") is True
