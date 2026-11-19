import os
import subprocess
import time

from crescent.hook.proc_backend import ProcMemBackend, scan_process_memory


def test_scan_self():
    hits = scan_process_memory(os.getpid(), min_len=4, max_regions=50, max_hits=5)
    assert isinstance(hits, list)
    assert len(hits) > 0
    assert all(set(h.keys()) == {"text", "addr"} for h in hits)


def test_scan_missing_pid():
    import pytest
    with pytest.raises(RuntimeError):
        scan_process_memory(2**30)


def test_procmem_attach_poll_dedupe():
    got = []
    be = ProcMemBackend()
    assert be.available()
    st = be.attach(os.getpid(), got.append)
    assert st.attached and st.pid == os.getpid()
    evs = be.poll(max_hits=10)
    assert len(evs) == len(got) and len(evs) > 0
    be.poll(max_hits=10)  # live memory may yield new strings, but never repeats
    texts = [e.text for e in got]
    assert len(texts) == len(set(texts)), "procmem must not re-emit seen strings"
    be.detach()
    assert not be.status.attached


def test_procmem_poll_after_detach_raises():
    # detach() used to leave _poll_pid set, so poll() kept scanning (and
    # emitting) the supposedly detached process.
    import pytest

    be = ProcMemBackend()
    be.attach(os.getpid(), lambda e: None)
    be.detach()
    assert not be.status.attached
    with pytest.raises(RuntimeError):
        be.poll(max_hits=1)


def test_procmem_resolve_by_name():
    child = subprocess.Popen(["sleep", "60"])
    try:
        time.sleep(0.3)
        be = ProcMemBackend()
        resolved = be._resolve("sleep")
        with open(f"/proc/{resolved}/comm") as f:
            assert f.read().strip() == "sleep"
        evs = be.attach(child.pid, lambda e: None) and be.poll(max_hits=5)
        assert isinstance(evs, list)
    finally:
        child.terminate()
        be.detach()
