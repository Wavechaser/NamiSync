# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-G17 continuous calendar scrolling — 2026-12-21, against `854e1a98`

**Next** — Wait for user review of Calendar in the component gallery before
wiring History. B3c and B22 remain on hold. Volume drive letters and the
B3b findings review remain deferred.

**Done** — [G17](M2_PLAN.md#segment-g--gui-polish) on `milestone2`.
Native scrolling covers all three grids. Selected today has an inset
ring. The third gallery field demonstrates inclusive date limits.
History remains unchanged and no limits have been chosen for it.

**Verified** — 330 focused tests and four installed WebView2 gallery
checks passed. A separate Edge preview exercised small and large wheel
inputs at all three levels and the first and last supported dates.
Inspected the ring in both themes before the final color-token cleanup.

**In flight** — None. Nothing pushed.

**Not verified** — Full suites or physical wheel and trackpad gestures.
The gallery checks native scroll offsets. The Edge probe used browser input.
