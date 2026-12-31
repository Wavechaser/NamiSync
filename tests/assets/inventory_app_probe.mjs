import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { assetModules, reviewProbeAssets, settingsStub } from "./asset_modules.mjs";
import { bridgeDouble, assertReviewProjection, taskProbe } from "./task_probe.mjs";
import { assertSameNode } from "./fake_dom_assertions.mjs";
import { fakeRecoveryHandle } from "./fake_recovery_handle.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";

class ElementFake {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.textContent = "";
    this.dataset = {}; this.listeners = new Map(); this.classList = { add() {} };
  }
  append(...values) { this.children.push(...values); }
  addEventListener(key, value) { this.listeners.set(key, value); }
  remove() {}
}
globalThis.HTMLElement = ElementFake;
globalThis.Element = ElementFake;
const nodes = new Map();
globalThis.document = {
  body: new ElementFake("body"), documentElement: new ElementFake("html"),
  querySelector(key) { if (!nodes.has(key)) nodes.set(key, new ElementFake("div")); return nodes.get(key); },
};
let executionPaint = null;
let clock = 0;
const paintTimers = new Map();
globalThis.performance = {now: () => clock};
globalThis.window = { chrome: { webview: {} }, addEventListener() {},
  setTimeout(callback, delay) {
    assert.ok(delay === 10000 || (delay >= 0 && delay <= 500));
    const due = clock + delay;
    const paint = () => { paintTimers.delete(paint); clock = Math.max(clock, due); callback(); };
    paintTimers.set(paint, due);
    if (delay <= 500) executionPaint = paint;
    return paint;
  },
  clearTimeout(paint) { paintTimers.delete(paint); if (executionPaint === paint) executionPaint = null; },
};

const fixture = JSON.parse(await readFile(process.argv[3], "utf8"));
const calls = [], renders = [], drains = [], stoppedDrains = [];
const inventoryOpenRequests = new Map();
let delayedDetail = null, delayedWindow = null, delayedView = null, delayedOpen = null, delayedVisibility = null;
let taskSnapshot = null, observedChecks = 0, refuseRefresh = false, delayedRefresh = null;
let refuseIntegrityStart = false;
// The bridge supplies this fixed text with an inventory_capacity refusal.
const CAPACITY_TEXT = "Inventory command capacity is full. Close a task where you used Refresh, Verify, Baseline, Acknowledge or Restore.";
let delayedIntegrityStart = null, integrityStartChecks = 0, integrityStarts = 0;
let delayedIntegrityControl = null, integrityControlChecks = 0, refreshChecks = 0;
let delayedSelection = null, selectionDisposition = "current", selectedFileCount = fixture.views.default.summary.selected_file_count;
let executionStartResult = null;
let planSummaryResponse = null, planWindowResponse = null, delayedPlanOpen = null;
let viewRevision = 0, query = "";
const summary = () => ({ ...fixture.views.default.summary, view_revision: viewRevision, search_query: query,
  selected_file_count:selectedFileCount,
  hidden_selected_file_count:Math.min(fixture.views.default.summary.hidden_selected_file_count, selectedFileCount),
  selection:selectedFileCount === 0 ? "none"
    : selectedFileCount === fixture.views.default.summary.selectable_file_count ? "all" : "partial" });
const windowResponse = (revision, offset) => ({ ...fixture.views.default.window, view_revision: revision, offset });
const defer = () => {
  let resolve, reject;
  const promise = new Promise((accept, refuse) => { resolve = accept; reject = refuse; });
  return { resolve, reject, promise };
};
globalThis.inventoryHarness = {
  openPlanView(taskId) {
    if (backgroundPlans.some(plan => plan.task_id === taskId)) return new Promise(() => {});
    calls.push(["plan-open", taskId]);
    return delayedPlanOpen?.promise ?? Promise.resolve(planSummaryResponse);
  },
  getPlanWindow(taskId, revision, offset, limit) {
    calls.push(["plan-window", taskId, revision, offset, limit]);
    return Promise.resolve(planWindowResponse);
  },
  getExecutionDetail() { throw new Error("unexpected execution detail"); },
  getPlanDetail() { return Promise.reject(new Error("unused bridge command")); },
  getPlanOperationAnchor() { throw new Error("unexpected plan anchor"); },
  mutateInventoryHighlight() { throw new Error("unexpected inventory highlight"); },
  setInventoryHighlightedSelection() { throw new Error("unexpected highlighted selection"); },
  openInventoryView(taskId) { calls.push(["open", taskId]); return delayedOpen?.promise ?? Promise.resolve({
    ...summary(), task_id:taskId, request_id:inventoryOpenRequests.get(taskId) ?? summary().request_id,
  }); },
  getInventoryWindow(taskId, revision, offset, limit) {
    calls.push(["window", taskId, revision, offset, limit]);
    return delayedWindow?.promise ?? Promise.resolve(windowResponse(revision, offset));
  },
  getInventoryItemAnchor() { throw new Error("unexpected inventory anchor"); },
  updateInventoryView(taskId, revision, gesture, onDelayed) {
    calls.push(["view", taskId, revision, gesture]);
    if (delayedView !== null) { delayedView.onDelayed = onDelayed; return delayedView.promise; }
    viewRevision += 1; query = gesture.searchQuery;
    return Promise.resolve(summary());
  },
  getInventoryDetail(...args) {
    calls.push(["detail", ...args]); return delayedDetail?.promise ?? Promise.resolve(fixture.snapshots[args[2]] ?? fixture.detail);
  },
  listTasks() { return Promise.resolve({ tasks: taskSnapshot === null ? [] : [taskSnapshot] }); },
  createTask() { return Promise.reject(new Error("unused bridge command")); },
  refreshInventory(...args) {
    calls.push(["refresh", ...args.slice(0, 5)]);
    if (refuseRefresh) return Promise.reject(Object.assign(new Error(refuseRefresh === true ? CAPACITY_TEXT : "maintenance-guidance-sentinel"),
      { code: refuseRefresh === true ? "inventory_capacity" : refuseRefresh }));
    const [taskId] = args;
    taskSnapshot = { ...taskSnapshot, task_id: taskId, session_id: "7".repeat(32),
      session_state: "active", session_released: false, request_id: "8".repeat(32),
      session_kind: "inventory" };
    if (delayedRefresh !== null) {
      const held = delayedRefresh;
      held.recovery = fakeRecoveryHandle({canCheck:true, message:REFRESH_CHECK_SENTINEL,
        check() { refreshChecks += 1; return Promise.resolve(null); }});
      args[5]?.(held.recovery);
      return held.promise;
    }
    return Promise.resolve({ task_id: taskId, session_id: taskSnapshot.session_id,
      request_id: taskSnapshot.request_id });
  },
  restoreInventory(...args) {
    calls.push(["restore", ...args.slice(0, 5)]);
    const recovery = fakeRecoveryHandle({canCheck:true, message:ORIGINAL_RESULT_PENDING,
      check() { observedChecks += 1; return Promise.resolve(); }});
    if (delayedVisibility !== null) delayedVisibility.recovery = recovery;
    args[5]?.(recovery);
    return delayedVisibility?.promise ?? Promise.resolve({ task_id: args[0], request_id: args[1],
      action: "restore", expected_revision: args[3], total: 3, applied: 1, noop: 0,
      stale: 1, conflict: 1, unresolved_count: 0, disposition: "completed", check_unanswered: false });
  },
  acknowledgeInventory(...args) {
    calls.push(["acknowledge", ...args.slice(0, 5)]);
    return Promise.resolve({ task_id: args[0], request_id: args[1], action: "acknowledge",
      expected_revision: args[3], total: 3, unresolved_count: 3,
      disposition: "commit-unknown", check_unanswered: false });
  },
  setInventorySelection(taskId, requestId, revision, nodeId, selected) {
    calls.push(["select", taskId, requestId, revision, nodeId, selected]);
    if (delayedSelection !== null) return delayedSelection.promise;
    if (selectionDisposition !== "conflict") {
      selectedFileCount = selected ? fixture.views.default.summary.selectable_file_count : 0;
      viewRevision += 1;
    }
    return Promise.resolve({...summary(), task_id:taskId, request_id:requestId,
      disposition:selectionDisposition});
  },
  startInventoryIntegrity(taskId, requestId, commandId, revision, mode, accepted, onDelayed, scope) {
    calls.push(["integrity-start", taskId, requestId, commandId, revision, mode, accepted, scope]);
    if (refuseIntegrityStart) return Promise.reject(Object.assign(new Error(refuseIntegrityStart === "inventory_capacity" ? CAPACITY_TEXT : "maintenance-guidance-sentinel"),
      { code: refuseIntegrityStart === true ? "internal_error" : refuseIntegrityStart }));
    const suffix = (++integrityStarts).toString(16).padStart(31, "0");
    taskSnapshot = {...taskSnapshot, task_id:taskId, session_id:"d" + suffix, session_state:"active",
      session_released:false, request_id:"e" + suffix, session_kind:mode};
    const result = {task_id:taskId, session_id:taskSnapshot.session_id,
      request_id:taskSnapshot.request_id};
    if (delayedIntegrityStart !== null) {
      const held = delayedIntegrityStart;
      held.recovery = fakeRecoveryHandle({canCheck:true, message:INTEGRITY_START_CHECK_SENTINEL,
        check() { integrityStartChecks += 1; held.resolve(result); return held.promise; }});
      held.notify = () => onDelayed(held.recovery);
      held.notify();
      return held.promise;
    }
    return Promise.resolve(result);
  },
  controlIntegrity(taskId, sessionId, action, onDelayed) {
    calls.push(["integrity-control", taskId, sessionId, action]);
    const result = {session_id:sessionId, action, accepted:true,
      before:action === "resume" ? "paused" : "running",
      after:action === "pause" ? "pausing" : action === "cancel" ? "canceling" : "running",
      detail:null};
    if (delayedIntegrityControl !== null) {
      const held = delayedIntegrityControl;
      held.result = result;
      held.recovery = fakeRecoveryHandle({canCheck:true, message:INTEGRITY_CONTROL_CHECK_SENTINEL,
        check() { integrityControlChecks += 1; return Promise.resolve(null); }});
      held.notify = () => onDelayed(held.recovery);
      held.notify();
      return held.promise;
    }
    return Promise.resolve(result);
  },
  startExecution(taskId, requestId, revision, acknowledged) {
    calls.push(["execution-start", taskId, requestId, revision, acknowledged]);
    if (executionStartResult === null) return Promise.reject(new Error("execution start unavailable"));
    taskSnapshot = {task_id:taskId, session_id:executionStartResult.session_id,
      session_state:"active", session_released:false, task_kind:"sync-plan",
      request_id:executionStartResult.request_id, plan_request_id:requestId,
      session_kind:"sync-execution", execution_session_id:executionStartResult.session_id};
    return Promise.resolve({...executionStartResult, task_id:taskId});
  },
  controlExecution(taskId, sessionId, action) {
    calls.push(["manual-control", taskId, sessionId, action]);
    return Promise.resolve({session_id:sessionId, action, accepted:true,
      before:action === "resume" ? "paused" : "running",
      after:action === "pause" ? "pausing" : action === "cancel" ? "canceling" : "running",
      detail:null});
  },
};
const probe = globalThis.probe = taskProbe();
const taskId = fixture.views.default.summary.task_id;
const sessionId = "3".repeat(32);
taskSnapshot = { task_id: taskId, session_id: sessionId, session_state: "active",
  session_released: false, task_kind: "inventory", request_id: fixture.views.default.summary.request_id,
  plan_request_id: null, session_kind: "inventory" };
// Each unrelated Plan again completion prompts the shell to list tasks without
// moving the selected page. Hold them before starting the foreground races.
const backgroundPlans = Array.from({ length: 56 }, (_, index) => {
  const id = (1000 + index).toString(16).padStart(32, "0");
  return { task_id:"task-" + id, session_id:id, request_id:id, plan_request_id:id,
    task_kind:"sync-plan", session_kind:"sync-plan", session_state:"completed",
    session_released:true, execution_session_id:null };
});
const linkedRuns = Array.from({length:4}, (_, index) => {
  const id = (3000 + index).toString(16).padStart(32, "0");
  return { task_id:"task-" + id, session_id:id, request_id:id, plan_request_id:"a".repeat(32),
    task_kind:"sync-plan", session_kind:"sync-execution", session_state:"active",
    session_released:false, execution_session_id:id };
});
const listTriggers = [];
let listRequests = 0;
Object.assign(globalThis.inventoryHarness, {
  planAgain() {
    const held = defer();
    listTriggers.push(held);
    return held.promise;
  },
  whenBridgeApiReady() {},
  acknowledgeShellReady() {},
  echoReadiness() { return { acknowledged: true }; },
  markBridgeOperational() {},
  closeTask(task_id, session_id) { return { task_id, session_id, disposition: "closed" }; },
  readSetup(id) {
    if (!backgroundPlans.some(plan => plan.task_id === id)) return new Promise(() => {});
    return { snapshot:{setup_state:"frozen", task_kind:"sync-plan", plan_again:{},
      source:null, target:null, options:null} };
  },
  startTaskDrain(...args) {
    if (backgroundPlans.some(plan => plan.task_id === args[0])) return () => {};
    drains.push(args);
    return () => stoppedDrains.push(args[1]);
  },
});
globalThis.inventoryCall = (name, args) => {
  if (name !== "listTasks") return globalThis.inventoryHarness[name](...args);
  listRequests += 1;
  const initial = listRequests === 1 ? linkedRuns : [];
  return globalThis.inventoryHarness.listTasks().then(({tasks}) => ({tasks:[...backgroundPlans, ...initial, ...tasks]}));
};
globalThis.inventoryRenders = renders;
globalThis.inventoryConfirmations = [];
// Keep precise navigation and automatic refresh races that panel callbacks cannot schedule.
const modules = await assetModules(process.argv[2], {
  ...await reviewProbeAssets(process.argv[2], "readInventory, scheduleAutomaticReview, watchChecksums", `
    readNavigationWindow, readPlanDetail,
    refreshInventoryOverlay, refreshExecutionWindow
  `),
  "bridge.js": bridgeDouble("globalThis.inventoryCall"),
  "row_menu.js": "export function installPathMenus() {}",
  "readiness.js": "export const installReadinessReceiver = () => ({ revision: () => 0, whenReceivedAfter() {} });",
  "appearance.js": "export const installAppearanceReceiver = () => {};",
  "theme.js": "export const installCombobox = () => ({}); export const installThemeCombobox = () => ({}); export const installThemeSelector = () => ({ open() {}, refresh() {} });",
  "settings.js": settingsStub,
  "data.js": 'export const DATA_CONFIRMATIONS = {}; export const createDataPage = () => ({enter(){}});',
  "about.js": "export const installAboutNotices = () => ({ element: new HTMLElement('dialog') });",
  "execution_confirmation.js": `export const createExecutionConfirmation = (...factory) => ({
    element: new HTMLElement('dialog'), show(request) { globalThis.inventoryConfirmations.push({factory, request}); }
  });`,
  "view_selector.js": `export const createViewSelector = (label, select) => {
    if (label === "Task function") globalThis.probe.switchPane = select;
    return { element: new HTMLElement("div"), render() {} };
  };`,
  "rail.js": `export const createTaskRail = (callbacks) => {
    globalThis.probe.rail(callbacks);
    globalThis.probe.create = callbacks.onCreate;
    return { element: new HTMLElement('nav'), render(...args) {
      globalThis.causeHolderCheck(args);
      globalThis.probe.render(...args);
    }};
  };`,
  "panels.js": `export const createWorkPanel = (...args) => {
    globalThis.probe.panels(...args);
    return { element: new HTMLElement('section'), detailsExpanded: true, setupSelector: { hidden: true }, userGesture: () => globalThis.probe.travel,
      render(task) { globalThis.inventoryRenders.push(task); }, renderSettings() {} };
  };`,
});
const { slot } = await modules.load("read_token.js");
const { OutcomeUnavailableError } = await modules.load("bridge.js");
// Each review owns its read-token slots, as review_commands.js builds them.
const reviewSlots = () => ({action:slot("review-action"), windowRequest:slot("window-request"),
  highlightRun:slot("highlight-run")});
const { bindReview, controlState, executionExists, sessionState: taskSessionState } = await modules.load("task_record.js");
const { cause, causeCodes, ERROR_MESSAGES, wording } = await modules.load("causes.js");
// Every render's message holders are null or table causes (cause_holders.mjs).
installCauseHolderCheck(causeCodes());
// Sentinel causes: holders carry causes, recognised by identity or their wording.
const REFRESH_CHECK_SENTINEL = cause("outcome_delayed");
const INTEGRITY_START_CHECK_SENTINEL = cause("outcome_pending");
const INTEGRITY_START_LATER_SENTINEL = cause("outcome_checking");
const INTEGRITY_CONTROL_CHECK_SENTINEL = cause("outcome_unavailable");
const RETIRED_CONTROL_SENTINEL = cause("outcome_unconfirmed");
const WHOLE_REVIEW_RELOAD_SENTINEL = cause("review_unavailable");
const ORIGINAL_RESULT_PENDING = cause("outcome_pending");
const { taskStatusDigest } = await modules.load("task_status.js");
const reviewStatus = await modules.load("review_status.js");
const { reviewProbe: app } = await modules.load("app.js");
const drain = (owner, session) => drains.findLast(([id, sessionId]) => id === owner.id && sessionId === session);
const update = (owner, session, snapshot) => drain(owner, session)[2](snapshot);
const release = (owner, session) => drain(owner, session)[5](owner.id, session);
const advanceClock = async (milliseconds) => {
  const target = clock + milliseconds;
  while (paintTimers.size > 0) {
    const [next, due] = [...paintTimers].sort((first, second) => first[1] - second[1])[0];
    if (due > target) break;
    next();
    for (let i = 0; i < 8; i += 1) await Promise.resolve();
  }
  clock = target;
};
const tick = async (paint = true) => {
  for (let i = 0; i < 8; i += 1) await Promise.resolve();
  if (paint) await advanceClock(500);
};
await tick();
async function requestList() {
  const previous = listRequests;
  const id = (2000 + listTriggers.length).toString(16).padStart(32, "0");
  backgroundPlans.push({task_id:"task-" + id, session_id:id, request_id:id, plan_request_id:id,
    task_kind:"sync-plan", session_kind:"sync-plan", session_state:"active", session_released:false,
    execution_session_id:null});
  listTriggers.shift().resolve(backgroundPlans.at(-1));
  await tick(false);
  assert.ok(listRequests > previous, "Plan again prompted a background list");
}
const retained = [];
async function listTask(summary) {
  taskSnapshot = {execution_session_id: summary.session_kind === "sync-execution" ? summary.session_id : null, ...summary};
  const list = globalThis.inventoryHarness.listTasks;
  globalThis.inventoryHarness.listTasks = () => Promise.resolve({ tasks:[...retained, taskSnapshot] });
  await requestList();
  globalThis.inventoryHarness.listTasks = list;
  return probe.task(summary.task_id);
}
function complete(owner) {
  const id = owner.snapshot.sessionId;
  update(owner, id, {session_id:id, session_state:"completed",
    lifecycle_state:"completed", session_progress:null, phase:null, active_item:null,
    terminal_result:null, presentation:{item_percent:null, indeterminate:false}});
  release(owner, id);
}
// Host Verify entry survives a complete phase between observations.
for (const [index, run] of linkedRuns.entries()) {
  const owner = probe.task(run.task_id);
  if (index < 2) {
    update(owner, run.session_id, {...run,
      session_state:"completed", lifecycle_state:"completed", session_progress:null,
      presentation:{item_percent:null}, phase:null,
      verify_entered:index !== 0, terminal_result:{phases:[{phase:index === 0 ? "execute" : "verify", items_done:1}]}});
    assert.equal(owner.review.workPane, index === 0 ? "plan" : "verify",
      "a completed drain batch opens Verify only when verification ran");
  } else if (index === 2) {
    update(owner, run.session_id, {...run, verify_entered:true, session_state:"completed",
      lifecycle_state:"completed", session_progress:null, phase:null, presentation:{item_percent:null},
      terminal_result:{phases:[{phase:"verify", items_done:0}]}});
    assert.equal(owner.review.workPane, "verify", "reliable phase evidence survives a terminal snapshot in the same batch");
  } else {
    update(owner, run.session_id, {...run, verify_entered:true, phase:null, presentation:{item_percent:null},
      lifecycle_state:"running", session_progress:"continuation", last_settled_integrity_item_id:"7".repeat(32)});
    assert.equal(owner.review.workPane, "verify", "a reliable outcome identifies linked Verify after a missed phase change");
  }
}
const task = probe.task(taskId);
for (const plan of backgroundPlans) {
  probe.select(plan.task_id);
  await tick(false);
  probe.pages.setup.onPlanAgain();
}
probe.select(taskId); await tick();
assert.equal(calls.length, 0, "active inventory must not open terminal review");
complete(task); await tick();
assert.equal(task.review.review, null, "inventory cannot acquire Plan/execution state");
assert.equal(executionExists(task), false);
assert.ok(task.review.inventoryReview);
assert.deepEqual(calls[1], ["window", taskId, 0, 0, 256]);
let review = task.review.inventoryReview;
assertReviewProjection(review);
const cleanOpenCount = calls.filter(([name]) => name === "open").length;
const cleanWindowCount = calls.filter(([name]) => name === "window").length;
probe.settings(); probe.select(taskId); await tick();
assertSameNode(task.review.inventoryReview, review, "clean navigation reuses the exact retained Inventory publication");
assert.equal(calls.filter(([name]) => name === "open").length, cleanOpenCount + 1,
  "return confirms revisions before reusing a scan window");
assert.equal(calls.filter(([name]) => name === "window").length, cleanWindowCount);
delayedOpen = defer();
const navigatingOpen = delayedOpen;
const navigatingRead = app.readInventory(task, "invalidated");
delayedOpen = null;
probe.settings(); probe.select(taskId); await tick();
assert.equal(calls.filter(([name]) => name === "open").length, cleanOpenCount + 3,
  "return reconciles without waiting for an earlier read");
assert.equal(calls.filter(([name]) => name === "window").length, cleanWindowCount + 1,
  "an unconfirmed window cannot hit");
assert.equal(task.review.inventoryLoading, false);
assert.equal(task.review.inventoryViewUnconfirmed, false);
review = task.review.inventoryReview;
const readsBeforeLateOpen = calls.length;
navigatingOpen.resolve(summary()); await navigatingRead; await tick();
assert.equal(calls.length, readsBeforeLateOpen, "a retired opening cannot dispatch a window or a retry");
assertSameNode(task.review.inventoryReview, review, "the retired reply cannot replace the current review");
delayedOpen = defer();
const coalescedOpen = delayedOpen;
const coalescedRead = app.readInventory(task, "invalidated");
const readingDigest = taskStatusDigest(task);
assert.equal(readingDigest.title, "Inventory scan completed", "a read cannot relabel terminal work as Scanning");
assert.equal(readingDigest.progress.indeterminate, false);
const beforeCoalesced = calls.filter(([name]) => name === "open").length;
void app.readInventory(task, "invalidated");
void app.readInventory(task, "invalidated");
await tick();
assert.equal(calls.filter(([name]) => name === "open").length, beforeCoalesced);
delayedOpen = null;
coalescedOpen.resolve(summary()); await coalescedRead; await tick();
assert.equal(calls.filter(([name]) => name === "open").length, beforeCoalesced + 1,
  "multiple later invalidations coalesce behind one full read");
