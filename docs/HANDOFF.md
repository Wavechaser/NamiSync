# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Sync and Inventory row memory — 2026-12-31, against `34cbac72`

**Current state** — [O31–O37](M2_PLAN.md#memory-per-sync-and-inventory-row)
are proposed. O36 (Plan rows on selection) and O37 (reopened Syncs) are
new. O33 now covers the Inventory construction peak. The user is fine
with O35, including its change to what a published plan retains, but
leaves it proposed so the builder can recheck it before acceptance.
No product or test edits.

**Verified** — The plan page renders with no warnings. Checked links and
diff. The [follow-up](PERFORMANCE.md#row-memory-follow-up--2026-12-31)
compared every scratch variant with the product's own result.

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
Savings on repeat and executed Sync were not measured at 100,000 files,
nor O37 beyond 8,001 operations.
