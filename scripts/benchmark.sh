#!/usr/bin/env bash
# Run Crescent's OCR + translation benchmark inside the Nix dev shell.
# Examples:
#   ./scripts/benchmark.sh                         # OCR (most-used) + translation
#   ./scripts/benchmark.sh --no-translate          # offline OCR only
#   ./scripts/benchmark.sh --suite translate       # translation only
#   ./scripts/benchmark.sh --suite all --verbose   # full suite + breakdowns
set -euo pipefail
cd "$(dirname "$0")/.."
if command -v nix >/dev/null 2>&1; then
  exec nix develop --option cores 4 --option max-jobs auto --command .venv/bin/python scripts/benchmark.py "$@"
else
  exec python3 scripts/benchmark.py "$@"
fi
