"""Translation cache statistics and clearing helpers."""
from __future__ import annotations

import os
from pathlib import Path


def default_cache_dir() -> Path:
    return (Path(os.environ.get("XDG_CACHE_HOME")
                 or str(Path.home() / ".cache")) / "crescent")


def live_cache(pipeline):
    if pipeline is None:
        return None
    chain = getattr(pipeline, "chain", None)
    cache = getattr(chain, "cache", None)
    return cache


def cache_enabled_target(cfg, pipeline) -> bool:
    if cfg is not None:
        try:
            return bool(cfg.use_trans_cache)
        except Exception:
            pass
    chain = getattr(pipeline, "chain", None)
    return bool(getattr(chain, "use_cache", True))


def disk_cache_stats(base: Path) -> dict:
    from ...translate.cache import KEY_SCHEMA_VERSION, TranslationCache

    sqlite_path = base / "trans_cache.sqlite"
    disk_present = sqlite_path.exists()
    disk_entries = None
    disk_bytes = 0
    for path in (sqlite_path, Path(f"{sqlite_path}-wal"),
                 Path(f"{sqlite_path}-shm")):
        try:
            disk_bytes += path.stat().st_size
        except OSError:
            continue
    if disk_present:
        cache = None
        try:
            cache = TranslationCache(base)
            stats = cache.stats()
            disk_entries = stats.get("disk_entries")
            disk_present = bool(stats.get("disk_present"))
            disk_bytes = int(stats.get("disk_bytes", disk_bytes) or 0)
        except Exception:
            pass
        finally:
            if cache is not None:
                try:
                    cache.close()
                except Exception:
                    pass
    return {
        "memory_entries": 0,
        "memory_limit": 2000,
        "disk_entries": disk_entries,
        "disk_present": disk_present,
        "disk_bytes": disk_bytes,
        "hits": 0,
        "misses": 0,
        "schema_version": KEY_SCHEMA_VERSION,
    }


def cache_stats_snapshot(cfg, pipeline, *,
                         default_cache_dir_fn=default_cache_dir) -> dict:
    cache = live_cache(pipeline)
    if cache is not None:
        try:
            stats = dict(cache.stats())
        except Exception:
            stats = disk_cache_stats(default_cache_dir_fn())
        stats["enabled"] = True
        stats["available"] = True
        stats["status"] = "ready"
        return stats
    stats = disk_cache_stats(default_cache_dir_fn())
    enabled = cache_enabled_target(cfg, pipeline)
    stats["enabled"] = False
    stats["available"] = False
    stats["status"] = "unavailable" if enabled else "disabled"
    return stats


def cache_stats(cfg, pipeline, *,
                default_cache_dir_fn=default_cache_dir) -> dict:
    try:
        return cache_stats_snapshot(
            cfg, pipeline, default_cache_dir_fn=default_cache_dir_fn)
    except Exception as exc:
        return {
            "memory_entries": 0, "memory_limit": 2000,
            "disk_entries": None, "disk_present": False, "disk_bytes": 0,
            "hits": 0, "misses": 0, "schema_version": 0,
            "enabled": False, "available": False, "status": "error",
            "error": str(exc)[:160],
        }


def clear_cache(cfg, pipeline, *,
                default_cache_dir_fn=default_cache_dir) -> tuple[bool, str, dict]:
    try:
        cache = live_cache(pipeline)
        if cache is not None:
            cache.clear()
            return (
                True,
                "Translation cache cleared",
                cache_stats_snapshot(
                    cfg, pipeline, default_cache_dir_fn=default_cache_dir_fn),
            )
        base = default_cache_dir_fn()
        sqlite_path = base / "trans_cache.sqlite"
        if sqlite_path.exists():
            from ...translate.cache import TranslationCache
            disk_cache = TranslationCache(base)
            try:
                disk_cache.clear()
            finally:
                disk_cache.close()
            message = ("On-disk translation cache cleared"
                       if cache_enabled_target(cfg, pipeline)
                       else "Translation cache disabled — cleared on-disk cache")
            return (
                True,
                message,
                cache_stats_snapshot(
                    cfg, pipeline, default_cache_dir_fn=default_cache_dir_fn),
            )
        return (
            True,
            "Translation cache is disabled — nothing to clear",
            cache_stats_snapshot(
                cfg, pipeline, default_cache_dir_fn=default_cache_dir_fn),
        )
    except Exception as exc:
        return (
            False,
            f"Cache clear failed: {str(exc)[:160]}",
            cache_stats_snapshot(
                cfg, pipeline, default_cache_dir_fn=default_cache_dir_fn),
        )
