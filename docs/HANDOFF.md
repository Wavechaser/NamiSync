# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-S maintenance simplification plan — 2026-12-20, against `94c5eadd`

**Next** — [S23](M2_PLAN.md#maintenance-simplification) is the first
proposal. [S29](M2_PLAN.md#database-file-cleanup) can proceed independently.
Settle each row with the user before implementation. B3c and B22 remain
on hold. G1's keyboard and drive letter discussion remains open.

**Done** — Reopened S18 on `milestone2` and proposed S23–S31.
[DEFENSE §3.3](DEFENSE.md#33-proportionate-error-handling) and SCOPE
separate error handling responsibilities. T1 and §6 now require
recovery guidance only where necessary.

**Verified** — Rendered the 97-row plan board and checked the S rows,
links and diff. The two earlier S18 closes remain in the register.

**Context** — BUG-0441 stays deferred. S29 takes BUG-0444. BUG-0445
and BUG-0446 remain open. B3c still needs the pruning page decision
and a discussion before automatic pruning.

**In flight** — None. Nothing pushed.

**Not verified** — Documentation only. No product tests or GUI runs
in this session. G1's packaged build, screen reader and forced 200% zoom
on Locations remain unverified.
