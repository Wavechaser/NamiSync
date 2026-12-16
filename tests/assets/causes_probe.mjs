// Golden wording: every cause code and each context variant a cause defines,
// worded to the exact text its literal had before the move to causes.js.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";

const causesPath = process.argv[2];
const { cause, causeCodes, wording } = await import(pathToFileURL(causesPath).href);

// [code, params, context, expected text]
const GOLDEN = [
  ["outcome_unconfirmed", {}, null, "Original outcome cannot be confirmed. Close and reopen NamiSync to review current state."],
  ["outcome_invalid_result", {}, null, "Original desktop result failed validation (invalid_result). Close and reopen NamiSync to review current state."],
  ["outcome_checking", {}, null, "Checking the original outcome…"],
  ["outcome_unavailable", {}, null, "Outcome unavailable. Select Check outcome to observe the original request, or close and reopen NamiSync to review current state."],
  ["outcome_delayed", {}, null, "Response delayed. Waiting for the original outcome; Check outcome is available."],
  ["outcome_pending", {}, null, "Original result is still pending. Select Check outcome to observe the original request."],
  ["host_ready", {}, null, "Ready"],
  ["task_create_refused", {}, null, "A task could not be created. Close an unused task or wait, then try again."],
  ["task_capacity_held", { isHeld: () => true, fallback: cause("task_create_refused") }, null, "All 128 task slots are in use. Close a finished task, then try again."],
  ["task_capacity_held", { isHeld: () => false, fallback: cause("task_create_refused") }, null, "A task could not be created. Close an unused task or wait, then try again."],
  ["task_updates_stopped", {}, null, "Task updates stopped. Select Retry updates on this task to restore execution controls."],
  ["task_updates_stopped_close", {}, null, "Task updates stopped. Close can be retried."],
  ["task_recovery_paused", {}, null, "Task recovery paused. Select Retry updates on this task."],
  ["task_updates_reconnecting", {}, null, "Reconnecting task updates…"],
  ["task_updates_unavailable", {}, null, "Task updates are still unavailable. Select Retry updates to try again."],
  ["plan_unavailable", {}, null, "Plan unavailable. Select Reload view to retry."],
  ["setup_unreadable", {}, null, "Task setup could not be read. Select the task to retry."],
  ["close_refused", {}, null, "Close was refused. Retry close."],
  ["close_pending", {}, null, "Close is still pending. Select Retry close to check whether cleanup finished."],
  ["close_wait", {}, null, "Wait for this Close request to finish."],
  ["close_execution_in_flight", {}, null, "Resolve the in-flight execution request before closing."],
  ["close_check_inventory", {}, null, "Check the original inventory outcome before closing this task."],
  ["close_wait_inventory", {}, null, "Wait for the current inventory action before closing this task."],
  ["close_check_cancel", {}, null, "Check the original Cancel outcome before closing this task."],
  ["close_wait_cancel", {}, null, "Wait for the current Cancel request before closing this task."],
  ["close_check_review", {}, null, "Check the original review outcome before closing this task."],
  ["close_wait_review", {}, null, "Wait for the current review action before closing this task."],
  ["close_batch_active", {}, null, "Wait for this task's active batch submission before closing."],
  ["close_batch_pair", {}, null, "Resolve this task's submitting or unknown batch pair before closing."],
  ["batch_return_to_sync", {}, null, "Return to Sync to resolve its in-flight batch request before starting Inventory."],
  ["view_pending", {}, null, "Updating view…"],
  ["view_delayed", {}, null, "View response delayed. Select Reload view to read its current state."],
  ["view_update_pending", {}, null, "View update is still pending. Select Reload view to read the current review."],
  ["inventory_view_changed", {}, null, "View changed. Current inventory view shown."],
  ["plan_view_changed", {}, null, "View changed. Current view restored."],
  ["review_unavailable", {}, null, "Current review unavailable. Select Reload view to try again."],
  ["more_rows_unavailable", {}, null, "More rows unavailable. Scroll to retry."],
  ["inventory_changed", {}, null, "Inventory changed. Select Reload view to continue."],
  ["plan_changed", {}, null, "Plan view changed. Select Reload view to continue."],
  ["inventory_refused_scan", {}, null, "Inventory unavailable for the refused scan. Check the location, reconnect its drive if needed, then select Refresh inventory."],
  ["inventory_unavailable", {}, null, "Inventory unavailable. Select Reload view to retry."],
  ["inventory_rows_unavailable", {}, null, "Inventory rows unavailable. Select Reload view to retry."],
  ["inventory_detail_changed", {}, null, "Inventory changed. Select Reload view to read current details."],
  ["details_unavailable", {}, null, "Details unavailable. Select the item again to retry."],
  ["plan_detail_changed", {}, null, "Plan changed. Select Reload view to read current details."],
  ["plan_detail_retry", {}, null, "Highlight the item again to retry planned details."],
  ["operation_detail_retry", {}, null, "Highlight the item again to retry operation detail."],
  ["execution_refresh_delayed", {}, null, "Execution status refresh delayed."],
  ["execution_refresh_retry", {}, null, "Execution status refresh delayed. Select the task to retry."],
  ["highlight_pending", {}, null, "Highlight is still pending. Select Reload view to read the current highlight."],
  ["highlight_unavailable", {}, null, "Highlight response unavailable. Select Reload view to read the current highlight."],
  ["highlight_changed_retry", {}, null, "Highlight changed while navigation finished. Review the current highlight, then try again."],
  ["opening_move", {}, null, "Opening move destination…"],
  ["destination_delayed", {}, null, "Destination response delayed. Select Reload view to read the current review."],
  ["destination_review_changed", {}, null, "Review changed before the destination could be shown. Select Reload view to read the current review."],
  ["destination_view_changed", {}, null, "View changed. Click the move destination again."],
  ["destination_unavailable", {}, null, "Destination response unavailable. Select Reload view to read the current review."],
  ["updating_selection", {}, null, "Updating selection…"],
  ["updating_selected_files", {}, null, "Updating selected files…"],
  ["selection_changed_elsewhere", {}, null, "Selection changed elsewhere. Current selection shown."],
  ["highlight_changed_select", {}, null, "Highlight changed. Review the current highlight, then select again."],
  ["highlight_changed_navigation_select", {}, null, "Highlight changed while navigation finished. Review the current highlight, then select again."],
  ["selection_changed_reload", {}, null, "Selection changed. Select Reload view to continue."],
  ["selection_unavailable_shown", {}, null, "Selection response unavailable. Current authoritative selection shown."],
  ["selection_unavailable_reload", {}, null, "Selection response unavailable. Select Reload view to continue."],
  ["selection_committed", {}, null, "Selection is already committed to execution."],
  ["selection_refused", {}, null, "Selection response was refused. Reloading review…"],
  ["plan_failed_review", {}, null, "Plan failed review. Inspect notices and create a fresh plan."],
  ["confirm_destructive", {}, null, "Confirm destructive changes in the dialog."],
  ["execution_starting", {}, null, "Starting execution…"],
  ["execution_confirmed_starting", {}, null, "Starting confirmed execution…"],
  ["confirmation_unavailable", {}, null, "Confirmation unavailable. Selection remains editable."],
  ["confirmation_mismatch", {}, null, "Confirmation no longer matches. Review selection again."],
  ["selection_changed_execute", {}, null, "Selection changed. Review it before executing."],
  ["execution_admission_running", {}, null, "Execution admission is already in progress."],
  ["execution_not_started", {}, null, "Execution did not start. Selection remains editable."],
  ["plan_refused", {}, null, "Plan refused. Create a fresh plan."],
  ["integrity_confirm_rebaseline", {}, null, "Confirm Rebaseline in the dialog."],
  ["rebaseline_unavailable", {}, null, "Rebaseline confirmation unavailable. Selection was not changed."],
  ["selection_changed_reloading", {}, null, "Selection changed before confirmation. Reloading the current selection…"],
  ["integrity_waiting", {}, null, "Waiting for the original integrity outcome…"],
  ["verification_not_started", {}, null, "Verification did not start. This action needs successful copied files and an available target."],
  ["integrity_not_started", {}, null, "Integrity work did not start. Try again when you are ready."],
  ["inventory_scan_starting", {}, null, "Starting inventory scan…"],
  ["visibility_updating", {}, null, "Updating missing-item visibility…"],
  ["inventory_waiting", {}, null, "Waiting for the original inventory outcome…"],
  ["inventory_refresh_refused", {}, null, "Inventory refresh was refused. Review this task and try again."],
  ["visibility_refused", {}, null, "Visibility change was refused. Review this task and try again."],
  ["plan_again_wait", {}, null, "Wait for the current action, then try Plan again."],
  ["creating_plan", {}, null, "Creating plan…"],
  ["task_start_refused", {}, null, "That task could not be started. Review the setup and try again."],
  ["folder_choice_unavailable", {}, null, "That folder selection is no longer available. Choose it again."],
  ["folder_pending", {}, null, "Folder choice is still pending. Wait, or edit this folder to choose again."],
  ["folder_unconfirmed_review", {}, null, "Folder choice could not be confirmed. Review or choose this folder again."],
  ["folder_unconfirmed", {}, null, "Folder choice could not be confirmed. Choose it again."],
  ["mount_pending", {}, null, "Mount choice is still pending. Wait, or choose another mount."],
  ["mount_unconfirmed", {}, null, "Folder choice could not be confirmed. Choose a mount again."],
  ["batch_ready", {}, null, "Ready to create."],
  ["batch_checking", {}, null, "Checking folders…"],
  ["batch_stopped", {}, null, "Not submitted because the batch changed."],
  ["batch_creating_task", {}, null, "Creating task…"],
  ["batch_blank_retained", {}, null, "The blank task was retained; its plan was not submitted because the batch changed."],
  ["batch_created", {}, null, "Plan task created."],
  ["batch_pair_refused", {}, null, "That pair could not be created. Review its folders and settings, then try again."],
  ["batch_folder_delayed", {}, null, "Folder response delayed. Wait, or remove this pair and add it again after reviewing the folders."],
  ["plan_unavailable", {}, "rail-unread", "Plan unavailable. Select the task to retry."],
  ["inventory_unavailable", {}, "rail-unread", "Inventory unavailable. Select the task to retry."],
  ["plan_unavailable", {}, "reload-busy", "Plan view unavailable."],
  ["batch_elsewhere", {"origin": "Task 3"}, null, "Resolve the batch request in Task 3 before starting this task separately."],
  ["batch_elsewhere", {"origin": null}, null, "Resolve the batch request in its originating task before starting this task separately."],
  ["follow_none", {"subject": "operation"}, null, "No operation is active."],
  ["follow_excluded", {"subject": "item"}, null, "The current item is excluded from this view."],
  ["follow_unavailable", {"subject": "operation"}, null, "Current operation navigation is unavailable. Try again."],
  ["view_unavailable", {"reload": "Reload view"}, null, "View response unavailable. Select Reload view to retry."],
  ["execution_refused", {"origin": "preflight", "codes": ["incomplete_source_scan", "incomplete_target_scan", "root_unavailable", "root_changed", "roots_overlap", "volume_clone_ambiguous", "selection_not_closed", "operation_blocked", "blocked_correspondence", "dependency_unavailable", "observation_unavailable", "source_drift", "target_drift", "destination_appeared", "type_changed", "identity_changed", "size_changed", "mtime_changed", "metadata_changed", "insufficient_space", "trash_unavailable", "trash_escape", "trash_off_volume", "trash_not_writable", "trash_reparse", "path_escape", "path_unrepresentable"]}, null, "Execution preflight refused. The source scan is incomplete. Check source access. The target scan is incomplete. Check target access. A reviewed folder is unavailable. Reconnect its drive and check access. A reviewed folder changed. Check the source and target folders. The source and target overlap. Choose separate folders. A drive identity is ambiguous. Disconnect the duplicate drive. The selection is missing required operations. Review its dependencies. A selected operation is blocked. Inspect the plan notices. A source or target item is blocked. Inspect the plan notices. A required operation is unavailable. Inspect the plan notices. An item could not be checked. Check folder access and file locks. A source item changed after review. A target item changed after review. An item appeared at a planned destination after review. An item changed between a file and a folder after review. An item was replaced after review. An item's size changed after review. An item's modification time changed after review. An item's metadata changed after review. The target has insufficient free space. Free space on its drive. The recovery folder is unavailable. Check target access. The recovery folder resolves outside the target. Check its location. The recovery folder is on a different drive. Check its location. The recovery folder is not writable. Check its permissions. The recovery folder uses an unsupported link. Check its location. An item resolves outside its reviewed folder. Check links in the folders. An item path cannot be used on Windows. Check its name and path length. Resolve these issues, then restart task with Plan Again."],
  ["execution_refused", {"origin": "commitment", "codes": []}, null, "Execution commitment is invalid. Restart task with Plan Again."],
  ["execution_refused", {"origin": null, "codes": []}, null, "Execution did not start. Restart task with Plan Again."],
  ["control_not_accepted", {"action": "pause", "detail": null}, null, "The pause request was not accepted."],
  ["control_not_accepted", {"action": "cancel", "detail": ""}, null, "The cancel request was not accepted."],
  ["control_not_accepted", {"action": "pause", "detail": "Wire detail text."}, null, "Wire detail text."],
  ["control_refused", {"action": "resume"}, null, "Resume refused. Follow live status."],
  ["bulk_result", {"action": "resume", "counts": {"resumed": 2}}, null, "Resumed 2."],
  ["bulk_result", {"action": "resume", "counts": {"resumed": 0}}, null, "Nothing to resume."],
  ["bulk_result", {"action": "pause", "counts": {"paused": 0, "held": 0, "already_pausing": 0, "still_running": 0}}, null, "Nothing to pause."],
  ["bulk_result", {"action": "pause", "counts": {"paused": 2, "held": 1, "already_pausing": 1, "still_running": 1}}, null, "Paused 2, held 1; 1 already pausing; 1 cannot pause and keeps running."],
  ["bulk_result", {"action": "pause", "counts": {"paused": 0, "held": 3, "already_pausing": 0, "still_running": 2}}, null, "Held 3; 2 cannot pause and keep running."],
  ["bulk_unconfirmed", {"name": "Pause all"}, null, "Pause all could not be confirmed. Check the task statuses, then use Pause all again if needed."],
  ["bulk_not_run", {"name": "Resume all"}, null, "Resume all did not run. Try again in a moment."],
  ["integrity_starting", {"mode": "verify"}, null, "Starting verification…"],
  ["integrity_starting", {"mode": "baseline"}, null, "Starting baseline…"],
  ["integrity_starting", {"mode": "rebaseline"}, null, "Starting rebaseline…"],
  ["inventory_result", {"label": "Acknowledge missing", "applied": 1, "noop": 2, "stale": 3, "conflict": 4, "unresolved": 5, "total": 15, "unconfirmed": false}, null, "Acknowledge missing: 1 applied, 2 already set, 3 stale, 4 conflicted, 5 unresolved of 15 missing items."],
  ["inventory_result", {"label": "Restore visibility", "applied": 0, "noop": 0, "stale": 0, "conflict": 0, "unresolved": 0, "total": 1, "unconfirmed": true}, null, "Restore visibility: 0 applied, 0 already set, 0 stale, 0 conflicted, 0 unresolved of 1 missing items. Current visibility is not confirmed yet."],
  ["invalid_request", {}, null, "The desktop request is invalid."],
  ["unsupported_version", {}, null, "Restart NamiSync to load a compatible desktop page."],
  ["unknown_command", {}, null, "This desktop action is not available."],
  ["invalid_payload", {}, null, "The desktop action contains invalid data."],
  ["request_too_large", {}, null, "The desktop request is too large."],
  ["response_too_large", {}, null, "The desktop response is too large."],
  ["slot_unavailable", {}, null, "That folder selection is no longer available. Choose both folders again."],
  ["source_choice_unavailable", {}, null, "That source folder selection is no longer available. Choose it again."],
  ["target_choice_unavailable", {}, null, "That target folder selection is no longer available. Choose it again."],
  ["picker_unavailable", {}, null, "The folder picker could not open. Try again."],
  ["command_conflict", {}, null, "This action no longer matches its first attempt. Start the action again."],
  ["planning_refused", {}, null, "NamiSync could not start a plan for those folders. Review both folders and try again."],
  ["task_unavailable", {}, null, "That desktop task is no longer available."],
  ["task_capacity", {}, null, "All 128 task slots are in use. Close a finished task, then try again."],
  ["admission_busy", {}, null, "NamiSync is busy starting or cleaning up a session. Try again in a moment."],
  ["maintenance_pending", {}, null, "Renderer maintenance is still pending. Retry or restart NamiSync."],
  ["database_maintenance", {}, null, "Database maintenance is in progress. Wait for it to end, then start this again."],
  ["inventory_capacity", {}, null, "Inventory command capacity is full. Close a task where you used Refresh, Verify, Baseline, Acknowledge or Restore."],
  ["drain_busy", {}, null, "That desktop task already has an event request in progress."],
  ["observation_conflict", {}, null, "That desktop task is already observing different work."],
  ["bridge_busy", {}, null, "NamiSync is busy. Try this action again."],
  ["bridge_unavailable", {}, null, "NamiSync is closing or this desktop page is no longer trusted."],
  ["internal_error", {}, null, "NamiSync could not complete the desktop action."],
];

