# EV-0059: M2-B15 table travel origin (2026-12-15)

Evidence for checkpoint M2-B15, delivered in `32da37da` to `15c38c21`; the
outcomes, decisions and dispositions are in [M2_PLAN](../../docs/M2_PLAN.md)'s
M2-B15 row and Segment B ledger, the fixes in [BUGS](../../docs/BUGS.md)
BUG-0390 to BUG-0397, and the rules in
[DESKTOP_UI](../../docs/DESKTOP_UI.md) and
[PRESENTATION](../../docs/PRESENTATION.md). Origin: `build/m2-b15/`. Written by
the orchestrator from the builders' and reviewers' reports and checked against
the files here.

Profile: Windows 11 Pro 10.0.26300 at 175% (168 DPI), pywebview 6.2.1,
WebView2 158, development `.venv`.

| File | What it is |
| --- | --- |
| `gates/interfaces-ordinary.txt` | Interfaces ordinary department on `d1eff4b4` (product bytes as `15c38c21`): 2943 passed |
| `gates/background-headed.txt` | Private-desktop journeys on `d1eff4b4`: 12 passed |
| `gates/interfaces-headed.txt` | Interfaces headed gate on `d1eff4b4`: 48 passed, 6 failed (record below) |
| `gates/headed-rerun.txt` | The frame gate, the data-root test and the task-shell journey rerun alone on `d1eff4b4`: 21 passed |
| `screens/` | Plan in emulated forced colors, on the base and the candidate (below) |

`lint-imports` kept 13 contracts on `15c38c21`. The 12 web test files that
drive the Node probes passed 744 on `15c38c21`.

## Witnesses

Each outcome's probe assertions failed on its base and passed after it, and
deliberately broken variants of each fix were caught:
- A, the Follow gesture record: mainly `tree_probe`, with page cases in the
  review and task-shell probes;
- B1: `tree_probe`, the two review probes and `task_shell_probe`;
- D and C: `tree_probe`, with the parity probe's allowlist for D;
- B2: `task_shell_probe`, and a static check that the web client sends no
  relative highlight move;
- E: `inventory_app_probe` and `task_shell_probe` cases for a late reply;
- F: `plan_review_probe` failed 20 assertions on its base (run end, Reload
  view, recovery, the hidden item and the kept position) and none after.

Static checks in `test_frontend_static.py` name the active row's writers, the
review installs and Plan's one window reader.

## Headed gate failure record

The interfaces headed gate on `d1eff4b4` failed 6 of 54:
- four `test_frame_headed.py` caption-routing cases, "the gate window lost the
  foreground";
- `test_task_shell_headed.py`'s journey at the default size,
  `focusContained` and `secondTabFocusedCancel` false;
- `test_slice1_headed.py`'s data-root test, the development profile "still
  changing before the test starts".

Cause: a side session's headed runs (M2-B12 and B13) ran on the same desktop
at the same time, taking the foreground and writing the development profile.
Two reruns during that overlap failed the same way. Disposition: the sessions
took turns, and the rerun alone passed 21 of 21 (file above), covering every
failed case and both task-shell sizes.

An earlier interfaces headed run on `bca67095` failed four cases whose tests
relied on retired behaviour (the gallery's row menu read the same tick as
Shift+F10; the task-shell journey waited for a row the new origin no longer
reaches); `dfd7fdc9` updated those tests and the four then passed.

## Checkpoint review

A black-box review drove real WebView2 on a private desktop with CDP input, at
`bca67095`, against the M2-B5 close as its base. Its findings and their
dispositions are in the M2_PLAN row and ledger: F1 (Plan losing its active row
at a run's end) and F2 (Reload view) fixed by F in `15c38c21`; F4 (Inventory
keys silent after a late reply, a regression from B1) fixed by E in
`a5ccb2f2`; F3, F5 and F6 recorded as pre-existing.

The two screenshots are F6: in emulated forced colors, highlighted Plan rows'
text shows as black boxes, on the base and the candidate alike. It is attached
to M2-B14's high-contrast item; no real Windows contrast theme was used.
