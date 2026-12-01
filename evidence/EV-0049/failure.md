# A12 follow-up controls and superseded runs

Separate from acceptance. These observations were made on 2026-12-01 during
the follow-up from `f3231b91894523db9156b45da171879fd9f53b39`. Accepted repairs
are in `dd324eaae97367cb6a0c2fc3cad809ef82ee1018`.

## Retained assertions detect the original defects

On the F1 candidate, replace only the two `quote(..., safe="/:")` URI path
expressions with their original raw slash-normalized strings. Run
`pytest -q tests/tools/test_live_data_guard.py -k sqlite_uri_and_path_spellings`.
Observed: four failures, eight passes, 55 deselected. Both raw URI spellings
fail `_refused("sqlite3.connect", (database(fake_root),), fake_root)`: actual
false, required true. The sandbox temporary ancestor itself contains `#`,
so both the ordinary and explicit reserved-ancestor parameter variants fail.
This is a fixture defect; it does not establish a guard escape. Restore the
candidate before acceptance. The six added reserved-ancestor cases ensure the
same defect remains observable outside that sandbox path.

Replace only root conftest's `config.option.importmode = "importlib"` with
`pass`, retaining the candidate collision fixtures. Run
`pytest -q tests/tools/test_department_policy.py -k same_named_modules`.
All eight fail: the mini-repository's second `test_same_name.py` produces a
real import-file mismatch; child exit code is 2, required 0. Normal and cleared
`addopts`, ordinary, each department and their union are covered. Restore the
candidate. Final F1 focused, tools and serial runs pass both repairs.

## Superseded configuration and host selection

An intermediate importlib configuration made 16 annotation imports resolve
the wrong `conftest`; collection failed. The fix qualifies their actual test
fixture owner. An addopts-only importlib choice was rejected because release
commands clear addopts. Final configuration enforces repository import identity
in the root hook, including explicit prepend requests. Intermediate collection
output was overwritten during iteration; its 16 errors were observed in the
tool transcript, not retained as a final acceptance receipt.

An early sandbox tools run returned 20 failures, 575 passes, four skips and
7131 deselections. Hard-link/corpus/evidence operations and two junction
fixture variants encountered unavailable native permissions; the launcher and
settlement diagnostics also failed in that environment. The atomic snapshot
case reports `os.link` with WinError 5 rather than the required successful
publication. A sandbox ordinary run was interrupted and provides no acceptance
result. No product change was made to satisfy these runs. Host tools and the
full serial suite passed on the frozen F1 candidate; final evidence uses host
execution for native requirements.

The 20 failed sandbox predicates, grouped without dropping any failed case:

| Cases (names omit `test_`) | Observed / required |
| --- | --- |
| verifier_rejects_a_report_hardlink_to_corpus_content; verifier_rejects_a_sidecar_hardlink_to_corpus_content; claim_refuses_a_hard_linked_ownership_marker; exact_cleanup_refuses_replaced_and_hard_linked_outputs; exact_cleanup_refuses_oversized_and_hard_linked_output_manifests; seal_refuses_links | WinError 5 while constructing links / fixture link creation succeeds before refusal assertions |
| output_at_or_inside_the_live_root_is_refused[junction], [junction-inside] | WinError 5 / junction fixture creation succeeds |
| template_update_and_backup_outputs_are_exactly_cleaned | executor command returned 2 / required 0 |
| windows_powershell_refuses_before_running_the_launcher | AuthorizationManager/UnauthorizedAccess stderr / required `7.0` version-refusal text |
| authoritative_recording_projection_pins_the_seven_target_rows; scenario_reports_pair_by_row_and_reject_row_set_drift; expanded_observer_and_collaborator_rows_are_exact_and_clean[failure.byte-published-added_rows0] | replace/after fault rule remaining 1 / required consumed, remaining 0 |
| recorder_trace_retains_complete_normalized_payloads_and_results | `updated` missing from result set / required included |
| exact_policy_projection_rejects_every_public_axis_drift | `backup` key absent / required available to perturb |
| exact_tree_metadata_catalog_rejects_wrong_stage_relations; cleanup_matrix_covers_failed_pre_retry_cleanup | replace/before fault rule remaining 1 / required consumed, remaining 0 |
| same_execution_set_resume_reuses_then_retires_continuation | remaining operation incomplete / required completed |
| expanded_observer_and_collaborator_rows_are_exact_and_clean[failure.nonbyte-commit-added_rows1] | WinError 5 constructing delete-restored link / required link creation |
| snapshot_write_is_atomic_and_refuses_implicit_overwrite | WinError 5 publishing with os.link / required successful initial publication |

Native permission failures are directly observed. The exact causal chain for
each later audit assertion was not separately reproduced; they are not claimed
as independently diagnosed product defects. All corresponding host cases pass.

Importlib permits qualified fixture-type imports whose class objects can have
different identity from the plugin's annotation definitions. Direct inspection
found no runtime type-identity consumer; existing factories and returned values
are preserved. This is an annotation diagnostic, not a promised identity
contract or an acceptance failure.

## F3: adverse controls and extraction corrections

The final native-loader controls operate on copied assets. Changing only the
app's bridge import quote spelling passes the existing application bulk
scenario. Removing `controlAllTasks` from that import reaches its retained
bulk callback-count assertion: actual 0, required 1, child exit 1. Native
linking and this behavioral control replace the one retired regex-based
missing-import harness check. The permanent tests in
`test_frontend_static.py` retain the recipes. Shared cache identity and parent
cleanup after successful, failed and timeout-killed children also pass; the
failure control requires its sentinel and the timeout control verifies a
graph was actually created before termination.

For the standalone Setup batch case, a scratch copy of `setup.js` retained
only mount guards on single Create, dropping its batch/other fences. The
retained assertion that queued batches leave Create visible but unavailable
failed: disabled was false, required true; child exit 1. This was performed
after giving the standalone scenario the original explicit source state.
The aggregate callback sequence independently retains the original full path.

During extraction, one case printed `ok` twice, failing only its exact stdout
check; removing the duplicated print corrected it. Review found the shared
driver had broadened form containment from 10 to 20 seconds and an unused
stub had changed from a rejected Promise to a synchronous throw. Both original
semantics were restored. Review also corrected the standalone batch's initial
source ambiguity, which could otherwise mask its intended disabled-button
reason. These are contained corrections within the finite declared migration;
no product fix, test retirement or scope extension resulted. The 72-case
correction run and final serial gate use the corrected sources.
