import { cause, ERROR_MESSAGES, TASK_CAPACITY } from "./causes.js";

const BRIDGE_SCHEMA_VERSION = 1;
const NATIVE_TRANSPORT_VERSION = 1;
const ID_PATTERN = /^[0-9a-f]{32}$/;
const SLOT_PATTERN = /^slot-[0-9a-f]{32}$/;
const TASK_PATTERN = /^task-[0-9a-f]{32}$/;
const COMMAND_PATTERN = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/;
const COMMAND_MAX_LENGTH = 64;
const COMMAND_MAX_ATTEMPTS = 64;
// Terminal releases open at a time; a starting value, not a bound of the host.
const RELEASE_MAX_OPEN = 8;
const MUTATION_FEEDBACK_MS = 5000;
const OBSERVATION_TIMEOUT_MS = 1000;
const OBSERVATION_DELAYS_MS = Object.freeze([100, 250]);
const ASYNC_CLEANUP_ACK_TIMEOUT_MS = 1000;
const COMMAND_COMPLETION_KIND = "namisync.command-completion.v1";
const COMMAND_COMPLETION_PHASE = "completion";
const COMMAND_POLICY_JSON = `{
  "shell_ready": {"response_policy": "startup-5-seconds"},
  "readiness_echo": {"response_policy": "startup-5-seconds"},
  "pick_folder": {"response_policy": "interactive"},
  "shell_action": {"response_policy": "interactive"},
  "read_volumes": {"response_policy": "local-5-seconds"},
  "create_task": {"response_policy": "mutation-observed"},
  "list_tasks": {"response_policy": "local-5-seconds"},
  "read_setup": {"response_policy": "local-5-seconds"},
  "edit_setup": {"response_policy": "feedback-only"},
  "read_setup_defaults": {"response_policy": "local-5-seconds"},
  "commit_setup_defaults": {"response_policy": "feedback-only"},
  "read_notifications": {"response_policy": "local-5-seconds"},
  "save_notifications": {"response_policy": "feedback-only"},
  "probe_recent_pairs": {"response_policy": "local-5-seconds"},
  "prepare_setup": {"response_policy": "local-5-seconds"},
  "admit_location": {"response_policy": "feedback-only"},
  "read_presets": {"response_policy": "local-5-seconds"},
  "probe_presets": {"response_policy": "local-5-seconds"},
  "apply_preset": {"response_policy": "feedback-only"},
  "save_preset": {"response_policy": "feedback-only"},
  "rename_preset": {"response_policy": "feedback-only"},
  "delete_preset": {"response_policy": "feedback-only"},
  "reorder_presets": {"response_policy": "feedback-only"},
  "recover_presets": {"response_policy": "feedback-only"},
  "list_history_runs": {"response_policy": "feedback-only"},
  "read_history_run": {"response_policy": "feedback-only"},
  "read_history_items": {"response_policy": "feedback-only"},
  "save_history_note": {"response_policy": "feedback-only"},
  "list_locations": {"response_policy": "feedback-only"},
  "read_location_counts": {"response_policy": "feedback-only"},
  "read_prune_days": {"response_policy": "feedback-only"},
  "read_prune_status": {"response_policy": "feedback-only"},
  "save_prune_days": {"response_policy": "feedback-only"},
  "review_prune": {"response_policy": "feedback-only"},
  "commit_prune": {"response_policy": "feedback-only"},
  "review_purge": {"response_policy": "feedback-only"},
  "commit_purge": {"response_policy": "feedback-only"},
  "review_forget": {"response_policy": "feedback-only"},
  "commit_forget": {"response_policy": "feedback-only"},
  "list_database_leftovers": {"response_policy": "feedback-only"},
  "check_databases": {"response_policy": "feedback-only"},
  "backup_databases": {"response_policy": "feedback-only"},
  "review_restore": {"response_policy": "feedback-only"},
  "restore_database": {"response_policy": "feedback-only"},
  "delete_database_file": {"response_policy": "feedback-only"},
  "read_cosmetic_section": {"response_policy": "local-5-seconds"},
  "replace_cosmetic_section": {"response_policy": "feedback-only"},
  "start_plan": {"response_policy": "mutation-observed"},
  "start_comparison": {"response_policy": "mutation-observed"},
  "start_storage": {"response_policy": "mutation-observed"},
  "open_storage_view": {"response_policy": "local-5-seconds"},
  "update_storage_view": {"response_policy": "feedback-only"},
  "get_storage_window": {"response_policy": "local-5-seconds"},
  "comparison_blocker": {"response_policy": "local-5-seconds"},
  "open_comparison_view": {"response_policy": "local-5-seconds"},
  "update_comparison_view": {"response_policy": "feedback-only"},
  "get_comparison_window": {"response_policy": "local-5-seconds"},
  "get_comparison_detail": {"response_policy": "local-5-seconds"},
  "review_adoption": {"response_policy": "feedback-only"},
  "dismiss_adoption": {"response_policy": "feedback-only"},
  "commit_adoption": {"response_policy": "feedback-only"},
  "start_inventory": {"response_policy": "mutation-observed"},
  "plan_again": {"response_policy": "mutation-observed"},
  "replace_task": {"response_policy": "mutation-observed"},
  "open_plan_view": {"response_policy": "local-5-seconds"},
  "open_inventory_view": {"response_policy": "local-5-seconds"},
  "start_inventory_integrity": {"response_policy": "mutation-observed"},
  "control_integrity": {"response_policy": "mutation-observed"},
  "refresh_inventory": {"response_policy": "mutation-observed"},
  "acknowledge_inventory": {"response_policy": "mutation-observed"},
  "restore_inventory": {"response_policy": "mutation-observed"},
  "update_inventory_view": {"response_policy": "feedback-only"},
  "set_inventory_selection": {"response_policy": "feedback-only"},
  "mutate_inventory_highlight": {"response_policy": "feedback-only"},
  "set_inventory_highlighted_selection": {"response_policy": "feedback-only"},
  "get_inventory_window": {"response_policy": "local-5-seconds"},
  "get_inventory_detail": {"response_policy": "local-5-seconds"},
  "update_plan_view": {"response_policy": "feedback-only"},
  "get_plan_window": {"response_policy": "local-5-seconds"},
  "get_plan_detail": {"response_policy": "local-5-seconds"},
  "get_execution_detail": {"response_policy": "local-5-seconds"},
  "get_plan_anchor": {"response_policy": "local-5-seconds"},
  "get_inventory_anchor": {"response_policy": "local-5-seconds"},
  "reveal_plan_move": {"response_policy": "feedback-only"},
  "mutate_plan_selection": {"response_policy": "mutation-observed"},
  "mutate_plan_scope": {"response_policy": "mutation-observed"},
  "mutate_plan_highlight": {"response_policy": "feedback-only"},
  "mutate_plan_highlighted_selection": {"response_policy": "mutation-observed"},
  "start_execution": {"response_policy": "mutation-observed"},
  "control_execution": {"response_policy": "mutation-observed"},
  "open_saved_task": {"response_policy": "feedback-only"},
  "cancel_task_session": {"response_policy": "mutation-observed"},
  "control_all_tasks": {"response_policy": "mutation-observed"},
  "read_task_snapshot": {"response_policy": "drain-30-seconds"},
  "release_terminal_session": {"response_policy": "mutation-observed"},
  "close_task": {"response_policy": "mutation-observed"},
  "close_tasks": {"response_policy": "mutation-observed"}
}`;
export const COMMAND_POLICY_CONTRACT = freezeCommandPolicies(
  JSON.parse(COMMAND_POLICY_JSON),
);
const TIMEOUT_MS_BY_POLICY = Object.freeze({
  "startup-5-seconds": 5000,
  "local-5-seconds": 5000,
  "interactive": null,
  "feedback-only": null,
  "mutation-observed": null,
  "drain-30-seconds": 30000,
});
const SHELL_READY_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.shell_ready.response_policy];
const READINESS_ECHO_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.readiness_echo.response_policy];
const COSMETIC_READ_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.read_cosmetic_section.response_policy];
const COSMETIC_REPLACE_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.replace_cosmetic_section.response_policy];
const START_PLAN_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.start_plan.response_policy];
const CREATE_TASK_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.create_task.response_policy];
const LIST_TASKS_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.list_tasks.response_policy];
const SETUP_READ_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.read_setup.response_policy];
const SETUP_PREPARE_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.prepare_setup.response_policy];
const LOCATION_ADMIT_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.admit_location.response_policy];
const INVENTORY_START_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.start_inventory.response_policy];
const PLAN_AGAIN_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.plan_again.response_policy];
const REPLACE_TASK_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.replace_task.response_policy];
const PLAN_VIEW_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.open_plan_view.response_policy];
const EXECUTION_START_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.start_execution.response_policy];
const DRAIN_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.read_task_snapshot.response_policy];
const SESSION_RELEASE_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.release_terminal_session.response_policy];
const TASK_CLOSE_TIMEOUT_MS =
  TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.close_task.response_policy];

const LOCATION_MOUNT_CANDIDATE_LIMIT = 27;
const PLAN_AGAIN_MOUNT_CANDIDATE_LIMIT = 53;
const DRAIN_RECOVERY_DELAYS_MS = Object.freeze([
  50,
  100,
  250,
  500,
  1000,
  2000,
]);
const TERMINAL_STATES = Object.freeze([
  "completed",
  "failed",
  "canceled",
  "refused",
]);
const SESSION_LIFECYCLE_STATES = Object.freeze([
  "pending",
  "running",
  "pausing",
  "paused",
  "canceling",
  "interrupted",
  ...TERMINAL_STATES,
]);
const TASK_KINDS = Object.freeze(["sync-plan", "inventory", "comparison", "storage"]);
const TASK_SESSION_PAUSE_SUPPORT = Object.freeze({
  "sync-plan": false,
  "comparison": false,
  "storage": false,
  inventory: false,
  "sync-execution": true,
  baseline: true,
  verify: true,
  rebaseline: true,
});
const RECORDING_STATES = Object.freeze(["ok", "degraded"]);
const TASK_RECORDING_REASONS_V5 = Object.freeze([
  "recording-open-failed",
  "final-flush-failed",
  "finish-failed",
  "recording-close-failed",
  "post-settlement-state-diverged",
]);
const DISPOSITIONS = Object.freeze(["ran", "unrun"]);
const THEMES = Object.freeze(["system", "light", "dark"]);
const LOCATION_PURPOSES = Object.freeze(["source", "target", "inventory"]);
const LOCATION_STATES = Object.freeze([
  "resolved", "invalid_path", "missing", "not_directory", "reparse",
  "placeholder", "remote", "unsupported_volume", "offline", "ambiguous",
  "unavailable", "changed",
]);
const PLAN_AGAIN_STATES = Object.freeze([
  "resolved", "offline", "ambiguous", "missing", "unavailable", "changed",
]);
const PRESETS_STATES = Object.freeze(["ready", "damaged", "newer-version"]);
const PRESET_REFUSALS = Object.freeze([
  "damaged", "newer-version", "limit", "name-invalid", "name-taken", "not-found",
  "not-damaged", "order-changed", "location-unavailable", "locations-overlap", "options-invalid",
  "placement",
]);
const PRESETS_LIMIT = 32;
const PRESET_NAME_CHARACTERS = 64;
const PRESET_NAME_INGRESS_UNITS = 256;
const PRESET_PATH_UNITS = 32767;
const HISTORY_ACTIVITY_KINDS = Object.freeze(["sync", "comparison", "adoption", "inventory", "baseline", "verify", "rebaseline", "purge", "forget", "restore", "reset", "prune"]);
const HISTORY_UNREADABLE_REASONS = Object.freeze(["busy", "damaged", "admission-refused", "unavailable"]);
export const HISTORY_NOTE_CHARACTERS = 256;
const HISTORY_NOTE_INGRESS_UNITS = 1024;
const HISTORY_LOCATION_ID_PATTERN = /^[1-9][0-9]{0,18}$/;
// The adapter's location page size and its cap on listed leftover files.
const LOCATION_PAGE_SIZE = 32;
const LEFTOVER_LIMIT = 256;
const TEMPORARY_KINDS = Object.freeze(["backup", "create", "restore", "migration"]);
const LEFTOVER_STATES = Object.freeze(["listed", "maintenance-active", "unavailable"]);
const DATABASE_ROLES = Object.freeze(["ledger", "history"]);
const CHECK_STATES = Object.freeze(["ok", "foreign-key-violations", "missing", "damaged", "older", "newer",
  "wrong-role", "unsupported", "is-backup", "unavailable"]);
// Why a backup or restore did nothing: a code the page words, or one it does
// not know and shows the guidance of.
const REASON_PATTERN = /^[a-z][a-z-]{0,39}$/;
// A direction's line: the longest command names three paths, every quote doubled.
const GUIDANCE_LINES = 32;
const GUIDANCE_UNITS = 262144;
const LOCATION_REFUSALS = Object.freeze(["unknown-location", "changed", "ledger-in-use", "tasks"]);
const MAINTENANCE_RECORDS = Object.freeze(["recorded", "partial", "not-recorded"]);
const HISTORY_RUN_PAGE_SIZE = 25;
// The adapter's item page size: dense item orders put page n after n × this.
export const HISTORY_ITEM_PAGE_SIZE = 32;
const HISTORY_CURSOR_PATTERN =
  /^[1-9][0-9]{0,15}@[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?(?:Z|\+00:00)$/;
// A run list's time bound: a UTC instant as toISOString() writes it.
const HISTORY_INSTANT_PATTERN =
  /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$/;
const COSMETIC_DISPOSITIONS = Object.freeze(["applied", "noop", "conflict"]);
const APPEARANCE_SECTION = "appearance";
const APPEARANCE_VALUE_VERSION = 1;

function freezeCommandPolicies(policies) {
  for (const policy of Object.values(policies)) {
    Object.freeze(policy);
  }
  return Object.freeze(policies);
}

const PHASE_STATES = Object.freeze([
  "completed",
  "failed",
  "canceled",
  "incomplete",
]);
const RESULT_HEADLINES = Object.freeze([
  "failed",
  "partial",
  "refused",
  "mismatch",
  "canceled",
  "verification-incomplete",
  "degraded",
  "all-noop",
  "success",
]);
const RESULT_INTEGRITY_STATES = Object.freeze([
  "mismatch",
  "incomplete",
  "not-run",
  "modified",
  "missing",
  "baselined",
  "verified",
]);
const OPERATION_KINDS = Object.freeze([
  "copy", "update", "move", "move_update", "recase", "mkdir", "trash",
  "delete", "noop",
]);
const ITEM_RESULTS = Object.freeze([
  "succeeded", "skipped", "failed", "canceled", "deferred", "blocked",
]);
const OPERATION_REASONS = Object.freeze([
  "noop", "blocked", "dependency-failed", "source-drift",
  "target-drift", "destination-occupied", "wrong-type", "source-missing",
  "target-missing", "trash-collision", "unsafe-path", "sharing-violation",
  "acl-copy-failed", "cleanup-failed", "published-size-mismatch",
  "disk-capacity", "io-error", "policy-stop", "canceled",
  "canceled-after-publish", "canceled-after-mutation", "recorder-failed",
  "unsupported", "case_mismatch", "case_collision", "type_collision",
  "destination_collision", "blocked_dependency", "blocked-correspondence",
  "blocked-dependency", "incomplete-scan", "user-deselected",
]);
const ITEM_RECORDING_REASONS = Object.freeze([
  "record-write-failed", "unrecorded-mutation", "recording-prerequisite-failed",
]);
const INTEGRITY_RESULTS = Object.freeze([
  "verified", "baselined", "mismatched", "modified", "missing",
  "unsupported", "canceled", "error",
]);
const INTEGRITY_REASONS = Object.freeze([
  "path-invalid", "inventory-missing", "inventory-unsupported", "not-found",
  "unsupported-read", "stat-changed", "read-drift", "hash-mismatch",
  "baseline-exists", "read-error", "recording-stale", "recording-conflict",
  "recording-error", "canceled",
]);
const RECORD_DISPOSITIONS = Object.freeze(["applied", "noop", "stale", "conflict"]);
const EXECUTION_EVIDENCE_STATES = Object.freeze([
  "recorded-copy", "already-verified", "unrecorded", "superseded",
  "not-applicable",
]);
const PREFLIGHT_REFUSAL_CODES = Object.freeze([
  "incomplete_source_scan", "incomplete_target_scan", "root_unavailable",
  "root_changed", "roots_overlap", "volume_clone_ambiguous", "selection_not_closed",
  "operation_blocked", "blocked_correspondence", "dependency_unavailable",
  "observation_unavailable", "source_drift", "target_drift", "destination_appeared",
  "type_changed", "identity_changed", "size_changed", "mtime_changed", "metadata_changed",
  "insufficient_space", "trash_unavailable", "trash_escape", "trash_off_volume",
  "trash_not_writable", "trash_reparse", "path_escape", "path_unrepresentable",
]);
let rawReadiness;
let resolveRawReadiness;
let operationalReadiness;
let resolveOperationalReadiness;
let operational = false;
let commandHostGeneration = null;
let bridgeReadyObserved = false;
const taskDrains = new Map();
const taskCloseFences = new Map();
const commandAttempts = new Map();
// Ended tasks whose session release has not been sent, oldest first.
const releaseQueue = new Set();
let releasesOpen = 0;

const documentMessages = globalThis.chrome?.webview;
if (typeof documentMessages?.addEventListener === "function") {
  documentMessages.addEventListener("message", receiveCommandCompletion);
}

window.addEventListener("pywebviewready", () => {
  if (bridgeReadyObserved) return;
  bridgeReadyObserved = true;
  const resolve = resolveRawReadiness;
  rawReadiness = undefined;
  resolveRawReadiness = undefined;
  resolve?.();
});

export class BridgeCommandError extends Error {
  constructor(code, message) {
    super(message);
    this.name = "BridgeCommandError";
    this.code = code;
  }
}

export class BridgeTransportError extends Error {
  constructor(message = "The desktop response could not be confirmed.") {
    super(message);
    this.name = "BridgeTransportError";
  }
}

export class StartPlanUncertainError extends BridgeTransportError {
  constructor() {
    super("The plan-start response could not be confirmed.");
    this.name = "StartPlanUncertainError";
  }
}

export class TerminalPresentationError extends BridgeTransportError {
  constructor(retry) {
    super("The completed task could not be displayed. Retry displaying it.");
    this.name = "TerminalPresentationError";
    this.retry = retry;
  }
}

export class TerminalSessionReleaseError extends BridgeTransportError {
  constructor(retry, unavailable = false) {
    super(unavailable
      ? "The completed task release outcome cannot be confirmed. Close and reopen NamiSync to review its current state."
      : "The completed task session could not be released. Retry the release.");
    this.name = "TerminalSessionReleaseError";
    this.retry = retry;
    this.checkable = !unavailable;
  }
}

export class TaskCloseUncertainError extends BridgeTransportError {
  constructor() {
    super("The task-close response could not be confirmed.");
    this.name = "TaskCloseUncertainError";
  }
}

function bridgeApi() {
  return window.pywebview?.api;
}

export function whenBridgeReady() {
  if (
    operational &&
    typeof bridgeApi()?.dispatch === "function"
  ) {
    return Promise.resolve();
  }
  if (!operationalReadiness) {
    operationalReadiness = new Promise((resolve) => {
      resolveOperationalReadiness = resolve;
    });
  }
  return operationalReadiness;
}

export function whenBridgeApiReady() {
  if (typeof bridgeApi()?.dispatch === "function") {
    return Promise.resolve();
  }
  if (!rawReadiness) {
    rawReadiness = new Promise((resolve) => {
      resolveRawReadiness = resolve;
    });
  }
  return rawReadiness;
}

export function markBridgeOperational() {
  if (operational) {
    return;
  }
  if (typeof bridgeApi()?.dispatch !== "function") {
    throw new BridgeTransportError();
  }
  operational = true;
  for (const task of taskDrains.values()) {
    if (!task.stopped && !task.terminal && task.pendingTerminalUpdate === null) {
      task.transportFailures = 0;
      rearmTask(task);
    }
  }
  const resolve = resolveOperationalReadiness;
  operationalReadiness = undefined;
  resolveOperationalReadiness = undefined;
  resolve?.();
}

export function shellAction(row, action, side = null) {
  const sides = ["item", "source", "target", "previous", "new", "a", "b"];
  const states = ["present", "missing", "parent", "offline", "unknown", "changed"];
  return dispatchInteractive("shell_action", {row, action, side}, value => {
    if (action === "list") return Array.isArray(value) && value.length <= 3
      && new Set(value).size === value.length && value.every(key => sides.includes(key));
    if (action === "check") return states.includes(value);
    return ["done", "failed", "changed", "unknown", "missing", "offline"].includes(value);
  });
}

function listedRow(row, validate) {
  if (typeof row?.shell_id !== "string" || !ID_PATTERN.test(row.shell_id)) return false;
  const {shell_id, ...rest} = row;
  return validate(rest);
}

export async function pickFolder(purpose, files) {
  if (purpose !== "browse" && !isLocationPurpose(purpose)) {
    throw new TypeError("unknown folder purpose");
  }
  const payload = { purpose };
  if (files !== undefined) {
    if (files.length !== 1 || !documentMessages?.postMessageWithAdditionalObjects) return null;
    payload.drop_id = mintId();
    documentMessages.postMessageWithAdditionalObjects({ drop_id: payload.drop_id }, [files[0]]);
  }
  return dispatchInteractive(
    "pick_folder",
    Object.freeze(payload),
    value => value === null || (files !== undefined && value === false)
      || (purpose === "browse" ? isBoundedPath(value) && !value.includes("\0")
        : validateLocationChoice(value) && value.purpose === purpose),
  );
}

export class TaskCreateUncertainError extends BridgeTransportError {
  constructor() {
    super("The task-creation response could not be confirmed.");
    this.name = "TaskCreateUncertainError";
  }
}

export function dispatchInteractive(command, payload, validateResult) {
  if (
    typeof command !== "string" ||
    command.length > COMMAND_MAX_LENGTH ||
    !COMMAND_PATTERN.test(command)
  ) {
    throw new TypeError("command must be a bounded lowercase snake name");
  }
  if (typeof validateResult !== "function") {
    throw new TypeError("validateResult must be callable");
  }
  return dispatchAttempt(command, payload, validateResult, null);
}

export function startPlan(taskId, sourceId, targetId, options, onDelayed = null) {
  if (
    typeof taskId !== "string" || !TASK_PATTERN.test(taskId) ||
    typeof sourceId !== "string" || !SLOT_PATTERN.test(sourceId) ||
    typeof targetId !== "string" || !SLOT_PATTERN.test(targetId) ||
    !isSetupOptions(options)
  ) {
    throw new TypeError("startPlan requires task, choices, and complete options");
  }
  return submitStart(Object.freeze({
    task_id: taskId,
    command_id: mintId(),
    source_id: sourceId,
    target_id: targetId,
    options: freezeJson(options),
  }), "start_plan", START_PLAN_TIMEOUT_MS, onDelayed);
}

export function startComparison(taskId, sessionId, a, b, record, onDelayed = null) {
  requireTaskId(taskId, "startComparison");
  if ((sessionId !== null && (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)))
      || !isBoundedPath(a) || !isBoundedPath(b) || typeof record !== "boolean") throw new TypeError("Invalid comparison");
  return submitStart(Object.freeze({task_id: taskId, session_id: sessionId, command_id: mintId(), a, b, record}),
    "start_comparison", START_PLAN_TIMEOUT_MS, onDelayed);
}

export function startStorage(taskId, sessionId, path, onDelayed = null) {
  requireTaskId(taskId, "startStorage");
  if ((sessionId !== null && (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)))
      || !isBoundedPath(path) || path.includes("\0")) throw new TypeError("Invalid storage path");
  return submitStart(Object.freeze({task_id: taskId, session_id: sessionId, command_id: mintId(), path}),
    "start_storage", START_PLAN_TIMEOUT_MS, onDelayed);
}

export function startInventory(taskId, rootId, onDelayed = null) {
  if (
    typeof taskId !== "string" || !TASK_PATTERN.test(taskId) ||
    typeof rootId !== "string" || !SLOT_PATTERN.test(rootId)
  ) {
    throw new TypeError("startInventory requires a task and inventory choice");
  }
  return submitStart(Object.freeze({
    task_id: taskId,
    command_id: mintId(),
    root_id: rootId,
  }), "start_inventory", INVENTORY_START_TIMEOUT_MS, onDelayed);
}

export function planAgain(taskId, sourceMount = null, targetMount = null, onDelayed = null) {
  if (
    typeof taskId !== "string" || !TASK_PATTERN.test(taskId) ||
    !isOptionalPath(sourceMount) || !isOptionalPath(targetMount)
  ) {
    throw new TypeError("planAgain requires a task and optional current mounts");
  }
  return submitStart(Object.freeze({
    task_id: taskId,
    command_id: mintId(),
    source_mount: sourceMount,
    target_mount: targetMount,
  }), "plan_again", PLAN_AGAIN_TIMEOUT_MS, onDelayed);
}

// Start a finished task again in its place: setup is null for the task's own
// Setup (Retry), or a submitted draft's choices. The answer is the new task's
// start, or that the task's changed selection needs acceptLoss.
export function replaceTask(taskId, sessionId, setup, acceptLoss, onDelayed = null) {
  if (
    typeof taskId !== "string" || !TASK_PATTERN.test(taskId) ||
    typeof sessionId !== "string" || !ID_PATTERN.test(sessionId) ||
    typeof acceptLoss !== "boolean" || !isReplacementSetup(setup)
  ) {
    throw new TypeError("replaceTask requires a finished task and its Setup or none");
  }
  return dispatchAttempt("replace_task", Object.freeze({
    command_id: mintId(),
    task_id: taskId,
    session_id: sessionId,
    setup: setup === null ? null : freezeJson(setup),
    accept_loss: acceptLoss,
  }), (value) => validateReplacementResult(value, taskId, acceptLoss),
  REPLACE_TASK_TIMEOUT_MS, true, onDelayed).catch((error) => {
    if (error instanceof OutcomeUnavailableError) throw new StartPlanUncertainError();
    throw error;
  });
}

export async function createTask(onDelayed = null) {
  const payload = Object.freeze({ command_id: mintId() });
  try {
    return await dispatchAttempt(
      "create_task", payload, validateTaskShellResult,
      CREATE_TASK_TIMEOUT_MS, true, onDelayed,
    );
  } catch (error) {
    if (error instanceof OutcomeUnavailableError) throw new TaskCreateUncertainError();
    throw error;
  }
}

export async function listTasks() {
  try {
    return await listTasksAttempt();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) {
      throw error;
    }
  }
  return listTasksAttempt();
}

function listTasksAttempt() {
  return dispatchAttempt(
    "list_tasks",
    Object.freeze({}),
    validateTaskListResult,
    LIST_TASKS_TIMEOUT_MS,
  );
}

export function startTaskDrain(
  taskId,
  sessionId,
  acceptUpdate,
  acceptRefusal,
  initialState = null,
  acceptRelease = null,
  acceptRecovered = null,
  acceptReleaseDelay = null,
) {
  if (
    typeof taskId !== "string" ||
    typeof sessionId !== "string" ||
    !TASK_PATTERN.test(taskId) ||
    !ID_PATTERN.test(sessionId)
  ) {
    throw new TypeError("startTaskDrain requires task and session ids");
  }
  // A Close that names no session closes only a task that has none. This session
  // proves the start won, so that Close, still unanswered or lost, holds nothing.
  if ((taskCloseFences.get(taskId) ?? null) !== null) {
    throw new TypeError("that task is retiring");
  }
  if (typeof acceptUpdate !== "function" || typeof acceptRefusal !== "function") {
    throw new TypeError("startTaskDrain requires update and refusal callbacks");
  }
  if (acceptRelease !== null && typeof acceptRelease !== "function") {
    throw new TypeError("startTaskDrain release callback must be a function");
  }
  if (acceptRecovered !== null && typeof acceptRecovered !== "function") {
    throw new TypeError("startTaskDrain recovery callback must be a function");
  }
  if (acceptReleaseDelay !== null && typeof acceptReleaseDelay !== "function") {
    throw new TypeError("startTaskDrain release delay callback must be a function");
  }
  if (
    initialState !== null &&
    (!isExactObject(initialState, ["terminal", "sessionReleased"]) ||
      typeof initialState.terminal !== "boolean" ||
      typeof initialState.sessionReleased !== "boolean" ||
      (initialState.sessionReleased && !initialState.terminal))
  ) {
    throw new TypeError("startTaskDrain initial state is invalid");
  }
  const existing = taskDrains.get(taskId);
  if (existing !== undefined) {
    // After presentation, a replacement session proves the host released
    // the previous one even if the original release reply is still missing.
    if (!existing.terminal || (!existing.sessionReleased && existing.sessionId === sessionId)) {
      throw new TypeError("that task already has a browser drain");
    }
    stopTask(existing);
    taskDrains.delete(taskId);
  }
  const task = {
    taskId,
    sessionId,
    acceptUpdate,
    acceptRefusal,
    acceptRelease,
    acceptRecovered,
    acceptReleaseDelay,
    epoch: 0,
    active: null,
    armTimer: null,
    scheduledEpoch: null,
    snapshotRevision: null,
    transportFailures: 0,
    lossCount: 0,
    terminal: initialState?.sessionReleased ?? false,
    pendingTerminalUpdate: null,
    terminalPresentationInProgress: false,
    sessionReleased: initialState?.sessionReleased ?? false,
    releaseControl: null,
    releaseEpoch: 0,
    releaseRefusals: 0,
    suspended: false,
    recoveryPending: false,
    stopped: false,
  };
  taskCloseFences.delete(taskId);
  taskDrains.set(taskId, task);
  if (!task.terminal) rearmTask(task);

  return () => {
    if (
      !task.stopped &&
      (task.terminal || task.pendingTerminalUpdate !== null)
    ) {
      return;
    }
    if (!task.stopped) {
      stopTask(task);
    }
    if (taskDrains.get(taskId) === task) {
      taskDrains.delete(taskId);
    }
  };
}

