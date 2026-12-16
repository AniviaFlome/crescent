# Text hooking, guided setup, and the Flatpak host helper

Crescent is OCR-first, but many visual novels and RPGs expose their dialogue
more cleanly through text hooks. Hooks are optional; the default input mode is
OCR, and you can switch between **OCR**, **Hook**, and **Clipboard** from the
Console input selector or `Settings → Advanced → Default input mode`.

Use hooks only with offline single-player games you own. Hook engines load DLLs
or read another process's memory in your user session; treat engine binaries
and plugin/hook code as executable software you trust.

## Backends

Choose a backend per profile in `Profiles → Game & hooks → Hook backend`
(`auto`, `lunahook`, `textractor`, `frida`, `ldpreload`, `cdp`, `websocket`,
`procmem`) or with `--hook-backend` for the CLI. `auto` picks:

- Wine/Proton targets: **LunaHook** if its files are present, then
  **TextractorCLI**;
- RPG Maker / NW.js / Electron processes with a remote-debugging hint: **CDP**;
- otherwise **Frida** if installed, else the injection-free **/proc memory**
  scanner.

| Backend | Targets | Requirements | Notes |
| --- | --- | --- | --- |
| `lunahook` | Wine/Proton 32/64-bit games | Upstream `LunaHook32/64.dll` + `LunaHost32/64.dll`, bundled `crescent-lunabridge32/64.exe`, and host `wine`/`wine64` | Spawns the bridge inside the game's Wine/Proton prefix and speaks JSON lines; auto-detects `WINEPREFIX`/`STEAM_COMPAT_DATA_PATH` and pressure-vessel launches |
| `textractor` | Wine/Proton 32/64-bit games | Upstream Textractor `x86/TextractorCLI.exe` and `x64/TextractorCLI.exe` (or `TextractorCLI64.exe`), plus host Wine | Parses TextractorCLI thread lines, supports live H-code insertion; layout `~/.local/share/crescent/hook-engines/textractor/` |
| `ldpreload` | Native Linux games (Pango/HarfBuzz/SDL_ttf/Unity) | Bundled `libcrescent_hook.so` (compiled from `csrc/crescent_hook_preload.c`) | Zero-ptrace `LD_PRELOAD`; launch with `--launch-hook`; NW.js/Electron commands are auto-started with `--remote-debugging-port=9222` so CDP can attach |
| `frida` | Native and Wine processes | Optional `frida` package (`pip install '.[hook]'`, Nix `#with-hook`/`#full`); on Flatpak base not bundled | Attach-only, never spawns/kills the game. Linux `yama.ptrace_scope=1` restricts attach to descendants; launch with `--launch-hook` or adjust scope |
| `cdp` | RPG Maker MV/MZ (NW.js), Electron/TyranoScript | Game launched with `--remote-debugging-port=<port>` (default local CDP port 9222) | Hooks `Game_Message`/`Window_Message` or DOM fallback; no extra Python dependency |
| `procmem` | Injection-free fallback for Wine/Proton or native processes | Same-user read access to `/proc/PID/maps` + `/proc/PID/mem` (ptrace scope may require launching the game yourself) | Scans readable mappings for UTF-16LE text; `crescent --hook-scan PID` runs a one-shot scan and prints up to 20 hits |
| `clipboard` | Any game/text source | System clipboard (`wl-clipboard` in Nix) | Continuous Clipboard Watch backend; ignores Crescent's own copies for a short window to prevent translation loops |
| `websocket` | External texthookers (Textractor WebSocket, Agent, etc.) | Local TCP/WebSocket endpoint | `hook_ws_mode=client` connects to `hook_ws_url` (default `ws://127.0.0.1:6677`); `server` listens for external hooks. Plain text or JSON (`text`/`sentence`/`content`/`data`) |

## Guided hook setup (Profiles → Game & hooks)

The `Hook engine setup` section validates engine layouts without guessing:
it searches the configured directory (`hook_lunahook_dir` /
`hook_textractor_dir`), the per-user XDG engine directory, and packaged/bundled
bridge locations. It reports the exact missing paths per bitness, invalid PE
files, arch mismatches (a 32-bit DLL where 64-bit is expected), Wine
availability, and the bundled LunaBridge locations. **Revalidate** refreshes the
report; **Install bundled bridge** copies `crescent-lunabridge32.exe` and
`crescent-lunabridge64.exe` from the package/AppImage into the user LunaHook
directory.

### LunaHook layout

The default user directory is:

```text
~/.local/share/crescent/hook-engines/lunahook/
  LunaHost32.dll
  LunaHook32.dll
  crescent-lunabridge32.exe
  LunaHost64.dll
  LunaHook64.dll
  crescent-lunabridge64.exe
```

