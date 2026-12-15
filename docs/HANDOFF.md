# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).


## M2-B5 complete: table keyboard and focus — 2026-12-15, against `b18f96ba`

The user accepted M2-B5 on 2026-12-14 and it is complete. The row in
[M2_PLAN](M2_PLAN.md) Segment B holds its decisions, commits and dispositions.

- **Done:**
  - All ten items and two same-cause extras landed (`da882651` to
    `83acb133`).
  - Headed expectations were updated for the fresh-list rule (`71d2b896`).
  - From the checkpoint review: a row menu now stays open through Follow's
    scroll (`e097560c`), and a partly visible active row stays active at a
    fractional scale (`590d5af1`).
  - BUGS has BUG-0380 to BUG-0392 (`b18f96ba`).
  - The travel-origin rule is parked as the proposed row M2-B15.
  - Deferred items went to M2-B14 and Unowned.
- **Verified** ([EV-0058](../evidence/EV-0058/README.md)):
  - interfaces ordinary 2909 passed on `590d5af1`;
  - private-desktop journeys 12 passed on `590d5af1`;
  - `lint-imports` 13 kept on `590d5af1`;
  - interfaces headed 36 passed and frame gate 18 passed (rerun after a
    screen-lock error) on `b18f96ba`;
  - a probe witness per item, adversarial outcome reviews, and a black-box
    checkpoint review in real WebView2.
- **Context:**
  - The frame gate errors with "The handle is invalid" from `CopyFromScreen`
    when the screen is locked or asleep. Rerun it with the screen awake.
  - A side session works M2-B12 and B13 on
    `claude/m2-b12-b13-checkpoints-1350ee`, in the worktree
    `.claude/worktrees/m2-b12-b13-checkpoints-1350ee`. It has used BUG-0365 to
    BUG-0367 and may take EV ids. This branch used BUG-0380 and up and
    EV-0058. Expect a merge, and renumber on collision.
  - `claude/wip-20261215-b12e` is, by its name, that side session's (inferred).
- **Next:**
  - The user decides M2-B15's travel-origin design and its order against
    M2-B6, which depends on B5.
  - M2-B6 (History page) is next in work order. It is proposed and needs the
    user's acceptance.

**In flight:**
- Branch `claude/m2-b5-active` (M2-B15's parked design) is kept on purpose.
- `build/m2-b5/checkpoint/` holds the real-browser harness, for M2-B15's
  review. It uses CDP input on a private desktop; `bg.py` is the entry point.
- `milestone2` is ahead of `origin/milestone2` (`c5d35f0b`). Nothing was
  pushed.

**Not verified:**
- The checkpoint review used emulated forced colors only; no real Windows
  contrast theme.
- Not seen in the real browser:
  - the gallery zebra;
  - rows with move pills;
  - the baseline menu's focus return after reconcile;
  - item 10's `insertBefore` fallback.
- The server no-op pull-back on an anchorless hidden extend is inferred.
