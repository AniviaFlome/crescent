"""Piper voice download/import/remove manager and snapshot helpers."""
from __future__ import annotations

import os
import shutil
import tempfile
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ._compat import resolve_root_symbol
from ._constants import (
    _MAX_CONFIG_BYTES,
    _MAX_DOWNLOAD_BYTES,
    DEFAULT_PIPER_BASE_URL,
    PIPER_MISSING_MESSAGE,
    PiperVoiceCancelled,
    PiperVoiceError,
)
from .discovery import (
    _custom_piper_dirs,
    _piper_entry,
    _piper_language_from_name,
    _scan_piper_dirs,
    piper_available,
    piper_cache_dir,
    piper_voices_dir,
)
from .download import (
    _check_cancel,
    _claim_download,
    _decode_error,
    _download_bytes_from_url,
    _hash_file,
    _is_download_active,
    _release_download,
    _report_progress,
    _validate_json_config,
    normalize_piper_voice_id,
    piper_voice_urls,
    voice_id_from_url,
)


class PiperVoiceManager:
    """Download, import, list and remove Piper voices in an XDG data dir."""

    def __init__(
        self,
        data_dir_path: str | Path | None = None,
        cache_dir_path: str | Path | None = None,
        *,
        base_url: str = "",
        fetch: Callable | None = None,
        timeout: float = 30.0,
        max_bytes: int = _MAX_DOWNLOAD_BYTES,
    ):
        self._data_dir = Path(data_dir_path).expanduser() \
            if data_dir_path is not None else None
        self._cache_dir = Path(cache_dir_path).expanduser() \
            if cache_dir_path is not None else None
        self._base_url = str(base_url or "").strip()
        self.fetch = fetch
        self.timeout = float(timeout or 30.0)
        self.max_bytes = int(max_bytes or _MAX_DOWNLOAD_BYTES)

    @property
    def data_dir(self) -> Path:
        voices_dir = resolve_root_symbol("piper_voices_dir", piper_voices_dir)
        return self._data_dir if self._data_dir is not None else voices_dir()

    @property
    def managed_dir(self) -> Path:
        return self.data_dir

    @property
    def cache_dir(self) -> Path:
        cache = resolve_root_symbol("piper_cache_dir", piper_cache_dir)
        return self._cache_dir if self._cache_dir is not None \
            else cache()

    @property
    def base_url(self) -> str:
        default = resolve_root_symbol(
            "DEFAULT_PIPER_BASE_URL", DEFAULT_PIPER_BASE_URL)
        return self._base_url or (
            os.environ.get("CRESCENT_PIPER_BASE_URL") or ""
        ).strip() or default

    def available(self) -> bool:
        available = resolve_root_symbol("piper_available", piper_available)
        return available()

    def list_voices(
        self, extra_dirs: list[str | Path] | None = None
    ) -> list[dict]:
        custom_dirs = resolve_root_symbol(
            "_custom_piper_dirs", _custom_piper_dirs)
        scan = resolve_root_symbol("_scan_piper_dirs", _scan_piper_dirs)
        dirs: list[Path] = [self.data_dir]
        for directory in list(extra_dirs or []) + custom_dirs():
            try:
                candidate = Path(directory).expanduser()
            except Exception:
                continue
            if candidate not in dirs:
                dirs.append(candidate)
        return scan(dirs, managed_dir_path=self.data_dir)

    # Common aliases.
    installed_voices = list_voices
    list_installed_voices = list_voices

    def snapshot(self) -> dict:
        snapshot = resolve_root_symbol("manager_snapshot", manager_snapshot)
        return snapshot(self)

    def _fetch_into(
        self,
        url: str,
        temp_path: Path,
        *,
        max_bytes: int,
        progress: Callable[[int, int | None], None] | None,
        cancel,
    ) -> None:
        check_cancel = resolve_root_symbol("_check_cancel", _check_cancel)
        decode_error = resolve_root_symbol("_decode_error", _decode_error)
        if callable(self.fetch):
            check_cancel(cancel)
            try:
                try:
                    result = self.fetch(
                        url, temp_path, progress=progress, cancel=cancel)
                except TypeError:
                    result = self.fetch(url, temp_path)
            except PiperVoiceCancelled:
                raise
            except PiperVoiceError:
                raise
            except Exception as exc:
                raise PiperVoiceError(
                    f"Download failed: {decode_error(exc)}. "
                    "Check the voice source and retry."
                ) from exc
            check_cancel(cancel)
            if isinstance(result, (bytes, bytearray)):
                existing = (
                    temp_path.stat().st_size if temp_path.exists() else 0)
                if existing == 0:
                    temp_path.write_bytes(bytes(result))
            if not temp_path.exists() or temp_path.stat().st_size == 0:
                raise PiperVoiceError("Voice download produced no data")
            if temp_path.stat().st_size > max_bytes:
                raise PiperVoiceError(
                    f"Download exceeded the {max_bytes} byte limit")
            return
        download = resolve_root_symbol(
            "_download_bytes_from_url", _download_bytes_from_url)
        download(
            url,
            temp_path,
            timeout=self.timeout,
            max_bytes=max_bytes,
            progress=progress,
            cancel=cancel,
        )

    def _run_fetch(
        self,
        url: str,
        temp_path: Path,
        *,
        start: float,
        end: float,
        base_message: str,
        max_bytes: int,
        progress,
        cancel,
    ) -> None:
        report = resolve_root_symbol("_report_progress", _report_progress)

        def on_chunk(written: int, total: int | None):
            if total and total > 0:
                fraction = min(1.0, written / total)
            else:
                fraction = 0.5 if written > 0 else 0.0
            if callable(progress):
                report(
                    progress, start + (end - start) * fraction, base_message)

        if callable(progress):
            report(progress, start, base_message)
        self._fetch_into(
            url, temp_path, max_bytes=max_bytes,
            progress=on_chunk, cancel=cancel)

    def download_voice(
        self,
        voice_id: str,
        *,
        url: str = "",
        source: str = "",
        config_url: str = "",
        base_url: str = "",
        expected_size: int | None = None,
        sha256: str = "",
        config_sha256: str = "",
        overwrite: bool = True,
        include_config: bool = True,
        progress=None,
        cancel=None,
    ) -> dict:
        from_url = resolve_root_symbol("voice_id_from_url", voice_id_from_url)
        normalize = resolve_root_symbol(
            "normalize_piper_voice_id", normalize_piper_voice_id)
        check_cancel = resolve_root_symbol("_check_cancel", _check_cancel)
        report = resolve_root_symbol("_report_progress", _report_progress)
        hash_file = resolve_root_symbol("_hash_file", _hash_file)
        validate_config = resolve_root_symbol(
            "_validate_json_config", _validate_json_config)
        claim = resolve_root_symbol("_claim_download", _claim_download)
        release = resolve_root_symbol("_release_download", _release_download)
        make_entry = resolve_root_symbol("_piper_entry", _piper_entry)
        decode_error = resolve_root_symbol("_decode_error", _decode_error)
        raw_vid = str(voice_id or "").strip()
        raw_url = str(url or "").strip()
        raw_source = str(source or "").strip()
        if "://" in raw_vid:
            if not raw_url:
                raw_url = raw_vid
            raw_vid = from_url(raw_vid)
        if raw_source:
            if raw_source.startswith(("http://", "https://")):
                if raw_source.endswith((".onnx", ".onnx.json")):
                    if not raw_url:
                        raw_url = raw_source
                elif not base_url:
                    base_url = raw_source
            elif not raw_url:
                local_source = raw_source
                if raw_source.startswith("file://"):
                    parsed_source = urllib.parse.urlparse(raw_source)
                    local_source = urllib.parse.unquote(parsed_source.path)
                return self.import_voice(
                    local_source, voice_id=raw_vid, overwrite=overwrite,
                    progress=progress, cancel=cancel)
        if not raw_vid and raw_url:
            raw_vid = from_url(raw_url)
        vid = normalize(raw_vid)
        check_cancel(cancel)

        if raw_url:
            if raw_url.endswith(".onnx.json"):
                model_url = raw_url[:-5]
                if not config_url and include_config:
                    config_url = raw_url
            else:
                model_url = raw_url
                if (not config_url and include_config
                        and raw_url.endswith(".onnx")):
                    config_url = raw_url + ".json"
        else:
            urls = resolve_root_symbol("piper_voice_urls", piper_voice_urls)
            model_url, derived_config = urls(
                vid, base_url or self.base_url)
            if not config_url and include_config:
                config_url = derived_config

        model_dest = self.data_dir / f"{vid}.onnx"
        config_dest = self.data_dir / f"{vid}.onnx.json"
        if not overwrite and model_dest.exists():
            raise PiperVoiceError(
                f"Piper voice '{vid}' is already installed at {model_dest}")
        key = str(model_dest.resolve())
        claim(key)
        temp_paths: list[Path] = []
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
            fd, temp_name = tempfile.mkstemp(
                dir=str(self.data_dir), prefix=f".{vid}.", suffix=".part")
            os.close(fd)
            model_tmp = Path(temp_name)
            temp_paths.append(model_tmp)
            report(progress, 0.02, f"Downloading {vid} model")
            self._run_fetch(
                model_url,
                model_tmp,
                start=0.02,
                end=0.80 if config_url else 0.94,
                base_message=f"Downloading {vid} model",
                max_bytes=self.max_bytes,
                progress=progress,
                cancel=cancel,
            )
            size = model_tmp.stat().st_size
            if size <= 0:
                raise PiperVoiceError("Downloaded Piper model is empty")
            if expected_size is not None and int(expected_size) > 0 \
                    and size != int(expected_size):
                raise PiperVoiceError(
                    f"Piper model size mismatch: expected "
                    f"{int(expected_size)} bytes, got {size} bytes"
                )
            if sha256:
                report(progress, 0.86, "Verifying model checksum")
                actual_sha = hash_file(model_tmp)
                if actual_sha.lower() != str(sha256).strip().lower():
                    raise PiperVoiceError(
                        "Piper model checksum mismatch — the download may be "
                        "corrupted or the source changed."
                    )

            config_tmp: Path | None = None
            if config_url:
                check_cancel(cancel)
                fd, temp_name = tempfile.mkstemp(
                    dir=str(self.data_dir), prefix=f".{vid}.cfg.",
                    suffix=".part")
                os.close(fd)
                config_tmp = Path(temp_name)
                temp_paths.append(config_tmp)
                report(progress, 0.88, f"Downloading {vid} config")
                self._run_fetch(
                    config_url,
                    config_tmp,
                    start=0.88,
                    end=0.97,
                    base_message=f"Downloading {vid} config",
                    max_bytes=_MAX_CONFIG_BYTES,
                    progress=progress,
                    cancel=cancel,
                )
                if config_tmp.stat().st_size <= 0:
                    raise PiperVoiceError(
                        "Downloaded Piper voice config is empty")
                if config_sha256:
                    actual_cfg_sha = hash_file(config_tmp)
                    if actual_cfg_sha.lower() != \
                            str(config_sha256).strip().lower():
                        raise PiperVoiceError(
                            "Piper voice config checksum mismatch")
                validate_config(config_tmp)

            check_cancel(cancel)
            report(progress, 0.98, f"Installing {vid}")
            try:
                os.chmod(model_tmp, 0o644)
            except OSError:
                pass
            if config_tmp is not None:
                try:
                    os.chmod(config_tmp, 0o644)
                except OSError:
                    pass
                os.replace(config_tmp, config_dest)
                try:
                    temp_paths.remove(config_tmp)
                except ValueError:
                    pass
            os.replace(model_tmp, model_dest)
            try:
                temp_paths.remove(model_tmp)
            except ValueError:
                pass
            report(progress, 1.0, f"Downloaded Piper voice {vid}")
            entry = make_entry(model_dest, managed_dir_path=self.data_dir)
            entry["metadata"].update({
                "downloaded": True,
                "url": model_url,
                "config_url": config_url,
                "size_bytes": size,
            })
            return entry
        except PiperVoiceCancelled:
            raise
        except PiperVoiceError:
            raise
        except Exception as exc:
            raise PiperVoiceError(
                f"Failed to install Piper voice '{vid}': {decode_error(exc)}"
            ) from exc
        finally:
            for temp in temp_paths:
                try:
                    temp.unlink(missing_ok=True)
                except Exception:
                    pass
            release(key)

    def import_voice(
        self,
        source_path: str | Path,
        *,
        voice_id: str = "",
        overwrite: bool = True,
        progress=None,
        cancel=None,
    ) -> dict:
        normalize = resolve_root_symbol(
            "normalize_piper_voice_id", normalize_piper_voice_id)
        make_entry = resolve_root_symbol("_piper_entry", _piper_entry)
        claim = resolve_root_symbol("_claim_download", _claim_download)
        release = resolve_root_symbol("_release_download", _release_download)
        validate_config = resolve_root_symbol(
            "_validate_json_config", _validate_json_config)
        report = resolve_root_symbol("_report_progress", _report_progress)
        check_cancel = resolve_root_symbol("_check_cancel", _check_cancel)
        decode_error = resolve_root_symbol("_decode_error", _decode_error)
        raw_text = str(source_path or "").strip()
        if not raw_text:
            raise PiperVoiceError("Piper model file path is required")
        raw_source = Path(raw_text).expanduser()
        if str(raw_source).endswith(".onnx.json"):
            raw_source = Path(str(raw_source)[:-5])
        if not raw_source.is_file():
            raise PiperVoiceError(
                f"Piper model file not found: {raw_source}")
        if raw_source.suffix.lower() != ".onnx":
            raise PiperVoiceError(
                "Pick a Piper .onnx model file (with an optional matching "
                ".onnx.json config beside it)")
        vid = normalize(
            voice_id or raw_source.name[:-5])
        dest = self.data_dir / f"{vid}.onnx"
        config_dest = self.data_dir / f"{vid}.onnx.json"
        if not overwrite and dest.exists():
            raise PiperVoiceError(
                f"Piper voice '{vid}' is already installed at {dest}")
        try:
            if raw_source.resolve() == dest.resolve() and dest.exists():
                return make_entry(dest, managed_dir_path=self.data_dir)
        except Exception:
            pass
        key = str(dest.resolve())
        claim(key)
        temp_paths: list[Path] = []
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            config_source = Path(str(raw_source) + ".json")
            if config_source.is_file():
                validate_config(config_source)
            report(progress, 0.05, f"Importing {vid}")
            fd, temp_name = tempfile.mkstemp(
                dir=str(self.data_dir), prefix=f".{vid}.", suffix=".part")
            os.close(fd)
            model_tmp = Path(temp_name)
            temp_paths.append(model_tmp)
            total = raw_source.stat().st_size
            copied = 0
            with raw_source.open("rb") as src, model_tmp.open("wb") as dst:
                while True:
                    check_cancel(cancel)
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
                    copied += len(chunk)
                    if callable(progress) and total > 0:
                        report(
                            progress,
                            0.05 + 0.85 * (copied / total),
                            f"Importing {vid}",
                        )
            if copied <= 0:
                raise PiperVoiceError("Piper model file is empty")
            config_tmp: Path | None = None
            if config_source.is_file():
                fd, temp_name = tempfile.mkstemp(
                    dir=str(self.data_dir), prefix=f".{vid}.cfg.",
                    suffix=".part")
                os.close(fd)
                config_tmp = Path(temp_name)
                temp_paths.append(config_tmp)
                shutil.copyfile(config_source, config_tmp)
            check_cancel(cancel)
            if config_tmp is not None:
                os.chmod(config_tmp, 0o644)
                os.replace(config_tmp, config_dest)
                try:
                    temp_paths.remove(config_tmp)
                except ValueError:
                    pass
            os.chmod(model_tmp, 0o644)
            os.replace(model_tmp, dest)
            try:
                temp_paths.remove(model_tmp)
            except ValueError:
                pass
            report(progress, 1.0, f"Imported Piper voice {vid}")
            entry = make_entry(dest, managed_dir_path=self.data_dir)
            entry["metadata"].update({
                "imported": True,
                "source_path": str(raw_source),
                "size_bytes": copied,
            })
            return entry
        except (PiperVoiceError, PiperVoiceCancelled):
            raise
        except Exception as exc:
            raise PiperVoiceError(
                f"Failed to import Piper voice '{vid}': {decode_error(exc)}"
            ) from exc
        finally:
            for temp in temp_paths:
                try:
                    temp.unlink(missing_ok=True)
                except Exception:
                    pass
            release(key)

    def remove_voice(self, voice_id: Any) -> dict:
        normalize = resolve_root_symbol(
            "normalize_piper_voice_id", normalize_piper_voice_id)
        is_active = resolve_root_symbol(
            "_is_download_active", _is_download_active)
        langs = resolve_root_symbol(
            "_piper_language_from_name", _piper_language_from_name)
        decode_error = resolve_root_symbol("_decode_error", _decode_error)
        raw = str(voice_id or "").strip()
        if not raw:
            raise PiperVoiceError("Piper voice id or path is required")
        if isinstance(voice_id, dict):
            raw = str(voice_id.get("path") or voice_id.get("id") or "").strip()
        if "/" in raw or "\\" in raw or raw.endswith(".onnx"):
            try:
                candidate = Path(raw).expanduser()
            except Exception as exc:
                raise PiperVoiceError(
                    f"Invalid Piper voice path {raw!r}") from exc
            if candidate.suffix == ".json":
                candidate = Path(str(candidate)[:-5])
            if candidate.suffix != ".onnx":
                raise PiperVoiceError(
                    f"Not a Piper model file: {raw}")
            try:
                candidate.resolve().relative_to(self.data_dir.resolve())
            except Exception as exc:
                raise PiperVoiceError(
                    "Only Piper voices in the managed voice folder can be "
                    f"removed ({self.data_dir})"
                ) from exc
            vid = candidate.name[:-5]
            dest = candidate
        else:
            vid = normalize(raw)
            dest = self.data_dir / f"{vid}.onnx"
        if not dest.is_file():
            raise PiperVoiceError(
                f"Piper voice '{vid}' is not installed in {self.data_dir}")
        key = str(dest.resolve())
        if is_active(key):
            raise PiperVoiceError(
                f"Piper voice '{vid}' is currently being downloaded")
        config = Path(str(dest) + ".json")
        removed: list[str] = []
        try:
            dest.unlink()
            removed.append(str(dest))
            if config.exists():
                config.unlink()
                removed.append(str(config))
        except OSError as exc:
            raise PiperVoiceError(
                f"Failed to remove Piper voice '{vid}': {decode_error(exc)}"
            ) from exc
        return {
            "id": vid,
            "name": vid,
            "engine": "piper",
            "language": langs(vid),
            "path": str(dest),
            "metadata": {"removed": removed},
            "removed": removed,
        }

    # Short aliases for callers that use install/delete terminology.
    download = download_voice
    install = download_voice
    install_voice = download_voice
    import_model = import_voice
    remove = remove_voice
    delete = remove_voice
    delete_voice = remove_voice


