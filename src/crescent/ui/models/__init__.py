"""Qt models: history, profiles, provider chain."""
from __future__ import annotations

import time

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
    Slot,
)

from ...config import (
    _PROVIDER_OLLAMA_TYPES,
    _PROVIDER_OPENAI_TYPES,
    Profile,
    ProviderConfig,
    _parse_legacy_provider_name,
    normalize_provider_instances,
)
from ...history import History
from ..coalesce import CoalescedEmitter
from ._helpers import (
    _MONTHS,
    _ROOT,
    _clock,
    _provider_matches,
    format_history_time,
)
from .history import HistoryFilterModel, HistoryModel
from .hooks import HookThreadModel
from .profiles import ProfileListModel
from .providers import ProviderModel

__all__ = [
    "_MONTHS",
    "_PROVIDER_OLLAMA_TYPES",
    "_PROVIDER_OPENAI_TYPES",
    "_ROOT",
    "CoalescedEmitter",
    "History",
    "HistoryFilterModel",
    "HistoryModel",
    "HookThreadModel",
    "Profile",
    "ProfileListModel",
    "Property",
    "ProviderConfig",
    "ProviderModel",
    "QAbstractListModel",
    "QModelIndex",
    "QSortFilterProxyModel",
    "Qt",
    "Signal",
    "Slot",
    "_clock",
    "_parse_legacy_provider_name",
    "_provider_matches",
    "format_history_time",
    "normalize_provider_instances",
    "time",
]
