# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Post-C saved Sync opening — 2026-12-26, against `25da362e`

**Done** — Both [post-C outcomes](M2_PLAN.md#post-c-saved-sync-opening)
are closed. One loader reconstructs each saved task privately. Siblings
can start, save and pause while it reads. The desktop drains abandoned
handlers on confirmed exit. Segment C remains closed.

**Verified** — At `e0dbc6b7`, 11,850 ordinary tests passed with 12
workers and six skips for link privileges and an unavailable admin
share. All 26 installed private-desktop journeys and 13 import contracts
passed. [EV-0072](../evidence/EV-0072/README.md) records the stalled
opening checks and 90,000-copy comparison. Full opening fell from
13.618 to 8.924 s median, missing both diagnostic targets. Resume
reconstruction fell from 11.839 to 7.197 s. [EV-0073](../evidence/EV-0073/README.md)
records a 1.161 s maximum for five 75,000-copy exit preparations.
All passed the two-second gate. None met the optional one-second target.

**Next** — No further checkpoint authorized. [BUG-0506](BUGS.md#bug-0506)
on Forget review remains open separately.

**In flight** — None.

**Not verified** — Actual Windows sign-out, simultaneous large openings
or pauses, live transfer of the simulated files and release gates.
Registry timings exclude window rendering.
