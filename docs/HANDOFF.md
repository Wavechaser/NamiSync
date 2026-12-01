# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## A6 GUI review corrections — 2026-12-01, against `7cd508d2`

The user's GUI review of M2-A6 led to three fixes. Each has a CHANGELOG bullet
under "GUI review corrections":

- `36072953`: Tab through a review's header controls no longer scrolls the
  list up. Older than M2. The list's scroll padding made Chromium scroll when
  focus landed in the sticky header.
- `69ad3799`: Plan returns focus to a row checkbox, pill or select-all
  checkbox once the request that disabled it finishes. This reverses an A11
  probe expectation, on the user's report.
- `7cd508d2`: Inventory search keeps the typed text while a search is sent.
  This was an A6a regression: `changeInventoryView` rendered before marking
  the view pending. The fix is in `app.js` ordering, not the toolbar.

Each fix passed a fresh adversarial review, and the reviewers' corrections were
applied. Verification:

- `tests/interfaces/web`: 1997 passed.
- `lint-imports`: 13 kept.
- The headed background suite: 12 passed.
- Each new assertion failed without its fix.

Open review items are under [Unowned](M2_PLAN.md#unowned) "A6 GUI review
findings":

- Inventory throughput/ETA, which the user wants fixed soon; its row is not
  chosen.
- Whether keyboard travel away should turn Follow off.
- The Down-hold stutter.
- Inventory search resetting scroll and Details.
- Window loading under fast scroll.

High contrast is still unreviewed.

A7 remains accepted and not started. Do not start it without the user.

## In flight

None. Everything is committed on `milestone2` and nothing was pushed. The
`build/gui-review-search-flash/` study was removed. Pre-existing
`.claude/worktrees/` remains under Workspace Holds.

## Not verified

- The full ordinary suite was not rerun; only `tests/interfaces/web` was.
- The fixes were not checked by hand in the real app. Reviewers drove
  headless Chrome 158 for the header scroll and select-all focus order.
- The Down-hold stutter's cause is inferred, not measured.
