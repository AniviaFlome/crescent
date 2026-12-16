# Flatpak LunaBridge staging directory

`scripts/build-flatpak.sh` stages the prebuilt `crescent-lunabridge32.exe` and
`crescent-lunabridge64.exe` Windows bridge executables in this directory before
running `flatpak-builder` against the manifest, then removes only the files it
staged.  The directory itself must exist because the manifest references it as
a local `type: dir` source.

If no MinGW cross-compiler, Nix lunabridge package output or
`CRESCENT_LUNABRIDGE_DIR` is available at build time, the Flatpak still builds;
the bundled host hook helper reports the missing bridge files and points at the
host/Nix fallback instead of pretending Wine hooking works inside the sandbox.
