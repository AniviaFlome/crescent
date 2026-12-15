#!/usr/bin/env bash
# Compile Qt .ts translation sources into runtime .qm catalogs.
#
# lrelease comes from Qt tools (available in `nix develop`, CI images with
# qttools, or PySide6). When it is unavailable the script keeps the committed
# .qm catalogs packaged in src/crescent/translations so builds/tests still work
# offline; set LRELEASE=/path/to/lrelease to force a specific binary.
set -euo pipefail
cd "$(dirname "$0")/.."

TS_DIR="src/crescent/translations"
if [ ! -d "$TS_DIR" ]; then
  echo "build-translations: missing $TS_DIR" >&2
  exit 1
fi

LRELEASE_BIN="${LRELEASE:-${CRESCENT_LRELEASE:-}}"
if [ -z "$LRELEASE_BIN" ]; then
  if command -v lrelease >/dev/null 2>&1; then
    LRELEASE_BIN="$(command -v lrelease)"
  elif [ -x ".venv/bin/pyside6-lrelease" ]; then
    LRELEASE_BIN=".venv/bin/pyside6-lrelease"
  fi
fi

shopt -s nullglob
ts_files=("$TS_DIR"/*.ts)
if [ "${#ts_files[@]}" -eq 0 ]; then
  echo "build-translations: no .ts files in $TS_DIR" >&2
  exit 1
fi

if [ -n "$LRELEASE_BIN" ] && "$LRELEASE_BIN" -version >/dev/null 2>&1; then
  for ts in "${ts_files[@]}"; do
    qm="${ts%.ts}.qm"
    echo "build-translations: $ts -> $qm"
    "$LRELEASE_BIN" -silent "$ts" -qm "$qm"
  done
  exit 0
fi

missing=0
for ts in "${ts_files[@]}"; do
  qm="${ts%.ts}.qm"
  if [ ! -s "$qm" ]; then
    echo "build-translations: lrelease unavailable and committed $qm is missing" >&2
    missing=1
  fi
done
if [ "$missing" -ne 0 ]; then
  echo "build-translations: install Qt lrelease (qt6.qttools) to regenerate catalogs" >&2
  exit 1
fi
echo "build-translations: lrelease not found; keeping committed .qm catalogs" >&2
