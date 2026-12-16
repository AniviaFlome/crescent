#!/usr/bin/env bash
# Crescent host hook helper for the Flatpak sandbox.
#
# The Flatpak cannot see host game processes, host Wine/Proton prefixes, or
# attach LunaHook/Textractor to host games. This helper runs commands on the
# host through `flatpak-spawn --host` so native/Wine hook setup and launches
# happen in the host namespace instead of the sandbox namespace.
#
# Commands:
#   status                         Inspect host Wine/Proton/Crescent tools.
#   install-bridge [--dest DIR]    Copy bundled crescent-lunabridge*.exe into
#                                  the host user hook-engines directory.
#   launch-native -- CMD [ARG...]  Launch a native game via the host Crescent
#                                  preload hook (or host LD_PRELOAD library).
#   launch-wine [--prefix DIR] -- CMD [ARG...]
#                                  Launch a Wine/Proton command on the host
#                                  with the host hook environment.
#   guide                          Print host-helper + Nix fallback guidance.
#
# Set CRESCENT_FLATPAK_SPAWN to override the flatpak-spawn executable in tests.
set -euo pipefail

PROG="${0##*/}"
BUNDLE_DIR="${CRESCENT_LUNABRIDGE_DIR:-/app/share/crescent/lunabridge}"
HOST_HELPER_LABEL="crescent-host-helper"

die() {
  printf '%s: error: %s\n' "$PROG" "$*" >&2
  exit 2
}

