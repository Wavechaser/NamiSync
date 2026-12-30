// Parameterized outcomes, recovery actions and confirmation wording are
// observable behavior. Incidental progress labels only need usable text.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";

const { cause, causeCodes, wording, ERROR_MESSAGES } = await import(pathToFileURL(process.argv[2]).href);

const examples = [
  ["close_wait", {}, null, "Wait for this Close request to finish."],
  ["close_note_unanswered", { count: 2 }, null, "2 tasks stay open because some files still need to be checked or acknowledged. You can still close them on their own."],
  ["inventory_view_changed", {}, null, "View changed. Current inventory view shown."],
  ["plan_view_changed", {}, null, "View changed. Current view restored."],
  ["inventory_refused_scan", {}, null, "Inventory unavailable for the refused scan. Check the location, reconnect its drive if needed, then select Refresh inventory."],
  ["plan_detail_changed", {}, null, "Plan changed. Select Reload view to read current details."],
  ["selection_changed_elsewhere", {}, null, "Selection changed elsewhere. Current selection shown."],
  ["execution_confirmed_starting", {}, null, "Starting confirmed execution…"],
  ["plan_again_wait", {}, null, "Wait for the current action, then try Plan again."],
  ["batch_created", {}, null, "Plan task created."],
  ["setup_unreadable", {}, null, "Task setup could not be read. Select the task to retry."],
  ["close_pending", {}, null, "Close is still pending. Select Retry close to check whether cleanup finished."],
  ["close_wait_inventory", {}, null, "Wait for the current inventory action before closing this task."],
  ["close_wait_cancel", {}, null, "Wait for the current Cancel request before closing this task."],
  ["close_batch_active", {}, null, "Wait for this task's active batch submission before closing."],
  ["close_batch_pair", {}, null, "Resolve this task's submitting or unknown batch pair before closing."],
  ["batch_return_to_sync", {}, null, "Return to Sync to resolve its in-flight batch request before starting Inventory."],
  ["view_delayed", {}, null, "View response delayed. Select Reload view to read its current state."],
  ["view_update_pending", {}, null, "View update is still pending. Select Reload view to read the current review."],
  ["review_unavailable", {}, null, "Current review unavailable. Select Reload view to try again."],
  ["more_rows_unavailable", {}, null, "More rows unavailable. Scroll to retry."],
  ["inventory_changed", {}, null, "Inventory changed. Select Reload view to continue."],
  ["plan_changed", {}, null, "Plan view changed. Select Reload view to continue."],
  ["inventory_rows_unavailable", {}, null, "Inventory rows unavailable. Select Reload view to retry."],
  ["inventory_detail_changed", {}, null, "Inventory changed. Select Reload view to read current details."],
  ["details_unavailable", {}, null, "Details unavailable. Select the item again to retry."],
  ["plan_detail_retry", {}, null, "Highlight the item again to retry planned details."],
  ["operation_detail_retry", {}, null, "Highlight the item again to retry operation detail."],
  ["execution_refresh_retry", {}, null, "Execution status refresh delayed. Select the task to retry."],
  ["highlight_pending", {}, null, "Highlight is still pending. Select Reload view to read the current highlight."],
  ["highlight_unavailable", {}, null, "Highlight response unavailable. Select Reload view to read the current highlight."],
  ["highlight_changed_retry", {}, null, "Highlight changed while navigation finished. Review the current highlight, then try again."],
  ["destination_delayed", {}, null, "Destination response delayed. Select Reload view to read the current review."],
  ["destination_review_changed", {}, null, "Review changed before the destination could be shown. Select Reload view to read the current review."],
  ["destination_unavailable", {}, null, "Destination response unavailable. Select Reload view to read the current review."],
  ["highlight_changed_select", {}, null, "Highlight changed. Highlight the intended items again before changing selection."],
  ["selection_changed_reload", {}, null, "Selection changed. Select Reload view to continue."],
  ["selection_refused", {}, null, "Selection response was refused. Reloading review…"],
  ["plan_failed_review", {}, null, "Plan failed review. Inspect notices and create a fresh plan."],
  ["selection_changed_execute", {}, null, "Selection changed. Review it before executing."],
  ["plan_refused", {}, null, "Plan refused. Create a fresh plan."],
  ["rebaseline_unavailable", {}, null, "Rebaseline confirmation unavailable. Selection was not changed."],
  ["selection_changed_reloading", {}, null, "Selection changed before confirmation. Reloading the current selection…"],
  ["verification_not_started", {}, null, "Verification did not start. This action needs successful copied files and an available target."],
  ["inventory_refresh_refused", {}, null, "Inventory refresh was refused. Review this task and try again."],
  ["visibility_refused", {}, null, "Visibility change was refused. Review this task and try again."],
  ["folder_pending", {}, null, "Folder choice is still pending. Wait, or edit this folder to choose again."],
  ["mount_pending", {}, null, "Mount choice is still pending. Wait, or choose another mount."],
  ["batch_preparing", {}, null, "Checking settings…"],
  ["batch_blank_retained", {}, null, "The blank task was retained; its plan was not submitted because the batch changed."],
  ["outcome_unconfirmed", {}, null, "Original outcome cannot be confirmed. Close and reopen NamiSync to review current state."],
  ["outcome_invalid_result", {}, null, "Original desktop result failed validation (invalid_result). Close and reopen NamiSync to review current state."],
  ["outcome_checking", {}, null, "Checking the original outcome…"],
  ["outcome_unavailable", {}, null, "Outcome unavailable. Select Check outcome to observe the original request, or close and reopen NamiSync to review current state."],
  ["outcome_delayed", {}, null, "Response delayed. Waiting for the original outcome; Check outcome is available."],
  ["outcome_pending", {}, null, "Original result is still pending. Select Check outcome to observe the original request."],
  ["task_capacity_held", { isHeld: () => true, fallback: cause("task_create_refused") }, null, "All 128 task slots are in use, including the one kept for replacing a task. Close a finished task, then try again."],
  // An ordinary start needs a slot beside the reserved one.
  ["task_capacity", {}, "start", "All 128 task slots are in use, including the one kept for replacing a task. Close two finished tasks, then try again."],
  ["task_capacity_held", { isHeld: () => true, fallback: cause("task_create_refused"), context: "start" }, null, "All 128 task slots are in use, including the one kept for replacing a task. Close two finished tasks, then try again."],
  ["task_capacity_held", { isHeld: () => false, fallback: cause("task_create_refused"), context: "start" }, null, "A task could not be created. Close an unused task or wait, then try again."],
  ["task_slot_reserved_held", { isHeld: () => true, fallback: cause("task_create_refused") }, null, "The last of 128 task slots is kept for replacing a task. Close a finished task, then try again."],
  ["task_slot_reserved_held", { isHeld: () => false, fallback: cause("task_create_refused") }, null, "A task could not be created. Close an unused task or wait, then try again."],
  ["task_capacity_held", { isHeld: () => false, fallback: cause("task_create_refused") }, null, "A task could not be created. Close an unused task or wait, then try again."],
  ["task_updates_stopped", {}, null, "Task updates stopped. Select Retry updates on this task to restore execution controls."],
  ["task_updates_stopped_close", {}, null, "Task updates stopped. Close can be retried."],
  ["task_recovery_paused", {}, null, "Task recovery paused. Select Retry updates on this task."],
  ["task_updates_unavailable", {}, null, "Task updates are still unavailable. Select Retry updates to try again."],
  ["close_check_inventory", {}, null, "Check the original inventory outcome before closing this task."],
  ["close_check_cancel", {}, null, "Check the original Cancel outcome before closing this task."],
  ["close_check_review", {}, null, "Check the original review outcome before closing this task."],
  ["selection_unavailable_shown", {}, null, "Selection response unavailable. Current authoritative selection shown."],
  ["selection_unavailable_reload", {}, null, "Selection response unavailable. Select Reload view to continue."],
  ["selection_committed", {}, null, "Selection was locked for execution. Your change was not applied."],
  ["confirm_destructive", {}, null, "Confirm destructive changes in the dialog."],
  ["confirmation_unavailable", {}, null, "Confirmation unavailable. Selection remains editable."],
  ["confirmation_mismatch", {}, null, "Confirmation no longer matches. Review selection again."],
  ["execution_admission_running", {}, null, "Execution admission is already in progress."],
  ["execution_not_started", {}, null, "Execution did not start. Selection remains editable."],
  ["integrity_confirm_rebaseline", {}, null, "Confirm Rebaseline in the dialog."],
  ["folder_unconfirmed_review", {}, null, "Folder choice could not be confirmed. Review or choose this folder again."],
  ["folder_unconfirmed", {}, null, "Folder choice could not be confirmed. Choose it again."],
  ["mount_unconfirmed", {}, null, "Folder choice could not be confirmed. Choose a mount again."],
  ["batch_child_changed", {}, null, "Could not confirm an unchanged blank task. Plan not submitted."],
  ["plan_unavailable", {}, "rail-unread", "Plan unavailable. Select the task to retry."],
  ["plan_unavailable", {}, "rail-sync", "Plan unavailable. Open this task’s Sync page to retry."],
  ["inventory_unavailable", {}, "rail-unread", "Inventory unavailable. Select the task to retry."],
  ["inventory_unavailable", {}, "rail", "Inventory unavailable."],
  ["inventory_changed", {}, "rail-unread", "Inventory changed. Select the task to continue."],
  ["inventory_changed", {}, "rail", "Inventory changed."],
  ["inventory_refused_scan", {}, "rail", "Inventory unavailable for the refused scan. Check the location and reconnect its drive if needed."],
  ["plan_unavailable", {}, "reload-busy", "Plan view unavailable."],
  ["batch_elsewhere", {"origin": "Task 3"}, null, "Resolve the batch request in Task 3 before starting this task separately."],
  ["batch_elsewhere", {"origin": null}, null, "Resolve the batch request in its originating task before starting this task separately."],
  ["follow_none", {"subject": "operation"}, null, "No operation is active."],
  ["follow_excluded", {"subject": "item"}, null, "The current item is excluded from this view."],
  ["follow_unavailable", {"subject": "operation"}, null, "Current operation navigation is unavailable. Try again."],
  ["view_unavailable", {"reload": "Reload view"}, null, "View response unavailable. Select Reload view to retry."],
  ["execution_refused", { origin: "preflight", codes: [
    "incomplete_source_scan", "incomplete_target_scan", "root_unavailable", "root_changed",
    "roots_overlap", "volume_clone_ambiguous", "selection_not_closed", "operation_blocked",
    "blocked_correspondence", "dependency_unavailable", "observation_unavailable", "source_drift",
    "target_drift", "destination_appeared", "type_changed", "identity_changed", "size_changed",
    "mtime_changed", "metadata_changed", "insufficient_space", "trash_unavailable", "trash_escape",
    "trash_off_volume", "trash_not_writable", "trash_reparse", "path_escape", "path_unrepresentable",
  ] }, null,
    "Execution preflight refused. The source scan is incomplete. Check source access. "
    + "The target scan is incomplete. Check target access. A reviewed folder is unavailable. "
    + "Reconnect its drive and check access. A reviewed folder changed. "
    + "Check the source and target folders. The source and target overlap. Choose separate folders. "
    + "A drive identity is ambiguous. Disconnect the duplicate drive. "
    + "The selection is missing required operations. Review its dependencies. "
    + "A selected operation is blocked. Inspect the plan notices. A source or target item is blocked. "
    + "Inspect the plan notices. A required operation is unavailable. Inspect the plan notices. "
    + "An item could not be checked. Check folder access and file locks. "
    + "A source item changed after review. A target item changed after review. "
    + "An item appeared at a planned destination after review. "
    + "An item changed between a file and a folder after review. An item was replaced after review. "
    + "An item's size changed after review. An item's modification time changed after review. "
    + "An item's metadata changed after review. The target has insufficient free space. "
    + "Free space on its drive. The recovery folder is unavailable. Check target access. "
    + "The recovery folder resolves outside the target. Check its location. "
    + "The recovery folder is on a different drive. Check its location. "
    + "The recovery folder is not writable. Check its permissions. "
    + "The recovery folder uses an unsupported link. Check its location. "
    + "An item resolves outside its reviewed folder. Check links in the folders. "
    + "An item path cannot be used on Windows. Check its name and path length. "
    + "Resolve these issues, then restart task with Plan Again."],
  ["execution_refused", {"origin": "commitment", "codes": []}, null, "Execution commitment is invalid. Restart task with Plan Again."],
  ["execution_refused", {"origin": "ledger-replaced", "codes": []}, null, "The ledger was replaced (restored or reset) after this plan was made, so the plan did not run. Restart task with Plan Again."],
  ["execution_refused", {"origin": null, "codes": []}, null, "Execution did not start. Restart task with Plan Again."],
  // Where the page offers Retry, the same refusal names it.
  ["execution_refused", {"origin": "preflight", "codes": ["source_drift"]}, "retry", "Execution preflight refused. A source item changed after review. Resolve these issues, then select Retry."],
  ["execution_refused", {"origin": "commitment", "codes": []}, "retry", "Execution commitment is invalid. Select Retry."],
  ["execution_refused", {"origin": "ledger-replaced", "codes": []}, "retry", "The ledger was replaced (restored or reset) after this plan was made, so the plan did not run. Select Retry."],
  ["execution_refused", {"origin": null, "codes": []}, "retry", "Execution did not start. Select Retry."],
  ["ledger_restored", {}, null, "The ledger was replaced after this folder was chosen. Choose the folder again."],
  ["ledger_restored", {}, "review", "The ledger was replaced after this folder was chosen."],
  ["ledger_restored", {}, "edit-setup", "The ledger was replaced after this folder was chosen. Select Edit setup and choose the folder again."],
  ["ledger_restored", {}, "edit-setup-sync", "The ledger was replaced after this folder was chosen. Select Sync, then Edit setup, and choose the folder again."],
  ["replace_unconfirmed", {"action": "Retry"}, null, "Nothing was started, because it would discard this task's changed selection. Select Retry to start again."],
  ["replace_folders", {}, null, "A folder of this task couldn't be found or used. Select Edit setup to check its folders."],
  ["replace_ledger_restored", {}, null, "The ledger was replaced after this task's folders were chosen. Select Edit setup and choose them again."],
  ["replace_draft_refused", {}, null, "The edited setup could not be started. Select Edit setup to try again."],
  ["replace_refused", {}, null, "This task could not be started again."],
  ["replace_kept_audit", {}, null, "History recording degraded: the previous attempt stays in the task list, because some or all of its run may be missing from History. This does not affect your files."],
  ["replace_kept_close", {}, null, "The previous task could not be closed. Select Close on it to try again."],
  ["replace_unclosed", {"action": "Close"}, null, "This task was replaced but could not be closed. Select Close to try again."],
  ["list_unread_created", {}, null, "Task created. Could not confirm whether it is still open."],
  ["list_unread_replaced", {}, null, "Task started again. Could not confirm whether the previous one closed."],
  ["control_not_accepted", {"action": "pause", "detail": null}, null, "The pause request was not accepted."],
  ["control_not_accepted", {"action": "cancel", "detail": ""}, null, "The cancel request was not accepted."],
  ["control_not_accepted", {"action": "pause", "detail": "Wire detail text."}, null, "Wire detail text."],
  ["control_refused", {"action": "resume"}, null, "Resume refused. Follow live status."],
  ["bulk_result", {"action": "resume", "counts": {"resumed": 2}}, null, "Resumed 2."],
  ["bulk_result", {"action": "resume", "counts": {"resumed": 0}}, null, "Nothing to resume."],
  ["bulk_result", {"action": "resume", "counts": {"resumed": 0, "opening": 1}}, null, "1 is still opening and was not resumed."],
  ["bulk_result", {"action": "resume", "counts": {"resumed": 2, "opening": 2}, "batch": true}, null, "Resumed 2; 2 are still opening and were not resumed; batch resumed."],
  ["bulk_result", {"action": "pause", "counts": {"paused": 0, "held": 0, "already_pausing": 0, "still_running": 0}}, null, "Nothing to pause."],
  ["bulk_result", {"action": "pause", "counts": {"paused": 2, "held": 1, "already_pausing": 1, "still_running": 1}}, null, "Paused 2, held 1; 1 already pausing; 1 cannot pause and keeps running."],
  ["bulk_result", {"action": "pause", "counts": {"paused": 0, "held": 3, "already_pausing": 0, "still_running": 2}}, null, "Held 3; 2 cannot pause and keep running."],
  ["bulk_result", {"action": "pause", "counts": {"paused": 0, "held": 0, "already_pausing": 0, "still_running": 0}, "batch": true}, null, "Batch paused."],
  ["bulk_result", {"action": "pause", "counts": {"paused": 2, "held": 1, "already_pausing": 0, "still_running": 1}, "batch": true}, null, "Paused 2, held 1; 1 cannot pause and keeps running; batch paused."],
  ["bulk_result", {"action": "resume", "counts": {"resumed": 0}, "batch": true}, null, "Batch resumed."],
  ["bulk_result", {"action": "resume", "counts": {"resumed": 2}, "batch": true}, null, "Resumed 2; batch resumed."],
  ["bulk_unconfirmed", {"name": "Pause all", "action": "pause", "batch": true, "usable": true}, null, "Batch paused. Pause all could not be confirmed for other tasks. Check the task statuses, then use Pause all again if needed."],
  ["bulk_not_run", {"name": "Resume all", "action": "resume", "batch": true, "usable": true}, null, "Batch resumed. Resume all did not run for other tasks. Check the task statuses, then use Resume all again if needed."],
  ["bulk_unconfirmed", {"name": "Pause all", "action": "pause", "batch": true, "usable": false}, null, "Batch paused. Pause all could not be confirmed for other tasks. Check the task statuses."],
  ["bulk_not_run", {"name": "Resume all", "action": "resume", "batch": true, "usable": false}, null, "Batch resumed. Resume all did not run for other tasks. Check the task statuses."],
  ["bulk_unconfirmed", {"name": "Pause all", "usable": false}, null, "Pause all could not be confirmed. Check the task statuses."],
  ["batch_paused", {"resume": true}, null, "Batch paused. Use Resume all to continue it."],
  ["batch_paused", {"resume": false}, null, "Batch paused."],
  ["batch_paused_elsewhere", {"origin": "Task 3", "resume": true}, null, "The batch in Task 3 is paused. Use Resume all to continue it before creating this one."],
  ["batch_paused_elsewhere", {"origin": "Task 3", "resume": false}, null, "The batch in Task 3 is paused."],
  ["bulk_unconfirmed", {"name": "Pause all", "usable": true}, null, "Pause all could not be confirmed. Check the task statuses, then use Pause all again if needed."],
  ["bulk_not_run", {"name": "Resume all"}, null, "Resume all did not run. Try again in a moment."],
  ["bulk_result", {"action": "cancel", "counts": {"canceling": 3}, "checks": 0}, null, "Cancel requested for 3 tasks."],
  ["bulk_result", {"action": "cancel", "counts": {"canceling": 1}, "checks": 0}, null, "Cancel requested for 1 task."],
  ["bulk_result", {"action": "cancel", "counts": {"canceling": 0}, "checks": 0}, null, "Nothing was left to stop."],
  ["bulk_result", {"action": "cancel", "counts": {"canceling": 2}, "checks": 1}, null, "Cancel requested for 2 tasks. Stopped 1 folder check."],
  ["bulk_result", {"action": "cancel", "counts": {"canceling": 0}, "checks": 2}, null, "Stopped 2 folder checks. Nothing else was left to stop."],
  ["bulk_unconfirmed", {"name": "Stop all", "action": "cancel", "batch": false, "usable": true}, null, "Stop all could not be confirmed. Check the task statuses, then use Stop all again if needed."],
  ["bulk_unconfirmed", {"name": "Stop all", "action": "cancel", "batch": false, "usable": false}, null, "Stop all could not be confirmed. Check the task statuses."],
  ["bulk_not_run", {"name": "Stop all", "action": "cancel", "batch": false, "usable": true}, null, "Stop all did not run. Try again in a moment."],
  ["bulk_not_run", {"name": "Stop all", "action": "cancel", "batch": false, "usable": false}, null, "Stop all did not run."],
  ["bulk_unconfirmed", {"name": "Stop all", "action": "cancel", "batch": false, "checks": 2, "usable": true}, null, "Stopped 2 folder checks. Stop all could not be confirmed for other tasks. Check the task statuses, then use Stop all again if needed."],
  ["bulk_unconfirmed", {"name": "Stop all", "action": "cancel", "batch": false, "checks": 1, "usable": false}, null, "Stopped 1 folder check. Stop all could not be confirmed for other tasks. Check the task statuses."],
  ["bulk_not_run", {"name": "Stop all", "action": "cancel", "batch": false, "checks": 1, "usable": true}, null, "Stopped 1 folder check. Stop all did not run for other tasks. Check the task statuses, then use Stop all again if needed."],
  ["bulk_not_run", {"name": "Stop all", "action": "cancel", "batch": false, "checks": 1, "usable": false}, null, "Stopped 1 folder check. Stop all did not run for other tasks. Check the task statuses."],
  ["pausing_all", {}, null, "Pausing all tasks…"],
  ["stop_all_count", {"count": 3}, null, "3 tasks can be stopped."],
  ["stop_all_count", {"count": 1}, null, "1 task can be stopped."],
  ["stop_all_count", {"count": 0}, null, "Nothing is left to stop."],
  ["stop_all_delayed", {"wait": true, "check": true}, null, "Pause all has not answered yet. Nothing was stopped. Wait, or close this and select Check Pause all outcome."],
  ["stop_all_delayed", {"wait": true, "check": false}, null, "Pause all has not answered yet. Nothing was stopped. Wait for its answer."],
  ["stop_all_delayed", {"wait": false, "check": true}, null, "Pause all has not answered yet. Nothing was stopped. Close this, then select Check Pause all outcome."],
  ["stop_all_refused", {"usable": true}, null, "Pause all did not run. Nothing was stopped. Close this, then select Stop all again in a moment."],
  ["stop_all_refused", {"usable": false}, null, "Pause all did not run. Nothing was stopped. Close this."],
  ["stop_all_unconfirmed", {"usable": true}, null, "Pause all could not be confirmed. Nothing was stopped. Close this and check the task statuses, then select Stop all again."],
  ["stop_all_unconfirmed", {"usable": false}, null, "Pause all could not be confirmed. Nothing was stopped. Close this and check the task statuses."],
  ["stop_all_queued", {"resume": true}, null, "Queued pairs stay queued. Resume all would create them."],
  ["stop_all_queued", {"resume": false}, null, "Queued pairs stay queued."],
  ["stop_all_starting", {}, null, "A task still starting is not counted. If it starts after the stop, use its own Cancel."],
  ["integrity_starting", {"mode": "verify"}, null, "Starting verification…"],
  ["integrity_starting", {"mode": "baseline"}, null, "Starting baseline…"],
  ["integrity_starting", {"mode": "rebaseline"}, null, "Starting rebaseline…"],
  ["inventory_result", {"label": "Acknowledge missing", "applied": 1, "noop": 2, "stale": 3, "conflict": 4, "unresolved": 0, "total": 10, "disposition": "completed", "unconfirmed": false}, null, "Acknowledge missing: 1 applied, 2 already set, 3 stale, 4 conflicted, 0 unresolved of 10 missing items."],
  ["inventory_result", {"label": "Restore visibility", "applied": 0, "noop": 1, "stale": 0, "conflict": 0, "unresolved": 0, "total": 1, "disposition": "completed", "unconfirmed": true}, null, "Restore visibility: 0 applied, 1 already set, 0 stale, 0 conflicted, 0 unresolved of 1 missing items. Current visibility is not confirmed yet."],
  ["inventory_result", {"label": "Acknowledge missing", "disposition": "ledger-replaced"}, null, "Acknowledge missing: The ledger was replaced. Nothing changed. Choose the folder again."],
  ["inventory_result", {"label": "Acknowledge missing", "disposition": "failed"}, null, "Acknowledge missing failed. Nothing changed."],
  ["inventory_result", {"label": "Restore visibility", "disposition": "commit-unknown"}, null, "Restore visibility: Could not confirm the change. Check the missing items before trying again."],
];