for (const [code, params, context, expected] of GOLDEN) {
  assert.equal(wording(cause(code, params), context), expected, `${code} ${context ?? ""}`);
}

const codes = causeCodes();
assert.equal(new Set(codes).size, codes.length, "cause codes are unique");
assert.deepEqual([...new Set(GOLDEN.map(([code]) => code))].sort(), [...codes].sort(), "every table code has golden wording");

// Every context variant the table defines has a golden row.
const source = await readFile(causesPath, "utf8");
const defined = [...source.matchAll(/(\w+): \{[^{}]*contexts: \{([^}]*)\}/g)]
  .flatMap(([, code, block]) => [...block.matchAll(/"([a-z-]+)":/g)].map(([, context]) => `${code} ${context}`));
const golden = GOLDEN.filter(([, , context]) => context !== null).map(([code, , context]) => `${code} ${context}`);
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
assert.throws(() => walk(Object.freeze({ code: "task_capacity_held",
  params: Object.freeze({ isHeld: () => true, fallback: "text" }) })), /table cause/);
assert.throws(() => walk(Object.freeze({ code: "task_capacity_held",
  params: Object.freeze({ isHeld: () => true, fallback: { code: "task_create_refused", params: {} } }) })), /table cause/);
assert.throws(() => walk(Object.freeze({ code: "task_capacity_held",
  params: Object.freeze({ isHeld: true, fallback: rest }) })), /table cause/);
assert.throws(() => walk(Object.freeze({ code: "task_create_refused",
  params: Object.freeze({ isHeld: () => true }) })), /table cause/);
// No cause has no wording.
assert.equal(wording(null), null);
process.stdout.write(`ok ${GOLDEN.length}\n`);