export async function readCosmeticSection(appliedPresentationRevision = null) {
  if (
    appliedPresentationRevision !== null
    && (
      !Number.isSafeInteger(appliedPresentationRevision)
      || appliedPresentationRevision < 0
    )
  ) {
    throw new TypeError("Applied appearance revision is invalid");
  }
  const payload = Object.freeze({
    section: APPEARANCE_SECTION,
    value_version: APPEARANCE_VALUE_VERSION,
    applied_presentation_revision: appliedPresentationRevision,
  });
  try {
    return await readCosmeticSectionAttempt(payload);
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) {
      throw error;
    }
  }
  return readCosmeticSectionAttempt(payload);
}

export function replaceCosmeticSection(expectedRevision, theme, onDelayed = null) {
  if (!isNonnegativeInteger(expectedRevision)) {
    throw new TypeError("expectedRevision must be a nonnegative safe integer");
  }
  if (!isOneOf(theme, THEMES)) {
    throw new TypeError("theme must be system, light, or dark");
  }
  return dispatchAttempt(
    "replace_cosmetic_section",
    Object.freeze({
      section: APPEARANCE_SECTION,
      value_version: APPEARANCE_VALUE_VERSION,
      expected_revision: expectedRevision,
      value: Object.freeze({ theme }),
    }),
    validateCosmeticReplacementResult,
    COSMETIC_REPLACE_TIMEOUT_MS, false, onDelayed,
  );
}

async function readSettings(command, validate, asyncSmall = false) {
  const timeout = TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT[command].response_policy];
  const read = () => dispatchAttempt(command, Object.freeze({}), validate, timeout, asyncSmall);
  try {
    return await read();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return read();
}

export function readSetupDefaults() {
  return readSettings("read_setup_defaults", validateSetupOptions);
}

function notificationKinds(kinds) {
  const known = [...Object.keys(TASK_SESSION_PAUSE_SUPPORT), "sync-verify-started"];
  return Array.isArray(kinds) && kinds.length <= known.length && [...kinds].every(kind => known.includes(kind))
    && new Set(kinds).size === kinds.length;
}

function validateNotifications(value) {
  return isExactObject(value, ["enabled", "kinds", "issue"])
    && typeof value.enabled === "boolean" && notificationKinds(value.kinds)
    && (value.issue === null || isOneOf(value.issue, ["registration", "selection", "save"]));
}

export function readNotifications() {
  return readSettings("read_notifications", validateNotifications, true);
}

export function saveNotifications(change, onDelayed = null) {
  if (!(isExactObject(change, ["enabled"]) && typeof change.enabled === "boolean")
      && !(isExactObject(change, ["kinds"]) && notificationKinds(change.kinds))) {
    throw new TypeError("Notification change is invalid");
  }
  return dispatchAttempt("save_notifications", freezeJson(change),
    validateNotifications, null, true, onDelayed);
}

export function commitSetupDefaults(patch, onDelayed = null) {
  const allowed = ["filters", "deletion_policy", "trash_on_update", "preserve_created",
    "preserve_acl", "propagate_source_casing", "verify_after_execute"];
  if (!isPlainObject(patch) || Object.keys(patch).length === 0
      || Object.keys(patch).some((key) => !allowed.includes(key))) {
    throw new TypeError("Setup defaults patch is invalid");
  }
  const options = {filters: [], deletion_policy: "trash", trash_on_update: true,
    preservation: {preserve_ads: false, preserve_created: true, preserve_acl: false},
    propagate_source_casing: false, verify_after_execute: false};
  for (const [key, value] of Object.entries(patch)) {
    if (["preserve_created", "preserve_acl"].includes(key)) options.preservation[key] = value;
    else options[key] = value;
  }
  if (!isSetupOptions(options)) throw new TypeError("Setup defaults patch is invalid");
  return dispatchAttempt("commit_setup_defaults", freezeJson({patch}),
    validateSetupOptions, null, true, onDelayed);
}

export function acknowledgeShellReady() {
  return dispatchAttemptWithReadiness(
    "shell_ready",
    Object.freeze({}),
    validateShellReadyResult,
    SHELL_READY_TIMEOUT_MS,
    whenBridgeApiReady,
  );
}

export function echoReadiness(challenge) {
  if (typeof challenge !== "string" || !ID_PATTERN.test(challenge)) {
    throw new TypeError(
      "readiness challenge must be 32 lowercase hex characters",
    );
  }
  return dispatchAttemptWithReadiness(
    "readiness_echo",
    Object.freeze({ challenge }),
    validateReadinessEchoResult,
    READINESS_ECHO_TIMEOUT_MS,
    whenBridgeApiReady,
  );
}

export async function closeTask(taskId, sessionId = null, onDelayed = null) {
  const task = taskDrains.get(taskId);
  const retainedFence = taskCloseFences.get(taskId);
  if (
    typeof taskId !== "string" ||
    !TASK_PATTERN.test(taskId) ||
    !(sessionId === null || (typeof sessionId === "string" && ID_PATTERN.test(sessionId))) ||
    (sessionId !== null && (task?.sessionId !== sessionId || task.stopped)) ||
    (retainedFence !== undefined && retainedFence !== sessionId)
  ) {
    throw new TypeError("closeTask requires an exact retained task identity");
  }
  taskCloseFences.set(taskId, sessionId);

  const settle = async (resultPromise) => {
    try {
      const result = await resultPromise;
      if (result.disposition === "closed" && task !== undefined) stopTask(task);
      if (result.disposition === "closed") taskSettled?.();
      if (taskCloseFences.get(taskId) === sessionId) taskCloseFences.delete(taskId);
      return result;
    } catch (error) {
      if (error instanceof OutcomeUnavailableError) {
        throw new TaskCloseUncertainError();
      }
      if (taskCloseFences.get(taskId) === sessionId) taskCloseFences.delete(taskId);
      throw error;
    }
  };
  return settle(dispatchAttempt(
    "close_task", Object.freeze({ task_id: taskId, session_id: sessionId }),
    (value) => validateTaskCloseResult(value, taskId, sessionId),
    TASK_CLOSE_TIMEOUT_MS, true, onDelayed,
  ));
}

// Proposes [{ task_id, session_id | null }]. The host rechecks each task and closes
// only those that are safe to close: it cancels nothing and never answers pending.
export async function closeTasks(proposed, onDelayed = null) {
  if (!isTaskProposal(proposed)) {
    throw new TypeError("closeTasks requires 1 to 128 distinct task identities");
  }
  const tasks = freezeJson(proposed.map(({ task_id, session_id }) => ({ task_id, session_id })));
  const result = await dispatchAttempt(
    "close_tasks", Object.freeze({ tasks }), (value) => validateTasksCloseResult(value, tasks),
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.close_tasks.response_policy], true, onDelayed,
  );
  const closed = result.tasks.filter((task) => task.disposition === "closed");
  for (const { task_id } of closed) {
    const drain = taskDrains.get(task_id);
    if (drain !== undefined) stopTask(drain);
  }
  if (closed.length > 0) taskSettled?.();
  return result;
}

function submitStart(payload, command, timeoutMs, onDelayed = null) {
  const validateResult = (value) => (
    validateStartPlanResult(value)
    && (!["refresh_inventory", "start_inventory_integrity"].includes(command) || value.request_id !== payload.request_id)
    && (command === "plan_again" || (["start_comparison", "start_storage"].includes(command) && payload.session_id !== null)
      ? value.task_id !== payload.task_id
      : value.task_id === payload.task_id)
  );
  return dispatchAttempt(
    command, payload, validateResult, timeoutMs, true, onDelayed,
  ).catch((error) => {
    if (error instanceof OutcomeUnavailableError) throw new StartPlanUncertainError();
    throw error;
  });
}

async function inventoryRead(command, payload, validate) {
  const submit = () => dispatchAttempt(command, Object.freeze(payload), validate, PLAN_VIEW_TIMEOUT_MS);
  try { return await submit(); } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return submit();
}

const COMPARISON_COLUMNS = ["filename", "status", "a-size", "b-size", "a-modified", "b-modified"];
const COMPARISON_FILTERS = new Set(["differences", "only-a", "only-b"]);
const COMPARISON_STATES = ["same", "only-a", "only-b", "case", "case-differs", "differs", "unreadable", "type"];

const storageBytes = value => value === null || isScalar64(value);
const storageSort = (column, direction) => ["filename", "size", "modified", "contents"].includes(column)
  && ["ascending", "descending"].includes(direction);

function storageFolder(item) {
  return isNodeId(item.node_id) && isBoundedPath(item.name) && !/[\\/\0]/.test(item.name)
    && ![".", ".."].includes(item.name);
}

function storageTotals(value) {
  return typeof value.volume === "boolean" && typeof value.unread === "boolean"
    && storageBytes(value.size) && storageBytes(value.logical) && (value.size === null) === (value.logical === null)
    && (value.scanned === null || value.volume && value.size !== null && isScalar64(value.scanned)
      && BigInt(value.scanned) <= BigInt(value.size))
    && storageBytes(value.used)
    && (value.used === null ? value.capacity === null : value.volume
      && driveCounter(value.capacity) && value.capacity !== "0" && BigInt(value.used) <= BigInt(value.capacity));
}

function storageChart(view) {
  const {chart, crumbs, chart_root:root, siblings} = view;
  // Limit the DOM to one window's worth. StorageReview picks the density.
  if (!Array.isArray(chart) || !Array.isArray(siblings) || chart.length + siblings.length > 256) return false;
  if (siblings.length) {
    if (root || !crumbs.length) return false;
    const ids = new Set(crumbs.map(c => c.node_id));
    for (const link of siblings) {
      if (!isExactObject(link, ["node_id", "name", "size", "unread"]) || !storageFolder(link)
          || typeof link.unread !== "boolean"
          || !isScalar64(link.size) || link.size === "0" || ids.has(link.node_id)) return false;
      ids.add(link.node_id);
    }
    if (chart.some(block => ids.has(block?.node_id))) return false;
  }
  if (root !== null && (!isExactObject(root, ["size", "logical", "volume", "scanned", "used", "capacity", "unread"])
      || !storageTotals(root) || !crumbs.length || root.volume && crumbs.length > 2
      || root.size === null || root.size === "0")) return false;
  const size = (root ?? view).size;
  if (size === null || size === "0") return chart.length === 0;
  const parents = new Map([[null, {depth:-1, start:0n, next:0n, end:BigInt(size)}]]);
  for (const block of chart) {
    if (!isExactObject(block, ["node_id", "parent_id", "name", "depth", "offset", "size", "logical", "unread"])
        || typeof block.unread !== "boolean" || !isScalar64(block.offset) || !isScalar64(block.logical)
        || !isScalar64(block.size) || block.size === "0") return false;
    const parent = parents.get(block.parent_id);
    if (!parent || block.depth !== parent.depth + 1
        || BigInt(block.offset) !== parent.next) return false;
    const end = parent.next + BigInt(block.size);
    if (end > parent.end) return false;
    if (block.node_id === null) {
      if (block.name !== null || end !== parent.end || (block.depth && parent.next === parent.start)) return false;
    } else {
      if (!storageFolder(block) || parents.has(block.node_id)) return false;
      parents.set(block.node_id, {block, depth:block.depth, start:parent.next, next:parent.next, end});
    }
    parent.next = end;
  }
  if (root) {
    const focus = parents.get(crumbs.at(-1).node_id)?.block;
    if (!focus || focus.depth > 1 || focus.depth >= crumbs.length
        || root.volume && crumbs.length !== focus.depth + 1) return false;
    let parent = null;
    for (const crumb of crumbs.slice(-1 - focus.depth)) {
      const block = parents.get(crumb.node_id)?.block;
      if (!block || block.name !== crumb.name || block.parent_id !== parent) return false;
      parent = crumb.node_id;
    }
    if (focus.size !== view.size || focus.logical !== view.logical || focus.unread !== view.unread) return false;
  }
  return chart.length > 0 && [...parents.values()].every(p => p.next === p.start || p.next === p.end);
}

function storageSummary(value) {
  return isExactObject(value, ["view_revision", "sort_column", "sort_direction", "crumbs", "total", "files",
    "folders", "size", "logical", "volume", "scanned", "used", "capacity", "changed", "listing_error", "limited",
    "unread", "chart_root", "chart", "siblings", "trash_node_id", "link_error"])
    && [value.view_revision, value.total, value.files, value.folders].every(isNonnegativeInteger)
    && [value.changed, value.limited].every(v => typeof v === "boolean")
    && (value.listing_error === null || !value.changed && !value.limited
      && isOneOf(value.listing_error, ["unavailable", "unsupported-name", "incomplete", "timeout", "busy"]))
    && storageTotals(value) && (!value.volume || !value.crumbs?.length)
    && (value.link_error === null || value.volume && value.scanned === null
      && isOneOf(value.link_error, ["missing-id", "id-limit"]))
    && storageSort(value.sort_column, value.sort_direction)
    && (!value.limited || value.sort_column === "size" && value.sort_direction === "descending")
    && Array.isArray(value.crumbs) && value.crumbs.every(item => isExactObject(item, ["node_id", "name"])
      && storageFolder(item))
    && (value.trash_node_id === null || !value.crumbs.length && isNodeId(value.trash_node_id))
    && storageChart(value);
}

export function openStorageView(taskId) {
  requireTaskId(taskId, "openStorageView");
  return inventoryRead("open_storage_view", {task_id: taskId}, storageSummary);
}

export function updateStorageView(taskId, revision, view, focus) {
  requireTaskId(taskId, "updateStorageView");
  if (!isNonnegativeInteger(revision) || !(focus === null || isNodeId(focus))
      || !storageSort(view?.sortColumn, view?.sortDirection)) throw new TypeError("Invalid storage view");
  return dispatchAttempt("update_storage_view", Object.freeze({task_id: taskId, expected_revision: revision,
    sort_column: view.sortColumn, sort_direction: view.sortDirection, focus_node_id: focus}),
    storageSummary, PLAN_VIEW_TIMEOUT_MS, false);
}

function storageRow(row, index, total) {
  return isExactObject(row, ["node_id", "display", "depth", "is_container", "visible_index", "parent_visible_index",
    "first_child_visible_index", "position_in_set", "set_size", "expanded", "kind", "size", "logical", "modified", "files",
    "folders", "owned", "cloud", "unread"]) && isNodeId(row.node_id) && isBoundedPath(row.display)
    && row.depth === 0 && row.visible_index === index && row.position_in_set === index + 1 && row.set_size === total
    && row.parent_visible_index === null && row.first_child_visible_index === null && row.expanded === null
    && ["folder", "skipped", "file", "omitted"].includes(row.kind) && row.is_container === (row.kind === "folder")
    && (row.kind !== "skipped" || row.size === null && row.logical === null && row.unread)
    && storageBytes(row.size) && storageBytes(row.logical) && (row.modified === null || isScalar64(row.modified))
    && [row.files, row.folders].every(isNonnegativeInteger)
    && [row.owned, row.cloud, row.unread].every(v => typeof v === "boolean");
}

export function getStorageWindow(taskId, revision, offset, limit, anchor = null) {
  return browseWindow("get_storage_window", storageRow, taskId, revision, offset, limit, anchor);
}

function comparisonSummary(value) {
  return isExactObject(value, ["view_revision", "search_query", "filters", "sort_column", "sort_direction",
    "crumbs", "total", "differences", "unread", "large", "granularity_ns", "recorded"])
    && typeof value.recorded === "boolean"
    && [value.view_revision, value.total, value.differences].every(isNonnegativeInteger)
    && isScalar64(value.granularity_ns) && typeof value.unread === "boolean" && typeof value.large === "boolean"
    && Array.isArray(value.crumbs) && value.crumbs.every(item => isExactObject(item, ["node_id", "name"])
      && isNodeId(item.node_id) && isBoundedPath(item.name))
    && isTreeViewGesture({searchQuery: value.search_query, filters: value.filters, sortColumn: value.sort_column,
      sortDirection: value.sort_direction, collapseNodeId: null, collapsed: null}, COMPARISON_FILTERS, COMPARISON_COLUMNS);
}

function adoptionMaintenance(value) {
  return isExactObject(value, ["refused"]) && value.refused === "maintenance";
}

export function reviewAdoption(taskId, requestId, nodeId) {
  requireTaskId(taskId, "reviewAdoption");
  if (typeof requestId !== "string" || !ID_PATTERN.test(requestId)
      || !(nodeId === null || isNodeId(nodeId))) throw new TypeError("Invalid adoption scope");
  // Known before dispatch, even if the preview reply (and its commit token) is lost.
  const key = {task_id:taskId, request_id:requestId, review_id:mintId()};
  const promise = dispatchData("review_adoption", {...key, node_id:nodeId},
    value => adoptionMaintenance(value)
      || isExactObject(value, ["token", "a", "b", "a_to_b", "b_to_a", "disagreements", "empty_reason"])
      && typeof value.token === "string" && ID_PATTERN.test(value.token)
      && isBoundedPath(value.a) && isBoundedPath(value.b)
      && [value.a_to_b, value.b_to_a, value.disagreements].every(isNonnegativeInteger)
      && value.a_to_b + value.b_to_a + value.disagreements <= 150000
      && (value.a_to_b || value.b_to_a ? value.empty_reason === null
        : ["no-match", "stale", "missing", "present", "unusable", "mixed"].includes(value.empty_reason)), null);
  // Leaving a tab can race admission. A late reply can still retire its own selection.
  let dismissed = false;
  async function dismiss() {
    if (dismissed) return;
    try {
      const reply = await dispatchData("dismiss_adoption", key,
        value => isExactObject(value, ["dismissed"]) && typeof value.dismissed === "boolean", null);
      if (reply.dismissed) dismissed = true;
    } catch {}
  }
  return {promise, dismiss};
}

export function commitAdoption(taskId, requestId, token, direction, count) {
  requireTaskId(taskId, "commitAdoption");
  if (typeof requestId !== "string" || !ID_PATTERN.test(requestId) || typeof token !== "string"
      || !ID_PATTERN.test(token) || !["a-to-b", "b-to-a"].includes(direction)
      || !isNonnegativeInteger(count) || !count) throw new TypeError("Invalid adoption review");
  return dispatchData("commit_adoption", {task_id:taskId, request_id:requestId, token, direction},
    value => adoptionMaintenance(value)
      || isExactObject(value, ["adopted", "skipped", "recording", "refused"])
      && ["recorded", "partial", "not-recorded"].includes(value.recording)
      && [value.adopted, value.skipped].every(isNonnegativeInteger)
      && (["ledger-changed", "write-failed"].includes(value.refused) ? value.adopted === 0 && value.skipped === 0
        : value.refused === null && value.adopted + value.skipped === count), null);
}

export function comparisonBlocker(taskId, sessionId) {
  requireTaskId(taskId, "comparisonBlocker");
  if (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)) throw new TypeError("Invalid session");
  return inventoryRead("comparison_blocker", {task_id: taskId, session_id: sessionId},
    value => isExactObject(value, ["task_id"]) && (value.task_id === null ||
      typeof value.task_id === "string" && TASK_PATTERN.test(value.task_id) && value.task_id !== taskId));
}

export function openComparisonView(taskId) {
  requireTaskId(taskId, "openComparisonView");
  return inventoryRead("open_comparison_view", {task_id: taskId}, comparisonSummary);
}

export function updateComparisonView(taskId, revision, view, focus) {
  requireTaskId(taskId, "updateComparisonView");
  if (!isNonnegativeInteger(revision) || !(focus === null || isNodeId(focus))
      || !isTreeViewGesture(view, COMPARISON_FILTERS, COMPARISON_COLUMNS)) throw new TypeError("Invalid comparison");
  return dispatchAttempt("update_comparison_view", Object.freeze({task_id: taskId, expected_revision: revision,
    search_query: view.searchQuery, filters: Object.freeze([...view.filters]), sort_column: view.sortColumn,
    sort_direction: view.sortDirection, collapse_node_id: view.collapseNodeId, collapsed: view.collapsed,
    focus_node_id: focus}), comparisonSummary, PLAN_VIEW_TIMEOUT_MS, false);
}

function comparisonRow(row, index, total) {
  return isExactObject(row, ["node_id", "display", "depth", "is_container", "visible_index", "parent_visible_index",
    "first_child_visible_index", "position_in_set", "set_size", "expanded", "status", "differences", "items",
    "a_size", "b_size", "a_modified", "b_modified"]) && isNodeId(row.node_id) && isBoundedPath(row.display)
    && [row.depth, row.position_in_set, row.set_size, row.items, row.differences].every(isNonnegativeInteger)
    && row.position_in_set >= 1 && row.position_in_set <= row.set_size && row.visible_index === index && index < total
    && (row.parent_visible_index === null ? row.depth === 0
      : isNonnegativeInteger(row.parent_visible_index) && row.parent_visible_index < index)
    && (row.first_child_visible_index === null || row.first_child_visible_index === index + 1 && index + 1 < total)
    && typeof row.is_container === "boolean" && (row.expanded === null || typeof row.expanded === "boolean")
    && COMPARISON_STATES.includes(row.status)
    && [row.a_size, row.b_size, row.a_modified, row.b_modified].every(n => n === null || isScalar64(n));
}

export function getComparisonWindow(taskId, revision, offset, limit, anchor = null) {
  return browseWindow("get_comparison_window", comparisonRow, taskId, revision, offset, limit, anchor);
}

function browseWindow(command, validateRow, taskId, revision, offset, limit, anchor) {
  requireTaskId(taskId, command);
  if (![revision, offset, limit].every(isNonnegativeInteger) || limit < 1 || limit > 256
      || !(anchor === null || isNodeId(anchor))) throw new TypeError("Invalid Browse window");
  return inventoryRead(command, {task_id: taskId, expected_revision: revision,
    offset, limit, anchor_node_id: anchor}, value => isExactObject(value,
    ["view_revision", "offset", "total", "rows", "anchor_node_id", "anchor_visible_index"])
    && value.view_revision === revision && value.offset === offset && value.anchor_node_id === anchor
    && isNonnegativeInteger(value.total) && (value.anchor_visible_index === null || anchor !== null
      && isNonnegativeInteger(value.anchor_visible_index) && value.anchor_visible_index < value.total)
    && Array.isArray(value.rows) && value.rows.length === Math.max(0, Math.min(limit, value.total - offset))
    && value.rows.every((row, i) => validateRow(row, offset + i, value.total)));
}

export function getComparisonDetail(taskId, revision, nodeId) {
  requireTaskId(taskId, "getComparisonDetail");
  if (!isNonnegativeInteger(revision) || !isNodeId(nodeId)) throw new TypeError("Invalid comparison item");
  const side = item => item === null || (isExactObject(item, ["path", "kind", "size", "modified", "attributes", "evidence"])
    && (item.evidence === null || (item.kind === "file" && ["missing", "stale", "current", "adopted"].includes(item.evidence)))
    && isBoundedPath(item.path) && ["file", "folder", "unreadable"].includes(item.kind)
    && isNullableNonnegativeInteger(item.attributes) && [item.size, item.modified].every(n => n === null || isScalar64(n)));
  return inventoryRead("get_comparison_detail", {task_id: taskId, expected_revision: revision, node_id: nodeId},
    value => isExactObject(value, ["view_revision", "node_id", "status", "differences", "a", "b", "checksums"])
      && value.node_id === nodeId && value.view_revision === revision && isNonnegativeInteger(value.differences)
      && COMPARISON_STATES.includes(value.status) && side(value.a) && side(value.b)
      && ([value.a, value.b].every(item => ["current", "adopted"].includes(item?.evidence))
        ? ["agree", "differ"].includes(value.checksums) : value.checksums === null));
}

export function openInventoryView(taskId) {
  requireTaskId(taskId, "openInventoryView");
  return inventoryRead("open_inventory_view", {task_id: taskId},
    (value) => validateInventorySummary(value) && value.task_id === taskId);
}

export function refreshInventory(taskId, requestId, commandId, expectedRevision, nodeId = null, onDelayed = null) {
  requireTaskId(taskId, "refreshInventory");
  if (typeof requestId !== "string" || !ID_PATTERN.test(requestId)
      || typeof commandId !== "string" || !ID_PATTERN.test(commandId)
      || !isNonnegativeInteger(expectedRevision) || !(nodeId === null || isNodeId(nodeId))) {
    throw new TypeError("refreshInventory requires an exact current inventory gesture");
  }
  return submitStart(Object.freeze({task_id: taskId, request_id: requestId,
    command_id: commandId, expected_revision: expectedRevision, node_id: nodeId}),
  "refresh_inventory", INVENTORY_START_TIMEOUT_MS, onDelayed);
}

export function startInventoryIntegrity(taskId, requestId, commandId, expectedRevision, mode, acceptCurrentEvidence, onDelayed = null, scope = "selected") {
  requireTaskId(taskId, "startInventoryIntegrity");
  if (typeof requestId !== "string" || !ID_PATTERN.test(requestId)
      || typeof commandId !== "string" || !ID_PATTERN.test(commandId)
      || !isNonnegativeInteger(expectedRevision) || !["baseline", "verify", "rebaseline"].includes(mode)
      || typeof acceptCurrentEvidence !== "boolean" || (mode === "rebaseline" && !acceptCurrentEvidence)
      || !["selected", "copied"].includes(scope) || (scope === "copied" && mode !== "verify")) {
    throw new TypeError("startInventoryIntegrity requires a confirmed current selection");
  }
  return submitStart(Object.freeze({task_id: taskId, request_id: requestId, command_id: commandId,
    expected_revision: expectedRevision, mode, accept_current_evidence: acceptCurrentEvidence, scope}),
  "start_inventory_integrity", INVENTORY_START_TIMEOUT_MS, onDelayed);
}

export function controlIntegrity(taskId, sessionId, action, onDelayed = null) {
  requireTaskId(taskId, "controlIntegrity");
  const task = taskDrains.get(taskId);
  if (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)
      || !["pause", "resume", "cancel"].includes(action)
      || task === undefined || task.sessionId !== sessionId || task.stopped || task.suspended || task.recoveryPending || task.terminal) {
    throw new TypeError("controlIntegrity requires the current live integrity session");
  }
  return dispatchAttempt("control_integrity", Object.freeze({task_id: taskId, session_id: sessionId, action}),
    (value) => validateControlReceipt(value, sessionId), PLAN_VIEW_TIMEOUT_MS, false, onDelayed);
}

function changeInventoryVisibility(action, taskId, requestId, commandId, expectedRevision, nodeId, onDelayed) {
  requireTaskId(taskId, "inventory visibility");
  if (typeof requestId !== "string" || !ID_PATTERN.test(requestId)
      || typeof commandId !== "string" || !ID_PATTERN.test(commandId)
      || !isNonnegativeInteger(expectedRevision) || !(nodeId === null || isNodeId(nodeId))) {
    throw new TypeError("inventory visibility requires an exact current inventory gesture");
  }
  const validate = (value) => {
    const completed = value?.disposition === "completed";
    if (!isExactObject(value, ["task_id", "request_id", "action", "expected_revision", "total",
      "unresolved_count", "disposition", "check_unanswered",
      ...(completed ? ["applied", "noop", "stale", "conflict"] : [])])
        || typeof value.check_unanswered !== "boolean"
        || value.task_id !== taskId || value.request_id !== requestId
        || value.action !== action || value.expected_revision !== expectedRevision
        || !isNonnegativeInteger(value.total) || !isNonnegativeInteger(value.unresolved_count)) return false;
    return completed
      ? value.unresolved_count === 0
        && [value.applied, value.noop, value.stale, value.conflict].every(isNonnegativeInteger)
        && value.applied + value.noop + value.stale + value.conflict === value.total
      : ["failed", "ledger-replaced", "commit-unknown"].includes(value.disposition)
        && value.unresolved_count === value.total;
  };
  return dispatchAttempt(`${action === "acknowledge" ? "acknowledge" : "restore"}_inventory`,
    Object.freeze({task_id: taskId, request_id: requestId, command_id: commandId,
      expected_revision: expectedRevision, node_id: nodeId}), validate,
    INVENTORY_START_TIMEOUT_MS, true, onDelayed);
}

