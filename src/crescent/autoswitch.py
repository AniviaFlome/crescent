"""Pure helpers for profile auto-switch process matching.

Kept separate from Qt/controller code so matching rules (basename/case
insensitive exe matches, no PID matching, deterministic profile priority) are
easy to test and safe to call from a background scan result.
"""
from __future__ import annotations

from dataclasses import dataclass


def _field(proc, key: str, default=""):
    if isinstance(proc, dict):
        return proc.get(key, default)
    return getattr(proc, key, default)


def basename_any(value: str) -> str:
    """Return a casefolded basename for POSIX or Windows paths."""
    text = str(value or "").strip().strip('"').strip("'")
    if not text:
        return ""
    text = text.replace("\\", "/").rstrip("/")
    if "/" in text:
        text = text.rsplit("/", 1)[-1]
    return text.strip().casefold()


def normalize_game_exe(value: str) -> str:
    """Normalize a profile game_exe value for basename matching.

    Pure numeric values are treated as PIDs for the manual Attach action and
    deliberately ignored by the watcher: PIDs are ephemeral and can belong to
    another process by the time the next poll runs.
    """
    raw = str(value or "").strip().strip('"').strip("'")
    if not raw or raw.isdigit():
        return ""
    return basename_any(raw)


def process_identifiers(proc) -> set[str]:
    """Return casefolded basename identifiers for a process."""
    names: set[str] = set()
    for key in ("name", "exe_path"):
        base = basename_any(_field(proc, key, ""))
        if base:
            names.add(base)
    cmdline = str(_field(proc, "cmdline", "") or "")
    if cmdline:
        parts = [p.strip().strip('"').strip("'") for p in cmdline.split()]
        for index, token in enumerate(parts):
            if not token:
                continue
            base = basename_any(token)
            if not base:
                continue
            if index == 0 or base.endswith(".exe"):
                names.add(base)
    return names


def _exe_matches(needle: str, proc_names: set[str]) -> bool:
    if not needle:
        return False
    needle_stem = needle.removesuffix(".exe")
    for candidate in proc_names:
        if candidate == needle:
            return True
        cand_stem = candidate.removesuffix(".exe")
        if cand_stem == needle_stem:
            return True
    return False


@dataclass(frozen=True)
class AutoSwitchMatch:
    profile: str
    process_names: tuple[str, ...]
    process_pids: tuple[int, ...]

    @property
    def signature(self) -> tuple:
        return (self.profile, self.process_names, self.process_pids)


def match_profiles(
    ordered_exe_by_profile: list[tuple[str, str]],
    processes,
) -> list[AutoSwitchMatch]:
    """Return matches in profile priority order.

    ``ordered_exe_by_profile`` is a list of ``(profile_name, game_exe)`` in
    the user's profile order. Each process contributes at most once to the
    first matching profile; processes are matched by basename/case only.
    """
    proc_list = list(processes or [])
    matches: list[AutoSwitchMatch] = []
    for profile_name, game_exe in ordered_exe_by_profile:
        needle = normalize_game_exe(game_exe)
        if not needle:
            continue
        matched_names: list[str] = []
        matched_pids: list[int] = []
        for proc in proc_list:
            names = process_identifiers(proc)
            if not _exe_matches(needle, names):
                continue
            name = basename_any(_field(proc, "name", "")) or next(
                iter(sorted(names)), "")
            if name:
                matched_names.append(name)
            try:
                pid = int(_field(proc, "pid", 0) or 0)
            except (TypeError, ValueError):
                pid = 0
            matched_pids.append(pid)
        if matched_names or matched_pids:
            matches.append(AutoSwitchMatch(
                profile=str(profile_name),
                process_names=tuple(sorted(set(matched_names))),
                process_pids=tuple(sorted(set(matched_pids))),
            ))
    return matches


__all__ = [
    "AutoSwitchMatch",
    "basename_any",
    "match_profiles",
    "normalize_game_exe",
    "process_identifiers",
]
