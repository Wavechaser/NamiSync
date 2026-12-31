// The closed cause table: every message the page states is a cause, a frozen
// { code, params } whose code names a wire error code, a result disposition or
// a local event, and one wording(cause, context) turns a cause into its text.
// Wire free text enters only through params and is never compared. A cause is
// data, with one exception: a code whose entry has `lapses` carries one live
// parameter, isHeld(), read when the text is worded (see cause()). A leaf
// module: the bridge imports its error vocabulary and its recovery causes from
// here.

// The bridge's wire task bound (mirrors Python TASK_EFFECT_CAPACITY); kept here because the error vocabulary interpolates it.
export const TASK_CAPACITY = 128;

// What a page says of a database whose records it cannot read. Starting again
// would not show it: that check reads no records.
export const DAMAGED_RECORDS =
  "Its records look damaged. Keep its files: on the Database page, select Check databases, then restore a backup made before the damage.";

// What a page says of a database NamiSync does not admit (another version, role
// or format, or a backup copied into place), which starting refuses as well.
export const CHECKED_AT_START =
  "Close NamiSync and start it again the same way: it checks its databases as it starts and, if it cannot use one, says what to do.";

// The bridge's wire error vocabulary; the bridge checks that every error
// envelope carries its code's text.
export const ERROR_MESSAGES = Object.freeze({
  invalid_request: "The desktop request is invalid.",
  unsupported_version: "Restart NamiSync to load a compatible desktop page.",
  unknown_command: "This desktop action is not available.",
  invalid_payload: "The desktop action contains invalid data.",
  request_too_large: "The desktop request is too large.",
  response_too_large: "The desktop response is too large.",
  slot_unavailable:
    "That folder selection is no longer available. Choose both folders again.",
  source_choice_unavailable:
    "That source folder selection is no longer available. Choose it again.",
  target_choice_unavailable:
    "That target folder selection is no longer available. Choose it again.",
  source_choice_changed: "The source folder changed. Check it again or choose another folder.",
  target_choice_changed: "The target folder changed. Check it again or choose another folder.",
  inventory_choice_changed: "The root folder changed. Check it again or choose another folder.",
  picker_unavailable: "The folder picker could not open. Try again.",
  command_conflict:
    "This action no longer matches its first attempt. Start the action again.",
  planning_refused:
    "NamiSync could not start a plan for those folders. Review both folders and try again.",
  database_overlap: "A selected folder contains a NamiSync database. Choose a folder that excludes it.",
  comparison_database_overlap: "A folder contains a NamiSync database. Choose another folder or turn off Record in Inventory.",
  comparison_unavailable: "A comparison folder was unavailable or had changed. Check both folders and try again.",
  task_unavailable: "That desktop task is no longer available.",
  task_capacity: `All ${TASK_CAPACITY} task slots are in use, including the one kept for replacing a task. Close a finished task, then try again.`,
  task_slot_reserved: `The last of ${TASK_CAPACITY} task slots is kept for replacing a task. Close a finished task, then try again.`,
  admission_busy: "NamiSync is busy starting or cleaning up a session. Try again in a moment.",
  save_refused: "The task change could not be saved. Try again.",
  save_uncertain: "The task change could not be confirmed. Close and reopen NamiSync to review its current state.",
  maintenance_pending: "NamiSync is finishing maintenance. Try again in a moment.",
  database_maintenance:
    "Database maintenance is in progress. Wait for it to end, then start this again.",
  ledger_restoring: "The ledger is being restored now. Wait for it to end, then start this again.",
  ledger_restored:
    "The ledger was replaced after this folder was chosen. Choose the folder again.",
  inventory_capacity: "Inventory command capacity is full. Close a task where you used Refresh, Verify, Baseline, Acknowledge or Restore.",
  observation_conflict:
    "That desktop task is already observing different work.",
  bridge_busy: "NamiSync is busy. Try this action again.",
  bridge_unavailable:
    "NamiSync is closing or this desktop page is no longer trusted.",
  internal_error: "NamiSync could not complete the desktop action.",
});

// A wire error's surface variants. A review page has no folder fields, so a
// replaced ledger names the Edit setup its page offers, the one on the task's
// Sync page, or none. An ordinary start needs a slot beside the reserved one, so
// a full rail has to lose two tasks for it, and one for a replacement.
const ERROR_CONTEXTS = Object.freeze({
  ledger_restored: {
    review: "The ledger was replaced after this folder was chosen.",
    "edit-setup": "The ledger was replaced after this folder was chosen. Select Edit setup and choose the folder again.",
    "edit-setup-sync":
      "The ledger was replaced after this folder was chosen. Select Sync, then Edit setup, and choose the folder again.",
  },
  task_capacity: {
    start: `All ${TASK_CAPACITY} task slots are in use, including the one kept for replacing a task. Close two finished tasks, then try again.`,
  },
});

