import {
  acknowledgeShellReady,
  acknowledgeInventory,
  admitLocation,
  BridgeTransportError,
  closeTask,
  controlAllTasks,
  controlIntegrity,
  controlExecution,
  createTask,
  echoReadiness,
  getExecutionDetail,
  getInventoryDetail,
  getInventoryItemAnchor,
  getInventoryWindow,
  getPlanAnchor,
  getPlanDetail,
  getPlanOperationAnchor,
  getPlanWindow,
  listTasks,
  markBridgeOperational,
  mutatePlanSelection,
  mutatePlanScope,
  mutatePlanHighlight,
  mutatePlanHighlightedSelection,
  OutcomeUnavailableError,
  openPlanView,
  openInventoryView,
  pickFolder,
  planAgain,
  prepareSetup,
  probeRecentPairs,
  readSetup,
  refreshInventory,
  restoreInventory,
  revealPlanMove,
  StartPlanUncertainError,
  startInventory,
  startInventoryIntegrity,
  startExecution,
  startPlan,
  startTaskDrain,
  setInventorySelection,
  setInventoryHighlightedSelection,
  mutateInventoryHighlight,
  TaskCreateUncertainError,
  TaskCloseUncertainError,
  TerminalPresentationError,
  TerminalSessionReleaseError,
  whenBridgeApiReady,
  updatePlanView,
  updateInventoryView,
} from "./bridge.js";
import { installReadinessReceiver } from "./readiness.js";
import { installAppearanceReceiver } from "./appearance.js";
import { installThemeCombobox, installThemeSelector } from "./theme.js";
import { installSetupDefaults } from "./settings.js";
import { installAboutNotices } from "./about.js";
import { createExecutionConfirmation } from "./execution_confirmation.js";
import { createWorkPanel } from "./panels.js";
import { createTaskRail } from "./rail.js";
import { createViewSelector } from "./view_selector.js";
import { bulkControlAvailability, isTerminalState, planReviewRefusal, taskControls, taskRecoveryActions } from "./task_status.js";
import { controlState as taskControlState, createTaskRecord, admissionUncertain as taskAdmissionUncertain, admissionUnresolved as taskAdmissionUnresolved, executeAttemptOpen as taskExecuteAttemptOpen, executionExists as taskExecutionExists, lifecycleControlState, linkedRun, originalExecution, selectionCommitted, sessionState as taskSessionState, shownFunction } from "./task_record.js";
import { lease as leaseOf, slot } from "./read_token.js";
import { createNavigation } from "./navigation.js";
import { renderText } from "./render.js";
import { cause, causeCodes, wording } from "./causes.js";

const app = document.querySelector("#app");
const status = document.querySelector("#host-status");
const themeSelector = document.querySelector("#theme-mode");
const themeOutcomeStatus = document.querySelector("#theme-outcome-status");
const themeRefresh = document.querySelector("#theme-refresh");
const settingsView = document.querySelector("#settings-view");
const themeOptions = document.querySelector("#theme-options");
// The title strip's slot for the task function selector.
const titleSelector = document.querySelector("#title-selector");
const UNKNOWN_OUTCOME_GUIDANCE = cause("outcome_unconfirmed");

// Fixed bridge refusals before session admission carry their own guidance.
const START_ADMISSION_REFUSALS = new Set(["admission_busy", "maintenance_pending", "database_maintenance", "inventory_capacity", "task_capacity"]);

function taskStartFailureMessage(error, fallback) {
  return cause(START_ADMISSION_REFUSALS.has(error?.code) ? error.code : fallback);
}
if (
  !(app instanceof HTMLElement)
  || !(status instanceof HTMLElement)
  || !(themeSelector instanceof HTMLElement)
  || !(themeOutcomeStatus instanceof HTMLElement)
  || !(themeRefresh instanceof HTMLElement)
  || !(settingsView instanceof HTMLElement)
  || !(themeOptions instanceof HTMLElement)
  || !(titleSelector instanceof HTMLElement)
) {
  throw new TypeError("NamiSync shell elements are unavailable");
}

document.addEventListener?.("pointerdown", (event) => {
  if (
    event.target?.matches?.(".nami-input, .nami-select")
    && !event.target.disabled
  ) {
    event.target.dataset.namiFocusOrigin = "pointer";
  }
}, true);
document.addEventListener?.("focusout", (event) => {
  if (event.target?.matches?.(".nami-input, .nami-select")) {
    delete event.target.dataset.namiFocusOrigin;
  }
}, true);

// The host status line shows one cause, held in hostStatusCause; the idle cause
// hides the line. Any page write ends the page's starting state, which index.html
// marks and the host's own status writes also clear.
function renderHostCause(value) {
  delete status.dataset.state;
  renderText(status, wording(value));
  status.hidden = value.code === "host_ready";
  hostStatusCause = value;
}

// The full-rail text states a fact, so one state owns it: a task_capacity
// refusal sets it, and a freed slot or a successful start clears it. A place
// that reports the refusal holds a cause carrying the fact's live isHeld read
// and the place's lasting cause, so it shows the full-rail text only while the
// fact holds. clearFullRail turns the host status idle if it shows the text. A
// refusal that lands after a slot freed since its request went out, which the
// capacity token shows, is stale and holds the lasting cause.
const HOST_IDLE = cause("host_ready");
let hostStatusCause = null;
let fullRail = null;
let capacityToken = {};

function capacityRefusal(error, requestToken, fallback) {
  if (error?.code !== "task_capacity" || capacityToken !== requestToken) return fallback;
  fullRail ??= { held: true };
  const fact = fullRail;
  return cause("task_capacity_held", { isHeld: () => fact.held, fallback });
}

function clearFullRail() {
  if (fullRail === null) return;
  // The host only ever holds the current fact's cause, so the code is enough.
  if (hostStatusCause?.code === "task_capacity_held") renderHostCause(HOST_IDLE);
  fullRail.held = false;
  fullRail = null;
}

function freeTaskSlot() {
  capacityToken = {};
  clearFullRail();
}

const readiness = installReadinessReceiver(window.chrome.webview);
const themeCombobox = installThemeCombobox(themeSelector);
const theme = installThemeSelector(themeCombobox, {
  onOutcomeStatus(message, refreshAvailable) {
    renderText(themeOutcomeStatus, message ?? "");
    themeOutcomeStatus.hidden = message === null;
    themeRefresh.hidden = !refreshAvailable;
  },
});
themeRefresh.addEventListener("click", () => { void theme.refresh(); });
const setupDefaults = installSetupDefaults(settingsView);
let appliedPresentationRevision = null;
installAppearanceReceiver(
  window.chrome.webview,
  document.documentElement,
  (revision) => {
    appliedPresentationRevision = revision;
    void theme.refresh(revision);
  },
);

const tasks = new Map();
const nav = createNavigation(leaveLocation);
const taskMutation = slot("task-mutation");
let createAttempt = null;
let bulkControl = null;
let nextTaskNumber = 1;
let defaultSetup = null;
let defaultSetupRevision = 0;
let recentPairAvailability = Object.create(null);
let recentPairProbeRevision = 0;
let recentPairProbeRunning = false;
let recentPairProbePending = false;
let pageBatch = null;
let pickerPending = false;

const TASK_RECOVERY_CODES = new Set(causeCodes("task-recovery"));

function clearTaskRecoveryError(task) {
  if (TASK_RECOVERY_CODES.has(task.causes.error?.code)) task.causes.error = null;
}

function setTaskRecoveryError(task, value) {
  if (task.causes.error === null || TASK_RECOVERY_CODES.has(task.causes.error.code)) {
    task.causes.error = value;
  }
}

// The execution refusal's origin and preflight codes word it.
function executionRefusalMessage(refusal) {
  return cause("execution_refused", { origin: refusal?.origin ?? null, codes: refusal?.codes ?? [] });
}

// The message a Plan review read states, adopted fresh or merged in place (U6).
function planReviewMessage(task, summary) {
  if (taskExecutionExists(task) || summary.selection_state === "committed") {
    return summary.execution.refusal !== null ? executionRefusalMessage(summary.execution.refusal) : null;
  }
  return summary.preflight_ready ? null : cause("plan_failed_review");
}

const panel = createWorkPanel({
  onEdit: editLocation,
  onValidate: validateLocation,
  onPick: pickLocation,
  onRecent: chooseRecentLocation,
  onRecentPair: chooseRecentPair,
  onApplyPreset: applyPreset,
  onRefreshRecents: refreshRecentPairs,
  onMode: editMode,
  onOption: editOption,
  onAddFilter: addFilter,
  onRemoveFilter: removeFilter,
  onMount: chooseMount,
  onPlanAgainMount: choosePlanAgainMount,
  onStartPlan: () => { void startCurrentPlan(); },
  onStartInventory: () => { void startCurrentInventory(); },
  onAddPair: addCurrentPair,
  onRemoveBatchRow: removeBatchRow,
  onClearBatchResults: clearBatchResults,
  onStartBatch: () => { void startPairBatch(); },
  onPlanAgain: () => { void startPlanAgain(); },
}, {
  onViewChange: (review, patch) => { void changePlanView(review, patch); },
  onWindow: (review, offset, overlapsViewport, settled) => { void loadPlanWindow(review, offset, overlapsViewport, settled); },
  onSelect: (review, row, selected) => {
    void changePlanSelection(review, row, selected);
  },
  onScopeSelect: (review, selected) => {
    void changePlanSelection(review, null, selected);
  },
  onHighlight: (review, gesture, nodeId, keyboard, index, from) => {
    queuePlanHighlight(review, gesture, nodeId, keyboard, index, from);
  },
  onTravelTarget: pendingTravelTarget,
  onNavigationInterrupt: interruptPlanHighlight,
  onHighlightedSelect: (review, selected) => {
    void changePlanSelection(review, null, selected, true);
  },
  onExecute: (review, returnFocus) => {
    void executeReviewedPlan(review, returnFocus);
  },
  onControl: (review, action) => {
    void controlReviewedExecution(review, action);
  },
  onRetryOutcome: (review) => { void retryReviewOutcome(review); },
  onReloadPlan: (task) => { void requestReviewRead(PLAN_SURFACE, task, "user"); },
  onPlanAgain: (review) => { void planAgainFromReview(review); },
  onExecutionDetail: (review, row) => { void readExecutionDetail(review, row); },
  onFollowOverride: disableReviewFollow,
  onGestureEnd: (review) => { resumeReviewFollow(review, PLAN_SURFACE); },
  onNavigateCurrent: (review, enableFollow) => { queuePlanFollow(review, enableFollow, true); },
  onRevealMove: (review, nodeId) => { void revealPlanMoveDestination(review, nodeId); },
}, settingsView, {
  onViewChange: (review, patch) => { void changeInventoryView(review, patch); },
  onWindow: loadInventoryWindow,
  onWindowCancelled: cancelReviewWindow,
  onDetail: (review, nodeId) => { void readInventoryDetail(review, nodeId); },
  onReload: (task) => { void requestReviewRead(INVENTORY_SURFACE, task, "user"); },
  onRefresh: (review, nodeId) => { void runInventoryAction(review, "refresh", nodeId); },
  onVisibility: (review, action, nodeId) => { void runInventoryAction(review, action, nodeId); },
  onSelect: (review, nodeId, selected) => { void changeInventorySelection(review, nodeId, selected); },
  onHighlightedSelect: (review, selected) => { void changeInventorySelection(review, null, selected, true); },
  onHighlight: (review, gesture, nodeId, keyboard, index, from) => {
    void queueRowHighlight(review, gesture, nodeId, true, keyboard, index, from);
  },
  onTravelTarget: pendingTravelTarget,
  onInterrupt: interruptPlanHighlight,
  onStart: (review, mode, returnFocus) => { void startInventoryIntegrityAction(review, mode, returnFocus); },
  onCopiedStart: (review) => { void startInventoryIntegrityAction(review, "verify", null, "copied"); },
  onControl: (review, action) => { void controlInventoryIntegrity(review, action); },
  onFollowOverride: disableReviewFollow,
  onGestureEnd: (review) => { resumeReviewFollow(review, INVENTORY_SURFACE); },
  onNavigateCurrent: (review, enableFollow) => { queueReviewFollow(review, INVENTORY_SURFACE, enableFollow, true); },
  onCheckOutcome: (task) => { void checkInventoryOutcome(task); },
});
// The task function selector, shown in the title strip while a task review
// page is (renderTasks).
const taskFunction = createViewSelector("Task function", (id) => switchTaskPane(currentTask(), id));
titleSelector.append(taskFunction.element);
const rail = createTaskRail({
  onCreate: () => { void createBlankTask(); },
  onSelect: selectTask,
  onClose: (taskId) => { void closeRetainedTask(taskId); },
  onRetryUpdates: retryTaskUpdates,
  onSettings: showSettings,
  onPauseAll: () => { void controlAllRailTasks("pause"); },
  onResumeAll: () => { void controlAllRailTasks("resume"); },
});
app.append(rail.element, panel.element);
const executionConfirmation = createExecutionConfirmation([app, themeOptions]);
document.body.append(executionConfirmation.element);
const rebaselineConfirmation = createExecutionConfirmation([app, themeOptions], {
  id: "rebaseline-confirmation",
  heading: "Confirm Rebaseline",
  consequence: "Rebaseline replaces or creates stored evidence for every selected file, including files hidden by filters or search.",
  confirm: "Confirm Rebaseline",
  count: (value, detail) => `${value} selected file${value === 1 ? "" : "s"}`
    + (detail === null ? "" : ` · ${detail}`),
});
document.body.append(rebaselineConfirmation.element);
const aboutNotices = installAboutNotices(settingsView, [app, themeOptions]);
document.body.append(aboutNotices.element);

function taskArray() {
  return Array.from(tasks.values()).reverse();
}

function fixedOutcome(recovery) {
  return recovery?.state === "fixed-unknown";
}

function checkableOutcome(recovery) {
  return recovery?.canCheck === true;
}

// A Close pending or with an unsettled outcome holds each review's actions ("close").
const closeHoldsReview = (task) => task.attempts.close.closePending
  || checkableOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.close.closeRecovery);

function ownedAttemptRecovery(attempt, stillOwned, present = null) {
  return (recovery) => {
    if (!stillOwned()) return;
    attempt.recovery = recovery;
    present?.(recovery);
    renderTasks();
  };
}

function canCancelAfterFixedReviewOutcome(task, review) {
  const attempt = task.attempts.executionControlAttempt;
  return review !== null && review.pending === "outcome"
    && fixedOutcome(review.recovery)
    && review.outcomeAction !== "cancel"
    && taskExecutionExists(task) && taskSessionState(task) === "active"
    && task.snapshot.sessionId !== null && task.review.reviewSessionId === task.snapshot.sessionId
    && !task.attempts.drain.drainUnavailable && !task.attempts.close.closePending && !checkableOutcome(task.attempts.close.closeRecovery)
    && !fixedOutcome(task.attempts.close.closeRecovery) && !fixedOutcome(task.attempts.start.startRecovery)
    && !fixedOutcome(task.attempts.drain.releaseRecovery) && !taskExecuteAttemptOpen(task)
    && taskControls(task).canStop
    && (attempt === null || (!attempt.pending && !checkableOutcome(attempt.recovery)
      && !(attempt.independent && (fixedOutcome(attempt.recovery) || attempt.accepted))));
}

function taskCloseBlockReason(task) {
  if (task.attempts.close.closePending && !task.attempts.close.closeManualReady) {
    return task.attempts.close.closeRecovery?.message ?? task.causes.closeMessage ?? cause("close_wait");
  }
  if (fixedOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.start.startRecovery)
      || fixedOutcome(task.attempts.drain.releaseRecovery)
      || taskAdmissionUncertain(task)) return UNKNOWN_OUTCOME_GUIDANCE;
  if (taskExecuteAttemptOpen(task)) return cause("close_execution_in_flight");
  if (listedSessionStale(task)) return cause(listedSessionRead !== null ? "execution_refresh_delayed" : "execution_refresh_retry");
  if (task.attempts.inventoryAction?.pending || task.attempts.inventoryAction?.accepted) return fixedOutcome(task.attempts.inventoryAction.recovery)
    ? UNKNOWN_OUTCOME_GUIDANCE
    : checkableOutcome(task.attempts.inventoryAction.recovery)
      ? cause("close_check_inventory")
      : cause("close_wait_inventory");
  if (task.attempts.executionControlAttempt?.independent) {
    if (fixedOutcome(task.attempts.executionControlAttempt.recovery)) return UNKNOWN_OUTCOME_GUIDANCE;
    if (task.attempts.executionControlAttempt.pending) return checkableOutcome(task.attempts.executionControlAttempt.recovery)
      ? cause("close_check_cancel")
      : cause("close_wait_cancel");
  }
  if (!checkableOutcome(task.attempts.close.closeRecovery) && !task.attempts.close.closeManualReady
      && task.review.review !== null && task.review.review.pending !== null
      && task.review.review.pending !== "view"
      && !(fixedOutcome(task.review.review.recovery) && task.snapshot.sessionId !== null
        && task.review.reviewSessionId === task.snapshot.sessionId)) {
    return checkableOutcome(task.review.review.recovery)
      || checkableOutcome(task.attempts.executionControlAttempt?.recovery)
      ? cause("close_check_review")
      : cause("close_wait_review");
  }
  return batchTaskBlockReason(task.id);
}

const batchRunning = () => pageBatch !== null && pageBatch.running !== null;

// What the Setup form shows beside its own state: the task's session state, the
// page batch, recent-pair probes and the task's start and close outcomes. Derived for each render.
function setupView(task) {
  const syncBatchOwner = task.attempts.start.form.editable && task.attempts.start.form.mode === "sync-plan";
  const batchBlockReason = batchTaskBlockReason(task.id);
  return Object.freeze({
    sessionState: taskSessionState(task),
    startRecovery: task.attempts.start.startRecovery,
    recentPairAvailability,
    batchRunning: batchRunning(),
    batch: syncBatchOwner && pageBatch !== null
      ? pageBatch.rows.filter((row) => row.originTaskId === task.id)
      : [],
    batchCount: syncBatchOwner ? pageBatch?.rows.length ?? 0 : 0,
    batchPending: (syncBatchOwner && (pageBatch?.rows.some((row) => row.originTaskId === task.id
      && ["queued", "submitting", "unknown"].includes(row.state)) ?? false)) || batchBlockReason !== null,
    batchMessage: syncBatchOwner ? batchTaskStartMessage(task.id)
      : batchBlockReason === null ? null
        : batchTaskStartMessage(task.id)
          ?? cause("batch_return_to_sync"),
    closePending: task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery)
      || fixedOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.start.startRecovery),
  });
}

// What the rail and the work panel show beside a task's record, derived from
// app state for each render and never stored on the task.
function taskView(task, bulkResumeAvailable) {
  const setup = task.attempts.start.form === null ? null : setupView(task);
  return Object.freeze({
    bulkResumeAvailable,
    canCancelAfterFixedReviewOutcome: canCancelAfterFixedReviewOutcome(task, task.review.review),
    closeBlockReason: taskCloseBlockReason(task),
    canPlanAgain: canStartPlanAgain(task),
    setup,
  });
}

function renderTasks() {
  const bulkResumeAvailable = bulkControl?.running !== true && bulkControlAvailability(taskArray()).resume;
  const views = new Map();
  for (const task of tasks.values()) {
    views.set(task.id, taskView(task, bulkResumeAvailable));
  }
  rail.render(
    taskArray(),
    nav.location.taskId,
    createAttempt,
    !taskPageShown(),
    bulkControl,
    views,
  );
  let task = null;
  if (!taskPageShown()) panel.renderSettings();
  else {
    task = nav.location.taskId === null ? null : tasks.get(nav.location.taskId) ?? null;
    panel.render(task, task === null ? null : views.get(task.id));
  }
  titleSelector.hidden = task === null || !panel.reviewShown;
  if (!titleSelector.hidden) taskFunction.render(taskFunctionOptions(task));
}


// The one writer of the task's execution session. Every path that learns this
// Plan's execution exists (an accepted reply, a listed or adopted execution
// session, a Plan read naming it, and so its snapshots and linked
// verification) records it here, which settles any Execute attempt for the
// Plan as accepted, as an accepted reply does: its recovery and Check outcome
// direction go, and the review is no longer waiting on it.
function setOriginalExecutionSession(task, sessionId) {
  const attempt = task.attempts.executionAttempt;
  if (attempt !== null && attempt.requestId === task.snapshot.planRequestId) {
    task.attempts.executionAttempt = null;
    const review = task.review.review;
    if (review !== null) {
      if (review.pending === { confirming: "confirmation", submitting: "execute", uncertain: "outcome" }[attempt.state]) {
        review.pending = null;
      }
      review.message = null;
    }
  }
  if (task.snapshot.executionSessionId === sessionId) return;
  task.snapshot.executionSessionId = sessionId;
  task.review.originalExecutionFact = null;
  task.snapshot.executionPresentation = null;
  task.review.linkedVerificationStarted = false;
  // Checked once the caller finishes: a list adoption moves the task itself.
  queueMicrotask(() => readListedSession(task));
}

// A task still listed on the Plan session it left for its execution: the host
// refuses Close and Plan again on that session, so both wait while the page
// reads the task list, which moves the task.
let listedSessionRead = null;

function listedSessionStale(task) {
  return taskExecutionExists(task) && task.snapshot.sessionKind === "sync-plan";
}

function readListedSession(task) {
  if (listedSessionRead !== null || tasks.get(task.id) !== task || !listedSessionStale(task)) return;
  listedSessionRead = refreshTasks(true).catch(() => {}).finally(() => {
    listedSessionRead = null;
    renderTasks();
  });
  renderTasks();
}


function observeOriginalExecution(task, planRequestId, execution) {
  if (tasks.get(task.id) !== task || task.snapshot.planRequestId !== planRequestId
      || execution?.session_id == null
      || (task.snapshot.executionSessionId !== null && task.snapshot.executionSessionId !== execution.session_id)) return;
  setOriginalExecutionSession(task, execution.session_id);
  const previous = originalExecution(task);
  if (previous !== null && previous.execution_revision >= execution.execution_revision) return;
  task.review.originalExecutionFact = { planRequestId, execution };
}

function verifyPaneAvailable(task) {
  return task.snapshot.taskKind === "sync-plan" && taskExecutionExists(task)
    && task.snapshot.executionSessionId !== null
    && (task.snapshot.sessionKind !== "sync-execution" || task.snapshot.sessionReleased || task.review.linkedVerificationStarted);
}

// The task function selector's view model: every function in a fixed order,
// with the reason an unavailable one cannot open. The current function is the
// one the task shows (shownFunction), which the shown page displays, and is
// always available. A task still starting has only its start attempt's kind.
function taskFunctionOptions(task) {
  const shown = shownFunction(task);
  const sync = shown === "plan" || (task.snapshot.taskKind ?? task.attempts.start.form?.attempt?.kind) === "sync-plan";
  const integrity = shown === "verify" || !sync || verifyPaneAvailable(task);
  const unreleasedRun = task.snapshot.sessionKind === "sync-execution" && !task.snapshot.sessionReleased;
  return [
    { id: "plan", label: "Sync", available: sync, current: shown === "plan",
      reason: sync ? null : "This task has no sync plan" },
    { id: "verify", label: "Integrity", available: integrity, current: shown === "verify",
      reason: integrity ? null : !unreleasedRun ? "This plan has not run yet"
        : taskSessionState(task) === "active" ? "This plan is still running" : "Available once this run is released" },
  ];
}

// Whether the Plan page shows the task's review: Sync, or a linked run's Integrity.
function executionPaneVisible(task) {
  return shownFunction(task) === "plan" || linkedRun(task);
}

function observeLinkedVerification(task, snapshot, update) {
  const phaseChanged = update?.event?.body_type === "PhaseChanged" && update.event.body.phase === "verify";
  const verifiedPhase = snapshot?.terminal_result?.phases?.find(phase => phase.phase === "verify");
  if (task.snapshot.sessionKind !== "sync-execution" || task.review.linkedVerificationStarted
      || (snapshot?.phase !== "verify" && !phaseChanged && snapshot?.last_settled_integrity_item_id == null
        && !(verifiedPhase?.items_done > 0))) return;
  task.review.linkedVerificationStarted = true;
  if (task.review.review !== null) interruptPlanNavigation(task.review.review);
  task.review.workPane = "verify";
  task.review.pane.renew();
}

function switchTaskPane(task, paneName) {
  if (task === null || task === undefined || tasks.get(task.id) !== task
      || currentTask() !== task || !taskPageShown() || !["plan", "verify"].includes(paneName)
      || task.review.workPane === paneName || (paneName === "verify" && !verifyPaneAvailable(task))) return;
  nav.go({ pane: paneName });
  task.review.pane.renew();
  if (paneName === "verify") {
    if (task.review.review !== null) interruptPlanNavigation(task.review.review);
    task.review.workPane = "verify";
    if (task.review.review?.follow != null) task.review.review.follow.hasTarget = planFollowTarget(task) !== null;
    if (executionPaneVisible(task)) {
      paintAutomaticReview(task);
      return;
    }
    renderTasks();
    resumeReviewReads(task);
    paintAutomaticReview(task);
    return;
  }
  if (task.review.inventoryReview !== null) {
    interruptPlanHighlight(task.review.inventoryReview);
    cancelReviewWindow(task.review.inventoryReview);
    if (task.review.inventoryReview.detail?.state === "loading") retireInventoryDetail(task.review.inventoryReview);
  }
  // A running execution's review shows on both panes, so this is no return to it.
  const planShown = executionPaneVisible(task);
  task.review.workPane = "plan";
  if (task.review.review?.follow != null) task.review.review.follow.hasTarget = planFollowTarget(task) !== null;
  if (task.snapshot.sessionKind === "sync-execution") paintAutomaticReview(task);
  else {
    renderTasks();
    if (task.review.executionWindowDirty) void refreshExecutionWindow(task);
  }
  if (!planShown) resumeReviewReads(task);
}

// The one leave protocol, which navigation.js runs before every move: the task
// left stops its automatic review and, unless the move only switches its pane,
// its navigation and detail reads. A pane switch retires what the left pane
// was doing itself (switchTaskPane). A task already dropped has nothing to stop.
function leaveLocation(from, to) {
  const task = from.taskId === null ? null : tasks.get(from.taskId) ?? null;
  if (task === null) return;
  cancelAutomaticReview(task);
  if (to.pane !== undefined) return;
  if (task.review.review != null) {
    interruptPlanNavigation(task.review.review);
    retireExecutionDetail(task.review.review);
    retirePlanDetail(task.review.review);
  }
  if (task.review.inventoryReview != null) {
    interruptPlanHighlight(task.review.inventoryReview);
    cancelReviewWindow(task.review.inventoryReview);
    retireInventoryDetail(task.review.inventoryReview);
  }
}

