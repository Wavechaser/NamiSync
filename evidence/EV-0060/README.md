# EV-0060: M2-B12, M2-B13 and M2-B16 to M2-B19 (2026-12-16)

Evidence for checkpoints M2-B12 (CLI parity, B12a to B12e) and M2-B13
(presets, B13a and B13b), and the rows inserted by user decision along the
way: M2-B16 (path identity owner), M2-B17 (CLI error owner), M2-B18 (settings
file replace under readers) and M2-B19 (folder choice table under applies).
The outcomes, decisions, commits and dispositions are in
[M2_PLAN](../../docs/M2_PLAN.md)'s rows and Segment B ledger, the findings in
[BUGS](../../docs/BUGS.md), and the rules in
[DESKTOP_UI](../../docs/DESKTOP_UI.md), [BRIDGE](../../docs/BRIDGE.md) and
[FEATURES](../../docs/FEATURES.md). Origin: the session scratch of branch
`claude/m2-b12-b13-checkpoints-1350ee` at `349d4c5e`, fast-forwarded into
`milestone2`. Written by the orchestrator from the builders' and reviewers'
reports and checked against the files here.

Profile: Windows 11 Pro 10.0.26300, development `.venv` of the main checkout.

| File | What it is |
| --- | --- |
| `gates/ordinary.txt` | The ordinary suite (`-m "not headed"`) on `349d4c5e`, the closing state: 9119 passed, 4 skipped, 2 failed (record below) |
| `screens/presets-listed.png` | Setup's Presets card from the headed journey: folders, availability and each sync preset's options line, dimmed on the offline row |
| `screens/presets-edit-rename.png` | Edit mode with an inline rename open |
| `screens/presets-edit-delete.png` | Edit mode with the inline delete confirmation, the pressed Edit presets toggle and the `delete` glyph |

## Gate failure record

The ordinary suite failed 2 of 9121, both in
`tests/tools/test_table_loading_performance.py`
(`test_table_loading_restores_after_child_failure`,
`test_table_loading_instrumented_modules_parse`): the table-loading tool's
`data_table.js` anchor no longer matches since M2-B15's `00a11ce0`. Product
behaviour is unaffected. Disposition: open as
[BUG-0399](../../docs/BUGS.md#bug-0399), outside these checkpoints.

## Headed runs (from reports, receipts not retained)

Each headed run was isolated: its own TEMP, TMP, LOCALAPPDATA, `--basetemp`
and working directory under the session scratch, with explicit data folders.
- M2-B13b's three-launch presets journey (`test_presets_headed.py`): passed on
  the final edit-mode tree, and before it after each B13b change (outcomes 1
  to 6, the checkpoint fixes, the runner, the options line).
- The component gallery (`test_component_gallery_headed.py`, 4 cases): passed
  on the final tree, with the Presets specimens including edit mode.
- B13's black-box checkpoint review drove the real host before the runner,
  the options line, edit mode and M2-B19; those later changes each had their
  own adversarial review and headed runs. No second whole-checkpoint review
  ran on the final state.

## Witnesses

Each outcome's probe or test assertions failed on its base and passed after
it, and deliberately broken variants were caught: for the presets card the
final mutant sets killed 151 of 151 (runner, status, failure texts, edit mode)
and 17 of 17 (options line); M2-B19 killed 20 of 20 Python and 23 of 23
JavaScript mutants. `lint-imports` kept 13 contracts. The runner's static owner
scan in `test_presets_frontend.py` catches 15 seeded violations; its known
gaps are [BUG-0403](../../docs/BUGS.md#bug-0403) and
[BUG-0404](../../docs/BUGS.md#bug-0404).
