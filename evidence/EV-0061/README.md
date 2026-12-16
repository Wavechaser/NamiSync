# BUG-0404 preset runner reproducers

Preserved 2026-12-16 for [S7](../../docs/M2_PLAN.md#foundation-changes).
The B13b review's [probe](review_probe.mjs), [eight edits](mutate.py) and
[four demonstrations](mutant_demo.mjs) are byte-exact copies from
`b13b/review-runner`. The candidate's presets module, probe and frontend
test blobs match `1c957044`. That version still had a Settings card.

Run from the repository root using the project venv, Node and the Git
history of both revisions.

```powershell
.\.venv\Scripts\python.exe -B evidence/EV-0061/replay.py
```

Use [replay.py](replay.py) directly. The originals contain obsolete
absolute paths and `mutate.py` clears scratch directories. Replay reads
only the literal edits, checks all eight against the historical source
and runs the probes with the repository's bounded Node helper and temporary
copies of the pinned assets. It prints observations for comparison. It
does not run the old static scan or measure the mutation suite.

## Observed on replay

- **R4, both revisions.** Arm a throwing store listener just before
  resolving Save with `saved`. The card reports that the options cannot
  be saved and sends no reread. This injects a listener fault after a
  simulated desktop reply. It establishes the error in reporting, not
  a failed file write. R1 and R1b also reproduce the stale folder guidance
  in [BUG-0403](../../docs/BUGS.md#bug-0403).
- **R2, `1c957044`.** A name-taken answer after reopening Settings leaves
  the rename field visible with an empty status. The Setup-only version
  at `52417c47` has no such Settings surface. A separate check using
  `tests/assets/presets_probe.mjs`'s `edit` helper started renaming Home
  to away with Home and Away listed, rendered a different model, settled
  the listing, delivered `name-taken`, settled again and returned to the
  original model. Edit mode was off in both tasks and reopening it showed
  no active rename. This check is a recipe outside the historical replay.
- **F1, F2, F3, F7, `1c957044` only.** Deliberately edited copies displayed
  another task's hint, another visit's alert, filter guidance for an empty
  name, and a save message with a constant context. These demonstrate
  hypothetical edits. They are not live defects or new acceptance gates.