export function acknowledgeInventory(taskId, requestId, commandId, expectedRevision, nodeId = null, onDelayed = null) {
  return changeInventoryVisibility("acknowledge", taskId, requestId, commandId, expectedRevision, nodeId, onDelayed);
}

export function restoreInventory(taskId, requestId, commandId, expectedRevision, nodeId = null, onDelayed = null) {
  return changeInventoryVisibility("restore", taskId, requestId, commandId, expectedRevision, nodeId, onDelayed);
}

export function updateInventoryView(taskId, expectedRevision, view, onDelayed = null) {
  requireTaskId(taskId, "updateInventoryView");
  if (!isNonnegativeInteger(expectedRevision) || !isTreeViewGesture(view, INVENTORY_FILTERS)) {
    throw new TypeError("updateInventoryView requires an exact revision and gesture");
  }
  return dispatchAttempt("update_inventory_view", Object.freeze({
    task_id: taskId, expected_revision: expectedRevision, search_query: view.searchQuery,
    filters: Object.freeze([...view.filters]), sort_column: view.sortColumn,
    sort_direction: view.sortDirection, collapse_node_id: view.collapseNodeId, collapsed: view.collapsed,
  }), (value) => validateInventorySummary(value) && value.task_id === taskId,
  PLAN_VIEW_TIMEOUT_MS, false, onDelayed);
}

export function setInventorySelection(taskId, requestId, expectedRevision, nodeId, selected, onDelayed = null) {
  requireTaskId(taskId, "setInventorySelection");
  if (typeof requestId !== "string" || !ID_PATTERN.test(requestId)
      || !isNonnegativeInteger(expectedRevision) || !(nodeId === null || isNodeId(nodeId))
      || typeof selected !== "boolean") {
    throw new TypeError("setInventorySelection requires an exact inventory selection gesture");
  }
  return dispatchAttempt("set_inventory_selection", Object.freeze({task_id: taskId,
    request_id: requestId, expected_revision: expectedRevision, node_id: nodeId, selected}),
  (value) => validateInventorySummary(value) && value.task_id === taskId
    && (value.disposition === "conflict" || value.request_id === requestId),
  PLAN_VIEW_TIMEOUT_MS, false, onDelayed);
}

export function getInventoryWindow(taskId, expectedRevision, offset, limit, anchorNodeId = null) {
  requireTaskId(taskId, "getInventoryWindow");
  if (!isNonnegativeInteger(expectedRevision) || !isNonnegativeInteger(offset)
      || !Number.isInteger(limit) || limit < 1 || limit > 256
      || !(anchorNodeId === null || isNodeId(anchorNodeId))) {
    throw new TypeError("getInventoryWindow requires a bounded exact window");
  }
  const anchor = anchorNodeId === null ? {} : {anchor_node_id: anchorNodeId};
  return inventoryRead("get_inventory_window", {task_id: taskId, expected_revision: expectedRevision, offset, limit, ...anchor},
    (value) => validateInventoryWindow(value) && value.offset === offset
      && value.rows.length <= limit && (value.disposition === "conflict" || value.view_revision === expectedRevision)
      && (anchorNodeId === null ? !Object.prototype.hasOwnProperty.call(value, "anchor_node_id") : value.anchor_node_id === anchorNodeId));
}

export function mutateInventoryHighlight(taskId, expectedViewRevision, expectedHighlightRevision,
  gesture, nodeId = null, onDelayed = null) {
  return mutateRowHighlight("mutate_inventory_highlight", taskId, expectedViewRevision,
    expectedHighlightRevision, gesture, nodeId, validateInventorySummary, onDelayed);
}

export function setInventoryHighlightedSelection(taskId, requestId, expectedRevision,
  expectedHighlightRevision, selected, onDelayed = null) {
  requireTaskId(taskId, "setInventoryHighlightedSelection");
  if (typeof requestId !== "string" || !ID_PATTERN.test(requestId)
      || !isNonnegativeInteger(expectedRevision) || !isNonnegativeInteger(expectedHighlightRevision)
      || typeof selected !== "boolean") {
    throw new TypeError("setInventoryHighlightedSelection requires exact revisions and selection");
  }
  return dispatchAttempt("set_inventory_highlighted_selection", Object.freeze({task_id: taskId,
    request_id: requestId, expected_revision: expectedRevision,
    expected_highlight_revision: expectedHighlightRevision, selected}),
  (value) => validateInventorySummary(value) && value.task_id === taskId
    && (value.disposition === "conflict" || value.request_id === requestId),
  PLAN_VIEW_TIMEOUT_MS, false, onDelayed);
}

export function getInventoryDetail(taskId, expectedRevision, nodeId) {
  requireTaskId(taskId, "getInventoryDetail");
  if (!isNonnegativeInteger(expectedRevision) || !isNodeId(nodeId)) {
    throw new TypeError("getInventoryDetail requires an exact revision and node");
  }
  return inventoryRead("get_inventory_detail", {task_id: taskId, expected_revision: expectedRevision, node_id: nodeId},
    (value) => validateInventoryDetail(value) && value.node_id === nodeId
      && (value.disposition === "conflict" || value.view_revision === expectedRevision));
}

export async function openPlanView(taskId) {
  requireTaskId(taskId, "openPlanView");
  const payload = Object.freeze({ task_id: taskId });
  const submit = () => dispatchAttempt(
    "open_plan_view", payload, validatePlanViewSummary, PLAN_VIEW_TIMEOUT_MS,
  );
  try {
    return await submit();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return submit();
}

export function updatePlanView(taskId, expectedRevision, view, onDelayed = null) {
  requireTaskId(taskId, "updatePlanView");
  if (!isNonnegativeInteger(expectedRevision) || !isPlanViewGesture(view)) {
    throw new TypeError("updatePlanView requires an exact revision and gesture");
  }
  return dispatchAttempt(
    "update_plan_view",
    Object.freeze({
      task_id: taskId,
      expected_revision: expectedRevision,
      search_query: view.searchQuery,
      filters: Object.freeze([...view.filters]),
      sort_column: view.sortColumn,
      sort_direction: view.sortDirection,
      collapse_node_id: view.collapseNodeId,
      collapsed: view.collapsed,
    }),
    validatePlanViewSummary,
    PLAN_VIEW_TIMEOUT_MS, false, onDelayed,
  );
}

export async function getPlanWindow(taskId, expectedRevision, offset, limit) {
  requireTaskId(taskId, "getPlanWindow");
  if (!isNonnegativeInteger(expectedRevision) || !isNonnegativeInteger(offset)
      || !Number.isInteger(limit) || limit < 1 || limit > 256) {
    throw new TypeError("getPlanWindow requires a bounded exact window");
  }
  const payload = Object.freeze({
    task_id: taskId, expected_revision: expectedRevision, offset, limit,
  });
  const submit = () => dispatchAttempt(
    "get_plan_window", payload, validatePlanWindow, PLAN_VIEW_TIMEOUT_MS,
  );
  try {
    return await submit();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return submit();
}

export async function getExecutionDetail(
  taskId, operationId, expectedExecutionRevision,
) {
  requireTaskId(taskId, "getExecutionDetail");
  if (typeof operationId !== "string" || !ID_PATTERN.test(operationId)
      || !isNonnegativeInteger(expectedExecutionRevision)) {
    throw new TypeError("getExecutionDetail requires an operation and execution revision");
  }
  const payload = Object.freeze({
    task_id: taskId,
    operation_id: operationId,
    expected_execution_revision: expectedExecutionRevision,
  });
  const validateResult = (value) => (
    validateExecutionDetail(value) && value.operation_id === operationId
  );
  const submit = () => dispatchAttempt(
    "get_execution_detail", payload, validateResult, PLAN_VIEW_TIMEOUT_MS,
  );
  try {
    return await submit();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return submit();
}

export async function getPlanDetail(taskId, expectedRevision, nodeId) {
  requireTaskId(taskId, "getPlanDetail");
  if (!isNonnegativeInteger(expectedRevision) || !isNodeId(nodeId)) {
    throw new TypeError("getPlanDetail requires an exact revision and node");
  }
  const payload = Object.freeze({
    task_id: taskId, expected_revision: expectedRevision, node_id: nodeId,
  });
  const submit = () => dispatchAttempt(
    "get_plan_detail", payload,
    (value) => validatePlanDetail(value) && value.node_id === nodeId,
    PLAN_VIEW_TIMEOUT_MS,
  );
  try {
    return await submit();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return submit();
}

export function revealPlanMove(taskId, expectedRevision, nodeId, onDelayed = null) {
  requireTaskId(taskId, "revealPlanMove");
  if (!isNonnegativeInteger(expectedRevision) || !isNodeId(nodeId)) {
    throw new TypeError("revealPlanMove requires an exact revision and group node");
  }
  return dispatchAttempt("reveal_plan_move", Object.freeze({
    task_id: taskId, expected_revision: expectedRevision, node_id: nodeId,
  }), (value) => isExactObject(value, ["summary", "node_id", "index"])
    && validatePlanViewSummary(value.summary) && value.summary.task_id === taskId
    && (value.summary.disposition === "conflict"
      ? value.node_id === null && value.index === null
      : ["applied", "noop"].includes(value.summary.disposition)
        && isNodeId(value.node_id) && isNonnegativeInteger(value.index)
        && value.index < value.summary.visible_row_count),
  PLAN_VIEW_TIMEOUT_MS, false, onDelayed);
}

export async function getPlanAnchor(taskId, expectedRevision, nodeId) {
  requireTaskId(taskId, "getPlanAnchor");
  if (!isNonnegativeInteger(expectedRevision) || !isNodeId(nodeId)) {
    throw new TypeError("getPlanAnchor requires an exact revision and node");
  }
  const payload = Object.freeze({
    task_id: taskId, expected_revision: expectedRevision, node_id: nodeId,
  });
  const submit = () => dispatchAttempt(
    "get_plan_anchor", payload, validatePlanAnchor, PLAN_VIEW_TIMEOUT_MS,
  );
  try {
    return await submit();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return submit();
}

export class OutcomeUnavailableError extends BridgeTransportError {
  constructor() {
    super("The original action outcome cannot be confirmed. Close and reopen NamiSync to review its current state.");
    this.name = "OutcomeUnavailableError";
  }
}

export async function getInventoryItemAnchor(taskId, sessionId, expectedRevision, itemId) {
  requireTaskId(taskId, "getInventoryItemAnchor");
  if (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)
      || !isNonnegativeInteger(expectedRevision) || !isBoundedV5Text(itemId, true)) {
    throw new TypeError("getInventoryItemAnchor requires exact session, revision, and item identities");
  }
  const payload = Object.freeze({task_id: taskId, session_id: sessionId,
    expected_revision: expectedRevision, item_id: itemId});
  const submit = () => dispatchAttempt("get_inventory_anchor", payload, validatePlanAnchor, PLAN_VIEW_TIMEOUT_MS);
  try { return await submit(); }
  catch (error) { if (!(error instanceof BridgeTransportError)) throw error; }
  return submit();
}

export async function getPlanOperationAnchor(
  taskId, sessionId, expectedRevision, operationId,
) {
  requireTaskId(taskId, "getPlanOperationAnchor");
  if (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)
      || !isNonnegativeInteger(expectedRevision)
      || typeof operationId !== "string" || !ID_PATTERN.test(operationId)) {
    throw new TypeError(
      "getPlanOperationAnchor requires exact session, revision, and operation identities",
    );
  }
  const payload = Object.freeze({
    task_id: taskId,
    session_id: sessionId,
    expected_revision: expectedRevision,
    operation_id: operationId,
  });
  const submit = () => dispatchAttempt(
    "get_plan_anchor", payload, validatePlanAnchor, PLAN_VIEW_TIMEOUT_MS,
  );
  try {
    return await submit();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return submit();
}

export function mutatePlanSelection(
  taskId, expectedViewRevision, expectedSelectionRevision, nodeId, selected,
  onDelayed = null,
) {
  requireTaskId(taskId, "mutatePlanSelection");
  if (!isNonnegativeInteger(expectedViewRevision)
      || !isNonnegativeInteger(expectedSelectionRevision) || !isNodeId(nodeId)
      || typeof selected !== "boolean") {
    throw new TypeError("mutatePlanSelection requires exact view and selection revisions");
  }
  const payload = Object.freeze({
    task_id: taskId,
    command_id: mintId(),
    expected_view_revision: expectedViewRevision,
    expected_selection_revision: expectedSelectionRevision,
    node_id: nodeId,
    selected,
  });
  return dispatchAttempt(
    "mutate_plan_selection", payload, validatePlanViewSummary,
    PLAN_VIEW_TIMEOUT_MS, false, onDelayed,
  );
}

export function mutatePlanScope(
  taskId, expectedViewRevision, expectedSelectionRevision, selected,
  onDelayed = null,
) {
  requireTaskId(taskId, "mutatePlanScope");
  if (!isNonnegativeInteger(expectedViewRevision)
      || !isNonnegativeInteger(expectedSelectionRevision)
      || typeof selected !== "boolean") {
    throw new TypeError("mutatePlanScope requires exact view and selection revisions");
  }
  const payload = Object.freeze({
    task_id: taskId,
    command_id: mintId(),
    expected_view_revision: expectedViewRevision,
    expected_selection_revision: expectedSelectionRevision,
    selected,
  });
  return dispatchAttempt(
    "mutate_plan_scope", payload, validatePlanViewSummary,
    PLAN_VIEW_TIMEOUT_MS, false, onDelayed,
  );
}

export function mutatePlanHighlight(
  taskId, expectedViewRevision, expectedHighlightRevision, gesture, nodeId = null,
  onDelayed = null,
) {
  return mutateRowHighlight("mutate_plan_highlight", taskId, expectedViewRevision,
    expectedHighlightRevision, gesture, nodeId, validatePlanViewSummary, onDelayed);
}

function mutateRowHighlight(command, taskId, expectedViewRevision, expectedHighlightRevision,
  gesture, nodeId, validate, onDelayed) {
  requireTaskId(taskId, command);
  const endpoints = new Set(["replace", "toggle", "extend", "add-range"]);
  if (!isNonnegativeInteger(expectedViewRevision)
      || !isNonnegativeInteger(expectedHighlightRevision)
      || !(endpoints.has(gesture) || gesture === "clear")
      || (endpoints.has(gesture) ? !isNodeId(nodeId) : nodeId !== null)) {
    throw new TypeError("mutatePlanHighlight requires exact revisions and gesture");
  }
  return dispatchAttempt(
    command,
    Object.freeze({
      task_id: taskId,
      expected_view_revision: expectedViewRevision,
      expected_highlight_revision: expectedHighlightRevision,
      gesture,
      node_id: nodeId,
    }),
    (value) => validate(value) && value.task_id === taskId,
    PLAN_VIEW_TIMEOUT_MS, false, onDelayed,
  );
}

export function mutatePlanHighlightedSelection(
  taskId, expectedViewRevision, expectedHighlightRevision,
  expectedSelectionRevision, selected, onDelayed = null,
) {
  requireTaskId(taskId, "mutatePlanHighlightedSelection");
  if (!isNonnegativeInteger(expectedViewRevision)
      || !isNonnegativeInteger(expectedHighlightRevision)
      || !isNonnegativeInteger(expectedSelectionRevision)
      || typeof selected !== "boolean") {
    throw new TypeError(
      "mutatePlanHighlightedSelection requires exact revisions and selection",
    );
  }
  const payload = Object.freeze({
    task_id: taskId,
    command_id: mintId(),
    expected_view_revision: expectedViewRevision,
    expected_highlight_revision: expectedHighlightRevision,
    expected_selection_revision: expectedSelectionRevision,
    selected,
  });
  return dispatchAttempt(
    "mutate_plan_highlighted_selection", payload, validatePlanViewSummary,
    PLAN_VIEW_TIMEOUT_MS, false, onDelayed,
  );
}

export function startExecution(taskId, requestId, expectedRevision, destructiveAcknowledged = false, onDelayed = null) {
  requireTaskId(taskId, "startExecution");
  if (typeof requestId !== "string" || !ID_PATTERN.test(requestId)
      || !isNonnegativeInteger(expectedRevision)
      || typeof destructiveAcknowledged !== "boolean") {
    throw new TypeError("startExecution requires exact review commitment");
  }
  const payload = Object.freeze({
    task_id: taskId,
    request_id: requestId,
    command_id: mintId(),
    expected_revision: expectedRevision,
    destructive_acknowledged: destructiveAcknowledged,
  });
  return dispatchAttempt(
    "start_execution", payload, validateExecutionAdmission,
    EXECUTION_START_TIMEOUT_MS, true, onDelayed,
  ).catch((error) => {
    if (error instanceof OutcomeUnavailableError) throw new StartPlanUncertainError();
    throw error;
  });
}

export function openSavedTask(taskId, sessionId) {
  requireTaskId(taskId, "openSavedTask");
  if (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)) throw new TypeError("invalid saved session");
  return dispatchAttempt("open_saved_task", Object.freeze({task_id: taskId, session_id: sessionId}),
    value => isExactObject(value, ["session_id"]) && value.session_id === sessionId,
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.open_saved_task.response_policy], true);
}

export function controlExecution(taskId, sessionId, action, onDelayed = null) {
  requireTaskId(taskId, "controlExecution");
  const task = taskDrains.get(taskId);
  if (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)
      || !["pause", "resume", "cancel"].includes(action)
      || task === undefined || task.sessionId !== sessionId
      || task.stopped || task.suspended || task.recoveryPending || task.terminal) {
    throw new TypeError("controlExecution requires the current live execution");
  }
  return dispatchAttempt(
    "control_execution",
    Object.freeze({ task_id: taskId, session_id: sessionId, action }),
    (value) => validateControlReceipt(value, sessionId),
    PLAN_VIEW_TIMEOUT_MS, false, onDelayed,
  );
}

// The host decides whether the session can still stop: one that ended or was
// released answers a receipt that is not accepted.
export function cancelTaskSession(taskId, sessionId, onDelayed = null) {
  requireTaskId(taskId, "cancelTaskSession");
  if (typeof sessionId !== "string" || !ID_PATTERN.test(sessionId)) {
    throw new TypeError("cancelTaskSession requires a session id");
  }
  return dispatchAttempt(
    "cancel_task_session",
    Object.freeze({ task_id: taskId, session_id: sessionId }),
    (value) => validateControlReceipt(value, sessionId),
    PLAN_VIEW_TIMEOUT_MS, false, onDelayed,
  );
}

export function controlAllTasks(action, onDelayed = null) {
  if (!["pause", "resume", "cancel"].includes(action)) {
    throw new TypeError("controlAllTasks requires pause, resume or cancel");
  }
  return dispatchAttempt(
    "control_all_tasks",
    Object.freeze({ action }),
    (value) => validateBulkControlCounts(value, action),
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.control_all_tasks.response_policy],
    true, onDelayed,
  );
}

export function admitLocation(purpose, value, onDelayed = null) {
  if (!isLocationPurpose(purpose)) {
    throw new TypeError("admitLocation requires a valid purpose");
  }
  let payload;
  if (isLocationCandidate(value)) {
    payload = Object.freeze({ purpose, candidate: freezeJson(value) });
  } else if (isLocationContinuation(value)) {
    payload = Object.freeze({
      purpose,
      continuation_id: value.continuation_id,
      mount_index: value.mount_index,
    });
  } else {
    throw new TypeError("admitLocation requires a candidate or continuation choice");
  }
  return dispatchAttempt(
    "admit_location",
    payload,
    (result) => validateLocationChoice(result) && result.purpose === purpose,
    LOCATION_ADMIT_TIMEOUT_MS, false, onDelayed,
  );
}

export async function readSetup(taskId = null) {
  if (taskId !== null && (typeof taskId !== "string" || !TASK_PATTERN.test(taskId))) {
    throw new TypeError("readSetup requires a task id or null");
  }
  const payload = Object.freeze({ task_id: taskId });
  const validateResult = (value) => (
    validateSetupReadResult(value) && value.task_id === taskId
  );
  try {
    return await dispatchAttempt("read_setup", payload, validateResult, SETUP_READ_TIMEOUT_MS);
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return dispatchAttempt("read_setup", payload, validateResult, SETUP_READ_TIMEOUT_MS);
}

// A started task's Setup with its folders found and admitted afresh (M2-B9a).
// Not replayed, as applyPreset is not: it looks through the mounts and admits
// folders natively, with no deadline.
export function editSetup(taskId, onDelayed = null) {
  if (typeof taskId !== "string" || !TASK_PATTERN.test(taskId)) throw new TypeError("editSetup requires a task id");
  return dispatchAttempt("edit_setup", Object.freeze({ task_id: taskId }),
    (value) => validateSetupDraft(value) && value.task_id === taskId,
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.edit_setup.response_policy], false, onDelayed);
}

export async function prepareSetup(options) {
  if (!isSetupOptions(options)) {
    throw new TypeError("prepareSetup requires complete Setup options");
  }
  const payload = Object.freeze({ options: freezeJson(options) });
  try {
    return await dispatchAttempt("prepare_setup", payload, validateSetupOptions, SETUP_PREPARE_TIMEOUT_MS);
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return dispatchAttempt("prepare_setup", payload, validateSetupOptions, SETUP_PREPARE_TIMEOUT_MS);
}

export function readVolumes(refresh) {
  if (typeof refresh !== "boolean") throw new TypeError("refresh must be a boolean");
  return dispatchAttempt("read_volumes", { refresh }, validateVolumes,
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.read_volumes.response_policy]);
}

function driveCounter(value) {
  return typeof value === "string" && /^(0|[1-9]\d{0,19})$/.test(value)
    && BigInt(value) <= 18446744073709551615n;
}

function validateVolumes(rows) {
  const letters = new Set();
  return Array.isArray(rows) && rows.length <= 26 && rows.every((entry) => listedRow(entry, row => {
    if (typeof row?.letter !== "string" || !/^[A-Z]$/.test(row.letter) || letters.has(row.letter)) return false;
    letters.add(row.letter);
    if (["reading", "late", "unknown"].includes(row.state)) return isExactObject(row, ["letter", "state"]);
    return isExactObject(row, ["letter", "state", "label", "filesystem", "medium", "connection", "free", "total"])
      && ["ready", "no-disc", "not-ready"].includes(row.state)
      && [row.label, row.filesystem].every(value => value === null || isPresetVolumeText(value, 260))
      && (row.medium === null || isOneOf(row.medium, ["removable", "network", "optical", "RAM disk", "SSD", "HDD"]))
      && (row.connection === null || isOneOf(row.connection, ["USB", "SAS", "SATA", "virtual", "NVMe"]))
      && ((row.free === null && row.total === null) || (row.state === "ready"
        && driveCounter(row.free) && driveCounter(row.total) && row.total !== "0" && BigInt(row.free) <= BigInt(row.total)));
  }));
}

export function probeRecentPairs() {
  return dispatchAttempt(
    "probe_recent_pairs", {}, validateRecentPairProbe,
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.probe_recent_pairs.response_policy], true,
  );
}

function validateRecentPairProbe(value) {
  const states = new Set([
    "resolved", "invalid_path", "missing", "not_directory", "reparse",
    "placeholder", "remote", "unsupported_volume", "offline", "ambiguous",
    "unavailable", "changed",
  ]);
  return isExactObject(value, ["ledger_instance", "pairs"]) && isLedgerInstance(value.ledger_instance)
    && Array.isArray(value.pairs) && value.pairs.length <= 5
    && value.pairs.every((pair) => isExactObject(pair, [
      "mapping_id", "source_id", "target_id", "source_state", "target_state",
    ]) && isLocationId(pair.mapping_id) && isLocationId(pair.source_id)
      && isLocationId(pair.target_id) && pair.source_id !== pair.target_id
      && states.has(pair.source_state) && states.has(pair.target_state))
    && new Set(value.pairs.map((pair) => pair.mapping_id)).size === value.pairs.length;
}

// Presets (M2-B13a). No preset command is replayed: a change whose outcome is
// uncertain rejects, and its caller reconciles by reading the presets again.
export async function readPresets() {
  const read = () => dispatchAttempt("read_presets", Object.freeze({}), validatePresetsRead,
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.read_presets.response_policy]);
  try {
    return await read();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) throw error;
  }
  return read();
}

export function probePresets() {
  return dispatchAttempt(
    "probe_presets", Object.freeze({}), validatePresetProbe,
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.probe_presets.response_policy], true,
  );
}

export function applyPreset(name, onDelayed = null) {
  if (!isPresetIngressName(name)) throw new TypeError("applyPreset requires a preset name");
  return dispatchAttempt(
    "apply_preset", Object.freeze({ name }), validatePresetApplication,
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.apply_preset.response_policy], false, onDelayed,
  );
}

export function saveSyncPreset(name, sourceId, targetId, options, onDelayed = null) {
  if (
    !isPresetIngressName(name) ||
    typeof sourceId !== "string" || !SLOT_PATTERN.test(sourceId) ||
    typeof targetId !== "string" || !SLOT_PATTERN.test(targetId) ||
    !isSetupOptions(options)
  ) {
    throw new TypeError("saveSyncPreset requires a name, choices, and complete options");
  }
  return changePresets("save_preset", Object.freeze({
    name, kind: "sync", source_id: sourceId, target_id: targetId, options: freezeJson(options),
  }), "saved", name, onDelayed);
}

export function saveInventoryPreset(name, rootId, onDelayed = null) {
  if (!isPresetIngressName(name) || typeof rootId !== "string" || !SLOT_PATTERN.test(rootId)) {
    throw new TypeError("saveInventoryPreset requires a name and inventory choice");
  }
  return changePresets("save_preset", Object.freeze({ name, kind: "inventory", root_id: rootId }),
    "saved", name, onDelayed);
}

export function renamePreset(name, newName, onDelayed = null) {
  if (!isPresetIngressName(name) || !isPresetIngressName(newName)) {
    throw new TypeError("renamePreset requires two preset names");
  }
  return changePresets("rename_preset", Object.freeze({ name, new_name: newName }),
    "renamed", newName, onDelayed);
}

export function deletePreset(name, onDelayed = null) {
  if (!isPresetIngressName(name)) throw new TypeError("deletePreset requires a preset name");
  return changePresets("delete_preset", Object.freeze({ name }), "deleted", null, onDelayed);
}

export function reorderPresets(kind, names, fromIndex, toIndex, onDelayed = null) {
  if (
    (kind !== "sync" && kind !== "inventory") ||
    !Array.isArray(names) || names.length < 2 || names.length > PRESETS_LIMIT ||
    !Number.isInteger(fromIndex) || fromIndex < 0 || fromIndex >= names.length ||
    !Number.isInteger(toIndex) || toIndex < 0 || toIndex >= names.length || fromIndex === toIndex
  ) {
    throw new TypeError("reorderPresets requires an ordered list and two distinct indices");
  }
  const order = Object.freeze([...names]);
  if (!order.every(isPresetIngressName)) throw new TypeError("Invalid preset name");
  return changePresets("reorder_presets", Object.freeze({
    kind, names: order, from_index: fromIndex, to_index: toIndex,
  }), "reordered", null, onDelayed);
}

export function recoverPresets(onDelayed = null) {
  return changePresets("recover_presets", Object.freeze({}), "set-aside", null, onDelayed);
}

function changePresets(command, payload, done, name, onDelayed) {
  return dispatchAttempt(
    command, payload, (value) => validatePresetChange(value, done, name),
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT[command].response_policy], true, onDelayed,
  );
}

function validatePresetsRead(value) {
  return isExactObject(value, ["state", "presets"])
    && validatePresetListing(value, row => listedRow(row, validatePresetSummary));
}

function validatePresetProbe(value) {
  return isExactObject(value, ["state", "presets"])
    && validatePresetListing(value, validatePresetAvailability);
}

// Only a ready file lists presets, at most 32, each name once.
function validatePresetListing(value, validateItem) {
  return isOneOf(value.state, PRESETS_STATES) && Array.isArray(value.presets)
    && value.presets.length <= PRESETS_LIMIT
    && (value.state === "ready" || value.presets.length === 0)
    && value.presets.every(validateItem)
    && new Set(value.presets.map((item) => item.name)).size === value.presets.length;
}

