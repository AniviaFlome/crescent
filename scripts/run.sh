#!/usr/bin/env bash
# Launch the dev checkout without packaging. All arguments pass through to
# `python -m crescent`, for example ./scripts/run.sh --ui-smoke,
# ./scripts/run.sh --help-engines, or ./scripts/run.sh --ocr-once.
# On Nix systems this runs the dev-shell .venv Python; otherwise system python3.
set -euo pipefail
cd "$(dirname "$0")/.."
unset QT_STYLE_OVERRIDE
if command -v nix >/dev/null 2>&1; then
  exec nix develop --option cores 4 --option max-jobs auto --command .venv/bin/python -m crescent "$@"
else
  exec python3 -m crescent "$@"
fi
