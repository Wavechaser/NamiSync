# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-G7 through G9 presets — 2026-12-21, against `223f050c`

**Next** — B3c and B22 remain on hold. Drive letter resolution and
review of B3b findings remain deferred.

**Done** — [G7–G9](M2_PLAN.md#segment-g--gui-polish) on `milestone2`.
Setup opens a temporary last row for Save preset. Edit handles reorder
one type at a time, using the existing presets file. Routine progress
and success messages are silent.

**Verified** — 10,082 ordinary tests passed with 6 skipped.
The installed gate passed 58 of 59 at `223f050c`. Setup missed online
hover, then offline pointer feedback on retry. All 16 private-desktop
journeys passed, including Setup. The cause remains unconfirmed.

**In flight** — None. Nothing pushed.

**Not verified** — A packaged release build, touch input, screen readers
and forced 200% WebView zoom.
