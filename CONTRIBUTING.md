# Contributing to Crescent

Thanks for your interest in contributing to Crescent!

## Development Setup

Crescent targets **Python 3.11–3.12**. On NixOS (or Linux with Nix installed), use the provided dev shell:

```bash
nix develop
source .venv/bin/activate
pip install -e '.[ocr,portal,dev]'
```

Without Nix, create a Python 3.11 or 3.12 virtual environment and install the editable package:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]' rapidocr-onnxruntime==1.4.4 onnxruntime opencv-python-headless
pip install --no-deps --upgrade --force-reinstall 'opencv-python-headless>=4.8'
```

## Running Checks

Before opening a pull request, make sure linting, tests, and the offscreen QML smoke check all pass:

```bash
# Lint (pinned ruff 0.17 ruleset)
nix develop -c .venv/bin/python -m ruff check src tests scripts

# Unit + QML smoke tests
nix develop -c .venv/bin/python -m pytest tests/ -q

# Standalone offscreen QML smoke check (any QML warning fails it)
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software QML_DISABLE_DISK_CACHE=1 \
  ./scripts/run.sh --ui-smoke
```

If you have Nix installed, you can also verify the full package and sandboxed check derivation:

```bash
./scripts/build.sh
nix build .#checks.x86_64-linux.default
```

## Guidelines

- Keep pull requests focused and include unit tests for behavioral changes.
- Preserve existing QML `objectName` contracts verified by `tests/test_qml_smoke.py`.
- Follow the project's fail-soft error handling for optional backends (portal, overlay child, OCR engines, hooks, TTS, clipboard) so missing host libraries never crash the GUI thread.
- Do not add dependencies that auto-install or auto-start Ollama or download large models without user action.

## License

By contributing, you agree that your contributions will be licensed under the **GNU General Public License v3.0 (GPL-3.0-only)** — see [LICENSE](LICENSE).
