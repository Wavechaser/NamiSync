# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Segment S desktop checks — 2026-12-16, against `8d71512b`

**Next** — B stays paused. The user will report when back at the desktop.
Then rerun the 19 [outstanding S9 checks](M2_PLAN.md#test-simplification-and-exit)
with a capturable desktop and the release, development and gallery apps
closed. Leave the user's windows alone. Use the headed procedure in
[TESTS](TESTS.md) with `test_frame_headed.py` and
`test_slice1_headed.py::test_sh_g_2_headed_data_root_is_physically_isolated`
under `tests/interfaces/web/`. Reconcile the results before closing S9.

**Done** — S5–S8 consolidated task, table, Setup and shell ownership.
S9 replaced migration scans and the exhaustive matrix with behavioral
checks. Both size requirements passed. Both advisory goals were missed.

**Verified** — The serial suite passed 9,119 checks. Four link tests
skipped for Windows privileges and 55 headed cases were deselected.
All 13 import contracts passed.
The 36 other headed tests passed on the same product at `963fa1b3`,
including installed SH-G-6/7.

**In flight** — No pending edits or reviews. The pre-existing worktree
and branch `claude/m2-b12-b13-checkpoints-1350ee` remain untouched.
Nothing pushed.

**Not verified** — Screen capture failed twice with an invalid handle
(working receipt `build/s5-frame-5576.json`). A locked screen is possible.
The development desktop mutex blocked data isolation. The [creation
fallback](INTERFACES.md#desktop-ownership-traces) after 128 removals
was reviewed under simulated churn, outside a real desktop journey.
