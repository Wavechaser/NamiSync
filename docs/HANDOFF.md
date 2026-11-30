# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## What is not the problem

- **Duplication is small.** Helpers copied word for word across files add up to about 191 lines. Tests that are identical except for their values add up to about 270 lines. 957 test functions are already parametrized.
- **Runtime is fine.** The suite takes 93 s in parallel, about 1,280 test-seconds in total. The slowest 2% of cases account for 45% of that time. There are only 15 `sleep` calls.
- **`conftest.py` is clean.**

## Findings, ranked by payoff

**1. The folders don't show which department owns a test.**
- 93 test files sit flat at the top of `tests/`: 105k lines, 43% of the tree. Only 4 of the 11 departments have their own folder.
- Ownership therefore lives in a hand-kept list, [_departments.py](tests/_departments.py), which was edited in 58 commits since May.
- Some names mislead:
  - `test_bridge_{resume,scan_scope,selection,tree}.py` belong to **workflows**, and there is no product module called "bridge" there.
  - `test_db_*` belongs to database, but `test_database_*` belongs to workflows.
  - `test_plan_review_limits.py` is filed under **core**, yet it imports modules and workflows.
- **Fix:** make each department a folder, derive ownership from the path, and keep the list only for exceptions. Most of this is `git mv`, and it makes every later step easier to navigate.
- **Constraint:** the frozen `tests/bridge_transport_custody.py` must not move.

**2. There are no shared builders for core test data.**
- Tests construct core objects directly, over and over:

  | Type | Direct constructions | Files |
  |---|---|---|
  | `RunContext` | 269 | 26 |
  | `Dispatcher` | 219 | 15 |
  | `VolumeId` | 116 | 31 |
  | `Root` | 101 | 18 |
  | `MetadataSnapshot` | 50 | 22 |

- None of the files that construct `Root` or `MetadataSnapshot` has a builder for them.
- [test_post_execution_workflow.py](tests/test_post_execution_workflow.py) opens with about 130 lines of imports.
- So adding one field to a core contract means editing a couple of dozen test files.
- **Fix:** a `tests/_builders.py` with keyword-default factories that call the real constructors. Migrate files as contracts change, not in one big sweep. This fits the existing `_service_fixtures.py` rule.

**3. The desktop frontend tests cause most of the test churn.**
- Since May, tests have changed about twice as many lines as product code (396k vs 199k).
- The most-edited test files are `test_frontend_static.py` (115 commits), the gallery files, and the `.mjs` probes (80 to 100 each).
- Each probe runs as a single pytest item and stops at its first failure. For example, `task_shell_probe.mjs` holds 692 assertions, and a failure shows up only as non-zero exit plus stderr.
- About 1,100 lines of fake browser page objects are rewritten inside individual probes, in more than 10 versions. A shared `fake_dom.mjs` exists, but it is underused.
- **Fix:**
  - Let each probe take a scenario name and parametrize pytest over the list. The startup test already does this.
  - Alternatively, use Node's built-in `node:test` runner, which reports each scenario separately.
  - Move the fake page objects into `fake_dom.mjs`.

**4. Some tests are tied to product internals.**
- Across test files I counted 874 reads of underscore-prefixed product names and 454 `monkeypatch` patches of them.
- About half of this is in the executor tests:
  - Much of it is legitimate simulation of Windows failures through `_WINDOWS`, which is read 49 times.
  - But [test_executor_settlement.py](tests/test_executor_settlement.py) also builds private state types directly (`_EffectJournal`, `_Settled`, `_DurableState`), so any internal refactor breaks it.
- **Fix:**
  - Turn the Windows simulation points into named, documented test hooks.
  - Decide whether the executor state machine counts as a contract. If it does, give it a stated internal surface. If not, test it through `run_execution` and settlement.
- This changes architecture ownership.

**5. Some behaviour may be tested at three layers.**
- Database maintenance is tested at db (728 lines), workflow (1,255) and CLI (1,441).
- Backup rotation, a failed removal and a failed history backup appear at all three.
- These files also cost the most runtime: `test_database_maintenance.py` alone is 7.4%.
- I haven't proven the overlap. Each case needs the guarantee-by-guarantee review that TESTS.md requires before reduction.

**6. [TESTS.md](docs/TESTS.md) mixes rules with history.**
- It is 616 lines. The run levels, departments and markers share space with incident history (AB-7/AB-8, compositor crash IDs) and per-feature test contracts.
- A new maintainer needs about 150 lines of rules.
- **Fix:** move the history to the evidence records or BUGS, and the per-feature contracts to the component documents that own them.

## Suggested order

1, then 2, then 3, then 6 are mechanical or additive and low risk. 4 and 5 need your decisions first.

All of this spans several separately deliverable outcomes, so under AGENTS it should be made into formal batches rather than applied as small changes.

**Caveats:**
- The counts come from AST/git scripts I kept in the session scratchpad.
- Churn covers 1,200 commits since 2026-05-01.
- Timings come from one parallel run on this machine and are diagnostic, not acceptance evidence.