review = task.review.inventoryReview;
const gapReads = calls.filter(([name]) => name === "open").length;
delayedOpen = defer();
const beforeGap = delayedOpen;
const gapRead = app.readInventory(task, "invalidated");
const gapSnapshot = {session_id:sessionId, session_state:"completed", lifecycle_state:"completed", session_progress:null,
  phase:"inventory", active_item:null, gap_first_missed_seq:1,
  presentation:{value:100, determinate:true, indeterminate:false, item_percent:null}};
update(task, sessionId, gapSnapshot);
const gapInvalidation = task.review.inventoryInvalidation.token;
update(task, sessionId, {...gapSnapshot});
assert.equal(task.review.inventoryInvalidation.token, gapInvalidation,
  "the same retained Gap is one uncertainty event");
delayedOpen = null;
beforeGap.resolve(summary()); await gapRead; await tick();
assert.equal(calls.filter(([name]) => name === "open").length, gapReads + 2,
  "an older full read cannot consume a later Gap invalidation");
assert.equal(task.review.inventoryViewUnconfirmed, false);
review = task.review.inventoryReview;
probe.settings();
await listTask({...taskSnapshot, session_id:"e".repeat(32), session_state:"completed"});
const hiddenReleaseOpens = calls.filter(([name]) => name === "open").length;
release(task, task.snapshot.sessionId); await tick();
assert.equal(calls.filter(([name]) => name === "open").length, hiddenReleaseOpens);
assert.equal(task.review.inventoryViewUnconfirmed, true, "hidden terminal release invalidates the retained view");
probe.select(taskId); await tick();
assert.equal(calls.filter(([name]) => name === "open").length, hiddenReleaseOpens + 1);
review = task.review.inventoryReview;
delayedOpen = defer();
const obsoleteSessionOpen = delayedOpen;
const obsoleteSessionRead = app.readInventory(task, "invalidated");
delayedOpen = null;
await listTask({...taskSnapshot, session_id:"6".repeat(32), session_state:"completed", session_released:true});
await tick();
const replacementSessionReview = task.review.inventoryReview;
obsoleteSessionOpen.reject(new Error("retired session read")); await obsoleteSessionRead;
assertSameNode(task.review.inventoryReview, replacementSessionReview, "a retired session read cannot replace fresh rows");
assert.equal(task.review.inventoryReviewSessionId, "6".repeat(32));
assert.equal(task.review.inventoryViewUnconfirmed, false, "a retired session read cannot reread beside the new session's rows");
await listTask({...taskSnapshot, session_id:sessionId, session_state:"active", session_released:false}); await tick();
review = task.review.inventoryReview;
const retainedDrain = drains.at(-1);
probe.settings();
retainedDrain[3](new Error("updates unavailable"), () => {});
assert.equal(task.review.inventoryViewUnconfirmed, true, "suspended delivery invalidates retained freshness");
retainedDrain[6](taskId, task.snapshot.sessionId);
complete(task);
const suspendedOpens = calls.filter(([name]) => name === "open").length;
probe.select(taskId); await tick();
assert.equal(calls.filter(([name]) => name === "open").length, suspendedOpens + 1);
review = task.review.inventoryReview;
delayedView = defer();
const retiredViewCommand = delayedView;
probe.pages.inventory.onViewChange(review, {searchQuery:"settled-after-navigation"});
probe.settings(); probe.select(taskId); await tick();
const publicationBeforeLateView = task.review.inventoryReview;
delayedView = null;
viewRevision += 1; query = "settled-after-navigation";
retiredViewCommand.resolve(summary()); await tick();
assert.notEqual(task.review.inventoryReview, publicationBeforeLateView,
  "settlement after navigation rereads even when an earlier navigation read already finished");
assert.equal(task.review.inventoryReview.summary.search_query, query);
assert.equal(calls.filter(([name]) => name === "view").length, 1,
  "freshness reconciliation cannot replay the original view command");
viewRevision = 0; query = "";
await app.readInventory(task, "invalidated");
review = task.review.inventoryReview;
delayedOpen = defer();
const retainedOpen = delayedOpen;
const oldOpen = app.readInventory(task, "invalidated");
probe.settings();
retainedOpen.resolve(summary()); await oldOpen;
assert.equal(task.review.inventoryReview, review, "navigation rejects a stale publication read");
delayedOpen = null;
probe.select(taskId); await tick();
review = task.review.inventoryReview;
delayedOpen = defer();
const failedOpen = app.readInventory(task, "invalidated");
const failedRead = delayedOpen;
delayedOpen = null;
failedRead.resolve(Promise.reject(new Error("ledger unavailable")));
await failedOpen;
assert.equal(task.review.inventoryReview, review, "failed reload retains prior complete publication");
assert.equal(review.pending, null);
// U9: the retained publication offers only Reload view, no inventory_unavailable beside it.
assert.equal(task.causes.inventoryError, null);
assert.equal(review.reload?.message?.code, "view_unavailable");
assert.match(wording(review.reload.message), /Reload/);
assert.equal(task.review.inventoryReloadAvailable, false);
await app.readInventory(task, "invalidated");
review = task.review.inventoryReview;
assert.equal(task.causes.inventoryError, null);
assert.equal(task.review.inventoryReloadAvailable, false);
assert.equal(Boolean(review.reload), false);
const real = review.window.rows.find((row) => row.row_id === "1");
const warning = review.window.rows.find((row) => row.warning !== null);
const folder = review.window.rows.find((row) => row.row_kind === "folder");
probe.pages.inventory.onDetail(review, warning.node_id); await tick(false);
assert.equal(review.detail.row, warning);
assert.equal(calls.filter(([name]) => name === "detail").length, 1);
assert.deepEqual(review.detail.response, fixture.snapshots[warning.node_id]);
probe.pages.inventory.onDetail(review, folder.node_id); await tick(false);
assert.equal(calls.filter(([name]) => name === "detail").length, 2);
assert.deepEqual(review.detail.response, fixture.snapshots[folder.node_id]);
const beforeContext = calls.filter(([name]) => name === "refresh").length;
refuseRefresh = true;
probe.pages.inventory.onRefresh(review, warning.node_id); await tick(false);
assert.equal(calls.filter(([name]) => name === "refresh").length, beforeContext,
  "informational window rows cannot acquire a command");
probe.pages.inventory.onRefresh(review, real.node_id); await tick(false);
assert.equal(calls.filter(([name]) => name === "refresh").length, beforeContext + 1);
assert.equal(calls.findLast(([name]) => name === "refresh")[5], real.node_id,
  "explicit current row acts on itself while another row owns details");
refuseRefresh = false;
probe.pages.inventory.onDetail(review, folder.node_id); await tick(false);
delayedDetail = defer();
probe.pages.inventory.onDetail(review, real.node_id);
assert.equal(review.detail.state, "loading");
probe.settings();
delayedDetail.resolve(fixture.detail); await tick(false);
assert.equal(review.detail, null, "navigation must retire detail before reply");
delayedDetail = null;
probe.select(taskId); await tick();
review = task.review.inventoryReview;
const staleReview = review;
delayedWindow = defer();
const retainedWindow = delayedWindow;
const oldWindow = probe.pages.inventory.onWindow(review, 0);
const obsoleteQueuedWindow = probe.pages.inventory.onWindow(review, 64);
delayedWindow = null;
probe.pages.inventory.onViewChange(review, { searchQuery: "evidence" }); await tick(false);
assert.equal(await obsoleteQueuedWindow, null, "view action retires queued viewport work before its direct window read");
assert.equal(review.summary.search_query, "evidence");
assert.equal(review.detail, null);
retainedWindow.resolve(windowResponse(0, 0));
assert.equal(await oldWindow, null, "old revision window must not be adopted");
assert.equal(review.window.view_revision, review.summary.view_revision);
assert.equal(staleReview, review);

// A replacement publication may complete its action-owned window while an
// obsolete viewport read drains. Task custody still serializes new viewports.
delayedWindow = defer();
const priorPublicationRead = delayedWindow;
const priorPublicationWindow = probe.pages.inventory.onWindow(review, 12);
const priorQueuedWindow = probe.pages.inventory.onWindow(review, 24);
delayedWindow = null;
await app.readInventory(task, "invalidated");
assert.equal(await priorQueuedWindow, null);
assert.notEqual(task.review.inventoryReview, review);
review = task.review.inventoryReview;
const replacementCalls = calls.filter(([name]) => name === "window").length;
const replacementWindow = probe.pages.inventory.onWindow(review, 48);
probe.pages.inventory.onWindowCancelled(staleReview);
assert.equal(calls.filter(([name]) => name === "window").length, replacementCalls);
priorPublicationRead.resolve(windowResponse(0, 12));
assert.equal(await priorPublicationWindow, null);
assert.equal((await replacementWindow).window.offset, 48);
assert.equal(calls.filter(([name]) => name === "window").length, replacementCalls + 1);

// Renderer retirement cancels its exact viewport job, not a same-review
// highlight endpoint queued behind the physical read.
delayedWindow = defer();
const viewportRead = delayedWindow;
const retiredViewport = probe.pages.inventory.onWindow(review, 12);
const navigationRevision = review.summary.view_revision;
const endpointRead = app.readNavigationWindow(task, true,
  () => task.review.inventoryReview === review && review.summary.view_revision === navigationRevision,
  navigationRevision, 48);
const endpointCalls = calls.filter(([name]) => name === "window").length;
probe.pages.inventory.onWindowCancelled(review);
delayedWindow = null;
viewportRead.resolve(windowResponse(navigationRevision, 12));
assert.equal(await retiredViewport, null);
assert.equal((await endpointRead).offset, 48, "viewport cancellation retains the newer endpoint demand");
assert.equal(calls.filter(([name]) => name === "window").length, endpointCalls + 1);

// Dispatch rechecks UI eligibility rather than relying on revisions alone.
const originalClose = globalThis.inventoryHarness.closeTask;
const heldClose = defer();
for (const [block, unblock] of [
  [() => {
    delayedOpen = defer();
    probe.pages.inventory.onReload(task);
    assert.equal(task.review.inventoryLoading, true);
  }, async () => {
    delayedOpen.resolve(summary());
    delayedOpen = null;
    await tick();
    review = task.review.inventoryReview;
  }],
  [() => {
    delayedRefresh = defer();
    probe.pages.inventory.onRefresh(review, null);
    assert.ok(delayedRefresh.recovery);
  }, () => {
    delayedRefresh.reject(new Error("Refresh refused"));
    delayedRefresh = null;
  }],
  [() => {
    delayedView = defer();
    probe.pages.inventory.onViewChange(review, {searchQuery:query});
    assert.equal(review.pending, "view");
  }, () => {
    delayedView.resolve(summary());
    delayedView = null;
  }],
  [() => {
    globalThis.inventoryHarness.closeTask = (_id, _session, notify) => {
      notify(fakeRecoveryHandle({canCheck:true, message:ORIGINAL_RESULT_PENDING, check() {}}));
      return heldClose.promise;
    };
    probe.close(taskId);
    assert.ok(task.attempts.close?.recovery?.canCheck);
  }, () => {
    heldClose.reject(new Error("Close refused"));
    globalThis.inventoryHarness.closeTask = originalClose;
  }],
]) {
  delayedWindow = defer();
  const heldRead = delayedWindow;
  const held = probe.pages.inventory.onWindow(review, 12);
  const queued = probe.pages.inventory.onWindow(review, 24);
  const reads = calls.filter(([name]) => name === "window").length;
  block();
  const priorNotice = review.message;
  delayedWindow = null;
  heldRead.resolve(Promise.reject(new Error("obsolete window rejection")));
  assert.equal(await held, null);
  assert.equal(await queued, null);
  assert.equal(calls.filter(([name]) => name === "window").length, reads);
  assert.equal(review.message, priorNotice);
  await unblock(); await tick(false);
}
delayedWindow = defer();
const failedWindow = probe.pages.inventory.onWindow(review, 12);
delayedWindow.resolve(Promise.reject(new Error("current window rejection")));
assert.equal(await failedWindow, null);
assert.match(wording(review.reload?.message), /Inventory rows unavailable.*Reload/);
assert.equal(Boolean(review.reload), true);
delayedWindow = null;
const recoveryRenderCount = renders.length;
assert.equal((await probe.pages.inventory.onWindow(review, 24)).window.offset, 24, "a rejected read releases viewport custody");
assert.equal(Boolean(review.reload), false);
assert.equal(review.message, null, "successful viewport retry retires its recovery message");
assert.ok(renders.length > recoveryRenderCount, "successful viewport retry immediately updates the action row");
for (const source of ["view", "detail"]) {
  const broadReload = {source, message:WHOLE_REVIEW_RELOAD_SENTINEL};
  review.reload = broadReload;
  delayedWindow = defer();
  const narrowFailure = probe.pages.inventory.onWindow(review, 12);
  delayedWindow.reject(new Error("narrow window failure"));
  assert.equal(await narrowFailure, null);
  assert.equal(review.reload, broadReload, "a window failure cannot downgrade broader recovery");
  delayedWindow = null;
  await probe.pages.inventory.onWindow(review, 24);
  assert.equal(review.reload, broadReload, "a successful viewport cannot settle the broader reload");
}
review.reload = null;
delayedWindow = defer();
const conflictedWindow = probe.pages.inventory.onWindow(review, 12);
const retainedWindowAfterConflict = review.window;
delayedWindow.resolve({ ...windowResponse(review.summary.view_revision, 12), disposition: "conflict" });
assert.equal(await conflictedWindow, null);
assert.equal(review.window, retainedWindowAfterConflict);
assert.match(wording(review.reload?.message), /Inventory changed.*Reload/);
delayedWindow = null;
const independentFeedback = cause("inventory_view_changed");
review.message = independentFeedback;
await probe.pages.inventory.onWindow(review, 24);
assert.equal(review.message, independentFeedback, "viewport recovery preserves newer unrelated feedback");
review.message = null;
delayedWindow = defer();
const failedSupersededRead = delayedWindow;
const supersededWindow = probe.pages.inventory.onWindow(review, 12);
const latestAfterFailure = probe.pages.inventory.onWindow(review, 24);
delayedWindow = null;
failedSupersededRead.resolve(Promise.reject(new Error("superseded window rejection")));
assert.equal(await supersededWindow, null);
assert.equal((await latestAfterFailure).window.offset, 24, "obsolete rejection still dispatches the latest eligible intent");
assert.equal(review.message, null);

delayedWindow = defer();
const navigationRead = delayedWindow;
const navigationWindow = probe.pages.inventory.onWindow(review, 12);
const navigationQueued = probe.pages.inventory.onWindow(review, 24);
const navigationReads = calls.filter(([name]) => name === "window").length;
probe.settings();
assert.equal(await navigationQueued, null);
delayedWindow = null;
navigationRead.resolve(windowResponse(review.summary.view_revision, 12));
assert.equal(await navigationWindow, null);
assert.equal(calls.filter(([name]) => name === "window").length, navigationReads);
probe.select(taskId); await tick();
review = task.review.inventoryReview;
delayedView = defer();
const retainedView = delayedView;
probe.pages.inventory.onViewChange(review, { searchQuery: "one" });
await tick();
assert.equal(wording(review.message), "Updating view…", "a view change states its pending message");
assert.equal(Boolean(review.reload), false, "ordinary pending view update needs no reload");
retainedView.onDelayed();
assert.equal(Boolean(review.reload), true, "a delayed read offers explicit recovery");
probe.pages.inventory.onViewChange(review, { searchQuery: "two" }); await tick(false);
assert.equal(review.queuedSearchQuery, "two");
const pendingViewOpens = calls.filter(([name]) => name === "open").length;
const pendingViewList = globalThis.inventoryHarness.listTasks;
globalThis.inventoryHarness.listTasks = () => Promise.resolve({tasks:[{
  task_id:taskId, session_id:task.snapshot.sessionId, session_state:task.snapshot.sessionState,
  session_released:task.snapshot.sessionReleased, task_kind:task.snapshot.taskKind, request_id:task.snapshot.requestId,
  plan_request_id:task.snapshot.planRequestId, session_kind:task.snapshot.sessionKind,
}]});
await requestList();
globalThis.inventoryHarness.listTasks = pendingViewList;
assertSameNode(task.review.inventoryReview, review, "unrelated task-list observation preserves foreground view custody");
assert.equal(review.queuedSearchQuery, "two", "background refresh preserves the latest typed search");
assert.equal(calls.filter(([name]) => name === "open").length, pendingViewOpens);
delayedView = null; viewRevision += 1; query = "one";
retainedView.resolve(summary()); await tick();
assert.equal(review.summary.search_query, "two");
assert.equal(review.pending, null);
assert.equal(review.queuedSearchQuery, null);
assert.equal(Boolean(review.reload), false, "authoritative view recovery clears the action");
retainedView.onDelayed();
assert.equal(Boolean(review.reload), false, "retired delayed callback cannot restore recovery");
delayedView = defer();
delayedOpen = defer();
const failedRecovery = delayedOpen;
probe.pages.inventory.onViewChange(review, {searchQuery:"two"});
delayedView.reject(new Error("view unavailable"));
await tick(false);
assert.equal(Boolean(review.reload), false, "a failed view change reads its review again before offering Reload view");
failedRecovery.reject(new Error("recovery read unavailable"));
await tick();
delayedOpen = null;
assert.equal(task.review.inventoryReview, review);
assert.equal(Boolean(review.reload), true, "Reload view appears when the automatic read fails too");
delayedView = null;
probe.pages.inventory.onViewChange(review, {searchQuery:"two"}); await tick(false);
assert.equal(Boolean(review.reload), false);
{
  // Every render while a search is sent or queued shows that query pending or
  // queued; the search field otherwise takes the old query back mid-typing.
  const savedFollow = review.follow;
  review.follow = {enabled:true, programmatic:false, anchorIndex:null, reads:slot("follow")};
  const seen = [];
  globalThis.inventoryRenders = {push: () => seen.push([review.pending, review.queuedSearchQuery])};
  delayedView = defer();
  const typedView = delayedView;
  probe.pages.inventory.onViewChange(review, {searchQuery:"three"});
  assert.ok(seen.length > 0 && seen.every(([pending]) => pending === "view"),
    `a typed search renders only as pending: ${JSON.stringify(seen)}`);
  review.follow = {enabled:true, programmatic:false, anchorIndex:null, reads:slot("follow")};
  probe.pages.inventory.onViewChange(review, {searchQuery:"four"}); await tick(false);
  assert.equal(review.queuedSearchQuery, "four");
  assert.equal(review.follow.enabled, false, "a search typed while a view change is pending turns Follow off");
  review.follow = {enabled:true, programmatic:false, anchorIndex:null, reads:slot("follow")};
  seen.length = 0;
  delayedView = defer();
  const flushedView = delayedView;
  viewRevision += 1; query = "three";
  typedView.resolve(summary()); await tick();
  assert.ok(seen.length > 0 && seen.every(([pending, queued]) => pending === "view" || queued !== null),
    `the queued search renders only as queued or pending: ${JSON.stringify(seen)}`);
  assert.equal(review.pending, "view", "the queued search was sent");
  globalThis.inventoryRenders = renders;
  delayedView = null; viewRevision += 1; query = "four";
  flushedView.resolve(summary()); await tick(); await tick();
  assert.equal(review.summary.search_query, "four");
  assert.equal(review.pending, null);
  review.follow = savedFollow;
}
delayedDetail = defer();
probe.pages.inventory.onDetail(review, real.node_id);
const retainedDetail = delayedDetail;
delayedWindow = defer();
const sessionWindowRead = delayedWindow;
const sessionWindow = probe.pages.inventory.onWindow(review, 12);
const sessionQueued = probe.pages.inventory.onWindow(review, 24);
await listTask({ task_id: taskId, session_id: "4".repeat(32), session_state: "active",
  session_released: false, task_kind: "inventory", request_id: review.summary.request_id,
  plan_request_id: null, session_kind: "inventory" });
assert.equal(task.review.inventoryReview, review, "new scan preserves old publication");
assert.equal(executionExists(task), false);
assert.equal(await sessionQueued, null, "session replacement retires its queued viewport callback");
const sessionWindowCount = calls.filter(([name]) => name === "window").length;
delayedWindow = null;
sessionWindowRead.resolve(Promise.reject(new Error("retired session read")));
assert.equal(await sessionWindow, null);
assert.equal(calls.filter(([name]) => name === "window").length, sessionWindowCount);
assert.equal(review.message, null);
retainedDetail.resolve({ ...fixture.detail, view_revision: review.summary.view_revision });
await tick(false);
assert.equal(review.detail, null, "changed session invalidates old details");
complete(task); await tick();
review = task.review.inventoryReview;
const acknowledgedRow = fixture.views.acknowledged.window.rows.find((row) => row.row_id === "2");
review.detail = { row: acknowledgedRow, state: "current", response: null };
delayedVisibility = defer();
probe.pages.inventory.onVisibility(review, "restore", acknowledgedRow.node_id);
const restoreCall = calls.findLast(([name]) => name === "restore");
assert.deepEqual(restoreCall.slice(1, 3), [taskId, task.snapshot.requestId]);
assert.equal(restoreCall[4], review.summary.view_revision);
assert.equal(restoreCall[5], acknowledgedRow.node_id);
assert.equal(task.attempts.inventoryAction.pending, true);
assertSameNode(task.attempts.inventoryAction.recovery, delayedVisibility.recovery,
  "Restore retains the exact supplied recovery handle");
probe.pages.inventory.onCheckOutcome(task); await tick(false);
assert.equal(observedChecks, 1);
assert.equal(calls.filter(([name]) => name === "restore").length, 1, "Check cannot submit again");
probe.settings();
const restoreResult = { task_id: taskId, request_id: task.snapshot.requestId, action: "restore",
  expected_revision: review.summary.view_revision, total: 3, applied: 1, noop: 0,
  stale: 1, conflict: 1, unresolved_count: 0, disposition: "completed", check_unanswered: false };
delayedVisibility.resolve(restoreResult);
await tick(false);
delayedVisibility = null;
assert.equal(task.attempts.inventoryAction.pending, false);
assert.match(wording(task.attempts.inventoryAction.message), /1 stale, 1 conflicted, 0 unresolved/);
assert.equal(task.review.inventoryViewUnconfirmed, true, "navigation retains result before view recovery");
delayedOpen = defer();
const failedVisibilityReload = delayedOpen;
probe.select(taskId); await tick();
failedVisibilityReload.resolve(Promise.reject(new Error("projection unavailable")));
await tick();
assert.equal(task.review.inventoryReview, review, "failed post-effect rebuild keeps prior publication");
assert.equal(task.review.inventoryViewUnconfirmed, true);
delayedOpen = null;
await app.readInventory(task, "invalidated");
review = task.review.inventoryReview;
assert.equal(task.review.inventoryViewUnconfirmed, false);
review.detail = { row: acknowledgedRow, state: "current", response: null };
probe.pages.inventory.onVisibility(review, "acknowledge", acknowledgedRow.node_id); await tick(false);
assert.match(wording(task.attempts.inventoryAction.message), /Could not confirm the change.*before trying again/);
review = task.review.inventoryReview;

