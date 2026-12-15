# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).


## M2-B15 complete: table travel origin — 2026-12-15, against ``d1eff4b4``

The user accepted M2-B15 on 2026-12-15 and it is complete. The row in
[M2_PLAN](M2_PLAN.md) Segment B holds its decisions, commits and dispositions;
the ledger's B5, Follow-mark, receipt and checkpoint-review lines are met.

- **Done:**
  - Seven outcomes landed, `32da37da` to `15c38c21`: Follow's gesture
    record (A), one travel origin from the active row (B1), the active row
    kept on its item through every scroll (D), no relative highlight moves in
    the web client (B2), Space with nothing to toggle (C), resending safe
    highlight steps refused by a late reply (E), and rereads keeping the
    active row and position (F). Headed fixtures followed the new rules in
    `dfd7fdc9`.
  - BUGS has BUG-0390 to BUG-0397.
  - Pre-existing findings from the checkpoint review went to Unowned and
    M2-B14 by user decision.
- **Verified** ([EV-0059](../evidence/EV-0059/README.md)):
  - interfaces ordinary 2943 passed on `d1eff4b4`;
  - private-desktop journeys 12 passed on `d1eff4b4`;
  - interfaces headed 48 passed on `d1eff4b4`, and the 6 that failed while a
    side session's headed runs overlapped passed alone (21 of 21);
  - `lint-imports` 13 kept and the 12 probe-driving web test files 744 passed
    on `15c38c21`;
  - a failing-on-base probe witness per outcome, adversarial outcome reviews,
    and a black-box checkpoint review in real WebView2.
- **Context:**
  - Headed runs on the input desktop must not overlap another session's: the
    frame gate then reports "the gate window lost the foreground". Agree turns
    with the side session first. The frame gate also errors with "The handle
    is invalid" when the screen is locked or asleep.
  - A side session works M2-B12 and B13 on
    `claude/m2-b12-b13-checkpoints-1350ee` (worktree
    `.claude/worktrees/m2-b12-b13-checkpoints-1350ee`). It has merged
    `milestone2` at `1738d2d3` locally and uses BUG-0365 to BUG-0378 and
    BUG-0398; this branch used BUG-0380 to BUG-0397 and EV-0059. It plans a
    real-app checkpoint review and has agreed to ask before it. Expect a
    merge, and renumber on collision.
  - `claude/wip-20261215-b12e` is, by its name, that side session's
    (inferred).
- **Next:**
  - M2-B6 (History page) is next in work order. It is proposed and needs the
    user's acceptance.

**In flight:**
- Branch `claude/m2-b5-active` (M2-B5's parked travel design, tip
  `fc1c8f03`) was deleted by user direction: its row menu fix landed as
  `e097560c` and its travel design was superseded by M2-B15. EV-0058's
  reproducers named that branch's probes, so they are now historical.
- `build/m2-b15/checkpoint/` keeps the real-browser review harness (CDP input
  on a private desktop; `launch.ps1` and `bg.py` are the entry points) for the
  next checkpoint review. Its run output was removed.
- `milestone2` is ahead of `origin/milestone2` (`c5d35f0b`). Nothing was
  pushed.

**Not verified:**
- No real Windows contrast theme; the forced-colors finding is emulated only.
- No probe pins that Plan's window reader adds its anchor read only on a view
  change.
- The checkpoint review ran at `bca67095`; E and F were checked by their own
  final reviews, probes and the headed gate, not by a second black-box pass.
