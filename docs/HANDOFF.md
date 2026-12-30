# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Taskbar and completion notifications — 2026-12-30, against `d9bbcc48`

**Current state** — [G29](M2_PLAN.md#background-task-feedback) is on
local `milestone2`. G30 is implemented on the recovery branch below.
The two desktop workers share the live result and focus rules. No push.

**Verified** — 12,477 ordinary passes including 12 short-name retries,
13 import contracts and independent diff and integrated reviews. Seventeen
installed journeys covered Settings, task lifecycle, Sync and integrity.
Both final installed native feedback cases passed. Settings saved choices,
Windows accepted one grouped test banner and its isolated key was removed.

**Next** — Ask whether the user saw “2 runs finished · Checksum mismatch”
pop up. The watched retest is `test_feedback_headed.py::test_installed_completion_banner`
in `tests/interfaces/web` with `-o "addopts=" -m headed`. Recheck
`test_slice1_headed.py::test_sh_g_2_headed_data_root_is_physically_isolated`
after the user's development window closes. Rebuild G30 into a reviewed
commit on `milestone2` after verification. Do not merge the recovery commit.
The [browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close),
[BUG-0540](BUGS.md#bug-0540) and hardware work remain with their owners.

**In flight** — `codex/wip-20261230-1315-g30` holds G30 alone.
No other task edits, agents or test runs pending. See
[workspace holds](M2_PLAN.md#workspace-holds).

**Not verified** — Shell banner visibility and painted taskbar colors
and flashes. The isolation test refused to start while the development
mutex was held. Five link-privilege and one admin-share case skipped.
Installed checks used wheels. No frozen release build.
