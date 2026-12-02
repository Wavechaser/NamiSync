# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-A9 capacity checkpoint — 2026-12-02, against `cc56bc09`

A9, A9a-A9d and the full-rail fixes are complete and closed in
[M2_PLAN](M2_PLAN.md). Review the work with `git log --oneline 4df739ce..HEAD`
(`4df739ce` is the last commit already on `milestone2`).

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
  - Last gates seen: `tests\interfaces` 2666 passed; headed task-shell 2
    passed; `lint-imports` 13 kept; evidence check clean.
  - Ordinary suite at `cc56bc09`: 8163 passed, 4 skipped, 36 deselected;
    the only failures are the 12 `tests/tools/test_gui.py` cases below.
- **Context and traps:**
  - The worktree has no `.venv`; use `F:\GitHubRepositories\NamiSync\.venv`.
    Its editable install points at the main checkout, so scratch scripts need
    `PYTHONPATH` set to the worktree.
  - `tests/tools/test_gui.py` fails 12 cases in the worktree for that
    environmental reason.
  - Evidence files are byte-exact: a promoted file cannot be resealed after
    it is committed.
  - Headed tests run via `python -m tools.desktop.headed_background`.
- **Next steps:**
  - Fast-forwarding `milestone2` to this branch needs the user's go-ahead;
    push and merge need explicit requests.
  - Unowned items awaiting classification: Lifecycle execution-once after
    Refresh; A9 bound-phase review notes; Task list during a close/create
    race; Release refusal wording.
  - B6 input: the bulk-cancel release burst (M2_PLAN A9 row).

**In flight:** none. The `build/a9-capacity` study workspace was cleared
after EV-0052 was promoted.

**Not verified:**
- Older NTFS, exFAT, ReFS and SMB folding: inferred to fail closed.
- More than 64 simultaneous releases: not reached.
- A 128-executed cold start: covered only in EV-0052.
- Item lists marked inferred in the reviews: see the M2_PLAN residuals.