// The ledger was replaced by another process: every action and read is refused
// and the page keeps the rows it shows, says why and offers no Reload view.
const ledgerReplaced = () => Promise.reject(Object.assign(new Error("replaced"), { code: "ledger_restored" }));
const REPLACED_TEXT = "The ledger was replaced after this folder was chosen. Choose the folder again.";
const recordedReview = review;
const recordedWindow = review.window;
review.detail = { row: acknowledgedRow, state: "current", response: null };
delayedVisibility = defer();
probe.pages.inventory.onVisibility(review, "restore", acknowledgedRow.node_id);
delayedVisibility.resolve(ledgerReplaced()); await tick();
assert.equal(wording(task.attempts.inventoryAction.message), REPLACED_TEXT, "a refused change says why");
assert.equal(task.attempts.inventoryAction.pending, false);
delayedVisibility = null;
delayedDetail = defer();
probe.pages.inventory.onDetail(review, real.node_id);
delayedDetail.resolve(ledgerReplaced()); await tick(false);
assert.deepEqual([review.detail.state, wording(review.detail.message)], ["error", REPLACED_TEXT]);
delayedDetail = null;
review.detail = { row: acknowledgedRow, state: "current", response: null };
delayedVisibility = defer();
delayedOpen = defer();
delayedOpen.promise.catch(() => {});
delayedOpen.resolve(ledgerReplaced());
probe.pages.inventory.onVisibility(review, "restore", acknowledgedRow.node_id);
delayedVisibility.resolve({ task_id: taskId, request_id: task.snapshot.requestId, action: "restore",
  expected_revision: review.summary.view_revision, total: 3, check_unanswered: false,
  unresolved_count: 3, disposition: "ledger-replaced" });
await tick();
delayedVisibility = null;
assert.match(wording(task.attempts.inventoryAction.message),
  /The ledger was replaced\. Nothing changed\. Choose the folder again\.$/);
for (const readAgain of [null, async () => { probe.settings(); probe.select(taskId); await tick(); }]) {
  await readAgain?.();
  assert.equal(task.review.inventoryReview, recordedReview, "the rows shown stay");
  assert.equal(recordedReview.window, recordedWindow);
  assert.equal(task.review.inventoryLoading, false, "the refused read ends");
  assert.equal(wording(task.causes.inventoryError), REPLACED_TEXT);
  assert.equal(task.review.inventoryReloadAvailable, false);
}
delayedOpen = null;
await app.readInventory(task, "invalidated");
assert.equal(task.causes.inventoryError, null);
review = task.review.inventoryReview;
probe.pages.inventory.onSelect(review, null, true); await tick(false);
await listTask({...taskSnapshot, session_id:"5".repeat(32), request_id:"5".repeat(32),
  session_state:"refused", session_released:true});
probe.settings(); probe.select(taskId); await tick();
review = task.review.inventoryReview;
assert.notEqual(review.summary.request_id, task.snapshot.requestId);
assert.ok(review.summary.selected_file_count > 0);
review.detail = { row: acknowledgedRow, state: "current", response: null };
const beforeStaleActions = calls.length;
probe.pages.inventory.onVisibility(review, "restore", acknowledgedRow.node_id); await tick(false);
probe.pages.inventory.onSelect(review, null, false); await tick(false);
probe.pages.inventory.onStart(review, "verify", null); await tick(false);
assert.equal(calls.length, beforeStaleActions,
  "reopening a prior publication cannot admit visibility, selection or Integrity");
refuseRefresh = true;
probe.pages.inventory.onRefresh(review, null); await tick(false);
assert.equal(wording(task.attempts.inventoryAction.message), CAPACITY_TEXT);
refuseRefresh = "maintenance_pending";
probe.pages.inventory.onRefresh(review, null); await tick(false);
assert.equal(task.attempts.inventoryAction.pending, false);
assert.equal(wording(task.attempts.inventoryAction.message), ERROR_MESSAGES.maintenance_pending);
refuseRefresh = "database_maintenance";
probe.pages.inventory.onRefresh(review, null); await tick(false);
assert.equal(task.attempts.inventoryAction.pending, false, "a database-maintenance refusal is definitive");
assert.equal(task.attempts.inventoryAction.recovery, null);
assert.equal(wording(task.attempts.inventoryAction.message), ERROR_MESSAGES.database_maintenance);
refuseRefresh = false;
const previousDrainCount = drains.length;
probe.pages.inventory.onRefresh(task.review.inventoryReview, null); await tick(false);
const refreshCall = calls.findLast(([name]) => name === "refresh");
assert.equal(refreshCall[2], "5".repeat(32), "Refresh uses current request with prior publication");
assert.equal(task.snapshot.requestId, "8".repeat(32));
assert.equal(drains.length, previousDrainCount + 1, "new same-task session attaches its own drain");
assert.equal(task.review.inventoryReview.summary.request_id, review.summary.request_id,
  "Refresh retains prior complete publication while scanning");
const originalListTasks = globalThis.inventoryHarness.listTasks;
for (const observation of ["failed", "stale"]) {
  const oldSnapshot = { task_id: taskId, session_id: (observation === "failed" ? "9" : "a").repeat(32),
    session_state: "completed", session_released: true, task_kind: "inventory",
    request_id: fixture.views.default.summary.request_id, plan_request_id: null,
    session_kind: "inventory" };
  await listTask(oldSnapshot);
  await tick();
  const retainedPublication = task.review.inventoryReview;
  const oldList = defer();
  if (observation === "failed") {
    globalThis.inventoryHarness.listTasks = () => Promise.reject(new Error("list transport unavailable"));
  } else {
    let reads = 0;
    globalThis.inventoryHarness.listTasks = () => ++reads === 1 ? oldList.promise : originalListTasks();
    await requestList();
  }
  const beforeDrains = drains.length;
  const beforeStarts = calls.filter(([name]) => name === "refresh").length;
  probe.pages.inventory.onRefresh(retainedPublication, null); await tick(false);
  if (observation === "stale") {
    oldList.resolve({ tasks: [oldSnapshot] });
    await tick();
  }
  assert.equal(task.snapshot.sessionId, "7".repeat(32), `Refresh retains admitted identity after ${observation} task-list observation`);
  assert.equal(task.snapshot.requestId, "8".repeat(32));
  assert.equal(task.snapshot.sessionState, "active");
  assert.equal(task.snapshot.sessionReleased, false);
  assert.equal(drains.length, beforeDrains + 1, "Refresh attaches only its admitted drain");
  assert.equal(drains.at(-1)[1], task.snapshot.sessionId);
  assert.ok(stoppedDrains.includes(oldSnapshot.session_id), "the prior session drain is retired");
  assert.equal(task.review.inventoryReview, retainedPublication, "observation failure retains the prior complete publication");
  assert.equal(task.attempts.inventoryAction.pending, false);
  assert.equal(task.attempts.inventoryAction.message, null, "admitted Refresh leaves progress feedback to current scan status");
  assert.equal(calls.filter(([name]) => name === "refresh").length, beforeStarts + 1, "task-list recovery cannot repeat Refresh");
  globalThis.inventoryHarness.listTasks = originalListTasks;
}

// A task-list observation and terminal drain can beat the original start reply.
await listTask({ task_id: taskId, session_id: "b".repeat(32), session_state: "completed",
  session_released: true, task_kind: "inventory", request_id: fixture.views.default.summary.request_id,
  plan_request_id: null, session_kind: "inventory" });
await tick();
delayedRefresh = defer();
const lateRefresh = delayedRefresh;
const heldRefreshCount = calls.filter(([name]) => name === "refresh").length;
probe.pages.inventory.onRefresh(task.review.inventoryReview, null);
assertSameNode(task.attempts.inventoryAction.recovery, lateRefresh.recovery,
  "Refresh retains the exact supplied recovery handle");
assert.equal(task.attempts.inventoryAction.message, REFRESH_CHECK_SENTINEL);
probe.pages.inventory.onCheckOutcome(task); await tick(false);
assert.equal(refreshChecks, 1);
assert.equal(calls.filter(([name]) => name === "refresh").length, heldRefreshCount + 1,
  "Check observes Refresh without a second submission");
await requestList();
const observedDrain = drains.at(-1);
observedDrain[2]({
  session_id: task.snapshot.sessionId, session_state: "completed", phase: "inventory", active_item: null,
  presentation: { item_percent: null }, lifecycle_state: "completed", session_progress: null,
});
observedDrain[5](taskId, task.snapshot.sessionId);
await tick();
assert.equal(taskSessionState(task), "completed");
assert.equal(task.snapshot.sessionReleased, true);
const beforeLateReplyDrains = drains.length;
const staleObservation = defer();
globalThis.inventoryHarness.listTasks = () => staleObservation.promise;
await requestList();
globalThis.inventoryHarness.listTasks = () => Promise.reject(new Error("list transport unavailable"));
delayedRefresh.resolve({ task_id: taskId, session_id: task.snapshot.sessionId, request_id: task.snapshot.requestId });
await tick(false);
// Keep the replacement observation pending so it cannot repair a regressed state.
globalThis.inventoryHarness.listTasks = () => defer().promise;
staleObservation.resolve({ tasks: [taskSnapshot] });
await tick(false);
assert.equal(taskSessionState(task), "completed", "late same-session admission cannot regress observed completion");
assert.equal(task.snapshot.sessionReleased, true, "late same-session admission preserves observed release");
assert.equal(drains.length, beforeLateReplyDrains, "late same-session admission keeps its observed drain");
assert.equal(task.attempts.inventoryAction.message, null, "late admission cannot promise a result after completion");
delayedRefresh = null;
globalThis.inventoryHarness.listTasks = originalListTasks;

// A refused scan with no fresh location details cannot be repaired by a view reload.
await listTask({ task_id: taskId, session_id: "c".repeat(32), session_state: "refused",
  session_released: true, task_kind: "inventory", request_id: "d".repeat(32),
  plan_request_id: null, session_kind: "inventory" });
await tick();
const retainedBeforeRefusal = task.review.inventoryReview;
delayedOpen = defer();
const refusedOpen = app.readInventory(task, "invalidated");
delayedOpen.resolve(Promise.reject(Object.assign(new Error("details unavailable"), { code: "task_unavailable" })));
await refusedOpen;
assert.equal(task.review.inventoryReview, retainedBeforeRefusal);
assert.match(wording(task.causes.inventoryError), /[Cc]heck.*location.*[Rr]econnect.*Refresh/);
assert.doesNotMatch(wording(task.causes.inventoryError), /Reload/);
assert.match(wording(task.causes.inventoryError), /select Refresh inventory\.$/,
  "the direction names the retained review's Refresh inventory control");
assert.equal(task.review.inventoryReloadAvailable, false, "refused scan requires Refresh instead");
assert.equal(task.attempts.inventoryAction.message, null, "refused scan retains no pending-result promise");
delayedOpen = defer();
const transportFailedOpen = app.readInventory(task, "invalidated");
delayedOpen.resolve(Promise.reject(new Error("transport unavailable")));
await transportFailedOpen;
// U9: beside the retained review the retry guidance is Reload view alone.
assert.equal(task.causes.inventoryError, null);
assert.match(wording(task.review.inventoryReview.reload?.message), /Reload/, "transport failure alone retains view retry guidance");
assert.equal(task.review.inventoryReloadAvailable, false);
// A canceled or failed Refresh published nothing either: reading again finds the same, so no Reload view
// is offered, also when an earlier read that lost its reply had offered one.
const offeredReload = task.review.inventoryReview.reload;
for (const [state, session] of [["canceled", "a"], ["failed", "b"]]) {
  await listTask({ task_id: taskId, session_id: session.repeat(32), session_state: state,
    session_released: true, task_kind: "inventory", request_id: `${session}d`.repeat(16),
    plan_request_id: null, session_kind: "inventory" });
  task.review.inventoryReview.reload = offeredReload;
  delayedOpen = defer();
  const unpublishedOpen = app.readInventory(task, "invalidated");
  delayedOpen.resolve(Promise.reject(Object.assign(new Error("details unavailable"), { code: "task_unavailable" })));
  await unpublishedOpen;
  assert.equal(task.review.inventoryReview, retainedBeforeRefusal, `${state}: the earlier rows stay`);
  assert.equal(task.causes.inventoryError, null, state);
  assert.deepEqual([task.review.inventoryReview.reload, task.review.inventoryReloadAvailable], [null, false], state);
}
delayedOpen = null;

review = task.review.inventoryReview;
delayedDetail = defer();
probe.pages.inventory.onDetail(review, real.node_id);
const retainedCloseDetail = delayedDetail;
delayedWindow = defer();
const closeWindowRead = delayedWindow;
const beforeCloseReads = calls.filter(([name]) => name === "window").length;
const closeWindow = probe.pages.inventory.onWindow(review, 12);
const closeQueued = probe.pages.inventory.onWindow(review, 24);
const closeReads = calls.filter(([name]) => name === "window").length;
assert.equal(closeReads, beforeCloseReads + 1, "close witness holds a current viewport bridge read");
probe.close(taskId); await tick();
assert.equal(probe.task(taskId), undefined);
assert.equal(await closeQueued, null);
delayedWindow = null;
closeWindowRead.resolve(Promise.reject(new Error("retired closed-task window")));
assert.equal(await closeWindow, null);
assert.equal(calls.filter(([name]) => name === "window").length, closeReads);
retainedCloseDetail.resolve({ ...fixture.detail, view_revision: review.summary.view_revision });
await tick(false);
assert.equal(review.detail, null, "Close invalidates outstanding details");
assert.ok(renders.some((value) => value === task));
assert.equal(typeof probe.pages.inventory.onReload, "function");

const syncTaskId = "task-" + "f".repeat(32);
const syncPlanRequestId = "9".repeat(32);
const syncCurrentRequestId = fixture.views.default.summary.request_id;
taskSnapshot = { task_id: syncTaskId, session_id: "6".repeat(32), session_state: "completed",
  session_released: true, task_kind: "sync-plan", request_id: syncCurrentRequestId,
  plan_request_id: syncPlanRequestId, session_kind: "sync-execution" };
const syncTask = await listTask({...taskSnapshot, execution_session_id:taskSnapshot.session_id});
probe.select(syncTaskId);
await tick();
probe.switchPane("verify");
await tick();
probe.pages.inventory.onRefresh(syncTask.review.inventoryReview, null); await tick(false);
await tick();
assert.equal(syncTask.snapshot.taskKind, "sync-plan", "ordinary auxiliary Refresh keeps the sync task kind");
assert.equal(syncTask.snapshot.planRequestId, syncPlanRequestId,
  "ordinary auxiliary Refresh keeps the original Plan request");
assert.equal(syncTask.snapshot.requestId, "8".repeat(32), "Refresh adopts the new current request");
assert.equal(syncTask.snapshot.sessionKind, "inventory", "Refresh identifies the current activity");

// Accepted execution adopts its current request before any task-list refresh.
const executionTaskId = "task-" + "4".repeat(32);
const planRequestId = "1".repeat(32);
const planSessionId = "2".repeat(32);
const executionRequestId = "3".repeat(32);
const executionSessionId = "4".repeat(32);
const planSnapshot = {task_id:executionTaskId, session_id:planSessionId,
  session_state:"completed", session_released:true, task_kind:"sync-plan",
  request_id:planRequestId, plan_request_id:planRequestId, session_kind:"sync-plan"};
planSummaryResponse = {task_id:executionTaskId, request_id:planRequestId, preflight_ready:true,
  selection_state:"reviewing", selection_revision:5, highlight_focus_node_id:null,
  requires_destructive_confirmation:false, destructive_operation_count:0,
  view_revision:0, highlight_revision:0, search_query:"", filters:[],
  sort_column:"path", sort_direction:"ascending", execution:{session_id:null, execution_revision:0, refusal:null}};
planWindowResponse = {disposition:"current", view_revision:0, highlight_revision:0, offset:0, rows:[],
  execution:planSummaryResponse.execution};
const executionTask = await listTask(planSnapshot);
probe.select(executionTaskId);
await tick();
let executionReview = executionTask.review.review;
planSummaryResponse = planWindowResponse = null;
executionStartResult = {task_id:executionTaskId, request_id:executionRequestId,
  session_id:executionSessionId};
const staleExecutionList = defer();
let executionListReads = 0;
globalThis.inventoryHarness.listTasks = () => ++executionListReads === 1
  ? staleExecutionList.promise : Promise.resolve({tasks:[taskSnapshot]});
await requestList();
probe.pages.plan.onExecute(executionReview, null); await tick(false);
const pendingExecutionRepair = defer();
globalThis.inventoryHarness.listTasks = () => pendingExecutionRepair.promise;
staleExecutionList.resolve({tasks:[planSnapshot]});
await tick(false);
await tick();
assert.equal(executionTask.snapshot.requestId, executionRequestId,
  "accepted execution keeps its current request after an older task-list reply");
assert.equal(executionTask.snapshot.sessionId, executionSessionId);
assert.equal(executionTask.snapshot.planRequestId, planRequestId,
  "accepted execution retains the original Plan request independently");
inventoryOpenRequests.set(executionTaskId, executionRequestId);
const executeProgressSnapshot = {
  task_id:executionTaskId, session_id:executionSessionId, session_state:"active", lifecycle_state:"running",
  session_progress:"continuation", phase:"execute", active_item:null, gap_first_missed_seq:null,
  presentation:{value:50, determinate:true, indeterminate:false, item_percent:null,
    items_done:1, items_total:2, throughput_bytes_per_second:20, eta_seconds:2}, terminal_result:null,
};
executionReview.follow = {enabled:false, eligible:false, hasTarget:false, reads:slot("follow")};
update(executionTask, executionSessionId, executeProgressSnapshot);
const opensBeforeLinkedVerify = calls.filter(([name]) => name === "open").length;
update(executionTask, executionSessionId,
  {...executeProgressSnapshot, verify_entered:true, phase:"verify", last_settled_integrity_item_id:"5".repeat(32),
    presentation:{...executeProgressSnapshot.presentation, value:0}});
assert.equal(executionTask.review.workPane, "verify", "automatic verification opens its pane at first phase observation");
assert.equal(calls.filter(([name]) => name === "open").length, opensBeforeLinkedVerify,
  "active linked Verify does not open a ledger Inventory publication");
planSummaryResponse = {...executionReview.summary, selection_state:"committed",
  execution:{session_id:executionSessionId, execution_revision:1, refusal:null}};
planWindowResponse = {...executionReview.window, execution:planSummaryResponse.execution};
probe.switchPane("plan");
update(executionTask, executionSessionId,
  {...executeProgressSnapshot, verify_entered:true, phase:"verify", lifecycle_state:"paused", last_settled_integrity_item_id:"5".repeat(32),
    presentation:{...executeProgressSnapshot.presentation, value:10}});
assert.equal(executionTask.review.workPane, "plan", "later verification progress respects a manual return to Plan");
probe.switchPane("verify");
const verifyAnchors = [];
globalThis.inventoryHarness.getPlanOperationAnchor = (_task, _session, view_revision, id) => {
  verifyAnchors.push(id);
  return Promise.resolve({disposition:"current", view_revision, node_id:null, index:null});
};
await tick(false);
executionReview = executionTask.review.review;
probe.pages.plan.onNavigateCurrent(executionReview, false);
await tick(false);
assert.deepEqual(verifyAnchors, ["5".repeat(32)],
  "linked Verify keeps its last real verification target between files");
update(executionTask, executionSessionId,
  {...executeProgressSnapshot, phase:null, gap_first_missed_seq:7, lifecycle_state:"paused"});
assert.equal(executionReview.follow.hasTarget, false, "a new Gap retires the linked verification target");
update(executionTask, executionSessionId,
  {...executeProgressSnapshot, verify_entered:true, phase:"verify", gap_first_missed_seq:8, lifecycle_state:"paused",
    active_item:{item_id:"6".repeat(32), item_type:"operation"}});
update(executionTask, executionSessionId,
  {...executeProgressSnapshot, verify_entered:true, phase:"verify", gap_first_missed_seq:8, lifecycle_state:"running",
    last_settled_integrity_item_id:"6".repeat(32)});
probe.pages.plan.onNavigateCurrent(executionReview, false);
await tick(false);
assert.deepEqual(verifyAnchors, ["5".repeat(32), "6".repeat(32)],
  "fresh active verification evidence in a recovered snapshot remains the next between-file target");
update(executionTask, executionSessionId,
  {...executeProgressSnapshot, verify_entered:true, phase:null, gap_first_missed_seq:8, loss_count:2});
assert.equal(executionReview.follow.hasTarget, false, "a second loss with unchanged first gap clears linked navigation");
await tick();
executionReview = executionTask.review.review;
assert.equal(executionReview.follow.enabled, false, "reopening a linked run retains the Follow choice");
const firstLinkedRead = defer(), linkedAnchors = [], linkedWindows = [];
const ordinaryPlanWindow = globalThis.inventoryHarness.getPlanWindow;
const linkedId = index => index.toString(16).padStart(32, "0");
const linkedSnapshot = index => ({...executeProgressSnapshot, verify_entered:true, phase:"verify",
  last_settled_integrity_item_id:linkedId(index)});
globalThis.inventoryHarness.getPlanOperationAnchor = (_task, _session, _view, id) => {
  linkedAnchors.push(id);
  return linkedAnchors.length === 1 ? firstLinkedRead.promise : Promise.resolve({disposition:"current", index:300});
};
globalThis.inventoryHarness.getPlanWindow = (_task, revision, offset) => {
  linkedWindows.push(offset);
  return Promise.resolve({disposition:"current", view_revision:revision, highlight_revision:0,
    offset, rows:[], execution:{session_id:executionSessionId, execution_revision:1}});
};
executionReview.follow.enabled = true;
executionReview.follow.eligible = true;
update(executionTask, executionSessionId, linkedSnapshot(1));
assert.deepEqual(linkedAnchors, [linkedId(1)]);
for (let index = 2; index <= 20; index += 1) {
  update(executionTask, executionSessionId, linkedSnapshot(index));
}
assert.deepEqual(linkedAnchors, [linkedId(1)], "fast linked outcomes share one pending paint");
executionPaint();
assert.deepEqual(linkedAnchors, [linkedId(1)], "the next paint admits no competing automatic read");
firstLinkedRead.resolve({disposition:"current", index:40});
await tick(); await tick();
assert.deepEqual(linkedAnchors, [linkedId(1), linkedId(20)], "the due tick uses the latest linked outcome");
assert.ok(!linkedWindows.includes(36), "a superseded linked anchor cannot request its window");
assert.ok(linkedWindows.includes(296));
assert.equal(executionReview.follow.scrollOffset, 296);
assert.equal(executionReview.follow.scrollExplicit, false, "an automatic Follow write is not explicit");
assert.equal(executionTask.snapshot.executionPresentation.activeItem, null);
globalThis.inventoryHarness.getPlanWindow = ordinaryPlanWindow;
executionReview.follow.enabled = false;
executionReview.follow.scrollOffset = null;
const terminalLinkedAnchor = defer();
globalThis.inventoryHarness.getPlanOperationAnchor = () => terminalLinkedAnchor.promise;
update(executionTask, executionSessionId,
  {...executeProgressSnapshot, verify_entered:true, phase:"verify", lifecycle_state:"paused",
    active_item:{item_id:"5".repeat(32), item_type:"operation"}});
probe.pages.plan.onNavigateCurrent(executionReview, false);
assert.equal(executionReview.followRead?.explicit, true, "linked Verify admits the explicit Go with Follow off");
const terminalLinkedWindowBase = calls.length;
update(executionTask, executionSessionId,
  {...executeProgressSnapshot, phase:null, lifecycle_state:"completed", session_progress:null, session_state:"completed",
    last_settled_integrity_item_id:linkedId(21)});
assert.equal(executionTask.snapshot.sessionReleased, false, "the terminal record precedes release");
assertSameNode(executionReview.followRead, null, "terminal linked Verify retires the captured Go even with Follow off");
assert.equal(executionReview.follow.hasTarget, false);
assert.equal(executionTask.snapshot.executionPresentation.lastSettledIntegrityItemId, linkedId(21));
terminalLinkedAnchor.resolve({disposition:"current", index:40});
await tick();
assert.equal(calls.slice(terminalLinkedWindowBase).some(([name, , , offset]) => name === "plan-window" && offset === 36), false,
  "a delayed linked Verify anchor cannot dispatch its jump after the terminal record");