// Execution preflight refusal codes, worded inside one execution_refused cause.
const PREFLIGHT_REFUSALS = Object.freeze({
  incomplete_source_scan: "The source scan is incomplete. Check source access.",
  incomplete_target_scan: "The target scan is incomplete. Check target access.",
  root_unavailable: "A reviewed folder is unavailable. Reconnect its drive and check access.",
  root_changed: "A reviewed folder changed. Check the source and target folders.",
  roots_overlap: "The source and target overlap. Choose separate folders.",
  volume_clone_ambiguous: "A drive identity is ambiguous. Disconnect the duplicate drive.",
  selection_not_closed: "The selection is missing required operations. Review its dependencies.",
  operation_blocked: "A selected operation is blocked. Inspect the plan notices.",
  blocked_correspondence: "A source or target item is blocked. Inspect the plan notices.",
  dependency_unavailable: "A required operation is unavailable. Inspect the plan notices.",
  observation_unavailable: "An item could not be checked. Check folder access and file locks.",
  source_drift: "A source item changed after review.",
  target_drift: "A target item changed after review.",
  destination_appeared: "An item appeared at a planned destination after review.",
  type_changed: "An item changed between a file and a folder after review.",
  identity_changed: "An item was replaced after review.",
  size_changed: "An item's size changed after review.",
  mtime_changed: "An item's modification time changed after review.",
  metadata_changed: "An item's metadata changed after review.",
  insufficient_space: "The target has insufficient free space. Free space on its drive.",
  trash_unavailable: "The recovery folder is unavailable. Check target access.",
  trash_escape: "The recovery folder resolves outside the target. Check its location.",
  trash_off_volume: "The recovery folder is on a different drive. Check its location.",
  trash_not_writable: "The recovery folder is not writable. Check its permissions.",
  trash_reparse: "The recovery folder uses an unsupported link. Check its location.",
  path_escape: "An item resolves outside its reviewed folder. Check links in the folders.",
  path_unrepresentable: "An item path cannot be used on Windows. Check its name and path length.",
});

function capitalized(text) {
  return `${text[0].toUpperCase()}${text.slice(1)}`;
}

const counted = (count, noun) => `${count} ${noun}${count === 1 ? "" : "s"}`;

const checksEnded = (checks) => checks > 0 ? `Stopped ${counted(checks, "folder check")}.` : "";

// batch: whether the page's pair batch stopped or went on at the same click.
// checks: the folder checks Stop all ended itself, whose starts were never sent.
// usable: whether a task that a bulk close kept can be closed by its own Close now.
function bulkResult({ action, counts, batch, checks, usable }) {
  if (action === "close") {
    const { closed, kept, failed } = counts;
    return [closed === 0 ? "No task was closed." : `Closed ${counted(closed, "task")}.`,
      kept === 0 ? "" : `${kept} ${kept === 1 ? "was" : "were"} kept open.`,
      failed === 0 ? "" : `${failed} could not be closed.`,
      kept === 0 ? "" : "A task is kept when closing it could lose something you may need, or when it is busy or has changed.",
      kept > 0 && usable ? "You can still close it on its own." : ""].filter(Boolean).join(" ");
  }
  if (action === "cancel") {
    const ended = checksEnded(checks);
    if (counts.canceling === 0) return ended === "" ? "Nothing was left to stop." : `${ended} Nothing else was left to stop.`;
    return `Cancel requested for ${counted(counts.canceling, "task")}.${ended === "" ? "" : ` ${ended}`}`;
  }
  if (action === "resume") {
    const parts = [
      counts.resumed > 0 ? `resumed ${counts.resumed}` : "",
      counts.opening > 0
        ? `${counts.opening} ${counts.opening === 1 ? "is still opening and was" : "are still opening and were"} not resumed` : "",
      batch ? "batch resumed" : "",
    ].filter(Boolean);
    return parts.length === 0 ? "Nothing to resume." : `${capitalized(parts.join("; "))}.`;
  }
  const parts = [
    [counts.paused > 0 ? `paused ${counts.paused}` : null,
      counts.held > 0 ? `held ${counts.held}` : null].filter(Boolean).join(", "),
    counts.already_pausing > 0 ? `${counts.already_pausing} already pausing` : "",
    counts.still_running > 0
      ? `${counts.still_running} cannot pause and keep${counts.still_running === 1 ? "s" : ""} running` : "",
    batch ? "batch paused" : "",
  ].filter(Boolean);
  if (parts.length === 0) return "Nothing to pause.";
  return `${capitalized(parts.join("; "))}.`;
}

