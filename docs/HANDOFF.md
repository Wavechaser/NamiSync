# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-B3b Maintenance in the desktop — 2026-12-20, against `ef494f6e`

**Next** — The user's answers, then the rest of M2-B3b and M2-B3c, which the
user authorized for this session. B3b waits on two: how a restore that fails
while the window closes is told to the user, and how the guidance mechanism is
closed (its own row first, recommended; a smaller fix in outcome 5; or
deferred). B3c waits on its design's questions. Each row in
[M2_PLAN](M2_PLAN.md#segment-b--see-and-act-on-what-happened) and Segment B's
mechanism ledger hold the detail.

**Done** — On `milestone2`, B3b's outcomes 1 to 4 and 6, and 7's timings:
`7cfd797b`, `b154ece8`, `4f616f06`, `23766d43`, `e99cd993`, `ef494f6e`. Outcome
5, the Data page controls, is not started; no page or bridge command starts
maintenance yet. B3c has a proposed design only.

**Verified** — Ordinary suite at `e99cd993`: 9840 passed, 6 skipped.
`lint-imports` 13 kept. `headed_background` 16 passed. Each outcome reviewed
independently, with real interrupts and kills during restores.

**Context** — B3b is under a recurrence pause on guidance: fix no instance of
it singly. The service's `_claims_lock` owns "maintenance is running in this
window"; a restore's History run opens only after the restore is confirmed.

**In flight** — None uncommitted. Nothing pushed.

**Not verified** — `test_sh_g_2_headed_data_root_is_physically_isolated` refuses
to run while a NamiSync development window is open, and one was. A real sign-out
or shutdown, a hung disk, a hard disk, B3b's whole-checkpoint review, and a
restore run seen in the real History page.
