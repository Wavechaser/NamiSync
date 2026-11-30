# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Post-A12 review — 2026-11-30, against `c0d0403f`

A read-only review of M2-A12 (`b35b7152`–`c0d0403f`) found the relocation
correct and in scope. This documentation commit records its findings and
restores the open items the A12 handoffs dropped.

- **Relocation verified independently.** A baseline collection from
  `6beed806` mapped through the 80 renames matches HEAD node for node except
  the intended department-policy cases (7719 → 7720); path-derived ownership
  equals the old catalog for all 139 modules; every in-file edit is a
  `__file__` depth, locator or import repair. No active document references an
  old path. A parallel ordinary run at HEAD passed 7680 with four privilege
  skips (compatibility evidence, not acceptance).
- **Dropped open items.** `b35b7152` replaced the A11 handoff's carried-over
  list and `c0d0403f` did not restore it. Items without another owner now live
  in [M2_PLAN](M2_PLAN.md): [Workspace Holds](M2_PLAN.md#workspace-holds) (new,
  with a register rule), the known `test_drain.py` flake under
  [Unowned](M2_PLAN.md#unowned), and the v0.1.0 reset-guidance release note in
  M2-R1. CLOSEOUT's handoff rule now moves lasting open items to their owner
  before a replacement.
- **Review findings**, recorded as Unowned test-suite residuals: the
  unescaped-URI fixtures in `test_live_data_guard.py` (EV-0048's sandbox
  failure is a test defect, not only an environment quirk); file-name
  collisions across department directories, confirmed with a temporary
  fixture to stop collection; and filenames A12 kept that mislead under their
  new owners.
- **TESTS wording.** The helper-sharing sentence no longer reads as ruling out
  shared constructors; it now requires real constructors and visible
  scenario values. Shared builders remain an unaccepted study option.

Next: the user chooses the next step. The recommendation is a small row
before M2-A7 that splits A7's own test population, `setup_probe.mjs` and
`setup_app_probe.mjs`, into per-scenario pytest nodes on the shared
`fake_dom.mjs`, without changing assertions. Both probes are
`supplemental_node` and skip without Node.js, although A7's gate relies on
them; whether they become required is a decision for that row. A7 remains
accepted and not started.

## In flight

None. The working tree holds only this commit's documentation; nothing was
pushed. Review scripts and the extracted baseline stayed in the session
scratchpad outside the repository.

## Not verified

Headed tests were not run. The serial ordinary suite was not rerun; this
commit changes documentation only. The Codex-sandbox `build/` residue was not
re-inventoried, so its Workspace Holds entry names no exact paths.