const batchControlled = (action) => `Batch ${action === "pause" ? "paused" : "resumed"}.`;
// What the click did by itself, whatever became of its request, or "".
const doneAtClick = ({ action, batch, checks }) => batch ? batchControlled(action) : checksEnded(checks);
// usable: whether the button named can be used now.
const checkStatuses = (name, usable) => `Check the task statuses${usable ? `, then use ${name} again if needed` : ""}.`;

// What the Stop all dialog says to do while Pause all has not answered. wait: an
// answer can still come by itself; check: the rail offers the button named.
function stopAllDelayed({ wait, check }) {
  const checking = "select Check Pause all outcome.";
  return "Pause all has not answered yet. Nothing was stopped. "
    + (wait ? check ? `Wait, or close this and ${checking}` : "Wait for its answer." : `Close this, then ${checking}`);
}

// restart: how the page this is worded on starts the task again.
function executionRefused({ origin, codes }, restart = "restart task with Plan Again") {
  if (origin === "preflight") {
    return `Execution preflight refused. ${codes.map((code) => PREFLIGHT_REFUSALS[code]).join(" ")} Resolve these issues, then ${restart}.`;
  }
  const direction = `${capitalized(restart)}.`;
  if (origin === "commitment") return `Execution commitment is invalid. ${direction}`;
  if (origin === "ledger-replaced") {
    return `The ledger was replaced (restored or reset) after this plan was made, so the plan did not run. ${direction}`;
  }
  return `Execution did not start. ${direction}`;
}

