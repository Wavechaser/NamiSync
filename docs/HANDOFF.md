# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-G17 calendar preview — 2026-12-21, against `28a3a389`

**Next** — Wait for user review of Calendar in the component gallery before
wiring History. B3c and B22 remain on hold. Volume drive letters and the
B3b findings review remain deferred.

**Done** — [G17](M2_PLAN.md#segment-g--gui-polish) on `milestone2`.
The gallery shows single-date and inclusive range fields. History remains
unchanged. The visible-row selector test was corrected separately in `8984661c`.

**Verified** — 317 focused tests and all four installed WebView2 gallery
checks passed. Checked pinned Fluent assets and inspected light and dark
previews in Edge.

**In flight** — None. Nothing pushed.

**Not verified** — Full suites, physical touch, screen readers and physical
Escape on the calendar. The gallery dispatches the native dialog cancel event.
