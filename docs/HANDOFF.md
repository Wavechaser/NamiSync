# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-G17 calendar refinement — 2026-12-21, against `ce292475`

**Next** — Wait for user review of Calendar in the component gallery before
wiring History. B3c and B22 remain on hold. Volume drive letters and the
B3b findings review remain deferred.

**Done** — [G17](M2_PLAN.md#segment-g--gui-polish) on `milestone2`.
Wheel up and down page the day, month and year grids. Day highlights
are circular and the range band connects to the endpoint centers.
History remains unchanged.

**Verified** — 317 focused tests and all four installed WebView2 gallery
checks passed. Inspected a reversed hover range and confirmed range
in light and dark Edge previews respectively.

**In flight** — None. Nothing pushed.

**Not verified** — Full suites or physical wheel and trackpad gestures.
The gallery sends synthetic wheel events through WebView2.