assert.equal(executionReview.follow.scrollOffset, null);
release(executionTask, executionSessionId);
await tick();
planSummaryResponse = planWindowResponse = null;
probe.switchPane("verify");
await tick();
globalThis.inventoryHarness.listTasks = () => Promise.reject(new Error("list transport unavailable"));
probe.pages.inventory.onRefresh(executionTask.review.inventoryReview, null); await tick(false);
await tick();
assert.deepEqual(calls.findLast(([name]) => name === "refresh").slice(1, 3),
  [executionTaskId, executionRequestId],
  "immediate Refresh uses the accepted execution request before list recovery");
globalThis.inventoryHarness.listTasks = originalListTasks;
executionStartResult = null;

// Standalone selection, start, control custody, coalesced live results, and stale consent.
const d1TaskId = "task-" + "7".repeat(32);
const d1RequestId = "8".repeat(32);
inventoryOpenRequests.set(d1TaskId, d1RequestId);
const d1Task = await listTask({task_id:d1TaskId, session_id:"9".repeat(32), session_state:"active",
  session_released:false, task_kind:"inventory", request_id:d1RequestId,
  plan_request_id:null, session_kind:"inventory"});
probe.select(d1TaskId); await tick();
complete(d1Task); await tick();
let d1Review = {...fixture.views.default, summary:{...fixture.views.default.summary,
  task_id:d1TaskId, request_id:d1RequestId}, pending:null, message:null, detail:null,
  queuedSearchQuery:null, ...reviewSlots(), detailRead:slot("inventory-detail"), scrollTop:19};
d1Task.review.inventoryReview = d1Review;
const selectionCalls = calls.filter(([name]) => name === "select").length;
delayedSelection = defer();
probe.pages.inventory.onSelect(d1Review, null, false);
delayedSelection.resolve(Promise.reject(new Error("selection transport unavailable")));
await tick(false);
delayedSelection = null;
await tick();
assert.equal(calls.filter(([name]) => name === "select").length, selectionCalls + 1,
  "transport recovery never replays a selection gesture");
assert.equal(d1Task.review.inventoryReview, d1Review,
  "transport uncertainty adopts authoritative state without discarding tree custody");
d1Review = d1Task.review.inventoryReview;
selectionDisposition = "conflict";
probe.pages.inventory.onSelect(d1Review, null, false); await tick(false);
assert.equal(calls.filter(([name]) => name === "select").length, selectionCalls + 2);
assert.match(wording(d1Review.message), /changed elsewhere/i);
selectionDisposition = "current";
const selectionRevision = d1Review.summary.view_revision;
probe.pages.inventory.onSelect(d1Review, null, true); await tick(false);
assert.equal(calls.filter(([name]) => name === "select").length, selectionCalls + 3);
assert.deepEqual(calls.findLast(([name]) => name === "select").slice(1),
  [d1TaskId, d1RequestId, selectionRevision, null, true]);
assert.equal(d1Review.summary.selected_file_count, d1Review.summary.selectable_file_count);
assert.equal(d1Review.scrollTop, 19, "authoritative selection replacement preserves review scroll custody");
const trigger = new HTMLElement("button");
refuseIntegrityStart = "maintenance_pending";
probe.pages.inventory.onStart(d1Review, "baseline", trigger); await tick(false);
assert.equal(d1Task.attempts.inventoryAction, null);
assert.equal(wording(d1Review.message), ERROR_MESSAGES.maintenance_pending);
refuseIntegrityStart = "database_maintenance";
d1Review.message = null;
probe.pages.inventory.onStart(d1Review, "baseline", trigger); await tick(false);
assert.equal(d1Task.attempts.inventoryAction, null, "a database-maintenance refusal leaves no pending start");
assert.equal(wording(d1Review.message), ERROR_MESSAGES.database_maintenance);
refuseIntegrityStart = "inventory_capacity";
for (const [mode, scope] of [["baseline", "selected"], ["verify", "selected"]]) {
  d1Review.message = null;
  probe.pages.inventory.onStart(d1Review, mode, trigger); await tick(false);
  assert.equal(wording(d1Review.message), CAPACITY_TEXT, `${mode} ${scope} capacity refusal shows the fixed guidance`);
}
const startsBefore = calls.filter(([name]) => name === "integrity-start").length;
refuseIntegrityStart = true;
probe.pages.inventory.onStart(d1Review, "baseline", trigger); await tick(false);
assert.equal(d1Task.attempts.inventoryAction, null, "a settled refusal releases the gesture for a fresh explicit start");
assert.equal(wording(d1Review.message), "Integrity work did not start. Try again when you are ready.");
refuseIntegrityStart = false;
const staleIntegritySnapshot = {task_id:d1TaskId, session_id:d1Task.snapshot.sessionId,
  session_state:"completed", session_released:true, task_kind:"inventory",
  request_id:d1RequestId, plan_request_id:null, session_kind:"inventory"};
const staleIntegrityList = defer();
let integrityListReads = 0;
globalThis.inventoryHarness.listTasks = () => ++integrityListReads === 1
  ? staleIntegrityList.promise : Promise.resolve({tasks:[taskSnapshot]});
await requestList();
delayedIntegrityStart = defer();
const heldIntegrityStart = delayedIntegrityStart;
probe.pages.inventory.onStart(d1Review, "baseline", trigger);
await tick();
assert.equal(d1Task.attempts.inventoryAction.recovery.canCheck, true);
assertSameNode(d1Task.attempts.inventoryAction.recovery, heldIntegrityStart.recovery,
  "ordinary start retains the supplied handle");
assert.equal(d1Task.attempts.inventoryAction.message, INTEGRITY_START_CHECK_SENTINEL);
heldIntegrityStart.recovery.message = INTEGRITY_START_LATER_SENTINEL;
heldIntegrityStart.notify();
assertSameNode(d1Task.attempts.inventoryAction.recovery, heldIntegrityStart.recovery,
  "later ordinary start notifications retain the original handle");
assert.equal(d1Task.attempts.inventoryAction.message, INTEGRITY_START_LATER_SENTINEL);
probe.pages.inventory.onCheckOutcome(d1Task); await tick(false);
await tick(false);
delayedIntegrityStart = null;
const pendingIntegrityRepair = defer();
globalThis.inventoryHarness.listTasks = () => pendingIntegrityRepair.promise;
staleIntegrityList.resolve({tasks:[staleIntegritySnapshot]});
await tick(false);
await tick();
assert.equal(calls.filter(([name]) => name === "integrity-start").length, startsBefore + 2,
  "the owned start attempt does not block its own first submission");
assert.equal(integrityStartChecks, 1);
assert.equal(d1Task.snapshot.sessionKind, "baseline");
assert.equal(d1Task.snapshot.sessionState, "active");
assert.equal(d1Task.snapshot.requestId, "e" + "1".padStart(31, "0"),
  "accepted ordinary integrity keeps its current request after an older task-list reply");
assert.equal(d1Task.snapshot.sessionId, "d" + "1".padStart(31, "0"));
globalThis.inventoryHarness.listTasks = originalListTasks;
const controlCount = () => calls.filter(([name]) => name === "integrity-control").length;
function holdControl(owner, action) {
  const held = delayedIntegrityControl = defer();
  probe.pages.inventory.onControl(owner.review.inventoryReview, action);
  delayedIntegrityControl = null;
  assert.deepEqual(calls.at(-1), ["integrity-control", owner.id, owner.snapshot.sessionId, action]);
  assert.equal(owner.attempts.inventoryAction.actionName, action);
  assertSameNode(owner.attempts.inventoryAction.recovery, held.recovery, "control retains its handle");
  assert.equal(owner.review.inventoryReview.message, null);
  return held;
}
const controlsBefore = controlCount();
d1Review = d1Task.review.inventoryReview;
const heldIntegrityControl = holdControl(d1Task, "pause");
const ordinaryControlAttempt = d1Task.attempts.inventoryAction;
assert.equal(reviewStatus.controlNotice(ordinaryControlAttempt), wording(INTEGRITY_CONTROL_CHECK_SENTINEL));
probe.pages.inventory.onCheckOutcome(d1Task); await tick(false);
assert.equal(integrityControlChecks, 1);
heldIntegrityControl.resolve(heldIntegrityControl.result);
await tick(false);
assert.equal(d1Task.attempts.inventoryAction.accepted, true);
probe.pages.inventory.onControl(d1Review, "pause"); await tick(false);
assert.equal(controlCount(), controlsBefore + 1, "neither Check nor another Pause resubmits");
delayedWindow = defer();
const overlayReads = calls.filter(([name]) => name === "window").length;
const activeSnapshot = {session_id:d1Task.snapshot.sessionId, session_state:"active", phase:"baseline",
  active_item:null, lifecycle_state:"pausing", session_progress:"continuation", presentation:{value:20, determinate:true,
    indeterminate:false, items_done:1, items_total:3, item_percent:null,
    throughput_bytes_per_second:null, eta_seconds:null}, terminal_result:null,
  progress_inconsistent:false, lifecycle_changes:0};
update(d1Task, d1Task.snapshot.sessionId, activeSnapshot);
assert.equal(d1Task.attempts.inventoryAction, null,
  "the authoritative pausing snapshot releases accepted receipt custody");
assert.equal(d1Review.message, null, "the live lifecycle retires the released reply with its receipt");
const retiredControlRenders = renders.length;
heldIntegrityControl.recovery.message = RETIRED_CONTROL_SENTINEL;
heldIntegrityControl.notify();
assert.equal(d1Task.attempts.inventoryAction, null, "a retired callback cannot attach to current ordinary state");
assert.equal(ordinaryControlAttempt.message, undefined);
assert.equal(renders.length, retiredControlRenders, "a retired callback cannot repaint the task");
assert.equal(controlState(d1Task), "pausing");
update(d1Task, d1Task.snapshot.sessionId,
  {...activeSnapshot, lifecycle_state:"paused",
    presentation:{...activeSnapshot.presentation, value:40, items_done:2}});
assert.equal(controlState(d1Task), "paused",
  "only the later checkpoint snapshot makes Resume available");
assert.equal(calls.filter(([name]) => name === "window").length, overlayReads + 1,
  "one live overlay read runs while a latest update queues");
const liveOverlay = {request_id:d1Task.snapshot.requestId, session_id:d1Task.snapshot.sessionId, mode:"baseline",
  location_id:d1Review.summary.location_id, revision:1, complete:false, gap:true, outcome:null, items:[]};
delayedWindow.resolve({...windowResponse(d1Review.summary.view_revision, d1Review.window.offset),
  integrity:liveOverlay});
delayedWindow = null;
await tick();
assert.equal(calls.filter(([name]) => name === "window").length, overlayReads + 2,
  "the coalesced reader performs only the latest pending overlay read");
// A committed replacement with no further item event must appear during Pause.
{
  const review = d1Task.review.inventoryReview;
  const { offset } = review.window;
  const follow = review.follow;
  const count = calls.filter(([name]) => name === "window").length;
  const priorDetail = review.detail;
  const priorNode = review.localNodeId;
  const selected = review.window.rows.find(row => row.row_id !== null && !row.is_container);
  review.localNodeId = selected.node_id;
  review.detail = {state:"current", row:selected, response:fixture.detail};
  delayedDetail = defer();
  app.watchChecksums(d1Task);
  delayedWindow = defer();
  await advanceClock(10500);
  assert.equal(calls.filter(([name]) => name === "window").length, count + 1);
  const updated = structuredClone(windowResponse(review.summary.view_revision, offset));
  const file = updated.rows.find(row => row.row_id !== null && !row.is_container);
  file.recorded_checksum = "a".repeat(32);
  file.has_baseline = true;
  file.checksum_provenance = "verify";
  delayedDetail.resolve({disposition:"unavailable", view_revision:review.summary.view_revision,
    node_id:selected.node_id, detail:null, snapshot:null});
  delayedDetail = null;
  delayedWindow.resolve(updated);
  delayedWindow = null;
  await tick(false);
  assert.equal(review.window.rows.find(row => row.row_id === file.row_id).recorded_checksum, file.recorded_checksum);
  assert.equal(review.follow, follow);
  assert.equal(review.window.offset, offset);
  assert.equal(review.detail.state, "unavailable", "the old detail cannot attest a moved row");
  review.localNodeId = priorNode;
  review.detail = priorDetail;
  app.watchChecksums(null);
  await advanceClock(10500);
  assert.equal(calls.filter(([name]) => name === "window").length, count + 1);
}
// A lifecycle change also releases a lost, checkable control outcome, and its
// messages leave with it, so none names the Check outcome the release hid.
const lostControlReview = d1Task.review.inventoryReview;
const lostControl = holdControl(d1Task, "resume");
assert.equal(d1Task.attempts.inventoryAction.recovery.canCheck, true);
update(d1Task, d1Task.snapshot.sessionId,
  {...activeSnapshot, lifecycle_state:"running", presentation:{...activeSnapshot.presentation, value:40, items_done:2}});
await tick();
assert.equal(controlState(d1Task), "running");
assert.equal(d1Task.attempts.inventoryAction, null, "the live lifecycle releases a lost control outcome");
assert.equal(lostControlReview.message, null, "the released control's request message leaves with it");
lostControl.resolve(lostControl.result);
await tick(false);
assert.equal(d1Task.attempts.inventoryAction, null, "a late reply cannot reclaim the released control");
assert.equal(lostControlReview.message, null, "a late reply cannot revive its message");

// Accepted Pause feedback ends even if Resume happened before the next read.
const roundTrip = holdControl(d1Task, "pause");
roundTrip.resolve(roundTrip.result);
await tick(false);
assert.equal(d1Task.attempts.inventoryAction.accepted, true);
update(d1Task, d1Task.snapshot.sessionId, {...activeSnapshot, lifecycle_state:"running", lifecycle_changes:2});
assert.equal(d1Task.attempts.inventoryAction, null, "the coalesced transition releases accepted feedback");

const unknown = holdControl(d1Task, "cancel");
Object.assign(unknown.recovery, {state:"fixed-unknown", canCheck:false, message:RETIRED_CONTROL_SENTINEL});
unknown.notify();
unknown.reject(new OutcomeUnavailableError("invalid Cancel response"));
await tick(false);
const control = d1Task.attempts.inventoryAction;
assert.deepEqual([control.pending, control.accepted, control.refusal], [true, false, null]);
assert.equal(reviewStatus.controlNotice(control), wording(RETIRED_CONTROL_SENTINEL));
probe.pages.inventory.onCheckOutcome(d1Task);
probe.pages.inventory.onControl(d1Task.review.inventoryReview, "cancel");
assert.deepEqual([integrityControlChecks, controlCount()], [1, controlsBefore + 4]);
complete(d1Task); await tick();
assert.equal(d1Task.attempts.inventoryAction, null);
d1Task.review.inventoryReview = {...d1Review, summary:{...d1Review.summary, request_id:d1Task.snapshot.requestId,
  view_revision:d1Review.summary.view_revision + 1, selected_file_count:3,
  selectable_file_count:3, hidden_selected_file_count:2, selection:"all"}, pending:null,
  message:null, ...reviewSlots()};
const currentD1Review = d1Task.review.inventoryReview;
probe.pages.inventory.onStart(currentD1Review, "rebaseline", trigger); await tick(false);
const evictedConfirmation = globalThis.inventoryConfirmations.at(-1).request;
d1Task.review.inventoryReview = null;
assert.equal(probe.views.get(d1Task.id).closeBlockReason?.code, "close_wait_inventory");
evictedConfirmation.onConfirm();
await tick();
assert.equal(probe.views.get(d1Task.id).closeBlockReason, null, "retired consent releases Close without a review");
assert.equal(calls.filter(([name]) => name === "integrity-start").length, startsBefore + 2);
d1Task.review.inventoryReview = currentD1Review;
probe.pages.inventory.onStart(currentD1Review, "rebaseline", trigger); await tick(false);
const confirmation = globalThis.inventoryConfirmations.at(-1).request;
assert.equal(confirmation.destructiveOperationCount, 3);
assert.match(confirmation.countDetail, /2 hidden/);
currentD1Review.summary = {...currentD1Review.summary,
  view_revision:currentD1Review.summary.view_revision + 1};
confirmation.onConfirm();
await tick();
assert.equal(calls.filter(([name]) => name === "integrity-start").length, startsBefore + 2,
  "changed revision invalidates Rebaseline consent without submitting or replaying");

async function readExecutionFact(owner, requestId, execution) {
  const pane = owner.review.workPane;
  planSummaryResponse = {task_id:owner.id, request_id:requestId, view_revision:0, highlight_revision:0,
    highlight_focus_node_id:null, search_query:"", filters:[], selection_state:"committed",
    sort_column:"path", sort_direction:"ascending", execution};
  planWindowResponse = {disposition:"current", view_revision:0, highlight_revision:0, offset:0, rows:[], execution};
  probe.select(owner.id);
  if (pane !== "plan") probe.switchPane("plan");
  await tick();
  if (pane !== "plan") { probe.switchPane(pane); await tick(); }
  planSummaryResponse = planWindowResponse = null;
}
async function attachReleasedExecutionTask(taskId, originalSessionId, currentSessionId, requestId, readFact = true) {
  inventoryOpenRequests.set(taskId, requestId);
  let owner = await listTask({task_id:taskId, session_id:originalSessionId,
    session_state:"active", session_released:false, task_kind:"sync-plan",
    request_id:requestId, plan_request_id:requestId, session_kind:"sync-execution"});
  owner.review.reviewSessionId = originalSessionId;
  owner.review.review = {summary:{task_id:taskId, request_id:requestId, highlight_focus_node_id:null}, pending:null,
    window:{execution:{session_id:originalSessionId, execution_revision:7,
      has_successful_copied_files:true,
      result:{headline:"success", disposition:"ran", recording:"ok"}}}, ...reviewSlots()};
  if (readFact) await readExecutionFact(owner, requestId, owner.review.review.window.execution);
  update(owner, originalSessionId, {
    session_id:originalSessionId, session_state:"completed", lifecycle_state:"completed",
    session_progress:null, presentation:{item_percent:null}, phase:null, active_item:null,
    terminal_result:null, last_settled_operation_id:"a".repeat(32), last_settled_integrity_item_id:null});
  owner.review.review.follow = {enabled:false, eligible:false, hasTarget:true, reads:slot("follow")};
  const originalPresentation = owner.snapshot.executionPresentation;
  owner.review.inventoryReview = {...currentD1Review,
    summary:{...currentD1Review.summary, task_id:taskId, request_id:requestId,
      selected_file_count:1, selectable_file_count:3, hidden_selected_file_count:0,
      selection:"partial"}, pending:null, message:null, ...reviewSlots()};
  owner = await listTask({task_id:taskId, session_id:currentSessionId, execution_session_id:originalSessionId,
    session_state:"completed", session_released:true, task_kind:"sync-plan",
    request_id:requestId, plan_request_id:requestId, session_kind:"inventory"});
  assertSameNode(owner.snapshot.executionPresentation, originalPresentation,
    "an auxiliary session preserves the original terminal execution cursor");
  owner.review.inventoryReviewSessionId = currentSessionId;
  owner.review.inventoryViewUnconfirmed = false;
  return owner;
}

const copiedTask = await attachReleasedExecutionTask("task-" + "1".repeat(32),
  "2".repeat(32), "3".repeat(32), "4".repeat(32), false);
probe.select(copiedTask.id);
assert.equal(copiedTask.review.review.follow.hasTarget, true);
probe.switchPane("verify");
assert.equal(copiedTask.review.review.follow.hasTarget, false, "an auxiliary Verify pane has no original linked target");
probe.switchPane("plan");
assert.equal(copiedTask.review.review.follow.hasTarget, true, "returning to Plan restores its retained operation target");
probe.switchPane("verify"); await tick();
let copiedReview = copiedTask.review.inventoryReview;
const copiedExecution = {session_id:copiedTask.snapshot.executionSessionId, execution_revision:7,
  has_successful_copied_files:true, result:{headline:"success", disposition:"ran", recording:"ok"}};
// A run re-listed before its Plan read has no reported copies yet.
assert.equal(copiedTask.snapshot.originalExecutionFact, null);
const unreadCopiesBase = calls.filter(([name]) => name === "integrity-start").length;
probe.pages.inventory.onCopiedStart(copiedReview); await tick(false);
assert.equal(calls.filter(([name]) => name === "integrity-start").length, unreadCopiesBase,
  "an unread original execution offers no copied scope");
await readExecutionFact(copiedTask, copiedTask.snapshot.planRequestId, copiedExecution);
await readExecutionFact(copiedTask, copiedTask.snapshot.planRequestId,
  {...copiedExecution, execution_revision:8, has_successful_copied_files:false});
const knownEmptyBase = calls.filter(([name]) => name === "integrity-start").length;
copiedReview = copiedTask.review.inventoryReview;
probe.pages.inventory.onCopiedStart(copiedReview); await tick(false);
assert.equal(calls.filter(([name]) => name === "integrity-start").length, knownEmptyBase,
  "a known-empty original execution does not allocate a new start command");
await readExecutionFact(copiedTask, copiedTask.snapshot.planRequestId, copiedExecution);
await readExecutionFact(copiedTask, "foreign-plan",
  {...copiedExecution, execution_revision:9});
await readExecutionFact(copiedTask, copiedTask.snapshot.planRequestId,
  {...copiedExecution, session_id:"foreign-execution", execution_revision:9});
assert.equal(copiedTask.snapshot.originalExecutionFact.execution.has_successful_copied_files, false,
  "older or foreign facts cannot re-enable a known-empty action");
await readExecutionFact(copiedTask, copiedTask.snapshot.planRequestId,
  {...copiedExecution, execution_revision:9, has_successful_copied_files:null});
copiedReview = copiedTask.review.inventoryReview;
copiedReview.summary = {...copiedReview.summary, selected_file_count:0, hidden_selected_file_count:0};
const retainedOriginal = copiedTask.snapshot.originalExecutionFact;
const copiedStartBase = calls.filter(([name]) => name === "integrity-start").length;
delayedIntegrityStart = defer();
probe.pages.inventory.onCopiedStart(copiedReview);
await tick();
probe.pages.inventory.onCopiedStart(copiedReview); await tick(false);
probe.switchPane("plan");
delayedIntegrityStart.resolve(taskSnapshot);
await tick(false); delayedIntegrityStart = null;
assert.equal(calls.filter(([name]) => name === "integrity-start").length, copiedStartBase + 1,
  "unknown copied truth preserves server admission and a double gesture starts one command");
assert.deepEqual(calls.findLast(([name]) => name === "integrity-start").slice(5), ["verify", false, "copied"]);
assert.equal(copiedTask.snapshot.sessionKind, "verify");
assert.equal(copiedTask.snapshot.originalExecutionFact, retainedOriginal);
assert.equal(drains.at(-1)[1], copiedTask.snapshot.sessionId,
  "ordinary copied session is adopted after returning to Plan");
probe.switchPane("verify");
const recordControl = holdControl(copiedTask, "pause");
assert.equal(controlCount(), controlsBefore + 5);
update(copiedTask, copiedTask.snapshot.sessionId,
  {session_id:copiedTask.snapshot.sessionId, session_state:"canceled", lifecycle_state:"canceled", session_progress:null,
    phase:"verify", active_item:null, gap_first_missed_seq:null, terminal_result:null, progress_inconsistent:false,
    presentation:{value:40, determinate:true, indeterminate:false, item_percent:null}});
