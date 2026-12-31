import { installReadinessReceiver } from "./readiness.js";
import { installAppearanceReceiver } from "./appearance.js";
import { installThemeCombobox, installThemeSelector } from "./theme.js";
import { installNotifications, installSetupDefaults } from "./settings.js";
import { createNotificationCommands, createSettingsCommands } from "./settings_commands.js";
import { createHistoryPage } from "./history.js";
import { createHistoryCommands } from "./history_commands.js";
import { createDataPage, DATA_CONFIRMATIONS } from "./data.js";
import { createDataCommands } from "./data_commands.js";
import { createThemeCommands } from "./theme_commands.js";
import { installAboutNotices } from "./about.js";
import { createExecutionConfirmation } from "./execution_confirmation.js";
import { createCloseFinishedConfirmation } from "./close_finished.js";
import { createWorkPanel } from "./panels.js";
import { createTaskRail } from "./rail.js";
import { createViewSelector } from "./view_selector.js";
import { bulkControlAvailability, keptNotice, railDigest, unclosedNotice } from "./task_status.js";
import { createNavigation } from "./navigation.js";
import { taskLabel } from "./task_record.js";
import { renderText } from "./render.js";
import { cause, wording } from "./causes.js";
import { createTaskCommands } from "./task_commands.js";
import { createSetupCommands } from "./setup_commands.js";
import { createPresetsStore } from "./preset_commands.js";
import { createSessionCommands } from "./session_commands.js";
import { createReviewCommands, runShellAction } from "./review_commands.js";
import { startBridge } from "./startup_commands.js";
import { installPathMenus } from "./row_menu.js";

const app = document.querySelector("#app");
const status = document.querySelector("#host-status");
const themeSelector = document.querySelector("#theme-mode");
const themeOutcomeStatus = document.querySelector("#theme-outcome-status");
const themeRefresh = document.querySelector("#theme-refresh");
const settingsView = document.querySelector("#settings-view");
const themeOptions = document.querySelector("#theme-options");
// The title strip's slot for the task function selector.
const titleSelector = document.querySelector("#title-selector");

