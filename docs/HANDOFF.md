# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-B3b Maintenance in the desktop — 2026-12-20, against `ef494f6e`

**Next** — M2-B23 (one owner for database guidance), then B3b's outcome 5 and
its checkpoint review, then M2-B3c. The user answered every open question on
2026-12-20 and authorized all three for this session. Each row in
[M2_PLAN](M2_PLAN.md#segment-b--see-and-act-on-what-happened) holds its
decisions and outcomes.

**Done** — On `milestone2`, B3b's outcomes 1 to 4 and 6, and 7's timings:
`7cfd797b`, `b154ece8`, `4f616f06`, `23766d43`, `e99cd993`, `ef494f6e`. Outcome
5, the Data page controls, is not started; no page or bridge command starts
maintenance yet. B3c has a design and its decisions only.

**Verified** — Ordinary suite at `e99cd993`: 9840 passed, 6 skipped.
`lint-imports` 13 kept. `headed_background` 16 passed. Each outcome reviewed
independently, with real interrupts and kills during restores.

**Context** — B3b's recurrence pause on guidance is answered by M2-B23: fix no
instance singly. The service's `_claims_lock` owns "maintenance is running in this
window"; a restore's History run opens only after the restore is confirmed.

**In flight** — None uncommitted. Nothing pushed.

**Not verified** — `test_sh_g_2_headed_data_root_is_physically_isolated` refuses
to run while a NamiSync development window is open, and one was. A real sign-out
or shutdown, a hung disk, a hard disk, B3b's whole-checkpoint review, and a
restore run seen in the real History page.
