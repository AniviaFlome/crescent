# Wayland, compositor, and capture guide

Crescent supports Wayland and X11, but the two sessions differ in how capture,
global shortcuts, and overlays work. This guide covers the three capture paths,
compositor-specific setup, the click-through overlay, and the recommended
compositor keybind snippets. For installation choices see
[install.md](install.md).

## Capture backends

Crescent never injects into the compositor. Capture uses one of these paths:

1. **xdg-desktop-portal ScreenCast + PipeWire (recommended on Wayland)** —
   available in the Flatpak flagship and Nix packages (not in Crescent Lite).
   `Settings → Capture → Select window…` or `Select monitor…` opens the desktop
   portal picker and keeps a PipeWire stream open. With `Select window…`,
   `Pick window part…` crops to a region inside that window in window-local
   coordinates, so OCR keeps following the game while you browse elsewhere.
   Choosing a monitor (or leaving the portal unpinned) uses global screen
   coordinates. New screenshots/OCR frames are read as raw BGRx frames straight
   from PipeWire; the legacy PNG crop path remains as an automatic fallback.
2. **portal Screenshot** — used as a fallback for unpinned desktop-region
   capture when `grim` is unavailable. It grabs a one-shot screenshot through
   the desktop portal and crops the configured region.
3. **grim / slurp or X11 mss** — wlroots-compatible compositors can use
   `grim -l 0 -g "x,y WxH" -` for one-shot region captures, and X11 sessions use
   `mss`. On native Wayland, `mss` is normally unavailable (XWayland-only);
   diagnostics report it as such.

The capture backend setting is `auto` (tries portal when a portal frame/pin
exists, then `grim`, portal Screenshot, `mss`), `portal`, `grim`, or `mss`.
`Pinned only` (`portal_pinned_only`) refuses to fall back to desktop capture
when a pinned portal source has no frame; the worker skips that tick instead of
reading the wrong pixels.

### Portal restore tokens

After a successful ScreenCast selection, the returned restore token is stored
atomically with `0600` permissions in
`$XDG_CONFIG_HOME/crescent/portal_restore_tokens.json` (typically
`~/.config/crescent/portal_restore_tokens.json`), scoped per profile and source
kind (`window` / `monitor`). On the next start Crescent tries the saved token so
the compositor can silently re-open the same stream. If the token is expired,
invalid, or refused, Crescent discards it, falls back to the normal picker
dialog, and saves any token returned by the new selection. Unpinning, clearing
the source, or changing the capture source clears the stored token.

Consequences worth knowing:

- The portal dialog may still appear once per new profile/source or after the
  compositor invalidates tokens; this is expected Wayland behavior.
- A pinned **window** stores a window-local region. `crescent --ocr-once`
  refuses a window-local profile from a standalone process because it has no
  window mapping; run it from the GUI with the window pinned, or pick a screen
  region (monitor/global coordinates) for headless triggers.
- `portal_pinned_only` is useful for overlay safety when capturing a game window
  that sits under Crescent's own windows.
- If a portal stream dies (compositor restart, window closed), unpin and re-pin
  to get a fresh session/token.

### Region selection and auto-detect

- **Pick region** + a left-drag on the screen uses `slurp` on Wayland (or a
  Qt-backed selector where available) / `mss` on X11. For a pinned window it
  opens a window-local region picker instead (`Pick window part…`).
- **Auto-detect textbox** (`Profiles → Auto-detect` / Console → More actions →
  `Auto-detect text region`) analyzes the frame for text-like boxes: dark
  horizontal dialogue plates, plus edge/contrast/text-density candidates that
  also work on light or low-contrast scenes, and applies the highest-scoring
  box as the region. The one-shot image/region dialogs use the same detection
  without overwriting the active profile region.
- **One-shot OCR** (Console → More actions → `Translate screen area…`,
  `Open image…`, or dropping/opening image files) runs through the shared
  capture/OCR/translate pipeline on a temporary rectangle or decoded image
  without changing the profile's saved region. Image files are limited to
  32 MiB and 40 megapixels and accepted types are PNG, JPEG, WebP, BMP,
  TIFF/TIF, and GIF.
