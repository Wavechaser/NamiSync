# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Browse and Locations performance — 2026-12-31, against `c60749db`

**Current state** — [O38–O42](M2_PLAN.md#browse-and-locations) join the
proposed [O31–O37](M2_PLAN.md#memory-per-sync-and-inventory-row).
O36 and O37 clarify disabled rows and exact reuse on reopen. Idle CPU,
WebView2 and the task rail stay out of scope. The user is fine
with O35, including its change to what a published plan retains, but
leaves it proposed so the builder can recheck it before acceptance.
No product or test edits.

**Verified** — Checked the register, links and diff. The
[Browse and Locations diagnostics](PERFORMANCE.md#browse-and-locations--2026-12-31)
and [row follow-up](PERFORMANCE.md#row-memory-follow-up--2026-12-31)
inform the proposals.

**Next** — The builder rechecks each row when its turn comes, starting
with O35. `tests/workflows/test_plan_review_limits.py` asserts the exact
scan objects O35 releases. Two trial ideas have no row because they
saved little: a separate record for rare Plan fields, and releasing the
shared tree's indexes early. Release remains proposed. The
[browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close)
and [workspace holds](M2_PLAN.md#workspace-holds) remain with their owners.

**In flight** — None.

**Not verified** — No integrated candidate, product suite, installed GUI,
release gates or external consumers of the full scan objects checked here.
Repeat and executed Sync were not measured at 100,000 files, nor O37
beyond 8,001 operations. Repeat O41 with matching navigation.
