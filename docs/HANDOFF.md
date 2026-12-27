# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Segment D finding validation — 2026-12-27, against `9e4c2dd7`

**Current state** — [Segment D](M2_PLAN.md#segment-d--look-before-syncing)
remains open. Confirmed BUG-0517 through BUG-0522. All six stay open
pending discussion. No product or test changes.

**Verified** — Private fixtures exercised Storage listing failures and
retries, adoption with maintenance, rollback and a lost commit result,
and start refusals through the desktop bridge. Both Sync Plan roots
reproduced [BUG-0522](BUGS.md#bug-0522). Desktop recovery and a Node
render of five saved cards confirmed [BUG-0521](BUGS.md#bug-0521)
across all four task kinds. Six focused Setup and comparison tests passed.

**Next** — Discuss the proposed corrections in the Segment D ledger.
Keep the prior review's unclassified cases in mind. Submitting an
invalid replacement during a scan can cancel that scan before refusal.
Both Browse cards give a generic refusal for paths pasted with quotes.
The [shared toggle](BUGS.md#bug-0513) and [rail styling](BUGS.md#bug-0510)
remain for later review. D1 hardware stays with its originating thread.

**In flight** — None.

**Not verified** — No new headed or installed runs, full suite, live
drives or Sync execution. Checked pre-D code by inspection. The previous
review ran the pre-D Inventory case. Listing delays and failures around
the adoption commit were injected.