- **Extra regions**: More actions → `Add capture region…` adds rectangles that
  OCR in addition to the main region; overlay edges show them if enabled.

## Overlay on Wayland and X11

Two overlay backends exist:

- **GTK3 + `gtk-layer-shell`** — preferred on Wayland when available (Flatpak
  flagship and Nix packages). It spawns a separate GTK process, creates a
  `layer=overlay` surface so the subtitle renders above fullscreen games on
  wlr-layer-shell-capable compositors (niri, Hyprland, Sway, KDE Plasma) with
  no compositor config, is click-through by default, and supports all overlay
  modes/styles, in-place display, preview edges, font/position controls, and
  quick controls. Legacy JSON keys (`src`, `dst`, `provider`, `opacity`,
  `font_pt`, `hide`) remain honored alongside newer keys.
- **Frameless Qt overlay** — fallback for X11, compositors without
  wlr-layer-shell (for example GNOME Mutters), and Crescent Lite (which has no
  GTK/PyGObject/layer-shell bindings). It is a separate always-on-top Qt window
  and does not provide true layer-shell above-fullscreen click-through.

Overlay options live in `Settings → Overlay` (translation/bilingual/source
mode, anchor above/below/top/bottom/manual/inplace, plate/text/source opacity,
font size/family/weight, alignment, line height, colors, radius/padding, max
width/lines, fade, auto-hide, provider label, monitor, edges, click-through,
hide-on-blur) plus live font/position controls in `Console → More actions →
Overlay font & position…`, `Settings → Hotkeys → Overlay quick controls`, and
the command palette. In-place mode renders translations directly over game
text using smart background fill (auto/solid/inpaint) and font matching; keep
`overlay_inplace_hide_on_capture` enabled if the overlay would otherwise be
captured by interval/monitor OCR.

`Settings → Overlay` also has one-click presets: Minimal, Cinema, High
contrast, In-place, with a pinned live preview.

## Global hotkeys on Wayland

Wayland has no X11 `XGrabKey`; there are two supported approaches:

1. **Compositor keybind → CLI IPC (recommended).** Bind a compositor shortcut
   to `crescent --trigger` (also `--ocr-once`, `--toggle-pause`,
   `--toggle-overlay`). When the GUI is running, these send a single JSON
   command over the per-user Unix socket (`$XDG_RUNTIME_DIR/crescent-<uid>.sock`
   with mode `0600`, or a private `/tmp` directory if the runtime path is
   unavailable), keeping the warm ONNX session, pinned PipeWire stream,
   overlay, history, and LLM context alive. `--trigger` starts the settle burst
   configured by trigger mode; `--ocr-once` requests a single capture pass.
   Without a running GUI, `--trigger`/`--ocr-once` fall back to a standalone
   headless pass (if the profile is not window-local).
2. **GlobalShortcuts portal (opt-in).** Enable `Settings → Hotkeys → Enable
   portal shortcut`. The compositor shows a confirmation dialog the first time
   and remembers the binding; on Wayland the portal currently binds the
   **Capture / trigger** shortcut (`hotkey_capture`, default `F8`). Other
   actions still use in-app shortcuts or compositor binds. If the portal
   rejects the app id, ensure `io.github.aniviaflome.Crescent.desktop` is
   installed (Nix/Flatpak packages do; dev/AppImage runs create an owned user
   entry when no packaged one exists). On X11 the same toggle uses `XGrabKey`
   via `libX11` for capture, pause, overlay, and region instead, reporting
   conflicts if another app already owns the key.

In-app shortcuts work when the Crescent window has focus:
`F7` Pick region, `F8` Capture/trigger, `F9` Pause/resume, `F10` Toggle
overlay, `Ctrl+K` Command palette, `Ctrl+M` Minimize window. Rebind them in
`Settings → Hotkeys → In-app shortcuts` (Escape clears a field; duplicate
bindings are flagged).

## Compositor guide

The Settings → Hotkeys → Compositor bind card includes selectable presets
(Niri, Hyprland, Sway, KDE, GNOME) and a copy button. The snippets below match
that card:

### Niri

