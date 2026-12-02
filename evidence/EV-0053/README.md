# EV-0053 — M2-A9e plan review from scan evidence remeasurement

These are diagnostic observations. They set no acceptance bound and make no
p95 claim. The review promise rests on the counted witnesses in
`tests/preflight/test_preflight.py` (fake and native observation counts
independent of operation count) and on [PREFLIGHT](../../docs/PREFLIGHT.md#repetition-and-freshness).
[PERFORMANCE](../../docs/PERFORMANCE.md#plan-review-from-scan-evidence--2026-12-03)
owns the method description and the result tables.

## Identities

| | Base | Candidate |
| --- | --- | --- |
| Product revision | `eaccee1e` (A9e opened, review observes per subject) | `5e466e63` (A9e product commit) |
| Product location | `build/a9e-remeasure/base-eaccee1e/`, from `git archive eaccee1e namisync` | the A9 worktree checkout |
| `namisync/` difference | | `modules/preflight.py` and `interfaces/cli.py` only |

- `summary.json` records, per side, that every file of the measured
  `namisync/` tree matched the commit's blob (325 files; text compared
  with CRLF normalized), and that the candidate's `namisync/` had no
  uncommitted change. Each sample also records the tree hash it imported.
- CPython 3.15.2 (`tags/v3.15.2:5e58eaa`, MSC v.1951 64 bit) from the main
  checkout's `.venv`, with `PYTHONPATH` and `sys.path[0]` set to the side's
  product location; each sample asserts that `namisync` was imported from it.
  The machine reports Intel64 Family 6 Model 183.
- Fixtures were written on the worktree's volume, F: (NTFS on a WD_BLACK
  SN850X NVMe), the volume of EV-0051's `build/a9-remeasure/`, which is
  inferred from it being the same A9 worktree.
- The agent shell sets `PYTHONDONTWRITEBYTECODE=1`; the batch cleared it and
  ran the samples without `-B`, so bytecode was cached as in normal use.
  Imports happen before the timed region either way.
- Isolated `LOCALAPPDATA` and `APPDATA` under `build/a9e-remeasure/appdata/`;
  no ledger or app data was opened.

## Drivers

`drivers/` holds the versions that produced every sample (`sample.py`'s hash
is in each sample) and the summary (`producer_hashes`).

- `fixture.py` writes one fixture and its manifest hash, and checks the
  fixture against it afterwards. `random` is EV-0051's native recipe
  (`probe.tree` random geometry, copied): n source and 0.3·n target files of
  100 bytes, n/50 directories per side, disjoint names. `mirror` is the
  design lane's all-NOOP shape: the same tree on both sides, n files over
  `--dirs` directories, equal size and mtime.
- `sample.py` runs one `run_plan` in a fresh process, instrumented like
  EV-0051's `native.py` (scanner, planner, observer, preflight and the
  workflow's adoption calls timed by wrappers; execution and persistence
  collaborators refuse). It checks completion, scan counts and the verdict.
  `--attribute` also times the observation filesystem's methods, times the
  candidate's destination length check alone on the reviewed plan, and runs
  execution-mode `observe` and `preflight` once on that plan.
- `batch.ps1` alternates base and candidate on one fixture (odd repeats base
  first), one fresh process per sample, and logs other Python processes at
  each sample's start and end. `run_all.ps1` writes each fixture just before
  its batch and checks it afterwards.
- `summarize.py` validates and writes `summary.json`; `table.py` prints the
  phase medians and attribution from it.

`samples.jsonl` holds all 40 raw samples, the per-case `results/*.jsonl`
concatenated in name order; attribution samples are the lines with a
`length_check` field.

## Method

| Case | Fixture | Samples per side |
| --- | --- | --- |
| Random 10k | 10,000 / 3,000 files, 200 / 60 directories | 5 |
| Random 30k | 30,000 / 9,000 files, 600 / 180 directories | 5 |
| Random 100k | 100,000 / 30,000 files, 2,000 / 600 directories | 3, plus 1 attribution |
| Mirror 20k | 20,000 files on both sides, 4,000 directories | 5, plus 1 attribution |

The random plans hold 13,250, 39,766 and 132,570 operations, all changed
(copy, trash, delete, mkdir); the mirror plan holds 20,000 NOOPs.
Fingerprints were equal across both sides and all samples of each case.
Every verdict was ready with no refusal. Base review observed 23,450, 70,366
and 234,570 subjects, and 3,972 on the mirror; the candidate observed none.
All four fixtures were unchanged afterwards. No other Python process was
present at any sample's start or end.

Phase split: scan is the two scanner calls, planner the planner call,
adoption the candidate, observed-world and verdict adoption calls, review
observation the observer call, review judgment the preflight call, and other
the rest of `run_plan`.

## Result

Medians in seconds, base → candidate (spread in `summary.json`):

| Case | Total | Review observation | Review judgment |
| --- | --- | --- | --- |
| Random 10k | 8.25 → 2.86 | 5.20 → 0.04 | 0.12 → 0.21 |
| Random 30k | 24.88 → 8.64 | 15.59 → 0.10 | 0.39 → 0.64 |
| Random 100k | 80.10 → 32.42 | 48.59 → 0.38 | 1.49 → 2.95 |
| Mirror 20k | 16.85 → 7.42 | 9.27 → 0.05 | 0.10 → 0.09 |

The attribution pair at 100k (83.69 → 30.05 s) splits the 53.6 s saving
into per-subject `stat` 48.8 s, other per-subject observer work 1.4 s,
orphan-temp enumeration 1.5 s and observed-world and verdict adoption
3.7 s, less 0.8 s more judgment and 0.9 s of variation in the unchanged
phases. The candidate's length check alone took 1.49 s over 132,570
changed operations. On the mirror pair (16.92 → 7.50 s) the temp
enumeration accounts for 8.4 of the 9.4 s saving and parent `stat` 0.9 s.

Execution-mode `observe` plus `preflight` on the reviewed 100k plan took
55.4 s on base and 52.2 s on the candidate (234,570 subjects each, `stat`
50.1 and 47.6 s), and 20.9 s on the mirror plan for both (43,972 subjects).

## Observed and inferred

Observed: every number above and in `summary.json`, derived from
`samples.jsonl` by `summarize.py`.

Inferred, not measured:

- That the 100k candidate spread (28.9–39.9 s) is machine variation: the
  slow sample's scanner (11.1 s) and planner (16.4 s) are unchanged code, and
  the base sample of the same repeat was slow in the same phases.
- That EV-0051's fixtures were on the same volume.

Unknown or not run: execution-mode adoption and any executor work (the
execution timing is observe plus preflight only); cold-cache scans; other
volumes or machines; the CLI and desktop entry points.

## Not retained

The per-case `results/*.jsonl` (concatenated into `samples.jsonl`), the
contention logs (summarized under `contention` in `summary.json`, all
clean), `run_all.log`, a 2k smoke run, the fixtures, and the base copy
and its archive (`git archive eaccee1e namisync` reproduces it).

## Rerun

Create `build/a9e-remeasure/` with `drivers/` copied from here, extract
`git archive eaccee1e namisync` into `build/a9e-remeasure/base-eaccee1e/`,
and create `results/` and `fixtures/` beside `drivers/`. From the
checkout at the candidate commit, run `pwsh -NoProfile -File
build/a9e-remeasure/drivers/run_all.ps1`, then `python
drivers/summarize.py` and `python drivers/table.py`. `batch.ps1` names the
interpreter path. The fixtures (222k files in total) stay in `fixtures/`;
delete them afterwards.