usage() {
  cat <<EOF
Usage: $PROG <command> [options]

Host hook helper for the Crescent Flatpak sandbox. Commands run on the host
through \`flatpak-spawn --host\`.

Commands:
  status                         Show host Wine/Proton/Crescent availability.
  install-bridge [--dest DIR]    Install bundled crescent-lunabridge*.exe in
                                 the host hook-engines/lunahook directory.
  launch-native -- CMD [ARG...]  Launch a native Linux game on the host with
                                 the host Crescent LD_PRELOAD hook.
  launch-wine [--prefix DIR] -- CMD [ARG...]
                                 Launch a Wine/Proton command on the host with
                                 the host hook environment.
  guide                          Print host-helper and Nix fallback guidance.
EOF
}

guide_text() {
  cat <<'EOF'
Crescent Flatpak host hook helper
==================================
The Flatpak sandbox cannot inspect host game processes, host Wine/Proton
prefixes, or attach LunaHook/Textractor to games running on the host.
OCR-first capture/translation works inside the Flatpak; use this helper via
`flatpak-spawn --host` when native or Wine hooking is required.

Host helper commands (run from the sandbox):
  crescent-host-helper.sh status
  crescent-host-helper.sh install-bridge
  crescent-host-helper.sh launch-native -- /path/to/game
  crescent-host-helper.sh launch-wine --prefix ~/.wine -- wine game.exe

The helper itself invokes `flatpak-spawn --host` for every host-side action.
The Flatpak manifest grants `--talk-name=org.freedesktop.Flatpak` for this.

Nix fallback (recommended for full native/Wine hooking on the host):
  nix run github:AniviaFlome/crescent
  nix profile install github:AniviaFlome/crescent#with-hook
  # or for NixOS/home-manager, add the flake package to your profile.

Non-Nix host fallback:
  Install the distro package or AppImage on the host, or copy this helper to
  the host and run it there directly (no flatpak-spawn needed outside the
  sandbox).
EOF
}

# Run a command on the host namespace. Inside the sandbox this always goes
# through `flatpak-spawn --host --`; outside a test can opt into direct mode by
# setting CRESCENT_HOST_HELPER_DIRECT=1.
spawn_host() {
  local spawn_bin="${CRESCENT_FLATPAK_SPAWN:-}"
  if [ -n "$spawn_bin" ]; then
    if command -v "$spawn_bin" >/dev/null 2>&1 || [ -x "$spawn_bin" ]; then
      "$spawn_bin" --host -- "$@"
      return
    fi
    printf '%s: error: flatpak-spawn override not executable: %s\n' \
      "$PROG" "$spawn_bin" >&2
    return 127
  fi
  if command -v flatpak-spawn >/dev/null 2>&1; then
    flatpak-spawn --host -- "$@"
    return
  fi
  if [ "${CRESCENT_HOST_HELPER_DIRECT:-0}" = "1" ]; then
    "$@"
    return
  fi
  printf '%s\n' \
    "crescent-host-helper: flatpak-spawn is not available in this environment." \
    "Run this helper from inside the Crescent Flatpak (the manifest grants the" \
    "org.freedesktop.Flatpak talk-name), or use the Nix fallback on the host:" \
    "  nix profile install github:AniviaFlome/crescent#with-hook" >&2
  return 127
}

require_no_extra_args() {
  if [ "$#" -gt 0 ]; then
    die "unexpected argument: $1 (see --help)"
  fi
}

cmd_status() {
  require_no_extra_args "$@"
  spawn_host sh -c '
    printf "host: %s\n" "$(hostname 2>/dev/null || echo unknown)"
    for tool in crescent wine wine64; do
      if path=$(command -v "$tool" 2>/dev/null); then
        printf "%s: %s\n" "$tool" "$path"
      else
        printf "%s: missing\n" "$tool"
      fi
    done
    printf "hook-engines: %s/crescent/hook-engines\n" "${XDG_DATA_HOME:-$HOME/.local/share}"
    printf "nix-fallback: nix profile install github:AniviaFlome/crescent#with-hook\n"
  '
}

normalize_host_dest() {
  # Host shell expands ~ itself; validate that the destination is a non-empty
  # path argument we can pass safely after `mkdir -p --`.
  local dest="$1"
  if [ -z "$dest" ]; then
    die "--dest requires a directory path"
  fi
  case "$dest" in
    -*) die "--dest must not start with '-'" ;;
    *$'\n'*) die "--dest must not contain a newline" ;;
  esac
}

copy_bridge_to_host() {
  local src="$1"
  local name="$2"
  local dest="$3"
  if [ ! -f "$src" ]; then
    return 0
  fi
  # Fixed host-side script; the destination/name are positional parameters,
  # never interpolated into the shell snippet. File bytes arrive on stdin.
  spawn_host sh -c '
    dest=$1
    name=$2
    case "$dest" in
      "") dest="${XDG_DATA_HOME:-$HOME/.local/share}/crescent/hook-engines/lunahook" ;;
      "~") dest="$HOME" ;;
      "~/"*) dest="$HOME/${dest#\~/}" ;;
    esac
    mkdir -p -- "$dest"
    cat > "$dest/$name"
  ' "$HOST_HELPER_LABEL" "$dest" "$name" < "$src"
}

cmd_install_bridge() {
  local dest=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --dest)
        [ "$#" -ge 2 ] || die "--dest requires a directory path"
        dest="$2"
        shift 2
        ;;
      --dest=*)
        dest="${1#--dest=}"
        shift
        ;;
      --)
        shift
        break
        ;;
      -*)
        die "unknown option: $1"
        ;;
      *)
        die "unexpected argument: $1"
        ;;
    esac
  done
  require_no_extra_args "$@"
  normalize_host_dest "$dest"

  local copied=0
  local pair src name
  for pair in \
    "crescent-lunabridge32.exe" "crescent-lunabridge64.exe"
  do
    name="$pair"
    src="$BUNDLE_DIR/$name"
    if [ -f "$src" ]; then
      copy_bridge_to_host "$src" "$name" "$dest"
      copied=$((copied + 1))
    fi
  done
  if [ "$copied" -eq 0 ]; then
    cat >&2 <<EOF
$PROG: no bundled bridge executables found in $BUNDLE_DIR.
Install the Nix package (nix profile install github:AniviaFlome/crescent#with-hook)
or the AppImage on the host, then run the host helper there directly.
EOF
    return 1
  fi
  printf '%s: installed %s bridge file(s) into host hook-engines/lunahook\n' \
    "$PROG" "$copied"
}

cmd_launch_native() {
  if [ "$#" -lt 2 ] || [ "$1" != "--" ]; then
    die "launch-native requires: -- CMD [ARG...]"
  fi
  shift
  local -a cmd=("$@")
  if [ -z "${cmd[0]}" ] || [ "${cmd[0]:0:1}" = "-" ]; then
    die "launch-native command must not be empty or start with '-'"
  fi
  # Fixed host-side launcher: prefer the host Crescent CLI hook launcher, then
  # fall back to the host LD_PRELOAD library. Arguments stay literal.
  spawn_host sh -c '
    if command -v crescent >/dev/null 2>&1; then
      exec crescent --launch-hook -- "$@"
    fi
    lib="${CRESCENT_HOST_PRELOAD_LIB:-$HOME/.local/share/crescent/libcrescent_hook.so}"
    if [ -f "$lib" ]; then
      export LD_PRELOAD="$lib${LD_PRELOAD:+:$LD_PRELOAD}"
      exec "$@"
    fi
    printf "%s: error: host crescent and LD_PRELOAD hook library are unavailable.\n" \
      "crescent-host-helper" >&2
    printf "Use the Nix fallback: nix profile install github:AniviaFlome/crescent#with-hook\n" >&2
    exit 127
  ' "$HOST_HELPER_LABEL" "${cmd[@]}"
}

cmd_launch_wine() {
  local prefix=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --prefix)
        [ "$#" -ge 2 ] || die "--prefix requires a directory path"
        prefix="$2"
        shift 2
        ;;
      --prefix=*)
        prefix="${1#--prefix=}"
        shift
        ;;
      --)
        shift
        break
        ;;
      -*)
        die "unknown option before --: $1"
        ;;
      *)
        die "use: launch-wine [--prefix DIR] -- CMD [ARG...]"
        ;;
    esac
  done
  if [ "$#" -lt 1 ]; then
    die "launch-wine requires: -- CMD [ARG...]"
  fi
  local -a cmd=("$@")
  if [ -z "${cmd[0]}" ] || [ "${cmd[0]:0:1}" = "-" ]; then
    die "launch-wine command must not be empty or start with '-'"
  fi
  if [ -n "$prefix" ]; then
    case "$prefix" in
      -*) die "--prefix must not start with '-'" ;;
      *$'\n'*) die "--prefix must not contain a newline" ;;
    esac
  fi
  # WINEPREFIX and CRESCENT_LUNABRIDGE_DIR are expanded host-side; command and
  # arguments remain separate positional parameters.
  spawn_host sh -c '
    prefix=$1
    shift
    if [ -n "$prefix" ]; then
      case "$prefix" in
        "~") prefix="$HOME" ;;
        "~/"*) prefix="$HOME/${prefix#\~/}" ;;
      esac
      export WINEPREFIX="$prefix"
    fi
    export CRESCENT_LUNABRIDGE_DIR="${CRESCENT_LUNABRIDGE_DIR:-$HOME/.local/share/crescent/lunabridge}"
    exec "$@"
  ' "$HOST_HELPER_LABEL" "$prefix" "${cmd[@]}"
}

main() {
  if [ "$#" -lt 1 ]; then
    usage >&2
    exit 2
  fi
  local subcmd="$1"
  shift
  case "$subcmd" in
    -h|--help|help)
      usage
      ;;
    guide)
      require_no_extra_args "$@"
      guide_text
      ;;
    status|probe)
      cmd_status "$@"
      ;;
    install-bridge|install)
      cmd_install_bridge "$@"
      ;;
    launch-native)
      cmd_launch_native "$@"
      ;;
    launch-wine)
      cmd_launch_wine "$@"
      ;;
    *)
      die "unknown command: $subcmd (see --help)"
      ;;
  esac
}

main "$@"
