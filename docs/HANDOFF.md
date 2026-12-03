# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-A9 closed with A9e — 2026-12-03, against `1a2266f1`

M2-A9 (with A9a-A9e and its follow-ups) is complete and closed in
[M2_PLAN](M2_PLAN.md). The A9 branch was merged with `milestone2` (A6/A7
follow-ups `485e659b`..`3f2ae31a`) instead of rebased, so every cited A9 hash
stays valid.

- **Shipped today:**
  - Follow-ups: lifecycle execution-once (`aface8f8`), stale Execute
    (`f84bf961`), one owner for execution acceptance (`a6f8866d`).
  - A9e plan review from scan evidence: `5e466e63`; remeasure `b567b875`
    ([EV-0053](../evidence/EV-0053/README.md), 100k/30k 80.1 to 32.4 s);
    unlisted target folders refuse at review `3c307ca5`; the scanner records
    entries with unrepresentable times as unsupported `e6f8ec9f`; an
    unrepresentable target root refuses at review `1a6053e7`; CLI guidance
    after an Execute refusal `a3051a1f`.
- **Verified:** each outcome had a fresh adversarial review with mutants; a
  whole-checkpoint review drove the real CLI (drift before and after review,
  junction to outside the root, ACLs, Unicode). Merged tree `1a2266f1`:
  ordinary suite 8247 passed, 4 skipped, 36 deselected, with only the 12
  `tests/tools/test_gui.py` failures below; `lint-imports` 13 kept; evidence
  check clean (53 records).
- **Context and traps:**
  - The A9 worktree has no `.venv`; use `F:\GitHubRepositories\NamiSync\.venv`
    with `PYTHONPATH` set to the worktree (the editable install points at the
    main checkout). `tests/tools/test_gui.py` fails 12 cases in the worktree
    for that reason.
  - Evidence files are byte-exact: a promoted file cannot be resealed after
    it is committed.
  - `python -m tools.desktop.headed_background` ignores its arguments unless
    narrowed with `PYTEST_ADDOPTS`.
  - Execution preflight still observes every subject (52-55 s at 100k); that
    is the next large cost if Execute latency matters.

**Awaiting the user:** classify Unowned "A11 review residuals" and "A6 GUI
review residuals" if still open.

**In flight:** none.

**Not verified:**
- Short or unavailable free space on a real volume (needs elevation); covered
  by tests only.
- The desktop rendering of `incomplete_target_scan` and of unsupported
  entries with reason `unknown_type`.
- Older NTFS, exFAT, ReFS and SMB folding: inferred to fail closed.
- A 128-executed cold start: covered only in EV-0052.
