# EV-0051 — M2-A9 planner scaling investigation and remeasurement

These are diagnostic observations. They set no acceptance bound and make no
p95 claim. The A9a and A9b complexity claims rest on the counted call-event
witnesses in `tests/planner/test_planner.py` and
`tests/core/test_scan_plan_contracts.py`, and on the bounds in
[PLANNER](../../docs/PLANNER.md). [PERFORMANCE](../../docs/PERFORMANCE.md#planner-scaling--2026-12-02)
owns the method description and the result tables.

## Identities

| | Investigation | Remeasurement |
| --- | --- | --- |
| Product revision | `3336a991` (before A9a) | `03e6c7c3` (A9a and A9b) |
| Working location | `build/a9-planner-investigation/` in the main checkout | `build/a9-remeasure/` in the A9 worktree |
| Summary | `investigation-summary.json` | `remeasure-summary.json` |

Both runs used CPython 3.15.2 (`tags/v3.15.2:5e58eaa`, MSC v.1951 64 bit) on
the reference machine (Intel64 Family 6 Model 183), with NTFS fixtures for the
native runs. Each summary's `producer_hashes` lists the SHA-256 of every driver
present when it was produced. Most drivers are byte-identical between the two
runs. `summarize.py` differs because the remeasurement dropped a check that
asserted the base's quadratic `is_relative_path_descendant` call count and
profiled the new helpers instead. `compare.py` exists only in the remeasurement.

`drivers/` holds the remeasurement's copies, whose hashes match
`remeasure-summary.json`.

- `batch.py` runs the in-memory `baseline`, `variants` and `profiles` matrices
  through `probe.py` in fresh child processes.
- `native_batch.py` runs `native.py` at 10k, 30k and 100k source files.
- `summarize.py` validates every sample's operation counts against its fixture,
  and checks that fingerprints are stable within each case.
- `compare.py` prints the before and after medians from the two summaries.

## Rerun

Copy `drivers/` to `build/<name>/` two levels below the checkout root.
`probe.py` puts the checkout first on `sys.path` from that position. Create
`results/` and `fixtures/` beside the drivers, then run the following with the
project interpreter:

```powershell
python -B batch.py baseline
python -B batch.py variants
python -B batch.py profiles
python -B native_batch.py
python -B summarize.py
```

`compare.py` reads the investigation summary from an absolute path, which must
be edited to point at `investigation-summary.json`. The native fixtures
(182k files in total) are left in `fixtures/`; delete them afterwards.

## Result

The remeasurement validated 94 fixture outcomes in 34 timing groups and 3
native sizes. Between the two runs:

| Measurement | Investigation | Remeasurement |
| --- | --- | --- |
| Native random 100k/30k, total | 275 s | 83 s |
| Native random 100k/30k, planner | 194 s | 12.3 s |
| Blocked 10k selection | 11.6 s | 0.07 s |
| Rename 10k planner | 5.7 s | 0.65 s |
| Empty-directories 1k planner | 3.7 s | 0.02 s |

The cases A9 did not target were unchanged within run-to-run variation, which
was 15–18% on the untouched scanner and observation phases.