`x86/` or `LunaHook/` subdirectories and `x64/` variants are also searched.
Setup requires the host DLL, hook DLL, and bridge executable for a bitness (and
checks each is a valid PE of the right architecture); hooks are usable when a
Wine binary (`wine`/`wine64`) is available as well. Override the directory with
`Settings → Advanced → LunaHook directory` (`hook_lunahook_dir`).

The Nix default package, Flatpak base image, and Crescent Lite AppImage bundle
the `crescent-lunabridge32/64.exe` Windows executables; upstream LunaHook DLLs
must be supplied by you. If the Flatpak was built without bridge files, the
setup report says so and points to the host/Nix fallback instead of claiming
hooks are ready.

### Textractor layout

```text
~/.local/share/crescent/hook-engines/textractor/
  x86/TextractorCLI.exe
  x64/TextractorCLI.exe        # or x64/TextractorCLI64.exe
```

Set `hook_textractor_dir` to override. TextractorCLI is not bundled.

### Native LD_PRELOAD hook

The native preload library is built from `csrc/crescent_hook_preload.c` and
shipped in all three artifacts (Nix: `$out/lib/crescent/libcrescent_hook.so`;
Flatpak: `/app/lib/crescent/libcrescent_hook.so`; Lite AppImage inside its
AppDir). Developers can also compile it into the XDG cache automatically when a
C compiler is available.

Launch a native game with the library injected, or put the same command in
Steam's Launch Options:

```bash
crescent --launch-hook -- ./game --game-args
# Steam launch options:
crescent --launch-hook %command%
```

`--launch-hook` first asks a running Crescent GUI to start an `LD_PRELOAD`
listener (or you can press **Listen (LD_PRELOAD)** in `Profiles → Game & hooks`
first), then executes the game with:

- `LD_PRELOAD=<libcrescent_hook.so>[:existing preloads]`
- `CRESCENT_HOOK_SOCK=$XDG_RUNTIME_DIR/crescent-hook-<uid>.sock` (mode `0600`
  when the listener binds it; private `/tmp` fallback if the runtime path is
  too long)

If the GUI is not running, the preload makes the process fail-open
single-branch passthrough rather than stalling the game. Environment overrides:
`CRESCENT_HOOK_PRELOAD_LIB` (explicit library path) and
`CRESCENT_LUNABRIDGE_DIR` (bundled bridge executable directory).

## Attaching and using threads

From the GUI:

1. Save `Game exe / PID` (and notes) in `Profiles → Game & hooks`; **Processes**
   opens a running-process picker (`Wine/Proton` entries show a badge) and
   fills the field, then **Attach**. **Detach** stops the active hook;
   **Listen (LD_PRELOAD)** starts the native listener.
2. Attached hook lines appear as threads (filterable, multi-selectable). Select
   threads for translation; **Save selection** persists thread signatures and
   auto-reselects them on re-attach when `hook_auto_reselect` is enabled.
   `hook_flush_ms` (default 120 ms) coalesces character-by-character fragments;
   `hook_skip_ocr_when_attached` pauses automatic OCR while a hook is active
   (manual F8 still works).
3. Add live H/R/E codes with **Add code** (e.g. `HS4@401000` or
   `HV@libpango-1.0.so!pango_layout_set_text`). Saved codes are one per line in
   the profile and are validated for syntax/encoding. **Find hooks** searches
   memory for visible text to discover candidate hook codes.
4. **Profile auto-switch** (`Profiles → Game & hooks` switch,
   `profile_auto_switch`, default on) watches running processes and switches to
   a profile whose `Game exe` matches (basename, case-insensitive, `.exe`
   optional; deterministic profile order). PIDs are deliberately not watched;
   it skips switching while the profile editor has unsaved edits.

From the CLI:

```bash
crescent --hook-list
crescent --hook-attach 1234 --hook-backend auto
crescent --hook-attach game.exe --hook-backend lunahook --hook-code HS4@401000
crescent --hook-attach 1234 --hook-json
crescent --hook-scan 1234
```

`--hook-attach` prints `[thread:id] text` by default, or JSON objects
(`thread_id`, `name`, `hook_code`, `text`) with `--hook-json`; its status line
(`attached: ... backend=...`) goes to stderr. `--hook-scan` is a read-only
UTF-16LE scan of a PID's readable mappings with no injection; it needs
permission to read `/proc/PID/mem`.

## Flatpak sandbox limitation and host helper

The Flatpak sandbox **cannot inspect host game processes, host Wine/Proton
prefixes, or attach LunaHook/Textractor to games running on the host**. Inside
the Flatpak, OCR-first capture/translation works normally; hooks need one of:

1. **Host hook helper** (bundled at `/app/bin/crescent-host-helper.sh` and
   pointed to by `CRESCENT_HOST_HELPER`) which runs host-side actions through
   `flatpak-spawn --host`. The manifest grants
   `--talk-name=org.freedesktop.Flatpak` and sets `CRESCENT_LUNABRIDGE_DIR` to
   `/app/share/crescent/lunabridge`.
