# Ordinary verification and database opens

Local comparisons on 2026-12-28 under the gates in `de1738f4`. See
[methods and results](../../docs/PERFORMANCE.md#segment-o-comparisons)
and [validator output](verification.txt). Windows 11 build 26300 x64,
project CPython 3.15.2, SQLite 3.53.4, pytest 9.2.0, xdist 3.8.0.
Run both `check_*.py` files with the project interpreter to recheck the
retained samples. The manifest identifies the exact scripts and inputs.

## O6

Use the product, tools, tests and configuration of `8568020c`. The same
files were staged on `c2fae1ea` for all four observations. Separate GUI
proposal edits to the register and handoff were present throughout.
From the repository root, copy the scripts to a fresh `build/o67/` and
run `python build/o67/suite.py serial run1 run2 run3`. Use normal C:
temporary storage and an existing D:\namisync-suite-temp directory on
the local Optane volume without short names. Keep all other suites idle.
Time launch through exit including output, retries and cleanup. One
serial observation is the comparison point only.

`outcomes.py` records terminal categories independently of the runner.
Run `python build/o67/compact.py > build/o67/suite.json` to check the
original terminal arrays before discarding per-test records. Require
unique IDs, every short-name skip recovered exactly once, and identical
combined maps. Only generated pytest root and worker prefixes in
WinError 1314 paths vary. [The aggregate](suite.json) retains the raw
durations, sorted ID and outcome digests, remaining reasons and retry
counts. The separate checker compares these witnesses. Independent review
also reconciled the original arrays and confirmed private root cleanup.
Focused tests covered incomplete reports and fallback. The full runs
all used the fast volume.

## O7

Use `c2fae1ea` for the candidate. In the scratch directory extract
`git archive 694e159d namisync` under `base/` for A. Run
`python build/o67/opens.py > build/o67/opens.json` from the repository
root on F:. Use the project interpreter without optimization for the
driver. The parent opens both fixtures first to establish sidecars
before any measurement. [The samples](opens.json) identify each schema
by file hash. Each timed child reads both roles, ledger first. Separate
A and B children count in-memory SQLite connections by audit event.

The 612 targeted admission, migration and workflow tests passed.
Independent review exercised concurrent admission, same-size and
same-timestamp replacement, WAL-only changes, statistics and frozen
migrations. Refusals preserved files. O2 and the History release read
timers start inside already-open repositories. This comparison covers
admission plus one small read and close.
