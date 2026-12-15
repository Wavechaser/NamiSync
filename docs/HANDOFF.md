# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).


## M2-B12 and M2-B13 complete: CLI parity and presets — 2026-12-16, against ``5da7a4ad``

M2-B12 (B12a to B12e) closed on 2026-12-15 and M2-B13 (B13a, B13b) on
2026-12-16, with the rows the user inserted along the way: M2-B16 path
identity owner, M2-B17 CLI error owner, M2-B18 settings file replace under
readers and M2-B19 folder choice table under applies. Their rows in
[M2_PLAN](M2_PLAN.md) Segment B hold decisions, commits and dispositions;
everything is on `milestone2`.

- **Done:**
  - B12: commit tokens, run-scoped verify, machine output, selection and
    per-run options, and the ledger commands (`settings`, `missing`).
  - B13: `presets.json` store and bridge commands; Setup's Presets card
    (apply, Save as preset, options line per sync preset, Edit presets with
    in-place Rename and Delete, damaged-file recovery); Settings has no
    Presets card. One action runner in `presets.js` owns the card's status,
    context and texts (ledger line "B13 checkpoint review", closed under the
    user's fallback rule).
  - M2-B19: applies reuse equal live folder choices, the table holds 128, and
    a lapsed choice at Create names the folder to choose again.
  - BUGS has BUG-0365 to BUG-0378 and BUG-0398 to BUG-0404 from this work.
- **Verified** ([EV-0060](../evidence/EV-0060/README.md)):
  - ordinary suite on `349d4c5e`: 9119 passed, 2 failed (BUG-0399, the
    table-loading tool's anchor, outside these rows);
  - the three-launch presets journey and the component gallery headed on the
    final tree; `lint-imports` 13 kept;
  - failing-on-base witnesses and mutant sets per outcome, adversarial
    outcome reviews, and black-box checkpoint reviews for B12 and B13.
- **Context:**
  - Under the user's 2026-12-15 rule, pre-existing defects found during a
    checkpoint are recorded in BUGS, not fixed.
  - `gui.ps1 gallery` launches from the main checkout's environment, so a
    worktree's gallery cannot be opened with it; the user reviewed B13b from
    headed screenshots.
  - Headed captures miss the Presets card's heading and toolbar buttons; it
    is a capture artifact, seen on every presets screenshot.
- **Next:**
  - M2-B20 (in-place preset Update) is proposed and needs acceptance; it
    lists two open design questions.
  - M2-B6 (History page) remains next in work order and needs acceptance.
  - BUG-0399 blocks the table-loading measurement until its anchor follows
    `data_table.js`.

**In flight:**
- The worktree `.claude/worktrees/m2-b12-b13-checkpoints-1350ee` and its
  branch `claude/m2-b12-b13-checkpoints-1350ee` are fully merged into
  `milestone2` (fast-forward) and can be removed with the session.
- `milestone2` is ahead of `origin/milestone2`. Nothing was pushed.

**Not verified:**
- No second whole-checkpoint review of B13 after the runner, the options
  line, edit mode and M2-B19; each had its own review and headed runs.
- No real Windows contrast theme: the pressed Edit presets toggle was checked
  in emulated forced colors only.
- The runner's known gaps are BUG-0403 (a folder check is not a form edit)
  and BUG-0404 (status written outside the runner can still be added).
