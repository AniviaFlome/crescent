"""Linux /proc inspector and Wine/Proton prefix bridge helper. Stdlib only.

Inspects running processes via /proc/<pid>/{comm,cmdline,exe,environ,maps} to:
- Classify native ELF vs Wine (32/64) vs Steam Proton (32/64) processes
- Detect PE32 vs PE32+ bitness directly from the game's .exe COFF header
- Detect game engine hints (Unity IL2CPP/Mono, Ren'Py, RPG Maker/NW.js, Godot, Pango, SDL_ttf)
- Discover Steam pressure-vessel containers (steam-runtime-launch-client)
- Build in-prefix launch commands for LunaHook / TextractorCLI
"""
from __future__ import annotations

import os
import shutil
import struct
from pathlib import Path

from .base import ProcessInfo

_WINE_EXES = ("wine", "wine64", "wine-preloader", "wine64-preloader", "wineserver")
_ENGINE_MAP_HINTS: tuple[tuple[str, str], ...] = (
    ("gameassembly.dll", "unity-il2cpp"),
    ("gameassembly.so", "unity-il2cpp"),
    ("libil2cpp.so", "unity-il2cpp"),
    ("mono-2.0-bdwgc.dll", "unity-mono"),
    ("libmonosgen", "unity-mono"),
    ("libmonobdwgc", "unity-mono"),
    ("librenpy", "renpy"),
    ("renpy", "renpy"),
    ("libnw.so", "rpgmaker"),
    ("nw.dll", "rpgmaker"),
    ("godot", "godot"),
    ("libpango-1.0", "pango"),
    ("libsdl2_ttf", "sdl_ttf"),
    ("libsdl3_ttf", "sdl_ttf"),
)


def parse_pe_arch(path: Path | str) -> int | None:
    """Return 32 for PE32 (x86), 64 for PE32+ (x86_64), or None if not a PE file."""
    try:
        p = Path(path)
        with p.open("rb") as f:
            dos = f.read(64)
            if len(dos) < 64 or dos[:2] != b"MZ":
                return None
            pe_off = struct.unpack_from("<I", dos, 0x3C)[0]
            if pe_off > 16 * 1024 * 1024:
                return None
            f.seek(pe_off)
            hdr = f.read(6)
            if len(hdr) < 6 or hdr[:4] != b"PE\x00\x00":
                return None
            machine = struct.unpack_from("<H", hdr, 4)[0]
            if machine == 0x014C:
                return 32
            if machine == 0x8664:
                return 64
            return None
    except OSError:
        return None


def resolve_wine_path(win_path: str, wine_prefix: str = "") -> Path | None:
    """Resolve a Windows path (Z:\\... or C:\\...) to a Linux path."""
    raw = (win_path or "").strip().strip('"').strip("'")
    if not raw:
        return None
    if raw.startswith("/"):
        p = Path(raw)
        return p if p.exists() else None
    if len(raw) >= 3 and raw[1] == ":" and raw[2] in ("\\", "/"):
        drive = raw[0].lower()
        rel = raw[3:].replace("\\", "/").lstrip("/")
        if drive == "z":
            candidate = Path("/") / rel
            if candidate.exists():
                return candidate
        if wine_prefix:
            base = Path(wine_prefix) / "dosdevices" / f"{drive}:"
            candidate = base / rel
            if candidate.exists():
                return candidate
            # Case-insensitive fallback inside the Wine prefix
            cur = base
            if cur.exists():
                for part in rel.split("/"):
                    if not part:
                        continue
                    nxt = cur / part
                    if nxt.exists():
                        cur = nxt
                        continue
                    low = part.lower()
                    found = None
                    try:
                        for entry in cur.iterdir():
                            if entry.name.lower() == low:
                                found = entry
                                break
                    except OSError:
                        return None
                    if found is None:
                        return None
                    cur = found
                return cur if cur.exists() else None
    return None


def _read_nul_list(path: Path) -> list[str]:
    try:
        raw = path.read_bytes()
    except OSError:
        return []
    return [part.decode("utf-8", "replace") for part in raw.split(b"\x00") if part]


