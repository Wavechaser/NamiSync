# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## FAT volume roots and Storage D15 — 2026-12-31, against `87fa0272`

**Current state** — [BUG-0543](BUGS.md#bug-0543) is fixed separately from
[D15](M2_PLAN.md#storage-completion-and-accounting-disclosure). Segment D
is closed. Storage keeps coverage gaps on the page, treats usable snapshots
as ready and explains unavailable drive breakdowns. No release or push.

**Verified** — The native exFAT O: scan found 10 files and 17 folders.
Additive plan-only Sync had 27 runnable operations from O: and one to O:.
Execution was disabled. Independent reviews, 13 import contracts and all
35 installed private desktop journeys passed. The serial suite passed
12,579 tests, then all 12 short-name retries passed on C:. Five symlink
privilege skips and an unreachable exFAT admin share remain.

**Next** — Release remains proposed. The
[browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close)
and [workspace holds](M2_PLAN.md#workspace-holds) remain with their owners.

**In flight** — None.

**Not verified** — Physical FAT or FAT32, a physically empty drive,
live drive removal, foreground desktop and release. O: stayed exFAT.
Drive accounting messages used fixtures. The installed Storage journey
checked a skipped junction, its notice and the ready card.