function isPresetFoldersKey(value) {
  return typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
}

function isPresetVolumeText(value, limit) {
  return typeof value === "string" && value.length > 0 && value.length <= limit
    && !value.includes("\0") && isValidUnicode(value);
}

function validatePresetSummary(value) {
  if (!isExactObject(value, ["name", "folders_key", "kind", "source", "target", "root", "flags",
      "source_serial", "target_serial", "root_serial"])
      || !isPresetName(value.name) || !isPresetFoldersKey(value.folders_key)) return false;
  if (value.kind === "sync") {
    return isPresetPath(value.source) && isPresetPath(value.target) && value.root === null
      && isPresetVolumeText(value.source_serial, 260) && isPresetVolumeText(value.target_serial, 260)
      && value.root_serial === null
      && isPresetFlags(value.flags);
  }
  return value.kind === "inventory" && value.source === null && value.target === null
    && value.source_serial === null && value.target_serial === null && isPresetVolumeText(value.root_serial, 260)
    && isPresetPath(value.root) && value.flags === null;
}

// A sync preset's option switches (Setup's keys, preservation flattened) and
// how many filters it has; never the filters' text.
function isPresetFlags(value) {
  return isExactObject(value, ["deletion_policy", "trash_on_update", "preserve_created", "preserve_acl", "propagate_source_casing", "verify_after_execute", "filter_count"])
    && ["trash", "additive"].includes(value.deletion_policy)
    && typeof value.trash_on_update === "boolean"
    && typeof value.preserve_created === "boolean"
    && typeof value.preserve_acl === "boolean"
    && typeof value.propagate_source_casing === "boolean"
    && typeof value.verify_after_execute === "boolean"
    && Number.isInteger(value.filter_count) && value.filter_count >= 0 && value.filter_count <= 64;
}

function validatePresetAvailability(value) {
  if (!isExactObject(value, ["name", "folders_key", "source_state", "target_state", "root_state",
      "source_label", "target_label", "root_label"])
      || !isPresetName(value.name) || !isPresetFoldersKey(value.folders_key)) return false;
  for (const role of ["source", "target", "root"]) {
    const label = value[role + "_label"];
    if (label !== null && (!["resolved", "missing", "unavailable"].includes(value[role + "_state"])
        || !isPresetVolumeText(label, 64))) return false;
  }
  if (value.root_state === null) {
    return isOneOf(value.source_state, LOCATION_STATES)
      && isOneOf(value.target_state, LOCATION_STATES);
  }
  return value.source_state === null && value.target_state === null
    && isOneOf(value.root_state, LOCATION_STATES);
}

// A fresh admission per location: a slot only when resolved, never a continuation.
function isSavedChoice(value, purpose) {
  return validateLocationChoice(value) && value.purpose === purpose && value.continuation_id === null;
}

function validatePresetApplication(value) {
  if (!isExactObject(value, ["disposition", "reason", "preset", "source", "target", "root", "options"])) {
    return false;
  }
  if (value.disposition === "refused") {
    return isOneOf(value.reason, PRESET_REFUSALS) && value.preset === null
      && value.source === null && value.target === null && value.root === null
      && value.options === null;
  }
  if (value.disposition !== "applied" || value.reason !== null
      || !validatePresetSummary(value.preset)) return false;
  if (value.preset.kind === "sync") {
    return isSavedChoice(value.source, "source") && isSavedChoice(value.target, "target")
      && value.root === null && isSetupOptions(value.options);
  }
  return value.source === null && value.target === null && isSavedChoice(value.root, "inventory")
    && value.options === null;
}

// Every folder has text to show, found or not: the path the task started on stands in.
function validateSetupDraft(value) {
  if (!isExactObject(value, ["task_id", "task_kind", "source", "target", "root", "options"])) return false;
  const choice = (item, purpose) => isSavedChoice(item, purpose) && item.display !== null;
  if (value.task_kind === "sync-plan") {
    return choice(value.source, "source") && choice(value.target, "target")
      && value.root === null && isSetupOptions(value.options);
  }
  return value.task_kind === "inventory" && value.source === null && value.target === null
    && choice(value.root, "inventory") && value.options === null;
}

// A change names the preset only as saved or renamed, and a recovery's
// set-aside file only when it set one aside; a refusal carries its reason.
function validatePresetChange(value, done, name) {
  if (!isExactObject(value, ["disposition", "reason", "name", "set_aside"])) return false;
  if (value.disposition === "refused") {
    return isOneOf(value.reason, PRESET_REFUSALS) && value.name === null
      && value.set_aside === null;
  }
  return value.disposition === done && value.reason === null && value.name === name
    && (done === "set-aside" ? isPresetSetAside(value.set_aside) : value.set_aside === null);
}

function isPresetIngressName(value) {
  return typeof value === "string" && value.length <= PRESET_NAME_INGRESS_UNITS
    && isValidUnicode(value);
}

function isPresetName(value) {
  if (typeof value !== "string" || !isValidUnicode(value) || /\p{Cc}/u.test(value)) return false;
  const characters = [...value].length;
  return characters >= 1 && characters <= PRESET_NAME_CHARACTERS;
}

// A saved volume-relative path: "" for a volume root, never a drive.
function isPresetPath(value) {
  return typeof value === "string" && value.length <= PRESET_PATH_UNITS
    && isValidUnicode(value) && !/[\u0000-\u001f\/:]/.test(value)
    && (value === "" || value.split("\\").every(
      (part) => part !== "" && part !== "." && part !== ".."));
}

function isPresetSetAside(value) {
  return isBoundedPath(value) && !/[\\/:]/.test(value)
    && /\.damaged-[0-9]{8}T[0-9]{6}Z(?:-[0-9]{1,3})?$/.test(value);
}

// History reads (M2-B6), read-only. Each reply says in band what History
// holds now; "unreadable" carries only a bounded reason. A run list or run
// summary can take seconds on a large History: no deadline, a delayed notice.
// The filter keeps runs of any selected kind, started at or after since and before
// until (UTC instants), each null for no bound.
export function listHistoryRuns({ activityKind = null, since = null, until = null } = {}, after = null,
  onDelayed = null) {
  const multiple = Array.isArray(activityKind);
  if (!(activityKind === null || isOneOf(activityKind, HISTORY_ACTIVITY_KINDS)
      || (multiple && activityKind.length >= 2 && activityKind.length <= HISTORY_ACTIVITY_KINDS.length
        && new Set(activityKind).size === activityKind.length
        && [...activityKind].every((kind) => isOneOf(kind, HISTORY_ACTIVITY_KINDS))))
      || !(since === null || isHistoryInstant(since)) || !(until === null || isHistoryInstant(until))
      || (since !== null && until !== null && Date.parse(since) >= Date.parse(until))
      || !(after === null || isHistoryCursor(after))) {
    throw new TypeError("listHistoryRuns requires valid activity kinds, a range of UTC instants and a cursor, each or null");
  }
  if (multiple) activityKind = Object.freeze([...activityKind]);
  return dispatchAttempt(
    "list_history_runs", Object.freeze({ activity_kind: activityKind, since, until, after }),
    (value) => validateHistoryReply(value, "page", ["listed", "cursor-invalid"],
      (page) => validateHistoryRunPage(page, activityKind, since, until)),
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.list_history_runs.response_policy], false, onDelayed,
  );
}

export function readHistoryRun(runToken, onDelayed = null) {
  if (!isHistoryRunToken(runToken)) throw new TypeError("readHistoryRun requires a run token");
  return dispatchAttempt(
    "read_history_run", Object.freeze({ run_token: runToken }),
    (value) => validateHistoryReply(value, "run", ["found", "unknown-run"],
      (run) => validateHistoryRunSummary(run) && run.run_token === runToken),
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.read_history_run.response_policy], false, onDelayed,
  );
}

// A traversal's first page omits throughOrder and removedCount and captures
// them; later pages echo both. A watermark History no longer has, or a prune or
// restore that renumbered the items, ends as "run-changed". A page waits behind
// any other History read: no deadline or retry, a notice.
export function readHistoryItems(
  runToken, afterOrder = 0, throughOrder = null, removedCount = null, onDelayed = null,
) {
  if (!isHistoryRunToken(runToken) || !isNonnegativeInteger(afterOrder)
      || (throughOrder === null ? afterOrder !== 0 || removedCount !== null
        : !isNonnegativeInteger(throughOrder) || afterOrder > throughOrder
          || !isNonnegativeInteger(removedCount))) {
    throw new TypeError("readHistoryItems requires a run token and a place in its items");
  }
  const payload = Object.freeze({
    run_token: runToken, after_order: afterOrder, through_order: throughOrder,
    removed_item_count: removedCount,
  });
  const states = throughOrder === null ? ["listed", "unknown-run"] : ["listed", "run-changed"];
  return dispatchAttempt(
    "read_history_items", payload,
    (value) => validateHistoryReply(value, "page", states,
      (page) => validateHistoryItemPage(page, runToken, afterOrder, throughOrder, removedCount)),
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT.read_history_items.response_policy], false, onDelayed,
  );
}

// Saves a run's note, or removes it with blank text, unless the stored note is
// no longer expectedNote, the one the editor loaded (null: none). The store
// judges the text; only text the desktop would refuse at ingress throws here,
// before anything is sent. A lost reply is not sent again by itself, but the
// user can repeat it: a note already stored is answered "saved".
export function saveHistoryNote(runToken, expectedNote, note, onDelayed = null) {
  if (!isHistoryRunToken(runToken) || ![expectedNote, note].every((text) => text === null
      || (typeof text === "string" && text.length <= HISTORY_NOTE_INGRESS_UNITS && isValidUnicode(text)))) {
    throw new TypeError("saveHistoryNote requires a run token and two bounded notes, each text or null");
  }
  return dispatchData("save_history_note", { run_token: runToken, expected_note: expectedNote, note },
    validateNoteSave, onDelayed);
}

function validateNoteSave(value) {
  if (!isExactObject(value, ["state", "note", "reason", "direction"])) return false;
  if (value.state === "saved" || value.state === "changed") {
    return (value.note === null || isHistoryNote(value.note)) && value.reason === null && value.direction === null;
  }
  if (value.note !== null) return false;
  if (value.state === "unknown-run") return value.reason === null && value.direction === null;
  return value.state === "refused" && (value.reason === "note-invalid" ? value.direction === null
    : isOneOf(value.reason, ["history-in-use", "history-unavailable"]) && isHistoryText(value.direction, 1024));
}

// The first state carries the value; the others and "unreadable" carry null.
function validateHistoryReply(value, field, states, validateValue) {
  if (!isExactObject(value, ["state", "reason", field])) return false;
  if (value.state === "unreadable") {
    return isOneOf(value.reason, HISTORY_UNREADABLE_REASONS) && value[field] === null;
  }
  if (value.reason !== null || !isOneOf(value.state, states)) return false;
  return value.state === states[0] ? validateValue(value[field]) : value[field] === null;
}

function isHistoryRunToken(value) {
  return typeof value === "string" && ID_PATTERN.test(value);
}

function isHistoryCursor(value) {
  return typeof value === "string" && HISTORY_CURSOR_PATTERN.test(value);
}

// Only what toISOString() writes back: no day the calendar lacks, no 24:00, no year 0.
function isHistoryInstant(value) {
  if (typeof value !== "string" || !HISTORY_INSTANT_PATTERN.test(value) || value.startsWith("0000")) return false;
  // A month or day V8 cannot parse (13, 32) is an invalid Date, whose toISOString() throws.
  const instant = new Date(value);
  return !Number.isNaN(instant.getTime()) && instant.toISOString() === value;
}

// History's own inert text: nonempty, valid Unicode, at most `units` UTF-16 units.
function isHistoryText(value, units) {
  return typeof value === "string" && value.length > 0 && value.length <= units
    && isValidUnicode(value);
}

// A stored note: one line, bounded in characters. What counts as an edge space is
// the store's rule alone, since trim() does not strip what Python's does.
function isHistoryNote(value) {
  return isHistoryText(value, HISTORY_NOTE_CHARACTERS * 2) && !/\p{Cc}/u.test(value)
    && [...value].length <= HISTORY_NOTE_CHARACTERS;
}

// A cursor follows only a full page; every run once, of the kind asked for and
// started inside the range asked for. A stored time's microseconds truncate to
// the millisecond, and the bounds have none, so the comparison is exact.
function validateHistoryRunPage(value, activityKind, since = null, until = null) {
  const inRange = (run) => {
    const started = Date.parse(run.started_at ?? run.created_at);
    return (since === null || started >= Date.parse(since)) && (until === null || started < Date.parse(until));
  };
  return isExactObject(value, ["runs", "next_cursor"]) && Array.isArray(value.runs)
    && value.runs.length <= HISTORY_RUN_PAGE_SIZE
    && value.runs.every((run) => validateHistoryRunSummary(run)
      && run.earlier_related_run === null && run.later_related_run === null
      && (activityKind === null || (Array.isArray(activityKind)
        ? activityKind.includes(run.activity_kind) : run.activity_kind === activityKind)) && inRange(run))
    && new Set(value.runs.map((run) => run.run_token)).size === value.runs.length
    && (value.next_cursor === null
      || (isHistoryCursor(value.next_cursor) && value.runs.length === HISTORY_RUN_PAGE_SIZE));
}

// A finalized run has every terminal field and History holds all of it only
// with a healthy audit; an unfinished one has none and holds what it holds.
function validateHistoryRunSummary(value) {
  if (!isExactObject(value, [
    "run_token", "session_id", "activity_kind", "subject_kind", "subject_id",
    "source_context", "target_context", "created_at", "started_at", "ended_at",
    "completion_status", "current_state", "current_phase", "last_committed_seq",
    "item_count", "duplicate_item_count", "rejected_event_count", "last_committed_at",
    "held_item_count", "removed_item_count", "prune_stage", "pruned_at",
    "filesystem_status", "recording_status", "audit_status", "disposition", "canceled",
    "integrity_status", "headline", "bytes_done", "bytes_total", "recording_degraded_items",
    "recording_issues", "omitted_detail_count", "review_refusal", "succeeded_count",
    "skipped_count", "failed_count", "canceled_count", "deferred_count", "blocked_count",
    "phases", "error", "ledger_membership", "history_holds", "subject_location", "unfinished",
    "note", "earlier_related_run", "later_related_run",
  ]) || !validateHistoryLocation(value) || !validateUnfinishedRun(value) || !validateRestoreRun(value)
      || ![value.earlier_related_run, value.later_related_run].every(
        (token) => token === null || (isHistoryRunToken(token) && token !== value.run_token))
      || (value.earlier_related_run !== null && value.earlier_related_run === value.later_related_run)
      || !isHistoryRunToken(value.run_token) || typeof value.session_id !== "string"
      || !ID_PATTERN.test(value.session_id) || !isOneOf(value.activity_kind, HISTORY_ACTIVITY_KINDS)
      || !(value.subject_kind === null || isHistoryText(value.subject_kind, 1024))
      || !(value.subject_id === null || isHistoryText(value.subject_id, 65536))
      || (value.subject_kind === null) !== (value.subject_id === null)
      || ![value.source_context, value.target_context].every(
        (context) => context === null || isBoundedPath(context))
      || !isUtcTimestamp(value.created_at)
      || ![value.started_at, value.ended_at, value.last_committed_at].every(
        (at) => at === null || isUtcTimestamp(at))
      || !isOneOf(value.current_state, SESSION_LIFECYCLE_STATES)
      || !(value.current_phase === null || isBoundedV5Text(value.current_phase, true))
      || ![
        value.last_committed_seq, value.item_count, value.duplicate_item_count,
        value.held_item_count, value.removed_item_count,
        value.rejected_event_count, value.succeeded_count, value.skipped_count,
        value.failed_count, value.canceled_count, value.deferred_count, value.blocked_count,
      ].every(isNonnegativeInteger)
      || !isOneOf(value.integrity_status, RESULT_INTEGRITY_STATES)
      || !Array.isArray(value.recording_issues) || value.recording_issues.length > 5
      || !value.recording_issues.every(validateRecordingIssueV5)
      || !(value.review_refusal === null || validateReviewFactV5(value.review_refusal))
      || !Array.isArray(value.phases) || value.phases.length > 3
      || !value.phases.every(validatePhaseResultV5)
      || (value.activity_kind === "adoption" && !validateAdoptionRun(value))
      // The recorded error type and message, 1,024 UTF-8 bytes each, and ": ".
      || !(value.error === null || (typeof value.error === "string" && isValidUnicode(value.error)
        && new TextEncoder().encode(value.error).length <= 2050))
      || !(value.note === null || isHistoryNote(value.note))
      || value.held_item_count + value.removed_item_count !== value.item_count
      || !(value.prune_stage === null
        ? value.pruned_at === null && value.removed_item_count === 0
        : value.completion_status === "finalized" && isUtcTimestamp(value.pruned_at)
          && (value.prune_stage === 1 || (value.prune_stage === 2 && value.held_item_count === 0)))
      // Pruning uses no ledger. A restore or reset may also have none.
      || !(isOneOf(value.ledger_membership, ["current", "earlier", "unknown"])
        || (value.ledger_membership === "unrecorded" && ["restore", "reset", "prune"].includes(value.activity_kind)))) return false;
  const terminal = [
    value.ended_at, value.filesystem_status, value.recording_status, value.audit_status,
    value.disposition, value.canceled, value.bytes_done, value.bytes_total,
    value.recording_degraded_items, value.omitted_detail_count,
  ];
  if (value.completion_status === "incomplete") {
    return terminal.every((field) => field === null) && value.headline === "incomplete"
      && value.history_holds === "unfinished";
  }
  return value.completion_status === "finalized"
    && isOneOf(value.filesystem_status, TERMINAL_STATES)
    && isOneOf(value.recording_status, RECORDING_STATES)
    && isOneOf(value.audit_status, RECORDING_STATES)
    && isOneOf(value.disposition, DISPOSITIONS) && typeof value.canceled === "boolean"
    && isUtcTimestamp(value.ended_at) && isScalar64(value.bytes_done) && isScalar64(value.bytes_total)
    && isNonnegativeInteger(value.recording_degraded_items)
    && isNonnegativeInteger(value.omitted_detail_count)
    && isOneOf(value.headline, RESULT_HEADLINES)
    && value.history_holds === (value.audit_status === "ok" ? "whole" : "prefix");
}

// What is known of maintenance History holds no end for: the workflow's
// verdict and sentence. A restore or reset had always happened, whatever
// the ledger; only a forget of the current ledger is ever known.
function validateUnfinishedRun(run) {
  const { unfinished } = run;
  if (run.completion_status !== "incomplete" || !["adoption", "purge", "forget", "restore", "reset"].includes(run.activity_kind)) {
    return unfinished === null;
  }
  return isExactObject(unfinished, ["outcome", "text"]) && isHistoryText(unfinished.text, 1024)
    && unfinished.outcome === (run.activity_kind === "restore" ? "restored" : run.activity_kind === "reset" ? "reset" : "unknown");
}

// The paths follow the direction of adoption, including a folder scope.
function validateAdoptionRun(run) {
  if (run.subject_kind !== "comparison" || !isOneOf(run.subject_id, ["a-to-b", "b-to-a"])
      || run.source_context === null || run.target_context === null || run.item_count !== 0) return false;
  if (run.completion_status === "incomplete") return run.phases.length === 0;
  const [phase] = run.phases;
  return run.phases.length === 1 && phase.phase === "adoption" && phase.items_total !== null
    && (run.filesystem_status === "completed" ? phase.status === "completed"
      : phase.status === "failed" && phase.items_done === 0);
}

// A restore's subject is the database, with the cut its backup records as only
// a ledger's does; its source is the backup file and its target, if any, the
// kept file of the database replaced.
function validateRestoreRun(run) {
  if (run.activity_kind === "comparison") {
    return run.subject_kind === null && run.subject_id === null
      && isBoundedPath(run.source_context) && isBoundedPath(run.target_context);
  }
  if (run.activity_kind === "reset") {
    return run.subject_kind === "database" && isOneOf(run.subject_id, DATABASE_ROLES)
      && run.source_context !== null && run.target_context === null;
  }
  if (run.activity_kind === "prune") {
    return run.subject_kind === "database" && run.subject_id === "history" && run.target_context === null
      && isHistoryText(run.source_context, 32767) && run.ledger_membership === "unrecorded";
  }
  if (run.activity_kind !== "restore") return true;
  if (run.subject_kind !== "database" || typeof run.subject_id !== "string" || run.source_context === null) return false;
  return isOneOf(run.subject_id, ["ledger", "history"])
    || (run.subject_id.startsWith("ledger@") && isUtcTimestamp(run.subject_id.slice("ledger@".length)));
}

// A location subject's display, looked up only in the run's own ledger. It
// names the subject's own id, is resolved only for a current run, and is
// unavailable exactly as membership says; a purge or forget shows the path it
// recorded, and a subject recorded as a volume key and path, never an id, that
// recorded place, each whatever the ledger. It grants no authority.
function validateHistoryLocation(run) {
  const location = run.subject_location;
  if (run.subject_kind !== "location" || run.subject_id === null) return location === null;
  if (!isExactObject(location, ["state", "location_id", "text", "reason"])) return false;
  if (["purge", "forget"].includes(run.activity_kind) && run.source_context !== null
      && isHistoryLocationId(run.subject_id)) {
    return location.state === "recorded" && location.location_id === run.subject_id
      && location.text === run.source_context && location.reason === null;
  }
  if (location.state === "recorded") {
    return location.location_id === null && location.reason === null
      && isBoundedPath(location.text) && !isHistoryLocationId(run.subject_id);
  }
  if (location.reason === "no-id") {
    return location.state === "unavailable" && location.location_id === null
      && location.text === null && !isHistoryLocationId(run.subject_id);
  }
  if (location.location_id !== run.subject_id || !isHistoryLocationId(location.location_id)) {
    return false;
  }
  if (location.state === "resolved") {
    return run.ledger_membership === "current" && location.reason === null
      && isBoundedPath(location.text);
  }
  // A current run whose location a forget of the current ledger removed: the
  // path that forget recorded, when it recorded one.
  if (location.state === "forgotten") {
    return run.ledger_membership === "current" && location.reason === null
      && (location.text === null || isBoundedPath(location.text));
  }
  const membership = {
    "ledger-unavailable": "unknown", "earlier-ledger": "earlier",
    "not-in-ledger": "current", "location-unreadable": "current", "no-path": "current",
  }[location.reason];
  return location.state === "unavailable" && location.text === null
    && typeof location.reason === "string" && membership === run.ledger_membership;
}

// A ledger location id as History's subject writes it: canonical, positive, 64-bit.
function isHistoryLocationId(value) {
  return typeof value === "string" && HISTORY_LOCATION_ID_PATTERN.test(value)
    && BigInt(value) <= 9223372036854775807n;
}

// Items are dense in their run: a page continues exactly after its place,
// inside the watermark, and only a full page leaves more.
function validateHistoryItemPage(value, runToken, afterOrder, throughOrder, removedCount) {
  if (!isExactObject(value, [
    "run_token", "through_order", "removed_item_count", "next_after_order", "has_more", "items",
  ])
      || value.run_token !== runToken || !isNonnegativeInteger(value.through_order)
      || (throughOrder !== null && value.through_order !== throughOrder)
      || !isNonnegativeInteger(value.removed_item_count)
      || (removedCount !== null && value.removed_item_count !== removedCount)
      || !Array.isArray(value.items) || value.items.length > HISTORY_ITEM_PAGE_SIZE
      || value.next_after_order !== afterOrder + value.items.length
      || value.next_after_order > value.through_order
      || value.has_more !== (value.next_after_order < value.through_order)
      || (value.has_more && value.items.length !== HISTORY_ITEM_PAGE_SIZE)) return false;
  return value.items.every((entry, index) => listedRow(entry, item => isExactObject(item, ["item_order", "event_seq", "item"]))
    && entry.item_order === afterOrder + index + 1 && isNonnegativeInteger(entry.event_seq)
    && (entry.item?.item_type === "operation"
      ? validateOperationItemView(entry.item) : validateIntegrityOutcomeView(entry.item, true)));
}

// The Data page (M2-B3a). A location is named by its id alone; a forget or
// purge also carries the token of its review, which names exactly the rows
// reviewed in exactly that ledger, so anything else deletes nothing. No
// command has a deadline or a retry, only a delayed notice: one location can
// hold hundreds of thousands of rows.
function dispatchData(command, payload, validate, onDelayed) {
  return dispatchAttempt(command, Object.freeze(payload), validate,
    TIMEOUT_MS_BY_POLICY[COMMAND_POLICY_CONTRACT[command].response_policy], false, onDelayed);
}

function requireLocationId(value, caller) {
  if (!isLocationId(value)) throw new TypeError(`${caller} requires a location id`);
}

export function listLocations(after = null, instance = null, onDelayed = null, query = "") {
  if (after !== null) requireLocationId(after, "listLocations");
  if (after === null ? instance !== null : !isLedgerInstance(instance)) {
    throw new TypeError("listLocations requires the ledger instance only with a cursor");
  }
  if (!isSearchQuery(query)) throw new RangeError("listLocations requires a bounded search query");
  const payload = after === null ? { after } : { after, ledger_instance: instance };
  if (query) payload.query = query;
  return dispatchData("list_locations", payload,
    (value) => validateHistoryReply(value, "page", ["listed", "replaced"], (page) => validateLocationPage(page, after, instance)),
    onDelayed);
}

export function readLocationCounts(locationId, instance, onDelayed = null) {
  requireLocationId(locationId, "readLocationCounts");
  if (!isLedgerInstance(instance)) throw new TypeError("readLocationCounts requires a ledger instance");
  return dispatchData("read_location_counts", { location_id: locationId, ledger_instance: instance },
    (value) => validateHistoryReply(value, "counts", ["counted", "gone", "replaced"], validateLocationCounts), onDelayed);
}

export function reviewPurge(locationId, onDelayed = null) {
  requireLocationId(locationId, "reviewPurge");
  return dispatchData("review_purge", { location_id: locationId },
    (value) => validateHistoryReply(value, "review", ["reviewed", "gone"], (review) => validateLocationReview(
      review, ["rows", "correspondence_pairs"], ["paired_warning", "history_problem"])), onDelayed);
}

export function reviewForget(locationId, onDelayed = null) {
  requireLocationId(locationId, "reviewForget");
  return dispatchData("review_forget", { location_id: locationId },
    (value) => validateHistoryReply(value, "review", ["reviewed", "gone"], (review) => validateLocationReview(
      review, ["rows", "mappings", "removed_mappings", "correspondence_pairs", "run_rows"], ["history_problem"])),
    onDelayed);
}

export function commitPurge(locationId, token, onDelayed = null) {
  return commitLocation("commit_purge", locationId, token, onDelayed);
}

export function commitForget(locationId, token, onDelayed = null) {
  return commitLocation("commit_forget", locationId, token, onDelayed);
}

function commitLocation(command, locationId, token, onDelayed) {
  requireLocationId(locationId, command);
  if (typeof token !== "string" || !ID_PATTERN.test(token)) throw new TypeError(`${command} requires its review's token`);
  return dispatchData(command, { location_id: locationId, token }, validateLocationCommit, onDelayed);
}

export const MAX_KEEP_DAYS = 18250;

function validDays(value) {
  return isExactObject(value, ["all_details_days", "changes_days"])
    && Number.isInteger(value.all_details_days) && Number.isInteger(value.changes_days)
    && value.all_details_days >= 1 && value.changes_days <= MAX_KEEP_DAYS
    && value.changes_days >= value.all_details_days;
}

export function readPruneDays(onDelayed = null) {
  return dispatchData("read_prune_days", {}, (value) => validDays(value) || settingsRefusal(value), onDelayed);
}

let taskSettled = null;
export function onTaskSettled(callback) {
  taskSettled = callback;
}

export function readPruneStatus() {
  return dispatchData("read_prune_status", {}, (value) => settingsRefusal(value) || (
    isExactObject(value, ["auto_prune", "running", "last", "stopped"])
    && typeof value.auto_prune === "boolean" && typeof value.running === "boolean"
    && (value.stopped === null || value.stopped === "write-failed" || pruneRefusal(value.stopped))
    && (value.last === null || (isExactObject(value.last, ["day", "items"])
      && typeof value.last.day === "string" && isHistoryInstant(value.last.day + "T00:00:00.000Z")
      && isNonnegativeInteger(value.last.items)))
  ), null);
}

function settingsRefusal(value) {
  return pruneRefusal(value) && value.reason === "settings-unavailable";
}