// Each entry's text is a string or a function of the cause's params; contexts
// name a surface's variant wording of the same cause. A family groups codes
// that one holder replaces together.
const CAUSES = Object.freeze({
  // The bridge's recovery of an observed request whose reply was lost.
  outcome_unconfirmed: { text: "Original outcome cannot be confirmed. Close and reopen NamiSync to review current state." },
  outcome_invalid_result: {
    text: "Original desktop result failed validation (invalid_result). Close and reopen NamiSync to review current state." },
  outcome_checking: { text: "Checking the original outcome…" },
  outcome_unavailable: {
    text: "Outcome unavailable. Select Check outcome to observe the original request, or close and reopen NamiSync to review current state." },
  outcome_delayed: { text: "Response delayed. Waiting for the original outcome; Check outcome is available." },
  outcome_pending: { text: "Original result is still pending. Select Check outcome to observe the original request." },

  // Task updates: the drain's stop and recovery states, replaced as one family.
  task_updates_stopped: { family: "task-recovery",
    text: "Task updates stopped. Select Retry updates on this task to restore execution controls." },
  task_updates_stopped_close: { family: "task-recovery", text: "Task updates stopped. Close can be retried." },
  task_recovery_paused: { family: "task-recovery", text: "Task recovery paused. Select Retry updates on this task." },
  task_updates_reconnecting: { family: "task-recovery", text: "Reconnecting task updates…" },
  task_updates_unavailable: { family: "task-recovery",
    text: "Task updates are still unavailable. Select Retry updates to try again." },

  // A failed first read of a task's Plan review (a read review offers Reload
  // view instead). The rail words it for a task that is not selected; the Plan
  // status line words it while Reload view is busy.
  plan_unavailable: { text: "Plan unavailable. Select Reload view to retry.", contexts: {
    "rail-unread": "Plan unavailable. Select the task to retry.",
    "rail-sync": "Plan unavailable. Open this task’s Sync page to retry.",
    "reload-busy": "Plan view unavailable.",
  } },
  setup_unreadable: { text: "Task setup could not be read. Select the task to retry." },
  close_refused: { text: "Close was refused. Retry close." },
  close_pending: { text: "Close is still pending. Select Retry close to check whether cleanup finished." },

  // Why a task cannot close or start now.
  close_wait: { text: "Wait for this Close request to finish." },
  close_open_pause: { text: "Select Open anyway before closing this paused task. Stop all skips it." },
  close_execution_in_flight: { text: "Resolve the in-flight execution request before closing." },
  close_check_inventory: { text: "Check the original inventory outcome before closing this task." },
  close_wait_inventory: { text: "Wait for the current inventory action before closing this task." },
  close_check_cancel: { text: "Check the original Cancel outcome before closing this task." },
  close_wait_cancel: { text: "Wait for the current Cancel request before closing this task." },
  close_check_review: { text: "Check the original review outcome before closing this task." },
  close_wait_review: { text: "Wait for the current review action before closing this task." },
  close_batch_active: { text: "Wait for this task's active batch submission before closing." },
  close_batch_pair: { text: "Resolve this task's submitting or unknown batch pair before closing." },
  batch_elsewhere: { text: ({ origin }) =>
    `Resolve the batch request in ${origin ?? "its originating task"} before starting this task separately.` },
  batch_return_to_sync: { text: "Return to Sync to resolve its in-flight batch request before starting Inventory." },

  // Following the current item through a review.
  follow_none: { text: ({ subject }) => `No ${subject} is active.` },
  follow_excluded: { text: ({ subject }) => `The current ${subject} is excluded from this view.` },
  follow_unavailable: { text: ({ subject }) => `Current ${subject} navigation is unavailable. Try again.` },

  // Review views, windows, details and highlights.
  view_pending: { text: "Updating view…" },
  view_unavailable: { text: ({ reload }) => `View response unavailable. Select ${reload} to retry.` },
  view_delayed: { text: "View response delayed. Select Reload view to read its current state." },
  view_update_pending: { text: "View update is still pending. Select Reload view to read the current review." },
  inventory_view_changed: { text: "View changed. Current inventory view shown." },
  plan_view_changed: { text: "View changed. Current view restored." },
  review_unavailable: { text: "Current review unavailable. Select Reload view to try again." },
  more_rows_unavailable: { text: "More rows unavailable. Scroll to retry." },
  // rail: on a card, which offers no control of the task's page; rail-unread
  // where selecting the task reads its Inventory again (U10).
  inventory_changed: { text: "Inventory changed. Select Reload view to continue.", contexts: {
    rail: "Inventory changed.",
    "rail-unread": "Inventory changed. Select the task to continue.",
  } },
  plan_changed: { text: "Plan view changed. Select Reload view to continue." },
  inventory_refused_scan: { text: "Inventory unavailable for the refused scan. Check the location, reconnect its drive if needed, then select Refresh inventory.", contexts: {
    rail: "Inventory unavailable for the refused scan. Check the location and reconnect its drive if needed.",
  } },
  // A failed first read of a task's Inventory review.
  inventory_unavailable: { text: "Inventory unavailable. Select Reload view to retry.", contexts: {
    rail: "Inventory unavailable.",
    "rail-unread": "Inventory unavailable. Select the task to retry.",
  } },
  inventory_rows_unavailable: { text: "Inventory rows unavailable. Select Reload view to retry." },
  inventory_detail_changed: { text: "Inventory changed. Select Reload view to read current details." },
  details_unavailable: { text: "Details unavailable. Select the item again to retry." },
  plan_detail_changed: { text: "Plan changed. Select Reload view to read current details." },
  plan_detail_retry: { text: "Highlight the item again to retry planned details." },
  operation_detail_retry: { text: "Highlight the item again to retry operation detail." },
  execution_refresh_delayed: { text: "Execution status refresh delayed." },
  execution_refresh_retry: { text: "Execution status refresh delayed. Select the task to retry." },
  highlight_pending: { text: "Highlight is still pending. Select Reload view to read the current highlight." },
  highlight_unavailable: { text: "Highlight response unavailable. Select Reload view to read the current highlight." },
  highlight_changed_retry: { text: "Highlight changed while navigation finished. Review the current highlight, then try again." },
  opening_move: { text: "Opening move destination…" },
  destination_delayed: { text: "Destination response delayed. Select Reload view to read the current review." },
  destination_review_changed: { text: "Review changed before the destination could be shown. Select Reload view to read the current review." },
  destination_view_changed: { text: "View changed. Click the move destination again." },
  destination_unavailable: { text: "Destination response unavailable. Select Reload view to read the current review." },

  // Selection changes.
  updating_selection: { text: "Updating selection…" },
  updating_selected_files: { text: "Updating selected files…" },
  selection_changed_elsewhere: { text: "Selection changed elsewhere. Current selection shown." },
  highlight_changed_select: { text: "Highlight changed. Highlight the intended items again before changing selection." },
  selection_changed_reload: { text: "Selection changed. Select Reload view to continue." },
  selection_unavailable_shown: { text: "Selection response unavailable. Current authoritative selection shown." },
  selection_unavailable_reload: { text: "Selection response unavailable. Select Reload view to continue." },
  selection_committed: { text: "Selection was locked for execution. Your change was not applied." },
  selection_refused: { text: "Selection response was refused. Reloading review…" },

  // Execution of a reviewed plan.
  plan_failed_review: { text: "Plan failed review. Inspect notices and create a fresh plan." },
  execution_refused: { text: (params) => executionRefused(params), contexts: {
    retry: (params) => executionRefused(params, "select Retry"),
  } },
  confirm_destructive: { text: "Confirm destructive changes in the dialog." },
  execution_starting: { text: "Starting execution…" },
  execution_confirmed_starting: { text: "Starting confirmed execution…" },
  confirmation_unavailable: { text: "Confirmation unavailable. Selection remains editable." },
  confirmation_mismatch: { text: "Confirmation no longer matches. Review selection again." },
  selection_changed_execute: { text: "Selection changed. Review it before executing." },
  execution_admission_running: { text: "Execution admission is already in progress." },
  execution_not_started: { text: "Execution did not start. Selection remains editable." },
  plan_refused: { text: "Plan refused. Create a fresh plan." },

  // Control requests: the wire's detail when it gave one.
  control_not_accepted: { text: ({ action, detail }) => detail || `The ${action} request was not accepted.` },
  control_refused: { text: ({ action }) => `${capitalized(action)} refused. Follow live status.` },
  // Asking again is safe: a stop that did arrive is already being followed.
  stop_unconfirmed: { text: "Cancel could not be confirmed. Follow live status, or cancel again." },
  bulk_result: { text: bulkResult },
  // listed: whether the task list was read since a bulk close was lost.
  bulk_unconfirmed: { text: ({ name, usable, listed, ...click }) => {
    if (click.action === "close") {
      return `${name} could not be confirmed.${listed ? " The list shows the tasks that are still open." : ""}`;
    }
    const done = doneAtClick(click);
    return `${done === "" ? `${name} could not be confirmed` : `${done} ${name} could not be confirmed for other tasks`}.`
      + ` ${checkStatuses(name, usable)}`;
  } },
  bulk_not_run: { text: ({ name, usable, ...click }) => {
    const done = doneAtClick(click);
    return done === "" ? `${name} did not run.${["cancel", "close"].includes(click.action) && !usable ? "" : " Try again in a moment."}`
      : `${done} ${name} did not run for other tasks. ${checkStatuses(name, usable)}`;
  } },
  // The Stop all dialog: its state line, then its notes. usable: whether Stop all is offered once it closes.
  pausing_all: { text: "Pausing all tasks…" },
  stop_all_count: { text: ({ count }) => count === 0 ? "Nothing is left to stop." : `${counted(count, "task")} can be stopped.` },
  stop_all_delayed: { text: stopAllDelayed },
  stop_all_refused: { text: ({ usable }) =>
    `Pause all did not run. Nothing was stopped. ${usable ? "Close this, then select Stop all again in a moment." : "Close this."}` },
  stop_all_unconfirmed: { text: ({ usable }) => "Pause all could not be confirmed. Nothing was stopped. "
    + `Close this and check the task statuses${usable ? ", then select Stop all again" : ""}.` },
  stop_all_queued: { text: ({ resume }) => `Queued pairs stay queued.${resume ? " Resume all would create them." : ""}` },
  stop_all_starting: { text: "A task still starting is not counted. If it starts after the stop, use its own Cancel." },

  // The Close finished tasks dialog: its count, then its notes.
  close_count: { text: ({ count }) => `${counted(count, "task")} can be closed.` },
  close_nothing: { text: "Nothing to close." },
  close_none_chosen: { text: "No tasks are chosen to close." },
  close_note_open: { text: "Tasks that are active, ready for review or need attention stay open." },
  close_note_canceled: { text: ({ count }) => count === 1
    ? "1 run canceled while checking files stays open. It may have found a problem before it stopped."
    : `${count} runs canceled while checking files stay open. They may have found a problem before they stopped.` },
  close_note_unanswered: { text: ({ count }) => count === 1
    ? "1 task stays open because some files still need to be checked or acknowledged. You can still close it on its own."
    : `${count} tasks stay open because some files still need to be checked or acknowledged. You can still close them on their own.` },
  close_note_queued: { text: ({ count }) => `${counted(count, "task")} with queued pairs ${count === 1 ? "stays" : "stay"} open.` },
  close_note_busy: { text: ({ count }) => count === 1 ? "1 task that is busy, new or changed since this opened stays open."
    : `${count} tasks that are busy, new or changed since this opened stay open.` },
  close_note_setup: { text: "Closing a task that has not started discards the folders and settings entered in it." },
  close_note_hidden: { text: "This includes tasks hidden by the filter." },

  // Integrity and inventory actions.
  integrity_confirm_rebaseline: { text: "Confirm Rebaseline in the dialog." },
  integrity_starting: { text: ({ mode }) => `Starting ${mode === "verify" ? "verification" : mode}…` },
  rebaseline_unavailable: { text: "Rebaseline confirmation unavailable. Selection was not changed." },
  selection_changed_reloading: { text: "Selection changed before confirmation. Reloading the current selection…" },
  integrity_waiting: { text: "Waiting for the original integrity outcome…" },
  verification_not_started: {
    text: "Verification did not start. This action needs successful copied files and an available target." },
  integrity_not_started: { text: "Integrity work did not start. Try again when you are ready." },
  inventory_scan_starting: { text: "Starting inventory scan…" },
  visibility_updating: { text: "Updating missing-item visibility…" },
  inventory_waiting: { text: "Waiting for the original inventory outcome…" },
  inventory_result: { text: ({ label, applied, noop, stale, conflict, unresolved, total, disposition, unconfirmed }) => {
    if (disposition === "ledger-replaced") return `${label}: The ledger was replaced. Nothing changed. Choose the folder again.`;
    if (disposition === "failed") return `${label} failed. Nothing changed.`;
    if (disposition === "commit-unknown") return `${label}: Could not confirm the change. Check the missing items before trying again.`;
    return `${label}: ${applied} applied, ${noop} already set, `
      + `${stale} stale, ${conflict} conflicted, `
      + `${unresolved} unresolved of ${total} missing items.`
      + (unconfirmed ? " Current visibility is not confirmed yet." : "");
  } },
  inventory_refresh_refused: { text: "Inventory refresh was refused. Review this task and try again." },
  visibility_refused: { text: "Visibility change was refused. Review this task and try again." },

  // The host status line once the page is idle; the line is hidden then.
  host_ready: { text: "Ready" },

  // Starting tasks from Setup, Plan again and the pair batch.
  task_create_refused: { text: "A task could not be created. Close an unused task or wait, then try again." },
  // A place that reported a refusal for want of a task slot: isHeld reads the
  // page's full-rail fact when the text is worded: the named cause while it
  // holds, the place's lasting fallback cause once it lapses. context: the named
  // cause's variant for the refused action.
  task_capacity_held: { lapses: "task_capacity" },
  task_slot_reserved_held: { lapses: "task_slot_reserved" },
  // History's Open in Setup (M2-B6 O3): another New task's creation is still
  // running, and a new task's Setup says where its folders came from.
  task_create_wait: { text: "Another task is being created. Wait for it, then select Open in Setup again." },
  setup_from_history: { text: ({ when }) =>
    `Folders from the Sync run ${when}. Settings are the current defaults, not that run's.` },
  plan_again_wait: { text: "Wait for the current action, then try Plan again." },
  creating_plan: { text: "Creating plan…" },
  compare_refused: { text: "Couldn't start the comparison. Check both folders and try again." },
  compare_starting: { text: "Starting comparison…" },
  storage_refused: { text: "Choose an available local folder or drive. Network locations aren’t supported." },
  storage_starting: { text: "Starting storage scan…" },
  storage_after_batch: { text: "A batch was running. Select Scan when it finishes." },
  compare_waiting: { text: "Waiting for the previous scan to finish…" },
  browse_cancel_pending: { text: "Waiting for Cancel. Go back to the scan to check its status." },
  setup_from_browse: { text: "Folders from Browse. Review the direction before creating a plan." },
  task_start_refused: { text: "That task could not be started. Review the setup and try again." },
  unsaved_plan: { text: "This task could not be saved and will be lost on exit. Execute is unavailable." },
  folder_check_canceled: { text: "Folder check canceled. Nothing was started." },
  setup_draft_opening: { text: "Checking this task's folders…" },
  setup_draft_pending: { text: "The folder check is still pending. Wait, or go back to the task." },
  setup_draft_unavailable: { text: "This task's Setup could not be opened. Go back, then select Edit setup again." },
  // Starting a finished task again in its place (Retry, or an Edit setup draft
  // sent). A refusal the task states names only what its page then offers.
  replace_confirm: { text: "Confirm replacing this task in the dialog." },
  replace_unconfirmed: { text: ({ action }) =>
    `Nothing was started, because it would discard this task's changed selection. Select ${action} to start again.` },
  replace_folders: { text: "A folder of this task couldn't be found or used. Select Edit setup to check its folders." },
  replace_ledger_restored: {
    text: "The ledger was replaced after this task's folders were chosen. Select Edit setup and choose them again." },
  replace_draft_refused: { text: "The edited setup could not be started. Select Edit setup to try again." },
  replace_refused: { text: "This task could not be started again." },
  // Why the host kept the task a listed one replaced, said by the new one.
  replace_kept_audit: {
    text: "History recording degraded: the previous attempt stays in the task list, because some or all of its run may be missing from History. This does not affect your files." },
  replace_kept_close: { text: "The previous task could not be closed. Select Close on it to try again." },
  // The same, said by that task: the host accepts only its Close.
  replace_unclosed: { text: ({ action }) => `This task was replaced but could not be closed. Select ${action} to try again.` },
  // A start whose new task the page has, while the list that says the rest is unread.
  list_unread_created: { text: "Task created. Could not confirm whether it is still open." },
  list_unread_replaced: { text: "Task started again. Could not confirm whether the previous one closed." },
  // The same after a bulk close whose reply was lost, or that could not close a task.
  list_unread_closed: { text: "The task list could not be read, so it may still show closed tasks." },
  // An inventory start's one folder choice expired or was evicted.
  folder_choice_unavailable: { text: "That folder selection is no longer available. Choose it again." },
  folder_pending: { text: "Folder choice is still pending. Wait, or edit this folder to choose again." },
  folder_unconfirmed_review: { text: "Folder choice could not be confirmed. Review or choose this folder again." },
  folder_unconfirmed: { text: "Folder choice could not be confirmed. Choose it again." },
  drop_folder: { text: "Drop one folder here, or use Browse to choose it." },
  drop_file: { text: "That item is not a folder. Drop one folder here." },
  mount_pending: { text: "Mount choice is still pending. Wait, or choose another mount." },
  mount_unconfirmed: { text: "Folder choice could not be confirmed. Choose a mount again." },
  // Pause all stopped the batch between pairs: resume is whether Resume all is usable now.
  batch_paused: { text: ({ resume }) => `Batch paused.${resume ? " Use Resume all to continue it." : ""}` },
  batch_paused_elsewhere: { text: ({ origin, resume }) => `The batch in ${origin ?? "another task"} is paused.`
    + (resume ? " Use Resume all to continue it before creating this one." : "") },
  batch_ready: { text: "Ready to create." },
  batch_checking: { text: "Checking folders…" },
  batch_child_changed: { text: "Could not confirm an unchanged blank task. Plan not submitted." },
  batch_preparing: { text: "Checking settings…" },
  batch_creating_task: { text: "Creating task…" },
  batch_blank_retained: { text: "The blank task was retained; its plan was not submitted because the batch changed." },
  batch_created: { text: "Plan task created." },
  batch_pair_refused: { text: "That pair could not be created. Review its folders and settings, then try again." },
});