const exercised = new Set();
for (const [code, params, context, expected] of examples) {
  assert.equal(wording(cause(code, params), context), expected, `${code} ${context ?? ""}`);
  if (context === null) exercised.add(code);
}

const codes = causeCodes();
assert.equal(new Set(codes).size, codes.length, "cause codes are unique");
for (const code of codes) {
  if (exercised.has(code)) continue;
  const text = wording(cause(code));
  assert.equal(typeof text, "string", code);
  assert.ok(text.trim(), code);
}
for (const [code, expected] of Object.entries(ERROR_MESSAGES)) {
  assert.equal(wording(cause(code)), expected, code);
}

// Every context variant the table defines has a golden row.
const source = await readFile(process.argv[2], "utf8");
const wireContexts = source.slice(source.indexOf("const ERROR_CONTEXTS"), source.indexOf("});", source.indexOf("const ERROR_CONTEXTS")));
const defined = [...source.matchAll(/(\w+): \{[^{}]*contexts: \{([^}]*)\}/g), ...wireContexts.matchAll(/(\w+): \{([^}]*)\}/g)]
  .flatMap(([, code, block]) => [...block.matchAll(/^\s*"?([a-z-]+)"?:/gm)].map(([, context]) => `${code} ${context}`));
const golden = [...new Set(examples.filter(([, , context]) => context !== null).map(([code, , context]) => `${code} ${context}`))];
assert.deepEqual(golden.sort(), defined.sort(), "every context variant has golden wording");

