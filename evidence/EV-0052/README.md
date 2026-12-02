# EV-0052 — M2-A9 task capacity profile and 128-bound remeasurement

These are diagnostic observations from single runs or a few repeats on one
machine. They set no acceptance bound and make no p95 claim.
[PERFORMANCE](../../docs/PERFORMANCE.md#task-capacity--2026-12-02) owns the
method description and the result tables, and [M2_PLAN](../../docs/M2_PLAN.md)
owns the bound decisions. This record holds the drivers, compact summaries and
identities behind them.

## Identities

| | Profile | Remeasurement |
| --- | --- | --- |
| Product revision | `60076534` (eager review loading) | `f3b05d38` (lazy review loading, bound 128, handler ceiling 144) |
| Package copies | `src-head` (task cap 48); `src-n256` (cap 256) | `src-f3b05d38` |
| Working location | `build/a9-capacity/` in the A9 worktree | same |
| Summary | `profile-summary.json` (30 UI runs, 4 row-memory reports) | `remeasure-summary.json` (13 UI runs) |

- The copies are disposable copies of the commit's `namisync/` tree,
  extracted from archives of the commits (`head.tar`, `f3b05d38.tar`).
  `src-head` and `src-f3b05d38` were compared with the commits' blobs at
  promotion and matched file by file (325 files, newlines normalized). `src-n256` differs from `src-head` in three constants only,
  kept in `n256-patch.diff`: `TASK_EFFECT_CAPACITY` and the `list_tasks`
  length check in `task_port.py` from 48 to 256, and the matching
  `bridge.js` check. It let the profile run 128 and 256 tasks on eager
  loading. The product has no 256-task build.
- `product-state.txt` is the checkout's `git status` at `60076534` when the
  profile started. It lists uncommitted planner edits that are not in the
  measured copy, which matches the commit.
- Runtime from the drivers' records: CPython 3.15.2, pywebview 6.2.1,
  pythonnet 3.2.1. The WebView2 runtime version and the machine were not
  recorded by the drivers; the machine is the reference machine
  ([PERFORMANCE](../../docs/PERFORMANCE.md#reference-profile-and-collection)),
  which is inferred, not observed.
- The harness imports `tools/performance` and
  `tests/interfaces/web/_startup_test_support.py` from the worktree checkout.
  At promotion `git status` showed both unmodified from `f3b05d38`; their state
  during the `60076534` runs was not checked.

## Drivers

`drivers/` holds the versions used for the `f3b05d38` runs and for the
summaries (their hashes are in each summary's `producer_hashes`).

- `capacity.py` launches one headed host (`capacity_child.py`) with a
  disposable package copy on `PYTHONPATH` inside a kill-on-close Job. It
  samples every Job member each second, drives the window through DevTools,
  and writes `result.json`, `events.jsonl`, `samples.jsonl` and `calls-*.json`.
  The child records bridge dispatches, the handler high-water, key reads and an
  optional handler ceiling by patching the disposable copy in process; no
  product file is edited.
- `run_m1.ps1`, `run_m345.ps1` and `run_f3.ps1` run the batches. `run_f3.ps1`
  waits up to 15 minutes for other Python processes to leave before each run
  and logs those still present at the end.
- `m2_rows.py` is the headless per-row memory run (no bridge or renderer).
  `make_fixture.py` writes its sources: n files of 32 bytes, 100 per
  directory.
- `summarize.py` (window medians), `calls.py`, `table.py`, `handles.py`
  (kernel handle census by object type), `report_f3.py` and `compact.py`
  reduce the run folders. `compact.py` wrote both summaries.
- `pre-f3b05d38/` holds the last versions of `capacity.py` and
  `capacity_child.py` before the `f3b05d38` edits (`capacity.py` last changed
  at 15:30, the child at 14:38, by file times). The profile runs started
  between 14:30 and 15:51, so earlier ones ran earlier versions of
  `capacity.py` that were not kept. `run_m345.ps1` is unchanged since 15:15.
  The first batch (the `m1-*` runs without an `-r` suffix) records no handle
  census; later runs do.

## Method

Each UI run builds N tasks from the backend, each planning (or executing) one
10-byte file, before the page loads, so the page's first task refresh adopts
them all (the host refuses page reloads), then holds a
30 s hands-off window. Medians come from 1 s samples of every Job member:
host is the larger `python.exe` of the pair that the venv launcher starts,
renderer is the WebView2 renderer role, and the job is the sum.

| Family | Question | State |
| --- | --- | --- |
| M1 | resources at N tasks | planned or executed |
| M2 | retained memory by row, 10k and 100k files | headless, one task |
| M3 | frame times with one running 10k-file execution (verify on) at N | planned, N-1 plus one running |
| M4 | live sessions L held by gated same-volume scans against a ceiling | live |
| M5 | adoption call counts, one selection and Plan-again rounds | planned |

The profile ran M1 and M3 at N of 1, 48, 128 and 256 with ceiling N+16 (the
default 64 up to 48), M5 at N of 128 and 256 with the unchanged ceiling 64,
and M4 at L and ceiling of 48/64, 64/64, 80/64, 80/96 and 256/272. The
remeasurement ran 128 tasks at ceiling 144 (M5 once at 64), L of 128, N of 1
and 126 for the Plan-again rounds, and three executed repeats.
`compact.py` keeps, per run: the
settled medians, adoption call and busy counts, the host handle census, the
lazy-loading check, and the M3, M4 and M5 blocks.

M2's stages are S0 empty, S1 plan released, S2 plan view opened with the
first 256-row window, S3 executed, S4 closed. `graph_bytes` is the sum of the
per-owner deep sizes of the registry, service and runtime owners (each owner
walked alone, plus the shared remainder). It counts Python objects, not
process memory; `private_mib` is the process private bytes. The 100k planned
run and both 10k runs used `tracemalloc`, which inflates their private bytes
and times; their `graph_bytes` match the untraced runs. Only
`m2-executed-100k` is untraced at 100k.

## Contention

`run_m1.ps1` and `run_m345.ps1` log the other Python processes present at each
START, and `run_f3.ps1` also logs them at each END. Each summary run carries
that as `contention` (process kinds only; two entries are usually one tool,
the venv launcher and its host).

- At START: `m1-n0` (a pytest run), `m1-planned-n1`, `m1-planned-n48` and
  `m1-planned-n128` (planner timing scripts), `m1-executed-n48` (another
  Python script) and `m1-executed-n256` (another script and `namisync sync`
  processes). The other runs list none.
- At END (`f3` runs only, which does not show the settled window overlapped):
  `f3-m1-planned-n128-r1`, `f3-m1-executed-n128-r2`, `f3-m5-planned-n1`,
  `f3-m5-planned-n126-planagain` and `f3-m5-planned-n128-r2` (a pytest run;
  `n1` also another script). `run_f3.ps1` records that `r2`'s settled window
  overlapped an unrelated pytest run, so `r3` repeated it.
- The `f3` batch script printed two null-`CommandLine` errors while polling
  (between `f3-m1-executed-n128-r2` and `f3-m3-n128`); those polls treated the
  process as absent.
- Profile runs have no END record, so overlap during or after a run is
  unknown. The runs `m5-planned-n128-c64-r2`, `m5-planned-n256-c64`,
  `m5-planned-n256-c64-r2` and `m4-live-l64-c64-r2` have no completion line in
  their log; their `result.json` says `complete: true`.

## Observed and inferred

Observed: every number in the summaries and in the PERFORMANCE section, each
derived from the run folders by `compact.py`.

Inferred, not measured:

- That handle growth in the eager runs comes from the Thread and Event
  handles of exited threads left for pythonnet finalizers. The census shows
  Thread and Event as 35% of the host's handles at one task and 79-93% at
  256 tasks, but no run isolated the cause. The count varied widely at one
  size (2,179 to 6,253 handles in the executed N of 256 repeats), which is
  consistent with collection timing.
- That the Plan-again rounds at 128 tasks (2 calls, cards unchanged) were
  refused at the task bound, since a new plan adds a task. The
  `f3-m5-planned-n126-planagain` rounds took the count to 128 and ran normally.
- That the machine is the reference machine.

Unknown or not run: the WebView2 runtime version; any run at 256 tasks after
`f3b05d38` (the product bound is 128); any machine other than this one;
run-to-run variation beyond the repeats listed.

## Not retained

Raw `samples.jsonl`, `events.jsonl` and `calls-*.json` of every run, the
fixtures (up to 100k files), the package copies (git reproduces them; the
`n256` copy is the patch above), the pre-`f3b05d38` copy of `run_m345.ps1`
(identical to the kept one), the smoke runs (`smoke-*`; `smoke-f3-01`
failed with a permission error on its own folder), and the earlier
`m1-planned-n1-r2` start that did not complete. `build/a9-capacity/` still
holds them until cleared.

## Rerun

Create `build/a9-capacity/` with `drivers/` copied from here, and
`src-head`, `src-n256` and `src-f3b05d38` holding the `namisync/` tree from
`git archive` of the named commit (copy `src-head`, then apply `n256-patch.diff`, a zero-context diff, with
`git apply --unidiff-zero` for `src-n256`). `capacity.py` expects this layout and the project interpreter.
Write the fixtures with `make_fixture.py` (10k and 100k rows under
`fixtures/rows-10k` and `fixtures/rows-100k`). Then run the batch scripts
from `drivers/` and `python -B compact.py <output-dir>`. `m2_rows.py` takes
`--source`, `--rows`, `--state`, `--tasks`, `--out`, `--trace` and
`--field-floor` (see its argument parser).