assert.equal(copiedTask.attempts.inventoryAction, null, "the session record releases the control");
assert.equal(copiedTask.review.inventoryReview.message, null, "the session record retires the control's stale request");
recordControl.resolve(recordControl.result);
await tick(false);
assert.equal(copiedTask.review.inventoryReview.message, null, "a late reply after the record cannot revive it");
release(copiedTask, copiedTask.snapshot.sessionId); await tick();
copiedTask.review.inventoryReview.summary = {...copiedTask.review.inventoryReview.summary,
  selected_file_count:0, hidden_selected_file_count:0};
copiedTask.review.inventoryReview.summary = {...copiedTask.review.inventoryReview.summary, request_id:copiedTask.snapshot.requestId};
const selectedStartBase = calls.filter(([name]) => name === "integrity-start").length;
probe.pages.inventory.onStart(copiedTask.review.inventoryReview, "verify", trigger); await tick(false);
assert.equal(calls.filter(([name]) => name === "integrity-start").length, selectedStartBase,
  "ordinary selected scope still requires selected files");
copiedTask.review.inventoryReview.summary = {...copiedTask.review.inventoryReview.summary, selected_file_count:1};
probe.pages.inventory.onStart(copiedTask.review.inventoryReview, "verify", trigger); await tick(false);
assert.equal(calls.findLast(([name]) => name === "integrity-start").at(-1), "selected");

for (const mode of ["baseline", "rebaseline"]) {
  complete(copiedTask); await tick();
  copiedTask.review.inventoryReview.summary = {...copiedTask.review.inventoryReview.summary,
    request_id:copiedTask.snapshot.requestId, selected_file_count:1};
  probe.pages.inventory.onStart(copiedTask.review.inventoryReview, mode, trigger); await tick(false);
  if (mode === "rebaseline") {
    const confirmation = globalThis.inventoryConfirmations.at(-1).request;
    assert.equal(confirmation.destructiveOperationCount, 1);
    confirmation.onConfirm();
    await tick();
  }
  const started = calls.findLast(([name]) => name === "integrity-start");
  assert.ok(started.includes(mode), `${mode} is admitted on a linked Verify page`);
  assert.equal(started.at(-1), "selected", `${mode} does not inherit copied scope`);
}

// Auxiliary scans supersede current evidence without changing execution truth.
const cacheOwner = await attachReleasedExecutionTask("task-" + "5".repeat(32),
  "6".repeat(32), "7".repeat(32), "8".repeat(32));
let cacheReview = cacheOwner.review.review;
const cacheRow = {node_id:"cached-node", operation_id:"9".repeat(32)};
Object.assign(cacheReview, {scrollTop:512 * 24, follow:{enabled:false, sentinel:true}, localNodeId:cacheRow.node_id,
  planDetail:{nodeId:cacheRow.node_id, action:cacheReview.action.token, viewRevision:0}, executionDetail:null});
Object.assign(cacheReview.summary, {view_revision:0, highlight_revision:0,
  highlight_focus_node_id:cacheRow.node_id, selection_revision:7});
Object.assign(cacheReview.window, {offset:512, rows:[cacheRow], disposition:"current",
  view_revision:0, highlight_revision:0});
const cacheSummary = cacheReview.summary, cacheFollow = cacheReview.follow;
const cacheFact = cacheOwner.snapshot.originalExecutionFact;
const priorPlanWindow = globalThis.inventoryHarness.getPlanWindow;
const staleDetail = defer(), freshWindow = defer();
let evidenceReads = 0;
globalThis.inventoryHarness.getExecutionDetail = () => ++evidenceReads === 1
  ? staleDetail.promise : Promise.resolve({disposition:"current", evidence:{state:"superseded", content:null}});
globalThis.inventoryHarness.getPlanWindow = (...args) => {
  calls.push(["plan-window", ...args]); return freshWindow.promise;
};
planSummaryResponse = cacheSummary;
probe.pages.plan.onExecutionDetail(cacheReview, cacheRow);
const beforeVisibleRelease = calls.length;
release(cacheOwner, cacheOwner.snapshot.sessionId);
assert.equal(cacheReview.executionDetail, null, "scan release retires pending evidence detail");
staleDetail.resolve({disposition:"current", evidence:{state:"recorded-copy", content:{digest:"old"}}});
await tick(false);
assert.equal(cacheReview.executionDetail, null, "a retired response cannot reinstall the old digest");
freshWindow.resolve({...cacheReview.window}); await tick();
cacheReview = cacheOwner.review.review;
assert.deepEqual(calls.slice(beforeVisibleRelease), [
  ["plan-open", cacheOwner.id], ["plan-window", cacheOwner.id, 0, 512, 256],
], "visible Plan refreshes its original window once");
assert.equal(cacheReview.executionDetail.response.evidence.state, "superseded");
assert.equal(cacheReview.summary, cacheSummary);
assert.equal(cacheReview.follow.enabled, cacheFollow.enabled);
assert.equal(cacheReview.scrollTop, 512 * 24);
assert.equal(cacheOwner.snapshot.originalExecutionFact, cacheFact);
globalThis.inventoryHarness.getPlanWindow = priorPlanWindow;
planWindowResponse = {...cacheReview.window};
for (const kind of ["inventory", "verify"]) {
  probe.switchPane("verify"); await tick();
  await listTask({...taskSnapshot, session_id:(kind === "inventory" ? "91" : "92").repeat(16),
    session_kind:kind, session_released:false});
  const beforeRelease = calls.length;
  release(cacheOwner, cacheOwner.snapshot.sessionId);
  assert.equal(cacheOwner.review.executionWindowDirty, true);
  assert.equal(cacheReview.executionDetail, null);
  await tick();
  assert.deepEqual(calls.slice(beforeRelease).map(([name]) => name), ["open", "window"],
    "release refreshes only the visible Inventory");
  const beforeReturn = calls.length;
  const priorEvidenceReads = evidenceReads;
  probe.switchPane("plan"); await tick();
  cacheReview = cacheOwner.review.review;
  assert.deepEqual(calls.slice(beforeReturn), [
    ["plan-open", cacheOwner.id], ["plan-window", cacheOwner.id, 0, 512, 256],
  ], "return to Plan rereads executed rows only");
  assert.equal(evidenceReads, priorEvidenceReads + 1, "the focused row rereads current evidence");
  assert.equal(cacheOwner.review.executionWindowDirty, false);
  assert.equal(cacheReview.executionDetail.response.evidence.state, "superseded");
  assert.equal(cacheReview.window.offset, 512);
  assert.equal(cacheReview.summary, cacheSummary);
  assert.equal(cacheReview.follow.enabled, cacheFollow.enabled);
  assert.equal(cacheReview.scrollTop, 512 * 24);
  assert.equal(cacheOwner.snapshot.originalExecutionFact, cacheFact);
}
planSummaryResponse = planWindowResponse = null;
// An older Plan or execution detail read that resolves after a newer read of
// the same row replaced its detail neither changes the review nor repaints it:
// the detail object's identity is that guard.
{
const planReplies = [], evidenceReplies = [];
const priorPlanDetail = globalThis.inventoryHarness.getPlanDetail;
const priorEvidence = globalThis.inventoryHarness.getExecutionDetail;
globalThis.inventoryHarness.getPlanDetail = () => { const held = defer(); planReplies.push(held); return held.promise; };
globalThis.inventoryHarness.getExecutionDetail = () => { const held = defer(); evidenceReplies.push(held); return held.promise; };
const reloadBefore = cacheReview.reload;
const olderPlan = app.readPlanDetail(cacheReview, cacheRow);
probe.pages.plan.onExecutionDetail(cacheReview, cacheRow);
const newerPlan = app.readPlanDetail(cacheReview, cacheRow);
probe.pages.plan.onExecutionDetail(cacheReview, cacheRow);
const newerPlanDetail = cacheReview.planDetail, newerEvidenceDetail = cacheReview.executionDetail;
assert.deepEqual([planReplies.length, evidenceReplies.length], [2, 2], "each detail read reaches the host");
const rendersBefore = renders.length;
planReplies[0].resolve({disposition:"conflict"}); await olderPlan;
evidenceReplies[0].resolve({disposition:"conflict"}); await tick(false);
assert.equal(renders.length, rendersBefore, "an overtaken detail read does not repaint");
assert.equal(cacheReview.reload, reloadBefore, "an overtaken Plan detail read asks for no reload");
assert.ok(cacheReview.planDetail === newerPlanDetail && newerPlanDetail.state === "loading",
  "an overtaken Plan detail read leaves the newer detail");
assert.ok(cacheReview.executionDetail === newerEvidenceDetail, "an overtaken execution detail read retires no newer detail");
assert.equal(cacheOwner.review.executionWindowDirty, false, "an overtaken execution detail read marks no window dirty");
planReplies[1].resolve({disposition:"current", view_revision:cacheReview.summary.view_revision}); await newerPlan;
evidenceReplies[1].resolve({disposition:"current", evidence:{state:"superseded", content:null}}); await tick(false);
assert.deepEqual([newerPlanDetail.state, newerEvidenceDetail.state], ["current", "current"]);
globalThis.inventoryHarness.getPlanDetail = priorPlanDetail;
globalThis.inventoryHarness.getExecutionDetail = priorEvidence;
}
// The real Inventory app queue shares mutation custody and read admission with scrolling.
const alignedId = "task-0123456789abcdef0123456789abcdef";
const alignedTask = await listTask({task_id:alignedId, session_id:"0".repeat(32),
  session_state:"completed", session_released:true, task_kind:"inventory",
  request_id:fixture.views.maximum.summary.request_id, plan_request_id:null, session_kind:"inventory"});
probe.select(alignedId); await tick();
const completeRows = [...new Map([...fixture.views.maximum.window.rows, ...fixture.views.middle.window.rows]
  .map(row => [row.visible_index, row])).values()];
const endpoint = index => completeRows.find(row => row.visible_index === index).node_id;
let authoritativeHighlight = {...fixture.views.maximum.summary, task_id:alignedId,
  highlight_anchor_node_id:endpoint(250), highlight_focus_node_id:endpoint(250),
  highlight_focus_visible_index:250, highlighted_count:1};
const alignedWindow = (offset, summary = authoritativeHighlight) => ({...fixture.views.maximum.window,
  view_revision:summary.view_revision, highlight_revision:summary.highlight_revision, offset,
  rows:completeRows.filter(row => row.visible_index >= offset && row.visible_index < offset + 256)
    .map(row => ({...row, highlighted:row.node_id === summary.highlight_focus_node_id}))});
const alignedReview = bindReview(alignedTask, {summary:authoritativeHighlight, window:alignedWindow(0), message:null,
  stagedRevision:authoritativeHighlight.highlight_revision, localNodeId:endpoint(250),
  queuedSearchQuery:null, ...reviewSlots(), detailRead:slot("inventory-detail"), detail:null,
  scrollTop:250*24, highlightQueue:Promise.resolve()});
alignedTask.review.inventoryReview = alignedReview;
assert.equal(alignedTask.review.inventoryLoading, false, "the highlight fixture starts with a released published view");
const rowMutations = [], rowReads = [], rangeSelections = [];
let heldHighlight = null, heldOverlay = null;
globalThis.inventoryHarness.openInventoryView = () => Promise.resolve(authoritativeHighlight);
globalThis.inventoryHarness.getInventoryWindow = (taskId, revision, offset, limit) => {
  rowReads.push({taskId, revision, offset, limit});
  if (heldOverlay !== null) {
    const held = heldOverlay;
    heldOverlay = null;
    return held.promise;
  }
  return Promise.resolve(alignedWindow(offset));
};
globalThis.inventoryHarness.mutateInventoryHighlight = (taskId, view, highlight, gesture, nodeId, delayed) => {
  rowMutations.push({taskId, view, highlight, gesture, nodeId, delayed});
  const index = completeRows.find(row => row.node_id === nodeId).visible_index;
  authoritativeHighlight = {...authoritativeHighlight, highlight_revision:highlight+1,
    highlight_focus_node_id:endpoint(index), highlight_focus_visible_index:index,
    highlight_anchor_node_id:gesture === "replace" ? endpoint(index) : authoritativeHighlight.highlight_anchor_node_id};
  if (heldHighlight !== null) {
    heldHighlight.receipt = authoritativeHighlight;
    return heldHighlight.promise;
  }
  return Promise.resolve(authoritativeHighlight);
};
globalThis.inventoryHarness.setInventoryHighlightedSelection = (taskId, requestId, revision, highlight, selected) => {
  rangeSelections.push({taskId, requestId, revision, highlight, selected});
  return Promise.resolve({...authoritativeHighlight, disposition:highlight === authoritativeHighlight.highlight_revision
    ? "current" : "conflict"});
};
function highlight(review, ...gesture) {
  probe.pages.inventory.onHighlight(review, ...gesture);
  return review.highlightQueue;
}
// A held Shift+Down extends the range from the pending target, or its painted focus.
const extendDown = (review, nodeAt = index => completeRows.find(row => row.visible_index === index)?.node_id ?? null) => {
  const from = probe.pages.inventory.onTravelTarget(review) ?? review.summary.highlight_focus_visible_index;
  return highlight(review, "extend", nodeAt(from + 1), true, from + 1, from);
};
heldHighlight = defer();
let highlightWork = extendDown(alignedReview);
await tick();
assert.equal(rowMutations.length, 1);
for (let i=0; i<20; i+=1) extendDown(alignedReview);
const firstReceipt = heldHighlight.receipt;
heldHighlight.resolve(firstReceipt); heldHighlight = null;
await highlightWork;
assert.equal(rowMutations.length, 2, "held repeated arrows submit only the final endpoint after the admitted step");
assert.equal(rowMutations[1].gesture, "extend");
assert.equal(rowMutations[1].nodeId, endpoint(271));
assert.equal(alignedReview.summary.highlight_focus_visible_index, 271);
assert.equal(alignedReview.window.offset, 239, "off-window highlight retains 32 leading rows");
assert.ok(rowReads.every(read => read.limit === 256));
await tick();
assert.equal(alignedReview.detail?.row.node_id, endpoint(271),
  "accepted off-window keyboard highlight reads the focused item details");

heldHighlight = defer();
highlightWork = extendDown(alignedReview);
await tick();
probe.pages.inventory.onInterrupt(alignedReview); // The renderer's Tab boundary.
const interruptedReceipt = heldHighlight.receipt;
heldHighlight.resolve(interruptedReceipt); heldHighlight = null;
await highlightWork;
assert.equal(alignedReview.summary.highlight_revision, 2, "retired keyboard receipt cannot paint");
assert.equal(alignedReview.highlightReceipt.highlight_revision, 3, "admitted mutation retains custody");
assert.equal(alignedReview.keyboardRevealWindow, null);
const reconciled = await probe.pages.inventory.onWindow(alignedReview, 239);
assert.equal(alignedReview.summary.highlight_revision, 2, "an uncommitted page cannot change checkbox scope");
Object.assign(alignedReview, reconciled);
assert.equal(alignedReview.summary.highlight_revision, 3, "fresh scroll reconciles the retained receipt");
assert.equal(alignedReview.keyboardRevealWindow, null, "receipt reconciliation cannot reclaim keyboard focus");
assert.notEqual(alignedReview.stagedRevision, interruptedReceipt.highlight_revision,
  "reconciliation cannot stage a retired range");
highlight(alignedReview, "clear", null);
await highlight(alignedReview, "toggle", endpoint(272));

heldHighlight = defer();
highlightWork = extendDown(alignedReview);
await tick();
const selectedAt = alignedReview.summary.highlight_revision;
probe.pages.inventory.onHighlightedSelect(alignedReview, true);
heldHighlight.resolve(heldHighlight.receipt); heldHighlight = null;
await highlightWork; await tick(false);
assert.equal(rangeSelections.at(-1).highlight, selectedAt, "range checkbox retains its displayed highlight revision");
assert.equal(alignedReview.summary.selected_file_count, 0);
assert.match(wording(alignedReview.message), /Highlight the intended items again/);

await listTask({...taskSnapshot, session_id:"ba".repeat(16), session_kind:"verify", session_state:"active", session_released:false});
retained.push(taskSnapshot);
alignedTask.review.inventoryReview = alignedReview;
alignedTask.review.inventoryReviewSessionId = taskSnapshot.session_id;
alignedTask.review.inventoryViewUnconfirmed = false;
const staleOverlay = alignedWindow(239);
heldOverlay = defer();
const overlayReceipt = heldOverlay;
const overlayWork = app.refreshInventoryOverlay(alignedTask);
await tick();
highlight(alignedReview, "clear", null);
await highlight(alignedReview, "toggle", endpoint(279));
overlayReceipt.resolve(staleOverlay);
await overlayWork;
assert.equal(alignedReview.window.highlight_revision, authoritativeHighlight.highlight_revision,
  "a held live-overlay response cannot overwrite newer highlight flags");
assert.equal(alignedReview.window.rows.find(row => row.node_id === endpoint(279)).highlighted, true);
assert.equal(alignedReview.keyboardRevealWindow, null);
alignedReview.window = alignedWindow(0);
heldOverlay = defer();
const oldOffsetReceipt = heldOverlay;
const oldOffsetWork = app.refreshInventoryOverlay(alignedTask);
await tick();
Object.assign(alignedReview, await probe.pages.inventory.onWindow(alignedReview, 239));
oldOffsetReceipt.resolve(alignedWindow(0));
await oldOffsetWork;
assert.equal(alignedReview.window.offset, 239, "a held overlay cannot roll the foreground viewport back");
assert.equal(rowReads.at(-1).offset, 239, "the only dirty update is reread at the current foreground offset");

// A viewport cancellation during a held overlay read leaves that read
// unconfirmed: the overlay rereads it.
heldOverlay = defer();
const cancelledViewportReceipt = heldOverlay;
const cancelledViewportReads = rowReads.length;
const cancelledViewportWork = app.refreshInventoryOverlay(alignedTask);
await tick();
probe.pages.inventory.onWindowCancelled(alignedReview);
cancelledViewportReceipt.resolve(alignedWindow(239));
await cancelledViewportWork;
await tick();
assert.ok(rowReads.length > cancelledViewportReads + 1, "the cancelled overlay read is reread");

heldOverlay = defer();
const finalOverlayReceipt = heldOverlay;
const finalOverlaySnapshot = alignedWindow(239);
const finalOverlayWork = app.refreshInventoryOverlay(alignedTask);
await tick();
heldHighlight = defer();
highlightWork = extendDown(alignedReview);
await tick();
probe.pages.inventory.onInterrupt(alignedReview);
finalOverlayReceipt.resolve(finalOverlaySnapshot);
await finalOverlayWork;
const readsWhileHeld = rowReads.length;
heldHighlight.resolve(heldHighlight.receipt); heldHighlight = null;
await highlightWork; await tick();
assert.ok(rowReads.length > readsWhileHeld, "a final dirty overlay waits for admitted foreground mutation settlement");
assert.equal(alignedReview.window.highlight_revision, authoritativeHighlight.highlight_revision);
assert.equal(alignedReview.keyboardRevealWindow, null, "deferred live refresh cannot revive interrupted keyboard reveal");

// An independently invalidated result read remains needed even when its window
// or detail rejects after the foreground reader has already settled.
let overlayFactRevision = 0;
const overlayFacts = () => ({request_id:alignedTask.snapshot.requestId, session_id:alignedTask.snapshot.sessionId,
  mode:"verify", location_id:alignedReview.summary.location_id, revision:overlayFactRevision,
  complete:true, gap:false, outcome:"completed", items:[]});
const resultWindow = offset => ({...alignedWindow(offset), integrity:overlayFacts()});
let rejectedWindow = null, rejectedDetail = null, failNextWindow = false;
globalThis.inventoryHarness.getInventoryWindow = (taskId, revision, offset, limit, anchor) => {
  rowReads.push({taskId, revision, offset, limit});
  if (rejectedWindow !== null) {
    const held = rejectedWindow; rejectedWindow = null; return held.promise;
  }
  if (failNextWindow) {
    failNextWindow = false; return Promise.reject(new Error("result read unavailable"));
  }
  return Promise.resolve({...resultWindow(offset), anchor_node_id:anchor,
    anchor_visible_index:completeRows.find(row => row.node_id === anchor)?.visible_index ?? null});
};
globalThis.inventoryHarness.getInventoryDetail = (taskId, revision, nodeId) => {
  if (rejectedDetail !== null) {
    const held = rejectedDetail; rejectedDetail = null; return held.promise;
  }
  return Promise.resolve({...fixture.detail, node_id:nodeId, view_revision:revision, integrity:overlayFacts()});
};
for (const [kind, failReread] of [["window", false], ["detail", false], ["window", true]]) {
  const failedRead = defer();
  if (kind === "window") rejectedWindow = failedRead;
  else {
    rejectedDetail = failedRead;
    alignedReview.detail = {row:alignedReview.window.rows.find(row => row.row_id !== null),
      state:"current", response:fixture.detail};
  }
  const rejectedWork = app.refreshInventoryOverlay(alignedTask);
  await tick();
  Object.assign(alignedReview, await probe.pages.inventory.onWindow(alignedReview, 239));
  const settledReads = rowReads.length;
  overlayFactRevision += 1;
  failNextWindow = failReread;
  failedRead.reject(new Error(`${kind} overlay unavailable`));
  await rejectedWork; await tick();
  assert.equal(rowReads.length, settledReads + 1,
    `${kind}: rejected overlay retains exactly one independently invalidated result demand`);
  assert.equal(alignedReview.window.offset, 239);
  if (!failReread) {
    assert.equal(alignedReview.window.integrity.revision, overlayFactRevision,
      `${kind}: the final result is reread without another drain update`);
    if (kind === "detail") assert.equal(alignedReview.detail.response.integrity.revision, overlayFactRevision);
  }
  assert.equal(alignedTask.review.inventoryOverlayRunning, false);
  assert.equal(alignedReview.keyboardRevealWindow, null);
  await tick();
  assert.equal(rowReads.length, settledReads + 1, "failure of the fresh reread cannot start error polling");
  alignedReview.detail = null;
}

rejectedWindow = defer();
const uninvalidatedRead = rejectedWindow;
const uninvalidatedWork = app.refreshInventoryOverlay(alignedTask);
await tick();
const uninvalidatedReads = rowReads.length;
uninvalidatedRead.reject(new Error("uninvalidated overlay unavailable"));
await uninvalidatedWork; await tick();
assert.equal(rowReads.length, uninvalidatedReads, "transport failure alone admits no automatic reread");

rejectedWindow = defer();
const retiredOverlayRead = rejectedWindow;
const retiredOverlayWork = app.refreshInventoryOverlay(alignedTask);
await tick();
Object.assign(alignedReview, await probe.pages.inventory.onWindow(alignedReview, 239));
const retiredOverlayReads = rowReads.length;
const retiredOverlayRevision = alignedReview.window.integrity.revision;
alignedReview.activeNodeId = alignedReview.localNodeId;
probe.settings();
retiredOverlayRead.reject(new Error("retired overlay unavailable"));
await retiredOverlayWork; await tick();
assert.equal(rowReads.length, retiredOverlayReads, "no overlay read starts while Settings is open");
assert.equal(alignedReview.window.integrity.revision, retiredOverlayRevision);

overlayFactRevision += 1;
probe.select(alignedId); await tick();
assert.deepEqual(rowReads.slice(retiredOverlayReads).map(read => read.limit), [256, 1],
  "return rereads the overlay and looks up the off-window focus");
assert.equal(alignedTask.review.inventoryReview.window.integrity.revision, overlayFactRevision);

