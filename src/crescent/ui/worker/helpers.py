"""Small shared helpers for the background worker package."""
from __future__ import annotations

import json
import time
import urllib.request
from threading import Thread

from ... import net


def _ms(t0: float) -> int:
    return max(0, int((time.perf_counter() - t0) * 1000))


def _get_json(url: str, timeout: float = 4.0) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with net.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_on_dedicated_thread(fn, name: str) -> None:
    """Run work off the pipeline QThread; inline without a Qt app."""
    from PySide6.QtCore import QCoreApplication
    if QCoreApplication.instance() is None:
        fn()
        return
    Thread(target=fn, name=name, daemon=True).start()
