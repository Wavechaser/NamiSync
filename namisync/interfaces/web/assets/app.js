import {
  acknowledgeShellReady, BridgeTransportError, controlAllTasks, createTask, echoReadiness, listTasks,
  markBridgeOperational, OutcomeUnavailableError, startTaskDrain, TaskCreateUncertainError,
  whenBridgeApiReady,
} from "./bridge.js";
import { installReadinessReceiver } from "./readiness.js";
import { installAppearanceReceiver } from "./appearance.js";
import { installThemeCombobox, installThemeSelector } from "./theme.js";
import { installSetupDefaults } from "./settings.js";
import { createSettingsCommands } from "./settings_commands.js";
import { createThemeCommands } from "./theme_commands.js";
import { installAboutNotices } from "./about.js";
import { createExecutionConfirmation } from "./execution_confirmation.js";
import { createWorkPanel } from "./panels.js";
import { createTaskRail } from "./rail.js";
import { createViewSelector } from "./view_selector.js";
import { bulkControlAvailability, isTerminalState } from "./task_status.js";
import {
  controlState as taskControlState, createTaskRecord, observeSession, observeExecution, observeDrain,
  admissionUncertain as taskAdmissionUncertain, admissionUnresolved as taskAdmissionUnresolved,
  executionExists as taskExecutionExists, sessionState as taskSessionState,
} from "./task_record.js";
import { slot } from "./read_token.js";
import { createNavigation } from "./navigation.js";
import { renderText } from "./render.js";
import { cause, causeCodes, wording } from "./causes.js";
import { createTaskCommands, checkableOutcome, fixedOutcome } from "./task_commands.js";
import { createSetupCommands } from "./setup_commands.js";
import { createPresetsStore } from "./preset_commands.js";
import { createSessionCommands } from "./session_commands.js";
import { createReviewCommands } from "./review_commands.js";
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
  createThemeCommands,
  onOutcomeStatus(message, refreshAvailable) {
    renderText(themeOutcomeStatus, message ?? "");
    themeOutcomeStatus.hidden = message === null;
    themeRefresh.hidden = !refreshAvailable;
  },
});
themeRefresh.addEventListener("click", () => { void theme.refresh(); });
const setupDefaults = installSetupDefaults(settingsView, createSettingsCommands);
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
const nav = createNavigation((from, to) => leaveLocation(from, to));
const taskMutation = slot("task-mutation");
let createAttempt = null;
let bulkControl = null;
let nextTaskNumber = 1;
const TASK_RECOVERY_CODES = new Set(causeCodes("task-recovery"));

function clearTaskRecoveryError(task) {
  if (TASK_RECOVERY_CODES.has(task.causes.error?.code)) task.causes.error = null;
}

function setTaskRecoveryError(task, value) {
  if (task.causes.error === null || TASK_RECOVERY_CODES.has(task.causes.error.code)) {
    task.causes.error = value;
  }
}

const {
  leaveLocation, switchTaskPane, taskFunctionOptions, restorePlanDetail, resumeTaskReview,
  resetReviewSession, adoptReviewSession, readAdoptedReview, prepareReviewClose, observeReviewUpdate,
  cancelAutomaticReview, scheduleAutomaticReview, paintAutomaticReview, refreshAfterRelease,
  currentReviewTask, retainedReviewTask, currentInventoryTask, followEligible, executionRefusalMessage,
  renewReviewAction, retainReviewOutcome, cancelReviewWindow, retireInventoryDetail, invalidateInventoryReview,
  readPlan, readInventory, resumeReviewReads, flushInventorySearch,
  planCallbacks, inventoryCallbacks,
} = createReviewCommands({
  tasks, nav, renderTasks, currentTask, taskPageShown, observeOriginalExecution,
  observeSessionCommands: (...args) => observeSessionCommands(...args),
  retryIndependentCancelOutcome: (...args) => retryIndependentCancelOutcome(...args),
});

const {
  setupView, loadDefaultSetup, loadTaskSetup, prepareBatchClose, removeBatchOrigin,
  batchTaskBlockReason, canStartPlanAgain, planAgainFromReview, forgetPlan, setupCallbacks,
} = createSetupCommands({
  tasks, nav, currentTask, selectTask, renderTasks, refreshTasks, adoptTaskStart, createTaskShell,
  currentReviewTask, retainedReviewTask, renewReviewAction, listedSessionStale,
  capacity: () => capacityToken, capacityRefusal, clearFullRail, freeTaskSlot,
});