// Whether a task page, not Settings, is shown.
function taskPageShown() {
  return nav.location.page === "task";
}

function showSettings() {
  if (!taskPageShown()) return;
  nav.go({ page: "settings" });
  renderTasks();
  void setupDefaults.open();
}

function followEligible(review) {
  return review.summary.search_query === ""
    && review.summary.filters.length === 0
    && review.summary.sort_column === "path"
    && review.summary.sort_direction === "ascending";
}

// The page's manual scroll, keyboard travel that scrolls, or Turn off. Already
// off with no Follow read to retire, there is nothing to change or repaint.
function disableReviewFollow(review, first = null, last = null) {
  if (review?.follow == null || review.follow.programmatic === true) return;
  if (!review.follow.enabled && review.followRead == null) return;
  const target = review.follow.anchorIndex;
  if (first !== null && Number.isSafeInteger(target) && target >= first && target <= last) return;
  review.follow.enabled = false;
  review.follow.reads.renew();
  renderTasks();
}

function createTableReadOwner(onIdle) {
  let running = null;
  let pending = null;
  const epoch = slot("table-read");
  let foreground = 0;
  const busy = () => running !== null || pending !== null || foreground > 0;
  const idle = () => { if (!busy()) onIdle(); };
  function beginForeground() {
    epoch.renew();
    foreground += 1;
    return () => { foreground -= 1; idle(); };
  }
  async function drain() {
    if (running !== null) return;
    while (pending !== null) {
      const job = pending;
      pending = null;
      running = job;
      const current = () => !job.retired && job.current();
      try {
        const value = current() ? await job.read(current) : null;
        job.resolve(current() ? value : null);
      } catch (error) {
        if (current()) job.reject(error);
        else job.resolve(null);
      } finally {
        running = null;
      }
    }
    idle();
  }
  return Object.freeze({
    get busy() { return busy(); },
    get foregroundReaders() { return foreground; },
    beginForeground,
    request(current, read) {
      const admission = epoch.renew();
      if (pending !== null) { pending.retired = true; pending.resolve(null); }
      const job = {current, read, retired: false};
      const promise = new Promise((resolve, reject) => { job.resolve = resolve; job.reject = reject; });
      pending = job;
      void drain();
      return Object.freeze({promise, get latest() { return !job.retired && admission === epoch.token; }, cancel() {
        if (job.retired) return;
        epoch.renew();
        job.retired = true;
        if (pending === job) { pending = null; job.resolve(null); idle(); }
      }});
    },
    captureRefresh(demand) { return {epoch: epoch.token, busy: busy(), demand}; },
    refreshDisposition(ticket, owned, compatible, demand) {
      if (!owned) return "retired";
      return ticket.busy || busy() || ticket.epoch !== epoch.token
        || ticket.demand !== demand || !compatible ? "reread" : "current";
    },
  });
}

function tableReadOwner(task, inventory = false) {
  const key = inventory ? "inventoryReads" : "planReads";
  task.review[key] ??= createTableReadOwner(() => {
    if (tasks.get(task.id) !== task) return;
    if (inventory) retryInventoryOverlay(task);
    else if (task.review.executionWindowDirty) void refreshExecutionWindow(task);
  });
  return task.review[key];
}