function entryOf(code) {
  if (Object.prototype.hasOwnProperty.call(CAUSES, code)) return CAUSES[code];
  if (Object.prototype.hasOwnProperty.call(ERROR_MESSAGES, code)) return { text: ERROR_MESSAGES[code], contexts: ERROR_CONTEXTS[code] };
  throw new TypeError(`unknown cause code ${String(code)}`);
}

function frozen(value) {
  if (typeof value === "function") throw new TypeError("a cause param cannot be a function");
  if (value === null || typeof value !== "object") return value;
  return Object.freeze(Array.isArray(value) ? value.map(frozen)
    : Object.fromEntries(Object.entries(value).map(([key, item]) => [key, frozen(item)])));
}

function isTableCause(value) {
  return value !== null && typeof value === "object" && Object.isFrozen(value) && Object.isFrozen(value.params)
    && Object.keys(value).sort().join() === "code,params"
    && (Object.prototype.hasOwnProperty.call(CAUSES, value.code)
      || Object.prototype.hasOwnProperty.call(ERROR_MESSAGES, value.code));
}

// A frozen cause from the table; params are copied, so the cause keeps the
// values of its event. No param is a function, with one exception: a code whose
// entry has `lapses` (the full-rail notice at a place) also takes isHeld, the
// one live parameter, and a fallback cause. cause() deep-copies params, so the
// page's fact cannot survive as a value; wording() reads isHeld() when it words
// the cause, so the place shows the notice only while the fact holds.
export function cause(code, params = {}) {
  const entry = entryOf(code);
  if (entry.lapses === undefined) return Object.freeze({ code, params: frozen(params) });
  const { isHeld, fallback, ...rest } = params;
  if (typeof isHeld !== "function" || !isTableCause(fallback)) {
    throw new TypeError(`${code} needs an isHeld function and a table-cause fallback`);
  }
  return Object.freeze({ code, params: Object.freeze({ ...frozen(rest), isHeld, fallback: frozen(fallback) }) });
}

