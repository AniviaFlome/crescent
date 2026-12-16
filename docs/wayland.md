# Wayland and capture

Crescent supports Wayland and X11 with different capture, overlay, and hotkey
paths. See [install.md](install.md) for package choices.

## Capture backends

1. **xdg-desktop-portal ScreenCast + PipeWire:** pin a window or monitor in
   `Settings → Capture`. Pinned windows use window-local regions; monitors and
   unpinned captures use global coordinates. Raw BGRx frames feed OCR directly.
2. **Portal Screenshot:** one-shot fallback for unpinned desktop regions.
3. **grim/slurp or X11 mss:** one-shot wlroots captures or X11 screen capture.

Capture backend values: `auto`, `portal`, `grim`, `mss`. `Pinned only` via
`portal_pinned_only` skips desktop fallback when a pinned stream has no frame.

### Portal restore tokens

ScreenCast restore tokens are stored with `0600` permissions in
`$XDG_CONFIG_HOME/crescent/portal_restore_tokens.json`, scoped by profile and
source kind. Invalid or expired tokens are discarded and the picker opens.
Unpinning or changing the source clears the token.

A window-local profile cannot be used by `crescent --ocr-once` from a standalone
process; run the GUI or choose a global screen region.

### Region selection

- **Pick region** uses slurp on Wayland or mss on X11. Pinned windows use a
  window-local picker.
- **Auto-detect textbox** selects the best text-like box without saving it.
- **One-shot OCR** translates a screen area, an image, or dropped images
  without changing the saved region. Images are limited to 32 MiB and 40
  megapixels; accepted formats are PNG, JPEG, WebP, BMP, TIFF/TIF, and GIF.
- **Extra regions** add more OCR rectangles.

## Overlay

- **GTK3 + gtk-layer-shell:** preferred on Wayland. It creates a `layer=overlay`
  surface above fullscreen games, is click-through, and supports all overlay
  modes and styles.
- **Frameless Qt overlay:** fallback on X11, GNOME, and Crescent Lite. It is
  always-on-top but not layer-shell click-through.

Configure overlay modes, opacity, fonts, position, colors, fade, and filters in
`Settings → Overlay`. Presets: Minimal, Cinema, High contrast, In-place.

## Global hotkeys

Wayland offers two approaches:

1. **Compositor keybind to CLI IPC:** bind `crescent --trigger`,
   `--ocr-once`, `--toggle-pause`, or `--toggle-overlay`. Commands talk to the
   running GUI over `$XDG_RUNTIME_DIR/crescent-<uid>.sock`.
2. **GlobalShortcuts portal:** enable `Settings → Hotkeys → Enable portal
   shortcut`. Wayland binds the capture shortcut; X11 uses `XGrabKey` for
   capture, pause, overlay, and region.

In-app shortcuts: `F7` pick region, `F8` capture, `F9` pause, `F10` overlay,
`Ctrl+K` command palette, `Ctrl+M` minimize.

## Compositor bindings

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

Add command shortcuts in `System Settings → Shortcuts → Custom Shortcuts` for
`crescent --trigger`, `crescent --toggle-overlay`, and
`crescent --toggle-pause`.

### GNOME

Add custom shortcuts in `Settings → Keyboard → Custom Shortcuts` for
`crescent --trigger`, `crescent --toggle-overlay`, and
`crescent --toggle-pause`.

## Compatibility notes

- GNOME lacks wlr-layer-shell and uses the frameless Qt overlay.
- Crescent Lite has no portal capture or GTK layer-shell; use Flatpak or Nix
  when you need them.
- Restart xdg-desktop-portal after changing portal packages and verify with
  `crescent --help-engines`.
- Some compositors stop PipeWire frames for minimized or occluded windows; pin
  a monitor instead. See [troubleshooting.md](troubleshooting.md) and
  [hooks.md](hooks.md).

## Session detection and rendering

Crescent asks Qt for its active platform plugin, so XWayland sessions report
X11 when Qt uses xcb. GPU/RHI rendering is the default; use
`CRESCENT_RENDER_BACKEND=software` to force software rendering. Reduce motion
is available in `Settings → General` or with `CRESCENT_REDUCE_MOTION`.