const panel = createWorkPanel({
  ...setupCallbacks,
  presets: createPresetsStore(),
}, {
  ...planCallbacks,
  onExecute: (review, returnFocus) => {
    void executeReviewedPlan(review, returnFocus);
  },
  onControl: (review, action) => {
    void controlReviewedExecution(review, action);
  },
  onPlanAgain: (review) => { void planAgainFromReview(review); },
}, settingsView, {
  ...inventoryCallbacks,
  onRefresh: (review, nodeId) => { void runInventoryAction(review, "refresh", nodeId); },
  onVisibility: (review, action, nodeId) => { void runInventoryAction(review, action, nodeId); },
  onStart: (review, mode, returnFocus) => { void startInventoryIntegrityAction(review, mode, returnFocus); },
  onCopiedStart: (review) => { void startInventoryIntegrityAction(review, "verify", null, "copied"); },
  onControl: (review, action) => { void controlInventoryIntegrity(review, action); },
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
  onRetryUpdates: (taskId) => retryTaskUpdates(taskId),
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


// A task still listed on the Plan session it left for its execution: the host
// refuses Close and Plan again on that session, so both wait while the page
// reads the task list, which moves the task.
let listedSessionRead = null;

function listedSessionStale(task) {
  return taskExecutionExists(task) && task.snapshot.sessionKind === "sync-plan";
}

function readListedSession(task) {
  if (listedSessionRead !== null || tasks.get(task.id) !== task
      || (!listedSessionStale(task) && !taskAdmissionUncertain(task))) return;
  listedSessionRead = refreshTasks(true).catch(() => {}).finally(() => {
    listedSessionRead = null;
    renderTasks();
  });
  renderTasks();
}


// The host reconciles an uncertain Execute when the task list is read. A list
// requested before the attempt became uncertain cannot answer for it.
function readUncertainExecution(task) {
  taskMutation.renew();
  readListedSession(task);
}

function observeOriginalExecution(task, planRequestId, execution) {
  if (tasks.get(task.id) !== task || !observeExecution(task, planRequestId, execution)) return;
  settleExecutionAdmission(task);
  if (listedSessionStale(task)) queueMicrotask(() => readListedSession(task));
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

const {
  closeRetainedTask, taskCloseBlockReason, observeCustody, clearRecovery, continuePendingClose,
  acceptTaskRelease, acceptTaskReleaseDelay, acceptTaskRefusal, acceptTaskRecovery, retryTaskUpdates,
} = createTaskCommands({
  tasks, renderTasks, listedSessionStale, listingSession: () => listedSessionRead !== null, batchTaskBlockReason,
  prepareClose, removeClosedTask, resumeReviewReads, setTaskRecoveryError, clearTaskRecoveryError,
  stopped(task) {
    cancelAutomaticReview(task);
    void readInventory(task, "invalidated");
  },
  recovered: task => scheduleAutomaticReview(task, true),
  released(task) {
    taskMutation.renew();
    refreshAfterRelease(task);
  },
});

const {
  executeReviewedPlan, controlReviewedExecution, retryIndependentCancelOutcome, canCancelAfterFixedReviewOutcome,
  settleExecutionAdmission, settleUnlistedExecution, startInventoryIntegrityAction, controlInventoryIntegrity,
  checkInventoryOutcome, runInventoryAction, observeSessionCommands, retireSessionCommands,
} = createSessionCommands({
  ownsTask: task => tasks.get(task.id) === task, renderTasks, currentReviewTask, currentInventoryTask,
  executionConfirmation, rebaselineConfirmation, adoptTaskStart, refreshTasks, followEligible,
  executionRefusalMessage, renewReviewAction, retainReviewOutcome, cancelReviewWindow, retireInventoryDetail,
  invalidateInventoryReview, taskShown: task => currentTask() === task && taskPageShown(),
  readInventory, readPlan, readUncertainExecution, flushInventorySearch,
});

function selectTask(taskId) {
  const task = tasks.get(taskId);
  if (task === undefined) {
    return;
  }
  nav.go({ page: "task", taskId });
  renderTasks();
  restorePlanDetail(task);
  readListedSession(task);
  void loadTaskSetup(task);
  // A sync started from another task adds recent pairs, so an open setup re-reads them.
  if (task.snapshot.taskKind === null) void loadDefaultSetup();
  resumeTaskReview(task);
}

function adoptTask(summary) {
  let task = tasks.get(summary.task_id);
  const refreshExecution = task !== undefined && summary.session_kind === "sync-execution"
    && task.snapshot.sessionId !== summary.session_id && taskAdmissionUnresolved(task);
  if (task === undefined) {
    task = createTaskRecord(summary, `Task ${nextTaskNumber}`);
    nextTaskNumber += 1;
    tasks.set(task.id, task);
  } else {
    if (task.snapshot.sessionId !== summary.session_id) {
      task.attempts.drain.stopDrain?.();
      task.attempts.drain.stopDrain = null;
      resetReviewSession(task);
    }
    const before = task.snapshot;
    observeSession(task, summary);
    observeSessionCommands(task, before);
    observeCustody(task, before);
    adoptReviewSession(task, before);
  }
  if (
    task.snapshot.sessionId !== null &&
    task.attempts.drain.stopDrain === null
  ) {
    attachTaskDrain(task);
  }
  readAdoptedReview(task, refreshExecution);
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
  const before = task.snapshot;
  const previousControl = taskControlState(task);
  if (tasks.get(task.id) !== task || !observeDrain(task, sessionId, update, snapshot)) return;
  const paint = observeReviewUpdate(task, before, previousControl, update, snapshot);
  if (paint === "scheduled") return;
  if (update?.update_type === "record") {
    clearRecovery(task);
    taskMutation.renew();
    observeSessionCommands(task, before);
    continuePendingClose(task);
    renderTasks();
    if (isTerminalState(taskSessionState(task))) {
      void loadTaskSetup(task);
    }
  } else if (paint === "rail") {
    renderTasks();
  }
  if (paint === "review") paintAutomaticReview(task);
}

// A list read that a task mutation overtook reads again; a caller that waits
// for the read that lands passes awaitRestart.
async function refreshTasks(awaitRestart = false) {
  const mutationBaseline = taskMutation.token;
  const result = await listTasks();
  if (mutationBaseline !== taskMutation.token) {
    const restart = refreshTasks(awaitRestart);
    if (awaitRestart) await restart;
    else void restart.catch(() => {});
    return;
  }
  // An accepted list also overtakes any other outstanding list.
  taskMutation.renew();
  const retainedIds = new Set();
  for (const summary of result.tasks) {
    retainedIds.add(summary.task_id);
    void settleUnlistedExecution(adoptTask(summary));
  }
  for (const [taskId, task] of tasks) {
    if (!retainedIds.has(taskId)) {
      retireSessionCommands(task);
      cancelAutomaticReview(task);
      task.attempts.drain.stopDrain?.();
      forgetPlan(task);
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
  void readInventory(currentTask(), "refresh");
  void readPlan(currentTask(), "refresh");
  return true;
}

async function createTaskShell(onDelayed) {
  const result = await createTask(onDelayed);
  taskMutation.renew();
  clearFullRail();
  return adoptTask({
    task_id: result.task_id,
    session_id: null,
    session_state: null,
    session_released: false,
    task_kind: null,
    request_id: null,
  });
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
    const task = await createTaskShell((recovery) => {
      if (createAttempt === attempt) {
        attempt.recovery = recovery;
        if (recovery.message !== null) renderHostCause(recovery.message);
        renderTasks();
      }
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

function prepareClose(task) {
  prepareBatchClose(task.id);
  prepareReviewClose(task);
}

function removeClosedTask(task) {
  const taskId = task.id;
  taskMutation.renew();
  freeTaskSlot();
  retireSessionCommands(task);
  removeBatchOrigin(taskId);
  task.attempts.drain.stopDrain?.();
  forgetPlan(task);
  tasks.delete(taskId);
  if (nav.location.taskId === taskId) {
    nav.go({ taskId: tasks.size === 0 ? null : taskArray()[0].id });
    void readPlan(currentTask(), "refresh");
    if (currentTask()?.snapshot.taskKind === null) void loadDefaultSetup();
  }
}

function currentTask() {
  return nav.location.taskId === null ? null : tasks.get(nav.location.taskId) ?? null;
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
  if (await refreshTasks()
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
