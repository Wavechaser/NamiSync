# Segment O recovery, visibility and run opening

Measured on 2026-12-30. Baseline `85656e2a2299015ba186dcb09c4f6845abbce3f6`.
Candidate `ce937c420804e34503f912a376b99df810f5f830`. The same
product tree `6e12a79633696696fcc81c2dd4f5d896e9cc152c` was used
at `2de5f9d0` for the visibility trace and integrated review.
See [methods and results](../../docs/PERFORMANCE.md#recovery-visibility-and-run-opening--2026-12-30).
The exit receipts identify the machine, runtime, producer and validator.
All comparisons used that project interpreter and local F: storage.
The manifest binds the probes, raw samples and validator outputs here.

## Reproducing the comparisons

Use a clean checkout of the candidate, its project venv, and a fresh
`build/o8` for probes, outputs and disposable fixtures. Copy these
Python scripts there. Extract the baseline `namisync` and `tests`
trees from Git into `build/o8/before` and create its empty `build`
folder. Run with Python assertions enabled and bytecode writes disabled.
Run validators against the retained data, or the equivalent fresh files.

- O8 ran `locked.py` with a source root (`build/o8/before`, then `.`)
  and arguments `end/0 end/0.8 end/1.6 end/3.5 end/8 pause/1.6 pause/8 window/1.6 window/8`.
  Check both JSONL streams with `check_locks.py baseline.jsonl integrated.jsonl`.
  Columns in `lock-check.txt` are variant (0 earlier, 1 integrated),
  route, lock seconds, saved gap, final History items, save and return
  nanoseconds. An 8 s release timer outlasted retry exhaustion. The host
  trials let disposal finish. Recovery preceded every confirmed-end return
  on the candidate, with a sticky gap for the last three lock cases.
- O27 ran `visibility.py` from each source root. Check the streams with
  `check_visibility.py actions-before.jsonl actions-after.jsonl`. Each
  action committed 100 updates in one transaction instead of 100.
  The trace counts transactions containing updates separately from
  read-only identity checks through the writer. Each action led to the
  intended 100 final acknowledgement states.
- O28 ran `compare.py elapsed 100000 ABBAAB elapsed`, then
  `compare.py peak 100000 ABBAAB peak`. The Windows Job launcher
  starts a fresh child per letter. Each child uses the same candidate
  fixture helpers for both variants and records loaded product hashes,
  plan and selection, row, receipt, invocation counts and either elapsed
  nanoseconds or traced peak bytes. `validate.py elapsed peak` checks
  hashes against Git, invocation and replay facts, and all four median
  improvements. These times exclude real observation, preflight and copies.
- The [desktop exit gate](../../docs/PERFORMANCE.md#desktop-pause-at-session-end)
  used the unmodified `tools.performance.pause_gate` collector and
  independent validator at the candidate revision. The calibration and
  holdout JSON files and matching validation outputs are complete.
  No retries or discards. All five holdouts passed and reopened exactly.
  The service gate does not send a Windows session-end message.

## Integration and review

Independent reviews covered all three diffs and the comparisons. O8 was
committed directly on `milestone2` as `00ae8b5d`. Detached worktrees
`build/opt28` and `build/opt27` started at the baseline. Cherry-picks
integrated `3145f7de` as `d3349b0f` and `3bdfdfbb` as `2de5f9d0`,
respectively. Review restored the location-ID warning during maintenance
and confirmed that a retry must use the selected databases. Focused runs
passed 374 exit and recovery cases, 207 recording and workflow cases,
80 visibility cases and 14 follow-up CLI checks.

A fresh reviewer first exercised CLI and desktop task service behavior
without the diff. Concurrent actions, stale rows and an independent
Restore left the expected state. A simulated lost COMMIT response left
all 1,203 rows unresolved with no detailed counts. After the Restore,
replay returned the same unknown disposition without changing the ledger.
Fresh-process Resume preserved five published file identities and finished
130 real copies byte-for-byte. The exit case reported degraded audit.
Ordinary Pause retained healthy audit. An unknown tag prevented further
copies and left the ledger run unfinished. No actual Windows sign-out.
