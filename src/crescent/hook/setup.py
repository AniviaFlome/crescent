"""Guided hook-engine setup and validation. Stdlib only.

Locates LunaHook and Textractor layouts across the configured directory, the
per-user XDG engine directory and packaged/bundled locations, validates PE
bitness, and reports exact missing paths with actionable guidance. Also
detects Flatpak sandboxes, where host Wine/Proton processes and prefixes are
not visible, and reports honest host-helper guidance instead of pretending a
hook can attach.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .wine_env import bundled_lunabridge_dirs, parse_pe_arch

# Required files per backend arch. Layout candidates mirror wine_env.discover.
_LUNAHOOK_LAYOUT: dict[int, tuple[tuple[str, str, tuple[str, ...]], ...]] = {
    32: (
        ("host32", "LunaHost32.dll",
         ("LunaHost32.dll", "x86/LunaHost32.dll", "LunaHook/LunaHost32.dll")),
        ("hook32", "LunaHook32.dll",
         ("LunaHook32.dll", "x86/LunaHook32.dll", "LunaHook/LunaHook32.dll")),
        ("bridge32", "crescent-lunabridge32.exe",
         ("crescent-lunabridge32.exe", "x86/crescent-lunabridge32.exe")),
    ),
    64: (
        ("host64", "LunaHost64.dll",
         ("LunaHost64.dll", "x64/LunaHost64.dll", "LunaHook/LunaHost64.dll")),
        ("hook64", "LunaHook64.dll",
         ("LunaHook64.dll", "x64/LunaHook64.dll", "LunaHook/LunaHook64.dll")),
        ("bridge64", "crescent-lunabridge64.exe",
         ("crescent-lunabridge64.exe", "x64/crescent-lunabridge64.exe")),
    ),
}

_TEXTTRACTOR_LAYOUT: dict[int, tuple[tuple[str, str, tuple[str, ...]], ...]] = {
    32: (
        ("cli32", "TextractorCLI.exe",
         ("x86/TextractorCLI.exe", "TextractorCLI.exe")),
    ),
    64: (
        ("cli64", "TextractorCLI.exe",
         ("x64/TextractorCLI.exe", "TextractorCLI64.exe")),
    ),
}

_BUNDLED_BRIDGE_FILES = (
    ("bridge32", "crescent-lunabridge32.exe"),
    ("bridge64", "crescent-lunabridge64.exe"),
)

_FLATPAK_TITLE = "Flatpak sandbox limitation"
_FLATPAK_SUMMARY = (
    "Crescent is running inside a Flatpak sandbox. It cannot inspect host "
    "game processes, host Wine/Proton prefixes, or attach LunaHook/Textractor "
    "to games running on the host."
)
_NIX_FALLBACK_RUN = "nix run github:AniviaFlome/crescent"
_NIX_FALLBACK_INSTALL = "nix profile install github:AniviaFlome/crescent#with-hook"
_HOST_HELPER_NAME = "crescent-host-helper.sh"
_FLATPAK_STEPS = (
    ("Run Crescent from the host instead (Nix package/profile, distro package, "
     "or the AppImage) so /proc and Wine/Proton prefixes are visible."),
    ("Host hook helper: run crescent-host-helper.sh status|install-bridge|"
     "launch-native|launch-wine; it invokes flatpak-spawn --host so native/"
     "Wine hook setup and launches run in the host namespace instead of the "
     "sandbox."),
    ("Nix fallback for full native/Wine hooking on the host: "
     "nix run github:AniviaFlome/crescent or "
     "nix profile install github:AniviaFlome/crescent#with-hook."),
    ("Or run the host-side setup helper outside the sandbox to install "
     "LunaHook/Textractor and crescent-lunabridge{32,64}.exe into the host's "
     "~/.local/share/crescent/hook-engines/ directory."),
    ("If a host helper exposes an engine directory into the sandbox, point "
     "hook_lunahook_dir / hook_textractor_dir at that path, but launch/attach "
     "against the game from a host-side Crescent session."),
)
_FLATPAK_LIMITATIONS = (
    ("Wine/Proton games cannot be launched or inspected in the host namespace "
     "from inside the Flatpak sandbox."),
    ("Host /proc/<pid> entries and host WINEPREFIX/Proton paths are not visible "
     "unless explicitly exposed by the sandbox."),
    "Bundled bridge executables inside the sandbox cannot attach to host games.",
)


def detect_flatpak(
    *,
    info_path: Path | str | None = None,
    environ: dict[str, str] | None = None,
) -> bool:
    """True when running inside a Flatpak sandbox."""
    env = os.environ if environ is None else environ
    if str(env.get("FLATPAK_ID") or "").strip():
        return True
    if str(env.get("CRESCENT_FLATPAK") or "").strip().lower() in (
        "1", "true", "yes", "on",
    ):
        return True
    path = Path("/.flatpak-info") if info_path is None else Path(info_path)
    try:
        return path.is_file()
    except OSError:
        return False


def _is_file(path: Path | str | None) -> bool:
    if not path:
        return False
    try:
        return Path(path).is_file()
    except OSError:
        return False


def find_host_helper(
    *,
    environ: dict[str, str] | None = None,
    which=None,
) -> str:
    """Locate the bundled host hook helper (env/packaged/PATH)."""
    env = os.environ if environ is None else environ
    lookup = shutil.which if which is None else which
    candidates: list[str] = []
    env_helper = str(env.get("CRESCENT_HOST_HELPER") or "").strip()
    if env_helper:
        candidates.append(env_helper)
    candidates.append(f"/app/bin/{_HOST_HELPER_NAME}")
    try:
        found = lookup(_HOST_HELPER_NAME)
    except Exception:
        found = None
    if found:
        candidates.append(str(found))
    for candidate in candidates:
        if _is_file(candidate):
            return candidate
    return ""


def flatpak_spawn_path(
    *,
    environ: dict[str, str] | None = None,
    which=None,
) -> str:
    """Return the flatpak-spawn executable path when available."""
    env = os.environ if environ is None else environ
    lookup = shutil.which if which is None else which
    override = str(env.get("CRESCENT_FLATPAK_SPAWN") or "").strip()
    if override:
        if _is_file(override):
            return override
        try:
            found = lookup(override)
        except Exception:
            found = None
        return str(found or "")
    try:
        return str(lookup("flatpak-spawn") or "")
    except Exception:
        return ""


def flatpak_sandbox_capabilities(
    *,
    environ: dict[str, str] | None = None,
    info_path: Path | str | None = None,
    which=None,
) -> dict:
    """Runtime sandbox capability report for the UI and diagnostics.

    Distinguishes OCR-first Flatpak use from host-only native/Wine hooking and
    reports whether the bundled host helper + ``flatpak-spawn --host`` are
    available, plus the Nix fallback commands.
    """
    env = os.environ if environ is None else environ
    flatpak = detect_flatpak(info_path=info_path, environ=env)
    helper_path = find_host_helper(environ=env, which=which)
    spawn_path = flatpak_spawn_path(environ=env, which=which)
    host_helper_ready = bool(flatpak and helper_path and spawn_path)
    if not flatpak:
        summary = "Host session: native and Wine hooking run without a sandbox."
    elif host_helper_ready:
        summary = (
            "Flatpak sandbox: OCR-first active; host hook helper ready through "
            "flatpak-spawn --host."
        )
    elif helper_path:
        summary = (
            "Flatpak sandbox: OCR-first active; host helper present but "
            "flatpak-spawn is unavailable — use the host/Nix fallback for hooks."
        )
    else:
        summary = (
            "Flatpak sandbox: OCR-first active; native/Wine hooks require the "
            "host hook helper or a host/Nix install."
        )
    helper_command = (
        f"{_HOST_HELPER_NAME} status"
        if helper_path
        else f"flatpak-spawn --host {_HOST_HELPER_NAME} status"
    )
    nix_guidance = (
        f"Nix fallback: {_NIX_FALLBACK_RUN} or {_NIX_FALLBACK_INSTALL} "
        "on the host for full native/Wine hooking."
    )
    return {
        "flatpak": bool(flatpak),
        "sandbox": "flatpak" if flatpak else "none",
        "ocr_first_available": True,
        "host_hook_requires_helper": bool(flatpak),
        "host_helper_path": helper_path,
        "host_helper_available": bool(helper_path),
        "host_helper_command": helper_command,
        "flatpak_spawn_path": spawn_path,
        "flatpak_spawn_available": bool(spawn_path),
        "host_helper_ready": host_helper_ready,
        "nix_fallback": {
            "run": _NIX_FALLBACK_RUN,
            "install": _NIX_FALLBACK_INSTALL,
            "guidance": nix_guidance,
        },
        "nix_fallback_command": _NIX_FALLBACK_INSTALL,
        "guidance_text": nix_guidance,
        "summary": summary,
    }


def flatpak_guidance() -> dict:
    return {
        "title": _FLATPAK_TITLE,
        "summary": _FLATPAK_SUMMARY,
        "steps": list(_FLATPAK_STEPS),
        "limitations": list(_FLATPAK_LIMITATIONS),
        "host_helper": {
            "script": _HOST_HELPER_NAME,
            "spawn": "flatpak-spawn --host",
            "commands": [
                f"{_HOST_HELPER_NAME} status",
                f"{_HOST_HELPER_NAME} install-bridge",
                f"{_HOST_HELPER_NAME} launch-native -- <game-command>",
                f"{_HOST_HELPER_NAME} launch-wine --prefix <prefix> -- <wine-command>",
            ],
        },
        "nix_fallback": {
            "run": _NIX_FALLBACK_RUN,
            "install": _NIX_FALLBACK_INSTALL,
        },
    }


def flatpak_guidance_text() -> str:
    guide = flatpak_guidance()
    lines = [f"{guide['title']}: {guide['summary']}", "Host-helper guidance:"]
    lines.extend(f" - {step}" for step in guide["steps"])
    lines.append("Limitations:")
    lines.extend(f" - {item}" for item in guide["limitations"])
    return "\n".join(lines)


def user_engine_root(backend: str, environ: dict[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    xdg = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(xdg) / "crescent" / "hook-engines" / backend


def _search_roots(
    backend: str,
    custom_dir: str,
    environ: dict[str, str] | None = None,
) -> list[Path]:
    env = os.environ if environ is None else environ
    roots: list[Path] = []
    if custom_dir and str(custom_dir).strip():
        roots.append(Path(str(custom_dir).strip()).expanduser())
    xdg = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    roots.append(Path(xdg) / "crescent" / "hook-engines" / backend)
    if backend == "lunahook":
        bridge_env = str(env.get("CRESCENT_LUNABRIDGE_DIR") or "").strip()
        if bridge_env:
            roots.append(Path(bridge_env).expanduser())
        for raw in str(env.get("XDG_DATA_DIRS") or "").split(":"):
            raw = raw.strip()
            if raw:
                roots.append(Path(raw) / "crescent" / "lunabridge")
        roots.extend((
            Path("/app/share/crescent/lunabridge"),
            Path("/usr/local/share/crescent/lunabridge"),
            Path("/usr/share/crescent/lunabridge"),
        ))
    deduped: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = os.path.normpath(str(root))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(root)
    return deduped


def _find_candidate(roots: list[Path], rel_paths: tuple[str, ...]) -> Path | None:
    for root in roots:
        for rel in rel_paths:
            cand = root / rel
            try:
                if cand.is_file():
                    return cand
            except OSError:
                continue
    return None


def _suggested_path(preferred_root: Path, filename: str) -> Path:
    return preferred_root / filename


def _validate_layout(
    layout: dict[int, tuple[tuple[str, str, tuple[str, ...]], ...]],
    *,
    roots: list[Path],
    preferred_root: Path,
    label: str,
) -> tuple[dict[str, dict], dict[str, str], list[str], list[dict], bool]:
    arch_reports: dict[str, dict] = {}
    found_flat: dict[str, str] = {}
    missing_all: list[str] = []
    issues_all: list[dict] = []
    any_ok = False

    for arch in (32, 64):
        found: dict[str, str] = {}
        missing: list[str] = []
        missing_files: list[dict] = []
        issues: list[dict] = []
        for key, filename, candidates in layout[arch]:
            resolved = _find_candidate(roots, candidates)
            if resolved is None:
                suggested = str(_suggested_path(preferred_root, candidates[0]))
                missing.append(suggested)
                missing_files.append({
                    "key": key,
                    "file": filename,
                    "arch": arch,
                    "expected_path": suggested,
                    "searched": [str(root / rel) for root in roots for rel in candidates],
                })
                continue
            actual = parse_pe_arch(resolved)
            if actual is None:
                issue = {
                    "kind": "invalid_pe",
                    "arch": arch,
                    "key": key,
                    "file": filename,
                    "path": str(resolved),
                    "expected": arch,
                    "actual": None,
                    "detail": f"{resolved} is not a valid Windows PE executable/DLL",
                }
                issues.append(issue)
                continue
            if actual != arch:
                issue = {
                    "kind": "arch_mismatch",
                    "arch": arch,
                    "key": key,
                    "file": filename,
                    "path": str(resolved),
                    "expected": arch,
                    "actual": actual,
                    "detail": (
                        f"{resolved} is a {actual}-bit PE; {label} expects "
                        f"{arch}-bit"),
                }
                issues.append(issue)
                continue
            found[key] = str(resolved)
            found_flat[key] = str(resolved)
        arch_ok = len(found) == len(layout[arch]) and not issues
        if arch_ok:
            any_ok = True
        arch_reports[str(arch)] = {
            "arch": arch,
            "ok": arch_ok,
            "found": found,
            "missing": missing,
            "missing_files": missing_files,
            "issues": issues,
        }
        for item in missing:
            if item not in missing_all:
                missing_all.append(item)
        issues_all.extend(issues)

    return arch_reports, found_flat, missing_all, issues_all, any_ok


def _guidance_for_backend(
    name: str,
    *,
    ok: bool,
    missing: list[str],
    issues: list[dict],
    roots: list[Path],
    preferred_root: Path,
    flatpak: bool,
) -> list[str]:
    lines: list[str] = []
    if flatpak:
        lines.append(
            "Flatpak sandbox detected: hooks cannot attach to host games; "
            "use a host install or host-side helper.")
    if ok:
        lines.append(f"{name} engine files validated.")
    if missing:
        lines.append(
            f"Install the missing {name} files into {preferred_root} "
            f"(searched: {', '.join(str(r) for r in roots)}).")
    for issue in issues:
        lines.append(str(issue.get("detail") or issue.get("path")))
    if name == "LunaHook" and missing:
        lines.append(
            "The bundled crescent-lunabridge32/64.exe can be installed into "
            "the user engine directory with the guided setup action.")
    if name == "TextractorCLI" and missing:
        lines.append(
            "TextractorCLI.exe ships with upstream Textractor under x86/ and x64/ "
            "subdirectories; copy that layout into the engine directory.")
    return lines


def _backend_report(
    name: str,
    *,
    layout: dict[int, tuple[tuple[str, str, tuple[str, ...]], ...]],
    custom_dir: str,
    environ: dict[str, str] | None,
    flatpak: bool,
    wine_path: str,
    label: str,
) -> dict:
    backend = "lunahook" if name == "LunaHook" else "textractor"
    roots = _search_roots(backend, custom_dir, environ=environ)
    preferred_root = roots[0] if (custom_dir and str(custom_dir).strip()) else user_engine_root(
        backend, environ=environ)
    arch_reports, found_flat, missing, issues, ok = _validate_layout(
        layout,
        roots=roots,
        preferred_root=preferred_root,
        label=label,
    )
    usable = bool(ok and not flatpak and wine_path)
    guidance = _guidance_for_backend(
        name,
        ok=ok,
        missing=missing,
        issues=issues,
        roots=roots,
        preferred_root=preferred_root,
        flatpak=flatpak,
    )
    missing_text = "\n".join(missing)
    issues_text = "\n".join(str(i.get("detail") or "") for i in issues if i.get("detail"))
    return {
        "name": backend,
        "ok": bool(ok),
        "usable": usable,
        "roots": [str(root) for root in roots],
        "preferred_root": str(preferred_root),
        "found": found_flat,
        "arch": arch_reports,
        "missing": missing,
        "missing_files": [
            item
            for arch_key in ("32", "64")
            for item in arch_reports[arch_key]["missing_files"]
        ],
        "missing_text": missing_text,
        "issues": issues,
        "issues_text": issues_text,
        "guidance": guidance,
        "guidance_text": "\n".join(guidance),
    }


@dataclass
class SetupReport:
    """Structured hook-engine setup/validation report."""
    flatpak: bool
    wine_path: str
    bundled_bridge: dict[str, str]
    lunahook: dict
    textractor: dict
    flatpak_guidance: dict = field(default_factory=flatpak_guidance)
    sandbox_capabilities: dict = field(default_factory=dict)

    @property
    def ready(self) -> bool:
        if self.flatpak:
            return False
        return bool(self.lunahook.get("usable") or self.textractor.get("usable"))

    @property
    def flatpak_guidance_text(self) -> str:
        return flatpak_guidance_text() if self.flatpak else ""

    def summary(self) -> str:
        if self.flatpak:
            return "Flatpak sandbox: host-side hook setup required"
        parts = []
        for name, key in (("LunaHook", "lunahook"), ("TextractorCLI", "textractor")):
            item = self.__dict__[key]
            if item.get("usable"):
                parts.append(f"{name}: ready")
            elif item.get("ok"):
                parts.append(f"{name}: files present, Wine missing")
            else:
                parts.append(f"{name}: missing or invalid files")
        return " · ".join(parts)

    def to_dict(self) -> dict:
        sandbox = dict(self.sandbox_capabilities or {})
        return {
            "flatpak": bool(self.flatpak),
            "sandboxed": bool(self.flatpak),
            "sandbox": sandbox.get("sandbox", "flatpak" if self.flatpak else "none"),
            "sandbox_capabilities": sandbox,
            "host_helper_ready": bool(sandbox.get("host_helper_ready")),
            "wine_path": self.wine_path,
            "wine_available": bool(self.wine_path),
            "bundled_bridge": dict(self.bundled_bridge),
            "lunahook": self.lunahook,
            "textractor": self.textractor,
            "ready": self.ready,
            "summary": self.summary(),
            "flatpak_guidance": self.flatpak_guidance if self.flatpak else {},
            "flatpak_guidance_text": self.flatpak_guidance_text,
            "guidance_text": (
                flatpak_guidance_text() if self.flatpak
                else "\n".join(
                    line for key in ("lunahook", "textractor")
                    for line in (self.__dict__[key].get("guidance") or [])
                )
            ),
        }


def find_bundled_bridge(
    *,
    environ: dict[str, str] | None = None,
) -> dict[str, str]:
    """Return bundled/packaged crescent-lunabridge{32,64}.exe paths."""
    env = os.environ if environ is None else environ
    roots: list[Path] = []
    if environ is None:
        roots.extend(bundled_lunabridge_dirs())
    else:
        bridge_env = str(env.get("CRESCENT_LUNABRIDGE_DIR") or "").strip()
        if bridge_env:
            roots.append(Path(bridge_env).expanduser())
        for raw in str(env.get("XDG_DATA_DIRS") or "").split(":"):
            raw = raw.strip()
            if raw:
                roots.append(Path(raw) / "crescent" / "lunabridge")
        roots.extend((
            Path("/app/share/crescent/lunabridge"),
            Path("/usr/local/share/crescent/lunabridge"),
            Path("/usr/share/crescent/lunabridge"),
        ))
    found: dict[str, str] = {}
    for key, filename in _BUNDLED_BRIDGE_FILES:
        for root in roots:
            cand = root / filename
            try:
                if cand.is_file():
                    found[key] = str(cand)
                    break
            except OSError:
                continue
    return found


def build_hook_setup_report(
    lunahook_dir: str = "",
    textractor_dir: str = "",
    *,
    environ: dict[str, str] | None = None,
    flatpak_info_path: Path | str | None = None,
) -> SetupReport:
    """Validate configured/user/bundled engine layouts and return a report."""
    env = os.environ if environ is None else environ
    sandbox_caps = flatpak_sandbox_capabilities(
        environ=env, info_path=flatpak_info_path)
    flatpak = bool(sandbox_caps.get("flatpak"))
    wine_path = str(shutil.which("wine") or shutil.which("wine64") or "")
    bundled = find_bundled_bridge(environ=environ)
    lunahook = _backend_report(
        "LunaHook",
        layout=_LUNAHOOK_LAYOUT,
        custom_dir=lunahook_dir,
        environ=environ,
        flatpak=flatpak,
        wine_path=wine_path,
        label="LunaHook",
    )
    textractor = _backend_report(
        "TextractorCLI",
        layout=_TEXTTRACTOR_LAYOUT,
        custom_dir=textractor_dir,
        environ=environ,
        flatpak=flatpak,
        wine_path=wine_path,
        label="TextractorCLI",
    )
    return SetupReport(
        flatpak=flatpak,
        wine_path=wine_path,
        bundled_bridge=bundled,
        lunahook=lunahook,
        textractor=textractor,
        flatpak_guidance=flatpak_guidance(),
        sandbox_capabilities=sandbox_caps,
    )


def install_bundled_bridge(
    dest_dir: Path | str | None = None,
    *,
    environ: dict[str, str] | None = None,
) -> list[str]:
    """Copy bundled bridge executables into the user LunaHook directory."""
    found = find_bundled_bridge(environ=environ)
    if not found:
        raise FileNotFoundError(
            "No bundled crescent-lunabridge32/64.exe found; install the Nix "
            "package/AppImage or set CRESCENT_LUNABRIDGE_DIR.")
    dest = Path(dest_dir) if dest_dir is not None else user_engine_root(
        "lunahook", environ=environ)
    dest.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for key, filename in _BUNDLED_BRIDGE_FILES:
        src = found.get(key)
        if not src:
            continue
        target = dest / filename
        shutil.copy2(src, target)
        copied.append(str(target))
    return copied


__all__ = [
    "SetupReport",
    "build_hook_setup_report",
    "detect_flatpak",
    "find_bundled_bridge",
    "find_host_helper",
    "flatpak_guidance",
    "flatpak_guidance_text",
    "flatpak_sandbox_capabilities",
    "flatpak_spawn_path",
    "install_bundled_bridge",
    "user_engine_root",
]
