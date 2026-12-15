# EV-0058: M2-B5 table keyboard and focus (2026-12-14)

Evidence for checkpoint M2-B5, delivered in `da882651` to `590d5af1`; the
outcome, decisions, commit list and dispositions are in
[M2_PLAN](../../docs/M2_PLAN.md)'s M2-B5 row, the fixes and open findings in
[BUGS](../../docs/BUGS.md) BUG-0380 to BUG-0392, and the table's keyboard and
focus rules in [DESKTOP_UI](../../docs/DESKTOP_UI.md). Origin: `build/m2-b5/`.
Written by the orchestrator from the builders' and reviewers' reports and
checked against the files here.

Profile: Windows 11 Pro 10.0.26300 at 175% (168 DPI), pywebview 6.2.1,
WebView2 158, development `.venv`.

| File | What it is |
| --- | --- |
| `gates/interfaces-ordinary.txt` | Interfaces ordinary department on `590d5af1`: 2909 passed |
| `gates/background-headed.txt` | Private-desktop journeys on `590d5af1`: 12 passed |
| `gates/frame-gate.txt` | Frame gate on `b18f96ba` (product bytes as `590d5af1`): 18 passed |
| `reproducers/` | The parked travel design's second-review reproducers (below) |

`lint-imports` kept 13 contracts on `590d5af1`. The interfaces headed gate on
`b18f96ba` passed 36 and errored the 18 frame-gate cases (record below); the
frame gate's rerun above passed, 54 in all.

## Witnesses

Each item's probe assertion failed on its base and passed after it, in the
Node probes run by `test_frontend_static.py` (357 passed on the item commits).
The F1 fix's witnesses in `tree_probe` (a partly visible active row kept
through a scroll that is not the user's, and through a window committed after
a resize) failed with `createTree`'s adoption line reverted.

## Journey failure record

On `83acb133`, before the test edits, the private-desktop journeys failed 5
of 12:
- four component gallery cases with `stage_failure` at `plan_matrix` /
  `inventory_panel`, `TypeError` (gallery lines 2365 and 2670);
- `test_sh_g_7_installed_shell_tree_keyboard_reflow_and_forced_colors` with
  `active_node` `None` where it expected the first row.

Cause: both tests assumed a fresh list marks its first row active before
focus, which `37ad7fd7` changed by user decision. Disposition: test
expectations, updated with the user's approval in `71d2b896` (the gallery
focuses the list before reading the active row; the shell test expects no
active row); the journeys then passed 12 of 12.

## Headed frame-gate failure record

The interfaces headed gate on `b18f96ba` errored all 18 `test_frame_headed.py`
cases at setup: `System.Drawing.Graphics.CopyFromScreen` raised `0x80004005`,
"The handle is invalid", which Windows returns when the screen cannot be
captured (locked or asleep; the run started after midnight). M2-B5 changed no
frame code. Disposition: rerun with the screen unlocked, 18 passed (file
above).

## Checkpoint review

A black-box review drove real WebView2 on a private desktop with CDP input,
at `71d2b896`. Items 1 to 10 held. Its findings and their dispositions are in
the M2_PLAN row: F1 (at DPR 1.75 End left the row above the last one active,
so Space toggled it) fixed in `590d5af1`; Follow's scroll closing Plan's row
menu fixed in `e097560c`; F2 (BUG-0391) parked with the travel design; F4
(BUG-0392), F5 and F6 deferred by the user.

## Parked travel design reproducers

The design that makes the active row every travel's origin is parked on
`claude/m2-b5-active`. Its second review found two more instances of the
mechanism. These blocks reproduce them against that branch's probes:
- `shift_block.mjs` and `blockA.mjs` go into `tests/assets/task_shell_probe.mjs`;
- `blockB.mjs` goes into `tests/assets/inventory_review_probe.mjs`.

`gen.cjs <probe> <out> <block>` inserts a block before a marker line. The
marker defaults to task_shell_probe's "An arrow during a pending replacement
continues from its endpoint" comment; for inventory_review_probe set
`MARKER` to a comment line in the scope where `liveReview`, `treeRoot` and
`fixture` are defined (the exact line used was not recorded). Run the output with Node and the
probe's usual arguments (see `test_frontend_static.py`), with
`NAMISYNC_TEST_ASSET_WORK` set to a `build\` folder. Each block prints one
`REVIEW` or `WITNESS` line.
