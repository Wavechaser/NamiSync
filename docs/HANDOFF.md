# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Second Segment D review — 2026-12-27, against `6d4fa39b`

**Current state** — [Segment D](M2_PLAN.md#segment-d--look-before-syncing)
remains open on `milestone2`. A second adversarial review of D1–D9 found no
data loss, unauthorized write or false success. It logged
[BUG-0517](BUGS.md#bug-0517), [0518](BUGS.md#bug-0518),
[0519](BUGS.md#bug-0519), [0520](BUGS.md#bug-0520),
[0521](BUGS.md#bug-0521) and [0522](BUGS.md#bug-0522), all open. 0522 is
older than D. No product code or tests changed.

**Verified** — 462 related tests, the four headed Browse tests and all 13
import contracts passed. Private probes on the source tree covered hostile
names and dates, process death while recording, a held ledger, stale
adoption reviews, scan replacement and cancel, reopened tasks and the History
outcomes they could produce. M: and O: were scanned read-only.

**Context**
- An invalid path submitted during a scan cancels that scan, then is refused,
  leaving neither. Undecided, not logged as a defect.
- A path pasted with quotes (Copy as path) gets the generic refusal on both
  Browse cards.
- A process killed within about a second of recording can leave no History
  run. This is the documented [flush window](HISTORY.md), not a D defect.
- Any later scan or recorded comparison of either folder ends adoption
  eligibility until Rescan, so test Baseline before comparing.
- Browse probes on one volume block each other through volume custody.

**Next** — The user decides the
[proposed corrections](M2_PLAN.md#segment-d--look-before-syncing). The review
recommends 0517 to 0520 before D closes. Both mechanisms resemble earlier
ledger lines, so SCOPE asks for a proposed row. Keep the
[shared toggle](BUGS.md#bug-0513) and [rail styling](BUGS.md#bug-0510) for
later review. The separate D1 hardware investigation belongs to its
originating thread.

**In flight** — None.

**Not verified** — The full suite and installed journeys were not rerun.
Not tried: network drives, a sleeping hard disk, physical drive replacement,
real folder mounts, a ledger restore or reset beside an open comparison, the
Inventory page after an adoption, Sync on a folder holding NamiSync's data,
and release gates.
