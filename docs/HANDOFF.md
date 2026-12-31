# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Sync and Inventory row memory — 2026-12-31, against `e827e524`

**Current state** — [O31–O35](M2_PLAN.md#memory-per-sync-and-inventory-row)
are proposed. After a [review](PERFORMANCE.md#row-memory-review--2026-12-31),
O31 shares equal results instead of releasing them and covers ordinary
Inventory checks. O34 splits into three commits. O35 is new and releases
scan file records after planning. O32 and O33 are unchanged. No product
or test edits.

**Verified** — The plan page renders with no warnings. Checked links and
diff. The review reproduced the [row study](PERFORMANCE.md#sync-and-inventory-row-memory--2026-12-31)
and [further trials](PERFORMANCE.md#further-row-memory-trials--2026-12-31)
closely on small inputs.

**Next** — Await scope decisions on O31–O35. O35 changes what a published
plan retains, and `tests/workflows/test_plan_review_limits.py` asserts the
exact scan objects. Reusing unchanged Plan nodes during selection cut peak
allocation in the further trials and has no row. Release remains proposed.
The [browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close)
and [workspace holds](M2_PLAN.md#workspace-holds) remain with their owners.

**In flight** — None.

**Not verified** — No integrated candidate, product suite, installed GUI,
release gates or external consumers of the full scan objects checked here.
Savings on repeat and executed Sync were not measured at 100,000 files.
