# Performance and budgets

Crescent ships `scripts/benchmark.py` for performance checks and
`scripts/soak_test.py` for long-run stability checks. Both emit JSON and use
exit codes for budget failures. `docs/performance.md` is the canonical budget
reference used by CI.

```bash
nix develop -c .venv/bin/python scripts/benchmark.py \
  --suite perf --check-budgets --json bench.json

nix develop -c .venv/bin/python scripts/benchmark.py \
  --models bundled --sets jp --runs 1 --json ocr.json

nix develop -c .venv/bin/python scripts/soak_test.py --duration 3600 --json soak.json
nix develop -c .venv/bin/python scripts/soak_test.py --short

nix develop -c .venv/bin/python -m pytest tests/test_benchmark.py -q
nix develop -c .venv/bin/python -m pytest -m slow tests/test_benchmark_script.py -q
```

`benchmark.py` defaults to `--suite ocr,translate`. Use `--suite perf` for
`startup,latency,cache,ui`, `--suite all` for every suite, `--no-translate` for
offline runs, and `--download` to cache missing OCR presets. Other options
include `--models`, `--sets`, `--styles`, `--runs`, `--startup-runs`,
`--cache-entries`, `--cache-hits`, `--ui-runs`, `--budget KEY=VALUE`, and
`--json`. Exit code is 0 unless the harness fails or `--check-budgets` finds a
budget failure.

`soak_test.py` supports `--duration`, `--cycles`, `--warmup`, `--sample-every`,
`--short`, `--keep-temp`, `--json`, `--check-budgets`, `--no-check-budgets`,
`--budget KEY=VALUE`, `--rss-budget-mb`, `--fd-budget`, and `--thread-budget`.

Suites: `startup`, `latency`, `cache`, `ui`, `ocr`, `pipeline`, `translate`,
`perf`, and `all`.

## Benchmark budgets

| Metric key | Budget | Unit |
| --- | ---: | --- |
| `startup.import_ms` | 3000 | ms |
| `startup.config_load_ms` | 200 | ms |
| `startup.profile_load_ms` | 200 | ms |
| `startup.controller_init_ms` | 4000 | ms |
| `startup.ui_smoke_ms` | 5000 | ms |
| `latency.capture_p95_ms` | 100 | ms |
| `latency.capture_to_ocr_p50_ms` | 500 | ms |
| `latency.capture_to_ocr_p95_ms` | 1000 | ms |
| `static_scene.cpu_pct` | 5 | % of one core |
| `cache.memory_hit_p95_ms` | 2 | ms |
| `cache.disk_hit_p95_ms` | 20 | ms |
| `cache.put_p95_ms` | 25 | ms |
| `cache.miss_p95_ms` | 20 | ms |
| `ui.interaction_p95_ms` | 100 | ms |

## Soak budgets

`soak_test.py` compares end-of-run growth with the post-warmup baseline and
exits 1 on any failure. `--no-check-budgets` reports without failing.

| Metric key | Budget | Unit |
| --- | ---: | --- |
| `rss_growth_mb` | 64 | MiB |
| `fd_growth` | 8 | file descriptors |
| `thread_growth` | 2 | threads |

## JSON output

`benchmark.py --json out.json` writes `suites`, `runs`, `font`, `ok`, startup
and latency metrics, cache metrics, UI metrics, and a `budgets` object with
`ok`, `passed`, `checks`, `failures`, `missing`, and `thresholds`.

`soak_test.py --json out.json` writes `schema`, `ok`, elapsed and cycle data,
baseline and final samples, `rss_growth_mb`, `fd_growth`, `thread_growth`,
`budget_checks`, `budgets`, and `failures`. Exit codes: 0 on success, 1 on
budget or setup failure.
