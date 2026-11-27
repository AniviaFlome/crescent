#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
unset QT_STYLE_OVERRIDE
if command -v nix >/dev/null 2>&1; then
  exec nix develop --option cores 4 --option max-jobs auto --command .venv/bin/python -m crescent "$@"
else
  exec python3 -m crescent "$@"
fi