// The task recovery family is the five texts one holder replaces together.
assert.deepEqual(causeCodes("task-recovery"), ["task_updates_stopped", "task_updates_stopped_close",
  "task_recovery_paused", "task_updates_reconnecting", "task_updates_unavailable"]);

// A cause is frozen with its params; an unknown code or context is refused.
const frozen = cause("bulk_result", { action: "pause", counts: { paused: 1 } });
assert.ok(Object.isFrozen(frozen) && Object.isFrozen(frozen.params) && Object.isFrozen(frozen.params.counts));
assert.throws(() => cause("no_such_cause"), TypeError);
assert.throws(() => wording({ code: "no_such_cause", params: {} }), TypeError);
assert.throws(() => wording(cause("close_wait"), "rail-unread"), TypeError);
// The one live parameter: a function is refused on every code but a lapses code,
// and a lapses cause needs isHeld and a table-cause fallback.
const rest = cause("task_create_refused");
assert.throws(() => cause("bulk_result", { action: "pause", counts: { paused: () => 1 } }), TypeError);
assert.throws(() => cause("task_create_refused", { isHeld: () => true, fallback: rest }), TypeError);
assert.throws(() => cause("task_capacity_held", { fallback: rest }), TypeError, "isHeld is required");
assert.throws(() => cause("task_capacity_held", { isHeld: true, fallback: rest }), TypeError, "isHeld is a function");
assert.throws(() => cause("task_capacity_held", { isHeld: () => true }), TypeError, "a fallback is required");
assert.throws(() => cause("task_capacity_held", { isHeld: () => true, fallback: { code: "task_create_refused", params: {} } }),
  TypeError, "a fallback is frozen");