// An unhandled Explorer drop can open the item outside the app.
for (const type of ["dragover", "drop"]) {
  document.addEventListener?.(type, event => {
    event.preventDefault();
    if (type === "dragover") event.dataTransfer.dropEffect = "none";
  }, true);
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
// marks and the host's own status writes also clear. While the host marks the
// line as closing, it alone writes there.
function renderHostCause(value) {
  if (status.dataset.state === "closing") return;
  if (status.dataset.state === "preparing-exit") {
    hostStatusCause = value;
    return;
  }
  delete status.dataset.state;
  renderText(status, wording(value));
  status.hidden = value.code === "host_ready";
  hostStatusCause = value;
}

const HOST_IDLE = cause("host_ready");
let hostStatusCause = null;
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
const notifications = installNotifications(settingsView, createNotificationCommands);
let appliedPresentationRevision = null;
installAppearanceReceiver(
  window.chrome.webview,
  document.documentElement,
  (revision) => {
    appliedPresentationRevision = revision;
    void theme.refresh(revision);
  },
);

installPathMenus(document, runShellAction);
const tasks = new Map();
const nav = createNavigation((from, to) => {
  // A draft's folder check ends with its page; what was sent is the task's.
  if (from.page === "draft") setup.leaveSetupDraft(from.taskId);
  leaveLocation(from, to);
});
// History's page and its one owner; the page builds its elements when first shown.
// Open in Setup creates a new task through New task's own attempt, its Setup
// given the run's folders as typed text (M2-B6 O3).
const historyPage = createHistoryPage((render) => createHistoryCommands({
  nav, render, openInSetup: (entry, report) => taskCommands.createBlankTask(entry, report),
  taskOpen: (taskId) => tasks.has(taskId),
  // Back to task: the task's page as its rail card opens it, on Previous run.
  // That page can be the task's other one than the run was opened from.
  showTask(taskId) {
    selectTask(taskId);
    panel.focusPreviousRun();
  },
}));
const {
  leaveLocation, switchTaskPane, taskFunctionOptions, watchChecksums,
  resetReviewSession, adoptReviewSession, readAdoptedReview, prepareReviewClose, observeReviewUpdate,
  cancelAutomaticReview, scheduleAutomaticReview, paintAutomaticReview, refreshAfterRelease,
  currentReviewTask, retainedReviewTask, currentInventoryTask, followEligible, executionRefusalMessage,
  renewReviewAction, retainReviewOutcome, cancelReviewWindow, retireInventoryDetail, invalidateInventoryReview,
  readPlan, readInventory, resumeReviewReads, flushInventorySearch,
  planCallbacks, inventoryCallbacks,
} = createReviewCommands({
  tasks, nav, renderTasks, scheduleRail, currentTask, taskPageShown,
  detailsExpanded: () => panel.detailsExpanded,
  userGesture: () => panel.userGesture?.(),
  observeOriginalExecution: (...args) => taskCommands.observeOriginalExecution(...args),
  observeSessionCommands: (...args) => observeSessionCommands(...args),
  retryIndependentCancelOutcome: (...args) => retryIndependentCancelOutcome(...args),
});
const taskCommands = createTaskCommands({
  tasks, nav, currentTask, renderTasks, renderHostCause,
  confirmStopAll: ({ view, ...request }) => stopAllConfirmation.show({ ...stopAllText(view), ...request }),
  confirmCloseFinished,
  taskView,
  filterHides: (taskId) => rail.hides(taskId),
  clearCapacityNotice() {
    // Only a full-rail cause carries isHeld.
    if (typeof hostStatusCause?.params.isHeld === "function") renderHostCause(HOST_IDLE);
  },
  resetReviewSession, adoptReviewSession, readAdoptedReview, prepareReviewClose, observeReviewUpdate,
  cancelAutomaticReview, scheduleAutomaticReview, paintAutomaticReview, refreshAfterRelease,
  readInventory, resumeReviewReads,
  // Task events can reach Setup and session commands only after composition.
  get setup() { return setup; },
  get session() { return session; },
});
const {
  openTasks, taskArray, createBlankTask, controlAllRailTasks, stopAllTasks, stopAllView,
  closeFinishedTasks, closeFinishedView, refreshTasks, closeRetainedTask, retryTaskUpdates, taskCloseBlockReason, readListedSession,
  adoptTaskStart, readUncertainExecution,
} = taskCommands;
const setup = createSetupCommands({
  tasks, nav, currentTask, selectTask, renderTasks, refreshTasks, adoptTaskStart,
  currentReviewTask, retainedReviewTask, renewReviewAction,
  stopBrowseScan: (task) => stopTask(task),
  confirmReplacement: (request) => replaceConfirmation.show(request),
  ...taskCommands.setupActions,
});
const {
  setupView, loadDefaultSetup, loadTaskSetup, canStartPlanAgain, planAgainFromReview, setupCallbacks,
  canEditSetup, openSetupDraft, setupDraft, canRetry, retryTask, checkReplacement, replacedBy, batchTaskState,
  batchControl, batchPausedMessage,
} = setup;

const panel = createWorkPanel({
  ...setupCallbacks,
  sendToSync: (a, b, report) => createBlankTask({source:a, target:b, browse:true}, report),
  onStop: task => stopTask(task),
  onCheckStop: task => checkStopOutcome(task),
  taskName, selectTask,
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
  onTargetSpace: (review) => {
    if (currentReviewTask(review) !== null) return createBlankTask({storage:review.summary.target_path, browse:true});
  },
  onEditSetup: (task, returnFocus) => { void openSetupDraft(task, returnFocus); },
  onRetry: (task, returnFocus) => { void retryTask(task, returnFocus); },
  onCheckRetry: (task) => { void checkReplacement(task); },
  onPreviousRun: showPreviousRun,
  onStop: (task) => { void stopTask(task); },
  onCheckStop: (task) => { void checkStopOutcome(task); },
}, settingsView, {
  ...inventoryCallbacks,
  onRefresh: (review, nodeId) => { void runInventoryAction(review, "refresh", nodeId); },
  onVisibility: (review, action, nodeId) => { void runInventoryAction(review, action, nodeId); },
  onStart: (review, mode, returnFocus) => { void startInventoryIntegrityAction(review, mode, returnFocus); },
  onEditSetup: (task, returnFocus) => { void openSetupDraft(task, returnFocus); },
  onRetry: (task, returnFocus) => { void retryTask(task, returnFocus); },
  onCheckRetry: (task) => { void checkReplacement(task); },
  onPreviousRun: showPreviousRun,
  onCopiedStart: (review) => { void startInventoryIntegrityAction(review, "verify", null, "copied"); },
  onControl: (review, action) => { void controlInventoryIntegrity(review, action); },
  onCheckOutcome: (task) => { void checkInventoryOutcome(task); },
  onStop: (task) => { void stopTask(task); },
  onCheckStop: (task) => { void checkStopOutcome(task); },
});
// The task function selector, shown in the title strip while a task review
// page is (renderTasks).
const taskFunction = createViewSelector("Task function", (id) => switchTaskPane(currentTask(), id));
// History and Data share the rail's entrance; this selector switches them.
const recordPages = createViewSelector("History and Data", (id) => { if (id === "history") showHistory(); else showData(id); });
titleSelector.append(taskFunction.element, recordPages.element, panel.setupSelector);
const rail = createTaskRail({
  onCreate: () => { void createBlankTask(); },
  onSelect: selectTask,
  onClose: (taskId) => { void closeRetainedTask(taskId); },
  onRetryUpdates: (taskId) => retryTaskUpdates(taskId),
  onHistory: showHistory,
  onSettings: showSettings,
  onPauseAll: () => { void controlAllRailTasks("pause"); },
  onResumeAll: () => { void controlAllRailTasks("resume"); },
  onStopAll: stopAllTasks,
  onCloseFinished: closeFinishedTasks,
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
// Retry, or a submitted Edit setup draft, asks before it discards the changes
// to a plan's selection that was never executed. The host decides whether to ask.
const replaceConfirmation = createExecutionConfirmation([app, themeOptions], {
  id: "replace-confirmation",
  heading: "Confirm replacing this task",
  consequence: "Starting again replaces this task and its plan. You changed what the plan selects, and that changed selection will be discarded.",
  confirm: "Confirm and replace",
  count: () => "The new plan starts with its own selection.",
  least: 0,
});
document.body.append(replaceConfirmation.element);
// Stop all: open from its click, and restated by every render until it is answered.
const stopAllConfirmation = createExecutionConfirmation([app, themeOptions], {
  id: "stop-all-confirmation",
  heading: "Confirm stopping all tasks",
  consequence: "Stopped tasks are canceled and keep the changes they already made. "
    + "If you do not stop them, what is paused stays paused until you resume it, and the rest goes on.",
  confirm: "Stop all",
  count: (_value, message) => message,
  least: 0,
  live: true,
});
document.body.append(stopAllConfirmation.element);
const stopAllText = ({ count, message, notes, ready, keepsPaused }) => ({
  destructiveOperationCount: count, countDetail: wording(message), notes: notes.map((note) => wording(note)), ready,
  dismiss: keepsPaused ? "Keep paused" : "Close",
});
// Close finished tasks: open and restated in the same way, and built when first asked for; its
// boxes choose what it closes.
let closeFinishedConfirmation = null;
function confirmCloseFinished(request) {
  if (closeFinishedConfirmation === null) {
    closeFinishedConfirmation = createCloseFinishedConfirmation([app, themeOptions]);
    document.body.append(closeFinishedConfirmation.element);
  }
  closeFinishedConfirmation.show(request);
}
const dataConfirmations = Object.fromEntries(Object.entries(DATA_CONFIRMATIONS).map(([kind, presentation]) => {
  const confirmation = createExecutionConfirmation([app, themeOptions], presentation);
  document.body.append(confirmation.element);
  return [kind, confirmation];
}));
// A restore in this window, done or possibly done (M2-B3b): Setup reads its
// recents again, and so does History when it shows. Every other page reads
// afresh as it opens.
function afterRestore(role) {
  if (role === "ledger") void setup.loadDefaultSetup();
  if (nav.location.page === "history") historyPage.enter();
}
// An open task as its rail card is announced: the card shows only the status.
function taskName(id) {
  const task = tasks.get(id);
  return task === undefined ? null : `${taskLabel(task)}: ${railDigest(task, true).title}`;
}
// The Data page and its one owner (M2-B3a); the page builds its elements when first shown.
const dataPage = createDataPage((render, confirm) => createDataCommands({
  nav, render, confirm, taskName, afterRestore,
}), dataConfirmations);
const aboutNotices = installAboutNotices(settingsView, [app, themeOptions]);
document.body.append(aboutNotices.element);

// What the rail and the work panel show beside a task's record, derived from
// app state for each render and never stored on the task.
function taskView(task) {
  const setup = task.attempts.start.form === null ? null : setupView(task);
  const successor = replacedBy(task);
  const closeBlockReason = taskCloseBlockReason(task);
  return Object.freeze({
    // Whether Resume all, which the rail offers, can release this task.
    bulkResumeAvailable: taskCommands.bulkControl?.running !== true && bulkControlAvailability([task]).resume,
    canCancelAfterFixedReviewOutcome: canCancelAfterFixedReviewOutcome(task),
    closeBlockReason,
    // "unknown", "submitting", "queued" or null: what the task's batch pairs still have open.
    batchState: batchTaskState(task.id),
    batchPaused: batchPausedMessage(task.id),
    canPlanAgain: canStartPlanAgain(task),
    creatingTask: taskCommands.createAttempt?.running === true,
    canEditSetup: canEditSetup(task),
    canRetry: canRetry(task),
    replaced: successor !== null,
    keptNotice: keptNotice(task, tasks),
    unclosedNotice: unclosedNotice(task, successor, closeBlockReason),
    setup,
  });
}

// Off task pages, one tick covers every active card. A full render already
// paints those same cards, including on navigation and terminal updates.
let railTimer = null;
function scheduleRail() {
  railTimer ??= window.setTimeout(renderRail, 250);
}

function renderRail() {
  if (railTimer !== null) window.clearTimeout(railTimer);
  railTimer = null;
  const { createAttempt, bulkControl } = taskCommands;
  const ordered = taskArray();
  const views = new Map();
  for (const task of tasks.values()) {
    views.set(task.id, taskView(task));
  }
  rail.render(
    ordered,
    nav.location.taskId,
    createAttempt,
    nav.location.page,
    bulkControl,
    views,
    taskCommands.listRecovery,
    batchControl(),
  );
  return views;
}

function renderTasks() {
  const views = renderRail();
  const stopping = stopAllView();
  if (stopping !== null) stopAllConfirmation.update(stopAllText(stopping));
  const closing = closeFinishedView();
  if (closing !== null) closeFinishedConfirmation.update(closing);
  let task = null;
  if (nav.location.page === "settings") panel.renderSettings();
  else if (nav.location.page === "history") {
    panel.renderHistory(historyPage.element);
    historyPage.tasksChanged();
  }
  else if (nav.location.page === "locations" || nav.location.page === "database") {
    panel.renderData(dataPage.element, nav.location.page === "locations" ? "Locations" : "Database");
  }
  else if (nav.location.page === "draft") {
    const { form, view } = setupDraft();
    panel.renderDraft(currentTask(), form, view);
  }
  else {
    task = nav.location.taskId === null ? null : tasks.get(nav.location.taskId) ?? null;
    panel.render(task, task === null ? null : views.get(task.id));
  }
  const onReview = task !== null && panel.reviewShown;
  watchChecksums(onReview ? task : null);
  const { page } = nav.location;
  const onRecords = page === "history" || page === "locations" || page === "database";
  titleSelector.hidden = !onReview && !onRecords && panel.setupSelector.hidden;
  taskFunction.element.hidden = !onReview;
  recordPages.element.hidden = !onRecords;
  if (onReview) taskFunction.render(taskFunctionOptions(task));
  if (onRecords) {
    recordPages.render([["history", "History"], ["locations", "Locations"], ["database", "Database"]].map(([id, label]) => (
      { id, label, available: true, current: id === page, reason: null })));
  }
}


// Whether a task page, not Settings, History or Data, is shown.
function taskPageShown() {
  return nav.location.page === "task";
}

function showSettings() {
  if (nav.location.page === "settings") return;
  nav.go({ page: "settings" });
  renderTasks();
  dataPage.enter(settingsView);
  void setupDefaults.open();
  void notifications.open();
}

// History reads afresh on each entry: its first run page under the kept
// filter, or the run it had open.
function showHistory() {
  if (nav.location.page === "history") return;
  nav.go({ page: "history" });
  renderTasks();
  historyPage.enter();
}

// Previous run on a task's page (M2-B9b): History opened on that run.
function showPreviousRun(run) {
  nav.go({ page: "history", run });
  renderTasks();
  historyPage.enterRun(nav.location.taskId);
}

function showData(page) {
  if (nav.location.page === page) return;
  nav.go({ page });
  renderTasks();
  dataPage.enter();
}

const session = createSessionCommands({
  ownsTask: task => tasks.get(task.id) === task, renderTasks, currentReviewTask, currentInventoryTask,
  renewTaskList: taskCommands.setupActions.renewTaskList,
  executionConfirmation, rebaselineConfirmation, adoptTaskStart, refreshTasks, followEligible,
  executionRefusalMessage, renewReviewAction, retainReviewOutcome, cancelReviewWindow, retireInventoryDetail,
  invalidateInventoryReview, taskShown: task => currentTask() === task && taskPageShown(),
  readInventory, readPlan, readUncertainExecution, flushInventorySearch,
  abandonFolderCheck: setup.abandonFolderCheck,
});

const {
  executeReviewedPlan, controlReviewedExecution, retryIndependentCancelOutcome, canCancelAfterFixedReviewOutcome,
  startInventoryIntegrityAction, controlInventoryIntegrity, checkInventoryOutcome, runInventoryAction, observeSessionCommands,
  stopTask, checkStopOutcome,
} = session;

function selectTask(taskId) {
  const task = tasks.get(taskId);
  if (task === undefined) {
    return;
  }
  nav.go({ page: "task", taskId });
  void resumeReviewReads(task);
  renderTasks();
  readListedSession(task);
  void loadTaskSetup(task);
  // A sync started from another task adds recent pairs, so an open setup re-reads them.
  if (task.snapshot.taskKind === null && task.attempts.start.form?.mode !== "browse") void loadDefaultSetup();
}

function currentTask() {
  return nav.location.taskId === null ? null : tasks.get(nav.location.taskId) ?? null;
}

// Install before shell_ready. A delayed exit poll must not halt a batch the
// user resumed after Stay. The host owns input while the decision is pending.
let firstOpenAttempt = 1;
globalThis.namiCloseBatch = (attempt) => {
  if (!Number.isSafeInteger(attempt) || attempt < firstOpenAttempt) return -2;
  firstOpenAttempt = attempt;
  // A replacement page never opened. Keep its native reopen guidance.
  if (hostStatusCause !== null && status.dataset.state !== "closing") {
    status.dataset.state = "preparing-exit";
    renderText(status, wording(cause("pausing_all")));
    status.hidden = false;
  }
  return setup.closeBatch();
};
globalThis.namiStayOpen = (attempt) => {
  if (!Number.isSafeInteger(attempt) || attempt < firstOpenAttempt) return false;
  firstOpenAttempt = attempt + 1;
  if (status.dataset.state === "preparing-exit") {
    delete status.dataset.state;
    renderHostCause(hostStatusCause ?? HOST_IDLE);
  }
  return true;
};

async function finishStartup() {
  await startBridge(readiness);
  // The host's startup notice, shown while the databases were prepared, ends
  // when the bridge opens; a host write that arrives later finds nothing.
  document.querySelector("#startup-notice")?.remove();
  await openTasks();
  void theme.open(appliedPresentationRevision);
  if (status.dataset.state === "starting") {
    renderHostCause(HOST_IDLE);
  }
}

void finishStartup().catch(() => {
  // Native startup refusal owns the action-guiding terminal diagnostic.
});