```kdl
binds {
    Mod+Shift+T { spawn "crescent" "--trigger"; }
    Mod+Shift+O { spawn "crescent" "--toggle-overlay"; }
    Mod+Shift+P { spawn "crescent" "--toggle-pause"; }
}
```

### Hyprland

```ini
bind = SUPER SHIFT, T, exec, crescent --trigger
bind = SUPER SHIFT, O, exec, crescent --toggle-overlay
bind = SUPER SHIFT, P, exec, crescent --toggle-pause
```

### Sway

```ini
bindsym $mod+Shift+t exec crescent --trigger
bindsym $mod+Shift+o exec crescent --toggle-overlay
bindsym $mod+Shift+p exec crescent --toggle-pause
```

### KDE Plasma

`System Settings → Shortcuts → Custom Shortcuts` — add a command shortcut:

- Command: `crescent --trigger`
- Trigger: `Meta+Shift+T`
- Repeat for `crescent --toggle-overlay` and `crescent --toggle-pause`.

### GNOME

`Settings → Keyboard → Custom Shortcuts` — add a custom shortcut:

- Command: `crescent --trigger`
- Shortcut: `Super+Shift+T`
- Repeat for `crescent --toggle-overlay` and `crescent --toggle-pause`.

### Compositor compatibility notes

| Compositor | ScreenCast portal / PipeWire | GTK layer-shell overlay | GlobalShortcuts portal | Notes |
| --- | --- | --- | --- | --- |
| niri | Yes (xdg-desktop-portal backend) | Yes | Depends on portal stack; compositor bind recommended | Pinned window capture + window-local region is the primary workflow; layer-shell avoids tiling issues |
| Hyprland | Yes | Yes | Depends on portal stack; use binds | `grim`/`slurp` also work for one-shot wlroots capture if portal unavailable |
| Sway | Yes | Yes | Depends on portal stack; use binds | wlroots portal + `grim`/`slurp` supported |
| KDE Plasma | Yes | Yes (KWin supports wlr-layer-shell) | Usually available via portal; verify in Settings → Hotkeys | Portal picker follows KDE's screen-sharing dialog |
| GNOME | Yes (Mutter portal) | **No native wlr-layer-shell** — Crescent falls back to the frameless Qt overlay | Depends on GNOME portal version; use custom shortcuts | Portal ScreenCast works; global shortcuts may need `--trigger` custom shortcut |

General tips:

- The Flatpak flagship bundles the full portal/PipeWire + GTK layer-shell
  stack; Nix packages also include `grim`/`slurp` binaries and portal typelibs.
  Crescent Lite AppImage is the exception: it is X11/grim/wlroots-only and has
  **no** portal capture or GTK layer-shell, so check your compositor and use the
  Flatpak or Nix package if you need those.
- Restart `xdg-desktop-portal` (and your compositor's portal backend) after
  installing/changing portal packages, then verify with
  `crescent --help-engines` (`portal screencast: gi=True gst=True init=True
  pipewiresrc=True`).
- Under some compositors, minimized/occluded apps stop receiving PipeWire
  buffers; keep the game window or use a monitor pin. The worker handles
  missing buffers rather than falling back to wrong coordinates.
- A status `Portal ready` in the Diagnostics strip refers to the Python
  stack being importable; the actual backend in use is shown after a capture
  runs (`Capture backend` in the Diagnostics report). See
  [troubleshooting.md](troubleshooting.md) if capture fails, and
  [hooks.md](hooks.md) for Wine/Proton prefixed processes on Wayland.

## Session detection and rendering

Crescent detects Wayland by asking Qt's active platform plugin (falling back
to environment heuristics when no GUI exists), so XWayland sessions that
inherit `WAYLAND_DISPLAY` are treated as X11 when Qt is actually using `xcb`.
On a normal desktop session Qt Quick uses the GPU/RHI backend when available
and falls back to software rendering for offscreen/CI/headless or via
`CRESCENT_RENDER_BACKEND=software` (or `gpu` to force hardware RHI). Reduce
motion is available in `Settings → General → Reduce motion` and via
`CRESCENT_REDUCE_MOTION`.
