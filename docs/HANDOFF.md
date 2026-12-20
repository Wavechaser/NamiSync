# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-G1 GUI polish — 2026-12-20, against `08cacba6`

**Next** — Discuss keyboard navigation and drive letters with the user.
B3c and B22 stay on hold. The page for pruning remains undecided.
Automatic pruning needs discussion before implementation.

**Done** — [G1](M2_PLAN.md#segment-g--gui-polish) on `milestone2`.
The page split landed in `d92ca839`, the right pane in `51470ac2`.

**Verified** — At `51470ac2`, 10083 ordinary tests passed, 6 skipped and
all 59 headed tests passed. Independent review ran the installed History
and maintenance journeys. After the wording correction in `08cacba6`,
268 affected checks and the installed maintenance journey passed again.

**Context** — The four affected tables share row-action mode in
`data_table.js`. Only Locations has a Volume column. History already
shows recorded paths. Leave the fallback alone. B3b findings BUG-0444
through BUG-0446 remain open for later review. Start with
[backup eviction after a clock change](BUGS.md#bug-0444).

**In flight** — None. Nothing pushed.

**Not verified** — A packaged release build, screen reader behavior and forced 200% WebView zoom on Locations.