def manager_snapshot(manager: PiperVoiceManager | None = None) -> dict:
    available_fn = resolve_root_symbol("piper_available", piper_available)
    manager_cls = resolve_root_symbol("PiperVoiceManager", PiperVoiceManager)
    mgr = manager if manager is not None else manager_cls()
    available = available_fn()
    error = "" if available else PIPER_MISSING_MESSAGE
    status = "ready" if available else "missing"
    try:
        voices = mgr.list_voices()
    except Exception as exc:
        return {
            "available": available,
            "installed": available,
            "status": "error",
            "error": str(exc)[:300] or "Could not list Piper voices",
            "voices": [],
            "installed_voices": [],
            "managed_dir": str(mgr.data_dir),
            "cache_dir": str(mgr.cache_dir),
            "base_url": mgr.base_url,
        }
    return {
        "available": available,
        "installed": available,
        "status": status,
        "error": error,
        "voices": voices,
        "installed_voices": voices,
        "managed_dir": str(mgr.data_dir),
        "cache_dir": str(mgr.cache_dir),
        "base_url": mgr.base_url,
    }


def piper_manager_snapshot(
    manager: PiperVoiceManager | None = None, **kwargs
) -> dict:
    try:
        manager_cls = resolve_root_symbol(
            "PiperVoiceManager", PiperVoiceManager)
        snapshot = resolve_root_symbol("manager_snapshot", manager_snapshot)
        if manager is None and kwargs:
            manager = manager_cls(**kwargs)
        return snapshot(manager)
    except Exception as exc:
        error_voices_dir = resolve_root_symbol(
            "piper_voices_dir", piper_voices_dir)
        error_cache_dir = resolve_root_symbol(
            "piper_cache_dir", piper_cache_dir)
        return {
            "available": False,
            "installed": False,
            "status": "error",
            "error": str(exc)[:300] or "Piper voice manager failed",
            "voices": [],
            "installed_voices": [],
            "managed_dir": str(error_voices_dir()),
            "cache_dir": str(error_cache_dir()),
            "base_url": DEFAULT_PIPER_BASE_URL,
        }


