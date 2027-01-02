# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M3 proposal and M2 leftovers — 2027-01-02, against `cbcac73c`

**Current state** — [M3_PROPOSAL](M3_PROPOSAL.md) indexes the outcomes
discussed with the user and suggests homes for M2's open work.
[PERFORMANCE](PERFORMANCE.md#copy-finishing--2027-01-02) holds the copy
finishing diagnostics. No product code changed.

**Verified** — Every relative link and anchor in the six changed documents
resolves, the plan page builds and its 23 tests pass. No other tests ran.

**Next** — The user decides whether to accept
[M2-R2](M2_PLAN.md#release), which reserves the `.namisync` folder and only
helps if it ships in M2. The destinations under
[Carried From M2](M3_PROPOSAL.md#carried-from-m2) are suggestions the user has
not confirmed. The user will choose the `RAIN` emoji in `about.js` at release.
M2-R1 remains proposed. The 19 open [BUGS](BUGS.md) entries are unchanged.

**In flight** — None.

**Not verified** — Overlapped finishing that batches by itself ran only with
raw file calls, never in the real executor, and the real executor was not
overlapped on a hard disk. The leftover review read M2_PLAN and the open BUGS
entries. It rechecked only a few items in code.
