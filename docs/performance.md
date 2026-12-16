# Performance benchmarks, budgets, and soak testing (0.2.0)

Crescent ships a measurement harness (`scripts/benchmark.py`) and a long-running
soak driver (`scripts/soak_test.py`) so performance regressions are visible and
fail CI when they cross the budgets below. Both tools emit machine-readable JSON
and use explicit exit codes. See [install.md](install.md) for packaging choices
(Flatpak/Nix/Lite), [troubleshooting.md](troubleshooting.md) for diagnostics and
runtime overrides, and [README.md](../README.md) for the feature overview.
This file (`docs/performance.md`) is the canonical budget reference used by the
scripts and CI.

Run everything inside the dev shell from the repository root (or use the
wrapper `./scripts/benchmark.sh ARGS...`, which runs `scripts/benchmark.py` in
the dev shell). `--help` on either script lists every flag:

```bash
# Benchmark baselines / budgets (offline, no network)
nix develop -c .venv/bin/python scripts/benchmark.py \
  --suite perf --check-budgets --json bench.json

# OCR + translation benchmarks (existing suites)
nix develop -c .venv/bin/python scripts/benchmark.py \
  --models bundled --sets jp --runs 1 --json ocr.json

# Optional full 1-hour soak (or a short smoke)
nix develop -c .venv/bin/python scripts/soak_test.py \
  --duration 3600 --json soak.json
nix develop -c .venv/bin/python scripts/soak_test.py --short

# Fast benchmark/soak unit tests + slow opt-in subprocess tests
# (slow tests are excluded from the default pytest selection)
nix develop -c .venv/bin/python -m pytest tests/test_benchmark.py -q
nix develop -c .venv/bin/python -m pytest -m slow \
  tests/test_benchmark_script.py -q
```

`scripts/benchmark.py` defaults to `--suite ocr,translate`; pass `--suite perf`
for the offline `startup,latency,cache,ui` set, `--suite all` for every suite
(including `ocr,pipeline,translate`), `--suite startup,latency,cache,ui` for an
explicit subset, `--no-translate` to keep OCR/Translate offline, `--download`
to fetch missing OCR presets once, and `--models`/`--sets`/`--styles`/`--runs`
to narrow the OCR matrix. `--startup-runs`, `--cache-entries`, `--cache-hits`,
and `--ui-runs` control per-suite repetitions. Exit code is 0 unless the harness
fails or `--check-budgets` (`--enforce-budgets`) is set and a measured metric
exceeds a budget; a bad model or failing provider is data, not an error.
`scripts/soak_test.py` supports `--duration`, `--cycles`, `--warmup`,
`--sample-every`, `--short`, `--keep-temp`, `--json` (`-` for stdout),
`--check-budgets`/`--no-check-budgets`, and budget overrides
(`--budget KEY=VALUE`, `--rss-budget-mb`, `--fd-budget`, `--thread-budget`).

Suites:

* `startup` — cold subprocess UI smoke, controller init, module import,
  config/profile load.
* `latency` — capture-to-OCR and per-stage latency on 720p VN frames, legacy
  full-frame PNG capture vs raw-frame capture (new BGRx path), and static-scene
  tick CPU (portal signature + FrameGate at the analysis cadence).
* `cache` — translation-cache put, memory hit, SQLite disk hit, miss latency
  (schema v2 keys, WAL).
* `ui` — history add/update, overlay payload update, provider status, stats
  record, and page-switch interaction latency.
* `ocr`, `pipeline`, `translate` — the existing accuracy/throughput suites
  (default `--suite` is `ocr,translate`).
* `perf` is shorthand for `startup,latency,cache,ui`; `all` also includes the
  existing OCR/pipeline/translate suites. The opt-in CI slow job runs
  `tests/test_benchmark_script.py` on schedule/manual dispatch.

## Pass/fail budgets

`scripts/benchmark.py --check-budgets` exits `1` when any measured metric
exceeds the budget below; the JSON report always contains a `budgets` object
with `ok`, `checks`, `failures`, `missing`, and `thresholds`. Individual
thresholds can be overridden for experiments with `--budget KEY=VALUE`
(repeatable).

| Metric key | Budget | Unit | Meaning |
|---|---:|---|---|
| `startup.ui_smoke_ms` | **5000** | ms | **Startup target:** cold offscreen `crescent --ui-smoke` launch (process start to clean exit) |
| `startup.import_ms` | 3000 | ms | Cold import of `crescent.ui.controller` in a fresh interpreter |
| `startup.controller_init_ms` | 4000 | ms | `AppController(headless=True)` construction after Qt imports |
| `startup.config_load_ms` | 200 | ms | `AppConfig.load()` from the isolated config directory |
| `startup.profile_load_ms` | 200 | ms | `Profile.load()` from the isolated config directory |
| `latency.capture_p95_ms` | 100 | ms | Capture crop (portal raw frame) p95 |
| `latency.capture_to_ocr_p50_ms` | 500 | ms | Capture → OCR median on 720p frames, bundled model |
| `latency.capture_to_ocr_p95_ms` | 1000 | ms | Capture → OCR p95 on 720p frames, bundled model |
| `static_scene.cpu_pct` | **5** | % of one core | **Static-scene CPU:** portal signature + FrameGate tick at a 100 ms analysis tick (10 Hz) |
| `cache.memory_hit_p95_ms` | 2 | ms | Translation-cache in-memory LRU hit p95 |
| `cache.disk_hit_p95_ms` | 20 | ms | Translation-cache SQLite/WAL hit p95 |
| `cache.put_p95_ms` | 25 | ms | Translation-cache put (memory + SQLite commit) p95 |
| `cache.miss_p95_ms` | 20 | ms | Translation-cache miss p95 |
| `ui.interaction_p95_ms` | 100 | ms | Worst per-operation p95 across history, overlay, stats, provider and page switches |

