#!/usr/bin/env bash
# Build, checksum, smoke-test and optionally install the flagship Flatpak bundle.
#
# Works inside `nix develop` or a normal Linux host with flatpak + flatpak-builder.
# Helper modes (`--help`, `--check-manifest`, `--checksum`) are safe to run when
# flatpak/flatpak-builder are not installed; build/smoke/install fail with
# actionable install guidance instead of crashing halfway through.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

APP_ID="io.github.aniviaflome.Crescent"
MANIFEST="${CRESCENT_FLATPAK_MANIFEST:-$ROOT/packaging/flatpak/$APP_ID.yml}"
HELPER_SCRIPT="$ROOT/packaging/flatpak/crescent-host-helper.sh"
BRIDGE_STAGE="$ROOT/packaging/flatpak/lunabridge"
ARCH="${ARCH:-x86_64}"
DIST_DIR="${CRESCENT_DIST_DIR:-$ROOT/dist}"
BUNDLE="${CRESCENT_FLATPAK_BUNDLE:-$DIST_DIR/Crescent-${ARCH}.flatpak}"
CHECKSUM_FILE="${CRESCENT_FLATPAK_CHECKSUM:-$DIST_DIR/SHA256SUMS.flatpak.txt}"
BUILD_DIR="${CRESCENT_FLATPAK_BUILD_DIR:-$DIST_DIR/flatpak-build}"
REPO_DIR="${CRESCENT_FLATPAK_REPO:-$DIST_DIR/flatpak-repo}"

STAGED_BRIDGES=()