// A renderer interruption can retire paint while the admitted highlight still
// changes the server. Navigation must reconcile both known and lost receipts.
for (const outcome of ["receipt", "lost"]) {
  const interruptedReview = alignedTask.review.inventoryReview;
  highlight(interruptedReview, "clear", null);
  heldHighlight = defer();
  const interruptedMutation = heldHighlight;
  const interruptedWork = highlight(interruptedReview, "toggle", endpoint(261));
  await tick();
  const mutationCount = rowMutations.length;
  probe.pages.inventory.onInterrupt(interruptedReview);
  heldHighlight = null;
  if (outcome === "receipt") interruptedMutation.resolve(interruptedMutation.receipt);
  else interruptedMutation.reject(new Error("interrupted highlight response unavailable"));
  await interruptedWork;
  assert.notEqual(interruptedReview.summary.highlight_revision, authoritativeHighlight.highlight_revision);
  const searchResponse = defer();
  let searchCommands = 0;
  const previousUpdate = globalThis.inventoryHarness.updateInventoryView;
  const previousList = globalThis.inventoryHarness.listTasks;
  globalThis.inventoryHarness.updateInventoryView = (taskId, revision, gesture) => {
    searchCommands += 1;
    authoritativeHighlight = {...authoritativeHighlight, view_revision:revision + 1,
      search_query:gesture.searchQuery};
    return searchCommands === 1 ? searchResponse.promise : Promise.resolve(authoritativeHighlight);
  };
  globalThis.inventoryHarness.listTasks = () => Promise.resolve({tasks:[{
    task_id:alignedId, session_id:alignedTask.snapshot.sessionId, session_state:alignedTask.snapshot.sessionState,
    session_released:alignedTask.snapshot.sessionReleased, task_kind:alignedTask.snapshot.taskKind,
    request_id:alignedTask.snapshot.requestId, plan_request_id:null, session_kind:alignedTask.snapshot.sessionKind,
  }]});
  probe.pages.inventory.onViewChange(interruptedReview, {searchQuery:"first"});
  await tick();
  probe.pages.inventory.onViewChange(interruptedReview, {searchQuery:"latest"}); await tick(false);
  await requestList();
  assertSameNode(alignedTask.review.inventoryReview, interruptedReview,
    `${outcome}: pending foreground custody does not depend on a confirmed cache`);
  assert.equal(interruptedReview.queuedSearchQuery, "latest");
  searchResponse.resolve(authoritativeHighlight); await tick();
  assert.equal(interruptedReview.summary.search_query, "latest");
  assert.equal(searchCommands, 2, "the latest queued query receives exactly its own command");
  globalThis.inventoryHarness.updateInventoryView = previousUpdate;
  globalThis.inventoryHarness.listTasks = previousList;
  probe.settings(); probe.select(alignedId); await tick();
  assert.notEqual(alignedTask.review.inventoryReview, interruptedReview,
    `${outcome}: navigation replaces unresolved highlight presentation`);
  assert.equal(alignedTask.review.inventoryReview.summary.highlight_revision, authoritativeHighlight.highlight_revision);
  assert.equal(rowMutations.length, mutationCount, "freshness recovery observes without another highlight mutation");
}
authoritativeHighlight = {...authoritativeHighlight,
  view_revision:fixture.views.maximum.summary.view_revision, search_query:""};

// Refresh starts directly; it no longer forfeits a copied-file opportunity.
const refreshOwner = await attachReleasedExecutionTask("task-" + "9".repeat(32),
  "a".repeat(32), "b".repeat(32), "c".repeat(32));
probe.select(refreshOwner.id); probe.switchPane("verify"); await tick();
const refreshCount = calls.filter(([name]) => name === "refresh").length;
const confirmationCount = globalThis.inventoryConfirmations.length;
refuseRefresh = true;
probe.pages.inventory.onRefresh(refreshOwner.review.inventoryReview, null); await tick(false);
assert.equal(calls.filter(([name]) => name === "refresh").length, refreshCount + 1);
assert.equal(globalThis.inventoryConfirmations.length, confirmationCount);
refuseRefresh = false;

// Ordinary Inventory Follow uses the current session and C's one read job, including pane/loading reentry.
const followTask = await attachReleasedExecutionTask("task-" + "d".repeat(32),
  "e".repeat(32), "f".repeat(32), "a".repeat(32));
probe.select(followTask.id); await tick();
await listTask({task_id:followTask.id, session_id:"b".repeat(32), request_id:"c".repeat(32),
  plan_request_id:followTask.snapshot.planRequestId, execution_session_id:followTask.snapshot.executionSessionId,
  task_kind:"sync-plan", session_kind:"verify",
  session_state:"active", session_released:false});
followTask.review.inventoryReview = {...currentD1Review, detail:null, pending:null, ...reviewSlots(),
  summary:{...fixture.views.maximum.summary, task_id:followTask.id, request_id:followTask.snapshot.requestId},
  window:fixture.views.maximum.window, follow:null};
followTask.review.inventoryReviewSessionId = followTask.snapshot.sessionId;
followTask.review.inventoryViewUnconfirmed = false;
globalThis.inventoryHarness.openInventoryView = () => delayedOpen?.promise
  ?? Promise.resolve(followTask.review.inventoryReview.summary);
const followAnchors = [], followWindows = [];
let heldFollowWindow = null;
let heldFollowAnchor = defer();
globalThis.inventoryHarness.getInventoryItemAnchor = (taskId, sessionId, revision, itemId) => {
  followAnchors.push({taskId, sessionId, revision, itemId});
  return heldFollowAnchor?.promise ?? Promise.resolve({disposition:"current", view_revision:revision,
    node_id:real.node_id, index:itemId.endsWith(":1") ? 40 : 300});
};
const followWindow = (revision, offset) => ({...fixture.views.maximum.window,
  integrity:followTask.snapshot.sessionReleased ? {session_id:followTask.snapshot.sessionId,
    request_id:followTask.snapshot.requestId, location_id:followTask.review.inventoryReview.summary.location_id,
    mode:"verify", revision:1, complete:true, gap:false, outcome:"completed", items:[]} : null,
  view_revision:revision, highlight_revision:followTask.review.inventoryReview.summary.highlight_revision,
  offset, rows:fixture.views.maximum.window.rows.slice(0, Math.min(256, fixture.views.maximum.window.total - offset))
    .map((row, index) => ({...row, visible_index:offset + index}))});
globalThis.inventoryHarness.getInventoryWindow = (taskId, revision, offset) => {
  followWindows.push(offset);
  return heldFollowWindow?.offset === offset ? heldFollowWindow.promise : Promise.resolve(followWindow(revision, offset));
};
const followSnapshot = (itemId, itemType = "integrity", settledId = null) => ({session_id:followTask.snapshot.sessionId,
  session_state:"active", lifecycle_state:"running", session_progress:"continuation", phase:"verify",
  active_item:itemId === null ? null : {item_id:itemId, item_type:itemType},
  last_settled_integrity_item_id:settledId, presentation:{item_percent:itemId === null ? null : 10}});
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:1"));
assert.equal(followAnchors.length, 0, "a hidden Inventory pane launches no Follow read");
probe.switchPane("verify"); await tick();
assert.equal(followAnchors.length, 1, "pane return resolves the last current active item without another event");
const oldFollow = heldFollowAnchor;
for (let index = 20; index > 1; index -= 1) {
  update(followTask, followTask.snapshot.sessionId, followSnapshot(null, "integrity", `1:${index}`));
}
assert.equal(followAnchors.length, 1, "fast ordinary outcomes keep one automatic read in flight");
await tick();
heldFollowAnchor = null;
oldFollow.resolve({disposition:"current", view_revision:followTask.review.inventoryReview.summary.view_revision,
  node_id:real.node_id, index:40});
await tick(); await tick();
assert.equal(followAnchors.length, 1, "a busy tick leaves no Follow read queued");
assert.ok(!followWindows.includes(36), "a superseded automatic anchor cannot request its window");
assert.equal(followTask.snapshot.progressPresentation.lastSettledIntegrityItemId, "1:2");
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:2"));
await tick();
assert.equal(followAnchors.length, 2);
assert.deepEqual(followAnchors.map(value => value.itemId), ["1:1", "1:2"]);
assert.ok(followWindows.includes(296), "Follow requests four rows of context before the target");
let followReview = followTask.review.inventoryReview;
assert.equal(followReview.follow.anchorIndex, 300, "context offset never replaces the target index");
followReview.window = followWindow(followReview.summary.view_revision, 300);
const beforeContextGo = followWindows.length;
probe.pages.inventory.onNavigateCurrent(followReview, false); await tick();
assert.ok(followWindows.length > beforeContextGo,
  "a cached target at the loaded boundary fetches its missing leading context");
assert.ok(followWindows.slice(beforeContextGo).every(offset => offset === 296),
  "the explicit read and any pending background refresh use the context window");
assert.equal(followReview.follow.scrollOffset, 296);
assert.equal(followReview.follow.scrollExplicit, true, "Go's context read writes explicitly");
assert.equal(followAnchors.length, 2, "cached target context needs no second anchor lookup");
followReview.follow.scrollOffset = null;
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:2"));
await tick();
assert.equal(followAnchors.length, 2, "same loaded target progress does not resolve again");
assert.equal(followReview.follow.scrollOffset, null, "same target progress does not reposition");

heldFollowAnchor = defer();
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:1", "integrity", "1:2"));
await tick();
const beforeCachedGo = followWindows.length;
assert.equal(followAnchors.at(-1).itemId, "1:1");
update(followTask, followTask.snapshot.sessionId, followSnapshot(null, "integrity", "1:2"));
probe.pages.inventory.onNavigateCurrent(followReview, false);
assert.equal(followReview.followRead, null, "a cached Go retires the competing automatic jump");
heldFollowAnchor.resolve({disposition:"current", view_revision:followReview.summary.view_revision,
  node_id:real.node_id, index:40});
heldFollowAnchor = null;
await tick(); await tick();
assert.ok(followWindows.slice(beforeCachedGo).every(offset => offset !== 36));
assert.equal(followReview.follow.scrollOffset, 296, "the automatic reply cannot override the cached Go");
assert.equal(followReview.follow.scrollExplicit, true, "a cached Go writes explicitly");

followReview.follow.enabled = false;
update(followTask, followTask.snapshot.sessionId, followSnapshot(null, "integrity", "1:2"));
assert.equal(followReview.follow.hasTarget, true, "a settled-file handoff retains a real navigation target");
probe.pages.inventory.onNavigateCurrent(followReview, false); await tick();
assert.equal(followReview.follow.scrollOffset, 296, "Go remains usable in the gap between files");
assert.equal(followReview.follow.scrollExplicit, true, "Go in the gap writes explicitly");
followReview.follow.scrollOffset = null;
probe.travel = true;
followReview.follow.anchorKey = null;
followReview.follow.anchorIndex = null;
heldFollowAnchor = defer();
const clickedAnchor = heldFollowAnchor;
probe.pages.inventory.onNavigateCurrent(followReview, false);
const clickedAnchorCount = followAnchors.length;
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:3"));
assert.equal(followAnchors.length, clickedAnchorCount, "progress cannot replace a pending explicit Go");
heldFollowAnchor = null;
clickedAnchor.resolve({disposition:"current", view_revision:followReview.summary.view_revision,
  node_id:real.node_id, index:300});
await tick();
assert.ok(followReview.follow.anchorKey.endsWith(":1:2"), "Go finishes for the real item captured by the click");
assert.equal(followReview.follow.scrollOffset, 296, "explicit Go remains available during travel");
probe.travel = false;
heldFollowAnchor = defer();
const supersededAnchor = heldFollowAnchor;
probe.pages.inventory.onNavigateCurrent(followReview, false);
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:1"));
probe.pages.inventory.onNavigateCurrent(followReview, false);
heldFollowAnchor = null;
const beforeLatestGo = followWindows.length;
supersededAnchor.resolve({disposition:"current", view_revision:followReview.summary.view_revision,
  node_id:real.node_id, index:300});
await tick();
assert.ok(followWindows.length > beforeLatestGo);
assert.ok(followWindows.slice(beforeLatestGo).every(offset => offset === 36),
  "a later explicit Go supersedes the earlier target, including a queued overlay refresh");
assert.equal(followReview.follow.scrollOffset, 36);
followReview.follow.enabled = true;
followReview.follow.anchorKey = null;
followReview.follow.anchorIndex = null;
heldFollowAnchor = defer();
const enabledExplicit = heldFollowAnchor;
const beforeEnabledExplicit = followAnchors.length;
probe.pages.inventory.onNavigateCurrent(followReview, true);
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:2"));
await tick();
heldFollowAnchor = null;
enabledExplicit.resolve({disposition:"current", view_revision:followReview.summary.view_revision,
  node_id:real.node_id, index:40});
await tick(); await tick();
assert.deepEqual(followAnchors.slice(beforeEnabledExplicit).map(value => value.itemId), ["1:1"],
  "progress during explicit Go leaves no automatic successor");
assert.equal(followReview.follow.anchorIndex, 40);
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:2"));
await tick();
assert.equal(followReview.follow.anchorIndex, 300);
await tick();
probe.pages.inventory.onFollowOverride(followReview, 300, 310);
assert.equal(followReview.follow.enabled, true);
heldFollowAnchor = defer();
followReview.follow.scrollOffset = null;
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:1"));
await tick();
assert.equal(followAnchors.at(-1).itemId, "1:1");
const beforeScrollAway = followWindows.length;
probe.travel = true;
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:3"));
probe.pages.inventory.onFollowOverride(followReview, 0, 10);
assert.equal(followReview.follow.enabled, false);
heldFollowAnchor.resolve({disposition:"current", index:40});
heldFollowAnchor = null;
await tick();
probe.travel = false;
await tick();
assert.ok(!followWindows.slice(beforeScrollAway).includes(36), "scrolling away retires the delayed automatic jump");
assert.equal(followReview.follow.scrollOffset, null);
const offReads = followReview.follow.reads.token;
probe.pages.inventory.onFollowOverride(followReview, 0, 10);
assert.equal(followReview.follow.reads.token, offReads,
  "an override while Follow is off with no read in flight changes nothing");
followReview.summary = {...followReview.summary, sort_column:"filename", view_revision:1};
const beforeGo = followAnchors.length;
probe.pages.inventory.onNavigateCurrent(followReview, false); await tick();
assert.equal(followAnchors.length, beforeGo + 1);
assert.equal(followReview.summary.sort_column, "filename");
assert.equal(followReview.follow.enabled, false, "Go in another view does not enable Follow or change sorting");
followReview.summary = {...followReview.summary, sort_column:"path"};
probe.switchPane("plan");
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:1"));
probe.switchPane("verify"); await tick();
assert.equal(followAnchors.length, beforeGo + 1, "same-session pane return preserves disabled choice");
followReview = followTask.review.inventoryReview;
probe.pages.inventory.onNavigateCurrent(followReview, true); await tick();
assert.equal(followReview.follow.enabled, true);
delayedOpen = defer();
const followReload = app.readInventory(followTask, "invalidated");
const duringLoad = followAnchors.length;
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:2"));
assert.equal(followAnchors.length, duringLoad, "loading retains current target without reading through the old owner");
delayedOpen.resolve({...followReview.summary, task_id:followTask.id, request_id:followTask.snapshot.requestId});
await followReload; delayedOpen = null; await tick();
followReview = followTask.review.inventoryReview;
assert.equal(followAnchors.length, duringLoad + 1, "load completion resolves the latest active item without another event");
assert.equal(followReview.follow.enabled, true);
update(followTask, followTask.snapshot.sessionId, followSnapshot("unmapped-scan", "operation"));
assert.equal(followReview.follow.hasTarget, false, "non-integrity progress cannot invent an Inventory row");
update(followTask, followTask.snapshot.sessionId, followSnapshot(null));
assert.equal(followReview.follow.hasTarget, false, "a non-integrity item retires the retained target");

const retiredWindow = defer();
heldFollowWindow = {...retiredWindow, offset:36};
const beforeRetiredWindow = followWindows.length;
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:1"));
await tick();
assert.ok(followWindows.slice(beforeRetiredWindow).includes(36), "the retired automatic jump reached its window read");
heldFollowWindow = null;
heldFollowAnchor = defer();
const recoveredAnchor = heldFollowAnchor;
retiredWindow.resolve(followWindow(followReview.summary.view_revision, 36));
// Retire the request after its job settles and before its queued adoption.
queueMicrotask(() => queueMicrotask(() => {
  update(followTask, followTask.snapshot.sessionId,
    {...followSnapshot(null, "integrity", "1:2"), gap_first_missed_seq:5});
}));
await tick();
assert.equal(followAnchors.at(-1).itemId, "1:2", "recovery queues only the current target");
assert.equal(followReview.follow.anchorIndex, null, "a resolved job cannot publish its anchor after Gap retirement");
assert.equal(followReview.follow.scrollOffset, null, "the queued adoption cannot restore retired scroll");
heldFollowAnchor = null;
recoveredAnchor.resolve({disposition:"current", view_revision:followReview.summary.view_revision,
  node_id:real.node_id, index:300});
await tick(); await tick();
assert.equal(followReview.follow.scrollOffset, 296, "the recovered target can still land");
// The Gap also reread the shown review, which keeps its Follow.
assert.equal(followTask.review.inventoryLoading, false);
assert.notEqual(followTask.review.inventoryReview, followReview, "a Gap rereads the shown Inventory review");
assert.equal(followTask.review.inventoryReview.follow, followReview.follow);
followReview = followTask.review.inventoryReview;

// Actual read admission uses the latest cursor and the loaded-window budget.
{
  const priorAnchor = globalThis.inventoryHarness.getInventoryItemAnchor;
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:2"));
  await tick(); await tick();
  followReview.follow.anchorKey = null;
  followReview.follow.anchorIndex = null;
  followTask.review.cadence.automaticReviewAt = clock;
  followTask.review.cadence.automaticReadAt = clock;
  const anchors = followAnchors.length;
  const paints = renders.length;
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:90080"));
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:90081"));
  await advanceClock(249);
  assert.equal(renders.length, paints, "ordinary Inventory progress does not paint before 250ms");
  await advanceClock(1);
  assert.ok(renders.length > paints, "Inventory progress paints locally at 250ms");
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:90081"));
  await advanceClock(249);
  assert.equal(followAnchors.length, anchors, "different-window Follow waits through 499ms");
  await advanceClock(1);
  assert.equal(followAnchors.length, anchors + 1);
  assert.equal(followAnchors.at(-1).itemId, "1:90081", "500ms admits only the latest cursor");
  await tick(false);
  const windows = followWindows.length;
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:90081"));
  await advanceClock(249);
  assert.equal(followWindows.length, windows, "cached ancestor refresh waits through 249ms");
  await advanceClock(1);
  assert.equal(followWindows.length, windows, "cached loaded ancestor paints without a full read at 250ms");
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:90081"));
  await advanceClock(249);
  assert.equal(followWindows.length, windows, "local paints do not admit full reads through 499ms");
  await advanceClock(1);
  assert.equal(followWindows.length, windows + 1, "continued local paint demand cannot postpone the 500ms read");
  assert.equal(followAnchors.length, anchors + 1);
  await tick(false);

  const localFile = followReview.window.rows.find(row => !row.is_container
    && row.warning === null && row.row_id !== null);
  followTask.review.inventoryViewUnconfirmed = false;
  const localWindows = followWindows.length;
  const localAnchors = followAnchors.length;
  update(followTask, followTask.snapshot.sessionId,
    followSnapshot(`${followReview.summary.location_id}:${localFile.row_id}`));
  await advanceClock(249);
  assert.equal(followWindows.length, localWindows);
  await advanceClock(1);
  assert.equal(followReview.follow.anchorIndex, localFile.visible_index,
    "exact loaded Inventory cursor lands locally at 250ms");
  assert.equal(followWindows.length, localWindows);
  assert.equal(followAnchors.length, localAnchors);
  const localPaints = renders.length;
  await advanceClock(249);
  assert.equal(followWindows.length, localWindows);
  await advanceClock(1);
  assert.equal(followWindows.length, localWindows + 1);
  await tick(false);
  assert.equal(renders.length, localPaints + 1,
    "an Inventory read-only tick paints its receipt without an unchanged dispatch paint");

  // A failed Follow may release the independent overlay demand once, never
  // manufacture another Follow attempt when no newer event exists.
  let failures = 0;
  globalThis.inventoryHarness.getInventoryItemAnchor = () => {
    failures += 1;
    return Promise.reject(new Error("unavailable"));
  };
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:90082"));
  await advanceClock(500); await tick(false);
  await advanceClock(2000); await tick(false);
  assert.equal(failures, 1, "background replay does not retry the failed Follow target");
  assert.equal(followTask.review.inventoryOverlayDirty, false, "independent overlay demand settles");
  globalThis.inventoryHarness.getInventoryItemAnchor = priorAnchor;

  // The off-window highlighted detail belongs to the overlay receipt, not the
  // window returned by Follow. It must catch the last update without another event.
  const priorDetail = globalThis.inventoryHarness.getInventoryDetail;
  const highlighted = {...real, node_id:"highlighted-off-window"};
  followReview.detail = {state:"current", row:highlighted, response:{marker:"old"}};
  globalThis.inventoryHarness.getInventoryDetail = (_task, revision) => Promise.resolve({
    disposition:"current", view_revision:revision, marker:"latest"});
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:90083"));
  await advanceClock(500); await tick(false);
  await advanceClock(500); await tick(false);
  assert.equal(followReview.detail.response.marker, "latest");
  followReview.detail = null;
  globalThis.inventoryHarness.getInventoryDetail = priorDetail;

  // Bridge ordering delivers the recovered snapshot before clearing its fence.
  drain(followTask, followTask.snapshot.sessionId)[3](new Error("updates unavailable"), () => {});
  await tick(false);
  followReview = followTask.review.inventoryReview;
  const beforeRecovery = followAnchors.length;
  update(followTask, followTask.snapshot.sessionId, followSnapshot("1:90084"));
  await advanceClock(500);
  assert.equal(followAnchors.length, beforeRecovery);
  drain(followTask, followTask.snapshot.sessionId)[6](followTask.id, followTask.snapshot.sessionId);
  await advanceClock(500); await tick(false);
  assert.equal(followAnchors.length, beforeRecovery + 1);
  assert.equal(followAnchors.at(-1).itemId, "1:90084");
  await advanceClock(1000);
  assert.equal(followAnchors.length, beforeRecovery + 1, "recovery re-arms once without polling");

  // Auxiliary verification must not send retained Plan demand to an Inventory-only tick.
  followTask.review.workPane = "plan";
  const planReadsBefore = calls.filter(([name]) => name === "plan-window").length;
  followTask.review.executionWindowDirty = true;
  await app.refreshExecutionWindow(followTask);
  assert.ok(calls.filter(([name]) => name === "plan-window").length > planReadsBefore,
    "retained Plan dirty read starts while auxiliary verification is active");
  followTask.review.workPane = "verify";

  const loadedFile = followReview.window.rows.find(row => !row.is_container
    && row.warning === null && row.row_id !== null);
  assert.ok(loadedFile, "explicit loaded-row witness has an exact file");
  followReview.follow.enabled = false;
  followReview.follow.anchorKey = null;
  followReview.follow.anchorIndex = null;
  update(followTask, followTask.snapshot.sessionId,
    followSnapshot(`${followReview.summary.location_id}:${loadedFile.row_id}`));
  heldFollowAnchor = defer();
  const explicitLoadedAnchor = heldFollowAnchor;
  const beforeExplicitLoaded = followAnchors.length;
  probe.pages.inventory.onNavigateCurrent(followReview, false);
  assert.equal(followAnchors.length, beforeExplicitLoaded + 1,
    "explicit Inventory Go retains authoritative lookup even for an exact loaded row");
  update(followTask, followTask.snapshot.sessionId, followSnapshot(null));
  heldFollowAnchor = null;
  explicitLoadedAnchor.resolve({disposition:"current", index:loadedFile.visible_index});
  await tick();
  followReview.follow.enabled = true;
}

