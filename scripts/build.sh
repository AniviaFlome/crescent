#!/usr/bin/env bash
# Build the nix package without pegging the CPU.
# Defaults to 2 cores / 2 parallel jobs; override with CRESCENT_CORES /
# CRESCENT_JOBS, e.g. CRESCENT_CORES=1 CRESCENT_JOBS=1 ./scripts/build.sh
set -euo pipefail
cd "$(dirname "$0")/.."
CORES="${CRESCENT_CORES:-2}"
JOBS="${CRESCENT_JOBS:-2}"
exec nix build \
  --option cores "$CORES" \
  --option max-jobs "$JOBS" \
  ".#${1:-default}" "${@:2}"