// Every table code, or a family's codes, in table order; wire error codes last.
export function causeCodes(family = null) {
  const local = Object.keys(CAUSES).filter((code) => family === null || CAUSES[code].family === family);
  return family === null ? [...local, ...Object.keys(ERROR_MESSAGES)] : local;
}

// The text of a cause, or null for no cause; context names a surface variant
// the cause's entry defines.
export function wording(value, context = null) {
  if (value == null) return null;
  const entry = entryOf(value?.code);
  if (entry.lapses) return value.params.isHeld() ? wording(cause(entry.lapses), value.params.context ?? context)
    : wording(value.params.fallback, context);
  const text = context === null ? entry.text : entry.contexts?.[context];
  if (text === undefined) throw new TypeError(`unknown context ${String(context)} for ${value.code}`);
  return typeof text === "function" ? text(value.params) : text;
}

// The task card's one-line versions. Its tooltip and the Close button's
// accessible name keep the complete explanation from wording().
const CARD_TEXT = Object.freeze({
  outcome_unconfirmed: "Unconfirmed. Reopen app.",
  outcome_invalid_result: "Invalid result. Reopen app.",
  outcome_unavailable: "Unavailable. Use Check outcome.",
  outcome_delayed: "Delayed. Use Check outcome.",
  outcome_pending: "Pending. Use Check outcome.",
  save_refused: "Couldn’t save. Try again.",
  save_uncertain: "Save uncertain. Reopen app.",
  setup_unreadable: "Setup unavailable. Select to retry.",
  execution_refused: "Execution refused. Review issues.",
  execution_refresh_retry: "Status delayed. Select to retry.",
  close_wait: "Waiting for Close…",
  close_open_pause: "Open anyway first. Stop all skips it.",
  close_execution_in_flight: "Resolve execution before closing.",
  close_check_inventory: "Check inventory before closing.",
  close_wait_inventory: "Wait for inventory before closing.",
  close_check_cancel: "Check Cancel before closing.",
  close_wait_cancel: "Wait for Cancel before closing.",
  close_check_review: "Check review before closing.",
  close_wait_review: "Wait for review before closing.",
  close_batch_active: "Wait for batch before closing.",
  close_batch_pair: "Resolve pair before closing.",
  task_updates_stopped: "Updates stopped. Retry updates.",
  task_updates_stopped_close: "Updates stopped. Retry close.",
  task_recovery_paused: "Recovery paused. Retry updates.",
  task_updates_unavailable: "No updates. Select Retry updates.",
  ledger_restored: "The ledger was replaced.",
  inventory_refused_scan: "Scan refused. Check the drive.",
});

export function cardWording(value, context = null) {
  if (value == null) return null;
  switch (value.code) {
    case "batch_paused": return value.params.resume ? "Batch paused. Use Resume all." : "Batch paused.";
    case "batch_paused_elsewhere": return value.params.resume ? "Other batch paused. Resume all." : "Another batch is paused.";
    case "replace_unclosed": return `Replaced. Use ${value.params.action} again.`;
    case "plan_unavailable": return context === "rail-sync" ? "Plan unavailable. Retry in Sync."
      : context === "rail-unread" ? "Plan unavailable. Select to retry." : "Plan unavailable. Use Reload view.";
    case "inventory_changed": return context === "rail-unread" ? "Inventory changed. Select task." : wording(value, context);
    case "inventory_unavailable": return context === "rail-unread" ? "Can’t load Inventory. Select to retry." : wording(value, context);
    default: return CARD_TEXT[value.code] ?? wording(value, context);
  }
}