async function nextFollowSession(sessionId) {
  await listTask({...taskSnapshot, session_id:sessionId});
  await tick();
  followReview = followTask.review.inventoryReview;
}
function finishFollow() {
  update(followTask, followTask.snapshot.sessionId,
    {...followSnapshot(null, "integrity", "1:1"), session_state:"completed",
      lifecycle_state:"completed", session_progress:null});
  assert.equal(followReview.follow.hasTarget, false, "terminal settlement retires current-item navigation");
}
for (const traveling of [false, true]) {
  if (traveling) await nextFollowSession("ba".repeat(16));
  followReview.window = followWindow(followReview.summary.view_revision, 0);
  followReview.follow.scrollOffset = null;
  const base = followAnchors.length;
  probe.travel = traveling;
  update(followTask, followTask.snapshot.sessionId, {...followSnapshot("1:2"), lifecycle_state:"paused"});
  await tick();
  probe.travel = false;
  await tick();
  assert.equal(controlState(followTask), "paused");
  assert.equal(followReview.follow.scrollOffset, traveling ? null : 296, "pause offers one idle jump");
  assert.equal(followAnchors.length, base + (traveling ? 0 : 1));
  if (traveling) {
    probe.pages.inventory.onNavigateCurrent(followReview, false); await tick();
    assert.equal(followReview.follow.scrollOffset, 296, "Go can reach the skipped pause target");
  }
  followReview.follow.scrollOffset = null;
  probe.travel = traveling;
  finishFollow();
  await tick();
  probe.travel = false;
  await tick();
  assert.equal(followReview.follow.scrollOffset, traveling ? null : 36, "only an idle terminal update can land");
  assert.equal(followTask.snapshot.progressPresentation.lastSettledIntegrityItemId, "1:1");
  release(followTask, followTask.snapshot.sessionId); await tick();
  assert.deepEqual(followAnchors.slice(base).map(value => value.itemId), traveling ? ["1:2"] : ["1:2", "1:1"],
    "the release reads evidence without retrying a missed jump");
  assert.equal(followTask.review.inventoryReview.window.integrity.complete, true);
}
await nextFollowSession("bc".repeat(16));
heldFollowAnchor = defer();
const beforeFinalAnchor = followAnchors.length;
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:2"));
await tick();
assert.equal(followAnchors.length, beforeFinalAnchor + 1);
const beforeLastWindows = followWindows.length;
finishFollow();
release(followTask, followTask.snapshot.sessionId); await tick();
const finalReview = followTask.review.inventoryReview;
assert.equal(finalReview.window.integrity.complete, true, "a delayed jump cannot hold back released evidence");
heldFollowAnchor.resolve({disposition:"current", index:300});
heldFollowAnchor = null;
await tick(); await tick();
assert.equal(followAnchors.length, beforeFinalAnchor + 1, "the last busy update has no successor");
assert.ok(followWindows.slice(beforeLastWindows).every(offset => offset === 0));
assert.equal(finalReview.follow.scrollOffset, null);
assert.equal(finalReview.window.integrity.session_id, followTask.snapshot.sessionId);

await nextFollowSession("b1".repeat(16));
followReview.window = followWindow(followReview.summary.view_revision, 0);
followTask.review.inventoryViewUnconfirmed = true;
for (const boundary of ["gap", "repeated gap", "terminal", "pane", "no target"]) {
  followReview.follow.enabled = false;
  update(followTask, followTask.snapshot.sessionId, boundary === "repeated gap"
    ? {...followSnapshot("1:1"), gap_first_missed_seq:7, loss_count:1} : followSnapshot("1:1"));
  followReview.follow.anchorKey = null;
  followReview.follow.anchorIndex = null;
  followReview.follow.scrollOffset = null;
  heldFollowAnchor = defer();
  const retiredExplicit = heldFollowAnchor;
  probe.pages.inventory.onNavigateCurrent(followReview, false);
  assert.equal(followReview.followRead?.explicit, true, "the boundary witness reaches an authoritative anchor read");
  const windowsBeforeBoundary = followWindows.length;
  if (boundary === "pane") followTask.review.pane.renew();
  else if (boundary === "no target") {
    update(followTask, followTask.snapshot.sessionId, followSnapshot(null));
    assert.equal(followReview.follow.hasTarget, false,
      "same-phase active snapshot retires eligibility before the clock advances");
    assert.equal(followReview.followRead, null,
      "snapshot retirement cancels the original explicit anchor without another Go");
  }
  else if (boundary === "repeated gap") update(followTask, followTask.snapshot.sessionId,
    {...followSnapshot(null), gap_first_missed_seq:7, loss_count:2});
  else update(followTask, followTask.snapshot.sessionId,
    boundary === "gap" ? {...followSnapshot(null), gap_first_missed_seq:7, loss_count:1}
      : {...followSnapshot(null, "integrity", "1:2"), session_state:"completed"});
  if (boundary !== "pane") assert.equal(followReview.follow.hasTarget, false,
    `${boundary} retires the retained ordinary target`);
  heldFollowAnchor = null;
  retiredExplicit.resolve({disposition:"current", view_revision:followReview.summary.view_revision,
    node_id:real.node_id, index:40});
  await tick();
  assert.ok(followWindows.slice(windowsBeforeBoundary).every(offset => offset !== 36),
    `${boundary} prevents a delayed explicit anchor from dispatching its old window`);
  assert.equal(followReview.follow.scrollOffset, null, `${boundary} cannot publish the retired jump`);
  if (boundary === "terminal") await nextFollowSession("b2".repeat(16));
  // A new Gap also rereads the shown review; the next boundary acts on that read.
  if (boundary === "gap" || boundary === "repeated gap") {
    await tick();
    assert.notEqual(followTask.review.inventoryReview, followReview, "a Gap rereads the shown Inventory review");
    followReview = followTask.review.inventoryReview;
  }
}
followTask.review.inventoryViewUnconfirmed = false;
followReview.follow.enabled = true;
heldFollowAnchor = defer();
update(followTask, followTask.snapshot.sessionId, followSnapshot("1:1"));
const closingAnchor = heldFollowAnchor;
const windowsBeforeRetirement = followWindows.length;
probe.settings();
heldFollowAnchor = null;
closingAnchor.resolve({disposition:"current", view_revision:followReview.summary.view_revision,
  node_id:real.node_id, index:40});
await tick();
assert.equal(followWindows.length, windowsBeforeRetirement, "retired settings navigation dispatches no Follow window");
// Refresh restores viewport identity independently of the keyboard/Refresh target.
retained.push(taskSnapshot);
const restoreTask = await attachReleasedExecutionTask("task-" + "7".repeat(32),
  "6".repeat(32), "5".repeat(32), "4".repeat(32));
probe.select(restoreTask.id); probe.switchPane("verify"); await tick();
const viewportReads = [];
let anchorIndex = 320, restoredTotal = 600, heldRestore = null;
globalThis.inventoryHarness.openInventoryView = () => Promise.resolve({
  ...fixture.views.maximum.summary, task_id:restoreTask.id,
  request_id:restoreTask.snapshot.requestId, visible_row_count:restoredTotal,
});
globalThis.inventoryHarness.getInventoryWindow = (taskId, revision, offset, limit, anchor) => {
  if (taskId === restoreTask.id) viewportReads.push({offset, limit, anchor});
  const response = {...fixture.views.maximum.window, view_revision:revision, offset,
    total:restoredTotal, rows:[], anchor_node_id:anchor,
    anchor_visible_index:anchor === "viewport-item" ? anchorIndex : 12};
  return heldRestore?.promise ?? Promise.resolve(response);
};
function seedViewport(nodeId = "viewport-item") {
  Object.assign(restoreTask.review.inventoryReview, {scrollTop:280 * 24 + 7,
    viewport:{nodeId, delta:7, height:240, rowHeight:24}, activeNodeId:"keyboard-item",
    activeRefreshTarget:{node_id:"keyboard-item", viewRevision:0, publication:restoreTask.snapshot.requestId}});
}
seedViewport();
await app.readInventory(restoreTask, "invalidated");
assert.deepEqual(viewportReads, [
  {offset:280, limit:1, anchor:"viewport-item"},
  {offset:320, limit:256, anchor:"keyboard-item"},
]);
assert.equal(restoreTask.review.inventoryReview.scrollTop, 320 * 24 + 7,
  "insertions before the viewport preserve the partially visible anchored row");
assert.equal(restoreTask.review.inventoryReview.activeNodeId, "keyboard-item");
assert.equal(restoreTask.review.inventoryReview.passiveRevealWindow, restoreTask.review.inventoryReview.window);
seedViewport(); anchorIndex = null; restoredTotal = 200; viewportReads.length = 0;
await app.readInventory(restoreTask, "invalidated");
assert.equal(restoreTask.review.inventoryReview.scrollTop, 190 * 24,
  "a deleted or filtered-out anchor falls back to the old offset clamped to the last page");
assert.equal(viewportReads.at(-1).offset, 190);
seedViewport(null); restoredTotal = 0; viewportReads.length = 0;
await app.readInventory(restoreTask, "invalidated");
assert.equal(restoreTask.review.inventoryReview.scrollTop, 0);
assert.deepEqual(viewportReads.map(value => value.limit), [256], "no anchor needs no lookup");
for (const leave of [() => probe.switchPane("plan"),
  () => probe.select(followTask.id)]) {
  probe.select(restoreTask.id); probe.switchPane("verify"); await tick();
  seedViewport(); restoredTotal = 600; heldRestore = defer(); viewportReads.length = 0;
  const retained = restoreTask.review.inventoryReview;
  const pending = app.readInventory(restoreTask, "invalidated"); await tick();
  assertSameNode(restoreTask.review.inventoryReview, retained, "lookup never publishes a first-page placeholder");
  leave();
  heldRestore.resolve({...fixture.views.maximum.window, anchor_node_id:"viewport-item",
    anchor_visible_index:320});
  await pending; heldRestore = null;
  assertSameNode(restoreTask.review.inventoryReview, retained, "task/pane departure retires restoration");
  assert.equal(viewportReads.length, 1, "retired lookup cannot launch the restored window");
}
probe.select(restoreTask.id); probe.switchPane("verify"); await tick();
seedViewport(null); heldRestore = defer();
const finalReadReview = restoreTask.review.inventoryReview;
const finalRead = app.readInventory(restoreTask, "invalidated"); await tick();
probe.switchPane("plan");
heldRestore.resolve({...fixture.views.maximum.window});
await finalRead; heldRestore = null;
assertSameNode(restoreTask.review.inventoryReview, finalReadReview, "late final-window restoration cannot publish after leaving the pane");
// M2-B15 F: an integrity run publishes the same location's inventory under a
// new request; its reread keeps the viewport and the active row, through the
// helper Plan's reread shares (review_commands.js carriedPresentation).
{
  probe.select(restoreTask.id); probe.switchPane("verify"); await tick();
  seedViewport(); anchorIndex = 320; restoredTotal = 600; viewportReads.length = 0;
  const location = restoreTask.review.inventoryReview.summary.location_id;
  globalThis.inventoryHarness.openInventoryView = () => Promise.resolve({
    ...fixture.views.maximum.summary, task_id:restoreTask.id, location_id:location,
    request_id:"9".repeat(32), visible_row_count:restoredTotal,
  });
  await app.readInventory(restoreTask, "invalidated");
  assert.equal(restoreTask.review.inventoryReview.summary.request_id, "9".repeat(32));
  assert.deepEqual(viewportReads, [
    {offset:280, limit:1, anchor:"viewport-item"},
    {offset:320, limit:256, anchor:"keyboard-item"},
  ], "a new integrity publication's reread anchors the carried viewport and active node");
  assert.equal(restoreTask.review.inventoryReview.scrollTop, 320 * 24 + 7,
    "a new integrity publication's reread keeps the viewport");
  assert.equal(restoreTask.review.inventoryReview.activeNodeId, "keyboard-item",
    "a new integrity publication's reread keeps the active row");
}

// A genuine refreshed publication retains the local highlight and rereads its
// evidence. The older detail completion cannot cross that publication boundary.
{
const detailFile = fixture.views.default.window.rows.find(row => row.row_id !== null);
const detailRows = [detailFile, fixture.views.default.window.rows.find(row => row.node_id !== detailFile.node_id)];
let detailSummary = {...fixture.views.default.summary, task_id:alignedTask.id,
  request_id:alignedTask.snapshot.requestId, view_revision:80, highlight_revision:10,
  highlight_focus_node_id:detailRows[0].node_id,
  highlight_focus_visible_index:detailRows[0].visible_index, highlighted_count:1};
let heldEvidence = null;
const evidenceReads = [];
globalThis.inventoryHarness.openInventoryView = () => Promise.resolve(detailSummary);
globalThis.inventoryHarness.getInventoryWindow = (_taskId, revision, offset) => Promise.resolve({
  ...fixture.views.default.window, view_revision:revision, highlight_revision:detailSummary.highlight_revision,
  offset, rows:fixture.views.default.window.rows.map(row => ({...row,
    highlighted:row.node_id === detailSummary.highlight_focus_node_id})),
});
globalThis.inventoryHarness.getInventoryDetail = (_taskId, revision, nodeId) => {
  evidenceReads.push({revision, nodeId});
  return heldEvidence?.promise ?? Promise.resolve({...fixture.detail, view_revision:revision, node_id:nodeId});
};
probe.select(alignedTask.id); await tick();
await app.readInventory(alignedTask, "invalidated"); await tick();
const priorDetailReview = alignedTask.review.inventoryReview;
highlight(priorDetailReview, "replace", detailRows[0].node_id);
await tick();
assert.equal(priorDetailReview.detail.row.node_id, detailRows[0].node_id);
heldEvidence = defer();
probe.pages.inventory.onDetail(priorDetailReview, detailRows[0].node_id);
detailSummary = {...detailSummary, view_revision:81, highlight_revision:11};
const oldEvidenceReply = heldEvidence; heldEvidence = null;
await app.readInventory(alignedTask, "invalidated"); await tick();
const refreshedDetail = alignedTask.review.inventoryReview.detail;
assert.equal(refreshedDetail.response.view_revision, 81);
assert.equal(refreshedDetail.row.node_id, detailRows[0].node_id);
oldEvidenceReply.resolve({...fixture.detail, view_revision:80}); await tick(false);
assertSameNode(alignedTask.review.inventoryReview.detail, refreshedDetail, "old detail cannot overwrite refreshed evidence");
assert.ok(evidenceReads.some(read => read.revision === 81 && read.nodeId === detailRows[0].node_id));
let heldMetadata = null;
const metadataReads = [];
globalThis.inventoryHarness.getInventoryWindow = (_taskId, revision, offset, limit) => {
  const rows = limit === 1 ? [detailRows[0]] : [detailRows[1]];
  if (limit === 1) metadataReads.push({revision, offset, limit});
  const response = {...fixture.views.default.window, view_revision:revision, offset,
    highlight_revision:detailSummary.highlight_revision, rows};
  return limit === 1 && heldMetadata !== null ? heldMetadata.promise : Promise.resolve(response);
};
const beforeOffwindowReload = alignedTask.review.inventoryReview;
await app.readInventory(alignedTask, "invalidated"); await tick();
assert.notEqual(alignedTask.review.inventoryReview, beforeOffwindowReload);
assert.equal(alignedTask.review.inventoryReview.detail?.row.node_id, detailRows[0].node_id,
  "refresh rereads off-window focused item metadata without replacing the displayed window");
assert.equal(alignedTask.review.inventoryReview.window.rows[0].node_id, detailRows[1].node_id);
assert.deepEqual(metadataReads.at(-1), {revision:81, offset:detailRows[0].visible_index, limit:1});
heldMetadata = defer();
const metadataReview = alignedTask.review.inventoryReview;
probe.pages.inventory.onDetail(metadataReview, detailRows[0].node_id);
await tick();
metadataReview.localNodeId = detailRows[1].node_id;
metadataReview.summary = {...metadataReview.summary, highlight_focus_node_id:detailRows[1].node_id,
  highlight_focus_visible_index:detailRows[1].visible_index};
probe.pages.inventory.onDetail(metadataReview, detailRows[1].node_id); await tick(false);
const newerFocusDetail = metadataReview.detail;
heldMetadata.resolve({...fixture.views.default.window, view_revision:81,
  rows:[detailRows[0]]}); await tick(false); heldMetadata = null;
assertSameNode(metadataReview.detail, newerFocusDetail, "delayed metadata cannot overwrite newer focus details");
// Two off-window focus reads both hold a null detail until their rows arrive,
// so only the detail read token tells the older read from the newer one.
{
const [olderRow, newerRow] = fixture.views.default.window.rows.filter(row => row.node_id !== detailRows[1].node_id);
const heldFocusReads = [];
const priorWindow = globalThis.inventoryHarness.getInventoryWindow;
globalThis.inventoryHarness.getInventoryWindow = () => {
  const held = defer(); heldFocusReads.push(held); return held.promise;
};
const focusWindow = row => ({...fixture.views.default.window, view_revision:metadataReview.summary.view_revision,
  highlight_revision:metadataReview.summary.highlight_revision, offset:row.visible_index, rows:[row]});
const readsBefore = evidenceReads.length;
metadataReview.localNodeId = olderRow.node_id;
metadataReview.summary = {...metadataReview.summary, highlight_focus_node_id:olderRow.node_id,
  highlight_focus_visible_index:olderRow.visible_index};
probe.pages.inventory.onDetail(metadataReview, olderRow.node_id);
metadataReview.localNodeId = newerRow.node_id;
metadataReview.summary = {...metadataReview.summary, highlight_focus_node_id:newerRow.node_id,
  highlight_focus_visible_index:newerRow.visible_index};
probe.pages.inventory.onDetail(metadataReview, newerRow.node_id);
assert.equal(heldFocusReads.length, 2, "each off-window focus reads its row");
assert.equal(metadataReview.detail, null, "neither off-window read holds a row yet");
heldFocusReads[0].resolve(focusWindow(olderRow)); await tick(false);
heldFocusReads[1].resolve(focusWindow(newerRow)); await tick(false);
assert.equal(metadataReview.detail?.row.node_id, newerRow.node_id, "the newer off-window focus read wins");
assert.ok(!evidenceReads.slice(readsBefore).some(read => read.nodeId === olderRow.node_id),
  "the older off-window focus read reads no evidence");
globalThis.inventoryHarness.getInventoryWindow = priorWindow;
}
detailSummary = {...detailSummary, view_revision:82, highlight_focus_visible_index:null};
await app.readInventory(alignedTask, "invalidated"); await tick();
assert.equal(alignedTask.review.inventoryReview.detail, null, "a filter-suppressed focus has no stale details or invented neighbor");
}
// A reliable verification phase can arrive before the initial review load's
// final snapshot. The retired load must reopen against the new pane revision.
retained.length = 0;
const raceTaskId = "task-" + "b".repeat(32), raceSessionId = "c".repeat(32), raceRequestId = "d".repeat(32);
const raceExecution = {session_id:raceSessionId, execution_revision:1, result:null,
  refusal:null, gap:null, trash_location:null};
planSummaryResponse = {task_id:raceTaskId, request_id:raceRequestId, view_revision:0, highlight_revision:0,
  selection_state:"committed", search_query:"", filters:[], sort_column:"path", sort_direction:"ascending",
  highlight_focus_node_id:null, execution:raceExecution};
planWindowResponse = {disposition:"current", view_revision:0, highlight_revision:0, offset:0, total:0,
  rows:[], execution:raceExecution};
delayedPlanOpen = defer();
const initialRaceOpen = delayedPlanOpen;
const raceTask = await listTask({task_id:raceTaskId, session_id:raceSessionId, session_state:"active",
  session_released:false, task_kind:"sync-plan", session_kind:"sync-execution",
  request_id:raceRequestId, plan_request_id:raceRequestId});
probe.select(raceTaskId);
assert.equal(raceTask.review.reviewLoading, true);
assertSameNode(raceTask.review.review, null);
const raceOpensBeforePhase = calls.filter(([name, taskId]) => name === "plan-open" && taskId === raceTaskId).length;
update(raceTask, raceSessionId,
  {...executeProgressSnapshot, session_id:raceSessionId, task_id:raceTaskId, verify_entered:true, phase:"verify"});
assert.equal(raceTask.review.workPane, "verify", "a host entry fact opens zero-item linked verification");
delayedPlanOpen = null;
initialRaceOpen.resolve(planSummaryResponse);
await tick(); await tick();
assert.ok(raceTask.review.review !== null, "phase handoff during the initial load eventually installs the review");
assert.equal(raceTask.review.reviewLoading, false);
assert.equal(raceTask.review.reviewSessionId, raceSessionId);
assert.equal(raceTask.review.workPane, "verify");
assert.ok(calls.filter(([name, taskId]) => name === "plan-open" && taskId === raceTaskId).length > raceOpensBeforePhase,
  "the pane-retired initial read is retried against current ownership");
