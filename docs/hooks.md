# Text hooks

Hooks are optional. OCR is the default input mode; switch between **OCR**,
**Hook**, and **Clipboard** from the Console or `Settings → Advanced`. Use hooks
only with games you own.

## Backends

Configure per profile in `Profiles → Game & hooks → Hook backend` or with
`--hook-backend`.

| Backend | Use | Requirements |
| --- | --- | --- |
| `lunahook` | Wine/Proton games | LunaHook32/64.dll, LunaHost32/64.dll, bundled `crescent-lunabridge32/64.exe`, host wine |
| `textractor` | Wine/Proton games | Upstream `TextractorCLI.exe`, host wine |
| `ldpreload` | Native Linux games | Bundled `libcrescent_hook.so` |
| `frida` | Native and Wine processes | Optional `frida` package |
| `cdp` | RPG Maker, NW.js, Electron | Game launched with a remote debugging port |
| `procmem` | Injection-free fallback | `/proc/PID/mem` read access |
| `clipboard` | Any text source | Clipboard access |
| `websocket` | External texthookers | Local WebSocket endpoint |

`auto` selects LunaHook, Textractor, CDP, Frida, or `/proc` memory as available.

## Guided setup

`Profiles → Game & hooks` validates engine directories and reports missing
files, invalid executables, arch mismatches, wine availability, and bundled
LunaBridge paths. Use **Install bundled bridge** to copy the bundled bridge
executables.

### LunaHook layout

```text
~/.local/share/crescent/hook-engines/lunahook/
  LunaHost32.dll
  LunaHook32.dll
  crescent-lunabridge32.exe
  LunaHost64.dll
  LunaHook64.dll
  crescent-lunabridge64.exe
```

Override with `hook_lunahook_dir`. Upstream LunaHook files are user-supplied.

### Textractor layout

```text
~/.local/share/crescent/hook-engines/textractor/
  x86/TextractorCLI.exe
  x64/TextractorCLI.exe
```

Override with `hook_textractor_dir`. TextractorCLI is not bundled.

### Native LD_PRELOAD

The library is built from `csrc/crescent_hook_preload.c` and shipped in all
artifacts. Launch games with:

```bash
crescent --launch-hook -- ./game --game-args
# Steam launch options:
crescent --launch-hook %command%
```

Environment overrides: `CRESCENT_HOOK_PRELOAD_LIB` and
`CRESCENT_LUNABRIDGE_DIR`.

## Attaching

1. Save the game process in `Profiles → Game & hooks` and press **Attach**.
   **Detach** stops hooking; **Listen** starts the native preload listener.
2. Select hook threads to translate. `hook_flush_ms` coalesces fragments, and
   `hook_skip_ocr_when_attached` pauses automatic OCR while a hook is active.
3. Add H/R/E codes with **Add code** or search with **Find hooks**.
4. `profile_auto_switch` switches profiles when a matching game process starts.

CLI:

```bash
crescent --hook-list
crescent --hook-attach 1234 --hook-backend auto
crescent --hook-attach game.exe --hook-backend lunahook --hook-code HS4@401000
crescent --hook-attach 1234 --hook-json
crescent --hook-scan 1234
```

## Flatpak host helper

The Flatpak sandbox cannot inspect host game processes or Wine/Proton prefixes.
Use the bundled `crescent-host-helper.sh` helper through `flatpak-spawn --host`:

```bash
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent status
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent guide
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent install-bridge
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent launch-native -- /path/to/game
flatpak run --command=crescent-host-helper.sh io.github.aniviaflome.Crescent launch-wine --prefix ~/.wine -- wine game.exe
```

Helper commands: `status`, `install-bridge`, `launch-native`, `launch-wine`,
`guide`, and `--help`. On the host, install the `with-hook` variant
declaratively from the flake input described in [install.md](install.md#nix):

```nix
inputs.crescent.packages.${pkgs.stdenv.hostPlatform.system}.with-hook
```

Environment overrides: `CRESCENT_FLATPAK_SPAWN`, `CRESCENT_LUNABRIDGE_DIR`, and
`CRESCENT_HOST_PRELOAD_LIB`.

See [troubleshooting.md](troubleshooting.md) for hook failures and
[install.md](install.md) for artifact differences.