2. **Nix on the host** for full native/Wine hooking (recommended):
   `nix run github:AniviaFlome/crescent` or
   `nix profile install github:AniviaFlome/crescent#with-hook`.
3. A distro package/AppImage run on the host, or running the helper directly
   outside the sandbox (no `flatpak-spawn` needed there).

Crescent detects the sandbox at runtime (`FLATPAK_ID`, `CRESCENT_FLATPAK=1`, or
`/.flatpak-info`) and marks LunaHook/Textractor as blocked in the setup report
even if files are visible. Diagnostics and `--help-engines` show:

```text
hook setup: Flatpak sandbox: host-side hook setup required flatpak=True
sandbox: Flatpak sandbox: OCR-first active; host hook helper ready through flatpak-spawn --host.
sandbox host helper: available=True ready=True spawn=True
sandbox nix fallback: nix profile install github:AniviaFlome/crescent#with-hook ...
```

Run helper commands from inside the Flatpak sandbox (the helper itself invokes
`flatpak-spawn --host -- ...`):

```bash
# From a host terminal, launch the bundled helper command:
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent --help
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent status
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent guide
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent install-bridge
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent install-bridge --dest ~/.local/share/crescent/hook-engines/lunahook
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent launch-native -- /path/to/game
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent launch-wine --prefix ~/.wine -- wine game.exe
```

Inside an already-running sandbox shell, `crescent-host-helper.sh <command>`
works directly because `/app/bin` is on `PATH`.

Helper behavior:

| Command | Host-side action |
| --- | --- |
| `status` / `probe` | Runs a fixed host `sh -c` script via `flatpak-spawn --host` and prints hostname, `crescent`/`wine`/`wine64` paths or `missing`, the host hook-engines path, and the Nix fallback hint. |
| `install-bridge [--dest DIR]` | Streams the bundled `crescent-lunabridge32.exe` and `crescent-lunabridge64.exe` over stdin into `DIR` on the host (default `~/.local/share/crescent/hook-engines/lunahook`), creating it with `mkdir -p`. Rejects option-like/newline paths; no shell interpolation of paths or bytes. |
| `launch-native -- CMD [ARG...]` | Runs the command on the host with the host hook environment: prefers host `crescent --launch-hook -- CMD ARGS`; if no host `crescent`, uses host `LD_PRELOAD` from `CRESCENT_HOST_PRELOAD_LIB` or `~/.local/share/crescent/libcrescent_hook.so`; otherwise exits 127 with Nix fallback guidance. Requires the explicit `--` separator and a non-option command. |
| `launch-wine [--prefix DIR] -- CMD [ARG...]` | Runs a Wine/Proton command on the host with `WINEPREFIX` set (supporting `~`/`~/...` expansion) and `CRESCENT_LUNABRIDGE_DIR` defaulting to `~/.local/share/crescent/lunabridge`, e.g. `wine game.exe`. Rejects option-like prefixes. |
| `guide` | Prints the host-helper and Nix fallback instructions. |
| `--help` / `help` | Prints helper usage. |

Environment overrides for tests/advanced use: `CRESCENT_FLATPAK_SPAWN` (override
`flatpak-spawn` executable), `CRESCENT_HOST_HELPER_DIRECT=1` (run directly
without `flatpak-spawn` when intentionally used outside a sandbox),
`CRESCENT_LUNABRIDGE_DIR`, `CRESCENT_HOST_PRELOAD_LIB`.

The Profile UI also shows the runtime sandbox capability summary
(`hookSetupSandboxCapability`) and the full guidance text
(`hookSetupFlatpakGuidance`) when running in Flatpak, including the host-helper
command and the Nix fallback (`nix run github:AniviaFlome/crescent` /
`nix profile install github:AniviaFlome/crescent#with-hook`).

### Flatpak pitfalls

- A host game launched **inside** the Flatpak namespace is not the same as a
  host game; use `install-bridge`/`launch-native`/`launch-wine` or run Crescent
  on the host.
- Host `/proc/<pid>` entries and host `WINEPREFIX`/Proton paths are not visible
  unless the sandbox exposes them; pointing `hook_lunahook_dir` at a visible
  directory only validates files — attach/launch against the game from a
  host-side Crescent session.
- If `flatpak-spawn` is missing or disabled, the helper exits with the Nix
  fallback message rather than pretending to succeed. Diagnostics distinguish
  helper present-but-spawn-unavailable from helper ready.

See [troubleshooting.md](troubleshooting.md) for hook failure diagnostics and
[install.md](install.md) for Flatpak/Nix/Lite differences.