def download_piper_voice(
    voice_id: str,
    *,
    url: str = "",
    source: str = "",
    base_url: str = "",
    expected_size: int | None = None,
    sha256: str = "",
    overwrite: bool = True,
    progress=None,
    cancel=None,
    manager: PiperVoiceManager | None = None,
    **kwargs,
) -> dict:
    manager_cls = resolve_root_symbol("PiperVoiceManager", PiperVoiceManager)
    mgr = manager if manager is not None else manager_cls(**kwargs)
    return mgr.download_voice(
        voice_id,
        url=url,
        source=source,
        base_url=base_url,
        expected_size=expected_size,
        sha256=sha256,
        overwrite=overwrite,
        progress=progress,
        cancel=cancel,
    )


def import_piper_voice(
    source_path: str | Path,
    *,
    voice_id: str = "",
    overwrite: bool = True,
    progress=None,
    cancel=None,
    manager: PiperVoiceManager | None = None,
    **kwargs,
) -> dict:
    manager_cls = resolve_root_symbol("PiperVoiceManager", PiperVoiceManager)
    mgr = manager if manager is not None else manager_cls(**kwargs)
    return mgr.import_voice(
        source_path,
        voice_id=voice_id,
        overwrite=overwrite,
        progress=progress,
        cancel=cancel,
    )


def remove_piper_voice(
    voice_id: Any,
    *,
    manager: PiperVoiceManager | None = None,
    **kwargs,
) -> dict:
    manager_cls = resolve_root_symbol("PiperVoiceManager", PiperVoiceManager)
    mgr = manager if manager is not None else manager_cls(**kwargs)
    return mgr.remove_voice(voice_id)


def list_piper_voices(
    extra_dirs: list[str | Path] | None = None,
    *,
    manager: PiperVoiceManager | None = None,
    **kwargs,
) -> list[dict]:
    manager_cls = resolve_root_symbol("PiperVoiceManager", PiperVoiceManager)
    mgr = manager if manager is not None else manager_cls(**kwargs)
    return mgr.list_voices(extra_dirs=extra_dirs)


# Aliases used by tests and external callers.
install_piper_voice = download_piper_voice
delete_piper_voice = remove_piper_voice
list_installed_piper_voices = list_piper_voices
