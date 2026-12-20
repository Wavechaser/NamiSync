# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-B3b Maintenance in the desktop — 2026-12-20, against `75e09fe0`

**Next** — B3b's outcome 5 (the Data page's check, backup and restore), its
checkpoint review and close, then M2-B3c: manual staged pruning and
archive-and-reset first, then automatic pruning, which needs a discussion
with the user before any build. All of it is authorized for this session.
Each row in [M2_PLAN](M2_PLAN.md#segment-b--see-and-act-on-what-happened)
holds its decisions and outcomes.

**Done** — On `milestone2`: B3b's outcomes 1 to 4 and 6, and 7's timings
(`7cfd797b`, `b154ece8`, `4f616f06`, `23766d43`, `e99cd993`, `ef494f6e`), and
M2-B23, which answered B3b's recurrence pause (`a9a5779c`, `75e09fe0`).

**Verified** — Ordinary suite at `75e09fe0`: 9946 passed, 6 skipped.
`lint-imports` 13 kept. Headed startup cases passed. Each outcome reviewed
independently, B23 by two fresh reviewers.

**Context** — Directions after a database problem belong in
`interfaces/database_guidance.py` only, with their exact texts in its table
test. The service's `_claims_lock` owns "maintenance is running in this
window"; a restore's History run opens only after the restore is confirmed.

**In flight** — Outcome 5 is being built, uncommitted. Nothing pushed.

**Not verified** — `test_sh_g_2_headed_data_root_is_physically_isolated` refuses
to run while a NamiSync development window is open, and one was. A real
packaged build, a real sign-out or shutdown, a hung disk, a hard disk, and
B3b's whole-checkpoint review.
