# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2 Browse D4 — 2026-12-27, against `b3a53830`

**Done** — [Segment D](M2_PLAN.md#segment-d--look-before-syncing) remains
open. D1–D4 are complete. The four reopened outcomes shipped. Browse reuses
tree indexes, looks up reviewed rows directly and releases dismissed previews.
Cancellation during readback preserves each confirmed write. The
[read study](PERFORMANCE.md#recorded-comparison-and-adoption-evidence)
supports keeping the existing Inventory representation.

**Verified** — Independent reviews, 11,972 ordinary passes with six skips,
13 import contracts and 28 installed private journeys. The suites ran
separately. An independent command probe confirmed all 405 scoped writes
and one History summary while preserving other eligible files.

**Next** — No later row authorized. [BUG-0510](BUGS.md#bug-0510) on selected
rail contrast and [BUG-0506](BUGS.md#bug-0506) on Forget review remain separate.

**In flight** — No D4 work. The separate read-only D1 hardware investigation
belongs to its originating thread. Its status is unknown here.

**Not verified** — Physical drive removal, OS contrast switching or release
gates. Offline coverage uses simulated unavailable roots and mounts.
[Dismissal](BRIDGE.md#browse-values) can wait for the next preview or
comparison retirement if the cleanup request cannot reach the host.
