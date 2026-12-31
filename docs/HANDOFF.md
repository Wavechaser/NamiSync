# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Sync and Inventory row memory — 2026-12-31, against `ac15c737`

**Current state** — [O31–O34](M2_PLAN.md#memory-per-sync-and-inventory-row)
are proposed. The [five follow-up studies](PERFORMANCE.md#further-row-memory-trials--2026-12-31)
are diagnostics only. No product or test edits. Segment D remains closed.

**Verified** — The board renders 210 checkpoints with no warnings. The
206 existing rows kept their order and statuses. Checked links and diff.
Scratch comparisons matched projections, integrity windows and saved
checkpoints, ordered results and History on the recorded inputs.

**Next** — Await scope decisions. Reusing unchanged Plan nodes during
selection saved more peak allocation than the modeled sparse layout
saved in retained memory. Retiring full scans would change the workflow
contract. Release remains proposed. The [browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close)
and [workspace holds](M2_PLAN.md#workspace-holds) remain with their owners.

**In flight** — None.

**Not verified** — No integrated candidate, product suite, installed GUI,
release gates or external consumers of the full scan objects checked here.