def _read_environ(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in _read_nul_list(path):
        if "=" in item:
            k, v = item.split("=", 1)
            out[k] = v
    return out


def _detect_engine_from_maps(maps_path: Path, cmdline: str) -> str:
    low_cmd = (cmdline or "").lower()
    if "renpy" in low_cmd:
        return "renpy"
    if "godot" in low_cmd:
        return "godot"
    try:
        text = maps_path.read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return ""
    for needle, hint in _ENGINE_MAP_HINTS:
        if needle in text:
            return hint
    return ""


def _infer_wine_loader(env: dict[str, str], exe_str: str) -> str:
    for key in ("WINELOADER", "WINE"):
        val = (env.get(key) or "").strip()
        if val and os.path.exists(val):
            return val
    tool_paths = (env.get("STEAM_COMPAT_TOOL_PATHS") or "").split(":")
    for tp in tool_paths:
        if not tp:
            continue
        for sub in ("files/bin/wine", "dist/bin/wine", "files/bin/wine64", "dist/bin/wine64"):
            cand = Path(tp) / sub
            if cand.is_file():
                return str(cand)
    if exe_str:
        p = Path(exe_str)
        if p.name in ("wine-preloader", "wine64-preloader"):
            sibling = p.parent / ("wine64" if "64" in p.name else "wine")
            if sibling.is_file():
                return str(sibling)
        if p.name in ("wine", "wine64") and p.is_file():
            return str(p)
    return shutil.which("wine") or shutil.which("wine64") or "wine"


def inspect_process(pid: int, *, proc_root: Path = Path("/proc")) -> ProcessInfo | None:
    """Inspect a single Linux PID and return ProcessInfo, or None if unreadable."""
    pdir = proc_root / str(pid)
    if not pdir.is_dir():
        return None
    try:
        comm = (pdir / "comm").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    cmdline_parts = _read_nul_list(pdir / "cmdline")
    cmdline = " ".join(cmdline_parts)
    try:
        exe_str = os.readlink(pdir / "exe")
    except OSError:
        exe_str = ""
    env = _read_environ(pdir / "environ")

    exe_base = os.path.basename(exe_str).lower() if exe_str else ""
    first_arg = cmdline_parts[0] if cmdline_parts else ""
    first_low = first_arg.lower()
    is_wine_proc = (
        exe_base in _WINE_EXES
        or first_low.endswith(".exe")
        or any(tok.lower().endswith(".exe") for tok in cmdline_parts[:3])
    )

    wine_prefix = (env.get("WINEPREFIX") or "").strip()
    if not wine_prefix and env.get("STEAM_COMPAT_DATA_PATH"):
        wine_prefix = str(Path(env["STEAM_COMPAT_DATA_PATH"]) / "pfx")
    steam_appid = (env.get("SteamAppId") or env.get("STEAM_COMPAT_APP_ID") or "").strip()
    in_pv = bool(
        env.get("PRESSURE_VESSEL_RUNTIME")
        or env.get("STEAM_COMPAT_LAUNCHER_SERVICE")
        or (steam_appid and env.get("STEAM_COMPAT_TOOL_PATHS"))
    )

    # Ignore helper wine infrastructure daemons in classification when picking exe
    win_exe_arg = next((tok for tok in cmdline_parts if tok.lower().endswith(".exe")), "")
    exe_path = exe_str
    arch = 64
    kind = "native"
    name = comm

    if is_wine_proc:
        if win_exe_arg:
            name = os.path.basename(win_exe_arg.replace("\\", "/")) or comm
            resolved = resolve_wine_path(win_exe_arg, wine_prefix)
            if resolved is not None:
                exe_path = str(resolved)
                pe_arch = parse_pe_arch(resolved)
                if pe_arch is not None:
                    arch = pe_arch
            else:
                exe_path = win_exe_arg
                arch = 64 if ("64" in exe_base or env.get("WINEARCH") == "win64") else 32
        else:
            arch = 64 if ("64" in exe_base or env.get("WINEARCH") != "win32") else 32
        is_proton = bool(steam_appid or "proton" in (env.get("STEAM_COMPAT_TOOL_PATHS") or "").lower()
                         or "proton" in exe_str.lower())
        if is_proton:
            kind = "proton64" if arch == 64 else "proton32"
        else:
            kind = "wine64" if arch == 64 else "wine32"

    engine_hint = _detect_engine_from_maps(pdir / "maps", cmdline)
    if not engine_hint and is_wine_proc:
        engine_hint = "win32"

    return ProcessInfo(
        pid=int(pid),
        name=name or comm,
        cmdline=cmdline,
        kind=kind,
        engine_hint=engine_hint,
        wine_prefix=wine_prefix,
        steam_appid=steam_appid,
        exe_path=exe_path,
        arch=arch,
        wine_loader=_infer_wine_loader(env, exe_str) if is_wine_proc else "",
        wineserver=(env.get("WINESERVER") or "").strip() if is_wine_proc else "",
        in_pressure_vessel=in_pv,
    )


_IGNORE_WINE_HELPER_NAMES = frozenset({
    "wineserver", "services.exe", "winedevice.exe", "plugplay.exe",
    "svchost.exe", "rpcss.exe", "explorer.exe", "tabtip.exe",
    "conhost.exe", "start.exe", "steam.exe", "steamwebhelper.exe",
})


def list_processes(
    *,
    proc_root: Path = Path("/proc"),
    games_first: bool = True,
    uid: int | None = None,
) -> list[ProcessInfo]:
    """List user-owned Linux/Wine/Proton processes, prioritizing likely games."""
    want_uid = os.getuid() if (uid is None and hasattr(os, "getuid")) else uid
    my_pid = os.getpid()
    out: list[ProcessInfo] = []
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return []
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == my_pid:
            continue
        if want_uid is not None:
            try:
                if entry.stat().st_uid != want_uid:
                    continue
            except OSError:
                continue
        info = inspect_process(pid, proc_root=proc_root)
        if info is None or not info.cmdline:
            continue
        if info.name.lower() in _IGNORE_WINE_HELPER_NAMES:
            continue
        out.append(info)

    if games_first:
        def _rank(p: ProcessInfo) -> tuple[int, str]:
            if p.kind != "native":
                return (0, p.name.lower())
            if p.engine_hint in ("unity-il2cpp", "unity-mono", "renpy", "rpgmaker", "godot", "sdl_ttf"):
                return (1, p.name.lower())
            if p.engine_hint == "pango":
                return (2, p.name.lower())
            return (3, p.name.lower())
        out.sort(key=_rank)
    else:
        out.sort(key=lambda p: (p.name.lower(), p.pid))
    return out


def find_pressure_vessel_client(env: dict[str, str] | None = None) -> str | None:
    """Locate Steam's steam-runtime-launch-client for entering Proton containers."""
    candidates: list[Path] = []
    env = env or {}
    for tp in (env.get("STEAM_COMPAT_TOOL_PATHS") or "").split(":"):
        if tp:
            candidates.append(Path(tp) / "pressure-vessel" / "bin" / "steam-runtime-launch-client")
    home = Path.home()
    for base in (home / ".steam" / "steam", home / ".local" / "share" / "Steam"):
        for rt in ("SteamLinuxRuntime_sniper", "SteamLinuxRuntime_soldier"):
            candidates.append(base / "steamapps" / "common" / rt / "pressure-vessel" / "bin" / "steam-runtime-launch-client")
    for c in candidates:
        if c.is_file():
            return str(c)
    found = shutil.which("steam-runtime-launch-client")
    return found


def build_in_prefix_command(
    proc: ProcessInfo,
    win_exe: str,
    args: list[str] | tuple[str, ...] = (),
    *,
    wine_prefix_override: str = "",
    env_override: dict[str, str] | None = None,
    use_pressure_vessel: bool | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Build (argv, env) to run a Windows .exe inside `proc`'s Wine/Proton prefix."""
    env = dict(os.environ)
    env["WINEDEBUG"] = "-all"
    prefix = (wine_prefix_override or proc.wine_prefix or "").strip()
    if prefix:
        env["WINEPREFIX"] = prefix
    if proc.wineserver:
        env["WINESERVER"] = proc.wineserver
    if getattr(proc, "steam_compat_tool_paths", ""):
        env["STEAM_COMPAT_TOOL_PATHS"] = proc.steam_compat_tool_paths
    if env_override:
        env.update(env_override)

    wine_bin = proc.wine_loader or shutil.which("wine") or shutil.which("wine64") or "wine"
    want_pv = proc.in_pressure_vessel if use_pressure_vessel is None else bool(use_pressure_vessel)
    if want_pv and proc.steam_appid:
        client = find_pressure_vessel_client(env)
        if client:
            env.setdefault("STEAM_COMPAT_LAUNCHER_SERVICE", "proton")
            argv = [
                client,
                f"--bus-name=com.steampowered.App{proc.steam_appid}",
                "--",
                wine_bin,
                win_exe,
                *[str(a) for a in args],
            ]
            return argv, env

    argv = [wine_bin, win_exe, *[str(a) for a in args]]
    return argv, env


def bundled_lunabridge_dirs() -> list[Path]:
    """Return packaged locations that may ship crescent-lunabridge{32,64}.exe."""
    candidates: list[str] = []
    bridge_env = (os.environ.get("CRESCENT_LUNABRIDGE_DIR") or "").strip()
    if bridge_env:
        candidates.append(bridge_env)
    for raw in (os.environ.get("XDG_DATA_DIRS") or "").split(":"):
        raw = raw.strip()
        if raw:
            candidates.append(str(Path(raw) / "crescent" / "lunabridge"))
    candidates.extend((
        "/app/share/crescent/lunabridge",
        "/usr/local/share/crescent/lunabridge",
        "/usr/share/crescent/lunabridge",
    ))
    out: list[Path] = []
    seen: set[str] = set()
    for raw in candidates:
        key = os.path.normpath(raw)
        if key in seen:
            continue
        seen.add(key)
        out.append(Path(raw).expanduser())
    return out


def _engine_search_roots(custom_dir: str, subdir: str) -> list[Path]:
    roots: list[Path] = []
    if custom_dir and custom_dir.strip():
        roots.append(Path(custom_dir).expanduser())
    xdg_data = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
    roots.append(xdg_data / "crescent" / "hook-engines" / subdir)
    if subdir == "lunahook":
        roots.extend(bundled_lunabridge_dirs())
    return roots


def _find_first(roots: list[Path], rel_paths: tuple[str, ...]) -> str:
    for root in roots:
        if not root.exists():
            continue
        for rel in rel_paths:
            cand = root / rel
            if cand.is_file():
                return str(cand)
    return ""


def discover_wine_engines(lunahook_dir: str = "", textractor_dir: str = "") -> dict:
    """Locate LunaHook (Host/Hook DLLs + bridge) and TextractorCLI binaries."""
    luna_roots = _engine_search_roots(lunahook_dir, "lunahook")
    tr_roots = _engine_search_roots(textractor_dir, "textractor")
    return {
        "lunahook": {
            "host32": _find_first(luna_roots, ("LunaHost32.dll", "x86/LunaHost32.dll", "LunaHook/LunaHost32.dll")),
            "hook32": _find_first(luna_roots, ("LunaHook32.dll", "x86/LunaHook32.dll", "LunaHook/LunaHook32.dll")),
            "bridge32": _find_first(luna_roots, ("crescent-lunabridge32.exe", "x86/crescent-lunabridge32.exe")),
            "host64": _find_first(luna_roots, ("LunaHost64.dll", "x64/LunaHost64.dll", "LunaHook/LunaHost64.dll")),
            "hook64": _find_first(luna_roots, ("LunaHook64.dll", "x64/LunaHook64.dll", "LunaHook/LunaHook64.dll")),
            "bridge64": _find_first(luna_roots, ("crescent-lunabridge64.exe", "x64/crescent-lunabridge64.exe")),
        },
        "textractor": {
            "cli32": _find_first(tr_roots, ("x86/TextractorCLI.exe", "TextractorCLI.exe")),
            "cli64": _find_first(tr_roots, ("x64/TextractorCLI.exe", "TextractorCLI64.exe")),
        },
    }
