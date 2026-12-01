# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## A6 GUI review corrections — 2026-12-02, against `9bb5028c`

The user's GUI review of M2-A6 led to six product commits. Each has a CHANGELOG
bullet under "GUI review corrections":

- `36072953`: Tab through a review's header controls no longer scrolls the
  list up. Older than M2.
- `69ad3799`: Plan returns focus to a row checkbox, pill or select-all
  checkbox once the request that disabled it finishes.
- `7cd508d2`: Inventory search keeps the typed text while a search is sent.
  The user confirmed it no longer misbehaves.
- `f039a6a7`: keyboard travel that scrolls the followed target out of view
  turns autoscroll off; autoscroll is a pressed-state toggle shown whenever
  there is a target.
- `b7f288ad`: every icon on an accented control uses Filled artwork (user
  rule, 2026-12-02, in DESKTOP_UI). Only Resume, armed Cancel, Autoscroll
  while off and the active Filter trigger are accented icon controls; Filled
  filter and chevron were imported for consistency.
- `9bb5028c`: a held arrow paints each step the server accepts and repaints
  the highlight in place, and an arrow during a pending click with the same
  Shift state continues from the clicked row, so Inventory no longer loses
  held presses (user decision, 2026-12-02).

Each commit passed a fresh adversarial review, and the reviewers' corrections
were applied. Verification for `9bb5028c`:

- `tests/interfaces/web`: 1999 passed.
- `lint-imports`: 13 kept.
- The headed background suite: 12 passed.
- Mutants on scratch copies confirmed each new probe assertion.

**Measurements**, promoted to [EV-0050](../evidence/EV-0050/README.md) and
summarized in PERFORMANCE: window loading under fast scroll is unchanged from
v0.1.0, which the user accepted; Plan at 33 ms repeat now paints one row per
press about every 34 ms (was 99 ms), and Inventory at 50 ms loses no presses
(was 4–29 of 60).

The user closed M2-A6 on 2026-12-02. Deferred under
[Unowned](M2_PLAN.md#unowned) "A6 GUI review residuals": high contrast
(unreviewed), the stripe swap at odd offsets, Inventory search resetting
scroll and Details, one Details read per painted step, Inventory's `replace`
arrow after a click, and mixed-Shift arrows after a pending click.

Next, by the user's direction: review the delivered M2-A11 and fix what it
needs, then begin M2-A7 unless the review finds something big. The user is
working on M2-A9 in parallel; its commits may land on `milestone2`.

## In flight

None. Everything is committed on `milestone2` and nothing was pushed.
Pre-existing `.claude/worktrees/` remains under Workspace Holds.

## Not verified

- The full ordinary suite was not rerun; only `tests/interfaces/web` was.
- The hold was measured with synthetic keydowns in WebView2; native key
  repeat, compositor presentation, Shift+Arrow holds and an expanded Details
  pane were not measured.
- `9bb5028c` was not checked by hand in the real app.