function inventoryFollowTarget(task, explicit = false) {
  if (!["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind)
      || (explicit && taskSessionState(task) !== "active")) return null;
  const presentation = task.snapshot.progressPresentation;
  const item = presentation?.activeItem;
  if (item !== null && item !== undefined) return item.item_type === "integrity" ? item.item_id : null;
  return presentation?.lastSettledIntegrityItemId ?? null;
}

function planFollowTarget(task) {
  const presentation = task.snapshot.executionPresentation;
  const active = presentation?.activeItem?.item_id ?? null;
  if (task.review.workPane === "verify") return task.snapshot.sessionKind === "sync-execution"
    && taskSessionState(task) === "active"
    ? (presentation?.phase === "verify" && presentation.activeItem?.item_type === "operation" ? active : null)
      ?? presentation?.lastSettledIntegrityItemId ?? null : null;
  return (presentation?.phase !== "verify" ? active : null)
    ?? presentation?.lastSettledOperationId ?? null;
}

function inventoryFollow(task, review) {
  if (review.follow?.sessionId !== task.snapshot.sessionId) {
    review.follow = {sessionId: task.snapshot.sessionId,
      enabled: ["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind) && followEligible(review),
      eligible: followEligible(review), hasTarget: false, reads: slot("follow"),
      anchorKey: null, anchorIndex: null, scrollOffset: null, message: null};
  }
  review.follow.eligible = followEligible(review);
  review.follow.hasTarget = inventoryFollowTarget(task, true) !== null;
  if (!review.follow.hasTarget && review.followRead?.explicit) cancelReviewFollow(review);
  if (inventoryFollowTarget(task) === null) cancelReviewFollow(review);
  return review.follow;
}

function followInventory(task) {
  if (task.review.inventoryReview === null) return;
  const review = task.review.inventoryReview;
  const follow = inventoryFollow(task, review);
  if (!follow.hasTarget && review.followRead?.explicit) cancelReviewFollow(review);
  if (inventoryFollowTarget(task) === null) cancelReviewFollow(review);
  else if (follow.enabled && follow.eligible) queueReviewFollow(review, INVENTORY_SURFACE);
}

function cancelReviewFollow(review) {
  review.followRead?.job.cancel();
  review.followRead = null;
}

const PLAN_SURFACE = Object.freeze({
  inventory: false, subject: "operation", owner: currentReviewTask,
  loading: task => task.review.reviewLoading,
  session: task => task.snapshot.executionSessionId,
  target: planFollowTarget,
  anchor: getPlanOperationAnchor, window: readPlanWindow,
  // A reread keeps the user's place in the same plan (carriedPresentation);
  // Plan again publishes another.
  publication: summary => summary.request_id,
  // Only Plan's Follow read settles the dirty mark, against the demand read before it.
  demand(task) {
    const token = task.review.executionWindowDemand.token;
    return () => { if (task.review.executionWindowDemand.token === token) task.review.executionWindowDirty = false; };
  },
  adopt(review, window) {
    if (window.highlight_revision !== review.summary.highlight_revision) return false;
    adoptExecutionWindow(review, window);
    return true;
  },
  // View change (changeReviewView). U7: a Plan view change carries on after
  // the user navigates away or a new session starts.
  review: task => task.review.review, carriesOn: true, interruptOnEntry: true,
  updateView: updatePlanView, delayed: "view_update_pending",
  readView: (task, review, summary, anchorNodeId) => readPlanWindowAtAnchor(task, review, summary, anchorNodeId, 0),
  adoptView(task, review, summary, window) {
    if (window.disposition !== "current" || window.view_revision !== summary.view_revision
        || window.highlight_revision !== summary.highlight_revision) return;
    review.summary = summary;
    adoptExecutionWindow(review, window);
    task.review.planViewUnconfirmed = null;
    review.reload = null;
    review.message = summary.disposition === "conflict" ? cause("plan_view_changed") : null;
  },
  // A failed view change leaves the view unconfirmed (a mark object) until a
  // load that started after it reads the review again.
  unconfirmed: task => task.review.planViewUnconfirmed != null,
  unconfirm: task => { task.review.planViewUnconfirmed = {}; },
  // Review reads (requestReviewRead). A review is first read only for the
  // selected task; a read one keeps its refreshes while hidden.
  read: readPlanReview,
  gate(task) {
    if (task.snapshot.taskKind !== "sync-plan" || task.snapshot.planRequestId === null
        || planReviewRefusal(task) !== null) return "refuse";
    // U3: no Plan read starts while a Close is pending. A first read for the
    // session waits for Settings to close, as Inventory's does (U10).
    const first = task.review.review === null || task.review.reviewSessionId !== task.snapshot.executionSessionId;
    return (nav.location.taskId === task.id && !executionPaneVisible(task)) || task.review.review?.pending === "selection"
      || (task.review.review === null && nav.location.taskId !== task.id) || (first && !taskPageShown())
      || task.attempts.close.closePending ? "defer" : "start";
  },
  // A review refreshes only once its session is released or active.
  held: task => !(task.snapshot.sessionReleased || taskSessionState(task) === "active")
    || (task.review.review !== null && task.review.reviewSessionId === task.snapshot.executionSessionId),
  outcome(task, result) {
    const review = task.review.review;
    if (result === "unread") {
      review.reload = { source: "view", message: cause("review_unavailable") };
      review.message = null;
    } else if (result === "unconfirmed") {
      if (task.causes.error?.code === "plan_unavailable") task.causes.error = null;
      review.reload = viewUnavailable(task.snapshot.executionSessionId);
    } else if (taskSessionState(task) !== "active" || !["sync-plan", "sync-execution"].includes(task.snapshot.sessionKind)) {
      // U9: a review still shown offers only Reload view; with none, the load's own cause.
      if (review !== null) review.reload = viewUnavailable(task.snapshot.executionSessionId, review.reload);
      else if (["sync-plan", "sync-execution"].includes(task.snapshot.sessionKind)) task.causes.error = cause("plan_unavailable", { sessionId: task.snapshot.executionSessionId });
    } else if (taskExecutionExists(task) && review != null
        && review.summary.execution.session_id !== task.snapshot.executionSessionId) {
      // A running execution's review was never read for it and still shows its
      // pre-execution summary; Reload view reads it again.
      review.reload = viewUnavailable(task.snapshot.executionSessionId, review.reload);
    }
  },
  after(task) {
    if (task.review.executionWindowDirty) void refreshExecutionWindow(task);
    if (task.review.review?.follow?.enabled && task.review.review.follow.eligible
        && planFollowTarget(task) !== null) queuePlanFollow(task.review.review);
  },
});
const INVENTORY_SURFACE = Object.freeze({
  inventory: true, subject: "item", owner: currentInventoryTask,
  loading: task => task.review.inventoryLoading,
  session: task => task.snapshot.sessionId, target: inventoryFollowTarget,
  anchor: getInventoryItemAnchor, window: readInventoryWindow,
  // An integrity run publishes new evidence for the same location's rows under
  // a new request: its reread keeps the user's place, as a Plan run's does.
  publication: summary => summary.location_id,
  adopt(review, window) {
    const summary = inventoryWindowSummary(review, window, review.summary.view_revision);
    if (summary === null) return false;
    review.summary = summary;
    review.window = window;
    review.passiveRevealWindow = window;
    return true;
  },
  review: task => task.review.inventoryReview, carriesOn: false, interruptOnEntry: false,
  // Every view change waits for the load or an integrity start; Plan's queues only a search.
  blocks: task => task.review.inventoryLoading
    || (task.attempts.inventoryAction?.kind === "integrity-start" && task.attempts.inventoryAction.pending),
  unconfirmed: task => task.review.inventoryViewUnconfirmed,
  unconfirm: invalidateInventoryReview,
  read: readInventoryReview,
  gate(task) {
    const live = taskSessionState(task) === "active" && ["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind);
    if ((task.snapshot.taskKind !== "inventory" && !taskExecutionExists(task)) || task.snapshot.sessionId === null
        || (!task.snapshot.sessionReleased && !live)) return "refuse";
    // Its own view change or highlight, pending under this navigation, reads after itself.
    const review = task.review.inventoryReview;
    const foreground = review?.inventoryForeground;
    return (foreground?.sessionId === task.snapshot.sessionId && (review.pending !== null || review.highlightPending)
        && foreground.navigation === nav.view.token && foreground.invalidation === task.review.inventoryInvalidation.token)
      || nav.location.taskId !== task.id || !taskPageShown() || task.attempts.close.closePending
      || (task.snapshot.taskKind === "sync-plan" && task.review.workPane !== "verify") ? "defer" : "start";
  },
  // A stored load failure (Reload view) counts as held: only a return or Reload reads it (U10).
  held: task => task.review.inventoryReview !== null && task.review.inventoryReviewSessionId === task.snapshot.sessionId
    && (task.review.inventoryReview.reload == null || task.review.inventoryReview.reload.message?.code === "view_unavailable")
    && !task.review.inventoryReview.highlightPending,
  outcome(task, result, error) {
    // An unread review keeps the load's own message.
    if (result === "unread") return;
    if (result === "unconfirmed") {
      if (task.causes.inventoryError?.code === "inventory_unavailable") {
        task.causes.inventoryError = null;
        task.review.inventoryReloadAvailable = false;
      }
      task.review.inventoryReview.reload = viewUnavailable(task.snapshot.sessionId);
      return;
    }
    const refusedScan = error?.code === "task_unavailable"
      && taskSessionState(task) === "refused" && task.review.inventoryReview !== null
      && task.review.inventoryReview.summary.request_id !== task.snapshot.requestId;
    // U9: a review still shown offers only Reload view; with none, the load's own cause.
    if (!refusedScan && task.review.inventoryReview !== null) {
      task.review.inventoryReview.reload = viewUnavailable(task.snapshot.sessionId);
      return;
    }
    task.review.inventoryReloadAvailable = !refusedScan;
    task.causes.inventoryError = refusedScan ? cause("inventory_refused_scan") : cause("inventory_unavailable", { sessionId: task.snapshot.sessionId });
  },
  after(task, run) {
    if (run.current() && task.review.inventoryReview !== run.previous) syncInventoryDetail(task.review.inventoryReview);
    followInventory(task);
  },
  updateView: updateInventoryView, delayed: "view_delayed",
  readView: (task, _review, summary) => readInventoryWindow(task.id, summary.view_revision, 0, 256),
  beginView(task, review, sessionId) {
    retireInventoryDetail(review);
    const invalidation = invalidateInventoryReview(task);
    review.inventoryForeground = {sessionId, navigation: nav.view.token, invalidation};
    return invalidation;
  },
  adoptView(task, review, summary, window, invalidation) {
    if (window.disposition !== "current" || window.view_revision !== summary.view_revision) {
      review.reload = { source: "view", message: cause("inventory_changed") };
      review.message = null;
      return;
    }
    review.summary = summary;
    review.window = window;
    task.review.inventoryViewUnconfirmed = task.review.inventoryInvalidation.token !== invalidation;
    review.scrollTop = 0;
    review.reload = null;
    review.message = summary.disposition === "conflict" ? cause("inventory_view_changed") : null;
  },
  // A view change that cannot carry on reads the review again when it was retired.
  retired(task) { void requestReviewRead(INVENTORY_SURFACE, task, "invalidated"); },
});

function queuePlanFollow(review, enableFollow = false, explicit = false) {
  queueReviewFollow(review, PLAN_SURFACE, enableFollow, explicit);
}

function navigationWindowOffset(index) { return Math.max(0, index - 4); }

function loadedFollowTarget(task, review, adapter, itemId) {
  if (review.window.view_revision !== review.summary.view_revision
      || review.window.highlight_revision !== review.summary.highlight_revision) return null;
  if (adapter.inventory) {
    return task.review.inventoryReviewSessionId === task.snapshot.sessionId && !task.review.inventoryViewUnconfirmed
      ? review.window.rows.find(row => !row.is_container && row.warning === null && row.row_id !== null
        && `${review.summary.location_id}:${row.row_id}` === itemId) : null;
  }
  return review.window.execution.session_id === task.snapshot.executionSessionId
    ? review.window.rows.find(row => row.operation_id === itemId) : null;
}

function cachedFollowTarget(task, review, adapter, itemId) {
  return review.follow.anchorKey === `${adapter.session(task)}:${review.summary.view_revision}:${itemId}`
    && Number.isSafeInteger(review.follow.anchorIndex)
    && review.follow.anchorIndex >= review.window.offset
    && review.follow.anchorIndex < review.window.offset + review.window.rows.length;
}

// The table skipped a Follow tick during the user's scroll gesture, which has
// now ended: while Follow is still on, write its current target where a tick
// for that loaded target would. A target that is not the cached, loaded one is
// read as Follow's tick reads it, so Follow catches up even if no update follows.
function resumeReviewFollow(review, adapter) {
  const task = adapter.owner(review);
  if (task === null || !review.follow?.enabled || !followEligible(review)) return;
  if (!cachedFollowTarget(task, review, adapter, adapter.target(task))) {
    queueReviewFollow(review, adapter);
    return;
  }
  review.follow.scrollOffset = Math.max(review.window.offset, navigationWindowOffset(review.follow.anchorIndex));
  review.follow.scrollExplicit = false;
  renderTasks();
}

function automaticFollowIsLocal(task) {
  const inventory = ["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind);
  const review = inventory ? task.review.inventoryReview : task.review.review;
  const adapter = inventory ? INVENTORY_SURFACE : PLAN_SURFACE;
  const target = adapter.target(task);
  return review == null || !review.follow?.enabled || !followEligible(review) || target === null
    || loadedFollowTarget(task, review, adapter, target) != null
    || cachedFollowTarget(task, review, adapter, target);
}

function cancelAutomaticReview(task) {
  if (task.review.cadence.automaticReviewTimer != null) window.clearTimeout(task.review.cadence.automaticReviewTimer);
  task.review.cadence.automaticReviewTimer = null;
}

function scheduleAutomaticReview(task, follow = false) {
  if (tasks.get(task.id) !== task || task.attempts.close.closePending || task.attempts.drain.drainUnavailable
      || taskSessionState(task) !== "active" || !taskPageShown()) return;
  task.review.cadence.automaticFollowPending ||= follow;
  task.review.cadence.automaticPaintPending ||= follow;
  const now = performance.now();
  task.review.cadence.automaticReviewAt ??= now;
  task.review.cadence.automaticReadAt ??= now;
  const due = task.review.cadence.automaticPaintPending
    ? Math.min(task.review.cadence.automaticReviewAt + 250, task.review.cadence.automaticReadAt + 500)
    : task.review.cadence.automaticReadAt + 500;
  if (task.review.cadence.automaticReviewTimer != null && task.review.cadence.automaticReviewDue <= due) return;
  cancelAutomaticReview(task);
  task.review.cadence.automaticReviewDue = due;
  const sessionId = task.snapshot.sessionId;
  task.review.cadence.automaticReviewTimer = window.setTimeout(() => {
    task.review.cadence.automaticReviewTimer = null;
    if (tasks.get(task.id) !== task || task.snapshot.sessionId !== sessionId || task.attempts.close.closePending
        || taskSessionState(task) !== "active" || task.attempts.drain.drainUnavailable || !taskPageShown()) return;
    if (performance.now() < task.review.cadence.automaticReadAt + 500
        && (!task.review.cadence.automaticPaintPending || performance.now() < task.review.cadence.automaticReviewAt + 250)) {
      scheduleAutomaticReview(task);
      return;
    }
    paintAutomaticReview(task, task.review.cadence.automaticFollowPending, performance.now() >= task.review.cadence.automaticReadAt + 500,
      task.review.cadence.automaticPaintPending);
  }, Math.max(0, due - now));
}

function paintAutomaticReview(task, follow = true, read = true, paint = true) {
  cancelAutomaticReview(task);
  const review = task.snapshot.sessionKind === "sync-execution" ? task.review.review : task.review.inventoryReview;
  const previousOffset = review?.follow?.scrollOffset;
  const previousTarget = review?.follow?.hasTarget;
  const previousEligible = review?.follow?.eligible;
  const previousMessage = review?.message;
  const land = read || automaticFollowIsLocal(task);
  if (land) task.review.cadence.automaticFollowPending = false;
  task.review.cadence.automaticPaintPending = false;
  task.review.cadence.automaticReviewAt = performance.now();
  if (read) task.review.cadence.automaticReadAt = task.review.cadence.automaticReviewAt;
  task.review.cadence.automaticReviewRunning = true;
  try {
    if (task.snapshot.sessionKind === "sync-execution") {
      if (task.review.review?.follow != null) {
        task.review.review.follow.hasTarget = planFollowTarget(task) !== null;
        if (!task.review.review.follow.hasTarget) cancelReviewFollow(task.review.review);
        else if (follow && land && task.review.review.follow.enabled && task.review.review.follow.eligible) queuePlanFollow(task.review.review);
      }
    } else {
      if (follow && land) followInventory(task);
    }
    if (paint || previousOffset !== review?.follow?.scrollOffset
        || previousTarget !== review?.follow?.hasTarget || previousEligible !== review?.follow?.eligible
        || previousMessage !== review?.message) renderTasks();
    if (read && task.snapshot.sessionKind === "sync-execution" && task.review.executionWindowDirty) void refreshExecutionWindow(task);
    else if (read && task.snapshot.sessionKind !== "sync-execution" && task.review.inventoryOverlayDirty) {
      void refreshInventoryOverlay(task, task.snapshot.sessionId, false);
    }
  } finally {
    task.review.cadence.automaticReviewRunning = false;
  }
  if (!read && (task.review.cadence.automaticFollowPending || task.review.executionWindowDirty || task.review.inventoryOverlayDirty)) {
    scheduleAutomaticReview(task);
  }
}

const FOLLOW_CODES = new Set(["follow_none", "follow_excluded", "follow_unavailable"]);

function queueReviewFollow(review, adapter, enableFollow = false, explicit = false) {
  const task = adapter.owner(review);
  if (task === null || !taskPageShown() || task.attempts.close.closePending || adapter.loading(task) || review.pending !== null
      || adapter.session(task) === null || review.follow == null) return;
  if (!explicit && taskSessionState(task) === "active" && !task.review.cadence.automaticReviewRunning) {
    scheduleAutomaticReview(task, true);
    return;
  }
  review.follow.eligible = followEligible(review);
  const operationId = adapter.target(task, explicit);
  review.follow.hasTarget = adapter.target(task, true) !== null;
  if (operationId === null) {
    cancelReviewFollow(review);
    review.follow.message = cause("follow_none", { subject: adapter.subject });
    review.message = review.follow.message;
    renderTasks();
    return;
  }
  if (enableFollow) review.follow.enabled = review.follow.eligible;
  if (!explicit && review.followRead?.token === review.follow.reads.token) return;
  const sessionId = adapter.session(task);
  const viewRevision = review.summary.view_revision;
  const lease = leaseOf(review.action, nav.view, task.review.pane);
  const followToken = review.follow.reads.token;
  const anchorKey = `${sessionId}:${viewRevision}:${operationId}`;
  const loadedTarget = adapter.inventory && explicit ? null : loadedFollowTarget(task, review, adapter, operationId);
  if (loadedTarget != null) {
    if (explicit || review.follow.anchorKey !== anchorKey) {
      cancelReviewFollow(review);
      if (explicit || review.viewportRead != null) cancelReviewWindow(review);
      review.follow.anchorKey = anchorKey;
      review.follow.anchorIndex = loadedTarget.visible_index;
      review.follow.scrollOffset = Math.max(review.window.offset, navigationWindowOffset(loadedTarget.visible_index));
      review.follow.scrollExplicit = explicit;
      review.follow.message = null;
      if (FOLLOW_CODES.has(review.message?.code)) review.message = null;
      if (!task.review.cadence.automaticReviewRunning) renderTasks();
    }
    return;
  }
  if (cachedFollowTarget(task, review, adapter, operationId)
      && (!explicit || navigationWindowOffset(review.follow.anchorIndex) >= review.window.offset)) {
    if (explicit) {
      cancelReviewFollow(review);
      cancelReviewWindow(review);
      review.follow.scrollOffset = navigationWindowOffset(review.follow.anchorIndex);
      review.follow.scrollExplicit = true;
      renderTasks();
    }
    return;
  }
  if (review.followRead?.key === anchorKey && review.followRead.token === followToken
      && review.followRead.explicit) return;
  review.followRead?.job.cancel();
  const owner = tableReadOwner(task, adapter.inventory);
  const release = owner.beginForeground();
  const current = () => adapter.owner(review) === task
    && taskPageShown() && !task.attempts.close.closePending && !adapter.loading(task) && review.pending === null
    && lease()
    && adapter.session(task) === sessionId && review.summary.view_revision === viewRevision
    && review.follow.reads.token === followToken
    && (explicit || (review.follow.enabled && review.follow.eligible && adapter.target(task) !== null));
  const job = owner.request(current, async (stillCurrent) => {
    const anchor = review.follow.anchorKey === anchorKey && Number.isSafeInteger(review.follow.anchorIndex)
      ? {disposition: "current", index: review.follow.anchorIndex}
      : await adapter.anchor(task.id, sessionId, viewRevision, operationId);
    if (!stillCurrent()) return null;
    if (anchor.disposition !== "current" || anchor.index === null) return {anchor, window: null};
    const demand = adapter.demand?.(task);
    if (!explicit) task.review.cadence.automaticReadAt = performance.now();
    const window = await adapter.window(task.id, viewRevision, navigationWindowOffset(anchor.index), 256);
    return {anchor, window, demand};
  });
  const request = {key: anchorKey, token: followToken, explicit, job};
  review.followRead = request;
  void job.promise.then((result) => {
    if (result === null || review.followRead !== request || !current()) return;
    const {anchor, window, demand} = result;
    if (window === null) {
      if (!explicit && adapter.target(task) !== operationId) return;
      review.follow.message = cause("follow_excluded", { subject: adapter.subject });
      review.message = review.follow.message;
    } else {
      if (window.disposition !== "current" || window.view_revision !== viewRevision
          || !adapter.adopt(review, window)) return;
      demand?.();
      review.follow.anchorKey = anchorKey;
      review.follow.anchorIndex = anchor.index;
      review.follow.scrollOffset = navigationWindowOffset(anchor.index);
      review.follow.scrollExplicit = explicit;
      review.follow.message = null;
      if (FOLLOW_CODES.has(review.message?.code)) review.message = null;
    }
    renderTasks();
  }).catch(() => {
    if (review.followRead === request && current() && (explicit || adapter.target(task) === operationId)) {
      review.follow.message = cause("follow_unavailable", { subject: adapter.subject });
      review.message = review.follow.message;
      renderTasks();
    }
  }).finally(() => {
    const owned = review.followRead === request;
    if (owned) review.followRead = null;
    // A changed target joins the next cadence cycle instead of chaining reads.
    const next = adapter.target(task);
    if (owned && current() && review.follow.enabled && review.follow.eligible
        && next !== null && next !== operationId) {
      if (taskSessionState(task) === "active") scheduleAutomaticReview(task, true);
      else queueReviewFollow(review, adapter);
    }
    release();
  });
}

function selectTask(taskId) {
  const task = tasks.get(taskId);
  if (task === undefined) {
    return;
  }
  nav.go({ page: "task", taskId });
  renderTasks();
  if (task.review.review !== null && task.review.reviewSessionId === task.snapshot.executionSessionId
      && task.review.review.summary.highlight_focus_node_id !== null) {
    void readPlanDetail(task.review.review, { node_id: task.review.review.summary.highlight_focus_node_id });
  }
  readListedSession(task);
  void loadTaskSetup(task);
  // A sync started from another task adds recent pairs, so an open setup re-reads them.
  if (task.snapshot.taskKind === null) void loadDefaultSetup();
  resumeReviewReads(task);
  if (task.review.executionWindowDirty) void refreshExecutionWindow(task);
  if (["sync-execution", "baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind)) paintAutomaticReview(task);
  else followInventory(task);
}

function adoptTask(summary) {
  let task = tasks.get(summary.task_id);
  // A task that moves to another session while its Execute admission is
  // unresolved reads its Plan again: the read names the execution if one exists.
  const evidenceRead = task !== undefined && task.snapshot.sessionId !== summary.session_id
    && taskAdmissionUnresolved(task);
  if (task === undefined) {
    task = createTaskRecord(summary, `Task ${nextTaskNumber}`);
    nextTaskNumber += 1;
    tasks.set(task.id, task);
  } else {
    if (task.snapshot.sessionId !== summary.session_id) {
      cancelAutomaticReview(task);
      task.review.cadence.automaticReviewAt = null;
      task.review.cadence.automaticReadAt = null;
      task.review.cadence.automaticPaintPending = false;
      task.review.cadence.automaticFollowPending = false;
      task.attempts.drain.stopDrain?.();
      task.attempts.drain.stopDrain = null;
      if (task.review.inventoryReview !== null) {
        interruptPlanHighlight(task.review.inventoryReview);
        cancelReviewWindow(task.review.inventoryReview);
        retireInventoryDetail(task.review.inventoryReview);
      }
      cancelReviewRead(INVENTORY_SURFACE, task);
      task.review.inventoryOverlayDemand.renew();
      invalidateInventoryReview(task);
      task.attempts.drain.recoveryRetry = null;
      task.attempts.drain.recoverySessionId = null;
      task.attempts.drain.recoveryRunning = false;
      task.attempts.drain.releaseRecovery = null;
      task.attempts.close.closeFailed = false;
      task.snapshot.snapshot = null;
      task.snapshot.progressPresentation = null;
    }
    if (task.snapshot.sessionId !== summary.session_id || summary.session_state !== "active") {
      const controlAttempt = task.attempts.executionControlAttempt;
      task.attempts.executionControlAttempt = null;
      if (task.review.review !== null && controlAttempt !== null
          && task.review.review.pending === controlAttempt.actionName) task.review.review.pending = null;
    }
    if (
      task.snapshot.sessionId !== null
      && summary.session_id !== null
      && task.snapshot.sessionId !== summary.session_id
      && summary.task_kind === "sync-plan"
      && task.snapshot.planRequestId === summary.plan_request_id
      && task.review.review !== null
    ) {
      if (summary.session_kind === "sync-execution") {
        setOriginalExecutionSession(task, summary.session_id);
        task.review.executionWindowDirty = true;
        task.review.executionWindowDemand.renew();
        task.review.workPane = "plan";
      }
    }
    task.snapshot.sessionId = summary.session_id;
    task.snapshot.sessionState = summary.session_state;
    task.snapshot.sessionReleased = summary.session_released;
    task.snapshot.taskKind = summary.task_kind;
    task.snapshot.requestId = summary.request_id;
    task.snapshot.planRequestId = summary.plan_request_id;
    task.snapshot.sessionKind = summary.session_kind;
    if (task.review.review?.follow != null) task.review.review.follow.hasTarget = planFollowTarget(task) !== null;
    if (summary.session_kind === "sync-execution") setOriginalExecutionSession(task, summary.session_id);
  }
  if (
    task.snapshot.sessionId !== null &&
    task.attempts.drain.stopDrain === null
  ) {
    attachTaskDrain(task);
  }
  if (
    task.snapshot.taskKind === "sync-plan"
    && (task.snapshot.sessionReleased || taskSessionState(task) === "active")
  ) {
    void requestReviewRead(PLAN_SURFACE, task, evidenceRead ? "invalidated" : "refresh");
  }
  if (task.snapshot.sessionReleased && (task.snapshot.taskKind === "inventory" || taskExecutionExists(task))) {
    void requestReviewRead(INVENTORY_SURFACE, task, "refresh");
  }
  return task;
}

function adoptTaskStart(result, sessionKind, taskKind = sessionKind) {
  taskMutation.renew();
  const observed = tasks.get(result.task_id);
  if (observed?.snapshot.sessionId === result.session_id) return observed;
  const retainedPlanRequestId = observed?.snapshot.taskKind === "sync-plan" ? observed.snapshot.planRequestId : null;
  return adoptTask({
    task_id: result.task_id,
    request_id: result.request_id,
    plan_request_id: retainedPlanRequestId ?? (taskKind === "sync-plan" ? result.request_id : null),
    session_id: result.session_id,
    session_kind: sessionKind,
    session_state: "active",
    session_released: false,
    task_kind: retainedPlanRequestId === null ? taskKind : "sync-plan",
  });
}

function attachTaskDrain(task) {
  const sessionId = task.snapshot.sessionId;
  task.attempts.drain.stopDrain = startTaskDrain(
    task.id,
    sessionId,
    (update, snapshot) => acceptTaskUpdate(task, sessionId, update, snapshot),
    (error, retry) => acceptTaskRefusal(task, sessionId, error, retry),
    {
      terminal: taskSessionState(task) !== "active",
      sessionReleased: task.snapshot.sessionReleased,
    },
    (_taskId, sessionId) => acceptTaskRelease(task, sessionId),
    (_taskId, sessionId) => acceptTaskRecovery(task, sessionId),
    (_taskId, sessionId, feedback) => acceptTaskReleaseDelay(task, sessionId, feedback),
  );
  task.attempts.drain.drainUnavailable = false;
}

function acceptTaskUpdate(task, sessionId, update, snapshot = null) {
  if (tasks.get(task.id) !== task || task.snapshot.sessionId !== sessionId) {
    return;
  }
  const execution = task.snapshot.sessionKind === "sync-execution";
  const integrity = ["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind);
  const rawGap = update?.event?.body_type === "Gap";
  const newGap = snapshot?.gap_first_missed_seq != null
    && snapshot.gap_first_missed_seq !== task.snapshot.snapshot?.gap_first_missed_seq;
  if (rawGap || newGap) {
    task.snapshot.progressPresentation = null;
    if (execution) task.snapshot.executionPresentation = null;
    const review = execution ? task.review.review : task.review.inventoryReview;
    if (review?.follow != null) {
      cancelReviewFollow(review);
      review.follow.hasTarget = false;
      review.follow.anchorKey = null;
      review.follow.anchorIndex = null;
      review.follow.scrollOffset = null;
    }
  }
  if (execution) {
    task.review.executionWindowDirty = true;
    task.review.executionWindowDemand.renew();
  }
  if ((execution || integrity) && snapshot === null) {
    if (execution) observeLinkedVerification(task, null, update);
    if (rawGap) {
      if (integrity) {
        task.review.inventoryOverlayDemand.renew();
        task.review.inventoryOverlayDirty = true;
      }
      scheduleAutomaticReview(task, true);
    }
    return;
  }
  // A live snapshot whose lifecycle the task's controls do not yet word is a
  // control change; a terminal snapshot changes the derived state but is none.
  const controlState = snapshot === null || snapshot.session_progress == null
    ? null : lifecycleControlState(snapshot);
  const controlChanged = controlState !== null && taskControlState(task) !== controlState;
  const immediate = task.snapshot.snapshot === null || controlChanged
    || task.snapshot.snapshot?.session_state !== snapshot?.session_state
    || task.snapshot.snapshot?.phase !== snapshot?.phase
    || update?.update_type === "record" || update?.event?.body_type === "Gap"
    || task.snapshot.snapshot?.gap_first_missed_seq !== snapshot?.gap_first_missed_seq;
  if (snapshot !== null) {
    if (newGap) invalidateInventoryReview(task);
    observeLinkedVerification(task, snapshot, update);
    task.snapshot.snapshot = snapshot;
    if (planReviewRefusal(task) !== null) {
      // An earlier read can still be waiting when the terminal fact arrives.
      cancelReviewRead(PLAN_SURFACE, task);
      if (task.causes.error?.code === "plan_unavailable") task.causes.error = null;
    }
    task.snapshot.progressPresentation = {
      phase: snapshot.phase,
      activeItem: snapshot.active_item,
      itemPercent: snapshot.presentation.item_percent,
      lastSettledOperationId: snapshot.last_settled_operation_id,
      lastSettledIntegrityItemId: snapshot.last_settled_integrity_item_id,
    };
    if (task.snapshot.sessionKind === "sync-execution") {
      task.snapshot.executionSnapshot = snapshot;
      task.snapshot.executionPresentation = task.snapshot.progressPresentation;
    }
    if (controlChanged) {
      if (task.attempts.executionControlAttempt?.sessionId === sessionId) {
        // Whether the last live lifecycle words another control state than the
        // request saw; a return to that state clears it.
        task.attempts.executionControlAttempt.liveMoved = controlState !== task.attempts.executionControlAttempt.controlState;
        if (!task.attempts.executionControlAttempt.pending
            && !checkableOutcome(task.attempts.executionControlAttempt.recovery)
            && !fixedOutcome(task.attempts.executionControlAttempt.recovery)
            && !(task.attempts.executionControlAttempt.independent
              && task.attempts.executionControlAttempt.accepted)) task.attempts.executionControlAttempt = null;
        // A retained attempt's request now lies behind the live lifecycle, so
        // its later acceptance names no request.
        else task.attempts.executionControlAttempt.superseded = true;
      }
      // The live lifecycle supersedes an Integrity control's reply or lost
      // outcome, which leaves with its messages.
      if (task.attempts.inventoryAction?.kind === "integrity-control"
          && task.attempts.inventoryAction.sessionId === sessionId) {
        releaseIntegrityControl(task);
      }
    }
    if (task.review.review?.follow != null && task.snapshot.sessionKind === "sync-execution") {
      task.review.review.follow.hasTarget = planFollowTarget(task) !== null;
    }
    if (integrity) {
      if (task.review.inventoryReview !== null) inventoryFollow(task, task.review.inventoryReview);
      task.review.inventoryOverlayDemand.renew();
      task.review.inventoryOverlayDirty = true;
    }
    // A new Gap changed the data under the Inventory review: it rereads while
    // shown, and a return serves it otherwise (U10: a refresh no longer does).
    if (newGap) void requestReviewRead(INVENTORY_SURFACE, task, "invalidated");
  }
  if (execution || integrity) {
    if (!immediate) {
      scheduleAutomaticReview(task, true);
      return;
    }
    cancelAutomaticReview(task);
  }
  if (update?.update_type === "record") {
    task.attempts.drain.recoveryRetry = null;
    task.attempts.drain.recoverySessionId = null;
    task.attempts.drain.recoveryRunning = false;
    task.attempts.drain.drainUnavailable = false;
    clearTaskRecoveryError(task);
    taskMutation.renew();
    const controlAttempt = task.attempts.executionControlAttempt;
    task.attempts.executionControlAttempt = null;
    if (task.review.review !== null && controlAttempt !== null
        && task.review.review.pending === controlAttempt.actionName) task.review.review.pending = null;
    if (["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind)
        && task.attempts.inventoryAction?.kind === "integrity-control") releaseIntegrityControl(task);
    if (task.attempts.close.closePending && isTerminalState(taskSessionState(task))) {
      task.attempts.close.closeTerminalSeen = true;
      continuePendingClose(task);
    }
    renderTasks();
    if (isTerminalState(taskSessionState(task))) {
      void loadTaskSetup(task);
    }
  } else if (!execution && !integrity) {
    renderTasks();
  }
  if (execution || integrity) paintAutomaticReview(task);
}

function acceptTaskRefusal(task, sessionId, error, retry = null) {
  if (tasks.get(task.id) !== task || task.snapshot.sessionId !== sessionId) {
    return;
  }
  const drainStopped = taskSessionState(task) === "active"
    && !(error instanceof TerminalPresentationError)
    && !(error instanceof TerminalSessionReleaseError);
  if (drainStopped) {
    cancelAutomaticReview(task);
    task.attempts.drain.drainUnavailable = true;
    // Stopped updates leave the Inventory review unconfirmed: it rereads while shown.
    void requestReviewRead(INVENTORY_SURFACE, task, "invalidated");
  }
  if (error instanceof TerminalSessionReleaseError && error.checkable) {
    task.attempts.drain.releaseRecovery = null;
  }
  task.attempts.drain.recoveryRetry = retry ?? (typeof error?.retry === "function" ? error.retry : null);
  task.attempts.drain.recoverySessionId = sessionId;
  task.attempts.drain.recoveryRunning = false;
  if (error instanceof TerminalSessionReleaseError && !error.checkable) {
    renderTasks();
    return;
  }
  if (drainStopped && task.snapshot.sessionKind === "sync-execution") {
    setTaskRecoveryError(task, cause("task_updates_stopped"));
  } else {
    setTaskRecoveryError(task, task.attempts.drain.recoveryRetry === null
      ? cause("task_updates_stopped_close")
      : cause("task_recovery_paused"));
  }
  renderTasks();
}

function acceptTaskRecovery(task, sessionId) {
  if (tasks.get(task.id) !== task || task.snapshot.sessionId !== sessionId) return;
  task.attempts.drain.recoveryRetry = null;
  task.attempts.drain.recoverySessionId = null;
  task.attempts.drain.recoveryRunning = false;
  task.attempts.drain.drainUnavailable = false;
  if (!checkableOutcome(task.attempts.drain.releaseRecovery)) clearTaskRecoveryError(task);
  renderTasks();
  if (task.review.executionWindowDirty || task.review.inventoryOverlayDirty) scheduleAutomaticReview(task, true);
}

function retryTaskUpdates(taskId) {
  const task = tasks.get(taskId);
  const recovery = taskRecoveryActions(task);
  if (!recovery.retryVisible || recovery.retryDisabled) return;
  if (task !== undefined && checkableOutcome(task.attempts.drain.releaseRecovery)
      && !task.attempts.drain.releaseRecovery.checking) {
    void task.attempts.drain.releaseRecovery.check();
    return;
  }
  if (
    task === undefined || task.attempts.drain.recoveryRunning || checkableOutcome(task.attempts.close.closeRecovery) ||
    task.attempts.drain.recoverySessionId !== task.snapshot.sessionId ||
    typeof task.attempts.drain.recoveryRetry !== "function"
  ) return;
  task.attempts.drain.recoveryRunning = true;
  setTaskRecoveryError(task, cause("task_updates_reconnecting"));
  renderTasks();
  try {
    if (task.attempts.drain.recoveryRetry() === false) {
      task.attempts.drain.recoveryRunning = false;
      setTaskRecoveryError(task, cause("task_updates_unavailable"));
      renderTasks();
    }
  } catch (_error) {
    task.attempts.drain.recoveryRunning = false;
    setTaskRecoveryError(task, cause("task_updates_unavailable"));
    renderTasks();
  }
}

// A list read that a task mutation overtook reads again; a caller that waits
// for the read that lands passes awaitRestart.
async function refreshTasks(awaitRestart = false) {
  const mutationBaseline = taskMutation.token;
  const result = await listTasks();
  if (mutationBaseline !== taskMutation.token) {
    const restart = refreshTasks(awaitRestart);
    if (awaitRestart) await restart;
    return;
  }
  const retainedIds = new Set();
  for (const summary of result.tasks) {
    retainedIds.add(summary.task_id);
    adoptTask(summary);
  }
  for (const [taskId, task] of tasks) {
    if (!retainedIds.has(taskId)) {
      cancelAutomaticReview(task);
      task.attempts.drain.stopDrain?.();
      tasks.delete(taskId);
      freeTaskSlot();
    }
  }
  // A dropped selection falls back to the newest task, as an automatic move.
  const selected = nav.location.taskId;
  const shown = selected !== null && tasks.has(selected) ? selected : tasks.size > 0 ? taskArray()[0].id : null;
  if (shown !== selected) nav.go({ taskId: shown, automatic: true });
  renderTasks();
  if (shown !== null) void loadTaskSetup(tasks.get(shown));
  // Adoption reads a Plan review only for the selected task, so a selection made
  // without selectTask reads the newly selected task's review here.
  void requestReviewRead(INVENTORY_SURFACE, currentTask(), "refresh");
  void requestReviewRead(PLAN_SURFACE, currentTask(), "refresh");
}

async function createBlankTask() {
  if (createAttempt?.running) {
    if (checkableOutcome(createAttempt.recovery)) await createAttempt.recovery.check();
    return;
  }
  if (fixedOutcome(createAttempt?.recovery)) return;
  const selectionBaseline = nav.userMove;
  const attempt = {
    running: true,
    recovery: null,
    capacityToken,
  };
  createAttempt = attempt;
  renderTasks();
  try {
    const result = await createTask((recovery) => {
      if (createAttempt === attempt) {
        attempt.recovery = recovery;
        if (recovery.message !== null) renderHostCause(recovery.message);
        renderTasks();
      }
    });
    taskMutation.renew();
    clearFullRail();
    const task = adoptTask({
      task_id: result.task_id,
      session_id: null,
      session_state: null,
      session_released: false,
      task_kind: null,
      request_id: null,
    });
    if (nav.userMove === selectionBaseline) nav.go({ page: "task", taskId: task.id });
    void loadTaskSetup(task);
    void loadDefaultSetup();
    if (createAttempt === attempt) createAttempt = null;
  } catch (error) {
    if (createAttempt !== attempt) return;
    if (error instanceof TaskCreateUncertainError) {
      attempt.running = false;
      renderHostCause(attempt.recovery?.message ?? UNKNOWN_OUTCOME_GUIDANCE);
      return;
    }
    createAttempt = null;
    // Any other definitive refusal released a slot this create may have held.
    if (error?.code !== "task_capacity") freeTaskSlot();
    renderHostCause(capacityRefusal(error, attempt.capacityToken, cause("task_create_refused")));
  } finally {
    if (createAttempt === attempt && !fixedOutcome(attempt.recovery)) createAttempt = null;
    renderTasks();
  }
}

// One bulk request at a time: the rail disables both buttons while it is in
// flight, except to check a delayed outcome of the same request.
async function controlAllRailTasks(action) {
  if (bulkControl?.running) {
    if (bulkControl.action === action && checkableOutcome(bulkControl.recovery)
        && !bulkControl.recovery.checking) await bulkControl.recovery.check();
    return;
  }
  const name = action === "pause" ? "Pause all" : "Resume all";
  const attempt = { action, running: true, recovery: null, message: null };
  bulkControl = attempt;
  renderTasks();
  try {
    const counts = await controlAllTasks(action, (recovery) => {
      if (bulkControl !== attempt) return;
      attempt.recovery = recovery;
      renderTasks();
    });
    attempt.message = cause("bulk_result", { action, counts });
  } catch (error) {
    // Bulk control is safe to repeat: a second request acts only on sessions
    // that still need it, so an unconfirmed outcome guides a retry, not a reopen.
    attempt.message = error instanceof OutcomeUnavailableError
      ? cause("bulk_unconfirmed", { name })
      : cause("bulk_not_run", { name });
  } finally {
    attempt.running = false;
    attempt.recovery = null;
    if (bulkControl === attempt) renderTasks();
  }
}

function continuePendingClose(task) {
  if (!task.attempts.close.closePending || !task.attempts.close.closeAwaitingTerminal
      || !task.attempts.close.closeTerminalSeen || task.attempts.close.closeAutoConsumed) return;
  task.attempts.close.closeAutoConsumed = true;
  task.attempts.close.closePending = false;
  if (task.review.review?.pending === "close") task.review.review.pending = null;
  void closeRetainedTask(task.id);
  // A Close that cannot start again (it returns synchronously) has ended.
  if (!task.attempts.close.closePending) resumeReviewReads(task);
}

async function closeRetainedTask(taskId) {
  const task = tasks.get(taskId);
  if (task?.attempts.close.closePending && checkableOutcome(task.attempts.close.closeRecovery)) {
    await task.attempts.close.closeRecovery.check();
    return;
  }
  if (task === undefined || taskCloseBlockReason(task) !== null) return;
  const pendingFolderRow = pageBatch?.running?.originTaskId === taskId
    && pageBatch.running.row?.stage?.startsWith("admitting-")
    ? pageBatch.running.row : null;
  if (pendingFolderRow !== null) {
    pageBatch.rows = pageBatch.rows.filter((row) => row !== pendingFolderRow);
    pageBatch.generation += 1;
    pendingFolderRow.abandonAdmission?.();
  }
  if (!task.attempts.close.closeAwaitingTerminal) {
    task.attempts.close.closeTerminalSeen = taskSessionState(task) !== null && taskSessionState(task) !== "active";
    task.attempts.close.closeAutoConsumed = false;
  }
  task.attempts.close.closeAwaitingTerminal = false;
  task.attempts.close.closeManualReady = false;
  task.attempts.close.closePending = true;
  cancelAutomaticReview(task);
  task.attempts.close.closeRecovery = null;
  task.attempts.close.closeFailed = false;
  task.causes.closeMessage = null;
  task.causes.error = null;
  cancelReviewRead(INVENTORY_SURFACE, task);
  if (task.review.inventoryReview !== null) {
    interruptPlanHighlight(task.review.inventoryReview);
    cancelReviewWindow(task.review.inventoryReview);
    renewReviewAction(task.review.inventoryReview, true);
    task.review.inventoryReview.pending = "close";
    retireInventoryDetail(task.review.inventoryReview);
  }
  if (task.review.review !== null) {
    renewReviewAction(task.review.review, true);
    task.review.review.pending = "close";
  }
  renderTasks();
  let remainsPending = false;
  try {
    const result = await closeTask(task.id, task.snapshot.sessionId, (recovery) => {
        if (tasks.get(taskId) === task) {
          task.attempts.close.closeRecovery = recovery;
          renderTasks();
        }
      });
    task.attempts.close.closeRecovery = null;
    task.attempts.close.closeFailed = false;
    task.causes.closeMessage = null;
    if (result.disposition === "closed") {
      taskMutation.renew();
      freeTaskSlot();
    }
    if (tasks.get(taskId) !== task) {
      return;
    }
    if (result.disposition === "closed") {
      if (pageBatch !== null) {
        pageBatch.rows = pageBatch.rows.filter((row) => row.originTaskId !== taskId);
      }
      task.attempts.drain.stopDrain?.();
      tasks.delete(taskId);
      if (nav.location.taskId === taskId) {
        nav.go({ taskId: tasks.size === 0 ? null : taskArray()[0].id });
        void requestReviewRead(PLAN_SURFACE, currentTask(), "refresh");
        if (currentTask()?.snapshot.taskKind === null) void loadDefaultSetup();
      }
    } else {
      remainsPending = true;
      task.attempts.close.closeAwaitingTerminal = true;
      if (task.attempts.close.closeTerminalSeen && !task.attempts.close.closeAutoConsumed) {
        continuePendingClose(task);
      } else if (task.attempts.close.closeAutoConsumed) {
        task.attempts.close.closeManualReady = true;
        task.attempts.close.closeFailed = true;
        task.causes.closeMessage = cause("close_pending");
      }
    }
  } catch (error) {
    if (tasks.get(taskId) === task) {
      if (!(error instanceof TaskCloseUncertainError)) task.attempts.close.closeRecovery = null;
      task.attempts.close.closeFailed = true;
      task.causes.closeMessage = null;
      task.causes.error = error instanceof TaskCloseUncertainError
        ? null : cause("close_refused");
      if (!checkableOutcome(task.attempts.close.closeRecovery) && !fixedOutcome(task.attempts.close.closeRecovery)
          && task.review.review?.pending === "close") task.review.review.pending = null;
      if (!checkableOutcome(task.attempts.close.closeRecovery) && !fixedOutcome(task.attempts.close.closeRecovery)
          && task.review.inventoryReview?.pending === "close") task.review.inventoryReview.pending = null;
    }
  } finally {
    if (
      !remainsPending &&
      tasks.get(taskId) === task
    ) {
      task.attempts.close.closePending = false;
      if (!checkableOutcome(task.attempts.close.closeRecovery) && !fixedOutcome(task.attempts.close.closeRecovery)
          && task.review.review?.pending === "close") task.review.review.pending = null;
      if (!checkableOutcome(task.attempts.close.closeRecovery) && !fixedOutcome(task.attempts.close.closeRecovery)
          && task.review.inventoryReview?.pending === "close") task.review.inventoryReview.pending = null;
      // The reads the Close deferred or retired are served once it ends.
      resumeReviewReads(task);
    }
    renderTasks();
  }
}

function cloneOptions(options) {
  return {
    filters: [...options.filters],
    deletion_policy: options.deletion_policy,
    trash_on_update: options.trash_on_update,
    preservation: { ...options.preservation },
    propagate_source_casing: options.propagate_source_casing,
    verify_after_execute: options.verify_after_execute,
  };
}

function cloneCandidate(candidate) {
  return candidate === null ? null : { ...candidate };
}

function cloneLocation(location) {
  return location === null ? null : {
    ...location,
    candidates: [...location.candidates],
  };
}

function snapshotLocationRow(row) {
  return {
    text: row.text,
    location: cloneLocation(row.location),
    candidate: cloneCandidate(row.candidate),
    continuationId: row.continuationId,
    mountIndex: row.mountIndex,
    revision: row.revision,
    admissionRevision: row.admissionRevision,
    pending: false,
    admissionPromise: null,
  };
}

function createForm(snapshot, recents) {
  const root = (value) => ({
    text: value?.display ?? "",
    location: value === null ? null : {
      purpose: null,
      state: "resolved",
      choice_id: null,
      continuation_id: null,
      detail: null,
    },
    candidate: value?.location_id === null || value === null ? null : {
      kind: "remembered_location", location_id: value.location_id, selected_mount: null,
    },
    continuationId: null,
    mountIndex: null,
    revision: 0,
    admissionRevision: 0,
    pending: false,
    admissionPromise: null,
  });
  const inventory = snapshot.task_kind === "inventory";
  return {
    setup: { ...snapshot, recents },
    options: snapshot.options === null ? null : cloneOptions(snapshot.options),
    source: root(inventory ? snapshot.root : snapshot.source),
    target: root(snapshot.target),
    editable: snapshot.setup_state === "default" && snapshot.task_kind === null,
    mode: inventory ? "inventory" : "sync-plan",
    revision: 0,
    attempt: null,
    actionMessage: null,
    artifactReady: snapshot.setup_state === "frozen" && snapshot.task_kind === "sync-plan"
      && snapshot.plan_again !== null,
    canPlanAgain: snapshot.plan_again !== null,
    planAgainMounts: { source: null, target: null },
  };
}

async function loadTaskSetup(task) {
  if (task === undefined || tasks.get(task.id) !== task) return;
  const revision = task.attempts.start.setupRead.renew();
  try {
    const result = await readSetup(task.id);
    if (tasks.get(task.id) !== task || task.attempts.start.setupRead.token !== revision) return;
    const retained = task.attempts.start.form;
    if (
      retained !== null && retained.editable &&
      result.snapshot.setup_state === "default" && result.snapshot.task_kind === null
    ) {
      retained.setup = { ...result.snapshot, recents: retained.setup.recents };
      retained.canPlanAgain = result.snapshot.plan_again !== null;
      task.attempts.start.form = retained;
    } else {
      task.attempts.start.form = createForm(
        result.snapshot,
        defaultSetup?.recents ?? { sources: [], targets: [], pairs: [] },
      );
    }
    renderTasks();
  } catch (_error) {
    if (tasks.get(task.id) === task && task.attempts.start.setupRead.token === revision) {
      task.causes.error = cause("setup_unreadable");
      renderTasks();
    }
  }
}

async function loadDefaultSetup() {
  const revision = ++defaultSetupRevision;
  try {
    const result = await readSetup();
    if (revision !== defaultSetupRevision) return;
    defaultSetup = result;
    for (const task of tasks.values()) {
      if (task.attempts.start.form === null && task.snapshot.taskKind === null) {
        void loadTaskSetup(task);
      } else if (task.attempts.start.form?.editable) {
        task.attempts.start.form.setup = { ...task.attempts.start.form.setup, recents: defaultSetup.recents };
      }
    }
    refreshRecentPairs();
  } catch (_error) {
    // Task-specific reads retain the existing action-guiding error path.
  }
}

function refreshRecentPairs() {
  recentPairProbeRevision += 1;
  recentPairAvailability = Object.create(null);
  for (const pair of defaultSetup?.recents.pairs ?? []) {
    recentPairAvailability[pair.mapping_id] = { source: "checking", target: "checking" };
  }
  renderTasks();
  recentPairProbePending = true;
  void runRecentPairProbe();
}

async function runRecentPairProbe() {
  if (recentPairProbeRunning || !recentPairProbePending) return;
  recentPairProbePending = false;
  const recents = defaultSetup?.recents;
  if (recents === undefined || recents.pairs.length === 0) return;
  recentPairProbeRunning = true;
  const revision = recentPairProbeRevision;
  const current = () => revision === recentPairProbeRevision
    && defaultSetup?.recents === recents;
  try {
    const result = await probeRecentPairs();
    if (!current()) return;
    for (const pair of recents.pairs) {
      const observed = result.pairs.find((item) => item.mapping_id === pair.mapping_id
        && item.source_id === pair.source.location_id && item.target_id === pair.target.location_id);
      const endpointState = (state) => state === "resolved" ? "online"
        : state === "offline" || state === "missing" ? "offline"
          : state === undefined ? "unknown" : "unavailable";
      recentPairAvailability[pair.mapping_id] = {
        source: endpointState(observed?.source_state),
        target: endpointState(observed?.target_state),
      };
    }
  } catch (_error) {
    if (current()) {
      for (const pair of recents.pairs) {
        recentPairAvailability[pair.mapping_id] = { source: "unknown", target: "unknown" };
      }
    }
  } finally {
    recentPairProbeRunning = false;
    if (current()) renderTasks();
    if (recentPairProbePending) void runRecentPairProbe();
  }
}

function currentTask() {
  return nav.location.taskId === null ? null : tasks.get(nav.location.taskId) ?? null;
}

function currentForm() {
  return currentTask()?.attempts.start.form ?? null;
}

function formIsEditable(form) {
  return form !== null && form.editable && form.attempt === null;
}

function originHasPendingBatch(taskId) {
  return pageBatch?.rows.some((row) => row.originTaskId === taskId
    && ["queued", "submitting", "unknown"].includes(row.state)) ?? false;
}

function batchTaskBlockReason(taskId) {
  const pendingFolderRow = pageBatch?.running?.originTaskId === taskId
    && pageBatch.running.row?.stage?.startsWith("admitting-")
    ? pageBatch.running.row : null;
  if (pageBatch?.running?.originTaskId === taskId && pendingFolderRow === null) {
    return cause("close_batch_active");
  }
  const retained = pageBatch?.rows.find((row) => ["submitting", "unknown"].includes(row.state)
    && row !== pendingFolderRow && (row.originTaskId === taskId || row.taskId === taskId));
  return retained === undefined
    ? null
    : cause("close_batch_pair");
}

function batchTaskStartMessage(taskId) {
  const row = pageBatch?.rows.find((value) => ["submitting", "unknown"].includes(value.state)
    && value.taskId === taskId && value.originTaskId !== taskId);
  if (row !== undefined) {
    const origin = tasks.get(row.originTaskId);
    return cause("batch_elsewhere", { origin: origin?.label ?? null });
  }
  return null;
}

function locationPurpose(form, rowName) {
  return rowName === "source" && form.mode === "inventory" ? "inventory" : rowName;
}

function clearLocationChoice(row) {
  row.location = null;
  row.continuationId = null;
  row.mountIndex = null;
  row.admissionRevision += 1;
  row.pending = false;
  row.admissionPromise = null;
}

function editMode(mode) {
  const form = currentForm();
  if (!formIsEditable(form) || !["sync-plan", "inventory"].includes(mode) || form.mode === mode) return;
  form.mode = mode;
  form.revision += 1;
  form.source.revision += 1;
  clearLocationChoice(form.source);
  form.actionMessage = null;
  renderTasks();
}

function acceptTaskRelease(task, sessionId) {
  if (tasks.get(task.id) !== task || task.snapshot.sessionId !== sessionId) return;
  task.attempts.drain.releaseRecovery = null;
  task.attempts.drain.recoveryRetry = null;
  task.attempts.drain.recoverySessionId = null;
  task.attempts.drain.recoveryRunning = false;
  clearTaskRecoveryError(task);
  task.snapshot.sessionReleased = true;
  if (task.snapshot.sessionKind === "sync-execution") {
    if (task.review.review?.follow != null) task.review.review.follow.hasTarget = planFollowTarget(task) !== null;
    task.review.executionWindowDirty = true;
    task.review.executionWindowDemand.renew();
  } else if (task.snapshot.taskKind === "sync-plan" && taskExecutionExists(task)
      && ["inventory", "baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind)) {
    if (task.review.review !== null) retireExecutionDetail(task.review.review);
    markExecutionWindowDirty(task);
  }
  renderTasks();
  if (task.snapshot.taskKind === "sync-plan" && ["sync-plan", "sync-execution"].includes(task.snapshot.sessionKind)) {
    void requestReviewRead(PLAN_SURFACE, task, "invalidated");
  }
  if (task.snapshot.taskKind === "inventory" || taskExecutionExists(task)) {
    void requestReviewRead(INVENTORY_SURFACE, task, "invalidated");
  }
}

function acceptTaskReleaseDelay(task, sessionId, recovery) {
  if (tasks.get(task.id) !== task || task.snapshot.sessionId !== sessionId) return;
  task.attempts.drain.releaseRecovery = recovery;
  task.attempts.drain.recoverySessionId = sessionId;
  renderTasks();
}

function retireExecutionDetail(review) {
  if (review === null || review === undefined) return;
  review.executionDetail = null;
}

function retirePlanDetail(review) {
  review.planDetail = null;
}

function retireInventoryDetail(review) {
  review.detailRead.renew();
  review.detail = null;
}

function inventoryCommandId() {
  const bytes = new Uint8Array(16);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
}

// The page's labels for the two visibility actions name the result.
function inventoryResultMessage(result, unconfirmed = false) {
  const label = result.action === "acknowledge" ? "Acknowledge missing" : "Restore visibility";
  return cause("inventory_result", { label, applied: result.applied, noop: result.noop,
    stale: result.stale, conflict: result.conflict, unresolved: result.unresolved_count,
    total: result.total, unconfirmed });
}

async function replaceInventoryPublication(task, review, summary, action, sessionId, publication, navigation) {
  const stillOwned = () => tasks.get(task.id) === task && task.review.inventoryReview === review
    && review.action.token === action && task.snapshot.sessionId === sessionId
    && review.summary.request_id === publication && nav.view.token === navigation;
  const authoritative = summary.disposition === "conflict"
    ? await openInventoryView(task.id) : summary;
  if (!stillOwned()) return false;
  const window = await readInventoryWindow(task.id, authoritative.view_revision, review.window.offset, 256);
  if (!stillOwned() || window.disposition !== "current"
      || window.view_revision !== authoritative.view_revision) return false;
  review.summary = authoritative;
  review.window = window;
  review.reload = null;
  return true;
}

async function changeInventorySelection(review, nodeId, selected, highlightedScope = false) {
  const clickedViewRevision = review.summary.view_revision;
  const clickedHighlightRevision = review.summary.highlight_revision;
  interruptPlanHighlight(review);
  cancelReviewWindow(review);
  await (review.highlightQueue ?? Promise.resolve()).catch(() => {});
  const task = currentInventoryTask(review);
  if (task === null || task.review.inventoryLoading || task.attempts.inventoryAction?.pending
      || task.attempts.inventoryAction?.accepted
      || review.pending !== null || !task.snapshot.sessionReleased || taskSessionState(task) === "active"
      || task.review.inventoryViewUnconfirmed || review.summary.request_id !== task.snapshot.requestId
      || typeof selected !== "boolean" || review.summary.view_revision !== clickedViewRevision) return;
  const action = renewReviewAction(review);
  const sessionId = task.snapshot.sessionId;
  const publication = review.summary.request_id;
  const revision = review.summary.view_revision;
  const navigation = nav.view.token;
  review.pending = "selection";
  const invalidation = invalidateInventoryReview(task);
  review.inventoryForeground = {sessionId, navigation, invalidation};
  review.message = cause("updating_selected_files");
  renderTasks();
  const releaseForeground = tableReadOwner(task, true).beginForeground();
  try {
    const summary = highlightedScope
      ? await setInventoryHighlightedSelection(task.id, publication, revision, clickedHighlightRevision, selected)
      : await setInventorySelection(task.id, publication, revision, nodeId, selected);
    if (currentInventoryTask(review) !== task || review.action.token !== action
        || task.snapshot.sessionId !== sessionId || review.summary.request_id !== publication) return;
    const replaced = await replaceInventoryPublication(task, review, summary, action, sessionId, publication, navigation);
    if (replaced) {
      task.review.inventoryViewUnconfirmed = task.review.inventoryInvalidation.token !== invalidation;
      review.message = summary.disposition === "conflict"
      ? highlightedScope ? cause("highlight_changed_select")
        : cause("selection_changed_elsewhere") : null;
    }
    else {
      review.reload = { source: "view", message: cause("selection_changed_reload") };
      review.message = null;
    }
  } catch (_error) {
    if (currentInventoryTask(review) === task && review.action.token === action) {
      try {
        const replaced = await replaceInventoryPublication(task, review, {disposition: "conflict"},
          action, sessionId, publication, navigation);
        if (replaced) task.review.inventoryViewUnconfirmed = task.review.inventoryInvalidation.token !== invalidation;
        review.message = replaced
          ? cause("selection_unavailable_shown")
          : cause("selection_unavailable_reload");
        review.reload = replaced ? null : {source:"view", message:review.message};
        if (!replaced) review.message = null;
      } catch (_reloadError) {
        review.reload = { source: "view", message: cause("selection_unavailable_reload") };
        review.message = null;
      }
    }
  } finally {
    if (tasks.get(task.id) === task && task.snapshot.sessionId === sessionId
        && (nav.view.token !== navigation || task.review.inventoryReview !== review || review.action.token !== action)) {
      void requestReviewRead(INVENTORY_SURFACE, task, "invalidated");
    }
    if (tasks.get(task.id) === task && task.review.inventoryReview === review
        && review.action.token === action) {
      review.pending = null;
      renderTasks();
    }
    releaseForeground();
  }
}

function inventoryIntegrityEligible(task, review, mode, allowedAttempt = null, scope = "selected") {
  return currentInventoryTask(review) === task && !task.review.inventoryLoading
    && (task.attempts.inventoryAction === null || task.attempts.inventoryAction === allowedAttempt
      || (!task.attempts.inventoryAction.pending && !task.attempts.inventoryAction.accepted))
    && review.pending === null
    && (task.snapshot.taskKind === "inventory" || task.snapshot.taskKind === "sync-plan")
    && (scope !== "copied" || (task.snapshot.taskKind === "sync-plan" && taskExecutionExists(task)
      && originalExecution(task) !== null && originalExecution(task).has_successful_copied_files !== false))
    && task.snapshot.sessionReleased && taskSessionState(task) !== "active" && !task.review.inventoryViewUnconfirmed
    && review.summary.request_id === task.snapshot.requestId
    && (scope === "copied" || review.summary.selected_file_count > 0);
}

function cancelInventoryIntegrityStart(task, attempt) {
  if (task.attempts.inventoryAction !== attempt || attempt.kind !== "integrity-start") return;
  task.attempts.inventoryAction = null;
  renderTasks();
  flushReviewSearch(INVENTORY_SURFACE, task);
}

async function startInventoryIntegrityAction(review, mode, returnFocus, scope = "selected") {
  const task = currentInventoryTask(review);
  if (task === null || !inventoryIntegrityEligible(task, review, mode, null, scope)
      || !["baseline", "verify", "rebaseline"].includes(mode)) return;
  const attempt = {
    kind: "integrity-start", mode, scope, review, taskId: task.id,
    requestId: review.summary.request_id, revision: review.summary.view_revision,
    selectedCount: review.summary.selected_file_count, commandId: inventoryCommandId(),
    hiddenSelectedCount: review.summary.hidden_selected_file_count,
    pending: true, recovery: null, submissionStarted: false,
    message: mode === "rebaseline" ? cause("integrity_confirm_rebaseline")
      : cause("integrity_starting", { mode }),
  };
  task.attempts.inventoryAction = attempt;
  renderTasks();
  if (mode !== "rebaseline") {
    await submitInventoryIntegrity(task, attempt);
    return;
  }
  try {
    rebaselineConfirmation.show({
      destructiveOperationCount: attempt.selectedCount,
      countDetail: `${attempt.hiddenSelectedCount} hidden by filters or search`,
      returnFocus,
      onCancel: () => cancelInventoryIntegrityStart(task, attempt),
      onConfirm: () => { void submitInventoryIntegrity(task, attempt); },
    });
  } catch (_error) {
    cancelInventoryIntegrityStart(task, attempt);
    if (task.review.inventoryReview === review) {
      review.message = cause("rebaseline_unavailable");
      renderTasks();
    }
  }
}

async function submitInventoryIntegrity(task, attempt) {
  if (task.attempts.inventoryAction !== attempt || attempt.submissionStarted) return;
  const review = task.review.inventoryReview;
  if (review !== attempt.review || !inventoryIntegrityEligible(task, review, attempt.mode, attempt, attempt.scope)
      || review.summary.request_id !== attempt.requestId
      || review.summary.view_revision !== attempt.revision
      || (attempt.scope === "selected" && (review.summary.selected_file_count !== attempt.selectedCount
        || review.summary.hidden_selected_file_count !== attempt.hiddenSelectedCount))) {
    task.attempts.inventoryAction = null;
    if (review !== null) {
      review.message = cause("selection_changed_reloading");
      renderTasks();
      void requestReviewRead(INVENTORY_SURFACE, task, "invalidated");
    }
    return;
  }
  attempt.submissionStarted = true;
  attempt.message = cause("integrity_starting", { mode: attempt.mode });
  renderTasks();
  const stillOwned = () => tasks.get(task.id) === task && task.attempts.inventoryAction === attempt;
  try {
    const result = await startInventoryIntegrity(task.id, attempt.requestId, attempt.commandId,
      attempt.revision, attempt.mode, attempt.mode === "rebaseline",
      ownedAttemptRecovery(attempt, stillOwned, (recovery) => {
        attempt.message = recovery.message;
      }), attempt.scope);
    if (!stillOwned()) return;
    task.attempts.inventoryAction = null;
    adoptTaskStart(result, attempt.mode, task.snapshot.taskKind);
    review.message = null;
    renderTasks();
    if (task.review.inventoryReview?.queuedSearchQuery != null) {
      flushReviewSearch(INVENTORY_SURFACE, task);
      void requestReviewRead(INVENTORY_SURFACE, task, "refresh");
    }
    try { await refreshTasks(); } catch (_error) {
      // The admitted session and attached drain already own current status.
    }
  } catch (error) {
    if (!stillOwned()) return;
    if (error instanceof StartPlanUncertainError || error instanceof OutcomeUnavailableError) {
      attempt.message = attempt.recovery?.message ?? cause("integrity_waiting");
    } else {
      attempt.pending = false;
      attempt.recovery = null;
      attempt.message = taskStartFailureMessage(error, attempt.scope === "copied"
        ? "verification_not_started" : "integrity_not_started");
      review.message = attempt.message;
      task.attempts.inventoryAction = null;
      if (task.review.inventoryReview?.queuedSearchQuery != null) void requestReviewRead(INVENTORY_SURFACE, task, "invalidated");
    }
    renderTasks();
  }
}

// An Integrity control's status messages leave with the attempt, so none names
// a Check outcome or reply that its release retired.
function releaseIntegrityControl(task) {
  task.attempts.inventoryAction = null;
}

async function controlInventoryIntegrity(review, actionName) {
  const task = currentInventoryTask(review);
  if (task === null || task.attempts.inventoryAction?.pending || task.attempts.inventoryAction?.accepted
      || review.pending !== null || task.attempts.drain.drainUnavailable
      || taskSessionState(task) !== "active" || task.snapshot.sessionId === null
      || !["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind)
      || !["pause", "resume", "cancel"].includes(actionName)) return;
  const attempt = { kind: "integrity-control", sessionId: task.snapshot.sessionId, actionName,
    pending: true, accepted: false, recovery: null, refusal: null };
  task.attempts.inventoryAction = attempt;
  renderTasks();
  const stillOwned = () => tasks.get(task.id) === task && task.snapshot.sessionId === attempt.sessionId
    && task.attempts.inventoryAction === attempt;
  try {
    const result = await controlIntegrity(task.id, attempt.sessionId, actionName,
      ownedAttemptRecovery(attempt, stillOwned));
    if (!stillOwned()) return;
    attempt.pending = false;
    attempt.accepted = result.accepted;
    attempt.refusal = result.accepted ? null : cause("control_not_accepted", { action: actionName, detail: result.detail });
  } catch (error) {
    if (!stillOwned()) return;
    attempt.pending = error instanceof OutcomeUnavailableError;
    attempt.refusal = attempt.pending ? null
      : cause("control_refused", { action: actionName });
  } finally {
    if (stillOwned()) renderTasks();
  }
}

async function checkInventoryOutcome(task) {
  const attempt = task.attempts.inventoryAction;
  if (tasks.get(task.id) !== task || !attempt?.pending
      || !checkableOutcome(attempt.recovery) || attempt.recovery.checking) return;
  renderTasks();
  try {
    await attempt.recovery.check();
  } catch (_error) {
    // The live recovery handle retains the original outcome.
  } finally {
    if (task.attempts.inventoryAction === attempt) renderTasks();
  }
}

function inventoryActionEligible(task, review, kind, nodeId) {
  if (task === null || currentInventoryTask(review) !== task || task.review.inventoryLoading
      || task.attempts.inventoryAction?.pending || task.attempts.inventoryAction?.accepted
      || (kind !== "refresh" && task.review.inventoryViewUnconfirmed) || review.pending !== null
      || !task.snapshot.sessionReleased || taskSessionState(task) === "active"
      || checkableOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.close.closeRecovery)) return false;
  if (nodeId !== null) {
    const row = review.window.rows.find((value) => value.node_id === nodeId)
      ?? (review.detail?.row?.node_id === nodeId ? review.detail.row : null)
      ?? (kind === "refresh" && review.activeRefreshTarget?.node_id === nodeId
        && review.activeRefreshTarget.viewRevision === review.summary.view_revision
        && review.activeRefreshTarget.publication === review.summary.request_id ? review.activeRefreshTarget : null);
    if (row === null || row.warning !== null) return false;
  }
  return kind === "refresh" || review.summary.request_id === task.snapshot.requestId;
}

async function runInventoryAction(review, kind, nodeId) {
  const task = currentInventoryTask(review);
  if (!inventoryActionEligible(task, review, kind, nodeId)) return;
  const attempt = {
    kind, requestId: task.snapshot.requestId, revision: review.summary.view_revision,
    nodeId, commandId: inventoryCommandId(), review,
    pending: true, recovery: null,
    message: kind === "refresh" ? cause("inventory_scan_starting") : cause("visibility_updating"),
  };
  task.attempts.inventoryAction = attempt;
  const { requestId, revision } = attempt;
  cancelReviewWindow(review);
  retireInventoryDetail(review);
  renderTasks();
  const stillOwned = () => tasks.get(task.id) === task && task.attempts.inventoryAction === attempt;
  const attachRecovery = ownedAttemptRecovery(attempt, stillOwned, () => {
    attempt.message = attempt.recovery?.message ?? cause("inventory_waiting");
  });
  const onDelayed = (recovery) => attachRecovery(
    typeof recovery?.check === "function" ? recovery : attempt.recovery,
  );
  try {
    const result = kind === "refresh"
      ? await refreshInventory(task.id, requestId, attempt.commandId, revision, nodeId, onDelayed)
      : await (kind === "acknowledge" ? acknowledgeInventory : restoreInventory)(
        task.id, requestId, attempt.commandId, revision, nodeId, onDelayed);
    if (!stillOwned()) return;
    attempt.pending = false;
    attempt.recovery = null;
    if (kind === "refresh") {
      adoptTaskStart(result, "inventory");
      attempt.message = null;
      renderTasks();
      try { await refreshTasks(); } catch (_error) {
        // The admitted identity and its live drain already own current task status.
      }
    } else {
      attempt.message = inventoryResultMessage(result);
      invalidateInventoryReview(task);
      if (nav.location.taskId === task.id && taskPageShown() && task.snapshot.requestId === requestId) {
        const read = await requestReviewRead(INVENTORY_SURFACE, task, "invalidated");
        if (stillOwned() && read !== "adopted") attempt.message = inventoryResultMessage(result, true);
      }
    }
  } catch (error) {
    if (!stillOwned()) return;
    if (error instanceof StartPlanUncertainError || error instanceof OutcomeUnavailableError) {
      attempt.pending = true;
      attempt.message = attempt.recovery?.message ?? UNKNOWN_OUTCOME_GUIDANCE;
    } else {
      attempt.pending = false;
      attempt.recovery = null;
      attempt.message = taskStartFailureMessage(error, kind === "refresh"
        ? "inventory_refresh_refused" : "visibility_refused");
    }
  } finally {
    if (stillOwned()) renderTasks();
  }
}

function currentInventoryTask(review) {
  const task = currentTask();
  return task !== null && taskPageShown() && !task.attempts.close.closePending
    && task.review.inventoryReview === review
    && (task.snapshot.taskKind === "inventory" || task.review.workPane === "verify") ? task : null;
}

async function refreshInventoryOverlay(task, sessionId = task.snapshot.sessionId, dirty = true) {
  if (tasks.get(task.id) !== task || task.snapshot.sessionId !== sessionId
      || !["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind)) return;
  if (dirty) {
    task.review.inventoryOverlayDemand.renew();
    task.review.inventoryOverlayDirty = true;
  }
  if (taskSessionState(task) === "active" && !task.review.cadence.automaticReviewRunning) {
    scheduleAutomaticReview(task);
    return;
  }
  const reads = tableReadOwner(task, true);
  if (task.review.inventoryOverlayRunning || reads.busy) return;
  task.review.inventoryOverlayRunning = true;
  let attemptedDemand = task.review.inventoryOverlayDemand.token;
  try {
    while (tasks.get(task.id) === task && task.snapshot.sessionId === sessionId) {
      if (taskSessionState(task) === "active" && !task.review.cadence.automaticReviewRunning) break;
      const request = task.review.inventoryOverlayDemand.token;
      attemptedDemand = request;
      const review = task.review.inventoryReview;
      if (review === null || nav.location.taskId !== task.id || !taskPageShown() || task.attempts.close.closePending
          || (task.snapshot.taskKind === "sync-plan" && task.review.workPane !== "verify")) break;
      if (reads.busy) break;
      task.review.inventoryOverlayDirty = false;
      const action = review.action.token;
      const navigation = nav.view.token;
      const publication = review.summary.request_id;
      const revision = review.summary.view_revision;
      const highlightRevision = review.summary.highlight_revision;
      const offset = review.window.offset;
      const ticket = reads.captureRefresh(request);
      const highlightRun = review.highlightRun.token;
      const windowRequest = review.windowRequest.token;
      const detail = review.detail?.state === "current" ? review.detail : null;
      task.review.cadence.automaticReadAt = performance.now();
      const [windowRead, detailRead] = await Promise.allSettled([
        readInventoryWindow(task.id, revision, offset, 256),
        detail === null ? Promise.resolve(null)
          : getInventoryDetail(task.id, revision, detail.row.node_id),
      ]);
      const window = windowRead.status === "fulfilled" && detailRead.status === "fulfilled"
        ? windowRead.value : null;
      const detailResponse = detailRead.status === "fulfilled" ? detailRead.value : null;
      const stillCurrent = tasks.get(task.id) === task && task.snapshot.sessionId === sessionId
        && task.review.inventoryReview === review && review.summary.request_id === publication;
      // Navigation away keeps the demand (reread), so a return reads it again.
      const disposition = reads.refreshDisposition(ticket, stillCurrent,
        nav.location.taskId === task.id && nav.view.token === navigation && taskPageShown()
        && !task.attempts.close.closePending
        && (task.snapshot.taskKind === "inventory" || task.review.workPane === "verify")
        && review.action.token === action && review.summary.view_revision === revision
        && review.highlightRun.token === highlightRun && review.windowRequest.token === windowRequest
        && review.window.offset === offset && review.summary.highlight_revision === highlightRevision,
        task.review.inventoryOverlayDemand.token);
      const highlightSummary = window === null ? null : inventoryWindowSummary(review, window, revision);
      if (disposition === "current" && window?.disposition === "current" && window.view_revision === revision
          && highlightSummary !== null
          && review.summary.highlight_revision === highlightRevision) {
        review.summary = highlightSummary;
        review.window = window;
        if (detailResponse !== null && detailResponse.disposition === "current"
            && detailResponse.view_revision === revision && review.detail === detail) {
          detail.response = detailResponse;
        }
        renderTasks();
      } else if (disposition === "reread") {
        // Independent foreground invalidation retains demand even when a read failed.
        task.review.inventoryOverlayDirty = true;
        if (reads.busy) break;
        if (task.review.inventoryOverlayDemand.token === request) task.review.inventoryOverlayDemand.renew();
      }
      if (disposition === "retired" || task.review.inventoryOverlayDemand.token === request) break;
    }
  } catch (_error) {
    // Live progress remains available from the task drain; the next update or release rereads the overlay.
  } finally {
    task.review.inventoryOverlayRunning = false;
    if (tasks.get(task.id) === task && task.review.inventoryOverlayDemand.token !== attemptedDemand
        && ["baseline", "verify", "rebaseline"].includes(task.snapshot.sessionKind)) {
      void refreshInventoryOverlay(task, task.snapshot.sessionId, false);
    }
  }
}

function invalidateInventoryReview(task) {
  task.review.inventoryViewUnconfirmed = true;
  return task.review.inventoryInvalidation.renew();
}

// What a review's reread carries from the review it replaces, for both pages:
// reviews are stored per task, so a reread of the same publication (a run's
// end, Reload view, recovery) keeps the active node and the viewport position, as reopening
// does; another publication (Plan again) opens fresh, with null.
function carriedPresentation(surface, previous, summary) {
  if (previous == null || surface.publication(previous.summary) !== surface.publication(summary)) return null;
  return {activeNodeId: previous.activeNodeId ?? null, scrollTop: previous.scrollTop ?? 0};
}

// Inventory's review load body (requestReviewRead starts it): it reads the
// review and reports its result; the owner settles the load.
async function readInventoryReview(task, run) {
  const request = task.review.inventoryLoad.renew();
  const invalidation = task.review.inventoryInvalidation.token;
  const sessionId = task.snapshot.sessionId;
  const lease = leaseOf(task.review.inventoryLoad, nav.view, task.review.pane);
  const previousReview = task.review.inventoryReview;
  const retainedFollow = task.review.inventoryReview?.follow?.sessionId === sessionId ? task.review.inventoryReview.follow : null;
  if (task.review.inventoryReview !== null) {
    interruptPlanHighlight(task.review.inventoryReview);
    cancelReviewWindow(task.review.inventoryReview);
    renewReviewAction(task.review.inventoryReview, true);
    task.review.inventoryReview.pending = closeHoldsReview(task) ? "close" : null;
    retireInventoryDetail(task.review.inventoryReview);
  }
  task.review.inventoryViewUnconfirmed = true;
  task.causes.inventoryError = null;
  task.review.inventoryReloadAvailable = false;
  renderTasks();
  const stillCurrent = () => tasks.get(task.id) === task && lease()
    && task.snapshot.sessionId === sessionId && nav.location.taskId === task.id
    && (task.snapshot.taskKind === "inventory" || task.review.workPane === "verify")
    && taskPageShown() && !task.attempts.close.closePending;
  Object.assign(run, { current: stillCurrent, previous: previousReview,
    owns: () => task.review.inventoryLoad.token === request,
    // An invalidation or navigation during the load reads again after it.
    again: () => nav.location.taskId !== task.id || !taskPageShown()
      || (task.snapshot.taskKind !== "inventory" && task.review.workPane !== "verify") ? null
      : task.review.inventoryInvalidation.token !== invalidation ? "invalidated" : !lease() ? "return" : null });
  try {
    const summary = await openInventoryView(task.id);
    if (!stillCurrent()) return "retired";
    const carried = carriedPresentation(INVENTORY_SURFACE, previousReview, summary);
    const viewport = carried === null ? undefined : previousReview.viewport;
    const rowHeight = viewport?.rowHeight;
    const maximumTop = viewport === undefined ? 0
      : Math.max(0, summary.visible_row_count * rowHeight - viewport.height);
    let scrollTop = Math.min(carried?.scrollTop ?? 0, maximumTop);
    if (viewport?.nodeId != null) {
      const anchor = await getInventoryWindow(task.id, summary.view_revision,
        Math.floor(scrollTop / rowHeight), 1, viewport.nodeId);
      if (!stillCurrent()) return "retired";
      if (anchor.disposition !== "current" || anchor.view_revision !== summary.view_revision) {
        task.causes.inventoryError = cause("inventory_changed");
        task.review.inventoryReloadAvailable = true;
        return "changed";
      }
      if (Number.isSafeInteger(anchor.anchor_visible_index)) {
        scrollTop = Math.max(0, Math.min(anchor.anchor_visible_index * rowHeight + viewport.delta, maximumTop));
      }
    }
    const offset = viewport === undefined ? 0 : Math.floor(scrollTop / rowHeight);
    const window = await readInventoryWindow(task.id, summary.view_revision, offset, 256);
    if (!stillCurrent()) return "retired";
    if (window.disposition !== "current" || window.view_revision !== summary.view_revision) {
      task.causes.inventoryError = cause("inventory_changed");
      task.review.inventoryReloadAvailable = true;
      return "changed";
    }
    // The carried node stays active where the window anchors it, with its Refresh target.
    const retainedTarget = task.review.inventoryReview?.activeRefreshTarget;
    const retainActive = carried?.activeNodeId != null && retainedTarget?.node_id === carried.activeNodeId
      && window.anchor_node_id === carried.activeNodeId && Number.isSafeInteger(window.anchor_visible_index);
    task.review.inventoryReview = {
      summary, window, pending: closeHoldsReview(task) ? "close" : null, message: null, reload: null,
      queuedSearchQuery: previousReview?.queuedSearchQuery ?? null,
      action: slot("review-action"), windowRequest: slot("window-request"), highlightRun: slot("highlight-run"), detailRead: slot("inventory-detail"), detail: null, scrollTop,
      passiveRevealWindow: previousReview === null ? null : window,
      highlightQueue: Promise.resolve(),
      follow: retainedFollow,
      activeNodeId: retainActive ? carried.activeNodeId : null,
      activeRefreshTarget: retainActive ? {...retainedTarget,
        viewRevision:summary.view_revision, publication:summary.request_id} : null,
    };
    inventoryFollow(task, task.review.inventoryReview);
    task.review.inventoryReviewSessionId = sessionId;
    task.review.inventoryViewUnconfirmed = task.review.inventoryInvalidation.token !== invalidation;
    return "adopted";
  } catch (error) {
    run.error = error;
    return stillCurrent() ? "failed" : "retired";
  }
}

// One view change for each review. The surface names what differs; the frame
// owns the guards, so a change starts, adopts, fails and settles under one set.
// A change that carries on (Plan, U7) holds its retained review and action;
// one that does not also holds navigation, the session and the publication.
function changePlanView(review, patch) { return changeReviewView(PLAN_SURFACE, review, patch); }
function changeInventoryView(review, patch) { return changeReviewView(INVENTORY_SURFACE, review, patch); }

function viewOwner(surface, review) {
  if (!surface.carriesOn) return surface.owner(review);
  const task = tasks.get(review?.summary?.task_id) ?? null;
  return task !== null && surface.review(task) === review ? task : null;
}

async function changeReviewView(surface, review, patch, queued = false) {
  if (surface.interruptOnEntry) interruptPlanNavigation(review);
  const task = queued ? viewOwner(surface, review) : surface.owner(review);
  if (task === null || (!queued && !taskPageShown())) return;
  const search = Object.keys(patch).length === 1 && typeof patch.searchQuery === "string";
  // A search typed while the review loads is sent after it (flushReviewSearch);
  // other Plan gestures are sent at once.
  if ((search && surface.loading(task)) || surface.blocks?.(task)) {
    if (search) review.queuedSearchQuery = patch.searchQuery;
    return;
  }
  const leavesFollow = ["searchQuery", "filters", "sortColumn", "sortDirection"]
    .some(key => Object.prototype.hasOwnProperty.call(patch, key));
  // U5: a search typed while a view change is pending turns Follow off too.
  if (review.pending !== null) {
    if (review.pending === "view" && search) review.queuedSearchQuery = patch.searchQuery;
    if (leavesFollow && review.follow != null) { review.follow.enabled = false; review.follow.reads.renew(); }
    return;
  }
  // Pending before anything that can render: a render that shows neither the
  // query pending nor queued lets the search field take the old query back.
  const action = renewReviewAction(review);
  review.pending = "view";
  review.message = cause("view_pending");
  // The newest typed search wins: one sent retires any older queued search.
  if (typeof patch.searchQuery === "string") review.queuedSearchQuery = null;
  if (leavesFollow && review.follow != null) { review.follow.enabled = false; review.follow.reads.renew(); }
  if (!surface.interruptOnEntry) interruptPlanNavigation(review);
  const lease = surface.carriesOn ? leaseOf(review.action) : leaseOf(review.action, nav.view);
  const sessionId = task.snapshot.sessionId;
  const publication = review.summary.request_id;
  const anchorNodeId = review.window.rows[0]?.node_id ?? null;
  const sortColumn = patch.sortColumn ?? review.summary.sort_column;
  const gesture = {
    searchQuery: patch.searchQuery ?? review.summary.search_query,
    filters: [...(patch.filters ?? review.summary.filters)],
    sortColumn,
    sortDirection: sortColumn === "path" ? "ascending" : patch.sortDirection ?? review.summary.sort_direction,
    collapseNodeId: patch.collapseNodeId ?? null,
    collapsed: patch.collapseNodeId === undefined ? null : patch.collapsed,
  };
  const begun = surface.beginView?.(task, review, sessionId);
  const current = () => viewOwner(surface, review) === task && lease()
    && (surface.carriesOn || (task.snapshot.sessionId === sessionId && review.summary.request_id === publication));
  const releaseForeground = tableReadOwner(task, surface.inventory).beginForeground();
  renderTasks();
  let recover = false;
  try {
    const summary = await surface.updateView(task.id, review.summary.view_revision, gesture, () => {
      if (current()) {
        review.reload = { source: "view", message: cause(surface.delayed) };
        review.message = null;
        renderTasks();
      }
    });
    if (!current()) return;
    const window = await surface.readView(task, review, summary, anchorNodeId);
    if (!current()) return;
    surface.adoptView(task, review, summary, window, begun);
  } catch (_error) {
    // U8: the view is unconfirmed until the review is read again; the search
    // typed meanwhile stays queued until then (U5). A delayed notice is over.
    if (current()) {
      review.message = null;
      review.reload = null;
      surface.unconfirm(task);
      recover = true;
    }
  } finally {
    if (surface.retired !== undefined && tasks.get(task.id) === task && task.snapshot.sessionId === sessionId
        && (!lease() || surface.review(task) !== review)) surface.retired(task);
    if (tasks.get(task.id) === task && surface.review(task) === review && review.action.token === action) {
      if (review.pending === "view") review.pending = null;
      renderTasks();
      flushReviewSearch(surface, task);
    }
    // Started while the change still holds the table, so a Plan read merges
    // into the review shown and keeps its viewport.
    if (recover) void requestReviewRead(surface, task, "recovery");
    releaseForeground();
  }
}

// The review read owner: every review load on either surface is asked for here
// with a reason, weakest first: refresh (a task update), return (the user comes
// back to the review), recovery (a failed view change, U8: read once, while
// shown), invalidated (the review changed underneath) and user (Reload). It
// starts, defers or refuses the read, runs the surface's body synchronously and
// settles its one outcome. It resolves to adopted, stale (adopted, but the view
// changed meanwhile), changed, failed, retired, refused or deferred. Only this
// owner and cancelReviewRead write the loading flags.
function requestReviewRead(surface, task, reason) {
  if (task == null || tasks.get(task.id) !== task) return Promise.resolve("refused");
  const review = surface.review(task);
  // Inventory's invalidation slot remembers a stronger request until it is read.
  if (surface.inventory && reason !== "refresh" && reason !== "return") invalidateInventoryReview(task);
  const gate = surface.gate(task);
  // U6: a stronger request made during a load is remembered and served once
  // when that load settles; the running load serves a refresh or return.
  if (gate !== "refuse" && surface.loading(task)) {
    if (!["refresh", "return"].includes(reason)) wantReviewRead(surface, task, strongestReason(wantedReviewRead(surface, task), reason));
    return Promise.resolve("deferred");
  }
  // A request a pending Close defers is remembered and served when the Close
  // ends (resumeReviewReads), one a pending Plan selection defers when it
  // settles (changePlanSelection); a read that may start serves what was remembered.
  const wanted = strongestReason(wantedReviewRead(surface, task), reason);
  const remembered = gate === "defer"
    && (task.attempts.close.closePending || (!surface.inventory && review?.pending === "selection"));
  if (remembered) wantReviewRead(surface, task, wanted);
  else if (gate !== "defer") {
    reason = wanted;
    wantReviewRead(surface, task, null);
  }
  // U10: a refresh reads only a review not yet held and no stored failure; a
  // return also reads an unconfirmed view or a stored failure.
  const failed = reviewReadFailed(surface, task);
  let start = gate === "start" && (reason === "refresh" ? !surface.held(task) && !failed
    : reason !== "return" || !surface.held(task) || failed || surface.unconfirmed(task));
  // A return to a review that carried on (Plan) with its view unconfirmed
  // recovers it; refreshes do not read it (U3). Inventory's return rereads it.
  if (gate === "start" && reason === "return" && surface.carriesOn && surface.unconfirmed(task)) [start, reason] = [true, "recovery"];
  if (start && reason === "recovery" && !reviewShown(surface, task)) start = false;
  // A search queued on a review that carried on is sent on return; Inventory's return read sends its own.
  if (!start && reason === "return" && surface.carriesOn && reviewShown(surface, task)) flushReviewSearch(surface, task);
  const read = start ? runReviewRead(surface, task, reason) : Promise.resolve(gate === "refuse" ? "refused" : "deferred");
  if (reason !== "user" || remembered) return read;
  // A Reload that leaves the same review unread says so; a remembered one, when served.
  return read.then((result) => {
    if (!["adopted", "stale"].includes(result) && review !== null && surface.review(task) === review) {
      surface.outcome(task, "unread");
      renderTasks();
    }
    return result;
  });
}

async function runReviewRead(surface, task, reason) {
  // Owned until the body renews its slot, so a body that throws first still settles.
  const run = { owns: () => true, again: () => null, current: () => false, previous: undefined, error: null };
  if (surface.inventory) task.review.inventoryLoading = true;
  else task.review.reviewLoading = true;
  let result;
  try {
    result = await surface.read(task, run);
    if (result === "adopted" && surface.unconfirmed(task)) result = "stale";
    // U9: a read that settles with its own outcome retires a stored Reload view.
    if (["adopted", "stale", "changed"].includes(result)
        && surface.review(task)?.reload?.message?.code === "view_unavailable") surface.review(task).reload = null;
  } finally {
    // A load that a newer one replaced leaves the newer load's flag alone.
    if (tasks.get(task.id) === task && run.owns()) {
      if (surface.inventory) task.review.inventoryLoading = false;
      else task.review.reviewLoading = false;
      // A load a pending Close retired asks again for its own reason (U3). Safe
      // only while the gate defers on every landing condition re-asked for here
      // (today only closePending), or the request would start at once.
      const again = strongestReason(strongestReason(wantedReviewRead(surface, task), run.again()),
        result === "retired" && task.attempts.close.closePending ? reason : null);
      wantReviewRead(surface, task, null);
      if (again !== null) void requestReviewRead(surface, task, again);
      // A rerun that started owns the outcome and the epilogue.
      if (!surface.loading(task)) {
        if (result === "failed") surface.outcome(task, result, run.error);
        renderTasks();
        surface.after(task, run);
        // A search typed during the load is sent once the review it read is shown.
        if (result === "adopted" && reviewShown(surface, task)) flushReviewSearch(surface, task);
      }
    }
  }
  // U8: a recovery that leaves the view unconfirmed offers Reload view, unless a newer load owns it.
  if (reason === "recovery" && tasks.get(task.id) === task && !surface.loading(task) && surface.unconfirmed(task)
      && reviewShown(surface, task)) {
    surface.outcome(task, "unconfirmed");
    renderTasks();
  }
  return result;
}

// The strongest request remembered during a load (U6), per task and surface.
const REVIEW_REASONS = [null, "refresh", "return", "recovery", "invalidated", "user"];
const reviewReadsWanted = new WeakMap();
const strongestReason = (a, b) => REVIEW_REASONS.indexOf(b) > REVIEW_REASONS.indexOf(a) ? b : a;
const wantedReviewRead = (surface, task) => reviewReadsWanted.get(task)?.[surface.subject] ?? null;
function wantReviewRead(surface, task, reason) {
  reviewReadsWanted.set(task, { ...reviewReadsWanted.get(task), [surface.subject]: reason });
}

function cancelReviewRead(surface, task) {
  wantReviewRead(surface, task, null);
  if (surface.inventory) {
    task.review.inventoryLoad.renew();
    task.review.inventoryLoading = false;
  } else {
    task.review.reviewLoad.renew();
    task.review.reviewLoading = false;
  }
}

// Every return to a task asks both of its reviews.
function resumeReviewReads(task) {
  void requestReviewRead(PLAN_SURFACE, task, "return");
  void requestReviewRead(INVENTORY_SURFACE, task, "return");
}

function reviewShown(surface, task) {
  const review = surface.review(task);
  return review !== null && surface.owner(review) === task && taskPageShown() && !task.attempts.close.closePending;
}

// A load failure stored for the surface in the current session: its own load
// cause, or Reload view (U9). An older session's does not hold back a refresh.
// Plan's changed outcome directs the user to select the task, so it counts too.
function reviewReadFailed(surface, task) {
  const loadError = surface.inventory ? task.causes.inventoryError : task.causes.error;
  const reload = surface.review(task)?.reload;
  return (loadError?.code === (surface.inventory ? "inventory_unavailable" : "plan_unavailable")
      && loadError.params.sessionId === surface.session(task))
    || (reload?.message?.code === "view_unavailable" && reload.sessionId === surface.session(task))
    || (!surface.inventory && surface.review(task)?.message?.code === "execution_refresh_retry"
      && task.review.reviewSessionId === surface.session(task));
}

// Reload view after a failed load, for the session it failed in. It replaces an older
// Reload view, never another message the review holds.
function viewUnavailable(sessionId, current = null) {
  return current != null && current.message?.code !== "view_unavailable" ? current
    : { source: "view", sessionId, message: cause("view_unavailable", { reload: "Reload view" }) };
}

function flushReviewSearch(surface, task) {
  const review = surface.review(task);
  if (review?.queuedSearchQuery == null || viewOwner(surface, review) !== task || surface.loading(task)
      || surface.blocks?.(task) || surface.unconfirmed?.(task) || review.pending !== null) return;
  const query = review.queuedSearchQuery;
  review.queuedSearchQuery = null;
  if (query !== review.summary.search_query) void changeReviewView(surface, review, {searchQuery: query}, true);
}

function cancelReviewWindow(review) {
  review.windowRequest.renew();
  review.viewportRead?.cancel();
  review.viewportRead = null;
}

function inventoryWindowReady(task, review) {
  return task !== null && currentInventoryTask(review) === task
    && !task.review.inventoryLoading && !task.attempts.inventoryAction?.pending && !task.attempts.inventoryAction?.accepted
    && review.pending === null
    && !checkableOutcome(task.attempts.close.closeRecovery) && !fixedOutcome(task.attempts.close.closeRecovery);
}

function inventoryWindowSummary(review, window, revision) {
  const receipt = review.highlightReceipt;
  return window.highlight_revision === review.summary.highlight_revision ? review.summary
    : receipt?.request_id === review.summary.request_id && receipt.view_revision === revision
      && receipt.highlight_revision === window.highlight_revision ? receipt : null;
}

function readInventoryWindow(taskId, revision, offset, limit) {
  return getInventoryWindow(taskId, revision, offset, limit,
    tasks.get(taskId)?.review.inventoryReview?.activeNodeId ?? null);
}

// Plan's one window read, as readInventoryWindow is Inventory's: a read of a
// view revision the installed review's window does not have anchors that
// review's active node (anchorPlanActive). A review being built passes the
// node it carries (carriedPresentation), anchored in any view: its new table
// has no place for the node yet.
function readPlanWindow(taskId, revision, offset, limit, carriedNodeId = undefined) {
  const review = tasks.get(taskId)?.review.review ?? null;
  const nodeId = carriedNodeId !== undefined ? carriedNodeId
    : review?.window?.view_revision === revision ? null : review?.activeNodeId ?? null;
  return anchorPlanActive(taskId, revision, nodeId, getPlanWindow(taskId, revision, offset, limit));
}

// One window read for every review table. A kind names what differs between
// surfaces; the frame owns the guards, the lease, the foreground hold and the
// highlight receipt, so a read starts, adopts and fails under one set. Only
// Plan's table passes its viewport: a moving viewport may still use a read in
// flight, so only its latest overlap matters.
const PLAN_WINDOW = Object.freeze({
  owner: (review) => taskPageShown() ? currentReviewTask(review) : null,
  fetch: (task, revision, offset) => readPlanWindow(task.id, revision, offset, 256),
  adopt(review, window) {
    adoptExecutionWindow(review, window);
    review.message = null;
    renderTasks();
  },
  // A reply for a view that moved on is dropped silently.
  fail(review, changed) {
    if (changed) return;
    review.message = cause("more_rows_unavailable");
    renderTasks();
  },
});
const INVENTORY_WINDOW = Object.freeze({
  inventory: true,
  owner(review) {
    const task = currentInventoryTask(review);
    return inventoryWindowReady(task, review) ? task : null;
  },
  capture: (task) => task.review.inventoryInvalidation.token,
  fetch: (task, revision, offset) => readInventoryWindow(task.id, revision, offset, 256),
  adopt(review, window, task, sessionId, invalidation) {
    if (!review.highlightPending && task.review.inventoryInvalidation.token === invalidation) {
      task.review.inventoryReviewSessionId = sessionId;
    }
    if (review.reload?.source === "window") {
      review.reload = null;
      renderTasks();
    }
    return window;
  },
  fail(review, changed) {
    if (review.reload == null || review.reload.source === "window") {
      review.reload = { source: "window", message: cause(changed ? "inventory_changed" : "inventory_rows_unavailable") };
    }
    renderTasks();
  },
});

function loadPlanWindow(review, offset, overlapsViewport, settled) {
  return readReviewWindow(PLAN_WINDOW, review, offset, overlapsViewport, settled);
}

async function loadInventoryWindow(review, offset) {
  return readReviewWindow(INVENTORY_WINDOW, review, offset);
}

async function readReviewWindow(kind, review, offset, overlapsViewport, settled) {
  const task = kind.owner(review);
  if (task === null) { settled?.("retired"); return null; }
  if (offset !== null && review.pending !== null) { settled?.(); return null; }
  if (offset !== null && overlapsViewport !== undefined
      && review.viewportRead?.update?.(offset, overlapsViewport, settled)) return null;
  cancelReviewWindow(review);
  const reads = tableReadOwner(task, kind.inventory);
  if (offset === null) {
    reads.beginForeground()();
    return null;
  }
  const lease = leaseOf(review.action, review.windowRequest, nav.view);
  const sessionId = task.snapshot.sessionId;
  const publication = review.summary.request_id;
  const revision = review.summary.view_revision;
  const captured = kind.capture?.(task);
  const current = () => kind.owner(review) === task && lease()
    && task.snapshot.sessionId === sessionId && review.summary.request_id === publication
    && review.summary.view_revision === revision;
  const releaseForeground = reads.beginForeground();
  const job = reads.request(current, () => kind.fetch(task, revision, offset));
  const intent = {offset, overlapsViewport, settled, cancel() {
    job.cancel();
    intent.settled?.("retired");
    intent.settled = null;
  }, update(nextOffset, overlaps, complete) {
    if (!current() || !job.latest) return false;
    intent.settled?.("retired");
    intent.offset = nextOffset;
    intent.overlapsViewport = overlaps;
    intent.settled = complete;
    return true;
  }};
  review.viewportRead = intent;
  let settlement;
  let retry = false;
  try {
    const window = await job.promise;
    if (window === null || !current()) { settlement = "retired"; return null; }
    const summary = inventoryWindowSummary(review, window, revision);
    if (window.disposition !== "current" || window.view_revision !== revision || summary === null) {
      kind.fail(review, true);
      return null;
    }
    if (intent.overlapsViewport !== undefined && !intent.overlapsViewport(window)) {
      retry = intent.offset !== offset;
      return null;
    }
    review.summary = summary;
    return kind.adopt(review, window, task, sessionId, captured) ?? null;
  } catch (_error) {
    if (!current()) settlement = "retired";
    else if (intent.offset !== offset) retry = true;
    else kind.fail(review, false);
  } finally {
    if (review.viewportRead === intent) review.viewportRead = null;
    if (retry && current() && job.latest) void readReviewWindow(kind, review, intent.offset, intent.overlapsViewport, intent.settled);
    else intent.settled?.(settlement === "retired" && kind.owner(review) === task ? "changed" : settlement);
    releaseForeground();
  }
  return null;
}

function syncInventoryDetail(review) {
  const nodeId = review?.summary.highlight_focus_node_id;
  if (nodeId == null || review.summary.highlight_focus_visible_index === null) {
    if (review?.detail != null) retireInventoryDetail(review);
  } else if (review.detail?.row.node_id !== nodeId) {
    retireInventoryDetail(review);
    void readInventoryDetail(review, nodeId);
  }
}

// One detail read for every review. A kind names the holder and what differs
// between surfaces; the frame owns the guards, so a read starts, adopts, fails
// and renders under one set. The holder is never leased: a read replaces it, so
// its identity is checked instead.
const PLAN_DETAIL = Object.freeze({
  key: "planDetail", owner: currentReviewTask, retry: "plan_detail_retry",
  blocks: (pending) => pending === "view",
  facts: (review) => [review.summary.request_id, review.summary.view_revision,
    review.summary.highlight_focus_node_id],
  open: (review, _task, row) => ({ detail: { nodeId: row.node_id,
    viewRevision: review.summary.view_revision, action: review.action.token,
    state: "loading", response: null, message: null } }),
  async read(task, review, ctx) {
    const { detail } = ctx;
    const response = await getPlanDetail(task.id, detail.viewRevision, detail.nodeId);
    if (!ctx.current()) return;
    if (response.disposition === "current" && response.view_revision === detail.viewRevision) {
      detail.state = "current";
      detail.response = response;
    } else {
      detail.state = "error";
      detail.message = cause("plan_detail_changed");
      review.reload = { source: "detail", message: cause("plan_detail_changed") };
    }
  },
});
const EXECUTION_DETAIL = Object.freeze({
  key: "executionDetail", owner: currentReviewTask, retry: "operation_detail_retry",
  blocks: (pending) => pending === "view",
  facts: (review) => [review.summary.request_id, review.window.execution.execution_revision],
  open: (review, _task, row) => ({ detail: { operationId: row.operation_id,
    executionRevision: review.window.execution.execution_revision, focusNodeId: row.node_id ?? null,
    state: "loading", response: null, message: null } }),
  async read(task, review, ctx) {
    const { detail } = ctx;
    const response = await getExecutionDetail(task.id, detail.operationId, detail.executionRevision);
    if (!ctx.current()) return;
    if (response.disposition === "current") {
      detail.state = "current";
      detail.response = response;
    } else if (response.disposition === "not-retained") {
      detail.state = "not-retained";
    } else {
      retireExecutionDetail(review);
      markExecutionWindowDirty(task);
    }
  },
});
const INVENTORY_DETAIL = Object.freeze({
  key: "detail", owner: currentInventoryTask, slot: "detailRead",
  blocks: (pending) => pending !== null,
  facts: (review) => [review.summary.request_id, review.summary.view_revision],
  open(review, task, nodeId) {
    if (task.review.inventoryLoading) return null;
    const row = review.window.rows.find((value) => value.node_id === nodeId);
    const focusIndex = review.summary.highlight_focus_node_id === nodeId
      ? review.summary.highlight_focus_visible_index : null;
    if (row === undefined && !Number.isSafeInteger(focusIndex)) return null;
    return { detail: row === undefined ? null : { row, state: "loading", response: null }, focusIndex };
  },
  async read(task, review, ctx, nodeId) {
    const revision = review.summary.view_revision;
    if (ctx.detail === null) {
      const window = await getInventoryWindow(task.id, revision, ctx.focusIndex, 1);
      if (!ctx.current()) return;
      const row = window.rows.find((value) => value.node_id === nodeId);
      if (window.disposition !== "current" || window.view_revision !== revision || row === undefined) {
        throw new Error("Focused inventory row is unavailable");
      }
      ctx.detail = { row, state: "loading", response: null };
      review.detail = ctx.detail;
      renderTasks();
    }
    const response = await getInventoryDetail(task.id, revision, nodeId);
    if (!ctx.current()) return;
    if (response.disposition === "conflict") {
      retireInventoryDetail(review);
      review.reload = { source: "detail", message: cause("inventory_detail_changed") };
    } else {
      ctx.detail.state = response.disposition;
      ctx.detail.response = response;
    }
  },
});

function readPlanDetail(review, row) { return readReviewDetail(PLAN_DETAIL, review, row); }
function readExecutionDetail(review, row) { return readReviewDetail(EXECUTION_DETAIL, review, row); }
function readInventoryDetail(review, nodeId) { return readReviewDetail(INVENTORY_DETAIL, review, nodeId); }

async function readReviewDetail(kind, review, target) {
  const task = kind.owner(review);
  if (task === null || !taskPageShown() || task.attempts.close.closePending) return;
  if (target === null) {
    review[kind.key] = null;
    renderTasks();
    return;
  }
  if (kind.blocks(review.pending)) return;
  const ctx = kind.open(review, task, target);
  if (ctx === null) return;
  const own = kind.slot === undefined ? null : review[kind.slot];
  own?.renew();
  const lease = own === null ? leaseOf(review.action, nav.view) : leaseOf(review.action, nav.view, own);
  const sessionId = task.snapshot.sessionId;
  const facts = kind.facts(review);
  ctx.current = () => kind.owner(review) === task && taskPageShown() && !task.attempts.close.closePending
    && review[kind.key] === ctx.detail && lease() && task.snapshot.sessionId === sessionId
    && kind.facts(review).every((fact, index) => fact === facts[index]);
  review[kind.key] = ctx.detail;
  renderTasks();
  try {
    await kind.read(task, review, ctx, target);
  } catch (_error) {
    if (ctx.current()) {
      if (ctx.detail === null) review.message = cause("details_unavailable");
      else {
        ctx.detail.state = "error";
        if (kind.retry !== undefined) ctx.detail.message = cause(kind.retry);
      }
    }
  } finally {
    if (ctx.current()) renderTasks();
  }
}

function adoptExecutionWindow(review, window) {
  const task = retainedReviewTask(review);
  if (task !== null) observeOriginalExecution(task, review.summary.request_id, window.execution);
  if (review.window?.execution?.execution_revision
      !== window.execution.execution_revision) retireExecutionDetail(review);
  review.window = window;
  const focusNodeId = review.summary.highlight_focus_node_id;
  const focusedRow = window.rows.find((row) => row.node_id === focusNodeId) ?? null;
  if (focusNodeId === null || (review.planDetail != null
      && (review.planDetail.nodeId !== focusNodeId
        || review.planDetail.viewRevision !== window.view_revision))) retirePlanDetail(review);
  if (focusedRow !== null && (review.planDetail?.nodeId !== focusNodeId
      || review.planDetail?.action !== review.action.token)) {
    void readPlanDetail(review, focusedRow);
  }
  if (focusNodeId === null || (review.executionDetail !== null
      && review.executionDetail.focusNodeId !== focusNodeId)) {
    retireExecutionDetail(review);
  }
  if (focusedRow?.operation_id != null && window.execution.session_id !== null
      && (review.executionDetail?.operationId !== focusedRow.operation_id
        || review.executionDetail?.executionRevision !== window.execution.execution_revision)) {
    void readExecutionDetail(review, focusedRow);
  }
}

function retryInventoryOverlay(task) {
  if (tasks.get(task.id) === task && task.review.inventoryOverlayDirty && !task.review.inventoryOverlayRunning
      && !tableReadOwner(task, true).busy && task.review.inventoryReview !== null
      && currentInventoryTask(task.review.inventoryReview) === task) void refreshInventoryOverlay(task, task.snapshot.sessionId, false);
}

function markExecutionWindowDirty(task) {
  task.review.executionWindowDirty = true;
  task.review.executionWindowDemand.renew();
  if (nav.location.taskId === task.id && taskPageShown() && task.review.review !== null
      && !task.review.reviewLoading) {
    void refreshExecutionWindow(task);
  }
}

async function refreshExecutionWindow(task) {
  if (
    tasks.get(task.id) !== task || nav.location.taskId !== task.id || !taskPageShown()
    || !executionPaneVisible(task)
    || task.review.review === null || task.review.reviewLoading || task.review.executionWindowRefreshRunning
    || tableReadOwner(task).busy
  ) return;
  if (task.snapshot.sessionKind === "sync-execution" && taskSessionState(task) === "active" && !task.review.cadence.automaticReviewRunning) {
    scheduleAutomaticReview(task);
    return;
  }
  task.review.executionWindowRefreshRunning = true;
  try {
    while (task.review.executionWindowDirty) {
      if (task.snapshot.sessionKind === "sync-execution" && taskSessionState(task) === "active" && !task.review.cadence.automaticReviewRunning) return;
      task.review.executionWindowDirty = false;
      const review = task.review.review;
      const reads = tableReadOwner(task);
      const ticket = reads.captureRefresh(task.review.executionWindowDemand.token);
      const reviewLoad = task.review.reviewLoad.token;
      const paneToken = task.review.pane.token;
      const sessionId = task.snapshot.executionSessionId;
      const requestId = review.summary.request_id;
      const planRequestId = task.snapshot.planRequestId;
      const action = review.action.token;
      const viewRevision = review.summary.view_revision;
      const offset = review.window.offset;
      const refreshDisposition = () => reads.refreshDisposition(ticket,
        tasks.get(task.id) === task && task.review.review === review
        && task.snapshot.executionSessionId === sessionId && task.snapshot.planRequestId === planRequestId,
        nav.location.taskId === task.id && taskPageShown()
        && executionPaneVisible(task) && task.review.pane.token === paneToken
        && !task.review.reviewLoading && task.review.reviewLoad.token === reviewLoad
        && review.summary.request_id === requestId && review.action.token === action
        && review.summary.view_revision === viewRevision && review.window.offset === offset,
        task.review.executionWindowDemand.token);
      try {
        task.review.cadence.automaticReadAt = performance.now();
        const window = await readPlanWindow(task.id, viewRevision, offset, 256);
        if (tasks.get(task.id) === task && task.review.review === review
            && task.snapshot.executionSessionId === sessionId && task.snapshot.planRequestId === requestId
            && window.disposition === "current") {
          observeOriginalExecution(task, requestId, window.execution);
        }
        const disposition = refreshDisposition();
        if (disposition !== "current") {
          if (disposition === "reread") task.review.executionWindowDirty = true;
          return;
        }
        if (
          window.disposition !== "current" || window.view_revision !== viewRevision
          || window.highlight_revision !== review.summary.highlight_revision
        ) {
          task.review.executionWindowDirty = false;
          void requestReviewRead(PLAN_SURFACE, task, "invalidated");
          return;
        }
        adoptExecutionWindow(review, window);
        renderTasks();
      } catch (_error) {
        const disposition = refreshDisposition();
        if (disposition !== "current") {
          if (disposition === "reread") task.review.executionWindowDirty = true;
          return;
        }
        if (
          tasks.get(task.id) === task && nav.location.taskId === task.id
          && task.review.review === review && task.snapshot.executionSessionId === sessionId
        ) {
          review.message ||= cause("execution_refresh_delayed");
          renderTasks();
        }
        return;
      }
    }
  } finally {
    task.review.executionWindowRefreshRunning = false;
    if (task.review.executionWindowDirty && nav.location.taskId === task.id && taskPageShown()) {
      void refreshExecutionWindow(task);
    }
  }
}

function currentReviewTask(review) {
  const task = currentTask();
  return task !== null && executionPaneVisible(task) && task.review.review === review ? task : null;
}

function retainedReviewTask(review) {
  const taskId = review?.summary?.task_id;
  const task = typeof taskId === "string" ? tasks.get(taskId) ?? null : null;
  return task !== null && task.review.review === review ? task : null;
}

// Plan's review load body (requestReviewRead starts it): it reads the review
// and reports its result; the owner settles the load.
async function readPlanReview(task, run) {
  if (task.causes.error?.code === "plan_unavailable") task.causes.error = null;
  const request = task.review.reviewLoad.renew();
  const unconfirmed = task.review.planViewUnconfirmed;
  const dirtyDemand = task.review.executionWindowDemand.token;
  let sessionId = task.snapshot.executionSessionId;
  const planRequestId = task.snapshot.planRequestId;
  const paneToken = task.review.pane.token;
  const reviewOwner = task.review.review;
  const reads = tableReadOwner(task);
  const ticket = reads.captureRefresh(dirtyDemand);
  run.owns = () => task.review.reviewLoad.token === request;
  // A pane bounce during the load reads again on return; a view change that
  // failed during it is recovered after it.
  run.again = () => task.review.pane.token !== paneToken && executionPaneVisible(task) ? "return"
    : task.review.planViewUnconfirmed !== null && task.review.planViewUnconfirmed !== unconfirmed
      && task.review.review !== null ? "recovery" : null;
  renderTasks();
  try {
    const summary = await openPlanView(task.id);
    if (tasks.get(task.id) !== task || task.review.reviewLoad.token !== request || task.attempts.close.closePending
        || task.snapshot.executionSessionId !== sessionId || task.snapshot.planRequestId !== planRequestId) return "retired";
    observeOriginalExecution(task, summary.request_id, summary.execution);
    sessionId = task.snapshot.executionSessionId;
    const carried = carriedPresentation(PLAN_SURFACE, reviewOwner, summary);
    const window = await readPlanWindow(task.id, summary.view_revision, 0, 256, carried?.activeNodeId ?? null);
    if (tasks.get(task.id) === task && task.review.reviewLoad.token === request
        && task.snapshot.executionSessionId === sessionId && task.snapshot.planRequestId === summary.request_id
        && window.disposition === "current") {
      observeOriginalExecution(task, planRequestId, window.execution);
    }
    if (
      tasks.get(task.id) !== task || task.review.reviewLoad.token !== request || task.attempts.close.closePending
      || task.snapshot.executionSessionId !== sessionId || task.snapshot.planRequestId !== planRequestId
      || (nav.location.taskId === task.id && (!executionPaneVisible(task) || task.review.pane.token !== paneToken))
    ) return "retired";
    const foregroundInvalidated = reviewOwner !== null && reads.refreshDisposition(
      ticket, true, task.review.review === reviewOwner, task.review.executionWindowDemand.token) === "reread";
    if (
      window.disposition !== "current" || window.view_revision !== summary.view_revision
      || window.highlight_revision !== summary.highlight_revision
    ) {
      if (foregroundInvalidated) {
        task.review.executionWindowDirty = true;
        return "retired";
      }
      task.review.executionWindowDirty = task.review.executionWindowDemand.token !== dirtyDemand;
      if (task.review.review === null) return "failed";
      task.review.review.message = cause("execution_refresh_retry");
      return "changed";
    }
    if (foregroundInvalidated) {
      task.review.executionWindowDirty = true;
      if (task.review.review !== reviewOwner || reviewOwner.summary.request_id !== summary.request_id) return "retired";
      const current = reviewOwner.summary;
      reviewOwner.summary = summary.view_revision > current.view_revision
        || (summary.view_revision === current.view_revision
          && summary.selection_revision >= current.selection_revision
          && summary.highlight_revision >= current.highlight_revision)
        ? summary
        : {
          ...current,
          selection_state: summary.selection_state === "committed"
            ? "committed" : current.selection_state,
          execution: summary.execution,
        };
      // A message written during the load stays unless the summary states one.
      reviewOwner.message = planReviewMessage(task, reviewOwner.summary) ?? reviewOwner.message;
      task.review.reviewSessionId = task.snapshot.executionSessionId;
      if (task.review.planViewUnconfirmed === unconfirmed) task.review.planViewUnconfirmed = null;
      return "adopted";
    }
    // The summary read here commits the selection before the review holds it.
    const started = taskExecutionExists(task) || summary.selection_state === "committed";
    const message = planReviewMessage(task, summary);
    const controlAttempt = task.attempts.executionControlAttempt?.sessionId === sessionId
      ? task.attempts.executionControlAttempt : null;
    const retainedRecovery = task.review.reviewSessionId === sessionId
      ? task.review.review?.recovery ?? null : null;
    const retainedOutcomeAction = task.review.reviewSessionId === sessionId
      ? task.review.review?.outcomeAction ?? null : null;
    const retainedFollow = task.review.reviewSessionId === sessionId ? task.review.review?.follow ?? null : null;
    const eligibleFollow = summary.search_query === "" && summary.filters.length === 0
      && summary.sort_column === "path" && summary.sort_direction === "ascending";
    task.review.review = {
      summary,
      window,
      pending: closeHoldsReview(task) ? "close"
        : checkableOutcome(retainedRecovery) || fixedOutcome(retainedRecovery) ? "outcome"
        : controlAttempt?.pending ? controlAttempt.actionName : null,
      recovery: retainedRecovery,
      outcomeAction: retainedOutcomeAction,
      reload: null,
      queuedSearchQuery: reviewOwner?.queuedSearchQuery ?? null,
      highlightQueue: Promise.resolve(),
      message,
      action: slot("review-action"),
      windowRequest: slot("window-request"),
      highlightRun: slot("highlight-run"),
      executionDetail: null,
      planDetail: null,
      // A reread of the same plan reopens where the user was (plan_review.js
      // initialActive, restoreViewport); a new plan's scrollTop is unset, so it opens fresh.
      activeNodeId: carried?.activeNodeId ?? null,
      scrollTop: carried?.scrollTop,
      follow: {
        enabled: retainedFollow === null ? started && eligibleFollow : retainedFollow.enabled,
        eligible: eligibleFollow,
        hasTarget: planFollowTarget(task) !== null,
        message: null,
        anchorKey: retainedFollow?.anchorKey ?? null,
        anchorIndex: retainedFollow?.anchorIndex ?? null,
        scrollOffset: null,
        reads: slot("follow"),
      },
    };
    task.review.reviewSessionId = task.snapshot.executionSessionId;
    if (task.review.planViewUnconfirmed === unconfirmed) task.review.planViewUnconfirmed = null;
    adoptExecutionWindow(task.review.review, window);
    task.review.executionWindowDirty = task.review.executionWindowDemand.token !== dirtyDemand;
    if (["sync-plan", "sync-execution"].includes(task.snapshot.sessionKind)) {
      task.causes.error = task.attempts.drain.drainUnavailable
        ? task.snapshot.sessionKind === "sync-execution" && taskSessionState(task) === "active"
          ? cause("task_updates_stopped") : cause("task_updates_stopped_close")
        : null;
    }
    return "adopted";
  } catch (_error) {
    // A failed first read has no review to reread: it reports while its task
    // stays selected and Settings closed, and a return reads it anew.
    // A read that threw reports once; it marks no window for a reread.
    const disposition = reviewOwner === null
      ? nav.location.taskId === task.id && taskPageShown() && !task.attempts.close.closePending ? "current" : "retired"
      : reads.refreshDisposition(ticket, tasks.get(task.id) === task
        && task.review.reviewLoad.token === request && task.snapshot.executionSessionId === sessionId
        && task.snapshot.planRequestId === planRequestId && !task.attempts.close.closePending
        && nav.location.taskId === task.id && taskPageShown() && executionPaneVisible(task)
        && task.review.pane.token === paneToken, task.review.review === reviewOwner,
        task.review.executionWindowDemand.token);
    if (disposition === "retired") return "retired";
    const owned = tasks.get(task.id) === task && task.review.reviewLoad.token === request
      && task.snapshot.executionSessionId === sessionId && task.snapshot.planRequestId === planRequestId;
    return owned ? "failed" : "retired";
  }
}

async function readPlanWindowAtAnchor(task, review, summary, anchorNodeId, fallbackOffset) {
  let offset = fallbackOffset;
  if (anchorNodeId !== null) {
    try {
      const anchor = await getPlanAnchor(
        task.id,
        summary.view_revision,
        anchorNodeId,
      );
      if (anchor.disposition === "current" && anchor.index !== null) {
        offset = anchor.index;
      }
    } catch (_error) {
      offset = 0;
    }
  }
  return readPlanWindow(task.id, summary.view_revision, offset, 256);
}

// A Plan window read of a view revision the review's window does not have
// (a view change, a selection, a move reveal, or a page or refresh read after
// one), or a reread's window (readPlanReview), tells the table where the
// active node is in that view, as Inventory's anchored window reads do: the
// table follows the node to its index, or forgets it when the view no longer
// shows it (data_table.js anchorMatches). The anchor read runs beside the
// window read; without its answer the window goes on unanchored. The viewport
// stays where the read placed it. With no node to anchor it returns the window
// read itself.
function anchorPlanActive(taskId, revision, nodeId, windowRead) {
  if (nodeId === null) return windowRead;
  const anchorRead = getPlanAnchor(taskId, revision, nodeId).catch(() => null);
  return windowRead.then(async (window) => {
    const anchor = await anchorRead;
    if (anchor?.disposition !== "current" || window.disposition !== "current"
        || window.view_revision !== revision) return window;
    // An anchor on another node is a visible ancestor: the node itself is hidden.
    return {...window, anchor_node_id: nodeId, anchor_visible_index: anchor.node_id === nodeId ? anchor.index : null};
  });
}

async function revealPlanMoveDestination(review, nodeId) {
  const task = currentReviewTask(review);
  if (task === null || !taskPageShown() || task.attempts.close.closePending || review.pending !== null) return;
  const action = renewReviewAction(review);
  const sessionId = task.snapshot.sessionId;
  const requestId = review.summary.request_id;
  const navigation = nav.view.token;
  review.follow.enabled = false;
  review.follow.reads.renew();
  review.pending = "view";
  review.message = cause("opening_move");
  const releaseForeground = tableReadOwner(task).beginForeground();
  renderTasks();
  const stillCurrent = () => currentReviewTask(review) === task && taskPageShown()
    && !task.attempts.close.closePending && task.snapshot.sessionId === sessionId
    && review.summary.request_id === requestId && review.action.token === action
    && nav.view.token === navigation;
  try {
    const result = await revealPlanMove(task.id, review.summary.view_revision, nodeId, () => {
      if (stillCurrent()) {
        review.reload = { source: "view", message: cause("destination_delayed") };
        review.message = null;
        renderTasks();
      }
    });
    if (!stillCurrent()) return;
    const window = await readPlanWindow(task.id, result.summary.view_revision,
      navigationWindowOffset(result.index ?? 0), 256);
    if (!stillCurrent()) return;
    if (window.disposition !== "current"
        || window.view_revision !== result.summary.view_revision
        || window.highlight_revision !== result.summary.highlight_revision) {
      review.reload = { source: "view", message: cause("destination_review_changed") };
      review.message = null;
      return;
    }
    review.summary = result.summary;
    adoptExecutionWindow(review, window);
    review.reload = null;
    review.follow.eligible = followEligible(review);
    review.moveScrollOffset = result.index === null ? window.offset : navigationWindowOffset(result.index);
    review.message = result.summary.disposition === "conflict"
      ? cause("destination_view_changed") : null;
  } catch (_error) {
    if (stillCurrent()) {
      review.reload = { source: "view", message: cause("destination_unavailable") };
      review.message = null;
    }
  } finally {
    if (retainedReviewTask(review) === task && review.action.token === action) {
      if (review.pending === "view") review.pending = null;
      renderTasks();
      const queued = review.queuedSearchQuery;
      review.queuedSearchQuery = null;
      if (stillCurrent() && queued !== null && queued !== review.summary.search_query) {
        void changePlanView(review, { searchQuery: queued });
      }
    }
    releaseForeground();
  }
}

// The one writer of a review's action, Plan's and Inventory's (static checks
// hold it and these tables). A renew retires the flow holding the action, whose
// finally clears its pending marker only under its own token, so the marker and
// the notices only that flow ends are settled here. A view change or move
// reveal is retired, and its view is unconfirmed until read again (U8; an
// Inventory change marked it when it began). Any other unheld value (a
// selection, Plan again, or one not listed) is retired only when the caller
// ends the review's work (retire: Close, an Inventory load); else the action
// stays with its flow and null is returned. Held states end with their own
// attempt, not the action, so a renew leaves them.
const RETIRED_NOTICES = {
  view: ["view_pending", "opening_move", "view_update_pending", "view_delayed", "destination_delayed"],
  selection: ["updating_selection", "updating_selected_files"], "plan-again": ["creating_plan"],
};
const HELD_PENDING = ["close", "outcome", "execute", "confirmation", "pause", "resume", "cancel"];
function renewReviewAction(review, retire = false) {
  if (review.pending !== null && !HELD_PENDING.includes(review.pending)) {
    const notices = RETIRED_NOTICES[review.pending] ?? [];
    if (review.pending !== "view" && !retire) return null;
    if (review.pending === "view" && retainedReviewTask(review) !== null) {
      retainedReviewTask(review).review.planViewUnconfirmed = {};
    }
    review.pending = null;
    if (notices.includes(review.message?.code)) review.message = null;
    if (notices.includes(review.reload?.message?.code)) review.reload = null;
  }
  return review.action.renew();
}

function retainReviewOutcome(review, error, actionName = review.outcomeAction ?? null) {
  if (!(error instanceof OutcomeUnavailableError)) return false;
  review.outcomeAction = actionName;
  review.pending = "outcome";
  renderTasks();
  return true;
}

async function retryReviewOutcome(review) {
  const task = retainedReviewTask(review);
  const cancelAttempt = task?.attempts.executionControlAttempt;
  if (task !== null && fixedOutcome(review.recovery)
      && cancelAttempt?.independent && checkableOutcome(cancelAttempt.recovery)) {
    await retryIndependentCancelOutcome(task, cancelAttempt);
    return;
  }
  if (task !== null && cancelAttempt !== null && !cancelAttempt.independent
      && cancelAttempt.sessionId === task.snapshot.sessionId
      && checkableOutcome(cancelAttempt.recovery)) {
    await cancelAttempt.recovery.check();
    return;
  }
  if (task === null || review.recovery?.checking) return;
  if (review.reload != null) {
    review.reload = null;
    // A pending view change is retired; a pending selection or Plan again
    // settles under its own action (a selection's owner reads after it).
    renewReviewAction(review);
    await requestReviewRead(PLAN_SURFACE, task, "user");
    return;
  }
  if (checkableOutcome(review.recovery)) {
    await review.recovery.check();
    return;
  }
  // With no review outcome to check, Plan's Check is an independent Cancel's.
  if (cancelAttempt?.independent && checkableOutcome(cancelAttempt.recovery)) {
    await retryIndependentCancelOutcome(task, cancelAttempt);
  }
}

async function readPlanNavigationWindow(review, current, ...args) {
  const task = retainedReviewTask(review);
  if (task === null || !current()) return null;
  return tableReadOwner(task).request(current, () => readPlanWindow(...args)).promise;
}

async function readInventoryNavigationWindow(review, current, taskId, revision, offset, limit) {
  const task = tasks.get(taskId);
  if (task?.review.inventoryReview !== review || !current()) return null;
  const window = await tableReadOwner(task, true).request(current,
    () => readInventoryWindow(taskId, revision, offset, limit)).promise;
  if (window === null || !current()) return null;
  const summary = inventoryWindowSummary(review, window, revision);
  if (window.disposition !== "current" || summary === null) return null;
  review.summary = summary;
  return window;
}

// The row at a visible index of a review's view, for a highlight run's step
// whose row the review's window does not hold. It reads which item sits at the
// row, through the page's table read owner, and nothing else: the reply's
// highlight is neither compared nor adopted, and the review is not written.
// null when the read was retired or superseded; otherwise {row}, with row
// undefined when the reply is not this view's or does not hold the index.
async function readTravelRow(task, inventory, current, revision, index) {
  const offset = Math.max(0, index - 32);
  const window = await tableReadOwner(task, inventory).request(current, () => inventory
    ? readInventoryWindow(task.id, revision, offset, 256) : getPlanWindow(task.id, revision, offset, 256)).promise;
  if (window === null || !current()) return null;
  return {row: window.disposition === "current" && window.view_revision === revision
    ? window.rows.find((value) => value.visible_index === index) : undefined};
}

function interruptPlanHighlight(review) {
  review.highlightRun.renew();
  review.highlightNavigation = null;
  cancelReviewFollow(review);
  review.keyboardRevealWindow = null;
  if (review.highlightPump != null) review.highlightPump.next = null;
}

function interruptPlanNavigation(review) {
  interruptPlanHighlight(review);
  cancelReviewWindow(review);
}

function queuePlanHighlight(review, gesture, nodeId, keyboard = false, index = undefined, from = undefined) {
  return queueRowHighlight(review, gesture, nodeId, false, keyboard, index, from);
}

// The row a review's pending highlight run is heading for, while that run is
// current; the table's keyboard travel starts there.
function pendingTravelTarget(review) {
  const navigation = review.highlightNavigation;
  return navigation?.current() && Number.isSafeInteger(navigation.target) ? navigation.target : null;
}

// keyboard marks a replacement or extension from keyboard travel: its window
// is a keyboard reveal. The table's travel also names its row's visible index
// and the origin it travelled from: a press of the same kind joins the pending
// run, and Shift travel whose origin is not the highlight's focus first
// replaces the highlight with that origin.
function queueRowHighlight(review, gesture, nodeId, inventory = false, keyboard = false, index = undefined,
    from = undefined) {
  const currentOwner = inventory ? currentInventoryTask : currentReviewTask;
  const retainedOwner = inventory ? (value) => {
    const owner = tasks.get(value.summary.task_id);
    return owner?.review.inventoryReview === value ? owner : null;
  } : retainedReviewTask;
  const readWindow = inventory ? readInventoryNavigationWindow : readPlanNavigationWindow;
  review.highlightQueue ??= Promise.resolve();
  const extending = gesture === "extend";
  const previous = review.highlightNavigation;
  const travel = keyboard && Number.isSafeInteger(index) && ["replace", "extend"].includes(gesture);
  const travelIndex = travel ? Math.max(0, Math.min(review.window.total - 1, index)) : undefined;
  if (travel && previous?.extending === extending && previous.current()) {
    // A held key's step joins the pending run of its kind, a click's included:
    // the run paints each step the server accepts, then continues to this one.
    previous.target = travelIndex;
    previous.version += 1;
    return review.highlightQueue;
  }
  interruptPlanNavigation(review);
  const generation = review.highlightRun.token;
  const task = currentOwner(review);
  const viewRevision = review.summary.view_revision;
  const action = review.action.token;
  const navigation = nav.view.token;
  const publication = review.summary.request_id;
  const session = task?.snapshot.sessionId;
  const owned = () => currentOwner(review) === task && task !== null
    && (!inventory || inventoryWindowReady(task, review))
    && task.snapshot.sessionId === session && taskPageShown() && nav.view.token === navigation
    && review.summary.request_id === publication && review.summary.view_revision === viewRevision
    && review.action.token === action;
  const current = () => owned() && review.highlightRun.token === generation;
  // A replacement or extension to a shown row is an absolute endpoint, as Home
  // and End are: arrows pressed while it is pending continue from it, instead
  // of retiring it and moving from the highlight it is replacing.
  const endpointIndex = travel ? travelIndex : ["replace", "extend"].includes(gesture) && nodeId !== null
    ? review.window.rows.find((row) => row.node_id === nodeId)?.visible_index : undefined;
  const navigating = endpointIndex !== undefined;
  const intent = { current, extending, version: 0,
    target: navigating ? Math.max(0, Math.min(review.window.total - 1, endpointIndex)) : null };
  if (navigating) review.highlightNavigation = intent;
  const run = async () => {
    if (!(travel ? current() : owned()) || review.pending !== null
        || (!inventory && taskExecuteAttemptOpen(task))) {
      // A run that never starts leaves no pending target for later keys.
      if (review.highlightNavigation === intent) review.highlightNavigation = null;
      return;
    }
    // A run starts from the newer of the adopted highlight and a retired
    // receipt for this view when it sends a replacement or clear, which needs
    // no base row, or when that receipt is not a conflict: every gesture the
    // table sends names its row or clears. A conflict's receipt holds a row
    // the table never showed.
    const receipt = review.highlightReceipt;
    const unconditional = ["replace", "clear"].includes(gesture);
    let summary = receipt?.request_id === publication && receipt.view_revision === viewRevision
      && receipt.highlight_revision > review.summary.highlight_revision
      && (unconditional || receipt.disposition !== "conflict") ? receipt : review.summary;
    // Shift travel from an origin the base highlight's focus is not on, such
    // as the active row after a retired run, starts its range there: the run
    // replaces the highlight with that row, then extends.
    let rangeStart = travel && extending && Number.isSafeInteger(from) && from >= 0 && from < review.window.total
      && summary.highlight_focus_visible_index !== from ? from : null;
    const releaseForeground = tableReadOwner(task, inventory).beginForeground();
    let inventoryMutation = false;
    let inventoryAdopted = false;
    const invalidation = task.review.inventoryInvalidation.token;
    // No run that is still current and latest ends without a paint or a
    // message: one it cannot finish offers Reload view with its cause.
    const refuse = (message) => {
      review.reload = { source: "view", message };
      review.message = null;
      renderTasks();
    };
    // Each page's own message for a review that changed under it.
    const viewChanged = () => cause(inventory ? "inventory_changed" : "plan_changed");
    let lookedUp;
    try {
      do {
        const version = intent.version;
        const target = rangeStart ?? intent.target;
        const latest = () => current() && (!navigating || intent.version === version);
        let command = gesture;
        let endpoint = nodeId;
        if (navigating) {
          // The table's named row needs no lookup, though the review's window may not hold it.
          // A resent step reuses its looked-up row: rows are stable within a view.
          let row = review.window.rows.find((value) => value.visible_index === target)
            ?? (travel && nodeId !== null && target === travelIndex ? {node_id: nodeId} : undefined)
            ?? (lookedUp?.visible_index === target ? lookedUp : undefined);
          if (row === undefined) {
            const lookup = await readTravelRow(task, inventory, latest, viewRevision, target);
            if (!current()) return;
            if (!latest()) continue;
            if (lookup === null) {
              refuse(cause("highlight_unavailable"));
              return;
            }
            row = lookedUp = lookup.row;
          }
          // A view that no longer holds the row has moved on from the table's.
          if (row === undefined) {
            refuse(viewChanged());
            return;
          }
          command = extending && rangeStart === null ? "extend" : "replace";
          endpoint = row.node_id;
        }
        const revision = summary.highlight_revision;
        if (inventory) {
          inventoryMutation = true;
          inventoryAdopted = false;
          review.highlightPending = true;
          review.inventoryForeground = {sessionId:session, navigation, invalidation};
        }
        summary = await (inventory ? mutateInventoryHighlight : mutatePlanHighlight)(task.id, viewRevision, revision, command, endpoint, () => {
          if (latest()) {
            review.reload = { source: "view", message: cause("highlight_pending") };
            review.message = null;
            renderTasks();
          }
        });
        // A retired reply retains mutation custody but has no presentation authority.
        if (retainedOwner(review) === task && task.snapshot.sessionId === session
            && review.summary.request_id === publication && review.summary.view_revision === viewRevision) {
          review.highlightReceipt = summary;
        }
        if (!current()) return;
        // An accepted range start is not painted: the extension follows at once.
        if (rangeStart !== null && summary.disposition !== "conflict") {
          rangeStart = null;
          continue;
        }
        const conflict = summary.disposition === "conflict";
        // A conflict for another view or publication is not a highlight to
        // paint or resend: the review changed under the run.
        if (conflict && (summary.request_id !== publication || summary.view_revision !== viewRevision)) {
          refuse(viewChanged());
          return;
        }
        // A conflict paints only when no newer press continues past it.
        if (conflict && !latest()) continue;
        // A plain replacement (an arrow, Home, End, a click) refused only
        // because the server's highlight moved on is safe to repeat: it is
        // sent again from the refusal's newer highlight, as often as the
        // server refuses it so. A modified gesture is refused with a message.
        if (conflict && gesture === "replace" && summary.highlight_revision > revision) continue;
        const focusIndex = summary.highlight_focus_visible_index;
        const outside = navigating && Number.isSafeInteger(focusIndex)
          && (focusIndex < review.window.offset || focusIndex >= review.window.offset + review.window.rows.length);
        // A newer press does not retire an accepted step: its read finishes and
        // paints, then the loop continues to the newer target.
        const window = await readWindow(review, current, task.id, summary.view_revision,
          outside ? Math.max(0, focusIndex - 32) : review.window.offset, 256);
        if (!current()) return;
        if (window === null || window.disposition !== "current" || window.view_revision !== summary.view_revision
            || window.highlight_revision !== summary.highlight_revision
            || (summary.disposition === "conflict" && !latest())) {
          if (!latest()) continue;
          refuse(cause("highlight_unavailable"));
          return;
        }
        review.summary = summary;
        review.keyboardRevealWindow = (keyboard || intent.version > 0) && summary.disposition !== "conflict"
          ? window : null;
        if (inventory) {
          review.window = window;
          inventoryAdopted = true;
          if (task.review.inventoryInvalidation.token === invalidation) task.review.inventoryReviewSessionId = session;
        }
        else adoptExecutionWindow(review, window);
        review.reload = null;
        review.message = summary.disposition === "conflict"
          ? cause("highlight_changed_retry") : null;
        const focusedRow = window.rows.find((row) => row.node_id === summary.highlight_focus_node_id);
        if (inventory) syncInventoryDetail(review);
        if (!inventory && focusedRow !== undefined && review.planDetail?.state === "error") void readPlanDetail(review, focusedRow);
        if (!inventory && focusedRow?.operation_id === review.executionDetail?.operationId
            && review.executionDetail?.state === "error") void readExecutionDetail(review, focusedRow);
        renderTasks();
        if (!latest()) continue;
        return;
      } while (current());
    } catch (_error) {
      if (current()) {
        review.reload = { source: "view", message: cause("highlight_unavailable") };
        review.message = null;
        renderTasks();
      }
    } finally {
      if (inventoryMutation) review.highlightPending = false;
      if (inventoryMutation && !inventoryAdopted && tasks.get(task.id) === task
          && task.snapshot.sessionId === session) {
        task.review.inventoryReviewSessionId = null;
        task.review.inventoryInvalidation.renew();
      }
      if (inventoryMutation && tasks.get(task.id) === task && task.snapshot.sessionId === session
          && (nav.view.token !== navigation || task.review.inventoryReview !== review)) {
        void requestReviewRead(INVENTORY_SURFACE, task, "invalidated");
      }
      if (review.highlightNavigation === intent) review.highlightNavigation = null;
      releaseForeground();
    }
  };
  if (travel || gesture === "replace") {
    if (review.highlightPump != null) review.highlightPump.next = run;
    else {
      const pump = { next: run };
      review.highlightPump = pump;
      review.highlightQueue = review.highlightQueue.catch(() => {}).then(async () => {
        try {
          while (pump.next !== null) {
            const next = pump.next;
            pump.next = null;
            await next();
          }
        } finally { if (review.highlightPump === pump) review.highlightPump = null; }
      });
    }
  } else {
    // A later navigation pump must stay behind this individual gesture.
    review.highlightPump = null;
    review.highlightQueue = review.highlightQueue.catch(() => {}).then(run);
  }
  return review.highlightQueue;
}

async function changePlanSelection(review, row, selected, highlightedScope = false) {
  if (currentReviewTask(review) === null || review.pending !== null) return;
  const clickedViewRevision = review.summary.view_revision;
  const clickedHighlightRevision = review.summary.highlight_revision;
  const clickedSelectionRevision = review.summary.selection_revision;
  interruptPlanNavigation(review);
  await review.highlightQueue.catch(() => {});
  const task = currentReviewTask(review);
  if (
    task === null || review.pending !== null
    || review.summary.view_revision !== clickedViewRevision
    || selectionCommitted(task)
    || taskExecuteAttemptOpen(task)
  ) return;
  const action = renewReviewAction(review);
  const anchorNodeId = review.window.rows[0]?.node_id ?? null;
  review.pending = "selection";
  review.message = cause("updating_selection");
  const releaseForeground = tableReadOwner(task).beginForeground();
  renderTasks();
  const onDelayed = (recovery) => {
    if (retainedReviewTask(review) === task && review.action.token === action) {
      review.recovery = recovery;
      renderTasks();
    }
  };
  try {
    const summary = highlightedScope
      ? await mutatePlanHighlightedSelection(
        task.id, review.summary.view_revision,
        clickedHighlightRevision, clickedSelectionRevision, selected,
        onDelayed,
      )
      : row === null
      ? await mutatePlanScope(
        task.id, review.summary.view_revision,
        review.summary.selection_revision, selected, onDelayed,
      )
      : await mutatePlanSelection(
        task.id, review.summary.view_revision,
        review.summary.selection_revision, row.node_id, selected, onDelayed,
      );
    if (retainedReviewTask(review) !== task || review.action.token !== action) return;
    const window = await readPlanWindowAtAnchor(
      task,
      review,
      summary,
      anchorNodeId,
      review.window.offset,
    );
    if (
      retainedReviewTask(review) !== task || review.action.token !== action
      || window.disposition !== "current"
    ) return;
    review.summary = summary;
    adoptExecutionWindow(review, window);
    review.recovery = null;
    review.message = summary.disposition === "applied"
      ? null
      : summary.disposition === "conflict"
        ? highlightedScope ? cause("highlight_changed_navigation_select")
          : cause("selection_changed_elsewhere")
        : summary.disposition === "frozen" || summary.disposition === "in-flight"
          ? cause("selection_committed")
          : null;
  } catch (error) {
    if (retainedReviewTask(review) === task && review.action.token === action) {
      if (!retainReviewOutcome(review, error)) {
        review.message = cause("selection_refused");
        review.pending = null;
        void requestReviewRead(PLAN_SURFACE, task, "invalidated");
      }
      return;
    }
  } finally {
    if (
      retainedReviewTask(review) === task && review.action.token === action
      && review.pending === "selection" && !fixedOutcome(review.recovery)
    ) {
      review.recovery = null;
      review.pending = null;
      renderTasks();
      // A read asked for while it was pending (Reload view) is served now, merged in place.
      if (wantedReviewRead(PLAN_SURFACE, task) !== null) void requestReviewRead(PLAN_SURFACE, task, "refresh");
    }
    releaseForeground();
  }
}

async function executeReviewedPlan(review, returnFocus) {
  const task = currentReviewTask(review);
  if (task !== null && taskAdmissionUnresolved(task)) {
    const attempt = task.attempts.executionAttempt;
    if (checkableOutcome(attempt.recovery)) await attempt.recovery.check();
    return;
  }
  if (
    task === null || task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery)
    || fixedOutcome(task.attempts.close.closeRecovery) || review.pending !== null
    // An accepted execution is never requested again, whatever summary is shown.
    || selectionCommitted(task)
    || taskExecuteAttemptOpen(task)
  ) return;
  const attempt = {
    review,
    taskId: task.id,
    requestId: review.summary.request_id,
    selectionRevision: review.summary.selection_revision,
    destructiveAcknowledged: review.summary.requires_destructive_confirmation,
    destructiveOperationCount: review.summary.destructive_operation_count,
    recovery: null,
    submissionStarted: false,
    state: review.summary.requires_destructive_confirmation ? "confirming" : "submitting",
  };
  task.attempts.executionAttempt = attempt;
  review.pending = attempt.state === "confirming" ? "confirmation" : "execute";
  review.message = attempt.state === "confirming"
    ? cause("confirm_destructive")
    : cause("execution_starting");
  renderTasks();
  if (attempt.state === "confirming") {
    try {
      executionConfirmation.show({
        destructiveOperationCount: attempt.destructiveOperationCount,
        returnFocus,
        onCancel: () => cancelReviewedExecution(task, attempt),
        onConfirm: () => { void submitReviewedExecution(task, attempt); },
      });
    } catch (_error) {
      task.attempts.executionAttempt = null;
      review.pending = null;
      review.message = cause("confirmation_unavailable");
      renderTasks();
    }
    return;
  }
  await submitReviewedExecution(task, attempt);
}

function cancelReviewedExecution(task, attempt) {
  if (task.attempts.executionAttempt !== attempt || attempt.state !== "confirming") return;
  task.attempts.executionAttempt = null;
  if (task.review.review === attempt.review) {
    attempt.review.pending = null;
    attempt.review.message = null;
  }
  renderTasks();
}

async function submitReviewedExecution(task, attempt) {
  if (
    task.attempts.executionAttempt !== attempt
    || !["confirming", "submitting"].includes(attempt.state)
  ) return;
  if (attempt.submissionStarted) return;
  const submit = () => startExecution(
    attempt.taskId,
    attempt.requestId,
    attempt.selectionRevision,
    attempt.destructiveAcknowledged,
    ownedAttemptRecovery(attempt, () => tasks.get(task.id) === task
      && task.attempts.executionAttempt === attempt && task.review.review !== null),
  );
  attempt.submissionStarted = true;
  attempt.state = "submitting";
  if (task.review.review !== null) {
    task.review.review.pending = "execute";
    task.review.review.message = attempt.destructiveAcknowledged
      ? cause("execution_confirmed_starting")
      : cause("execution_starting");
  }
  renderTasks();
  try {
    const result = await submit();
    if (tasks.get(task.id) !== task || task.attempts.executionAttempt !== attempt) return;
    task.attempts.executionAttempt = null;
    if (typeof result.task_id === "string") {
      taskMutation.renew();
      task.snapshot.requestId = result.request_id;
      task.snapshot.sessionId = result.session_id;
      task.snapshot.sessionKind = "sync-execution";
      setOriginalExecutionSession(task, result.session_id);
      task.snapshot.sessionState = "active";
      task.snapshot.sessionReleased = false;
      task.snapshot.snapshot = null;
      task.snapshot.progressPresentation = null;
      task.snapshot.executionSnapshot = null;
      task.snapshot.executionPresentation = null;
      task.review.executionWindowDirty = true;
      task.review.executionWindowDemand.renew();
      task.review.reviewSessionId = result.session_id;
      if (attempt.review.follow !== null) {
        attempt.review.follow.eligible = followEligible(attempt.review);
        attempt.review.follow.enabled = attempt.review.follow.eligible;
        attempt.review.follow.reads.renew();
        attempt.review.follow.anchorKey = null;
        attempt.review.follow.anchorIndex = null;
      }
      attachTaskDrain(task);
      if (task.review.review !== null) {
        task.review.review.message = null;
        if (task.review.review === attempt.review) attempt.review.pending = null;
      }
      renderTasks();
      await requestReviewRead(PLAN_SURFACE, task, "invalidated");
      return;
    }
    const currentReview = task.review.review;
    if (currentReview === null) return;
    if (result.disposition === "preflight-refused") {
      currentReview.message = executionRefusalMessage(result.refusal);
      currentReview.pending = null;
      renderTasks();
      return;
    }
    currentReview.message = result.disposition === "confirmation-required"
      ? cause("confirmation_mismatch")
      : result.disposition === "conflict"
        ? cause("selection_changed_execute")
        : cause("execution_admission_running");
    currentReview.pending = null;
    renderTasks();
    await requestReviewRead(PLAN_SURFACE, task, "invalidated");
  } catch (error) {
    if (tasks.get(task.id) !== task || task.attempts.executionAttempt !== attempt) return;
    const currentReview = task.review.review;
    if (error instanceof StartPlanUncertainError) {
      attempt.state = "uncertain";
      if (currentReview !== null) {
        currentReview.pending = "outcome";
        currentReview.message = null;
      }
    } else {
      task.attempts.executionAttempt = null;
      if (currentReview !== null) {
        currentReview.pending = null;
        currentReview.message = taskStartFailureMessage(error, currentReview.summary.preflight_ready
          ? "execution_not_started" : "plan_refused");
      }
    }
    renderTasks();
  } finally {
    if (
      tasks.get(task.id) === task && task.attempts.executionAttempt === attempt
      && attempt.state !== "uncertain"
    ) {
      task.attempts.executionAttempt = null;
      if (task.review.review === attempt.review) attempt.review.pending = null;
      renderTasks();
    }
  }
}

// A control reply is superseded while the last live lifecycle words a control
// state other than the one its request saw. A terminal lifecycle ends the
// session without moving its controls, so it neither supersedes a reply nor
// clears an earlier live move.
function controlReplySuperseded(attempt) {
  return attempt.liveMoved;
}

function recordExecutionControlResult(task, attempt, result) {
  if (result.accepted) attempt.accepted = true;
  if (controlReplySuperseded(attempt)) return;
  attempt.refusal = result.accepted ? null : cause("control_not_accepted", { action: attempt.actionName, detail: result.detail });
}

async function retryIndependentCancelOutcome(task, attempt) {
  if (task.attempts.executionControlAttempt !== attempt || fixedOutcome(attempt.recovery)
      || task.snapshot.sessionId !== attempt.sessionId || taskSessionState(task) !== "active") return;
  if (checkableOutcome(attempt.recovery)) await attempt.recovery.check();
}

async function controlReviewedExecution(review, actionName) {
  const task = currentReviewTask(review);
  const independentCancel = task !== null && actionName === "cancel"
    && canCancelAfterFixedReviewOutcome(task, review);
  if (
    task === null || task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery)
    || fixedOutcome(task.attempts.close.closeRecovery) || (review.pending !== null && !independentCancel)
    || !taskExecutionExists(task)
    || taskSessionState(task) !== "active" || task.snapshot.sessionId === null
    || task.review.reviewSessionId !== task.snapshot.sessionId
    || task.attempts.drain.drainUnavailable || task.attempts.executionControlAttempt?.pending
    || (fixedOutcome(task.attempts.executionControlAttempt?.recovery) && !independentCancel)
  ) return;
  renewReviewAction(review);
  const sessionId = task.snapshot.sessionId;
  const attempt = {
    sessionId,
    actionName,
    pending: true,
    refusal: null,
    recovery: null,
    independent: independentCancel,
    accepted: false,
    superseded: false,
    controlState: taskControlState(task),
    liveMoved: false,
  };
  task.attempts.executionControlAttempt = attempt;
  if (!independentCancel) {
    review.pending = actionName;
  }
  renderTasks();
  const stillOwned = () => tasks.get(task.id) === task
    && task.snapshot.sessionId === sessionId && task.attempts.executionControlAttempt === attempt;
  try {
    const result = await controlExecution(task.id, sessionId, actionName,
      ownedAttemptRecovery(attempt, () => stillOwned() && task.review.review !== null, (recovery) => {
        if (!independentCancel) task.review.review.recovery = recovery;
      }));
    if (!stillOwned() || taskSessionState(task) !== "active" || task.attempts.drain.drainUnavailable) return;
    recordExecutionControlResult(task, attempt, result);
  } catch (error) {
    if (
      stillOwned() && taskSessionState(task) === "active" && !task.attempts.drain.drainUnavailable
      && (independentCancel || error instanceof OutcomeUnavailableError
        || !controlReplySuperseded(attempt))
    ) {
      if (independentCancel && error instanceof OutcomeUnavailableError) {
        attempt.refusal = null;
      } else if (!independentCancel && task.review.review !== null
          && retainReviewOutcome(task.review.review, error, actionName)) {
        attempt.refusal = null;
      } else {
        attempt.refusal = cause("control_refused", { action: actionName });
      }
    }
  } finally {
    if (stillOwned()) {
      if (independentCancel) {
        attempt.pending = false;
      } else {
        attempt.pending = false;
        if (task.review.review?.pending === actionName) task.review.review.pending = null;
      }
      renderTasks();
    }
  }
}

async function planAgainFromReview(review) {
  const task = currentReviewTask(review);
  if (task !== null && review.pending === "plan-again"
      && checkableOutcome(task.attempts.start.form?.attempt?.recovery)) {
    await retryFormAttempt(task, task.attempts.start.form, "plan-again");
    return;
  }
  if (task === null || review.pending !== null) return;
  if (!canStartPlanAgain(task)) {
    review.message = cause("plan_again_wait");
    renderTasks();
    return;
  }
  const action = renewReviewAction(review);
  review.pending = "plan-again";
  review.message = cause("creating_plan");
  renderTasks();
  const dispatched = await startPlanAgain(task);
  if (retainedReviewTask(review) === task && review.action.token === action) {
    review.pending = null;
    review.message = dispatched
      ? task.attempts.start.form?.actionMessage ?? null
      : cause("plan_again_wait");
    renderTasks();
  }
}

function editLocation(purpose, text) {
  const form = currentForm();
  if (!formIsEditable(form)) return;
  const row = form[purpose];
  row.text = text;
  clearLocationChoice(row);
  row.candidate = text ? { kind: "literal_path", path: text, selected_mount: null } : null;
  row.revision += 1;
  form.revision += 1;
  form.actionMessage = null;
  renderTasks();
}

function acceptLocation(row, result) {
  row.location = result;
  row.continuationId = result.continuation_id;
  row.mountIndex = null;
  if (result.display !== null) row.text = result.display;
}

function resolvedChoice(row, purpose) {
  return row.location?.purpose === purpose && typeof row.location.choice_id === "string"
    ? row.location
    : null;
}

function admitRow(task, form, rowName, purpose = rowName) {
  const row = form[rowName];
  if (row.admissionPromise !== null) return row.admissionPromise;
  if (!row.text || row.candidate === null || row.pending) return null;
  const revision = row.revision;
  const candidate = row.candidate;
  const admissionRevision = ++row.admissionRevision;
  row.pending = true;
  row.admissionPromise = (async () => {
    let result;
    try {
      result = await Promise.resolve().then(() => admitLocation(purpose, candidate, () => {
        if (tasks.get(task.id) === task && task.attempts.start.form === form
            && row.revision === revision && row.admissionRevision === admissionRevision) {
          form.actionMessage = cause("folder_pending");
          renderTasks();
        }
      }));
    } catch (error) {
      if (tasks.get(task.id) === task && task.attempts.start.form === form
          && row.revision === revision && row.admissionRevision === admissionRevision) {
        form.actionMessage = cause("folder_unconfirmed_review");
        renderTasks();
      }
      throw error;
    } finally {
      if (tasks.get(task.id) === task && task.attempts.start.form === form
          && row.revision === revision && row.admissionRevision === admissionRevision) {
        row.pending = false;
        row.admissionPromise = null;
        renderTasks();
      }
    }
    if (tasks.get(task.id) !== task || task.attempts.start.form !== form || row.revision !== revision || row.admissionRevision !== admissionRevision) return null;
    acceptLocation(row, result);
    renderTasks();
    return result;
  })();
  renderTasks();
  return row.admissionPromise;
}

async function validateLocation(purpose) {
  const task = currentTask();
  const form = task?.attempts.start.form;
  if (task === null || !formIsEditable(form)) return;
  try {
    await admitRow(task, form, purpose, locationPurpose(form, purpose));
  } catch (_error) {
    if (tasks.get(task.id) === task && task.attempts.start.form === form) renderTasks();
  }
}

async function pickLocation(purpose) {
  const task = currentTask();
  const form = task?.attempts.start.form;
  if (task === null || !formIsEditable(form) || pickerPending) return;
  pickerPending = true;
  const row = form[purpose];
  const admissionPurpose = locationPurpose(form, purpose);
  const prior = {
    location: row.location,
    candidate: row.candidate,
    continuationId: row.continuationId,
    mountIndex: row.mountIndex,
  };
  const revision = ++row.revision;
  const formRevision = ++form.revision;
  const admissionRevision = ++row.admissionRevision;
  row.pending = true;
  row.admissionPromise = null;
  row.location = null;
  row.candidate = null;
  row.continuationId = null;
  row.mountIndex = null;
  renderTasks();
  const restore = () => {
    if (
      tasks.get(task.id) !== task || task.attempts.start.form !== form ||
      form.revision !== formRevision || row.revision !== revision
    ) return;
    row.location = prior.location;
    row.candidate = prior.candidate;
    row.continuationId = prior.continuationId;
    row.mountIndex = prior.mountIndex;
    renderTasks();
  };
  try {
    const result = await pickFolder(admissionPurpose);
    if (result === null) {
      restore();
      return;
    }
    if (
      tasks.get(task.id) !== task || task.attempts.start.form !== form ||
      form.revision !== formRevision || row.revision !== revision
    ) return;
    row.candidate = null;
    acceptLocation(row, result);
    row.text = result.display ?? "";
    form.actionMessage = null;
    renderTasks();
  } catch (_error) {
    restore();
    if (tasks.get(task.id) === task && task.attempts.start.form === form
        && row.revision === revision) {
      form.actionMessage = cause("folder_unconfirmed");
      renderTasks();
    }
  } finally {
    pickerPending = false;
    if (tasks.get(task.id) === task && task.attempts.start.form === form
        && form[purpose] === row && row.revision === revision
        && row.admissionRevision === admissionRevision) {
      row.pending = false;
      renderTasks();
    }
  }
}

async function chooseRecentLocation(purpose, recent) {
  const task = currentTask();
  const form = task?.attempts.start.form;
  if (task === null || !formIsEditable(form)) return;
  const row = form[purpose];
  row.text = recent.display;
  clearLocationChoice(row);
  row.candidate = { kind: "remembered_location", location_id: recent.location_id, selected_mount: null };
  row.revision += 1;
  form.revision += 1;
  renderTasks();
  try {
    await admitRow(task, form, purpose, locationPurpose(form, purpose));
  } catch (_error) {
    if (tasks.get(task.id) === task && task.attempts.start.form === form) renderTasks();
  }
}

async function chooseRecentPair(pair) {
  const task = currentTask();
  const form = task?.attempts.start.form;
  if (task === null || !formIsEditable(form) || form.mode !== "sync-plan") return;
  const availability = recentPairAvailability[pair.mapping_id];
  if (batchRunning() || availability?.source !== "online" || availability?.target !== "online"
    || !form.setup.recents.pairs.some((item) => item.mapping_id === pair.mapping_id
      && item.source.location_id === pair.source.location_id
      && item.target.location_id === pair.target.location_id)) return;
  for (const [rowName, recent] of [["source", pair.source], ["target", pair.target]]) {
    const row = form[rowName];
    row.text = recent.display;
    clearLocationChoice(row);
    row.candidate = { kind: "remembered_location", location_id: recent.location_id, selected_mount: null };
    row.revision += 1;
  }
  form.revision += 1;
  renderTasks();
  await Promise.allSettled([
    admitRow(task, form, "source", "source"),
    admitRow(task, form, "target", "target"),
  ]);
}

// A validated preset application (M2-B13b): its server-minted resolved choices
// become the folders, as an admitted choice is installed, and a Sync preset's
// options replace every option, all at once. Returns false, changing nothing,
// when Setup cannot take it: frozen, starting, closing, a batch running, or
// another task type.
function applyPreset(application) {
  const task = currentTask();
  const form = task?.attempts.start.form;
  const mode = application.preset.kind === "sync" ? "sync-plan" : "inventory";
  if (
    task === null || !formIsEditable(form) || form.mode !== mode || batchRunning()
    || task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery)
    || fixedOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.start.startRecovery)
    || (mode === "sync-plan" && form.options === null)
  ) return false;
  const options = mode === "sync-plan" ? cloneOptions(application.options) : null;
  const choices = mode === "sync-plan"
    ? [["source", application.source], ["target", application.target]]
    : [["source", application.root]];
  for (const [rowName, choice] of choices) {
    const row = form[rowName];
    clearLocationChoice(row);
    row.candidate = null;
    acceptLocation(row, choice);
    row.text = choice.display ?? "";
    row.revision += 1;
  }
  if (options !== null) form.options = options;
  form.revision += 1;
  form.actionMessage = null;
  renderTasks();
  return true;
}

function editOption(key, value) {
  const form = currentForm();
  if (!formIsEditable(form) || form.options === null) return;
  if (key in form.options) form.options[key] = value;
  else if (key in form.options.preservation) form.options.preservation[key] = value;
  form.revision += 1;
  renderTasks();
}

function addFilter(value) {
  const form = currentForm();
  if (!formIsEditable(form) || form.options === null || value.length === 0) return;
  form.options.filters.push(value);
  form.revision += 1;
  renderTasks();
}

function removeFilter(index) {
  const form = currentForm();
  if (!formIsEditable(form) || form.options === null) return;
  form.options.filters.splice(index, 1);
  form.revision += 1;
  renderTasks();
}

async function chooseMount(rowName, mountIndex) {
  const task = currentTask();
  const form = task?.attempts.start.form;
  if (task === null || !formIsEditable(form)) return;
  const row = form[rowName];
  const purpose = locationPurpose(form, rowName);
  if (
    row.location?.state !== "ambiguous" ||
    !Number.isSafeInteger(mountIndex) ||
    mountIndex < 0 ||
    mountIndex >= row.location.candidates.length
  ) return;
  const continuationId = row.continuationId;
  const candidate = row.candidate;
  if (typeof continuationId !== "string" && candidate === null) return;
  const selection = typeof continuationId === "string"
    ? { continuation_id: continuationId, mount_index: mountIndex }
    : { ...candidate, selected_mount: row.location.candidates[mountIndex] };
  const revision = ++row.revision;
  const formRevision = ++form.revision;
  const admissionRevision = ++row.admissionRevision;
  row.mountIndex = mountIndex;
  row.pending = true;
  row.admissionPromise = null;
  renderTasks();
  try {
    const result = await admitLocation(purpose, selection, () => {
      if (tasks.get(task.id) === task && task.attempts.start.form === form
          && row.revision === revision) {
        form.actionMessage = cause("mount_pending");
        renderTasks();
      }
    });
    if (
      tasks.get(task.id) !== task ||
      task.attempts.start.form !== form ||
      form.revision !== formRevision ||
      row.revision !== revision ||
      row.admissionRevision !== admissionRevision ||
      row.continuationId !== continuationId ||
      row.mountIndex !== mountIndex
    ) return;
    acceptLocation(row, result);
    renderTasks();
  } catch (_error) {
    if (
      tasks.get(task.id) === task &&
      task.attempts.start.form === form &&
      row.revision === revision &&
      row.admissionRevision === admissionRevision
    ) {
      row.mountIndex = null;
      row.pending = false;
      form.actionMessage = cause("mount_unconfirmed");
      renderTasks();
    }
  } finally {
    if (tasks.get(task.id) === task && task.attempts.start.form === form
        && row.revision === revision && row.admissionRevision === admissionRevision) {
      row.pending = false;
      renderTasks();
    }
  }
}

function beginFormAttempt(task, form, kind) {
  if (
    tasks.get(task.id) !== task || task.attempts.start.form !== form || form.attempt !== null ||
    fixedOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.start.startRecovery) ||
    batchRunning()
  ) return null;
  const attempt = {
    kind,
    running: true,
    dispatched: false,
    recovery: null,
  };
  form.attempt = attempt;
  form.actionMessage = null;
  renderTasks();
  return attempt;
}

function currentFormAttempt(task, form, attempt) {
  return tasks.get(task.id) === task && task.attempts.start.form === form && form.attempt === attempt;
}

function freshFormAttempt(task, form, attempt, revision) {
  return currentFormAttempt(task, form, attempt)
    && !attempt.dispatched
    && form.revision === revision;
}

const TASK_START_REFUSED = cause("task_start_refused");

// The form rows whose folder choice a start refusal names as lapsed; only
// Create plan and Create inventory send folder choices.
function lapsedChoiceRows(code, kind) {
  if (code === "source_choice_unavailable") return ["source"];
  if (code === "target_choice_unavailable") return ["target"];
  if (code === "slot_unavailable") return kind === "inventory" ? ["source"] : ["source", "target"];
  return [];
}

function lapsedChoiceCause(rowNames, kind) {
  return cause(kind === "inventory" ? "folder_choice_unavailable"
    : rowNames.length === 2 ? "slot_unavailable" : `${rowNames[0]}_choice_unavailable`);
}

// A named folder (Create checks its text first) with neither a choice nor a
// candidate to check again, as a lapsed picked or applied folder is, makes
// Create say to choose it again.
function refuseLapsedRows(form, rowNames, kind) {
  const lapsed = rowNames.filter((rowName) => form[rowName].location === null && form[rowName].candidate === null);
  if (lapsed.length === 0) return false;
  form.actionMessage = lapsedChoiceCause(lapsed, kind);
  renderTasks();
  return true;
}

async function dispatchFormAttempt(task, form, attempt, submit) {
  const navigation = nav.view.token;
  const requestToken = capacityToken;
  let startedTask = null;
  attempt.dispatched = true;
  renderTasks();
  try {
    const result = await submit();
    startedTask = adoptTaskStart(result, attempt.kind === "inventory" ? "inventory" : "sync-plan");
    if (attempt.kind === "plan-again") clearFullRail();
  } catch (error) {
    // Any other definitive Plan again refusal released a slot it may have held.
    if (attempt.kind === "plan-again" && !(error instanceof StartPlanUncertainError)
        && error?.code !== "task_capacity") freeTaskSlot();
    if (!currentFormAttempt(task, form, attempt)) return;
    if (error instanceof StartPlanUncertainError) {
      attempt.running = false;
      renderTasks();
      return;
    }
    form.attempt = null;
    task.attempts.start.startRecovery = null;
    // An expired or evicted folder choice unchecks that folder (M2-B19).
    const lapsed = lapsedChoiceRows(error?.code, attempt.kind);
    for (const rowName of lapsed) clearLocationChoice(form[rowName]);
    if (lapsed.length > 0) form.revision += 1;
    form.actionMessage = lapsed.length > 0
      ? lapsedChoiceCause(lapsed, attempt.kind)
      : error?.code === "task_capacity"
      ? capacityRefusal(error, requestToken, TASK_START_REFUSED)
      : taskStartFailureMessage(error, "task_start_refused");
    renderTasks();
    if (!START_ADMISSION_REFUSALS.has(error?.code)) void loadTaskSetup(task);
    return;
  }
  if (currentFormAttempt(task, form, attempt)) {
    form.attempt = null;
    task.attempts.start.startRecovery = null;
  }
  if (attempt.kind === "plan-again" && nav.view.token === navigation
      && nav.location.taskId === task.id && taskPageShown()) {
    selectTask(startedTask.id);
  }
  renderTasks();
  try { await refreshTasks(); } catch (_error) {
    // The admitted identity and its live drain already own current task status.
  }
}

async function retryFormAttempt(task, form, kind) {
  const attempt = form.attempt;
  if (
    attempt === null || attempt.kind !== kind || !attempt.running ||
    !checkableOutcome(attempt.recovery) || attempt.recovery.checking
  ) return false;
  await attempt.recovery.check();
  return true;
}

async function choicesForStart(task, form, attempt, revision, optionsInput) {
  const targetAdmission = form.target.admissionPromise;
  const source = await (form.source.admissionPromise ?? resolvedChoice(form.source, "source") ?? admitRow(task, form, "source", "source"));
  if (!freshFormAttempt(task, form, attempt, revision)) return null;
  const target = await (targetAdmission ?? resolvedChoice(form.target, "target") ?? admitRow(task, form, "target", "target"));
  if (!freshFormAttempt(task, form, attempt, revision)) return null;
  if (typeof source?.choice_id !== "string" || typeof target?.choice_id !== "string") return null;
  const options = await prepareSetup(optionsInput);
  if (!freshFormAttempt(task, form, attempt, revision)) return null;
  return { sourceId: source.choice_id, targetId: target.choice_id, options };
}

function abandonFreshAttempt(task, form, attempt) {
  if (currentFormAttempt(task, form, attempt) && !attempt.dispatched) {
    form.attempt = null;
    renderTasks();
  }
}

function refuseFreshAttempt(task, form, attempt) {
  if (!currentFormAttempt(task, form, attempt) || attempt.dispatched) return;
  form.attempt = null;
  form.actionMessage = TASK_START_REFUSED;
  renderTasks();
  void loadTaskSetup(task);
}

async function startCurrentPlan() {
  const task = currentTask();
  const form = task?.attempts.start.form;
  if (
    task === null || task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.close.closeRecovery)
    || fixedOutcome(task.attempts.start.startRecovery) || form === null || !form.editable || form.mode !== "sync-plan" ||
    (originHasPendingBatch(task.id) || batchTaskBlockReason(task.id) !== null) ||
    batchRunning()
  ) return;
  if (form.attempt !== null) {
    await retryFormAttempt(task, form, "sync-plan");
    return;
  }
  if (!form.source.text || !form.target.text || form.options === null
      || (form.source.pending && form.source.admissionPromise === null)
      || (form.target.pending && form.target.admissionPromise === null)) return;
  if (refuseLapsedRows(form, ["source", "target"], "sync-plan")) return;
  const revision = form.revision;
  const optionsInput = cloneOptions(form.options);
  const attempt = beginFormAttempt(task, form, "sync-plan");
  if (attempt === null) return;
  try {
    const ready = await choicesForStart(task, form, attempt, revision, optionsInput);
    if (ready === null) {
      abandonFreshAttempt(task, form, attempt);
      return;
    }
    form.options = cloneOptions(ready.options);
    await dispatchFormAttempt(
      task, form, attempt,
      () => startPlan(task.id, ready.sourceId, ready.targetId, ready.options, (recovery) => {
        if (currentFormAttempt(task, form, attempt)) {
          attempt.recovery = recovery;
          task.attempts.start.startRecovery = recovery;
          renderTasks();
        }
      }),
    );
  } catch (_error) {
    refuseFreshAttempt(task, form, attempt);
  }
}

async function startCurrentInventory() {
  const task = currentTask();
  const form = task?.attempts.start.form;
  if (
    task === null || task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.close.closeRecovery)
    || fixedOutcome(task.attempts.start.startRecovery) || form === null || !form.editable || form.mode !== "inventory" ||
    batchTaskBlockReason(task.id) !== null ||
    batchRunning()
  ) return;
  if (form.attempt !== null) {
    await retryFormAttempt(task, form, "inventory");
    return;
  }
  if (!form.source.text || (form.source.pending && form.source.admissionPromise === null)) return;
  if (refuseLapsedRows(form, ["source"], "inventory")) return;
  const revision = form.revision;
  const attempt = beginFormAttempt(task, form, "inventory");
  if (attempt === null) return;
  try {
    const root = await (form.source.admissionPromise ?? resolvedChoice(form.source, "inventory")
      ?? admitRow(task, form, "source", "inventory"));
    if (!freshFormAttempt(task, form, attempt, revision) || typeof root?.choice_id !== "string") {
      abandonFreshAttempt(task, form, attempt);
      return;
    }
    await dispatchFormAttempt(task, form, attempt, () => startInventory(
      task.id, root.choice_id, (recovery) => {
        if (currentFormAttempt(task, form, attempt)) {
          attempt.recovery = recovery;
          task.attempts.start.startRecovery = recovery;
          renderTasks();
        }
      },
    ));
  } catch (_error) {
    refuseFreshAttempt(task, form, attempt);
  }
}

function addCurrentPair() {
  const task = currentTask();
  const form = currentForm();
  if (
    task === null || task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.close.closeRecovery)
    || fixedOutcome(task.attempts.start.startRecovery) || !formIsEditable(form) || form.mode !== "sync-plan" ||
    (form.source.pending && form.source.admissionPromise === null)
    || (form.target.pending && form.target.admissionPromise === null) ||
    batchRunning()
  ) return;
  if (pageBatch?.rows.some((row) => row.originTaskId === task.id
      && row.state === "unknown")) return;
  if (form.options === null) return;
  if (pageBatch === null) pageBatch = { rows: [], generation: 0, running: null };
  if (pageBatch.rows.length >= 48) return;
  pageBatch.rows.push({
    originTaskId: task.id,
    source: snapshotLocationRow(form.source),
    target: snapshotLocationRow(form.target),
    state: "queued",
    stage: null,
    recovery: null,
    taskId: null,
    sourceId: null,
    targetId: null,
    options: cloneOptions(form.options),
    snapshot: null,
    recents: null,
    message: cause("batch_ready"),
  });
  renderTasks();
}

function removeBatchRow(row) {
  if (pageBatch === null || (row?.state !== "queued"
      && !(row?.state === "submitting" && row.stage?.startsWith("admitting-")))) return;
  const index = pageBatch.rows.indexOf(row);
  if (index < 0 || row.originTaskId !== nav.location.taskId) return;
  pageBatch.rows.splice(index, 1);
  row.abandonAdmission?.();
  renderTasks();
}

function clearBatchResults() {
  if (pageBatch === null || nav.location.taskId === null) return;
  pageBatch.rows = pageBatch.rows.filter((row) => row.originTaskId !== nav.location.taskId
    || !["created", "refused", "stopped"].includes(row.state));
  renderTasks();
}

function currentBatchRun(batch, owner, generation) {
  return pageBatch === batch && batch.running === owner && batch.generation === generation;
}

function retainBatchUnknown(row, stage) {
  row.state = "unknown";
  row.stage = stage;
  row.message = null;
}

function adoptBatchShell(shell, row) {
  const task = adoptTask({
    task_id: shell.task_id,
    session_id: null,
    session_state: null,
    session_released: false,
    task_kind: null,
    request_id: null,
  });
  row.taskId = task.id;
  task.attempts.start.form = createForm(row.snapshot, row.recents);
  task.attempts.start.form.source = snapshotLocationRow(row.source);
  task.attempts.start.form.target = snapshotLocationRow(row.target);
  task.attempts.start.form.options = cloneOptions(row.options);
  return task;
}

async function startBatchRow(row, context) {
  let requestToken = null;
  try {
    let task = row.taskId === null ? null : tasks.get(row.taskId) ?? null;
      const options = await prepareSetup(cloneOptions(row.options));
      if (!context.contains(row) || row.state !== "queued" || !context.canSubmit()) return;
      row.options = cloneOptions(options);
      row.state = "submitting";
      row.message = cause("batch_checking");
      renderTasks();
      row.stage = "admitting-source";
      const source = await admitBatchRow(row.source, "source", row);
      if (!context.contains(row) || !context.canSubmit()) return;
      row.stage = "admitting-target";
      const target = await admitBatchRow(row.target, "target", row);
      if (!context.contains(row) || !context.canSubmit()) return;
      if (typeof source?.choice_id !== "string" || typeof target?.choice_id !== "string") {
        throw new BridgeTransportError();
      }
      row.sourceId = source.choice_id;
      row.targetId = target.choice_id;
      row.snapshot = context.snapshot;
      row.recents = context.recents;
      if (!context.canSubmit()) {
        row.state = "stopped";
        row.message = cause("batch_stopped");
        return;
      }
      row.stage = "creating";
      row.message = cause("batch_creating_task");
      renderTasks();
      requestToken = capacityToken;
      const shell = await createTask((recovery) => {
        if (row.state === "submitting") {
          row.recovery = recovery;
          renderTasks();
        }
      });
      row.recovery = null;
      clearFullRail();
      task = adoptBatchShell(shell, row);
    if (!context.canSubmit()) {
      row.state = "stopped";
      row.message = cause("batch_blank_retained");
      void refreshTasks();
      return;
    }
    row.stage = "starting";
    row.message = cause("creating_plan");
    renderTasks();
    const result = await startPlan(task.id, row.sourceId, row.targetId, row.options, (recovery) => {
      if (row.state === "submitting") {
        row.recovery = recovery;
        renderTasks();
      }
    });
    adoptTaskStart(result, "sync-plan");
    row.recovery = null;
    row.state = "created";
    row.message = cause("batch_created");
  } catch (error) {
    if (error instanceof TaskCreateUncertainError) {
      retainBatchUnknown(row, "creating");
    } else if (error instanceof StartPlanUncertainError) {
      retainBatchUnknown(row, "starting");
    } else {
      const fallback = cause("batch_pair_refused");
      // Any other definitive create refusal released a slot it may have held.
      if (row.stage === "creating" && error?.code !== "task_capacity") freeTaskSlot();
      row.state = "refused";
      row.recovery = null;
      row.message = error?.code === "task_capacity"
        ? capacityRefusal(error, requestToken, fallback)
        : taskStartFailureMessage(error, "batch_pair_refused");
    }
  }
}

async function startPairBatch() {
  const task = currentTask();
  const form = currentForm();
  const batch = pageBatch;
  if (batch?.running?.originTaskId === task?.id) {
    const row = batch.running.row;
    if (checkableOutcome(row?.recovery) && !row.recovery.checking) {
      await row.recovery.check();
    }
    return;
  }
  if (
    task === null || task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.close.closeRecovery)
    || fixedOutcome(task.attempts.start.startRecovery) || !formIsEditable(form) || form.mode !== "sync-plan" || form.attempt !== null
    || batch === null || batch.running !== null
  ) return;
  if (batch.rows.some((row) => row.originTaskId === task.id
      && row.state === "unknown")) return;
  const rows = batch.rows.filter((row) => row.originTaskId === task.id
    && row.state === "queued");
  if (rows.length === 0) return;
  const queued = rows.filter((row) => row.state === "queued");
  if (queued.some((row) => row.options === null)) return;
  const owner = { originTaskId: task.id };
  const generation = batch.generation;
  const context = {
    snapshot: form.setup,
    recents: defaultSetup?.recents ?? form.setup.recents,
    contains: (row) => batch.rows.includes(row),
    canSubmit: () => currentBatchRun(batch, owner, generation)
      && tasks.get(task.id) === task && !task.attempts.close.closePending && !checkableOutcome(task.attempts.close.closeRecovery)
      && !fixedOutcome(task.attempts.close.closeRecovery) && !fixedOutcome(task.attempts.start.startRecovery),
  };
  batch.running = owner;
  renderTasks();
  try {
    for (const row of rows) {
      if (!currentBatchRun(batch, owner, generation)) break;
      if (!batch.rows.includes(row)) continue;
      if (row.state !== "queued") continue;
      owner.row = row;
      await startBatchRow(row, context);
      renderTasks();
    }
  } finally {
    if (batch.running === owner) batch.running = null;
    renderTasks();
  }
  try { await refreshTasks(); } catch (_error) {
    // Each admitted child already retains its identity and current task drain.
  }
}

async function admitBatchRow(row, purpose, batchRow) {
  const accepted = resolvedChoice(row, purpose);
  if (accepted !== null) return accepted;
  if (!row.text || row.candidate === null) return null;
  const revision = row.revision;
  const abandoned = new Promise((resolve) => {
    batchRow.abandonAdmission = () => resolve(null);
  });
  const admission = admitLocation(purpose, row.candidate, () => {
    if (batchRow.state === "submitting") {
      batchRow.message = cause("batch_folder_delayed");
      renderTasks();
    }
  });
  let result;
  try { result = await Promise.race([admission, abandoned]); }
  finally { batchRow.abandonAdmission = null; }
  if (result === null) return null;
  if (row.revision !== revision) return null;
  acceptLocation(row, result);
  return result;
}

function choosePlanAgainMount(purpose, mount) {
  const form = currentForm();
  if (form === null || !form.canPlanAgain || form.attempt !== null) return;
  form.planAgainMounts[purpose] = mount;
  form.revision += 1;
  renderTasks();
}

function canStartPlanAgain(task) {
  const form = task?.attempts.start.form;
  if (
    task === null || currentTask() !== task || task.attempts.close.closePending || checkableOutcome(task.attempts.close.closeRecovery)
    || fixedOutcome(task.attempts.close.closeRecovery) || fixedOutcome(task.attempts.start.startRecovery) ||
    form?.canPlanAgain !== true || listedSessionStale(task) ||
    originHasPendingBatch(task.id) || batchTaskBlockReason(task.id) !== null ||
    batchRunning()
  ) return false;
  return form.attempt === null || (
    form.attempt.kind === "plan-again" && form.attempt.running &&
    checkableOutcome(form.attempt.recovery) && !form.attempt.recovery.checking
  );
}

async function startPlanAgain(task = currentTask()) {
  const form = task?.attempts.start.form;
  if (!canStartPlanAgain(task)) return false;
  if (form.attempt !== null) {
    return retryFormAttempt(task, form, "plan-again");
  }
  const revision = form.revision;
  const sourceMount = form.planAgainMounts.source;
  const targetMount = form.planAgainMounts.target;
  const attempt = beginFormAttempt(task, form, "plan-again");
  if (attempt === null || !freshFormAttempt(task, form, attempt, revision)) return false;
  await dispatchFormAttempt(
    task, form, attempt,
    () => planAgain(task.id, sourceMount, targetMount, (recovery) => {
      if (currentFormAttempt(task, form, attempt)) {
        attempt.recovery = recovery;
        task.attempts.start.startRecovery = recovery;
        renderTasks();
      }
    }),
  );
  return true;
}

async function finishStartup() {
  const readinessBaseline = readiness.revision();
  await whenBridgeApiReady();
  try {
    await acknowledgeShellReady();
  } catch (error) {
    if (!(error instanceof BridgeTransportError)) {
      throw error;
    }
  }
  const challenge = await readiness.whenReceivedAfter(readinessBaseline);
  let acknowledged = false;
  for (let attempt = 0; attempt < 2 && !acknowledged; attempt += 1) {
    try {
      const result = await echoReadiness(challenge);
      acknowledged = result.acknowledged;
    } catch (error) {
      if (!(error instanceof BridgeTransportError) || attempt > 0) {
        throw error;
      }
    }
  }
  if (!acknowledged) {
    throw new BridgeTransportError(
      "The desktop readiness echo could not be confirmed.",
    );
  }
  markBridgeOperational();
  const startupMutationBaseline = taskMutation.token;
  await refreshTasks();
  if (taskMutation.token === startupMutationBaseline
      && tasks.size === 0 && createAttempt === null) {
    void createBlankTask();
  }
  void loadDefaultSetup();
  void theme.open(appliedPresentationRevision);
  if (status.dataset.state === "starting") {
    renderHostCause(HOST_IDLE);
  }
}

void finishStartup().catch(() => {
  // Native startup refusal owns the action-guiding terminal diagnostic.
});