export function savePruneDays(days, onDelayed = null) {
  if (isExactObject(days, ["auto_prune"]) && days.auto_prune === false) {
    return dispatchData("save_prune_days", days, (value) => validDays(value) || settingsRefusal(value), onDelayed);
  }
  const key = ["all_details_days", "changes_days"].find(name => isExactObject(days, [name]));
  if (!key || !Number.isInteger(days[key]) || days[key] < 1 || days[key] > MAX_KEEP_DAYS) {
    throw new TypeError("invalid pruning days");
  }
  return dispatchData("save_prune_days", days, (value) =>
    (validDays(value) && value[key] === days[key]) || settingsRefusal(value)
      || (isExactObject(value, ["state", "days"]) && value.state === "conflict" && validDays(value.days)), onDelayed);
}

function pruneRefusal(value) {
  return isExactObject(value, ["state", "reason", "direction"]) && value.state === "refused"
    && isOneOf(value.reason, ["changed", "history-in-use", "history-unavailable", "preparation", "damaged-run", "settings-unavailable"])
    && (["history-unavailable", "settings-unavailable"].includes(value.reason)
      ? isHistoryText(value.direction, 1024) : value.direction === null);
}

function pruneCounts(value) {
  return [value.stage_one, value.stage_two].every((stage) => isExactObject(stage, ["runs", "items"])
    && isNonnegativeInteger(stage.runs) && isNonnegativeInteger(stage.items) && (stage.runs > 0 || stage.items === 0));
}

export function reviewPrune(days, onDelayed = null) {
  if (!validDays(days)) throw new TypeError("invalid pruning days");
  return dispatchData("review_prune", days, (value) => {
    if (pruneRefusal(value)) return true;
    if (!isExactObject(value, ["state", "review"]) || value.state !== "reviewed") return false;
    const r = value.review;
    return isExactObject(r, ["stage_one", "stage_two", "all_details_before", "changes_before", "token", "reclaimable_bytes"])
      && pruneCounts(r) && isNonnegativeInteger(r.reclaimable_bytes) && isDeletionToken(r.token)
      && [r.all_details_before, r.changes_before].every((day) => typeof day === "string"
        && isHistoryInstant(day + "T00:00:00.000Z"))
      && r.changes_before <= r.all_details_before;
  }, onDelayed);
}

export function commitPrune(token, onDelayed = null, enable = null) {
  if (!isDeletionToken(token)) throw new TypeError("invalid prune token");
  if (enable !== null && !validDays(enable)) throw new TypeError("invalid pruning days");
  return dispatchData("commit_prune", enable ? { token, enable } : { token }, (value) => {
    if (pruneRefusal(value)) return true;
    const fields = ["state", "stage_one", "stage_two", "compacted", "compact_failed", "history", "direction"];
    if (enable) fields.push("enabled", "settings_failed");
    if (!isExactObject(value, fields)
        || (enable && (typeof value.enabled !== "boolean" || typeof value.settings_failed !== "boolean"
          || (value.enabled && value.settings_failed) || ((value.enabled || value.settings_failed) && value.state !== "done")))
        || !isOneOf(value.state, ["done", "stopped"]) || !pruneCounts(value)
        || typeof value.compacted !== "boolean" || typeof value.compact_failed !== "boolean"
        || (value.compact_failed && (value.compacted || value.state !== "done"))) return false;
    const removed = value.stage_one.runs || value.stage_two.runs;
    if (value.history === null) return value.direction === null && (!removed || value.state === "stopped");
    return !!removed && isOneOf(value.history, MAINTENANCE_RECORDS)
      && (value.state !== "done" || value.compacted || value.compact_failed)
      && (value.history === "recorded" ? value.direction === null : isHistoryText(value.direction, 1024));
  }, onDelayed);
}

export function listDatabaseLeftovers(onDelayed = null) {
  return dispatchData("list_database_leftovers", {}, validateDatabaseLeftovers, onDelayed);
}

// Its databases (M2-B3b). A check, backup or restore takes as long as its
// databases are large, so its reply itself says what it came to and a lost one
// is never sent again. A backup is named as the listing named it, never by a
// path, and the service looks it up again.
export function checkDatabases(onDelayed = null) {
  return dispatchData("check_databases", {}, validateDatabaseCheck, onDelayed);
}

export function backUpDatabases(onDelayed = null) {
  return dispatchData("backup_databases", {}, validateDatabaseBackup, onDelayed);
}

export function reviewRestore(role, backup, onDelayed = null) {
  return dispatchData("review_restore", restorePayload(role, backup), (value) => isExactObject(value, ["state", "review"])
    && (value.state === "reviewed"
      ? isBackup(value.review, ["history_problem"]) && value.review.name === backup
        && (value.review.history_problem === null || isHistoryText(value.review.history_problem, 1024))
      : value.review === null && isOneOf(value.state, ["gone", "maintenance-active", "unavailable"])), onDelayed);
}

function isDeletionToken(value) {
  return typeof value === "string" && ID_PATTERN.test(value);
}

export function deleteDatabaseFile(role, token, onDelayed = null) {
  if (!isOneOf(role, DATABASE_ROLES) || !isDeletionToken(token)) throw new TypeError("expected a listed file");
  return dispatchData("delete_database_file", { role, token }, (value) => isExactObject(value, ["state"])
    && isOneOf(value.state, ["done", "gone", "database-in-use", "unavailable"]), onDelayed);
}

export function restoreDatabase(role, backup, onDelayed = null) {
  return dispatchData("restore_database", restorePayload(role, backup), value => validateDatabaseRestore(value, role), onDelayed);
}