// Search and an Integrity start share one authoritative view revision. Typing
// stays possible while admission is pending; only the latest query follows
// the settled start and the newly confirmed view, never its stale revision.
// "accepted-unlisted" fails the post-start task listing, so the settled start
// itself must send the queued search.
for (const outcome of ["accepted", "accepted-unlisted", "refused", "uncertain", "search-first", "fixed-visibility"]) {
  const searchTaskId = `task-search-${outcome}`;
  let current = {...fixture.views.default.summary, task_id:searchTaskId,
    request_id:"1".repeat(32), view_revision:40, search_query:"",
    selected_file_count:1, hidden_selected_file_count:0,
    highlight_focus_node_id:null, highlight_focus_visible_index:null};
  taskSnapshot = {task_id:searchTaskId, session_id:"2".repeat(32), session_state:"completed",
    session_released:true, task_kind:"inventory", session_kind:"inventory",
    request_id:current.request_id, plan_request_id:null};
  const searchWrites = [], startWrites = [];
  const startReceipt = defer(), viewReceipt = defer();
  globalThis.inventoryHarness.openInventoryView = () => Promise.resolve({...current});
  globalThis.inventoryHarness.getInventoryWindow = (_id, revision, offset) => Promise.resolve({
    ...fixture.views.default.window, view_revision:revision, offset,
    highlight_revision:current.highlight_revision});
  globalThis.inventoryHarness.listTasks = () => Promise.resolve({tasks:[taskSnapshot]});
  globalThis.inventoryHarness.updateInventoryView = (_id, revision, gesture) => {
    assert.equal(revision, current.view_revision, "search uses the confirmed current revision");
    searchWrites.push([revision, gesture.searchQuery]);
    current = {...current, view_revision:revision + 1, search_query:gesture.searchQuery};
    return outcome === "search-first" ? viewReceipt.promise : Promise.resolve({...current});
  };
  globalThis.inventoryHarness.startInventoryIntegrity = (...args) => {
    startWrites.push(args);
    assert.equal(args[3], 40, "typing never changes the start's reviewed revision");
    return startReceipt.promise;
  };
  const owner = await listTask(taskSnapshot);
  probe.select(searchTaskId); await tick();
  const initialReview = owner.review.inventoryReview;
  if (outcome === "fixed-visibility") {
    const closed = [];
    globalThis.inventoryHarness.closeTask = (...args) => {
      closed.push(args.slice(0, 2));
      return originalClose(...args);
    };
    delayedVisibility = defer();
    probe.pages.inventory.onVisibility(initialReview, "restore", null);
    probe.close(searchTaskId);
    assert.deepEqual(closed, [], "pending Restore holds Close");
    Object.assign(delayedVisibility.recovery, {state:"fixed-unknown", canCheck:false});
    delayedVisibility.reject(new OutcomeUnavailableError("invalid Restore response"));
    await tick(false);
    delayedVisibility = null;
    const before = calls.filter(([name]) => name === "restore").length;
    probe.pages.inventory.onVisibility(initialReview, "restore", null); await tick(false);
    assert.equal(calls.filter(([name]) => name === "restore").length, before);
    probe.close(searchTaskId);
    await tick();
    assert.deepEqual(closed, [[searchTaskId, taskSnapshot.session_id]], "fixed Restore permits exact cleanup");
    globalThis.inventoryHarness.closeTask = originalClose;
    continue;
  }
  if (outcome === "search-first") {
    probe.pages.inventory.onViewChange(initialReview, {searchQuery:"first"});
    probe.pages.inventory.onStart(initialReview, "verify", trigger); await tick(false);
    assert.equal(startWrites.length, 0, "an in-flight view cannot race a new start");
    viewReceipt.resolve({...current}); await tick(false);
    assert.equal(owner.review.inventoryReview.summary.search_query, "first");
    continue;
  }
  probe.pages.inventory.onStart(initialReview, "verify", trigger);
  assert.equal(startWrites.length, 1, "the fixture reaches real start submission");
  probe.pages.inventory.onViewChange(initialReview, {searchQuery:"first"}); await tick(false);
  probe.pages.inventory.onViewChange(initialReview, {searchQuery:"latest"}); await tick(false);
  assert.deepEqual(searchWrites, [], "pending start admission defers search submission");
  assert.equal(initialReview.queuedSearchQuery, "latest");
  assert.equal(startWrites.length, 1);
  if (outcome === "uncertain") {
    startReceipt.reject(new OutcomeUnavailableError("original start unresolved"));
    await tick();
    assert.equal(owner.attempts.inventoryAction.pending, true);
    assert.equal(owner.review.inventoryReview.queuedSearchQuery, "latest");
    assert.deepEqual(searchWrites, [], "uncertainty neither searches nor resubmits the start");
    assert.equal(startWrites.length, 1);
    continue;
  }
  current = {...current, view_revision:41};
  const accepted = outcome.startsWith("accepted");
  if (accepted) {
    current.request_id = "3".repeat(32);
    taskSnapshot = {...taskSnapshot, session_id:"4".repeat(32), session_state:"active",
      session_released:false, session_kind:"verify", request_id:current.request_id};
    if (outcome === "accepted-unlisted") {
      globalThis.inventoryHarness.listTasks = () => Promise.reject(new Error("task list unavailable"));
    }
    startReceipt.resolve({task_id:searchTaskId, session_id:taskSnapshot.session_id,
      request_id:current.request_id});
  } else startReceipt.reject(new Error("start refused"));
  await tick(); await tick();
  assert.deepEqual(searchWrites, [[41, "latest"]], `${outcome}: latest search follows a confirmed view`);
  assert.equal(owner.review.inventoryReview.summary.search_query, "latest");
  assert.equal(owner.review.inventoryReview.summary.request_id, current.request_id);
  assert.equal(startWrites.length, 1);
  if (accepted) assert.equal(owner.snapshot.sessionKind, "verify", "Verify actually starts alongside search");
  else assert.equal(owner.snapshot.sessionKind, "inventory", "a refused start preserves the original session");
}

// Loaded travel paints every step locally. Only the final detail read and
// deliberate range gestures cross the bridge.
{
  const holdId = `task-${"5a".repeat(16)}`;
  const holdRequest = "5b".repeat(16);
  const holdNode = (index) => `node-${index.toString(16).padStart(32, "0")}`;
  const template = fixture.views.maximum.window.rows[0];
  let server = {...fixture.views.maximum.summary, task_id:holdId, request_id:holdRequest,
    view_revision:7, highlight_revision:30, highlight_anchor_node_id:holdNode(100),
    highlight_focus_node_id:holdNode(100), highlight_focus_visible_index:100, highlighted_count:1};
  const holdWindow = (offset) => ({...fixture.views.maximum.window, view_revision:server.view_revision,
    highlight_revision:server.highlight_revision, offset, total:1000, anchor_node_id:null, anchor_visible_index:null,
    rows:Array.from({length:256}, (_, index) => ({...template, node_id:holdNode(offset + index),
      visible_index:offset + index, highlighted:holdNode(offset + index) === server.highlight_focus_node_id}))});
  const replies = [], mutations = [];
  let holding = false;
  const reply = (value) => holding ? new Promise(resolve => replies.push(() => resolve(value()))) : Promise.resolve(value());
  const holdSnapshot = {task_id:holdId, session_id:"5c".repeat(16), session_state:"completed",
    session_released:true, task_kind:"inventory", request_id:holdRequest, plan_request_id:null, session_kind:"inventory"};
  globalThis.inventoryHarness.listTasks = () => Promise.resolve({tasks:[holdSnapshot]});
  globalThis.inventoryHarness.openInventoryView = () => Promise.resolve({...server});
  globalThis.inventoryHarness.getInventoryWindow = (_id, _revision, offset) => reply(() => holdWindow(offset));
  globalThis.inventoryHarness.getInventoryDetail = (_id, revision, nodeId) =>
    Promise.resolve({...fixture.detail, node_id:nodeId, view_revision:revision});
  globalThis.inventoryHarness.mutateInventoryHighlight = (_id, _view, highlight, gesture, nodeId) => {
    // The server refuses a stale expected revision, as the dispatcher does.
    const conflict = highlight !== server.highlight_revision;
    mutations.push({highlight, gesture, nodeId, conflict});
    if (!conflict) {
      const index = Number.parseInt(nodeId.slice(5), 16);
      server = {...server, highlight_revision:server.highlight_revision + 1, highlight_anchor_node_id:holdNode(index),
        highlight_focus_node_id:holdNode(index), highlight_focus_visible_index:index};
    }
    const answer = {...server, disposition:conflict ? "conflict" : "applied"};
    return reply(() => answer);
  };
  const owner = await listTask(holdSnapshot);
  probe.select(holdId); await tick();
  const review = owner.review.inventoryReview;
  assert.equal(review.summary.highlight_focus_visible_index, 100, "the hold fixture starts from a published view");
  const sent = [], details = [], pageReads = [];
  const readDetail = globalThis.inventoryHarness.getInventoryDetail;
  globalThis.inventoryHarness.getInventoryDetail = (...args) => {
    details.push(args[2]);
    return readDetail(...args);
  };
  const readPage = globalThis.inventoryHarness.getInventoryWindow;
  globalThis.inventoryHarness.getInventoryWindow = (...args) => {
    pageReads.push(args[2]);
    return readPage(...args);
  };
  const loaded = review.window;
  for (let index = 101; index <= 112; index += 1) {
    highlight(review, "replace", holdNode(index), true, index, index - 1);
    assert.equal(review.localNodeId, holdNode(index), "each held step paints immediately");
    await advanceClock(33);
  }
  assert.deepEqual([mutations, pageReads, details], [[], [], []], "a loaded hold needs no bridge calls");
  await advanceClock(100);
  assert.deepEqual(details, [holdNode(112)], "a held arrow reads details once for the settled row");
  assert.equal(review.window, loaded);
  assert.equal(review.detail.row.node_id, holdNode(112));

  // A fresh Ctrl after ordinary travel seeds the local row. A second Ctrl
  // keeps the existing set; Escape abandons the set without a host mutation.
  await highlight(review, "toggle", holdNode(115), false, undefined, 112, holdNode(112));
  assert.equal(review.stagedRevision, server.highlight_revision);
  await highlight(review, "toggle", holdNode(118), false, undefined, 115, holdNode(115));
  highlight(review, "clear", null);
  assert.equal(review.stagedRevision, null);
  assert.equal(review.localNodeId, null);
  assert.deepEqual(mutations.map(({gesture, nodeId}) => [gesture, nodeId]), [
    ["replace", holdNode(112)], ["toggle", holdNode(115)], ["toggle", holdNode(118)]]);
  await highlight(review, "toggle", holdNode(112));
  assert.equal(mutations.at(-1).gesture, "replace", "Ctrl with no origin starts a new set");

  // A lost extension withdraws confirmation of a previously adopted range.
  const strictMutation = globalThis.inventoryHarness.mutateInventoryHighlight;
  const invalidationBeforeLoss = owner.review.inventoryInvalidation.token;
  globalThis.inventoryHarness.mutateInventoryHighlight = () => Promise.reject(new Error("lost highlight reply"));
  await extendDown(review, holdNode);
  assert.notEqual(owner.review.inventoryInvalidation.token, invalidationBeforeLoss,
    "a lost later mutation invalidates the view despite an earlier adoption");
  assert.equal(owner.review.inventoryReviewSessionId, null, "a lost later mutation withdraws the session confirmation");
  assert.equal(review.reload.message.code, "highlight_unavailable");

  const settleRun = async () => { await review.highlightQueue; await tick(false); };
  const land = (index) => {
    server = {...server, highlight_revision:server.highlight_revision + 1, highlight_anchor_node_id:holdNode(index),
      highlight_focus_node_id:holdNode(index), highlight_focus_visible_index:index, highlighted_count:1};
  };
  const resetAt = (index, offset) => {
    land(index);
    review.summary = {...server};
    review.window = holdWindow(offset);
    review.stagedRevision = server.highlight_revision;
    review.localNodeId = holdNode(index);
    review.highlightReceipt = null;
    review.message = null;
    review.reload = null;
    renderedReload = undefined;
    sent.length = 0;
  };
  let landAfter = false, otherPublication = false, renderedReload;
  globalThis.inventoryHarness.mutateInventoryHighlight = (...args) => {
    sent.push(args.slice(2));
    if (args[1] !== server.view_revision) return Promise.resolve({...server, disposition:"conflict"});
    if (otherPublication) return Promise.resolve({...server, request_id:"5d".repeat(16), disposition:"conflict"});
    const answer = strictMutation(...args);
    if (landAfter) { landAfter = false; land(400); }
    return answer;
  };
  const reloadCode = () => review.reload?.message?.code ?? null;
  const refused = () => [review.message, reloadCode(), renderedReload];
  globalThis.inventoryRenders = {push: (value) => { renders.push(value); renderedReload = reloadCode(); }};

  // Shift from a detached local origin resolves both endpoints under the
  // same view. The stale host focus at 100 supplies neither endpoint.
  resetAt(100, 700);
  highlight(review, "replace", holdNode(103));
  await highlight(review, "extend", null, true, 104, 103);
  assert.deepEqual(sent.map(([, gesture, nodeId]) => [gesture, nodeId]), [
    ["replace", holdNode(103)], ["extend", holdNode(104)]]);
  assert.equal(review.localNodeId, holdNode(104));
  assert.equal(review.stagedRevision, server.highlight_revision);

  // A modified gesture refused as a conflict is never replayed or staged.
  for (const gesture of ["toggle", "extend", "add-range"]) {
    resetAt(100, 0);
    land(103);
    await highlight(review, gesture, holdNode(101));
    assert.equal(sent.length, 1);
    assert.notEqual(review.stagedRevision, server.highlight_revision);
    assert.deepEqual(refused(), [null, "highlight_changed_retry", "highlight_changed_retry"]);
  }

  // A view that moved on is neither looked up nor resent: the run
  // offers Reload view with the page's changed message.
  for (const where of ["lookup", "conflict", "publication"]) {
    resetAt(100, where === "lookup" ? 700 : 0);
    sent.length = 0;
    const shown = review.summary;
    if (where === "publication") otherPublication = true;
    else server = {...server, view_revision:server.view_revision + 1};
    highlight(review, "extend", where === "lookup" ? null : holdNode(101), true, 101, 100);
    await settleRun();
    if (where === "publication") otherPublication = false;
    else server = {...server, view_revision:server.view_revision - 1};
    assert.equal(sent.length, where === "lookup" ? 0 : 1, `view change at the ${where}: no resend`);
    assert.equal(review.summary, shown, `view change at the ${where}: nothing paints`);
    assert.deepEqual(refused(), [null, "inventory_changed", "inventory_changed"],
      `view change at the ${where}: Reload view with the changed message, rendered`);
  }

  // No silent exit. A lookup whose reply lacks the row, and a
  // paint read whose highlight moved on again, each offer Reload view.
  {
    resetAt(100, 700);
    sent.length = 0;
    const readWindow = globalThis.inventoryHarness.getInventoryWindow;
    globalThis.inventoryHarness.getInventoryWindow = (_id, _revision, offset) =>
      Promise.resolve({...holdWindow(offset), rows:[]});
    highlight(review, "extend", null, true, 101, 100);
    await settleRun();
    globalThis.inventoryHarness.getInventoryWindow = readWindow;
    assert.deepEqual([sent.length, ...refused()], [0, null, "inventory_changed", "inventory_changed"],
      "a lookup without the row: Reload view with the changed message");
    resetAt(100, 0);
    landAfter = true;
    highlight(review, "extend", holdNode(101), true, 101, 100);
    await settleRun();
    assert.deepEqual([sent.length, ...refused()], [1, null, "highlight_unavailable", "highlight_unavailable"],
      "a paint read of a newer highlight: Reload view with the unavailable message");
    // A lookup waiting behind one table read and superseded by another.
    resetAt(100, 700);
    sent.length = 0;
    holding = true;
    const running = probe.pages.inventory.onWindow(review, 0);
    await tick(false);
    highlight(review, "extend", null, true, 101, 100);
    await tick(false);
    const competing = probe.pages.inventory.onWindow(review, 64);
    await tick(false);
    holding = false;
    while (replies.length > 0) { replies.shift()(); await tick(false); }
    await settleRun(); await running; await competing;
    assert.deepEqual([sent.length, ...refused()], [0, null, "highlight_unavailable", "highlight_unavailable"],
      "a superseded lookup: Reload view with the unavailable message");
  }
  globalThis.inventoryHarness.mutateInventoryHighlight = strictMutation;
  globalThis.inventoryRenders = renders;
}

{
  // A load retired by a session change cannot settle the new session's load.
  const priorOpen = globalThis.inventoryHarness.openInventoryView;
  const priorWindow = globalThis.inventoryHarness.getInventoryWindow;
  const opens = [];
  globalThis.inventoryHarness.openInventoryView = () => { const held = defer(); opens.push(held); return held.promise; };
  globalThis.inventoryHarness.getInventoryWindow = (_id, revision, offset) => Promise.resolve(windowResponse(revision, offset));
  const retiredId = "task-retired-inventory-load";
  const adoption = (session) => ({task_id:retiredId, session_id:session, session_state:"completed",
    session_released:true, task_kind:"inventory", request_id:fixture.views.default.summary.request_id,
    plan_request_id:null, session_kind:"inventory"});
  const opened = () => ({...summary(), task_id:retiredId});
  probe.settings();
  const retiredTask = await listTask(adoption("5".repeat(32)));
  assert.equal(opens.length, 0, "fallback selection in Settings starts no Inventory read");
  probe.select(retiredId);
  await tick(false);
  assert.deepEqual([opens.length, retiredTask.review.inventoryLoading], [1, true]);
  await listTask(adoption("6".repeat(32)));
  await tick(false);
  assert.deepEqual([opens.length, retiredTask.review.inventoryLoading], [2, true], "the new session's load starts");
  opens[0].resolve(opened());
  await tick(false);
  assert.equal(retiredTask.review.inventoryLoading, true, "a retired load cannot end the new session's load");
  assert.equal(opens.length, 2, "a retired load cannot start another load beside the new session's load");
  opens[1].resolve(opened());
  await tick();
  assert.deepEqual([opens.length, retiredTask.review.inventoryLoading], [2, false]);
  assert.equal(retiredTask.review.inventoryReviewSessionId, "6".repeat(32), "the new session's load settles");
  globalThis.inventoryHarness.openInventoryView = priorOpen;
  globalThis.inventoryHarness.getInventoryWindow = priorWindow;
}

{
  // M2-B4: a create that opens its task is a move, so a selection conflict's
  // reread, held while the user left, is not applied to the page left.
  const leftId = "task-" + "b5".repeat(16);
  const createdId = "task-" + "b6".repeat(16);
  const priorOpen = globalThis.inventoryHarness.openInventoryView;
  const priorWindow = globalThis.inventoryHarness.getInventoryWindow;
  const windowReads = [];
  const opens = [];
  let heldOpen = null;
  globalThis.inventoryHarness.openInventoryView = (taskId) => {
    opens.push(taskId);
    return heldOpen?.promise ?? Promise.resolve({...summary(), task_id:taskId});
  };
  globalThis.inventoryHarness.getInventoryWindow = (taskId, revision, offset) => {
    windowReads.push(taskId);
    return Promise.resolve(windowResponse(revision, offset));
  };
  const left = await listTask({task_id:leftId, session_id:"5".repeat(32), session_state:"completed",
    session_released:true, task_kind:"inventory", request_id:fixture.views.default.summary.request_id,
    plan_request_id:null, session_kind:"inventory"});
  probe.select(leftId); await tick();
  const review = left.review.inventoryReview;
  assert.ok(review !== null && !left.review.inventoryLoading, "the left page's Inventory review is shown");
  const shownSummary = review.summary;
  const created = defer();
  const priorCreate = globalThis.inventoryHarness.createTask;
  globalThis.inventoryHarness.createTask = () => created.promise;
  delayedSelection = defer();
  const heldSelection = delayedSelection;
  probe.pages.inventory.onSelect(review, null, true);
  await tick(false);
  heldOpen = defer();
  const conflictRead = heldOpen;
  const openBase = opens.length;
  heldSelection.resolve({...summary(), task_id:leftId, request_id:review.summary.request_id, disposition:"conflict"});
  await tick(false);
  delayedSelection = null;
  heldOpen = null;
  assert.deepEqual(opens.slice(openBase), [leftId], "the conflict rereads the left page's publication");
  probe.create();
  created.resolve({task_id:createdId});
  await tick(false);
  assert.ok(probe.task(createdId), "the create completed");
  const replyBase = windowReads.length;
  conflictRead.resolve({...summary(), task_id:leftId});
  await tick(false);
  assert.deepEqual(windowReads.slice(replyBase), [], "a held Inventory reply for the page a create left is not applied");
  assert.equal(review.summary, shownSummary);
  globalThis.inventoryHarness.createTask = priorCreate;
  globalThis.inventoryHarness.openInventoryView = priorOpen;
  globalThis.inventoryHarness.getInventoryWindow = priorWindow;
}

{
  // M2-B4: leaving a task, for Settings or another task, cancels its pending
  // automatic review, so none fires for the task the user left.
  const active = (taskId, session) => ({task_id:taskId, session_id:session, session_state:"active",
    session_released:false, task_kind:"inventory", request_id:"c".repeat(32), plan_request_id:null,
    session_kind:"inventory"});
  const watchedSummary = active("task-" + "b7".repeat(16), "b7".repeat(16));
  const otherSummary = active("task-" + "b8".repeat(16), "b8".repeat(16));
  retained.push(otherSummary);
  const watched = await listTask(watchedSummary);
  const other = probe.task(otherSummary.task_id);
  for (const [destination, leave] of [["Settings", () => probe.settings()], ["another task", () => probe.select(other.id)]]) {
    probe.select(watched.id); await tick(false);
    app.scheduleAutomaticReview(watched);
    assert.notEqual(watched.review.cadence.automaticReviewTimer, null, "the shown task's automatic review is pending");
    const reviewedAt = watched.review.cadence.automaticReviewAt;
    leave();
    assert.equal(watched.review.cadence.automaticReviewTimer, null,
      `leaving for ${destination} cancels the left task's automatic review`);
    await advanceClock(1000);
    assert.equal(watched.review.cadence.automaticReviewAt, reviewedAt,
      `no automatic review fires for a task left for ${destination}`);
  }

  // Progress arriving after a terminal record and a list captured before
  // release must preserve both the terminal snapshot and released custody.
  const terminal = {...otherSummary, session_state:"completed", lifecycle_state:"completed",
    phase:null, session_progress:null, active_item:null, terminal_result:null,
    presentation:{item_percent:null, indeterminate:false}};
  update(other, otherSummary.session_id, terminal);
  const beforeRelease = defer();
  globalThis.inventoryHarness.listTasks = () => beforeRelease.promise;
  await requestList();
  release(other, otherSummary.session_id);
  globalThis.inventoryHarness.listTasks = () => defer().promise;
  beforeRelease.resolve({tasks:[watchedSummary, {...otherSummary, session_state:"completed"}]});
  await tick();
  update(other, otherSummary.session_id, {...terminal,
    session_state:"active", lifecycle_state:"running", session_progress:"continuation"});
  assert.deepEqual({released:other.snapshot.sessionReleased, state:taskSessionState(other),
    snapshot:other.snapshot.snapshot.session_state},
    {released:true, state:"completed", snapshot:"completed"}, "stale list and progress cannot undo release or terminal evidence");

  // A Plan read proving execution prompts a second list without another
  // local start. Hold any retry so it cannot repair an obsolete paint.
  Object.assign(otherSummary, {session_state:"completed", session_released:true});
  retained.push(watchedSummary);
  const plan = {task_id:"task-" + "b9".repeat(16), session_id:"ba".repeat(16),
    request_id:"bb".repeat(16), plan_request_id:"bb".repeat(16), task_kind:"sync-plan",
    session_kind:"sync-plan", session_state:"completed", session_released:true, execution_session_id:null};
  const planTask = await listTask(plan);
  const executing = {...plan, session_id:"bc".repeat(16), execution_session_id:"bc".repeat(16),
    session_kind:"sync-execution", request_id:"bd".repeat(16), session_state:"active", session_released:false};
  const replacement = {...watchedSummary, session_id:"be".repeat(16), request_id:"bf".repeat(16)};
  const older = defer(), newer = defer();
  globalThis.inventoryHarness.listTasks = () => older.promise;
  await requestList();
  const firstRead = listRequests;
  globalThis.inventoryHarness.listTasks = () => newer.promise;
  await readExecutionFact(planTask, plan.request_id, {session_id:executing.session_id, execution_revision:1,
    result:null, refusal:null});
  assert.equal(listRequests, firstRead + 1, "Plan evidence requests a new list before the old reply arrives");
  globalThis.inventoryHarness.listTasks = () => defer().promise;
  newer.resolve({tasks:[executing, replacement]});
  await tick();
  assert.equal(watched.snapshot.sessionId, replacement.session_id);
  assert.equal(probe.task(other.id), undefined);
  const replacementDrains = drains.length;
  older.resolve({tasks:[plan, watchedSummary, otherSummary]});
  await tick();
  assert.equal(watched.snapshot.sessionId, replacement.session_id, "an older list cannot undo a replacement");
  assert.equal(probe.task(other.id), undefined, "an older list cannot resurrect a removed task");
  assert.equal(drains.length, replacementDrains, "discarding the old list attaches no obsolete drains");

  update(watched, watchedSummary.session_id, {...terminal, ...watchedSummary, session_state:"completed"});
  release(watched, watchedSummary.session_id);
  assert.equal(taskSessionState(watched), "active", "a retired drain cannot end the replacement");
  assert.equal(watched.snapshot.sessionReleased, false);
}
process.stdout.write("ok\n");
