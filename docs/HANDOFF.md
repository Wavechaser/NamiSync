# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-A9 capacity checkpoint and follow-ups — 2026-12-03, against `a6f8866d`

A9, A9a-A9d and the full-rail fixes are complete and closed in
[M2_PLAN](M2_PLAN.md). The A9 branch was merged with `milestone2` (which had
gained M2-A7 and the A11 review, `9df09810`) instead of rebased, so every A9
hash cited in M2_PLAN, PERFORMANCE and EV-0052 stays valid.

- **Shipped:** the 128-task bound with 144 handlers and a 304 start-response
  cap, lazy review loading, the README and full-rail notices, and the
  one-owner full-rail state (the A9 row: `60076534`, `eac43431`, `f4080f5c`,
  `f3b05d38`, `e0e8c9c9`, `5709b5dc`, `1c7dcf11`, `cc56bc09`). A9c planner
  record fixes: `cf092326`, `6494e947`, `e509e955`, `f3be0f50`. A9d NTFS
  path-key fold: `c35707d9`.
- **Verified:**
  - Each outcome had a fresh adversarial review and correction rounds. Two
    whole-checkpoint reviews ran (A9c/A9d/start-response, and the bound
    phase); their findings are fixed or recorded in M2_PLAN.
  - The capacity remeasure at 128 passed all criteria
    ([PERFORMANCE](PERFORMANCE.md#task-capacity--2026-12-02),
    [EV-0052](../evidence/EV-0052/README.md)).
  - Ordinary suite at `cc56bc09`: 8163 passed, 4 skipped, 36 deselected;
    the only failures are the 12 `tests/tools/test_gui.py` cases below.
    `lint-imports` 13 kept; evidence check clean.
- **Context and traps:**
  - The A9 worktree has no `.venv`; use `F:\GitHubRepositories\NamiSync\.venv`.
    Its editable install points at the main checkout, so scratch scripts
    there need `PYTHONPATH` set to the worktree, and `tests/tools/test_gui.py`
    fails 12 cases in the worktree for that reason.
  - Evidence files are byte-exact: a promoted file cannot be resealed after
    it is committed.
  - `python -m tools.desktop.headed_background` ignores its arguments unless
    narrowed with `PYTEST_ADDOPTS`, and otherwise runs every background
    headed test.
  - One web-suite run in eight once reported "1 failed" without a name; keep
    `-rf` on suite runs (the likely source is the Unowned inventory-task
    timing flake).
- **From the parallel A7/A11 session** (`ea3ed126`..`9df09810`): A7 put
  Setup's Recent pairs and batch on `data_table.js`; its own handoff is at
  `9df09810:docs/HANDOFF.md`.

**Awaiting the user:** classify Unowned "A7 review residuals", "A11 review
residuals" and "A6 GUI review residuals".

**A9 follow-ups (2026-12-03):** the lifecycle execution-once guard
(`aface8f8`), the stale Execute after a failed refresh (`f84bf961`) and, after
its recurrence pause, one owner for execution acceptance that also locks row
and scope selection (`a6f8866d`) are fixed and reviewed; the A9 row records
the dispositions. `a6f8866d`: `tests/interfaces/web` probe files 171 passed,
`tests/interfaces` 2673 passed, the two narrowed headed cases 4 passed;
reproducer and per-writer mutations failed as expected. The two pre-existing
selection windows were measured and accepted as residuals in the A9 row (user
rule: accept what normal use cannot plausibly trigger).

**In flight: M2-A9e plan review from scan evidence.** The user's decision,
design and gate are in the [M2_PLAN](M2_PLAN.md) A9e row; A9 closes after it.
Shipped: `5e466e63`, remeasure `b567b875` (EV-0053), F1 `3c307ca5`. Paused
on the A9e row's recurrence pause (scanner-dropped target entries); F2 (CLI
drift hint) is decided but not built; then closeout and a merge with
`milestone2`, which has A6 commits.
Design scratch (profiler, prototype, differentials) is in the session
scratchpad, not the repository. A6 is editing frontend files in parallel, so
expect `milestone2` to move; merge rather than rebase.

**Not verified:**
- Older NTFS, exFAT, ReFS and SMB folding: inferred to fail closed.
- More than 64 simultaneous releases: not reached.
- A 128-executed cold start: covered only in EV-0052.
- From A7: no real high-contrast, 200% zoom, UIA or Narrator run on the
  Setup tables.
