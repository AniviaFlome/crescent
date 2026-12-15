## Summary

<!-- Briefly describe what this PR changes and why. -->

## Checklist

- [ ] `ruff check src tests scripts` passes with zero warnings
- [ ] `pytest tests/ -q` passes (fast suite; default `-m "not slow and not benchmark"`)
- [ ] Slow/benchmark path checked when relevant: `pytest -m slow tests/test_benchmark_script.py -q`
- [ ] Offscreen QML smoke check (`--ui-smoke`) passes with zero QML warnings
- [ ] Added or updated tests for behavioral changes
- [ ] Updated `README.md` / `CHANGELOG.md` if user-facing behavior changed
