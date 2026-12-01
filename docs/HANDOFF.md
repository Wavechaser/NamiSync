# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-A9a and M2-A9b planner scaling — 2026-12-02, against `e88cd24d`

The planner's three quadratic searches are gone, and every plan is
byte-identical to before. [M2_PLAN](M2_PLAN.md) records both rows as complete,
with their commits, gates and the whole-checkpoint review.

- **A9a**: directory cleanup and the rename pair search are indexed by
  ancestor key and source identity. Commits `f654c6a2` (vectors), `470800a0`
  and `4b25873f`.
- **A9b**: quarantine walks each operation's ancestors. Commits `e0e28571`
  and `c46c5f9b`. The second one is the checkpoint review's fix: with nothing
  blocked, quarantine walks no ancestors, which matters because preflight
  calls it on every plan.
- **Remeasurement** (diagnostic): native 100k/30k files went from 275 to
  83 s scan-to-review, and the planner from 194 to 12.3 s. Details are in
  [PERFORMANCE](PERFORMANCE.md#planner-scaling--2026-12-02) and
  [EV-0051](../evidence/EV-0051/README.md). Review observation (50.5 s) is
  now the largest cost and stays Unowned.
- **User decision (2026-12-02):** the remaining linear planner and adoption
  costs get no row; they are recorded in Unowned.

Verification on the rebased branch: planner, core, workflows and preflight
3158 passed, 1 skipped; `lint-imports` 13 kept; evidence check clean. The
evidence summaries are byte-exact CRLF (`/evidence/** -text`), so they are
the only `git diff --check` hits.

**Awaiting the user:** classify the pre-existing planner quirks under
[Unowned](M2_PLAN.md#unowned) "Pre-existing planner quirks". The fold-vs-NTFS
`target_drift` refusal is the one users can hit: it fails safe, but its
direction misleads.

**Next, by the user's direction:** M2-A9's capacity work, starting with task
rail size measurements, then choosing the bounds and notices (the M2-A9 row).

A parallel session was reviewing M2-A11 and starting M2-A7 on `milestone2`
(`6c8d9dea`, `196dd6ac`). Its deferred A6 items are in Unowned "A6 GUI review
residuals"; its earlier handoff is at `196dd6ac:docs/HANDOFF.md`.

## In flight

- `milestone2` was fast-forwarded to the A9 branch at the user's request
  (2026-12-02). The branch `claude/m2-a9-planner-optimization-709ffe` and its
  worktree hold nothing else and can be removed. Nothing was pushed.
- The ignored `build/a9-planner-investigation/` in the main checkout still
  holds the investigation's raw samples and possibly its native fixtures.
  EV-0051 holds what lasts, so it can be deleted. The worktree's
  `build/a9-remeasure/` was deleted.

## Not verified

- The full ordinary suite was not run, only the four affected departments.
  The milestone2 commits this branch was rebased onto touch only desktop and
  web assets and their tests.
- Timings are single-machine diagnostics: medians of three runs, and one run
  at 100k. The remeasurement predates `c46c5f9b`, which can only lower cost.
- The CLI cases the checkpoint review could not reach (filters, ambiguous
  pairs, user deselection) are covered only by the in-memory differential.
- Native-scanner listing of every ancestor directory is assumed, not tested.
