"""Shared helpers for Qt models (time formatting and provider filters)."""
from __future__ import annotations

import time

from PySide6.QtCore import QModelIndex

# Shared invalid index for Qt override defaults (B008: a function call in
# a default argument is evaluated at import time — an invalid QModelIndex
# is a stateless value, so sharing the singleton is safe).
_ROOT = QModelIndex()


# English month names: the UI is English, but strftime follows LC_TIME,
# which PyGObject's gi import sets from the environment.
_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


def _clock(lt: time.struct_time) -> str:
    return f"{lt.tm_hour:02d}:{lt.tm_min:02d}"


def format_history_time(t: float, now: float | None = None) -> str:
    """HH:MM today, 'Mon DD, HH:MM' this year, else full date."""
    try:
        lt = time.localtime(t)
        now_lt = time.localtime(now) if now is not None else time.localtime()
        if lt.tm_year == now_lt.tm_year and lt.tm_yday == now_lt.tm_yday:
            return _clock(lt)
        if lt.tm_year == now_lt.tm_year:
            return f"{_MONTHS[lt.tm_mon - 1]} {lt.tm_mday:02d}, {_clock(lt)}"
        return f"{lt.tm_year:04d}-{lt.tm_mon:02d}-{lt.tm_mday:02d} {_clock(lt)}"
    except Exception:
        try:
            return _clock(time.localtime(t))
        except Exception:
            return ""


def _provider_matches(entry_provider: str, wanted: str) -> bool:
    """Match configured chain names to stored provider labels."""
    if wanted == "all":
        return True
    ep = (entry_provider or "").lower()
    w = wanted.lower()
    return ep == w or ep.startswith((w + ":", w + "-"))