const BACKUP_NAME = /^[^\\/:*?"<>|\x00-\x1f]+\.(?:archive-|backup-(?:v[1-9][0-9]{0,5}-|g[1-9][0-9]*-)?)\d{8}T\d{12}Z$/;
const isArchive = (name) => /\.archive-\d{8}T\d{12}Z$/.test(name);

function restorePayload(role, backup) {
  if (!isOneOf(role, DATABASE_ROLES) || !isHistoryText(backup, 255) || !BACKUP_NAME.test(backup)) throw new TypeError("a restore names a listed backup");
  return { role, backup };
}

function isGuidance(value) {
  return Array.isArray(value) && value.length <= GUIDANCE_LINES
    && value.every((line) => isExactObject(line, ["command", "text"]) && typeof line.command === "boolean"
      && isHistoryText(line.text, GUIDANCE_UNITS));
}

function isReason(value) {
  return typeof value === "string" && REASON_PATTERN.test(value);
}

function validateDatabaseCheck(value) {
  if (!isExactObject(value, ["state", "databases"]) || !Array.isArray(value.databases)) return false;
  if (value.state === "in-use") return value.databases.length === 0;
  return value.state === "checked" && value.databases.length === 2
    && value.databases.every((database, index) => isExactObject(database, ["role", "state", "guidance"])
      && DATABASE_ROLES[index] === database.role && isOneOf(database.state, CHECK_STATES)
      && isGuidance(database.guidance) && (database.state === "ok") === (database.guidance.length === 0));
}

function validateDatabaseBackup(value) {
  if (!isExactObject(value, ["state", "reason", "guidance", "backed_up", "removed", "not_removed", "unlisted"])
      || !isGuidance(value.guidance) || !Array.isArray(value.backed_up) || !isNonnegativeInteger(value.removed)
      || !Array.isArray(value.not_removed) || value.not_removed.length > LEFTOVER_LIMIT
      || !value.not_removed.every((name) => isHistoryText(name, 255)) || !Array.isArray(value.unlisted)
      || !["", "ledger", "history", "ledger,history"].includes(value.unlisted.join())) return false;
  const roles = value.backed_up.join();
  return value.state === "done" ? value.reason === null && value.guidance.length === 0 && roles === "ledger,history"
    : value.state === "refused" && isReason(value.reason) && ["", "ledger", "ledger,history"].includes(roles);
}

function validateDatabaseRestore(value, role) {
  const fields = ["state", "reason", "guidance", "task_ids", "other_tasks", "kept", "history"];
  if (role === "history" && (value?.state === "done" || value?.reason === "restore-unconfirmed")
      && typeof value.auto_prune_disabled === "boolean") {
    fields.push("auto_prune_disabled");
  }
  if (!isExactObject(value, fields)
      || !(value.reason === null ? value.guidance.length === 0 : isReason(value.reason)) || !isGuidance(value.guidance)
      || !isTaskIds(value.task_ids) || !isNonnegativeInteger(value.other_tasks)
      || !(value.kept === null || isHistoryText(value.kept, 255))
      || (value.reason === "tasks") !== (value.task_ids.length + value.other_tasks > 0)) return false;
  const { history } = value;
  if (value.reason === "saved-work") {
    return value.state === "refused" && history === null && value.kept === null
      && value.guidance.length > 0 && value.guidance.every(line => !line.command);
  }
  if (value.state === "refused") return value.reason !== null && history === null;
  return value.state === "done" && isExactObject(history, ["state", "problem", "direction"])
    && isOneOf(history.state, MAINTENANCE_RECORDS)
    && [history.problem, history.direction].every((text) => history.state === "recorded" ? text === null : isHistoryText(text, 1024));
}

// Ids ascend after the cursor; only a nonempty page continues, at its last id.
function validateLocationPage(value, after, instance) {
  if (!isExactObject(value, ["ledger_instance", "locations", "next_after"])
      || !isLedgerInstance(value.ledger_instance) || (instance !== null && instance !== value.ledger_instance)
      || !Array.isArray(value.locations)
      || value.locations.length > LOCATION_PAGE_SIZE) return false;
  let last = after === null ? 0n : BigInt(after);
  for (const location of value.locations) {
    if (!listedRow(location, row => isExactObject(row, ["location_id", "text", "volume_label", "volume_serial", "last_recorded_at"]))
        || !isLocationId(location.location_id) || BigInt(location.location_id) <= last
        // An unmounted location's path carries its volume's name after it.
        || !isHistoryText(location.text, 33000) || !isHistoryText(location.volume_serial, 1024)
        || !(location.volume_label === null || (typeof location.volume_label === "string"
          && location.volume_label.length <= 1024 && isValidUnicode(location.volume_label)))
        || !isUtcTimestamp(location.last_recorded_at)) return false;
    last = BigInt(location.location_id);
  }
  return value.next_after === null
    || (value.locations.length > 0 && value.next_after === value.locations.at(-1).location_id);
}

// The four verification states partition the rows; missing rows overlap them.
function validateLocationCounts(value) {
  const fields = ["rows", "verified", "unverified", "modified", "mismatched", "missing", "acknowledged", "mappings"];
  return isExactObject(value, fields) && fields.every((field) => isNonnegativeInteger(value[field]))
    && value.verified + value.unverified + value.modified + value.mismatched === value.rows
    && value.missing + value.acknowledged <= value.rows;
}

function validateLocationReview(value, counts, notes) {
  return isExactObject(value, ["text", "token", ...counts, ...notes])
    && isHistoryText(value.text, 33000) && typeof value.token === "string" && ID_PATTERN.test(value.token)
    && counts.every((field) => isNonnegativeInteger(value[field]))
    && notes.every((field) => value[field] === null || isHistoryText(value[field], 1024));
}

function isTaskIds(value) {
  return Array.isArray(value) && value.length <= TASK_CAPACITY
    && value.every((id) => typeof id === "string" && TASK_PATTERN.test(id));
}

function validateLocationCommit(value) {
  if (!isExactObject(value, ["state", "refusal", "task_ids", "other_tasks", "result"])
      || !isTaskIds(value.task_ids) || !isNonnegativeInteger(value.other_tasks)) return false;
  const named = value.task_ids.length + value.other_tasks;
  if (value.state === "refused") {
    return isOneOf(value.refusal, LOCATION_REFUSALS) && value.result === null
      && (value.refusal === "tasks" ? named > 0 : named === 0);
  }
  return value.state === "done" && value.refusal === null && named === 0
    && isExactObject(value.result, ["rows", "history", "history_direction"])
    && isNonnegativeInteger(value.result.rows) && isOneOf(value.result.history, MAINTENANCE_RECORDS)
    && (value.result.history === "recorded" ? value.result.history_direction === null
      : isHistoryText(value.result.history_direction, 1024));
}

function isCurrentDatabase(value) {
  const size = bytes => isScalar64(bytes) || bytes === "missing" || bytes === "unavailable";
  return isExactObject(value, ["size", "mtime_ns", "wal_size"])
    && size(value.size) && size(value.wal_size)
    && (value.mtime_ns === null || (isScalar64(value.size) && isScalar64(value.mtime_ns)));
}

function validateDatabaseLeftovers(value) {
  return isExactObject(value, ["databases"]) && Array.isArray(value.databases) && value.databases.length === 2
    && value.databases.every((database, index) => {
      if (!isExactObject(database, ["role", "state", "folder", "name", "current", "temporary_count", "temporaries",
        "backup_count", "backups"])
          || database.role !== DATABASE_ROLES[index] || !isOneOf(database.state, LEFTOVER_STATES)
          || (database.state === "listed" ? !isCurrentDatabase(database.current) : database.current !== null)
          || !isBoundedPath(database.folder) || !isHistoryText(database.name, 255)) return false;
      const bounded = (rows, count) => Array.isArray(rows) && isNonnegativeInteger(count)
        && rows.length === Math.min(count, LEFTOVER_LIMIT) && (database.state === "listed" || count === 0);
      return bounded(database.temporaries, database.temporary_count)
        && bounded(database.backups, database.backup_count)
        && database.temporaries.every((file) => listedRow(file, row => isExactObject(row, ["name", "kind", "size", "deletion"]))
          && (file.deletion === null || isDeletionToken(file.deletion))
          && isHistoryText(file.name, 255) && isOneOf(file.kind, TEMPORARY_KINDS) && isNonnegativeInteger(file.size))
        && database.backups.every((file) => listedRow(file, row => isBackup(row, ["deletion"]))
          && (file.deletion === null || (file.version === null && !file.archive && isDeletionToken(file.deletion))));
    });
}

// A listed backup; version is null unless an update kept it and named it.
function isBackup(value, more = []) {
  return isExactObject(value, ["name", "version", "archive", "at", "size", ...more]) && isHistoryText(value.name, 255)
    && BACKUP_NAME.test(value.name) && value.archive === isArchive(value.name)
    && (value.version === null || (!value.archive && isNonnegativeInteger(value.version))) && isUtcTimestamp(value.at)
    && isNonnegativeInteger(value.size);
}

async function dispatchAttempt(
  command,
  payload,
  validateResult,
  timeoutMs,
  asyncSmall = false,
  onDelayed = null,
) {
  return dispatchAttemptWithReadiness(
    command,
    payload,
    validateResult,
    timeoutMs,
    whenBridgeReady,
    asyncSmall,
    onDelayed,
  );
}

function readCosmeticSectionAttempt(payload) {
  return dispatchAttempt(
    "read_cosmetic_section",
    payload,
    validateCosmeticSectionResult,
    COSMETIC_READ_TIMEOUT_MS,
  );
}

async function dispatchAttemptWithReadiness(
  command,
  payload,
  validateResult,
  timeoutMs,
  waitUntilReady,
  asyncSmall = false,
  onDelayed = null,
) {
  return createDispatchAttempt(
    command,
    payload,
    validateResult,
    timeoutMs,
    waitUntilReady,
    asyncSmall,
    onDelayed,
  ).promise;
}

function createDispatchAttempt(
  command, payload, validateResult, timeoutMs,
  waitUntilReady = whenBridgeReady, asyncSmall = false, onDelayed = null,
) {
  const requestId = mintId();
  const observed = COMMAND_POLICY_CONTRACT[command]?.response_policy === "mutation-observed";
  const feedbackOnly = COMMAND_POLICY_CONTRACT[command]?.response_policy === "feedback-only";
  if ((observed || asyncSmall) && commandAttempts.size >= COMMAND_MAX_ATTEMPTS) {
    throw new BridgeCommandError("bridge_busy", ERROR_MESSAGES.bridge_busy);
  }
  const attempt = {
    command, requestId, validateResult, observed, asyncSmall, feedbackOnly,
    onDelayed, generation: null, responseToken: null, completionToken: null,
    earlyCompletion: null, result: null, settling: false, cleanupOnly: false,
    nativeAckStarted: false,
    dispatched: false, cancelled: false, delayedTimer: null,
    observationRunning: null, rejectCancellation: null,
    recoveryState: "submitting", directDeliveryAlive: true,
    resolve: null, reject: null,
  };
  if (observed) {
    attempt.recovery = Object.freeze({
      get state() { return attempt.recoveryState; },
      get checking() { return attempt.result === null && attempt.observationRunning !== null; },
      get canCheck() {
        return attempt.result === null && attempt.dispatched
          && ["pending", "unavailable"].includes(attempt.recoveryState);
      },
      // The recovery's cause; the page words it.
      get message() {
        if (attempt.recoveryState === "fixed-unknown") {
          return cause(attempt.result?.error?.code === "invalid_result" ? "outcome_invalid_result" : "outcome_unconfirmed");
        }
        if (attempt.recoveryState === "settled") return null;
        if (attempt.observationRunning !== null) return cause("outcome_checking");
        if (attempt.recoveryState === "unavailable") return cause("outcome_unavailable");
        if (attempt.recoveryState === "pending") {
          const liveDelivery = attempt.directDeliveryAlive
            || (attempt.asyncSmall && attempt.completionToken !== null
              && attempt.generation !== null);
          return cause(liveDelivery ? "outcome_delayed" : "outcome_pending");
        }
        return null;
      },
      check() {
        return attempt.recovery.canCheck ? recoverObservedResult(attempt) : Promise.resolve(null);
      },
    });
    notifyAttemptDelay(attempt);
  }
  const outcome = observed || asyncSmall ? new Promise((resolve, reject) => {
    attempt.resolve = resolve;
    attempt.reject = reject;
  }) : null;
  attempt.outcome = outcome;
  // An ordinary direct request has no late completion or observation to own.
  if (observed || asyncSmall) commandAttempts.set(requestId, attempt);
  const request = JSON.stringify({
    schema_version: BRIDGE_SCHEMA_VERSION, request_id: requestId,
    command, payload,
  });
  const dispatch = runAttempt(attempt, request, waitUntilReady);
  if (observed) {
    void dispatch.catch((error) => {
      if (!attempt.dispatched) {
        retireAttempt(attempt);
        attempt.reject(error instanceof BridgeTransportError ? error : new BridgeTransportError());
      } else {
        attempt.directDeliveryAlive = false;
        void recoverObservedResult(attempt);
      }
    });
    return { promise: outcome, cancel: () => {} };
  }
  // The completion promise is consumed only after a successful async admission.
  void outcome?.catch(() => {});
  const promise = withDeadline(dispatch, timeoutMs, () => cancelAttempt(attempt));
  return { promise, cancel: () => cancelAttempt(attempt) };
}

async function runAttempt(attempt, request, waitUntilReady) {
  try {
    if (attempt.observed || attempt.feedbackOnly) {
      await withDeadline(waitUntilReady(), SHELL_READY_TIMEOUT_MS, () => {});
    } else {
      await waitUntilReady();
    }
    if (attempt.cancelled) throw new BridgeTransportError();
    const api = bridgeApi();
    if (typeof api?.dispatch !== "function") throw new BridgeTransportError();
    const cancelled = new Promise((_resolve, reject) => {
      attempt.rejectCancellation = reject;
    });
    if (attempt.observed || attempt.feedbackOnly) {
      attempt.delayedTimer = setTimeout(() => {
        if (attempt.result !== null) return;
        if (attempt.observed) attempt.recoveryState = "pending";
        notifyAttemptDelay(attempt, "pending");
        if (attempt.observed) void recoverObservedResult(attempt);
      }, MUTATION_FEEDBACK_MS);
    }
    // No await occurs between the last cancellation check and native admission.
    attempt.dispatched = true;
    const transport = Promise.resolve(api.dispatch(request)).then(
      (native) => acceptNativeResponse(attempt, api, native),
    );
    const kind = attempt.observed
      ? await transport : await Promise.race([transport, cancelled]);
    if (kind === "admitted") {
      return attempt.observed ? undefined
        : await Promise.race([attempt.outcome, cancelled]);
    }
    return attempt.observed ? undefined : resultFor(attempt);
  } catch (error) {
    if (!attempt.observed) {
      if (attempt.dispatched && attempt.asyncSmall) attempt.cleanupOnly = true;
      else retireAttempt(attempt);
    }
    if (error instanceof BridgeCommandError || error instanceof BridgeTransportError) throw error;
    throw new BridgeTransportError();
  } finally {
    attempt.rejectCancellation = null;
    if (!attempt.observed) clearTimeout(attempt.delayedTimer);
  }
}

function resultFor(attempt) {
  if (attempt.result.error !== null) throw attempt.result.error;
  return attempt.result.value;
}

async function acceptNativeResponse(attempt, api, native) {
  const direct = isExactObject(native, ["transport_version", "response_token", "response"]);
  const admitted = isExactObject(native, ["transport_version", "response_token", "completion"]);
  if ((!direct && !admitted) || native.transport_version !== NATIVE_TRANSPORT_VERSION
      || (admitted && native.response_token === null)
      || (native.response_token !== null
        && (typeof native.response_token !== "string"
          || !ID_PATTERN.test(native.response_token)))
      || (attempt.responseToken !== null && native.response_token !== null
        && attempt.responseToken !== native.response_token)) {
    throw new BridgeTransportError();
  }
  if (native.response_token !== null) attempt.responseToken = native.response_token;
  if (direct) {
    // pywebview resolves each dispatch with a private JSON.parse result.
    settleAttemptResponse(attempt, native.response);
    if (!attempt.observed) acknowledgeNativeAdmission(attempt, api);
    return "direct";
  }
  const completion = cloneJsonValue(native.completion);
  if (!attempt.asyncSmall || !isExactObject(completion, [
    "phase", "generation", "request_id", "completion_token",
  ]) || completion.phase !== COMMAND_COMPLETION_PHASE
      || !Number.isSafeInteger(completion.generation) || completion.generation < 0
      || completion.request_id !== attempt.requestId
      || typeof completion.completion_token !== "string"
      || !ID_PATTERN.test(completion.completion_token)
      || (attempt.generation !== null && attempt.generation !== completion.generation)
      || (commandHostGeneration !== null && commandHostGeneration !== completion.generation)
      || (attempt.completionToken !== null
        && attempt.completionToken !== completion.completion_token)) {
    throw new BridgeTransportError();
  }
  attempt.generation = completion.generation;
  attempt.completionToken = completion.completion_token;
  commandHostGeneration = completion.generation;
  acknowledgeNativeAdmission(attempt, api);
  if (attempt.earlyCompletion !== null) {
    const early = attempt.earlyCompletion;
    attempt.earlyCompletion = null;
    void acceptCompletion(attempt, early);
  }
  return "admitted";
}

function acknowledgeNativeAdmission(attempt, api) {
  if (attempt.responseToken === null || attempt.nativeAckStarted) return;
  attempt.nativeAckStarted = true;
  void acknowledgeCleanup(api, `ack:${attempt.responseToken}`).catch(() => {});
}

function captureAttemptResponse(attempt, response) {
  let value;
  let error = null;
  try {
    value = validateResponse(response, attempt.requestId, attempt.validateResult);
  } catch (failure) {
    error = failure;
  }
  if (attempt.observed && error !== null && !(error instanceof BridgeCommandError)
      && response !== null && typeof response === "object"
      && response.request_id === attempt.requestId) {
    error = new OutcomeUnavailableError();
    error.code = "invalid_result";
  }
  if (attempt.observed && error !== null && !(error instanceof BridgeCommandError)
      && !(error instanceof OutcomeUnavailableError)) {
    throw error;
  }
  if (attempt.observed && ["internal_error", "response_too_large"].includes(error?.code)) {
    error = new OutcomeUnavailableError();
  }
  return { value, error };
}

function settleAttemptResponse(attempt, response) {
  if (attempt.result !== null) return;
  const { value, error } = captureAttemptResponse(attempt, response);
  attempt.result = { value, error };
  clearTimeout(attempt.delayedTimer);
  if (attempt.observed) {
    attempt.recoveryState = error instanceof OutcomeUnavailableError ? "fixed-unknown" : "settled";
    notifyAttemptDelay(attempt);
  }
  if (attempt.observed) acknowledgeNativeAdmission(attempt, bridgeApi());
  if (attempt.completionToken !== null && attempt.observed) {
    void acknowledgeCommandCompletion({
      generation: attempt.generation, request_id: attempt.requestId,
      completion_token: attempt.completionToken,
    }).catch(() => {});
  }
  if (attempt.observed || attempt.asyncSmall) {
    retireAttempt(attempt);
    if (error === null) attempt.resolve(value);
    else attempt.reject(error);
  }
}

function notifyAttemptDelay(attempt, status) {
  try {
    attempt.onDelayed?.(attempt.observed ? attempt.recovery : { state: status, check: null });
  } catch (_error) { /* Presentation cannot change custody. */ }
}

function retireAttempt(attempt) {
  if (commandAttempts.get(attempt.requestId) === attempt) {
    commandAttempts.delete(attempt.requestId);
    queueMicrotask(sendQueuedReleases);
  }
  clearTimeout(attempt.delayedTimer);
}

async function recoverObservedResult(attempt) {
  if (attempt.result !== null) return attempt.result;
  if (attempt.observationRunning !== null) return attempt.observationRunning;
  const run = (async () => {
    let latestStatus = "unavailable";
    for (let index = 0; index < 3; index += 1) {
      if (attempt.result !== null) break;
      if (index > 0) await delay(OBSERVATION_DELAYS_MS[index - 1]);
      try {
        const api = bridgeApi();
        if (typeof api?.dispatch !== "function") throw new BridgeTransportError();
        const observed = await withDeadline(
          Promise.resolve(api.dispatch(`observe:${attempt.requestId}:${attempt.command}`)),
          OBSERVATION_TIMEOUT_MS, () => {},
        );
        const status = acceptObservedObservation(attempt, observed);
        latestStatus = status;
      } catch (_error) {
        latestStatus = "unavailable";
      }
    }
    if (attempt.result === null) {
      clearTimeout(attempt.delayedTimer);
      attempt.recoveryState = latestStatus;
      notifyAttemptDelay(attempt);
    }
    return attempt.result;
  })();
  attempt.observationRunning = run;
  if (attempt.result === null) notifyAttemptDelay(attempt);
  try {
    return await run;
  } finally {
    if (attempt.observationRunning === run) {
      attempt.observationRunning = null;
      if (attempt.result === null) notifyAttemptDelay(attempt);
    }
  }
}

function acceptObservedObservation(attempt, observed) {
  if (!isExactObject(observed, [
    "transport_version", "state", "generation", "request_id",
    "response_token", "completion_token", "response",
  ]) || observed.transport_version !== NATIVE_TRANSPORT_VERSION
      || !["pending", "ready", "unavailable"].includes(observed.state)
      || !Number.isSafeInteger(observed.generation) || observed.generation < 0
      || observed.request_id !== attempt.requestId
      || (attempt.generation !== null && attempt.generation !== observed.generation)
      || (commandHostGeneration !== null && commandHostGeneration !== observed.generation)
      || (observed.response_token !== null
        && (typeof observed.response_token !== "string"
          || !ID_PATTERN.test(observed.response_token)))
      || (observed.completion_token !== null
        && (typeof observed.completion_token !== "string"
          || !ID_PATTERN.test(observed.completion_token)))
      || (attempt.responseToken !== null && observed.response_token !== null
        && attempt.responseToken !== observed.response_token)
      || (attempt.completionToken !== null && observed.completion_token !== null
        && attempt.completionToken !== observed.completion_token)
      || (!attempt.asyncSmall && observed.completion_token !== null)) {
    throw new BridgeTransportError();
  }
  if (observed.state === "unavailable") {
    if (observed.response_token !== null || observed.completion_token !== null
        || observed.response !== null) throw new BridgeTransportError();
    return "unavailable";
  }
  if (observed.state === "pending" && observed.response !== null) {
    throw new BridgeTransportError();
  }
  if (observed.state === "ready"
      && (observed.response_token === null || observed.response === null)) {
    throw new BridgeTransportError();
  }
  attempt.generation = observed.generation;
  commandHostGeneration = observed.generation;
  if (observed.response_token !== null) attempt.responseToken = observed.response_token;
  if (observed.completion_token !== null) {
    attempt.completionToken = observed.completion_token;
    if (attempt.earlyCompletion !== null) {
      const early = attempt.earlyCompletion;
      attempt.earlyCompletion = null;
      void acceptCompletion(attempt, early);
    }
  }
  if (observed.state === "ready" && attempt.result === null) {
    settleAttemptResponse(attempt, observed.response);
  }
  return observed.state;
}

function receiveCommandCompletion(event) {
  const message = event?.data;
  if (!isCommandCompletionMessage(message)) return;
  const attempt = commandAttempts.get(message.request_id);
  if (attempt === undefined || !attempt.asyncSmall || attempt.result !== null
      || (attempt.generation !== null && attempt.generation !== message.generation)
      || (attempt.completionToken !== null
        && attempt.completionToken !== message.completion_token)) return;
  let captured;
  try { captured = cloneJsonValue(message); } catch { return; }
  if (attempt.completionToken === null) {
    if (attempt.earlyCompletion === null) attempt.earlyCompletion = captured;
    return;
  }
  void acceptCompletion(attempt, captured);
}

async function acceptCompletion(attempt, message) {
  if (attempt.settling || attempt.result !== null
      || attempt.generation !== message.generation
      || attempt.requestId !== message.request_id
      || attempt.completionToken !== message.completion_token) return;
  attempt.settling = true;
  try {
    if (attempt.cleanupOnly) {
      captureAttemptResponse(attempt, message.response);
      retireAttempt(attempt);
    } else {
      settleAttemptResponse(attempt, message.response);
    }
  } catch (_error) {
    attempt.settling = false;
    if (!attempt.observed && !attempt.cleanupOnly) {
      retireAttempt(attempt);
      attempt.reject(new BridgeTransportError());
    }
    return;
  }
  if (!attempt.observed) void acknowledgeCommandCompletion(message).catch(() => {});
}

async function acknowledgeCommandCompletion(message) {
  const api = bridgeApi();
  if (commandHostGeneration === null
      || message.generation !== commandHostGeneration
      || typeof api?.dispatch !== "function") throw new BridgeTransportError();
  return acknowledgeCleanup(api, [
    "ack", COMMAND_COMPLETION_PHASE, String(message.generation),
    message.request_id, message.completion_token,
  ].join(":"));
}

async function acknowledgeCleanup(api, acknowledgment) {
  let firstDeliveryUncertain = false;
  for (let index = 0; index < 2; index += 1) {
    if (typeof api?.dispatch !== "function") throw new BridgeTransportError();
    try {
      const acknowledged = await withDeadline(
        Promise.resolve(api.dispatch(acknowledgment)),
        ASYNC_CLEANUP_ACK_TIMEOUT_MS, () => {},
      );
      if (acknowledged === true || (firstDeliveryUncertain && acknowledged === false)) {
        return;
      }
    } catch (_error) {
      if (index === 0) firstDeliveryUncertain = true;
    }
  }
  throw new BridgeTransportError();
}

function isCommandCompletionMessage(value) {
  if (
    !isExactObject(value, [
      "kind",
      "phase",
      "generation",
      "request_id",
      "completion_token",
      "response",
    ]) ||
    value.kind !== COMMAND_COMPLETION_KIND ||
    value.phase !== COMMAND_COMPLETION_PHASE ||
    !Number.isSafeInteger(value.generation) ||
    value.generation < 0 ||
    typeof value.request_id !== "string" ||
    !ID_PATTERN.test(value.request_id) ||
    typeof value.completion_token !== "string" ||
    !ID_PATTERN.test(value.completion_token)
  ) {
    return false;
  }
  return isCompletionResponse(value.response, value.request_id);
}

function isCompletionResponse(value, requestId) {
  if (
    value?.schema_version !== BRIDGE_SCHEMA_VERSION ||
    value.request_id !== requestId ||
    typeof value.ok !== "boolean"
  ) {
    return false;
  }
  if (value.ok) {
    return isExactObject(value, ["schema_version", "request_id", "ok", "result"]);
  }
  if (
    !isExactObject(value, ["schema_version", "request_id", "ok", "error"]) ||
    !isExactObject(value.error, ["code", "message"])
  ) {
    return false;
  }
  return ERROR_MESSAGES[value.error.code] === value.error.message;
}

function cancelAttempt(attempt) {
  if (attempt.cancelled) return;
  attempt.cancelled = true;
  if (attempt.dispatched && attempt.asyncSmall) attempt.cleanupOnly = true;
  else retireAttempt(attempt);
  attempt.rejectCancellation?.(new BridgeTransportError());
}
async function withDeadline(value, timeoutMs, onDeadline) {
  if (timeoutMs === null) {
    return value;
  }
  let timer;
  try {
    return await Promise.race([
      value,
      new Promise((resolve, reject) => {
        void resolve;
        timer = setTimeout(() => {
          onDeadline();
          reject(new BridgeTransportError());
        }, timeoutMs);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

function validateResponse(response, requestId, validateResult) {
  if (
    !isExactObject(response, ["schema_version", "request_id", "ok", "result"]) &&
    !isExactObject(response, ["schema_version", "request_id", "ok", "error"])
  ) {
    throw new BridgeTransportError();
  }
  if (
    response.schema_version !== BRIDGE_SCHEMA_VERSION ||
    typeof response.ok !== "boolean"
  ) {
    throw new BridgeTransportError();
  }
  if (response.ok) {
    if (response.request_id !== requestId || !("result" in response)) {
      throw new BridgeTransportError();
    }
    if (!validateResult(response.result)) throw new BridgeTransportError();
    return response.result;
  }
  if (
    (response.request_id !== requestId && response.request_id !== null) ||
    !("error" in response) ||
    !isExactObject(response.error, ["code", "message"])
  ) {
    throw new BridgeTransportError();
  }
  const expectedMessage = ERROR_MESSAGES[response.error.code];
  if (expectedMessage === undefined || response.error.message !== expectedMessage) {
    throw new BridgeTransportError();
  }
  throw new BridgeCommandError(response.error.code, expectedMessage);
}

function validateSetupReadResult(value) {
  if (!isExactObject(value, ["task_id", "snapshot", "recents"])) return false;
  if (value.task_id !== null && (typeof value.task_id !== "string" || !TASK_PATTERN.test(value.task_id))) return false;
  if (!validateSetupSnapshot(value.snapshot)) return false;
  if (value.task_id === null) return validateRecents(value.recents);
  return value.recents === null;
}

function validateRecents(value) {
  return isExactObject(value, ["sources", "targets", "pairs"])
    && Array.isArray(value.sources)
    && Array.isArray(value.targets)
    && Array.isArray(value.pairs)
    && value.sources.length <= 5 && value.targets.length <= 5 && value.pairs.length <= 5
    && value.sources.every(validateRecentLocation)
    && value.targets.every(validateRecentLocation)
    && value.pairs.every((pair) => isExactObject(pair, ["mapping_id", "source", "target", "last_used_at"])
    && isLocationId(pair.mapping_id) && validateRecentLocation(pair.source)
      && validateRecentLocation(pair.target) && isUtcTimestamp(pair.last_used_at));
}

function validateRecentLocation(value) {
  return listedRow(value, row => isExactObject(row, ["location_id", "ledger_instance", "display", "last_used_at"]))
    && isLocationId(value.location_id) && isLedgerInstance(value.ledger_instance) && isValidUnicode(value.display)
    && isUtcTimestamp(value.last_used_at);
}

function validateSetupSnapshot(value) {
  const keys = ["setup_state", "task_kind", "source", "target", "root", "options", "plan_again", "can_edit"];
  if (value?.task_kind === "comparison") keys.push("record");
  if (!isExactObject(value, keys)) return false;
  if (typeof value.can_edit !== "boolean") return false;
  if (!["default", "frozen"].includes(value.setup_state)
      || (value.task_kind !== null && !TASK_KINDS.includes(value.task_kind))) return false;
  if (![value.source, value.target, value.root].every(validateSetupLocation)) return false;
  if (value.options !== null && !validateSetupOptions(value.options)) return false;
  if (value.plan_again !== null && !validatePlanAgainReadiness(value.plan_again)) return false;
  if (value.setup_state === "default") {
    return value.task_kind === null
      && value.source === null && value.target === null && value.root === null
      && value.options !== null && value.plan_again === null && !value.can_edit;
  }
  if (value.task_kind === "sync-plan") {
    return value.source !== null && value.target !== null && value.root === null
      && value.options !== null;
  }
  if (value.task_kind === "comparison") {
    return typeof value.record === "boolean" && value.source !== null && value.target !== null && value.root === null
      && value.options === null && value.plan_again === null && !value.can_edit;
  }
  if (value.task_kind === "inventory" || value.task_kind === "storage" && !value.can_edit) {
    return value.source === null && value.target === null && value.root !== null
      && value.options === null && value.plan_again === null;
  }
  return false;
}

function validateSetupLocation(value) {
  return value === null || (isExactObject(value, ["display"]) && isValidUnicode(value.display));
}

function validatePlanAgainReadiness(value) {
  return isExactObject(value, ["source_state", "source_candidates", "target_state", "target_candidates"])
    && PLAN_AGAIN_STATES.includes(value.source_state)
    && PLAN_AGAIN_STATES.includes(value.target_state)
    && validatePathList(value.source_candidates, PLAN_AGAIN_MOUNT_CANDIDATE_LIMIT)
    && validatePathList(value.target_candidates, PLAN_AGAIN_MOUNT_CANDIDATE_LIMIT);
}

function validateLocationChoice(value) {
  if (!isExactObject(value, ["purpose", "state", "choice_id", "continuation_id", "display", "location_id", "candidates", "detail"])) return false;
  if (!isLocationPurpose(value.purpose) || !LOCATION_STATES.includes(value.state)
    || !validatePathList(value.candidates)
    || (value.display !== null && !isValidUnicode(value.display))
    || (value.location_id !== null && !isLocationId(value.location_id))
    || (value.detail !== null && !isValidUnicode(value.detail))) return false;
  if (value.state === "resolved") {
    return typeof value.choice_id === "string" && SLOT_PATTERN.test(value.choice_id)
      && value.continuation_id === null;
  }
  if (value.state === "ambiguous") {
    return value.choice_id === null
      && (value.continuation_id === null
        || (typeof value.continuation_id === "string"
          && SLOT_PATTERN.test(value.continuation_id)));
  }
  return value.choice_id === null && value.continuation_id === null;
}

function validateSetupOptions(value) {
  return isSetupOptions(value);
}

function validateStartPlanResult(value) {
  return (
    isExactObject(value, ["task_id", "request_id", "session_id"]) &&
    typeof value.task_id === "string" &&
    typeof value.request_id === "string" &&
    typeof value.session_id === "string" &&
    TASK_PATTERN.test(value.task_id) &&
    ID_PATTERN.test(value.request_id) &&
    ID_PATTERN.test(value.session_id)
  );
}

function isReplacementSetup(value) {
  if (value === null) return true;
  const choice = (id) => typeof id === "string" && SLOT_PATTERN.test(id);
  return isExactObject(value, ["root_id"]) ? choice(value.root_id)
    : isExactObject(value, ["source_id", "target_id", "options"])
      && choice(value.source_id) && choice(value.target_id) && isSetupOptions(value.options);
}

// The new task's start names a new task. An accepted loss is never asked about again.
function validateReplacementResult(value, taskId, acceptLoss) {
  if (validateStartPlanResult(value)) return value.task_id !== taskId;
  return !acceptLoss && isExactObject(value, ["disposition", "revision", "state", "session", "refusal"])
    && value.disposition === "confirmation-required" && isNonnegativeInteger(value.revision)
    && value.state === "reviewing" && value.session === null && value.refusal === null;
}

function validateTaskShellResult(value) {
  return (
    isExactObject(value, ["task_id"]) &&
    typeof value.task_id === "string" &&
    TASK_PATTERN.test(value.task_id)
  );
}

// The task a listed task replaced; kept says why the host still lists it.
function validateTaskPredecessor(value, taskId) {
  return isExactObject(value, ["task_id", "run_token", "kept"])
    && typeof value.task_id === "string" && TASK_PATTERN.test(value.task_id) && value.task_id !== taskId
    && (value.run_token === null || (typeof value.run_token === "string" && ID_PATTERN.test(value.run_token)))
    && [null, "audit-degraded", "close-failed"].includes(value.kept);
}

function validateTaskSummary(value) {
  return (
    isExactObject(value, [
      "task_id", "session_id", "session_state", "session_released", "task_kind", "request_id",
      "plan_request_id", "session_kind", "execution_session_id", "predecessor", "scan_unread",
      "check_unanswered", "mismatch_cleared", "prior_session_id", "restore_state", "folder_labels",
    ]) &&
    Array.isArray(value.folder_labels) &&
    ((value.folder_labels.length === 0 && value.restore_state === null) ||
      (value.task_kind !== null && value.folder_labels.length === (["inventory", "storage"].includes(value.task_kind) ? 1 : 2)
        && value.folder_labels.every(label => isBoundedPath(label) && Array.from(label).length <= 512))) &&
    (value.predecessor === null || validateTaskPredecessor(value.predecessor, value.task_id)) &&
    typeof value.task_id === "string" &&
    TASK_PATTERN.test(value.task_id) &&
    (value.session_id === null ||
      (typeof value.session_id === "string" && ID_PATTERN.test(value.session_id))) &&
    [null, "active", "completed", "failed", "canceled", "refused"].includes(
      value.session_state,
    ) &&
    typeof value.session_released === "boolean" &&
    typeof value.scan_unread === "boolean" &&
    !(value.scan_unread && value.task_kind === null) &&
    typeof value.check_unanswered === "boolean" &&
    !(value.check_unanswered && value.task_kind === null) &&
    (value.mismatch_cleared === null
      || (typeof value.mismatch_cleared === "boolean" && value.task_kind === "sync-plan")) &&
    (value.task_kind === null || TASK_KINDS.includes(value.task_kind)) &&
    (["comparison", "storage"].includes(value.task_kind)
      ? !value.check_unanswered && (value.restore_state === null
        ? value.session_kind === value.task_kind && (!value.scan_unread || value.session_released && value.session_state === "completed")
        : ["ready", "close-only"].includes(value.restore_state))
      : !["comparison", "storage"].includes(value.session_kind)) &&
    (value.request_id === null || (typeof value.request_id === "string" && ID_PATTERN.test(value.request_id))) &&
    (value.plan_request_id === null || (typeof value.plan_request_id === "string" && ID_PATTERN.test(value.plan_request_id))) &&
    (["opening", "check"].includes(value.restore_state)
      ? value.prior_session_id === null && value.task_kind !== null && value.session_id !== null
        && value.request_id !== null && (value.session_kind === "sync-execution"
          ? value.restore_state === "opening" && value.plan_request_id !== null
          : ["verify", "baseline", "rebaseline"].includes(value.session_kind) && value.plan_request_id === null)
      : value.restore_state === null
      ? value.prior_session_id === null && ((value.task_kind === null) === (value.request_id === null))
        && ((value.task_kind === "sync-plan") === (value.plan_request_id !== null))
      : ["ready", "interrupted", "unknown", "close-only"].includes(value.restore_state)
        && typeof value.prior_session_id === "string" && ID_PATTERN.test(value.prior_session_id)
        && value.task_kind !== null && value.session_id === null && value.request_id === null
        && value.plan_request_id === null && !value.scan_unread && !value.check_unanswered
        && value.mismatch_cleared === null) &&
    (value.session_kind === null || (typeof value.session_kind === "string"
      && Object.prototype.hasOwnProperty.call(
        TASK_SESSION_PAUSE_SUPPORT, value.session_kind,
      ))) &&
    ((value.session_id === null) === (value.session_kind === null)) &&
    (value.execution_session_id === null ||
      (typeof value.execution_session_id === "string" && ID_PATTERN.test(value.execution_session_id))) &&
    ((value.task_kind === "sync-plan" && ![null, "sync-plan"].includes(value.session_kind)
      && (value.restore_state === null || value.session_kind === "sync-execution"))
      === (value.execution_session_id !== null)) &&
    ((value.session_kind === "sync-execution")
      === (value.execution_session_id !== null && value.execution_session_id === value.session_id)) &&
    ((value.session_state === null) === (value.session_id === null)) &&
    !(value.session_released && [null, "active"].includes(value.session_state))
  );
}

function validateTaskListResult(value) {
  return (
    isExactObject(value, ["tasks"]) &&
    Array.isArray(value.tasks) &&
    value.tasks.length <= TASK_CAPACITY &&
    value.tasks.every(validateTaskSummary) &&
    new Set(value.tasks.map((task) => task.task_id)).size === value.tasks.length
  );
}

function validateTaskCloseResult(value, taskId, sessionId) {
  return (
    isExactObject(value, ["task_id", "session_id", "disposition"]) &&
    value.task_id === taskId &&
    value.session_id === sessionId &&
    ["pending", "closed"].includes(value.disposition) &&
    !(sessionId === null && value.disposition !== "closed")
  );
}

function isTaskProposal(value) {
  return Array.isArray(value) && value.length >= 1 && value.length <= TASK_CAPACITY
    && value.every((task) => isExactObject(task, ["task_id", "session_id"])
      && typeof task.task_id === "string" && TASK_PATTERN.test(task.task_id)
      && (task.session_id === null
        || (typeof task.session_id === "string" && ID_PATTERN.test(task.session_id))))
    && new Set(value.map((task) => task.task_id)).size === value.length;
}

function validateTasksCloseResult(value, proposed) {
  return isExactObject(value, ["tasks"]) && Array.isArray(value.tasks)
    && value.tasks.length === proposed.length
    && value.tasks.every((task, index) => isExactObject(task, ["task_id", "session_id", "disposition"])
      && task.task_id === proposed[index].task_id && task.session_id === proposed[index].session_id
      && (["closed", "kept", "failed"].includes(task.disposition)
        || (task.session_id !== null && ["save_refused", "save_uncertain"].includes(task.disposition))));
}

function rearmTask(task, delayMs = 0) {
  if (task.stopped || task.suspended || task.terminal || task.pendingTerminalUpdate !== null) {
    return;
  }
  task.epoch += 1;
  task.active?.control.cancel();
  task.active = null;
  cancelTaskArm(task);
  if (!operational) return;
  const epoch = task.epoch;
  task.scheduledEpoch = epoch;
  const arm = () => {
    if (task.scheduledEpoch !== epoch) {
      return;
    }
    task.armTimer = null;
    task.scheduledEpoch = null;
    if (
      task.stopped ||
      task.suspended ||
      task.terminal ||
      task.pendingTerminalUpdate !== null ||
      taskDrains.get(task.taskId) !== task
    ) {
      return;
    }
    try {
      runTaskDrain(task, epoch);
    } catch (error) {
      stopTaskWithRefusal(
        task,
        error instanceof BridgeTransportError ? error : new BridgeTransportError(),
      );
    }
  };
  if (delayMs > 0) {
    task.armTimer = setTimeout(arm, delayMs);
  } else {
    queueMicrotask(arm);
  }
}

function cancelTaskArm(task) {
  if (task.armTimer !== null) {
    clearTimeout(task.armTimer);
  }
  task.armTimer = null;
  task.scheduledEpoch = null;
}

function runTaskDrain(task, epoch) {
  const control = createDispatchAttempt(
    "read_task_snapshot",
    Object.freeze({task_id: task.taskId, session_id: task.sessionId,
      after_revision: task.recoveryPending ? null : task.snapshotRevision}),
    (snapshot) => validateTaskSnapshot(snapshot, task),
    DRAIN_TIMEOUT_MS,
  );
  const active = { epoch, control };
  task.active = active;
  void control.promise.then(
    (result) => settleTaskDrain(task, active, result),
    (error) => refuseTaskDrain(task, active, error),
  );
}

function isCurrentTaskDrain(task, active) {
  return (
    !task.stopped &&
    !task.suspended &&
    !task.terminal &&
    taskDrains.get(task.taskId) === task &&
    task.epoch === active.epoch &&
    task.active === active
  );
}

function settleTaskDrain(task, active, snapshot) {
  if (!isCurrentTaskDrain(task, active)) return;
  task.active = null;
  // A host repair answers with new loss. Resetting there would let a stream
  // that keeps failing retry forever.
  if (snapshot.loss_count === task.lossCount) task.transportFailures = 0;
  task.lossCount = snapshot.loss_count;
  if (task.snapshotRevision === snapshot.revision) {
    if (notifyTaskRecovered(task, active)) rearmTask(task);
    return;
  }
  if (snapshot.terminal_result !== null) {
    presentTerminalUpdate(task, snapshot);
    if (task.terminal && isCurrentTaskEpoch(task, active)) task.recoveryPending = false;
    return;
  }
  try {
    task.acceptUpdate(freezeJsonValue(snapshot));
  } catch (_error) {
    stopTaskWithRefusal(task, new BridgeTransportError("The desktop update could not be applied."));
    return;
  }
  task.snapshotRevision = snapshot.revision;
  if (notifyTaskRecovered(task, active)) rearmTask(task);
}

function isCurrentTaskEpoch(task, active) {
  return !task.stopped && !task.suspended &&
    taskDrains.get(task.taskId) === task && task.epoch === active.epoch;
}

function notifyTaskRecovered(task, active) {
  if (!isCurrentTaskEpoch(task, active)) return false;
  if (!task.recoveryPending) return true;
  try {
    task.acceptRecovered?.(task.taskId, task.sessionId);
  } catch (_error) {
    stopTaskWithRefusal(task, new BridgeTransportError("The desktop update could not be applied."));
    return false;
  }
  if (!isCurrentTaskEpoch(task, active)) return false;
  task.recoveryPending = false;
  return true;
}

function validateCosmeticSectionResult(value) {
  return (
    isExactObject(value, [
      "section",
      "value_version",
      "revision",
      "dirty",
      "value",
    ]) && validateCosmeticSectionFields(value)
  );
}

function validateCosmeticReplacementResult(value) {
  return (
    isExactObject(value, [
      "section",
      "value_version",
      "revision",
      "dirty",
      "value",
      "disposition",
    ]) &&
    validateCosmeticSectionFields(value) &&
    isOneOf(value.disposition, COSMETIC_DISPOSITIONS)
  );
}

function validateCosmeticSectionFields(value) {
  return (
    value.section === APPEARANCE_SECTION &&
    value.value_version === APPEARANCE_VALUE_VERSION &&
    isNonnegativeInteger(value.revision) &&
    typeof value.dirty === "boolean" &&
    isExactObject(value.value, ["theme"]) &&
    isOneOf(value.value.theme, THEMES)
  );
}

function validateShellReadyResult(value) {
  return isExactObject(value, ["acknowledged"]) && value.acknowledged === true;
}

function validateReadinessEchoResult(value) {
  return isExactObject(value, ["acknowledged"])
    && typeof value.acknowledged === "boolean";
}

function presentTerminalUpdate(task, snapshot) {
  if (task.stopped || task.terminal || taskDrains.get(task.taskId) !== task) {
    return;
  }
  task.pendingTerminalUpdate ??= freezeJsonValue(snapshot);
  if (task.terminalPresentationInProgress) {
    return;
  }
  task.terminalPresentationInProgress = true;
  try {
    task.acceptUpdate(task.pendingTerminalUpdate);
  } catch (_error) {
    task.terminalPresentationInProgress = false;
    reportTaskRefusal(
      task,
      new TerminalPresentationError(() => retryTerminalPresentation(task)),
    );
    return;
  }
  task.terminalPresentationInProgress = false;
  task.snapshotRevision = task.pendingTerminalUpdate.revision;
  task.pendingTerminalUpdate = null;
  task.terminal = true;
  beginTaskRelease(task);
}

function retryTerminalPresentation(task) {
  if (
    task.stopped ||
    task.terminal ||
    task.pendingTerminalUpdate === null ||
    taskDrains.get(task.taskId) !== task
  ) {
    return;
  }
  presentTerminalUpdate(task, task.pendingTerminalUpdate);
}

function refuseTaskDrain(task, active, error) {
  if (!isCurrentTaskDrain(task, active)) {
    return;
  }
  task.active = null;
  if (error instanceof BridgeCommandError) {
    if (!isUncertainTaskCommandFailure(error)) {
      stopTaskWithRefusal(task, error);
      return;
    }
  }
  const failureIndex = task.transportFailures;
  if (failureIndex >= DRAIN_RECOVERY_DELAYS_MS.length) {
    stopTaskWithRefusal(task, new BridgeTransportError());
    return;
  }
  task.transportFailures += 1;
  rearmTask(task, DRAIN_RECOVERY_DELAYS_MS[failureIndex]);
}

function stopTaskWithRefusal(task, error) {
  task.suspended = true;
  task.epoch += 1;
  task.active?.control.cancel();
  task.active = null;
  cancelTaskArm(task);
  reportTaskRefusal(task, error, () => retryTaskDrain(task));
}

function retryTaskDrain(task) {
  if (
    task.stopped || !task.suspended || task.terminal ||
    taskDrains.get(task.taskId) !== task || taskCloseFences.has(task.taskId)
  ) return false;
  task.suspended = false;
  task.recoveryPending = true;
  task.transportFailures = 0;
  rearmTask(task);
  return true;
}

function reportTaskRefusal(task, error, retry = null) {
  try {
    task.acceptRefusal(error, retry);
  } catch (_callbackError) {
    // Presentation failure cannot mutate retained native authority.
  }
}

function cloneJsonValue(value) {
  if (Array.isArray(value)) {
    return value.map((item) => cloneJsonValue(item));
  }
  if (value !== null && typeof value === "object") {
    const clone = {};
    for (const [key, item] of Object.entries(value)) {
      clone[key] = cloneJsonValue(item);
    }
    return clone;
  }
  return value;
}

function freezeJsonValue(value) {
  if (value !== null && typeof value === "object") {
    for (const item of Object.values(value)) {
      freezeJsonValue(item);
    }
    Object.freeze(value);
  }
  return value;
}

function stopTask(task) {
  task.stopped = true;
  task.epoch += 1;
  task.active?.control.cancel();
  task.active = null;
  cancelTaskArm(task);
  releaseQueue.delete(task);
  task.releaseEpoch += 1;
  task.releaseControl?.cancel();
  task.releaseControl = null;
  if (taskDrains.get(task.taskId) === task) {
    taskDrains.delete(task.taskId);
  }
}

function beginTaskRelease(task) {
  if (task.releaseControl !== null) {
    return;
  }
  releaseQueue.add(task);
  sendQueuedReleases();
}

// Many sessions can end together, more than the browser's attempts could hold.
// Runs again when a release leaves and when any attempt retires.
function sendQueuedReleases() {
  for (const task of releaseQueue) {
    if (releasesOpen >= RELEASE_MAX_OPEN || commandAttempts.size >= COMMAND_MAX_ATTEMPTS) return;
    releaseQueue.delete(task);
    runTaskRelease(task);
  }
}

function runTaskRelease(task) {
  if (
    task.stopped ||
    !task.terminal ||
    task.sessionReleased ||
    taskDrains.get(task.taskId) !== task
  ) {
    return;
  }
  const epoch = task.releaseEpoch + 1;
  task.releaseEpoch = epoch;
  // Its place among the open releases, given up once: when it settles, or when
  // its reply is late, so a stalled one cannot hold back the rest. A late one
  // still holds its attempt.
  let open = true;
  releasesOpen += 1;
  const leave = () => {
    if (!open) return;
    open = false;
    releasesOpen -= 1;
    queueMicrotask(sendQueuedReleases);
  };
  let control;
  try {
    control = createDispatchAttempt(
      "release_terminal_session",
      Object.freeze({ task_id: task.taskId, session_id: task.sessionId, terminal_revision: task.snapshotRevision }),
      (value) => validateTaskReleaseResult(value, task),
      SESSION_RELEASE_TIMEOUT_MS,
      whenBridgeReady,
      true,
      (status) => {
        if (["pending", "unavailable"].includes(status.state)) leave();
        if (!isCurrentTaskRelease(task, epoch)) return;
        try {
          task.acceptReleaseDelay?.(task.taskId, task.sessionId, status);
        } catch (_error) { /* Presentation cannot change release custody. */ }
      },
    );
  } catch (_error) {
    leave();
    refuseTaskRelease(task, epoch, new BridgeTransportError());
    return;
  }
  void control.promise.then(leave, leave);
  task.releaseControl = control;
  void control.promise.then(
    (value) => settleTaskRelease(task, epoch, value),
    (error) => refuseTaskRelease(task, epoch, error),
  );
}

function isCurrentTaskRelease(task, epoch) {
  return (
    !task.stopped &&
    task.terminal &&
    !task.sessionReleased &&
    taskDrains.get(task.taskId) === task &&
    task.releaseEpoch === epoch
  );
}

function settleTaskRelease(task, epoch, released) {
  taskSettled?.();
  if (!isCurrentTaskRelease(task, epoch)) {
    return;
  }
  task.releaseControl = null;
  task.sessionReleased = true;
  if (task.acceptRelease !== null) {
    try {
      task.acceptRelease(task.taskId, task.sessionId, released.scan_unread, released.check_unanswered,
        released.mismatch_cleared);
    } catch (_error) {
      reportTaskRefusal(
        task,
        new BridgeTransportError("The completed task could not be presented."),
      );
    }
  }
}

function refuseTaskRelease(task, epoch, error) {
  if (!isCurrentTaskRelease(task, epoch)) {
    return;
  }
  task.releaseControl = null;
  // A busy host refused it unread, so nothing happened: it waits as a refused
  // poll does, then queues again. No other failure is repeated.
  if (error instanceof BridgeCommandError && error.code === "bridge_busy"
      && task.releaseRefusals < DRAIN_RECOVERY_DELAYS_MS.length) {
    setTimeout(() => beginTaskRelease(task), DRAIN_RECOVERY_DELAYS_MS[task.releaseRefusals]);
    task.releaseRefusals += 1;
    return;
  }
  task.releaseRefusals = 0;
  if (error instanceof OutcomeUnavailableError) {
    reportTaskRefusal(task, new TerminalSessionReleaseError(null, true));
    return;
  }
  reportTaskRefusal(task, new TerminalSessionReleaseError(() => beginTaskRelease(task)));
}

function isUncertainTaskCommandFailure(error) {
  return (
    error instanceof BridgeCommandError &&
    ["bridge_busy", "internal_error", "observation_conflict"].includes(error.code)
  );
}

function validateTaskReleaseResult(value, task) {
  return (
    isExactObject(value, ["task_id", "session_id", "scan_unread", "check_unanswered", "mismatch_cleared"]) &&
    value.task_id === task.taskId &&
    value.session_id === task.sessionId &&
    typeof value.scan_unread === "boolean" &&
    typeof value.check_unanswered === "boolean" &&
    [null, true, false].includes(value.mismatch_cleared)
  );
}

function delay(milliseconds) {
  return new Promise((resolve) => {
    setTimeout(resolve, milliseconds);
  });
}

function validPercentage(value) {
  return value === null || (typeof value === "number" && Number.isFinite(value)
    && value >= 0 && value <= 100);
}

function validEstimate(value) {
  return value === null || (typeof value === "number" && Number.isFinite(value)
    && value >= 0);
}

function validateTaskSnapshot(snapshot, task) {
  if (!isExactObject(snapshot, [
    ...(snapshot?.unsaved === true ? ["unsaved"] : []),
    ...(snapshot?.lifecycle_state === "paused" && typeof snapshot.resume_notice === "string"
      && snapshot.resume_notice.length > 0 && snapshot.resume_notice.length <= 512
      && isValidUnicode(snapshot.resume_notice) ? ["resume_notice"] : []),
    "wire_version", "task_id", "session_id", "revision", "session_state",
    "verify_entered", "lifecycle_changes", "loss_count",
    "lifecycle_state", "external_wait", "phase", "active_item", "last_settled_operation_id",
    "last_settled_integrity_item_id", "progress_inconsistent", "live_audit_degraded",
    "presentation", "gap_first_missed_seq", "terminal_result", "started_at", "ended_at",
    "session_progress", "can_pause", "can_resume", "can_stop",
  ]) || snapshot.wire_version !== 8 || typeof snapshot.verify_entered !== "boolean"
    || !isNonnegativeInteger(snapshot.lifecycle_changes) || !isNonnegativeInteger(snapshot.loss_count)
    || snapshot.task_id !== task.taskId
    || snapshot.session_id !== task.sessionId || !isNonnegativeInteger(snapshot.revision)
    || (task.snapshotRevision !== null && snapshot.revision < task.snapshotRevision)
    || !isOneOf(snapshot.session_state, ["active", ...TERMINAL_STATES])
    || !isOneOf(snapshot.lifecycle_state, SESSION_LIFECYCLE_STATES)
    || typeof snapshot.external_wait !== "boolean"
    || (snapshot.external_wait && snapshot.lifecycle_state !== "pending")
    || (snapshot.session_state !== "active" && snapshot.lifecycle_state !== snapshot.session_state)
    || !(snapshot.phase === null || (typeof snapshot.phase === "string"
      && snapshot.phase.length > 0 && isValidUnicode(snapshot.phase)))
    || !(snapshot.last_settled_operation_id === null
      || isBoundedV5Text(snapshot.last_settled_operation_id, true))
    || !(snapshot.last_settled_integrity_item_id === null
      || isBoundedV5Text(snapshot.last_settled_integrity_item_id, true))
    || typeof snapshot.progress_inconsistent !== "boolean"
    || !isNullableNonnegativeInteger(snapshot.gap_first_missed_seq)
    || snapshot.gap_first_missed_seq === 0
    || !(snapshot.started_at === null || isUtcTimestamp(snapshot.started_at))
    || !(snapshot.ended_at === null || isUtcTimestamp(snapshot.ended_at))) return false;
  // Capabilities are server-derived; admit only what the control matrix
  // produces for the lifecycle: progress and actions only while it is live,
  // resume from paused or interrupted, stop unless canceling, and pause only
  // while running (when the kind supports it).
  const lifecycle = snapshot.lifecycle_state;
  const live = snapshot.session_state === "active" && !isOneOf(lifecycle, TERMINAL_STATES);
  if (!(live ? isOneOf(snapshot.session_progress, ["none", "continuation"])
    : snapshot.session_progress === null)
    || typeof snapshot.can_pause !== "boolean" || typeof snapshot.can_resume !== "boolean"
    || typeof snapshot.can_stop !== "boolean"
    || snapshot.can_resume !== (live && isOneOf(lifecycle, ["paused", "interrupted"]))
    || snapshot.can_stop !== (live && lifecycle !== "canceling")
    || (snapshot.can_pause && (lifecycle !== "running"
      || snapshot.session_progress !== "continuation"))) return false;
  // The live audit warning is advisory and never outlives the live session.
  if (typeof snapshot.live_audit_degraded !== "boolean"
    || (snapshot.live_audit_degraded && (!live || snapshot.terminal_result !== null))) return false;
  if (snapshot.session_state === "active" && snapshot.ended_at !== null) return false;
  if (snapshot.session_state !== "active" && (snapshot.ended_at === null
    || snapshot.phase !== null || snapshot.active_item !== null)) return false;
  const active = snapshot.active_item;
  if (active !== null && (!isExactObject(active, ["item_id", "item_type"])
    || typeof active.item_id !== "string" || active.item_id.length === 0
    || !isValidUnicode(active.item_id)
    || !isOneOf(active.item_type, ["operation", "integrity"]))) return false;
  const display = snapshot.presentation;
  if (!isExactObject(display, [
    "item_percent", "items_done", "items_total",
    "value", "determinate", "indeterminate",
    "throughput_bytes_per_second", "eta_seconds",
  ]) || !validPercentage(display.item_percent)
    || !isNullableNonnegativeInteger(display.items_done)
    || !isNullableNonnegativeInteger(display.items_total)
    || !validPercentage(display.value) || display.value === null
    || typeof display.determinate !== "boolean"
    || typeof display.indeterminate !== "boolean"
    || !validEstimate(display.throughput_bytes_per_second)
    || !validEstimate(display.eta_seconds)) return false;
  const result = snapshot.terminal_result;
  if (result !== null && !validateOperationResultView(result)) return false;
  if (snapshot.session_state === "active" && result !== null) return false;
  if (snapshot.session_state !== "active" && result === null) return false;
  if (result !== null && snapshot.session_state !== (result.canceled ? "canceled" : result.filesystem)) return false;
  return true;
}

function validateCancellationTruth(status, disposition, canceled, phases) {
  const execute = phases.find((phase) => phase.phase === "execute");
  const verify = phases.find((phase) => phase.phase === "verify");
  if (status === "canceled" && (!canceled || execute?.status === "completed")) {
    return false;
  }
  if (status === "refused") {
    return !canceled && disposition === "unrun";
  }
  if (canceled && (status === "completed" || status === "failed")) {
    return (
      disposition === "ran" &&
      execute?.status === status &&
      verify?.status === "canceled"
    );
  }
  return true;
}

function validateOperationResultView(value) {
  if (
    !isExactObject(value, [
      "headline",
      "filesystem",
      "integrity",
      "recording",
      "audit",
      "disposition",
      "canceled",
      "phases",
      "bytes_done",
      "bytes_total",
      "error",
      "recording_degraded_items",
      "recording_issues",
      "omitted_detail_count",
      "presentation_omitted_detail_count",
      "review_refusal",
    ]) ||
    !isOneOf(value.headline, RESULT_HEADLINES) ||
    !isOneOf(value.filesystem, TERMINAL_STATES) ||
    !isOneOf(value.integrity, RESULT_INTEGRITY_STATES) ||
    !isOneOf(value.recording, RECORDING_STATES) ||
    !isOneOf(value.audit, RECORDING_STATES) ||
    !isOneOf(value.disposition, DISPOSITIONS) ||
    typeof value.canceled !== "boolean" ||
    !Array.isArray(value.phases) ||
    value.phases.length > 3 ||
    !value.phases.every(validatePhaseResultV5) ||
    new Set(value.phases.map((phase) => phase.phase)).size !==
      value.phases.length ||
    !isScalar64(value.bytes_done) ||
    !isScalar64(value.bytes_total) ||
    BigInt(value.bytes_done) > BigInt(value.bytes_total) ||
    !(value.error === null || isBoundedV5Text(value.error, false)) ||
    !isNonnegativeInteger(value.recording_degraded_items) ||
    !Array.isArray(value.recording_issues) ||
    value.recording_issues.length > 5 ||
    !value.recording_issues.every(validateRecordingIssueV5) ||
    new Set(value.recording_issues.map((issue) => issue.reason)).size !==
      value.recording_issues.length ||
    !isNonnegativeInteger(value.omitted_detail_count) ||
    !isNonnegativeInteger(value.presentation_omitted_detail_count) ||
    !(
      value.review_refusal === null ||
      validateReviewFactV5(value.review_refusal)
    )
  ) {
    return false;
  }
  const expectedRecording =
    value.recording_degraded_items > 0 || value.recording_issues.length > 0
      ? "degraded"
      : "ok";
  if (
    value.recording !== expectedRecording ||
    !validateCancellationTruth(
      value.filesystem, value.disposition, value.canceled, value.phases,
    )
  ) {
    return false;
  }
  return (
    value.review_refusal === null ||
    (value.filesystem === "refused" &&
      value.disposition === "unrun" &&
      !value.canceled &&
      value.bytes_done === "0" &&
      value.bytes_total === "0" &&
      value.phases.length === 0 &&
      value.recording_degraded_items === 0 &&
      value.recording_issues.length === 0 &&
      value.omitted_detail_count === 0 &&
      value.presentation_omitted_detail_count === 0 &&
      value.error === null)
  );
}


function validatePhaseResultV5(value) {
  return (
    isExactObject(value, [
      "phase",
      "status",
      "items_done",
      "items_total",
      "bytes_done",
      "bytes_total",
      "error",
    ]) &&
    isBoundedV5Text(value.phase, true) &&
    isOneOf(value.status, PHASE_STATES) &&
    isNonnegativeInteger(value.items_done) &&
    isNullableNonnegativeInteger(value.items_total) &&
    isScalar64(value.bytes_done) &&
    (value.bytes_total === null || isScalar64(value.bytes_total)) &&
    (value.items_total === null || value.items_done <= value.items_total) &&
    (value.bytes_total === null ||
      BigInt(value.bytes_done) <= BigInt(value.bytes_total)) &&
    (value.error === null || isBoundedV5Text(value.error, false))
  );
}

function validateRecordingIssueV5(value) {
  return (
    isExactObject(value, ["reason", "detail"]) &&
    isOneOf(value.reason, TASK_RECORDING_REASONS_V5) &&
    (value.detail === null || isBoundedV5Text(value.detail, false))
  );
}

function validateReviewFactV5(value) {
  if (
    !isExactObject(value, [
      "reason",
      "tree_kind",
      "population",
      "axis",
      "row_limit",
      "byte_limit",
    ]) ||
    value.reason !== "review_fact_limit_exceeded" ||
    !["plan", "inventory"].includes(value.tree_kind) ||
    !["domain", "informational"].includes(value.population) ||
    !["rows", "retained-bytes", "logical-bytes"].includes(value.axis) ||
    !(value.row_limit === null || isNonnegativeInteger(value.row_limit)) ||
    !(value.byte_limit === null || isScalar64(value.byte_limit))
  ) {
    return false;
  }
  if (value.axis === "rows") {
    return (value.row_limit === 120000 || value.row_limit === 150000) && value.byte_limit === null;
  }
  if (value.row_limit !== null || value.byte_limit === null) {
    return false;
  }
  if (value.axis === "logical-bytes") {
    return (
      value.tree_kind === "plan" &&
      value.population === "domain" &&
      value.byte_limit === "9223372036854775807"
    );
  }
  const expected =
    value.tree_kind === "plan" && value.population === "domain"
      ? "134217728"
      : "201326592";
  return value.byte_limit === expected;
}


function isScalar64(value) {
  return (
    typeof value === "string" &&
    /^(?:0|[1-9][0-9]*)$/.test(value) &&
    BigInt(value) <= 9223372036854775807n
  );
}

function isBoundedV5Text(value, nonempty) {
  return (
    typeof value === "string" &&
    isValidUnicode(value) &&
    (!nonempty || value.length > 0) &&
    new TextEncoder().encode(value).length <= 1024
  );
}

function isBoundedPath(value) {
  return typeof value === "string" && value.length > 0
    && value.length <= 32767 && isValidUnicode(value);
}

function isNonnegativeInteger(value) {
  return Number.isSafeInteger(value) && value >= 0;
}

function isNullableNonnegativeInteger(value) {
  return value === null || isNonnegativeInteger(value);
}

function isOneOf(value, choices) {
  return typeof value === "string" && choices.includes(value);
}

function isUtcTimestamp(value) {
  if (typeof value !== "string") {
    return false;
  }
  const match = /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]{6})?\+00:00$/.exec(value);
  // Without multiline mode, $ matches only the end of the input.
  if (match === null || match[0] !== value) {
    return false;
  }
  const [year, month, day, hour, minute, second] = match.slice(1).map(Number);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  return (
    year >= 1 &&
    month >= 1 && month <= 12 &&
    day >= 1 && day <= days[month - 1] &&
    hour < 24 && minute < 60 && second < 60
  );
}

function isPlainJsonObject(value) {
  return (
    value !== null &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    Object.getPrototypeOf(value) === Object.prototype
  );
}

function isExactObject(value, keys) {
  if (
    value === null ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    Object.getPrototypeOf(value) !== Object.prototype
  ) {
    return false;
  }
  const actual = Object.keys(value);
  return actual.length === keys.length && keys.every((key) => actual.includes(key));
}

function requireTaskId(taskId, operation) {
  if (typeof taskId !== "string" || !TASK_PATTERN.test(taskId)) {
    throw new TypeError(`${operation} requires a task id`);
  }
}

function isNodeId(value) {
  return typeof value === "string" && /^node-[0-9a-f]{32}$/.test(value);
}

const INVENTORY_FILTERS = new Set([
  "present", "unverified", "verified", "modified", "reappeared", "unsupported",
  "missing", "mismatched", "acknowledged", "notice", "recall",
]);

function isPlanViewGesture(value) {
  const filters = new Set([
    "copy", "mkdir", "move", "rename", "update", "move_update",
    "trash", "delete", "noop", "blocked", "error", "unsupported", "notice", "recall",
  ]);
  return isTreeViewGesture(value, filters);
}

function isSearchQuery(value) {
  return isValidUnicode(value) && new TextEncoder().encode(value).length <= 65536;
}

function isTreeViewGesture(value, filters, columns = ["path", "filename", "size", "mtime"]) {
  return isExactObject(value, [
    "searchQuery", "filters", "sortColumn", "sortDirection",
    "collapseNodeId", "collapsed",
  ]) && isSearchQuery(value.searchQuery)
    && Array.isArray(value.filters) && value.filters.length <= filters.size
    && value.filters.every((item) => filters.has(item))
    && new Set(value.filters).size === value.filters.length
    && columns.includes(value.sortColumn)
    && ["ascending", "descending"].includes(value.sortDirection)
    && !(value.sortColumn === "path" && value.sortDirection !== "ascending")
    && (value.collapseNodeId === null || isNodeId(value.collapseNodeId))
    && (value.collapsed === null || typeof value.collapsed === "boolean")
    && ((value.collapseNodeId === null) === (value.collapsed === null));
}

function validateInventoryRollup(value) {
  const counts = ["domain_count", "file_count", "present", "unverified", "verified", "modified",
    "reappeared", "unsupported", "missing", "mismatched", "acknowledged"];
  return isExactObject(value, [...counts, "size", "size_overflow", "size_partial"])
    && counts.every((key) => isNonnegativeInteger(value[key]))
    && (value.size === null || isScalar64(value.size))
    && typeof value.size_overflow === "boolean" && typeof value.size_partial === "boolean"
    && (value.size_overflow === (value.size === null));
}

function validateRecallSummary(value) {
  return isExactObject(value, ["file_count", "size", "size_overflow", "size_partial"])
    && isNonnegativeInteger(value.file_count)
    && (value.size === null || isScalar64(value.size))
    && typeof value.size_overflow === "boolean" && typeof value.size_partial === "boolean"
    && value.size_overflow === (value.size === null);
}

function validateInventorySummary(value) {
  return isExactObject(value, ["disposition", "task_id", "request_id", "location_id", "view_revision",
    "root_path", "scan_request_id", "scan_complete", "scan_scope", "observed_count", "missing_count", "warning_count", "rollup", "recall", "recall_item_count",
    "visible_row_count", "matched_item_count", "search_query", "filters", "sort_column", "sort_direction", "collapsed_count",
    "selected_file_count", "selectable_file_count", "hidden_selected_file_count", "selection",
    "scope_selectable_file_count", "scope_selected_file_count", "highlight_revision",
    "highlight_anchor_node_id", "highlight_focus_node_id", "highlight_focus_visible_index", "highlighted_count"])
    && ["opened", "current", "conflict", "noop"].includes(value.disposition)
    && typeof value.task_id === "string" && TASK_PATTERN.test(value.task_id)
    && typeof value.request_id === "string" && ID_PATTERN.test(value.request_id)
    && isScalar64(value.location_id) && value.location_id !== "0"
    && ["view_revision", "warning_count", "visible_row_count", "matched_item_count", "collapsed_count"]
      .every((key) => isNonnegativeInteger(value[key]))
    && (value.root_path === null || isBoundedPath(value.root_path))
    && (value.scan_request_id === null
      ? [value.scan_complete, value.scan_scope, value.observed_count, value.missing_count, value.recall].every((fact) => fact === null)
      : typeof value.scan_request_id === "string" && ID_PATTERN.test(value.scan_request_id)
    && [value.observed_count, value.missing_count].every(isNonnegativeInteger)
    && isExactObject(value.scan_scope, ["kind", "path"])
    && (["location", "selection"].includes(value.scan_scope.kind)
      ? value.scan_scope.path === null
      : ["item", "folder"].includes(value.scan_scope.kind) && isBoundedPath(value.scan_scope.path))
    && typeof value.scan_complete === "boolean" && validateRecallSummary(value.recall)) && validateInventoryRollup(value.rollup)
    && isNonnegativeInteger(value.recall_item_count)
    && value.matched_item_count <= value.rollup.domain_count + value.warning_count
    && [value.selected_file_count, value.selectable_file_count, value.hidden_selected_file_count].every(isNonnegativeInteger)
    && [value.scope_selectable_file_count, value.scope_selected_file_count,
      value.highlight_revision, value.highlighted_count].every(isNonnegativeInteger)
    && [value.highlight_anchor_node_id, value.highlight_focus_node_id].every((id) => id === null || isNodeId(id))
    && isNullableNonnegativeInteger(value.highlight_focus_visible_index)
    && (value.highlight_focus_visible_index === null || value.highlight_focus_visible_index < value.visible_row_count)
    && value.selected_file_count <= value.selectable_file_count
    && value.hidden_selected_file_count <= value.selected_file_count
    && value.selectable_file_count === value.rollup.file_count
    && value.scope_selected_file_count <= value.scope_selectable_file_count
    && value.scope_selectable_file_count <= value.selectable_file_count
    && value.scope_selected_file_count === value.selected_file_count - value.hidden_selected_file_count
    && value.selection === (value.scope_selected_file_count === 0 ? "none"
      : value.scope_selected_file_count === value.scope_selectable_file_count ? "all" : "partial")
    && isTreeViewGesture({searchQuery: value.search_query, filters: value.filters,
      sortColumn: value.sort_column, sortDirection: value.sort_direction,
      collapseNodeId: null, collapsed: null}, INVENTORY_FILTERS);
}

function validateInventoryIntegrity(value, rowIds) {
  return isExactObject(value, ["request_id", "session_id", "mode", "location_id", "revision", "complete", "gap", "outcome", "result", "ended_at", "items"])
    && typeof value.request_id === "string" && ID_PATTERN.test(value.request_id)
    && typeof value.session_id === "string" && ID_PATTERN.test(value.session_id)
    && ["baseline", "verify", "rebaseline"].includes(value.mode)
    && isScalar64(value.location_id) && value.location_id !== "0" && isNonnegativeInteger(value.revision)
    && typeof value.complete === "boolean" && typeof value.gap === "boolean" && !(value.complete && value.gap)
    && (value.complete ? TERMINAL_STATES.includes(value.outcome) && validateOperationResultView(value.result)
        && isUtcTimestamp(value.ended_at)
      : value.outcome === null && value.result === null && value.ended_at === null)
    && Array.isArray(value.items) && value.items.length <= 256 && Array.isArray(rowIds)
    && new Set(value.items.map((item) => item?.row_id)).size === value.items.length
    && value.items.every((item) => {
      if (!isPlainJsonObject(item)) return false;
      const {row_id: rowId, ...fact} = item;
      return isScalar64(rowId) && rowId !== "0" && rowIds.includes(rowId) && validateIntegrityCompact(fact);
    });
}

function validateInventoryWindow(value) {
  const anchored = isPlainJsonObject(value) && Object.prototype.hasOwnProperty.call(value, "anchor_node_id");
  return isExactObject(value, ["disposition", "view_revision", "highlight_revision", "offset", "total", "rows", ...(isPlainJsonObject(value) && Object.prototype.hasOwnProperty.call(value, "integrity") ? ["integrity"] : []), ...(anchored ? ["anchor_node_id", "anchor_visible_index"] : [])])
    && (!Object.prototype.hasOwnProperty.call(value, "integrity") || (Array.isArray(value.rows) && validateInventoryIntegrity(value.integrity, value.rows.map((row) => row?.row_id))))
    && ["current", "conflict"].includes(value.disposition)
    && [value.view_revision, value.highlight_revision, value.offset, value.total].every(isNonnegativeInteger)
    && Array.isArray(value.rows) && value.rows.length <= 256
    && (value.disposition !== "conflict" || (value.rows.length === 0 && value.total === 0))
    && value.rows.every((row, index) => validateInventoryRow(row)
      && row.visible_index === value.offset + index && row.visible_index < value.total)
    && new Set(value.rows.map((row) => row.node_id)).size === value.rows.length
    && (!anchored || (isNodeId(value.anchor_node_id) && isNullableNonnegativeInteger(value.anchor_visible_index)
      && (value.anchor_visible_index === null || value.anchor_visible_index < value.total)
      && value.rows.every(row => (row.node_id === value.anchor_node_id) === (row.visible_index === value.anchor_visible_index))));
}

const INVENTORY_PROVENANCE = Object.freeze(["copy", "readback", "verify", "adopted"]);

function validateInventoryRow(value) {
  return isExactObject(value, ["node_id", "display", "depth", "is_container", "visible_index",
    "parent_visible_index", "first_child_visible_index", "position_in_set", "set_size", "expanded",
    "row_kind", "row_id", "presence", "verification_state", "has_baseline", "recorded_checksum", "checksum_provenance", "acknowledged",
    "reappeared", "size", "mtime_ns", "rollup", "warning", "selectable", "selection", "highlighted", "recall"])
    && isNodeId(value.node_id) && isValidUnicode(value.display) && value.display.length <= 300
    && [value.depth, value.visible_index, value.position_in_set, value.set_size].every(isNonnegativeInteger)
    && value.position_in_set > 0 && value.position_in_set <= value.set_size
    && [value.parent_visible_index, value.first_child_visible_index].every(isNullableNonnegativeInteger)
    && (value.parent_visible_index === null || value.parent_visible_index < value.visible_index)
    && (value.first_child_visible_index === null || value.first_child_visible_index > value.visible_index)
    && typeof value.is_container === "boolean" && (value.expanded === null || typeof value.expanded === "boolean")
    && ["folder", "subject", "notice"].includes(value.row_kind)
    && (value.row_id === null || (isScalar64(value.row_id) && value.row_id !== "0"))
    && (value.presence === null || ["present", "missing", "unsupported"].includes(value.presence))
    && (value.verification_state === null || ["unverified", "verified", "modified", "mismatched"].includes(value.verification_state))
    && ((value.row_id === null) === (value.presence === null))
    && ((value.row_id === null) === (value.verification_state === null))
    && [value.has_baseline, value.acknowledged, value.reappeared, value.highlighted, value.recall].every((item) => typeof item === "boolean")
    && (value.recorded_checksum === null || (typeof value.recorded_checksum === "string" && /^[0-9a-f]{32}$/.test(value.recorded_checksum)))
    && value.has_baseline === (value.recorded_checksum !== null)
    && (value.has_baseline ? isOneOf(value.checksum_provenance, INVENTORY_PROVENANCE) : value.checksum_provenance === null)
    && [value.size, value.mtime_ns].every((item) => item === null || isScalar64(item))
    && validateInventoryRollup(value.rollup)
    && typeof value.selectable === "boolean" && (!value.selectable || value.rollup.file_count > 0)
    && ["none", "partial", "all"].includes(value.selection)
    && (value.selectable || value.selection === "none")
    && (value.is_container || value.selection !== "partial")
    && (value.warning === null || (isExactObject(value.warning, ["code", "detail"])
      && isScanWarningCode(value.warning.code)
      && isValidUnicode(value.warning.detail) && value.warning.detail.length <= 300))
    && ((value.row_kind === "notice") === (value.warning !== null))
    && (value.warning === null || (value.row_id === null && !value.is_container && !value.selectable));
}

function validateInventorySubject(value) {
  return isExactObject(value, ["kind", "size", "mtime_ns", "file_identity"])
    && ["file", "directory"].includes(value.kind) && isScalar64(value.size) && isScalar64(value.mtime_ns)
    && (value.file_identity === null || (isExactObject(value.file_identity, ["volume_serial", "file_index"])
      && isValidUnicode(value.file_identity.volume_serial) && value.file_identity.volume_serial.length > 0
      && typeof value.file_identity.file_index === "string" && /^(?:0|[1-9][0-9]*)$/.test(value.file_identity.file_index)
      && BigInt(value.file_identity.file_index) <= 340282366920938463463374607431768211455n));
}

function isScanWarningCode(value) {
  return ["root_unavailable", "volume_unavailable", "access_denied", "disappeared",
    "enumeration_error", "path_unrepresentable", "case_collision", "duplicate_identity",
    "multi_link", "placeholder", "reparse_point", "unknown_type", "scalar_unrepresentable"].includes(value);
}

function validateInventoryDetail(value) {
  if (!isExactObject(value, ["disposition", "view_revision", "node_id", "snapshot", "detail", ...(isPlainJsonObject(value) && Object.prototype.hasOwnProperty.call(value, "integrity") ? ["integrity"] : [])])
      || (Object.prototype.hasOwnProperty.call(value, "integrity") && (!validateInventoryIntegrity(value.integrity, [value.detail?.row?.row_id])
        || value.integrity.location_id !== value.detail?.row?.location_id))
      || !["current", "conflict", "unavailable"].includes(value.disposition)
      || !isNonnegativeInteger(value.view_revision) || !isNodeId(value.node_id)) return false;
  if (value.disposition !== "current") return value.detail === null && value.snapshot === null;
  const snapshot = value.snapshot;
  if (!isExactObject(snapshot, ["path", "warning"])
    || !(snapshot.path === null || snapshot.path === "" || isBoundedPath(snapshot.path))
    || !(snapshot.warning === null || (isExactObject(snapshot.warning, ["code", "detail"])
      && isScanWarningCode(snapshot.warning.code) && isValidUnicode(snapshot.warning.detail)
      && new TextEncoder().encode(snapshot.warning.detail).length <= 1024))) return false;
  if (value.detail === null) return snapshot.warning !== null || snapshot.path !== null;
  if (snapshot.warning !== null || snapshot.path === null) return false;
  const detail = value.detail;
  if (!isExactObject(detail, ["row", "observed", "attestation"])) return false;
  const row = detail.row;
  const times = ["last_observed_at", "last_verified_at", "missing_since", "acknowledged_at", "reappeared_at", "verification_invalidated_at"];
  if (!isExactObject(row, ["row_id", "location_id", "path", "path_key", "entry_kind", "presence",
    "size", "mtime_ns", "has_baseline", ...times, "unsupported_reason", "verification_state", "verification_invalidated_reason"])
    || !isScalar64(row.row_id) || row.row_id === "0" || !isScalar64(row.location_id) || row.location_id === "0"
    || !isBoundedPath(row.path) || !isValidUnicode(row.path_key)
    || ![null, "file", "directory"].includes(row.entry_kind) || !["present", "missing", "unsupported"].includes(row.presence)
    || !["unverified", "verified", "modified", "mismatched"].includes(row.verification_state)
    || ![row.size, row.mtime_ns].every((item) => item === null || isScalar64(item))
    || typeof row.has_baseline !== "boolean" || !times.every((key) => row[key] === null || isUtcTimestamp(row[key]))
    || ![row.unsupported_reason, row.verification_invalidated_reason].every((item) => item === null || isValidUnicode(item))
    || (detail.observed !== null && !validateInventorySubject(detail.observed))
    || row.has_baseline !== (detail.attestation !== null)) return false;
  if (detail.attestation === null) return true;
  if (!isExactObject(detail.attestation, ["content", "subject"]) || !validateInventorySubject(detail.attestation.subject)) return false;
  const content = detail.attestation.content;
  return isExactObject(content, ["algorithm", "digest", "size", "provenance", "observed_at"])
    && content.algorithm === "xxh3_128" && typeof content.digest === "string" && /^[0-9a-f]{32}$/.test(content.digest)
    && isScalar64(content.size) && content.size === detail.attestation.subject.size
    && isOneOf(content.provenance, INVENTORY_PROVENANCE) && isUtcTimestamp(content.observed_at);
}

function validatePlanViewSummary(value) {
  return isExactObject(value, [
    "disposition", "task_id", "request_id", "view_revision",
    "selection_revision", "selection_state", "highlight_revision",
    "highlight_anchor_node_id", "highlight_focus_node_id",
    "highlight_focus_visible_index", "highlighted_count",
    "source_path", "target_path",
    "selected_operation_count", "selectable_operation_count", "operation_count",
    "filter_counts", "recall",
    "scope_selected_operation_count", "scope_selectable_operation_count",
    "preflight_ready", "preflight_refusal_count", "insufficient_space", "warning_count",
    "requires_destructive_confirmation", "destructive_operation_count",
    "destructive_operation_counts", "irreversible_operation_count",
    "irreversible_update_count", "required_bytes",
    "visible_row_count", "matched_item_count", "search_query", "filters", "sort_column",
    "sort_direction", "collapsed_count", "execution",
  ])
    && ["opened", "current", "applied", "noop", "conflict", "in-flight", "frozen"]
      .includes(value.disposition)
    && typeof value.task_id === "string" && TASK_PATTERN.test(value.task_id)
    && typeof value.request_id === "string" && ID_PATTERN.test(value.request_id)
    && [value.view_revision, value.selection_revision,
      value.highlight_revision, value.highlighted_count,
      value.selected_operation_count, value.selectable_operation_count,
      value.operation_count, value.scope_selected_operation_count,
      value.scope_selectable_operation_count, value.visible_row_count, value.matched_item_count,
      value.collapsed_count]
      .every(isNonnegativeInteger)
    && (value.highlight_anchor_node_id === null || isNodeId(value.highlight_anchor_node_id))
    && (value.highlight_focus_node_id === null || isNodeId(value.highlight_focus_node_id))
    && (value.highlight_focus_visible_index === null
      || isNonnegativeInteger(value.highlight_focus_visible_index))
    && (value.highlight_focus_node_id !== null
      || value.highlight_focus_visible_index === null)
    && value.scope_selected_operation_count <= value.selected_operation_count
    && isExactObject(value.filter_counts, [
      "all", "copy", "mkdir", "move", "rename", "update", "move_update",
      "trash", "delete", "noop", "blocked", "error", "unsupported", "notice", "recall",
    ])
    && Object.values(value.filter_counts).every(isNonnegativeInteger)
    && value.matched_item_count <= value.filter_counts.all
    && value.filter_counts.all === Object.entries(value.filter_counts)
      .filter(([category]) => category !== "all" && category !== "recall")
      .reduce((total, [, count]) => total + count, 0)
    && isExactObject(value.recall, ["source", "target"])
    && validateRecallSummary(value.recall.source) && validateRecallSummary(value.recall.target)
    && value.operation_count <= value.filter_counts.all
    && typeof value.preflight_ready === "boolean"
    && isNonnegativeInteger(value.preflight_refusal_count)
    && typeof value.insufficient_space === "boolean"
    && (!value.insufficient_space || (!value.preflight_ready && value.preflight_refusal_count > 0))
    && isNonnegativeInteger(value.warning_count)
    && typeof value.requires_destructive_confirmation === "boolean"
    && isNonnegativeInteger(value.destructive_operation_count)
    && isExactObject(value.destructive_operation_counts, [
      "update", "move_update", "trash", "delete",
    ])
    && Object.values(value.destructive_operation_counts).every(isNonnegativeInteger)
    && isNonnegativeInteger(value.irreversible_operation_count)
    && isNonnegativeInteger(value.irreversible_update_count)
    && isScalar64(value.required_bytes)
    && ["reviewing", "committing", "committed", "save_uncertain"].includes(value.selection_state)
    && isValidUnicode(value.source_path) && isValidUnicode(value.target_path)
    && isValidUnicode(value.search_query)
    && Array.isArray(value.filters)
    && value.filters.every((item) => typeof item === "string")
    && ["path", "filename", "size", "mtime"].includes(value.sort_column)
    && ["ascending", "descending"].includes(value.sort_direction)
    && value.selected_operation_count <= value.selectable_operation_count
    && value.scope_selected_operation_count <= value.scope_selectable_operation_count
    && value.scope_selectable_operation_count <= value.selectable_operation_count
    && value.selectable_operation_count <= value.operation_count
    && value.destructive_operation_count <= value.selected_operation_count
    && Object.values(value.destructive_operation_counts)
      .reduce((total, count) => total + count, 0) === value.destructive_operation_count
    && value.irreversible_update_count <= value.destructive_operation_counts.update
    && value.irreversible_operation_count
      === value.destructive_operation_counts.delete + value.irreversible_update_count
    && value.requires_destructive_confirmation
      === (value.destructive_operation_count > 0)
    && validateExecutionSummary(value.execution);
}

function validateExecutionSummary(value) {
  if (!isExactObject(value, [
    "execution_revision", "session_id", "result", "mismatch_cleared", "failed_operation_count",
    "disk_capacity_failure_count", "has_successful_copied_files", "gap", "trash_location", "started_at", "ended_at", "refusal",
  ]) || !isNonnegativeInteger(value.execution_revision)
      || !(value.session_id === null
        || (typeof value.session_id === "string" && ID_PATTERN.test(value.session_id)))) {
    return false;
  }
  const terminalAbsent = value.result === null
    && value.mismatch_cleared === null
    && value.failed_operation_count === null
    && value.disk_capacity_failure_count === null
    && value.has_successful_copied_files === null
    && value.trash_location === null
    && value.started_at === null
    && value.ended_at === null && value.refusal === null;
  const terminalPresent = validateOperationResultView(value.result)
    && typeof value.mismatch_cleared === "boolean"
    && (!value.mismatch_cleared || value.result.headline === "mismatch")
    && isNonnegativeInteger(value.failed_operation_count)
    && isNonnegativeInteger(value.disk_capacity_failure_count)
    && typeof value.has_successful_copied_files === "boolean"
    && value.disk_capacity_failure_count <= value.failed_operation_count
    && isBoundedPath(value.trash_location)
    && (value.started_at === null || isUtcTimestamp(value.started_at))
    && isUtcTimestamp(value.ended_at)
    && (value.result?.filesystem === "refused" && value.result.disposition === "unrun"
      ? validateExecutionRefusal(value.refusal)
      : value.refusal === null);
  return (terminalAbsent || terminalPresent)
    && (value.session_id !== null || terminalAbsent)
    && (value.gap === null || (
      isExactObject(value.gap, [
        "minimum_first_missed_seq", "maximum_first_missed_seq",
      ])
      && isNonnegativeInteger(value.gap.minimum_first_missed_seq)
      && value.gap.minimum_first_missed_seq > 0
      && isNonnegativeInteger(value.gap.maximum_first_missed_seq)
      && value.gap.maximum_first_missed_seq >= value.gap.minimum_first_missed_seq
    ));
}

function validateExecutionRefusal(value) {
  return isExactObject(value, ["origin", "codes"])
    && ["preflight", "commitment", "ledger-replaced", "other"].includes(value.origin)
    && Array.isArray(value.codes) && value.codes.length <= PREFLIGHT_REFUSAL_CODES.length
    && value.codes.every((code) => PREFLIGHT_REFUSAL_CODES.includes(code))
    && new Set(value.codes).size === value.codes.length
    && (value.codes.length > 0) === (value.origin === "preflight");
}

function validateItemRecording(result, recording, reason, detail) {
  if (!RECORDING_STATES.includes(recording)) return false;
  if (recording === "ok") {
    return reason === null && (detail === undefined || detail === null);
  }
  if (!ITEM_RECORDING_REASONS.includes(reason)
      || !(detail === undefined || detail === null || isBoundedV5Text(detail, false))) {
    return false;
  }
  return reason === "record-write-failed"
    ? ["succeeded", "skipped"].includes(result)
    : result === "failed";
}

function validateOperationCompact(value) {
  return isExactObject(value, [
    "result", "reason", "recording", "recording_reason", "detail_omitted_count",
  ]) && ITEM_RESULTS.includes(value.result)
    && (value.reason === null || OPERATION_REASONS.includes(value.reason))
    && validateItemRecording(
      value.result, value.recording, value.recording_reason, undefined,
    )
    && isNonnegativeInteger(value.detail_omitted_count);
}

function validateIntegrityCompact(value) {
  return isExactObject(value, [
    "result", "reason", "recording", "record_disposition", "detail_omitted_count",
  ]) && INTEGRITY_RESULTS.includes(value.result)
    && (value.reason === null || INTEGRITY_REASONS.includes(value.reason))
    && RECORDING_STATES.includes(value.recording)
    && (value.record_disposition === null
      || RECORD_DISPOSITIONS.includes(value.record_disposition))
    && isNonnegativeInteger(value.detail_omitted_count);
}

function validateExecutionEvidence(value) {
  if (!isExactObject(value, ["state", "content"])
      || !EXECUTION_EVIDENCE_STATES.includes(value.state)) return false;
  const exposesContent = ["recorded-copy", "already-verified"].includes(value.state);
  if ((value.content !== null) !== exposesContent) return false;
  if (value.content === null) return true;
  return isExactObject(value.content, [
    "algorithm", "digest", "size", "provenance", "observed_at",
  ]) && value.content.algorithm === "xxh3_128"
    && typeof value.content.digest === "string"
    && /^[0-9a-f]{32}$/.test(value.content.digest)
    && isScalar64(value.content.size)
    && ["copy", "readback", "verify"].includes(value.content.provenance)
    && isUtcTimestamp(value.content.observed_at)
    && (value.state !== "recorded-copy" || value.content.provenance === "copy")
    && (value.state !== "already-verified"
      || ["readback", "verify"].includes(value.content.provenance));
}

function validateExecutionRow(value) {
  return isExactObject(value, [
    "operation", "automatic_verification", "evidence",
  ]) && (value.operation === null || validateOperationCompact(value.operation))
    && (value.automatic_verification === null
      || validateIntegrityCompact(value.automatic_verification))
    && (value.evidence === null || validateExecutionEvidence(value.evidence));
}

function isPlanComponent(value) {
  return typeof value === "string" && value.length > 0 && value.length <= 255
    && isValidUnicode(value) && !/[\\/\u0000]/.test(value);
}

function validatePlanKinds(value) {
  const canonical = value.row_kind === "operation";
  const prior = value.row_kind === "prior-operation";
  if (!canonical && !prior) return value.operation_id === null
    && value.operation_kind === null && value.presentation_kind === null
    && value.prior_name === null;
  if (canonical ? value.operation_id === null : value.operation_id !== null) return false;
  const kinds = ["copy", "update", "move", "move_update", "recase", "mkdir", "trash", "delete", "noop"];
  if (!kinds.includes(value.operation_kind)) return false;
  const validPair = value.operation_kind === "recase"
    ? value.presentation_kind === "rename"
    : value.operation_kind === "move"
      ? ["move", "rename"].includes(value.presentation_kind)
      : value.presentation_kind === value.operation_kind;
  const canonicalRename = canonical && value.presentation_kind === "rename";
  return validPair && (canonicalRename ? isPlanComponent(value.prior_name) : value.prior_name === null);
}

function validatePlanWindowRow(value) {
  return isExactObject(value, [
    "node_id", "display", "depth", "is_container", "visible_index",
    "parent_visible_index", "first_child_visible_index", "position_in_set",
    "set_size", "expanded", "row_kind", "operation_id", "operation_kind",
    "presentation_kind", "prior_name",
    "reason", "blocked_reason", "selection", "highlighted", "recall", "selectable_operation_count",
    "selected_operation_count", "operation_count", "size", "mtime_ns",
    "dependency_count", "risk", "move_peer_id", "move_group", "notice",
    "selection_exclusion_reason", "execution",
  ]) && isNodeId(value.node_id) && isValidUnicode(value.display)
    && value.display.length <= 300
    && isNonnegativeInteger(value.depth) && typeof value.is_container === "boolean"
    && isNonnegativeInteger(value.visible_index)
    && (value.parent_visible_index === null || isNonnegativeInteger(value.parent_visible_index))
    && (value.first_child_visible_index === null || isNonnegativeInteger(value.first_child_visible_index))
    && isNonnegativeInteger(value.position_in_set) && value.position_in_set >= 1
    && isNonnegativeInteger(value.set_size) && value.position_in_set <= value.set_size
    && (value.expanded === null || typeof value.expanded === "boolean")
    && ["folder", "operation", "operation-group", "prior-folder", "prior-operation",
      "prior-operation-group", "prior-group", "notice"].includes(value.row_kind)
    && (value.operation_id === null || (typeof value.operation_id === "string" && ID_PATTERN.test(value.operation_id)))
    && validatePlanKinds(value)
    && (value.reason === null || ["source_only", "metadata_changed", "metadata_match", "identity_rename",
      "identity_rename_changed", "required_directory", "target_only", "directory_cleanup",
      "unsupported", "case_mismatch", "unicode_normalization_mismatch", "case_collision", "type_collision", "policy_collision"].includes(value.reason))
    && (value.blocked_reason === null || ["unsupported", "case_mismatch", "case_collision", "type_collision",
      "destination_collision", "blocked_dependency"].includes(value.blocked_reason))
    && ["selected", "unselected", "mixed", "disabled"].includes(value.selection)
    && typeof value.highlighted === "boolean" && typeof value.recall === "boolean"
    && [value.selectable_operation_count, value.selected_operation_count,
      value.operation_count, value.dependency_count].every(isNonnegativeInteger)
    && value.selected_operation_count <= value.selectable_operation_count
    && value.selectable_operation_count <= value.operation_count
    && (value.size === null || isScalar64(value.size))
    && (value.mtime_ns === null || isScalar64(value.mtime_ns))
    && ["none", "reversible", "irreversible"].includes(value.risk)
    && (value.move_peer_id === null || isNodeId(value.move_peer_id))
    && (value.move_group === null ? value.row_kind !== "prior-group"
      : value.row_kind === "prior-group" && value.move_peer_id !== null
        && isExactObject(value.move_group, ["count", "destination_display"])
        && isNonnegativeInteger(value.move_group.count) && value.move_group.count > 0
        && typeof value.move_group.destination_display === "string"
        && value.move_group.destination_display.length <= 255
        && isValidUnicode(value.move_group.destination_display))
    && (value.notice === null || (isValidUnicode(value.notice) && value.notice.length <= 300))
    && (value.selection_exclusion_reason === null || ["blocked-correspondence", "blocked-dependency", "incomplete-scan",
      "user-deselected", "unsupported", "case_mismatch", "case_collision", "type_collision",
      "destination_collision", "blocked_dependency"].includes(value.selection_exclusion_reason))
    && (value.execution === null || validateExecutionRow(value.execution))
    && ((value.operation_id === null) === (value.execution === null));
}

function validatePlanDetail(value) {
  if (!isExactObject(value, ["disposition", "view_revision", "node_id", "detail"])
      || !["current", "conflict"].includes(value.disposition)
      || !isNonnegativeInteger(value.view_revision) || !isNodeId(value.node_id)) return false;
  if (value.disposition === "conflict") return value.detail === null;
  const detail = value.detail;
  return isExactObject(detail, ["path", "prior_path", "move_destination_path", "path_origin", "source_path", "notice"])
    && [detail.path, detail.prior_path, detail.move_destination_path, detail.source_path].every(
      (path) => path === null || path === "" || isBoundedPath(path),
    ) && [null, "source", "target"].includes(detail.path_origin)
    && ((detail.path === null) === (detail.path_origin === null))
    && (detail.notice === null || isValidUnicode(detail.notice));
}

function validatePlanWindow(value) {
  return isExactObject(value, [
    "disposition", "view_revision", "highlight_revision", "offset", "total",
    "execution", "rows",
  ]) && ["current", "conflict"].includes(value.disposition)
    && [value.view_revision, value.highlight_revision, value.offset, value.total].every(isNonnegativeInteger)
    && validateExecutionSummary(value.execution)
    && Array.isArray(value.rows) && value.rows.length <= 256
    && value.rows.every(validatePlanWindowRow);
}

function validateOperationDetail(value) {
  if (!isPlainJsonObject(value)) return false;
  const textKeys = new Set([
    "backup", "backup_metadata", "backup_state", "backup_state_error",
    "blocked_reason", "cleanup_error", "destination_state", "durable_state",
    "error_type", "message", "mutation_durable_state", "mutation_state",
    "mutation_state_error", "old_state_error", "publish_state", "retry_error",
    "retry_error_type", "source_state", "state_error", "state_error_type",
    "target_state", "target_state_error", "temp_state", "trash_state_error",
  ]);
  const pathKeys = new Set([
    "backup_path", "mutation_destination", "prior_path", "published_path", "trash_path",
  ]);
  let leaves = 0;
  let pathLeaves = 0;
  for (const [key, item] of Object.entries(value)) {
    if (!/^[\x00-\x7f]{1,64}$/.test(key)) return false;
    if (textKeys.has(key)) {
      if (!isBoundedV5Text(item, false)) return false;
      leaves += 1;
    } else if (pathKeys.has(key)) {
      if (!isBoundedPath(item)) return false;
      leaves += 1;
      pathLeaves += 1;
    } else if (key === "continued") {
      if (typeof item !== "boolean") return false;
      leaves += 1;
    } else if ([
      "durability_warnings", "incomplete_sides", "excluded_dependencies",
    ].includes(key)) {
      if (!Array.isArray(item) || item.length > 32) return false;
      if (key === "incomplete_sides"
          && !item.every((member) => ["source", "target"].includes(member))) return false;
      if (key === "excluded_dependencies"
          && !item.every((member) => typeof member === "string" && ID_PATTERN.test(member))) return false;
      if (key === "durability_warnings"
          && !item.every((member) => isBoundedV5Text(member, false))) return false;
      leaves += item.length;
    } else {
      return false;
    }
    if (leaves > 32 || pathLeaves > 8) return false;
  }
  return true;
}

function validateOperationItemView(value) {
  return isExactObject(value, [
    "item_type", "phase", "item_id", "kind", "path", "result", "reason",
    "detail", "recording", "recording_reason", "recording_detail",
    "detail_omitted_count",
  ]) && value.item_type === "operation" && value.phase === "execute"
    && typeof value.item_id === "string" && ID_PATTERN.test(value.item_id)
    && OPERATION_KINDS.includes(value.kind) && isBoundedPath(value.path)
    && ITEM_RESULTS.includes(value.result)
    && (value.reason === null || OPERATION_REASONS.includes(value.reason))
    && validateOperationDetail(value.detail)
    && validateItemRecording(
      value.result, value.recording, value.recording_reason, value.recording_detail,
    )
    && isNonnegativeInteger(value.detail_omitted_count);
}

// A History item is any integrity run's, with that run's own item id; an
// automatic verification is Verify's, named by its operation.
function validateIntegrityOutcomeView(value, history = false) {
  return isExactObject(value, [
    "item_type", "phase", "item_id", "row_id", "location_id", "kind", "path",
    "result", "reason", "detail", "read_strategy", "recording",
    "record_disposition", "detail_omitted_count",
  ]) && value.item_type === "integrity"
    && (history
      ? isOneOf(value.phase, ["baseline", "verify", "rebaseline"]) && isBoundedV5Text(value.item_id, true)
      : value.phase === "verify" && typeof value.item_id === "string" && ID_PATTERN.test(value.item_id))
    && ((value.row_id === null && value.location_id === null)
      || (isBoundedV5Text(value.row_id, true) && isBoundedV5Text(value.location_id, true)))
    && value.kind === "integrity" && isBoundedPath(value.path)
    && INTEGRITY_RESULTS.includes(value.result)
    && (value.reason === null || INTEGRITY_REASONS.includes(value.reason))
    && (value.detail === null || isBoundedV5Text(value.detail, false))
    && (value.read_strategy === null || value.read_strategy === "windows-unbuffered")
    && RECORDING_STATES.includes(value.recording)
    && (value.record_disposition === null
      || RECORD_DISPOSITIONS.includes(value.record_disposition))
    && isNonnegativeInteger(value.detail_omitted_count);
}

function validateExecutionDetail(value) {
  if (!isExactObject(value, [
    "disposition", "execution_revision", "operation_id", "operation",
    "automatic_verification", "evidence",
  ]) || !["current", "conflict", "not-retained"].includes(value.disposition)
      || !isNonnegativeInteger(value.execution_revision)
      || typeof value.operation_id !== "string" || !ID_PATTERN.test(value.operation_id)
      || !(value.operation === null || validateOperationItemView(value.operation))
      || !(value.automatic_verification === null
        || validateIntegrityOutcomeView(value.automatic_verification))
      || !(value.evidence === null || validateExecutionEvidence(value.evidence))) {
    return false;
  }
  if (value.operation !== null && value.operation.item_id !== value.operation_id) return false;
  if (value.automatic_verification !== null
      && value.automatic_verification.item_id !== value.operation_id) return false;
  return value.disposition === "current"
    || (value.operation === null
      && value.automatic_verification === null
      && value.evidence === null);
}

function validatePlanAnchor(value) {
  return isExactObject(value, ["disposition", "view_revision", "node_id", "index"])
    && ["current", "conflict"].includes(value.disposition)
    && isNonnegativeInteger(value.view_revision)
    && (value.node_id === null || isNodeId(value.node_id))
    && (value.index === null || isNonnegativeInteger(value.index))
    && ((value.node_id === null) === (value.index === null));
}

function validateExecutionAdmission(value) {
  if (validateStartPlanResult(value)) return true;
  return isExactObject(value, ["disposition", "revision", "state", "session", "refusal"])
    && ["in-flight", "frozen", "conflict", "confirmation-required", "preflight-refused"].includes(value.disposition)
    && isNonnegativeInteger(value.revision)
    && ["reviewing", "committing", "committed", "save_uncertain"].includes(value.state)
    && (value.session === null || (isExactObject(value.session, ["request_id", "session_id"])
      && typeof value.session.request_id === "string" && ID_PATTERN.test(value.session.request_id)
      && typeof value.session.session_id === "string" && ID_PATTERN.test(value.session.session_id)))
    && (value.disposition === "preflight-refused"
      ? value.state === "reviewing" && value.session === null
        && validateExecutionRefusal(value.refusal) && value.refusal.origin === "preflight"
      : value.refusal === null);
}

function validateControlReceipt(value, sessionId) {
  return isExactObject(value, [
    "code", "session_id", "before", "after", "detail", "accepted",
  ]) && typeof value.code === "string" && value.session_id === sessionId
    && (value.before === null || typeof value.before === "string")
    && (value.after === null || typeof value.after === "string")
    && isValidUnicode(value.detail) && typeof value.accepted === "boolean";
}

function validateBulkControlCounts(value, action) {
  const keys = ["paused", "held", "already_pausing", "still_running", "resumed", "canceling", "opening"];
  const used = { pause: keys.slice(0, 4), resume: ["resumed", "opening"], cancel: ["canceling"] }[action];
  return isExactObject(value, keys)
    && keys.every((key) => isNonnegativeInteger(value[key])
      && (used.includes(key) || value[key] === 0));
}

function isLocationId(value) {
  return isScalar64(value) && value !== "0";
}

function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    && Object.getPrototypeOf(value) === Object.prototype;
}

function isLocationPurpose(value) {
  return typeof value === "string" && LOCATION_PURPOSES.includes(value);
}

function isOptionalPath(value) {
  return value === null || (typeof value === "string" && value.length > 0 && isValidUnicode(value));
}

function validatePathList(value, maximumCount = LOCATION_MOUNT_CANDIDATE_LIMIT) {
  return Array.isArray(value) && value.length <= maximumCount && value.every((item) => typeof item === "string" && item.length > 0 && isValidUnicode(item));
}

function isLocationCandidate(value) {
  if (!isPlainObject(value)) return false;
  if (isExactObject(value, ["kind", "path", "selected_mount"])) {
    return value.kind === "literal_path" && typeof value.path === "string" && value.path.length > 0
      && isValidUnicode(value.path) && isOptionalPath(value.selected_mount);
  }
  return isExactObject(value, ["kind", "location_id", "ledger_instance", "selected_mount"])
    && value.kind === "remembered_location" && isLocationId(value.location_id)
    && isLedgerInstance(value.ledger_instance) && isOptionalPath(value.selected_mount);
}

// The ledger a location id was read from: the id names a folder in no other.
function isLedgerInstance(value) {
  return typeof value === "string" && ID_PATTERN.test(value);
}

function isLocationContinuation(value) {
  return isPlainObject(value)
    && isExactObject(value, ["continuation_id", "mount_index"])
    && typeof value.continuation_id === "string"
    && SLOT_PATTERN.test(value.continuation_id)
    && Number.isSafeInteger(value.mount_index)
    && value.mount_index >= 0;
}

function isSetupOptions(value) {
  return isExactObject(value, ["filters", "deletion_policy", "trash_on_update", "preservation", "propagate_source_casing", "verify_after_execute"])
    && Array.isArray(value.filters) && value.filters.length <= 64
    && value.filters.every((filter) => typeof filter === "string" && filter.length > 0 && isValidUnicode(filter) && new TextEncoder().encode(filter).length <= 1024)
    && new TextEncoder().encode(value.filters.join("")).length <= 16384
    && ["trash", "additive"].includes(value.deletion_policy)
    && typeof value.trash_on_update === "boolean"
    && isExactObject(value.preservation, ["preserve_ads", "preserve_created", "preserve_acl"])
    && value.preservation.preserve_ads === false
    && typeof value.preservation.preserve_created === "boolean"
    && typeof value.preservation.preserve_acl === "boolean"
    && typeof value.propagate_source_casing === "boolean"
    && typeof value.verify_after_execute === "boolean";
}

function freezeJson(value) {
  if (Array.isArray(value)) return Object.freeze(value.map(freezeJson));
  if (isPlainObject(value)) {
    return Object.freeze(Object.fromEntries(Object.entries(value).map(([key, item]) => [key, freezeJson(item)])));
  }
  return value;
}

function isValidUnicode(value) {
  if (typeof value !== "string") {
    return false;
  }
  for (let index = 0; index < value.length; index += 1) {
    const unit = value.charCodeAt(index);
    if (unit >= 0xd800 && unit <= 0xdbff) {
      const next = value.charCodeAt(index + 1);
      // At end of string next is NaN, which must also refuse the pair.
      if (!(next >= 0xdc00 && next <= 0xdfff)) {
        return false;
      }
      index += 1;
    } else if (unit >= 0xdc00 && unit <= 0xdfff) {
      return false;
    }
  }
  return true;
}

function mintId() {
  let value = "";
  try {
    const cryptography = globalThis.crypto;
    if (typeof cryptography?.getRandomValues !== "function") {
      throw new TypeError("secure random values are unavailable");
    }
    const bytes = new Uint8Array(16);
    cryptography.getRandomValues(bytes);
    for (const byte of bytes) {
      value += byte.toString(16).padStart(2, "0");
    }
  } catch {
    throw new BridgeTransportError("The desktop request id could not be created.");
  }
  if (!ID_PATTERN.test(value)) {
    throw new BridgeTransportError("The desktop request id could not be created.");
  }
  return value;
}
