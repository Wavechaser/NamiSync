# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-A12 maintainability follow-up — 2026-12-01, against `b5a6d346`

A12 is complete after the user-requested reopening. The URI fixture and
same-basename collection defects are fixed; 34 filenames and six large Python
families are reorganized. Setup/bulk scenarios run independently, probes share
native module loading, maintenance helpers share equivalent behavior, and the
test guide separates routine commands from detailed references.

The four outcome commits are `dd324eaa`, `cff4152a`, `aecdacef` and `b5a6d346`.
[M2-A12](M2_PLAN.md) owns scope and retain decisions;
[EV-0049](../evidence/EV-0049/README.md) owns verification and control results.
Final serial acceptance: 7764 passed, four existing privilege skips and 36
headed deselections; all 13 import contracts kept. Fresh outcome reviews and
the integrated maintainer-entry-point/xdist review passed. No product behavior
changed. Executor private access and database overlap were investigated;
their distinct retained guarantees did not justify public test hooks or
coverage deletion.

A7 remains accepted and not started; do not infer authorization to advance it
from this closeout. Lasting items remain in [Workspace Holds](M2_PLAN.md#workspace-holds),
[Unowned](M2_PLAN.md#unowned) (including the copied-dispatcher timing flake,
now in `tests/interfaces/web/test_inventory_tasks.py`), and M2-R1's v0.1.0
reset-guidance release note. The earlier builder assessment is preserved at
`b35b7152`; EV-0048 remains historical evidence for the first A12 delivery.

## In flight

None. All task changes are committed on `milestone2`; nothing was pushed and
no task worktree/branch was created. Task-owned `build/a12-followup/` output
was compacted into EV-0049 and removed. Pre-existing `.claude/worktrees/`
remains untouched under Workspace Holds.

## Not verified

Headed execution was not rerun: headed witness bodies and native harness
behavior did not change. Collection retains all 36 headed cases. Four
symlink/reparse-dependent cases remain unavailable under this host's
privileges. Bounded xdist is compatibility evidence, not whole-suite parallel
acceptance or a speed claim. No new performance claim is made.