### Soak thresholds (1-hour run)

`scripts/soak_test.py` compares end-of-run growth against the post-warmup
baseline and exits `1` on any failure (use `--no-check-budgets` to report only;
thresholds can be overridden with `--budget KEY=VALUE`,
`--rss-budget-mb`, `--fd-budget`, `--thread-budget`).

| Metric key | Budget | Unit | Meaning |
|---|---:|---|---|
| `rss_growth_mb` | **64** | MiB | RSS growth from post-warmup baseline to end of 1-hour run |
| `fd_growth` | **8** | file descriptors | Open FD growth from baseline (no leaked capture/cache/log handles) |
| `thread_growth` | **2** | threads | Live thread growth from baseline (no runaway worker/overlay threads) |

The soak driver runs real pure components each cycle in an isolated temp config
directory: raw-frame `CaptureService` crop, `TranslationPipeline` with a
deterministic stub OCR/translator plus the real `TranslationCache`, bounded
`History` add/update/save/load, real `LayerOverlay` payload construction with a
no-op child sink, and `AppConfig`/`Profile` save/load. Temp files, sqlite
connections, overlay handles, and `XDG_CONFIG_HOME` are restored in `finally`
even when a cycle raises.

## Measured baseline and before/after

Measured on the development container (x86-64 Linux, Python 3.12 dev shell,
offscreen Qt software backend, bundled RapidOCR, clean 1280×720 VN frames,
single run; timings vary with CPU load):

| Measurement | Before (legacy path / derived) | After (current raw-frame + coalesced UI) | Budget |
|---|---:|---:|---:|
| 720p capture crop (full-frame PNG encode vs raw-frame crop) | 1.714 ms | 0.192 ms | capture p95 ≤ 100 ms |
| Static-scene CPU at 10 Hz (naive OCR-every-tick vs FrameGate) | ~73.5% (derived from measured OCR p50 73.5 ms per 100 ms tick) | 1.14% (1.141 ms/tick) | ≤ 5% |
| Capture → OCR latency (720p, bundled model) | ~75.2 ms (legacy PNG capture + OCR) | 73.5 ms p50 / 74.5 ms p95 | p50 ≤ 500 ms / p95 ≤ 1000 ms |
| Cold UI startup (`--ui-smoke`) | — (new harness) | 1483 ms | ≤ 5000 ms |
| Module import / controller init | — | 256 ms / 337 ms | ≤ 3000 / 4000 ms |
| Config / profile load | — | 0.39 ms / 0.29 ms | ≤ 200 / 200 ms |
| Cache memory hit p50 / p95 | — | 0.0075 / 0.0138 ms | p95 ≤ 2 ms |
| Cache disk hit p50 / p95 | — | 0.0132 / 0.031 ms | p95 ≤ 20 ms |
| Cache put p50 / p95 | — | 0.0685 / 0.1186 ms | p95 ≤ 25 ms |
| UI interaction worst p95 (page switch) | — (new harness) | 1.65 ms | ≤ 100 ms |
| Soak short run (20 cycles) RSS / FD / thread growth | — | 0.039 MiB / 0 / 0 | 64 MiB / 8 / 2 per hour |

The "before" capture row is measured by timing the retained legacy
`CaptureService._portal_png` path in the same process as the raw-frame crop in
the `latency` suite; the static-scene before value is the measured OCR latency
paid on every tick without FrameGate gating. The `latency` report includes
`legacy_png_capture_p50_ms`, `raw_capture_p50_ms`, and `static_scene` alongside
the capture-to-OCR samples so this comparison remains reproducible.

## Machine-readable result schema

`benchmark.py --json out.json` writes one JSON object containing:

* `suites`, `runs`, `font`, `ok`
* `startup`: `import_ms`, `config_load_ms`, `profile_load_ms`,
  `controller_init_ms`, `ui_smoke_ms` (plus p95 variants)
* `latency`: `samples`, `capture_p50_ms`, `capture_p95_ms`, `ocr_p50_ms`,
  `ocr_p95_ms`, `capture_to_ocr_p50_ms`, `capture_to_ocr_p95_ms`,
  `legacy_png_capture_p50_ms`, `raw_capture_p50_ms`, `static_scene`
* `static_scene`: `cpu_pct`, `cpu_ms_per_tick`, `wall_ms_per_tick`,
  `tick_interval_ms`, `ticks`, `frame_width`, `frame_height`
* `cache`: `put_*`, `memory_hit_*`, `disk_hit_*`, `miss_*`, `stats`
* `ui`: per-operation `*_p50_ms` / `*_p95_ms`, `interaction_p95_ms`
* `budgets`: `ok`, `passed`, `checks` (`metric`, `value`, `threshold`, `unit`,
  `ok`), `failures`, `missing`, `thresholds`

`soak_test.py --json out.json` (or `--json -` for stdout) writes `schema`,
`ok`, `elapsed_s`, `cycles`, `warmup_cycles`, `baseline`, `final`, `peak`,
`rss_growth_mb`, `fd_growth`, `thread_growth`, peak-growth companions,
periodic `samples`, and the same `budgets` / `budget_checks` / `failures`
structure. Exit codes: `0` success, `1` budget failure or cycle/setup error.
