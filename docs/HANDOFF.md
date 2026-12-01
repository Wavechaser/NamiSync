# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## A6 GUI review corrections — 2026-12-01, against `f039a6a7`

The user's GUI review of M2-A6 led to four product commits. Each has a CHANGELOG
bullet under "GUI review corrections":

- `36072953`: Tab through a review's header controls no longer scrolls the
  list up. Older than M2.
- `69ad3799`: Plan returns focus to a row checkbox, pill or select-all
  checkbox once the request that disabled it finishes.
- `7cd508d2`: Inventory search keeps the typed text while a search is sent.
  The user confirmed it no longer misbehaves.
- `f039a6a7`, on the user's decisions:
  - Keyboard travel that scrolls the followed target out of view turns
    autoscroll off, reusing the manual-scroll out-of-view rule.
    `table_controller` marks a travel reveal's scroll, and its scroll event
    reports the bounds through `travelScroll`.
  - Autoscroll is a pressed-state toggle shown whenever there is a target:
    accented while off, neutral while on, and disabled with a tooltip outside
    the eligible view.
  - Turning it off during a pending request lends focus to the tree root
    and then returns it.

Each commit passed a fresh adversarial review, and the reviewers' corrections
were applied. Verification for `f039a6a7`:

- `tests/interfaces/web`: 1999 passed.
- `lint-imports`: 13 kept.
- The headed background suite: 12 passed.
- Mutants confirmed: travel always on, and the focus return dropped.

The user also confirmed that updates keep Details focus, kept the out-of-view
policy, and moved Inventory throughput/ETA to M2-B3.

**Measurements.** The raw study is in `build/m2-loading-20261201/`; it is not
promoted because the stutter decision is open.
- Window loading under fast scroll is unchanged from v0.1.0.
- The Down-hold stutter was traced. Its cause and candidate fixes are under
  [Unowned](M2_PLAN.md#unowned) "A6 GUI review findings".
- Open items there:
  - the stutter, awaiting the user's decision on size;
  - Inventory Down-hold losing presses;
  - Inventory search resetting scroll and Details.

High contrast is still unreviewed.

A7 remains accepted and not started. Do not start it without the user.

## In flight

None. Everything is committed on `milestone2` and nothing was pushed.
Pre-existing `.claude/worktrees/` remains under Workspace Holds.

## Not verified

- The full ordinary suite was not rerun; only `tests/interfaces/web` was.
- `f039a6a7` was not checked by hand in the real app. Keyboard travel's
  scroll-event timing has run only in the fake DOM and the headed suite.
- The proposed stutter fixes are unmeasured.
