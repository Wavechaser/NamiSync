# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-G21–G24 GUI polish — 2026-12-22, against `584f1a44`

**Next** — B3c and B22 remain on hold. Volume drive letters and review
of B3b findings remain deferred.

**Done** — [G21–G24](M2_PLAN.md#segment-g--gui-polish) on `milestone2`.
Setup uses the title selector. Title selectors align with work cards.
Locations searches the full listing with optional path and volume scopes.
Inline bars share the progress painter. The gallery keeps button states
and shows a selector and calendars after the matrix.

**Verified** — 12 installed page journeys, 18 native frame checks and four
gallery checks passed. The ordinary run passed 10,096 and skipped six.
Its only failure was the identity guard flagging the display search.
All eight guard tests passed after counting the two reviewed expressions.
An earlier Plan sort probe exited abnormally after printing ok and one
dark gallery child exited early. Both passed on rerun. Causes unknown.

**In flight** — None. Nothing pushed.

**Not verified** — Full headed suite, screen readers and large-ledger
search performance.
