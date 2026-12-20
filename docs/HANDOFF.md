# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-G2 and G3 desktop polish — 2026-12-21, against `fe2e0da6`

**Next** — B3c and B22 remain on hold. Drive letter resolution stays
deferred. The B3b findings remain for later review.

**Done** — [G2 and G3](M2_PLAN.md#segment-g--gui-polish) on `milestone2`.
Row navigation landed in `49afd5df`, recorded volume identity in `3560f4a8`.
Segment S remains closed.

**Verified** — All 59 headed tests passed at `3560f4a8`
after rerunning frame and isolation checks with the desktop idle and the
development window closed. At `fe2e0da6`, 10069 ordinary tests passed and
6 skipped.
The installed Locations journey exercises the shared keyboard behavior
through WebView2 and checks the serial at default and minimum window sizes.

**In flight** — None. Nothing pushed.

**Not verified** — A packaged release build, screen reader behavior and
forced 200% WebView zoom on Locations.
