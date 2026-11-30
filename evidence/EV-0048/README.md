# M2-A12 test organization verification

Functional verification on 2026-11-30. This compact record replaces the
temporary collection dumps, source inventories, command logs and reviewer
scripts from `build/m2-a12/`. Counts describe this source population; no
execution-time or resource acceptance claim is made.

## Identity and scope

- Baseline: `6beed80660db13ed228a170e3b9901cdcc760c2a`.
- Opening plan and preserved incoming HANDOFF assessment: `b35b7152`.
- Integrated outcome: `23a8f48ec0498f4526160d810453e9fdf320ebdc`, directly
  committed to `milestone2` in the original checkout. No task worktree or
  branch was created. No push was requested or performed.
- Runtime: native Windows x64, Python 3.15.2, pytest 9.2.0,
  pytest-xdist 3.8.0 and Node.js 24.22.1, using the project `.venv`.
- Migration: 77 root collected modules and two verifier modules moved into
  their existing department directories. One verifier-local helper moved with
  its consumers. Sixty collected modules retained their paths. Product,
  tools, configuration, root conftest, assets and frozen custody authority
  stayed unchanged. Root shared support stayed in place.

## Population and detector reconciliation

The baseline ownership map was read from the baseline Git object. The actual
rename map and current path-derived ownership were compared independently by
the builder and outcome reviewer. All 139 modules retain their owners.
Complete and ordinary `pytest --collect-only -q` outputs were compared after
substituting only renamed module paths, with default markers and with `-m ''`.
The reviewer additionally checked uniqueness of node IDs rather than relying
only on sets or totals.

| Population | Baseline | Candidate |
| --- | ---: | ---: |
| Collected modules | 139 | 139 |
| Ordinary cases | 7683 | 7684 |
| Complete cases | 7719 | 7720 |
| Headed cases | 36 | 36 |

Two obsolete catalog-policy nodes became three path-policy nodes. Automatic
ownership and nested-directory ownership replace duplicate catalog assignment;
root and unknown-department refusals replace missing/unowned catalog entries.
The suffix-form case retains its node and tests a known department path.
No behavioral node, assertion, parameter or marker was removed or weakened.

Across the 139 collected modules plus the moved helper, 121 files retained
their baseline physical-byte hashes. Eighteen files have only path, import or
locator repairs, and one has the reviewed policy changes. Source comparisons
against Git normalized checkout newlines before examining those diffs.
Independent search found no stale active POSIX paths, Windows paths or dotted
module references for the 80 moves. Historical evidence, obsolete documents
and the deliberately preserved opening HANDOFF retain historical references.

## Execution and independent outcome review

Commands use `.venv/Scripts/python.exe` unless stated otherwise. Ordinary
acceptance and the parallel check used normal host temporary storage. The
initial sandbox fixture failure is recorded separately in [failure.md](failure.md).

| Check | Result |
| --- | --- |
| Ownership policy, live-data guard and native runpy child seams | 79 passed |
| Broader path-sensitive consumer modules | 780 passed, 1 privilege skip |
| `-m pytest -q -rs --junitxml=...` | 7680 passed, 4 privilege skips, 36 headed deselected |
| Serial JUnit reconciliation | 7684 tests, zero failures, zero errors, 4 skipped |
| `-m pytest -q -n 2 --dist worksteal tests/core tests/planner` | 1459 passed, 1 privilege skip |
| `.venv/Scripts/lint-imports.exe` | 13 kept, zero broken |
| Fresh reviewer's ownership-policy run | 17 passed |
| Active documentation locators and diff whitespace | 34 moved-target references resolved across five documents; clean diff check |

