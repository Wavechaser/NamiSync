# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## S9 headed verification — 2026-12-17, against `5bdf91d1`

**Next** — The [S9 desktop checks](M2_PLAN.md#test-simplification-and-exit)
passed. Reconcile the external review reported at `ea77d104` and any
later changes before closing S9. B remains paused. S10–S16 are proposals.

**Done** — `2b6ca81f` preserves a material startup failure when the
host has already exited. `68f8e39e` removes unstable directory allocation
sizes from snapshot comparisons, retaining directory timestamps and
file lengths and hashes. `5bdf91d1` checks published failures while
waiting for either native picker. Production code is unchanged.

**Verified** — All 55 headed cases passed across runs. The full run at
`68f8e39e` passed 45, including SH-G-2. Five frame cases lost foreground
to the Windows taskbar. Five shared a picker wait timeout. At `5bdf91d1`
all 24 frame and transport cases passed together, and 3,259 ordinary
Interfaces checks passed with eight workers. Both size limits still
hold by 116 product lines and three lines overall against `f928dbc2`.
Both advisory goals were missed.

**In flight** — The outcome of the external review is unknown. The
earlier capture failure receipt remains at `build/s5-frame-5576.json`
while S9 is open. No pending edits in this task. The pre-existing
worktree and branch `claude/m2-b12-b13-checkpoints-1350ee` remain untouched.
Nothing pushed.

**Not verified** — The full ordinary suite was last run at `8d71512b`.
One material host missed the five-second startup deadline. Two restored
frame samples in another run had correct hit codes but the wrong receiver
at adjacent button corners. The picker timeout
followed a browser TypeError during hostile bootstrap before the first
folder request. These failures did not recur on the affected reruns.
Their underlying causes remain unknown. See [INTERFACES](INTERFACES.md#desktop-ownership-traces)
for the creation fallback after 128 removals, exercised only under simulated churn.