assert.throws(() => cause("task_capacity_held", { isHeld: () => true, fallback: "text" }), TypeError);
assert.throws(() => cause("task_capacity_held", { isHeld: () => true, fallback: rest, extra: () => 1 }), TypeError);
const held = cause("task_capacity_held", { isHeld: () => true, fallback: rest });
assert.ok(Object.isFrozen(held) && Object.isFrozen(held.params) && Object.isFrozen(held.params.fallback));
// The holder walk mirrors it.
const { assertCauseHolders } = await import(new URL("./cause_holders.mjs", import.meta.url).href);
const walk = (message) => assertCauseHolders([{ message }], causeCodes());
walk(held);
walk(null);
function rejectHolder(code, params) {
  assert.throws(() => walk(Object.freeze({ code, params: Object.freeze(params) })), /table cause/);
}
rejectHolder("task_capacity_held", { isHeld: () => true, fallback: "text" });
rejectHolder("task_capacity_held", { isHeld: () => true, fallback: { code: "task_create_refused", params: {} } });
rejectHolder("task_capacity_held", { isHeld: true, fallback: rest });
rejectHolder("task_create_refused", { isHeld: () => true });
// No cause has no wording.
assert.equal(wording(null), null);
process.stdout.write(JSON.stringify(ERROR_MESSAGES));