The two focused populations were invoked as follows (output redirects omitted).

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/tools/test_department_policy.py tests/tools/test_live_data_guard.py tests/executor/test_executor_native.py::test_published_copy_metadata_survives_process_exit_after_record --basetemp build/m2-a12/pytest-first-seams
.\.venv\Scripts\python.exe -m pytest -q tests/interfaces/test_cli.py tests/database/test_db_claims.py tests/database/test_db_write_boundary.py tests/workflows/test_database_contracts.py tests/workflows/test_post_execution_workflow.py tests/interfaces/test_package.py tests/interfaces/test_pywebview_runtime.py tests/interfaces/test_settings_facade.py tests/interfaces/test_version.py tests/interfaces/test_wheel_metadata.py tests/tools/test_table_loading_performance.py tests/tools/test_tools_corpus.py tests/tools/test_tools_gui.py tests/database/test_v0_1_0_fixture.py
```

The serial skips concern Windows symlink privileges in final-root admission,
report alias refusal, requested directory aliases and corpus reparse replacement.
They are not new deselections. Headed execution was not rerun because neither
headed harnesses nor their dependencies changed; complete collection retains
every headed node. Parallel verification is bounded compatibility evidence,
not a whole-suite parallel acceptance or speed claim.

The opening plan and completed outcome received separate fresh read-only
reviews. The outcome reviewer inspected the actual rename-aware diff, raw
collections, XML and logs, protected-byte differences and active consumers,
with no findings. Approval bound the staged diff SHA-256
`0ca805ca9af0099a081f11afba2136f7017fb39cfad7fe5d60f32a2d5755693f`,
which was committed as the outcome above.

## Integrated checkpoint review

A fresh read-only reviewer approved the exact integrated outcome above with
no findings. The reviewer began with normal pytest commands and independently
reconciled their results, then inspected source to challenge the assumptions.
All arguments below follow `.venv/Scripts/python.exe -m pytest`.

| Entry point | Observation |
| --- | --- |
| Documented executor nonpositive-chunk node, `-q` | 1 passed |
| `-q tests/executor/test_executor_runtime.py` | 159 passed |
| `--collect-only -q tests/preflight` | 160 collected |
| `--collect-only -q --dept NAME`, all 11 departments | Exact disjoint partition of 7684 ordinary nodes |
| `--collect-only -q --department executor` | Same 658 nodes as short spelling |
| `--collect-only -q --dept core --dept planner` | Exact union, 1460 nodes |
| Documented executor node with `--dept executor` | 1 selected |
| Same node with `--dept planner` | Zero selected, expected exit 5 |
| Executor runtime and preflight files with `--dept executor` | 159 selected, 160 deselected |
| `--collect-only -q --dept unknown_department` | Expected exit 4 and accepted-name guidance |
| Ordinary, `-o addopts= -m headed`, and `-o addopts=` collections | 7684, 36 and 7720; disjoint ordinary/headed union equals complete |
| Policy and live-data guard modules, `-q -rs` | 78 passed |
| Four native/helper nodes, `-q -rs -n 2` | 4 passed |

The additional native/helper nodes were
`tests/executor/test_executor_native.py::test_published_copy_metadata_survives_process_exit_after_record`,
`tests/verifier/test_verifier_native.py::test_windows_reader_verifies_externally_flushed_file_without_cached_fallback`,
`tests/workflows/test_post_execution_workflow.py::test_xv_4_verify_pause_resumes_remaining_without_duplicates`
and `tests/workflows/test_post_execution_workflow.py::test_real_runtime_copy_readback_uses_one_finished_run`.
The documented executor node is
`test_executor_rejects_a_nonpositive_maximum_chunk` in its runtime module.

The review challenged ownership preservation, detector retention, child path
resolution, relocated helper imports, workflow composition, guard scope and
marker separation. Policy fixtures exercised automatic assignment, nested
directories and rejection of root/unknown placements. The frozen custody
helper retained its baseline Git blob. No scenario in this bounded matrix was
unreachable. Headed execution and unavailable privilege-dependent cases remain
the stated limits; no new product behavior was claimed.

Prior serial and import evidence was reused because the relevant source,
producer and checker dependencies remained identical to the reviewed outcome.
Closeout changes only documentation and this evidence record. M2-A7 and all
other planned implementation remain outside this checkpoint.
