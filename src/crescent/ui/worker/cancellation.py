"""Cooperative cancellation primitives for worker one-shot jobs."""
from __future__ import annotations

from pathlib import Path
from threading import Event, Lock


class _JobCancelled(Exception):
    """Internal signal: a queued one-shot job observed cancellation."""


class InputCancellation:
    """Serialize cancellation with the file job's final atomic replacement."""

    def __init__(self):
        self._event = Event()
        self._lock = Lock()
        self._committed = False

    def set(self) -> None:
        with self._lock:
            if not self._committed:
                self._event.set()

    def is_set(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout=None) -> bool:
        return self._event.wait(timeout)

    def commit_file(self, temporary: Path, destination: Path) -> bool:
        # Only the atomic rename holds the lock, never serialization or file
        # writes. If cancellation wins this lock, leave the destination intact.
        # Successful replacement is the commit point; cancellation after it
        # cannot revoke the completed file operation.
        with self._lock:
            if self._event.is_set():
                return False
            temporary.replace(destination)
            self._committed = True
            return True
