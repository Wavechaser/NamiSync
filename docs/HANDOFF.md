# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2 Segment C — C5 parked after fresh review, 2026-12-25, against `383c9e13`

**Done** — C3 and C4 remain delivered. C5's approved shared rule now
governs restored check actions. The fresh reviewer cleared it and found
a separate stale direction after Stop all. See the
[C5 proposal](M2_PLAN.md#recovery-checkpoints).

**Verified** — Both inventory browser probes and all 13 import contracts
passed. Installed Verify copied opened details without follow-up actions.
Open anyway then Resume all passed. After Stop all the target stayed empty
and the button disappeared, but the card still directed the user to it.

**Next** — [SCOPE](procedures/SCOPE.md#review-rounds) requires a decision
on the interrupted-load follow-up. Retain that decision when rebuilding
the C5 diff against `383c9e13`. Keep the current handoff. Do not merge
or cherry-pick either recovery commit.

**In flight** — `codex/wip-20261225-1837-c5` at `b13d0141` preserves
57 paths including the failing installed Stop all case. One checkout.
No unrelated changes. The ordinary run passed 11,617 with six skips
and two failures. The ledger SQL guard matched inserts into recovery's
owner and inputs tables. Limit its exception to those statements.
The startup log identifies the missing `quiesce_queue` method on the
logging test's service double.

**Not verified** — Corrections, full installed group, passing ordinary
rerun, final diff and integrated review. No foreground release suite or
benchmarks.
