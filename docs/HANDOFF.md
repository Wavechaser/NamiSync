# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M3 proposal and M2 leftovers — 2027-01-02, against `00a93c1a`

**Current state** — [M3_PROPOSAL](M3_PROPOSAL.md) indexes the outcomes
discussed with the user and suggests homes for M2's open work. Backup records
now belong in one `.namisync` folder at the drive root, and Sync, Baseline,
Rebaseline and Verify update them when they end.
[PERFORMANCE](PERFORMANCE.md#copy-finishing--2027-01-02) holds the copy
finishing diagnostics. No product code changed.

**Verified** — Every relative link and anchor in the changed documents
resolves, and the plan page builds. Its 23 tests passed before the last
M2_PLAN edit. CLI syncs on temporary folders reproduced
[BUG-0548](BUGS.md#bug-0548) and [BUG-0549](BUGS.md#bug-0549). No other tests
ran.

**Next** — [M2-R2](M2_PLAN.md#release) reserves that folder and stays proposed
by the user's choice. It only helps if it ships in M2. What goes in the folder
stays open until M3 starts. The destinations under
[Carried From M2](M3_PROPOSAL.md#carried-from-m2) are suggestions the user has
not confirmed. The user is still polishing the GUI and will choose the `RAIN`
emoji in `about.js` at release. M2-R1 remains proposed. [BUGS](BUGS.md) has 21
open entries. The user chose to record BUG-0548 and BUG-0549 without fixing
them (2027-01-02); no row owns either.

**In flight** — None.

**Not verified** — Overlapped finishing that batches by itself ran only with
raw file calls, never in the real executor, and the real executor was not
overlapped on a hard disk. The leftover review read M2_PLAN and the open BUGS
entries. It rechecked only a few items in code. Neither new bug was tried in
the desktop.