usage() {
  cat <<EOF
Build and verify the Crescent Flatpak bundle.

Usage: $0 [MODE] [OPTIONS]

Modes:
  (default), --build       Build dist/Crescent-<arch>.flatpak with flatpak-builder.
  --check-manifest         Validate manifest/helper files without Flatpak tools.
  --checksum [BUNDLE]      Write dist/SHA256SUMS.flatpak.txt for BUNDLE.
  --smoke [BUNDLE]         Install BUNDLE (--user) and run --version,
                           --help-engines and offscreen --ui-smoke.
  --install [BUNDLE]       Install BUNDLE with \`flatpak install --user --bundle\`.
  --help                   Show this help.

Environment:
  ARCH                     Target Flatpak arch (default: x86_64).
  CRESCENT_DIST_DIR        Output directory (default: <repo>/dist).
  CRESCENT_FLATPAK_BUNDLE  Override bundle path.
  CRESCENT_LUNABRIDGE_DIR  Directory containing prebuilt lunabridge{32,64}.exe.
EOF
}

note() {
  printf 'build-flatpak: %s\n' "$*"
}

die() {
  printf 'build-flatpak: error: %s\n' "$*" >&2
  exit 1
}

have() {
  command -v "$1" >/dev/null 2>&1
}

need_tool() {
  local tool="$1"
  local hint="$2"
  if ! have "$tool"; then
    printf 'build-flatpak: error: %s not found. %s\n' "$tool" "$hint" >&2
    return 1
  fi
}

check_manifest() {
  [ -f "$MANIFEST" ] || die "manifest not found: $MANIFEST"
  [ -x "$HELPER_SCRIPT" ] || die "host helper not executable: $HELPER_SCRIPT"
  [ -d "$BRIDGE_STAGE" ] || die "lunabridge staging directory missing: $BRIDGE_STAGE"
  bash -n "$HELPER_SCRIPT"
  grep -q "^app-id: $APP_ID\$" "$MANIFEST" || die "manifest app-id mismatch"
  grep -q "^runtime: " "$MANIFEST" || die "manifest runtime missing"
  grep -q "^sdk: " "$MANIFEST" || die "manifest sdk missing"
  grep -q "crescent-host-helper.sh" "$MANIFEST" || die "manifest does not install host helper"
  grep -q "io.github.aniviaflome.Crescent.desktop" "$MANIFEST" || die "manifest desktop entry missing"
  grep -q "io.github.aniviaflome.Crescent.metainfo.xml" "$MANIFEST" || die "manifest metainfo missing"
  # Optional deeper YAML validation when PyYAML is present (e.g. dev shell/CI).
  if have python3; then
    python3 - "$MANIFEST" <<'PY' || die "manifest YAML validation failed"
import sys
try:
    import yaml
except Exception:
    sys.exit(0)
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    data = yaml.safe_load(fh)
if not isinstance(data, dict):
    raise SystemExit("manifest is not a YAML mapping")
for key in ("app-id", "runtime", "sdk", "command", "finish-args", "modules"):
    if key not in data:
        raise SystemExit(f"manifest missing {key}")
if not isinstance(data.get("modules"), list) or not data["modules"]:
    raise SystemExit("manifest modules must be a non-empty list")
PY
  fi
  note "manifest and host helper checks passed"
}

stage_lunabridge() {
  mkdir -p "$BRIDGE_STAGE"
  local staged_source=""
  if [ -n "${CRESCENT_LUNABRIDGE_DIR:-}" ] \
     && [ -f "$CRESCENT_LUNABRIDGE_DIR/crescent-lunabridge32.exe" ] \
     && [ -f "$CRESCENT_LUNABRIDGE_DIR/crescent-lunabridge64.exe" ]; then
    staged_source="$CRESCENT_LUNABRIDGE_DIR"
  elif [ -f "$ROOT/result/share/crescent/lunabridge/crescent-lunabridge32.exe" ] \
     && [ -f "$ROOT/result/share/crescent/lunabridge/crescent-lunabridge64.exe" ]; then
    staged_source="$ROOT/result/share/crescent/lunabridge"
  fi
  if [ -n "$staged_source" ]; then
    local name
    for name in crescent-lunabridge32.exe crescent-lunabridge64.exe; do
      if [ ! -f "$BRIDGE_STAGE/$name" ]; then
        STAGED_BRIDGES+=("$BRIDGE_STAGE/$name")
      fi
      cp -f "$staged_source/$name" "$BRIDGE_STAGE/$name"
    done
    return
  fi
  if have i686-w64-mingw32-gcc \
     && have x86_64-w64-mingw32-gcc \
     && [ -f "$ROOT/csrc/crescent_lunabridge.c" ]; then
    local name
    for name in crescent-lunabridge32.exe crescent-lunabridge64.exe; do
      if [ ! -f "$BRIDGE_STAGE/$name" ]; then
        STAGED_BRIDGES+=("$BRIDGE_STAGE/$name")
      fi
    done
    i686-w64-mingw32-gcc -O2 -Wall -Wextra csrc/crescent_lunabridge.c \
      -o "$BRIDGE_STAGE/crescent-lunabridge32.exe"
    x86_64-w64-mingw32-gcc -O2 -Wall -Wextra csrc/crescent_lunabridge.c \
      -o "$BRIDGE_STAGE/crescent-lunabridge64.exe"
    return
  fi
  if have nix; then
    local out
    out="$(nix build --no-link --print-out-paths \
      ".#packages.${ARCH}-linux.lunabridge" 2>/dev/null | tail -n1 || true)"
    if [ -n "$out" ] \
       && [ -f "$out/share/crescent/lunabridge/crescent-lunabridge32.exe" ] \
       && [ -f "$out/share/crescent/lunabridge/crescent-lunabridge64.exe" ]; then
      local name
      for name in crescent-lunabridge32.exe crescent-lunabridge64.exe; do
        if [ ! -f "$BRIDGE_STAGE/$name" ]; then
          STAGED_BRIDGES+=("$BRIDGE_STAGE/$name")
        fi
        cp -f "$out/share/crescent/lunabridge/$name" "$BRIDGE_STAGE/$name"
      done
      return
    fi
  fi
  note "WARN: lunabridge Windows executables not found; Flatpak will still build but the host helper reports them missing (use Nix/#with-hook or set CRESCENT_LUNABRIDGE_DIR)."
}

cleanup_staged_bridges() {
  local path
  for path in "${STAGED_BRIDGES[@]:-}"; do
    if [ -n "$path" ]; then
      rm -f -- "$path"
    fi
  done
}

require_flatpak_builder() {
  need_tool flatpak-builder \
    "Install it (Debian/Ubuntu: sudo apt-get install flatpak-builder; Fedora: sudo dnf install flatpak-builder)." || return 1
}

require_flatpak() {
  need_tool flatpak \
    "Install Flatpak (Debian/Ubuntu: sudo apt-get install flatpak; Fedora: sudo dnf install flatpak)." || return 1
}

build_bundle() {
  check_manifest
  require_flatpak_builder || die "cannot build Flatpak without flatpak-builder"
  require_flatpak || die "cannot build Flatpak without flatpak"
  stage_lunabridge
  trap cleanup_staged_bridges EXIT
  mkdir -p "$DIST_DIR" "$BUILD_DIR" "$REPO_DIR"
  note "building $MANIFEST"
  flatpak-builder --force-clean --repo="$REPO_DIR" \
    "$BUILD_DIR" "$MANIFEST"
  flatpak build-bundle --arch="$ARCH" \
    "$REPO_DIR" "$BUNDLE" "$APP_ID"
  note "built $BUNDLE"
  ls -lh "$BUNDLE" 2>/dev/null || true
}

install_bundle() {
  [ -f "$BUNDLE" ] || die "bundle not found: $BUNDLE (run $0 first)"
  require_flatpak || die "cannot install Flatpak without flatpak"
  note "installing $BUNDLE"
  flatpak install --user --noninteractive --bundle "$BUNDLE"
}

checksum_bundle() {
  [ -f "$BUNDLE" ] || die "bundle not found: $BUNDLE (run $0 first)"
  have sha256sum || die "sha256sum not found"
  mkdir -p "$DIST_DIR"
  local base tmp
  base="$(basename "$BUNDLE")"
  tmp="$CHECKSUM_FILE.tmp"
  (
    cd "$(dirname "$BUNDLE")"
    sha256sum "$base" > "$tmp"
  )
  mv -f "$tmp" "$CHECKSUM_FILE"
  cat "$CHECKSUM_FILE"
}

smoke_bundle() {
  [ -f "$BUNDLE" ] || die "bundle not found: $BUNDLE (run $0 --build first)"
  require_flatpak || die "flatpak is unavailable; cannot smoke-test $BUNDLE"
  note "installing $BUNDLE for smoke test"
  flatpak install --user --noninteractive --bundle "$BUNDLE"
  local -a run_cmd=(
    flatpak run --command=crescent
    --env=QT_QPA_PLATFORM=offscreen
    --env=QT_QUICK_BACKEND=software
    --env=QML_DISABLE_DISK_CACHE=1
    "$APP_ID"
  )
  "${run_cmd[@]}" --version
  "${run_cmd[@]}" --help-engines
  "${run_cmd[@]}" --ui-smoke
  note "smoke test passed"
}

MODE="build"
while [ "$#" -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --build)
      MODE="build"
      shift
      ;;
    --check-manifest|--manifest-only)
      MODE="check"
      shift
      ;;
    --checksum|--hash)
      MODE="checksum"
      shift
      if [ "$#" -gt 0 ] && [ "${1#-}" = "$1" ]; then
        BUNDLE="$1"
        shift
      fi
      ;;
    --smoke)
      MODE="smoke"
      shift
      if [ "$#" -gt 0 ] && [ "${1#-}" = "$1" ]; then
        BUNDLE="$1"
        shift
      fi
      ;;
    --install)
      MODE="install"
      shift
      if [ "$#" -gt 0 ] && [ "${1#-}" = "$1" ]; then
        BUNDLE="$1"
        shift
      fi
      ;;
    --bundle)
      [ "$#" -ge 2 ] || die "--bundle requires a path"
      BUNDLE="$2"
      shift 2
      ;;
    -*)
      die "unknown option: $1 (see --help)"
      ;;
    *)
      die "unexpected argument: $1 (see --help)"
      ;;
  esac
done

case "$MODE" in
  build) build_bundle ;;
  check) check_manifest ;;
  checksum) checksum_bundle ;;
  smoke) smoke_bundle ;;
  install) install_bundle ;;
esac
