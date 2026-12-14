# EV-0057: M2-B4 title selector and page navigation (2026-12-14)

Evidence for checkpoint M2-B4, delivered in `bd40ee97` to `23435883`; the
outcome, decisions and commit list are in [M2_PLAN](../../docs/M2_PLAN.md)'s
M2-B4 row, and the navigation model in
[DESKTOP_UI](../../docs/DESKTOP_UI.md#navigation). Origin: `build/m2-b4/`.
Written by the orchestrator from the builders' and reviewers' reports and
checked against the files here.

Profile: Windows 11 Pro 10.0.26300 at 175% (168 DPI), pywebview 6.2.1,
development `.venv`.

| File | What it is |
| --- | --- |
| `gates/interfaces-tools-ordinary.txt` | Interfaces and tools ordinary departments on `23435883`: 3510 passed, 3 skipped |
| `gates/background-headed.txt` | Private-desktop journeys on `23435883`: 12 passed |
| `gates/interfaces-headed.txt` | Interfaces headed gate on `23435883`: 54 passed |
| `gates/frame-gate.txt` | Frame gate on `23435883`: 18 passed, with the badge as a 20×20 `apps_20_regular` mask 8 px after the title, in the drag strip, with no tab stop |
| `gates/frame-gate-long-status-before.txt` | The long-status witness failing on `a10b3647`'s CSS (failure record below) |

`lint-imports` kept 13 contracts on `23435883`.

## Witnesses

Each outcome's witness failed on its base and passed on its candidate: the
view token for the task-list fallback and a create from Settings (the
fallback beating a New task the user started was found by review and fixed
before commit); the selector probe's unavailable-option reason; Plan reopening
at its left viewport, and not making a visible row active in place of its
highlight; the title's top with and without the selector and status
(`bare 15.43, with_selector 11.86` before, 15.0 in every state after); the
`gui.ps1` shell's development flag.

## Long-status failure record

The black-box checkpoint review of `a10b3647` found that at the 1024×640
minimum a status of 80 characters or more beside the shown selector wrapped the
title strip: header 48 → 62 px, title top 15 → 8, selector top 9 → 2 (inside
the 6 px resize band), work panel moved 14 px. The frame gate's earlier status
samples had measured a status the shell hides once ready. With the status
shown and the longest cause text (140 characters) set, the witness failed on
`a10b3647`'s CSS (`header_bottom 82, selector_top 2, title_top 8`; file above)
and passed on `43e037be`. Disposition: fixed in `43e037be`.

## Checkpoint review

The checkpoint review built a state matrix of page × task function × pending
create × window size × frame. It drove the real page and observed each
reachable cell. Every cell held apart from the long-status wrap. It also
recorded three unrecorded assumptions, now in the row's Recorded behaviour,
and two pre-existing defects, BUG-0363 and BUG-0364.

Not reached:
- the automatic fallback with a create pending;
- the stock caption under high contrast;
- a real drag;
- sizes between 1024 and 1267 px.

The user's hand checks (2026-12-14) passed except the badge check, which could
not run: the `gui.ps1` shell never showed the badge until `bbb46427`. The frame
gate observed the badge's rendering; the user has not yet seen it by hand.

## Flakes during the gates

None was reproduced on rerun; all are recorded under M2_PLAN Unowned:
- the rail bulk journey's "held" stage;
- a forced-colors gallery `WinError 1400`;
- one Setup `table_gallery_style` sample.
