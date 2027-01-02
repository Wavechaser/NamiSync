import { assetModules, settingsStub } from "./asset_modules.mjs";
import { FakeElement, importAsset, installFakeDom } from "./fake_dom.mjs";
import { join } from "node:path";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { taskProbe } from "./task_probe.mjs";
import { fakeRecoveryHandle } from "./fake_recovery_handle.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";

const { cause, causeCodes, ERROR_MESSAGES, wording } = await import(pathToFileURL(join(process.argv[2], "causes.js")).href);
const { executionExists } = await import(pathToFileURL(join(process.argv[2], "task_record.js")).href);
const { slot } = await import(pathToFileURL(join(process.argv[2], "read_token.js")).href);
// Every render's message holders are null or table causes (cause_holders.mjs).
installCauseHolderCheck(causeCodes());
// Sentinel causes: holders carry causes, recognised by identity or their wording.
const SETUP_CHECK_SENTINEL = cause("outcome_unavailable");
const CREATE_FIXED_SENTINEL = cause("outcome_invalid_result");
const CLOSE_FIXED_SENTINEL = cause("outcome_unconfirmed");
const PLAN_FIXED_SENTINEL = cause("outcome_unconfirmed");
const NEWER_MESSAGE_SENTINEL = cause("plan_again_wait");

const TASK_A = `task-${"a".repeat(32)}`;
const TASK_B = `task-${"b".repeat(32)}`;
const TASK_C = `task-${"c".repeat(32)}`;
const CHOICE = (digit) => `slot-${digit.repeat(32)}`;
const DEFAULT_OPTIONS = Object.freeze({
  filters: [],
  deletion_policy: "trash",
  trash_on_update: false,
  preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
  propagate_source_casing: false,
  verify_after_execute: false,
});
const EMPTY_RECENTS = Object.freeze({ sources: [], targets: [], pairs: [] });

class ElementFake extends FakeElement {
  constructor(textContent = "") { super("div", globalThis.document); this.textContent = textContent; }
}

globalThis.HTMLElement = FakeElement;
globalThis.HTMLSelectElement = FakeElement;


function turns(count = 12) {
  return Promise.all(Array.from({ length: count }, async () => Promise.resolve()));
}

async function until(predicate, label) {
  for (let index = 0; index < 200; index += 1) {
    if (predicate()) return;
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
  throw new Error(`setup app probe timed out: ${label}`);
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((accept, refuse) => { resolve = accept; reject = refuse; });
  return { promise, resolve, reject };
}

// The check resolves the original delivery, never a second adoption promise.
function delayedOriginal(onDelayed, complete) {
  const original = deferred();
  const recovery = fakeRecoveryHandle({ state: "submitting", canCheck: false,
    message: null, check: async () => {
    original.resolve(await complete());
  } });
  onDelayed(recovery);
  recovery.state = "unavailable";
  recovery.canCheck = true;
  recovery.message = SETUP_CHECK_SENTINEL;
  onDelayed(recovery);
  return original.promise;
}

function defaultSnapshot() {
  return {
    setup_state: "default",
    task_kind: null,
    source: null,
    target: null,
    root: null,
    options: structuredClone(DEFAULT_OPTIONS),
    plan_again: null,
    can_edit: false,
  };
}

function summary(taskId = TASK_A) {
  return {
    task_id: taskId,
    session_id: null,
    session_state: null,
    session_released: false,
    task_kind: null,
    request_id: null,
    plan_request_id: null,
    session_kind: null,
    execution_session_id: null,
  };
}

function choice(purpose, digit, display = `${purpose}-display`) {
  return {
    purpose,
    state: "resolved",
    choice_id: CHOICE(digit),
    continuation_id: null,
    display,
    location_id: digit,
    candidates: [],
    detail: null,
  };
}

let scenarioId = 0;
async function loadScenario({
  snapshot = defaultSnapshot(), recents = EMPTY_RECENTS, initialSummary = summary(), extra = [], later = [],
} = {}) {
  scenarioId += 1;
  const app = new ElementFake();
  const status = new ElementFake("Starting...");
  status.dataset.state = "starting"; // index.html's starting marker
  const theme = new ElementFake();
  const themeRefresh = new ElementFake();
  themeRefresh.addEventListener = () => {};
  const body = new ElementFake();
  const windowListeners = new Map();
  globalThis.document = {
    documentElement: new ElementFake(),
    body,
    querySelector(selector) {
      return selector === "#app" ? app : selector === "#host-status" ? status
        : selector === "#theme-refresh" ? themeRefresh : theme;
    },
  };
  globalThis.window = {
    chrome: { webview: {} },
    addEventListener(name, callback) {
      const values = windowListeners.get(name) ?? [];
      values.push(callback);
      windowListeners.set(name, values);
    },
  };
  const harness = {
    probe: taskProbe(),
    callbacks: null,
    railCallbacks: null,
    createStates: [],
    model: null,
    task: null,
    drains: [],
    calls: [],
    snapshot,
    recents: structuredClone(recents),
    recentProbes: 0,
    defaultReads: 0,
    probeRecentPairs() {
      harness.recentProbes += 1;
      return Promise.resolve({ ledger_instance: harness.recents.pairs[0]?.source.ledger_instance, pairs: harness.recents.pairs.map((pair) => ({
        mapping_id: pair.mapping_id, source_id: pair.source.location_id,
        target_id: pair.target.location_id, source_state: "resolved", target_state: "resolved",
      })) });
    },
    windowListeners,
    listTasks: () => Promise.resolve({ tasks: [...extra, initialSummary, ...later] }),
    confirmations: [],
    readSetup(taskId = null) {
      if (taskId === null) harness.defaultReads += 1;
      return Promise.resolve({
        task_id: taskId,
        snapshot: taskId === null ? defaultSnapshot() : harness.snapshot,
        recents: taskId === null ? harness.recents : null,
      });
    },
    admitLocation(purpose, candidate) {
      harness.calls.push(["admit", purpose, structuredClone(candidate)]);
      return Promise.resolve(choice(purpose, purpose === "target" ? "2" : "1"));
    },
    pickFolder(purpose) {
      harness.calls.push(["pick", purpose]);
      return Promise.resolve(choice(purpose, "3"));
    },
    prepareSetup(options) {
      harness.calls.push(["prepare", structuredClone(options)]);
      return Promise.resolve(structuredClone(options));
    },
    createTask() {
      harness.calls.push(["create"]);
      return Promise.resolve({ task_id: TASK_B });
    },
    closeTask(...values) {
      harness.calls.push(["close", ...values]);
      return Promise.resolve({ disposition: "closed" });
    },
    startPlan(...values) {
      harness.calls.push(["start-plan", ...values]);
      return Promise.resolve({ task_id: values[0], request_id: "4".repeat(32), session_id: "5".repeat(32) });
    },
    startInventory(...values) {
      harness.calls.push(["start-inventory", ...values]);
      return Promise.resolve({ task_id: values[0], request_id: "6".repeat(32), session_id: "7".repeat(32) });
    },
    openPlanView() { throw new Error("unused openPlanView"); },
    openInventoryView: () => Promise.reject(new Error("unused inventory read")),
    getInventoryWindow: () => Promise.reject(new Error("unused inventory read")),
    getPlanWindow: () => Promise.reject(new Error("unused plan read")),
    cancelTaskSession(taskId, sessionId) {
      harness.calls.push(["stop", taskId, sessionId]);
      return Promise.resolve({ code: "accepted", session_id: sessionId, before: "running", after: "canceling",
        detail: "cancellation requested", accepted: true });
    },
    planAgain(...values) {
      harness.calls.push(["plan-again", ...values]);
      return Promise.resolve({ task_id: TASK_B, request_id: "8".repeat(32), session_id: "9".repeat(32) });
    },
  };
  globalThis.setupAppHarness = harness;

  const renderSource = `
    export const renderText = (element, value) => { element.textContent = value; };
    export const formatByteCount = (value) => String(value);
  `;
  const bridgeBaseSource = `
    const harness = globalThis.setupAppHarness;
    export class BridgeTransportError extends Error {}
    export class OutcomeUnavailableError extends BridgeTransportError {}
    export class StartPlanUncertainError extends BridgeTransportError {}
    export class TaskCreateUncertainError extends BridgeTransportError {}
    export class TaskCloseUncertainError extends BridgeTransportError {}
    harness.BridgeTransportError = BridgeTransportError;
    harness.OutcomeUnavailableError = OutcomeUnavailableError;
    harness.StartPlanUncertainError = StartPlanUncertainError;
    harness.TaskCreateUncertainError = TaskCreateUncertainError;
    harness.TaskCloseUncertainError = TaskCloseUncertainError;
    export const acknowledgeShellReady = async () => {
      harness.closeAtReady = globalThis.namiCloseBatch;
      return { acknowledged: true };
    };
    export const admitLocation = (...args) => harness.admitLocation(...args);
    export const closeTask = (...args) => harness.closeTask(...args);
    export const closeTasks = () => Promise.reject(new Error("unused bulk close"));
    export const createTask = (...args) => harness.createTask(...args);
    export const echoReadiness = () => Promise.resolve({ acknowledged: true });
    export const listTasks = () => harness.listTasks();
    export const getExecutionDetail = () => Promise.reject(new Error("unused"));
    export const mutateInventoryHighlight = () => Promise.reject(new Error("unused inventory highlight"));
    export const setInventoryHighlightedSelection = () => Promise.reject(new Error("unused inventory selection"));
    export const openInventoryView = (...args) => harness.openInventoryView(...args);
    export const updateInventoryView = () => Promise.reject(new Error("unused inventory read"));
    export const shellAction = () => { throw new Error("unexpected shell action"); };
    export const getInventoryWindow = (...args) => harness.getInventoryWindow(...args);
    export const getInventoryDetail = () => Promise.reject(new Error("unused inventory read"));
    export const getInventoryItemAnchor = () => Promise.reject(new Error("unused inventory read"));
    export const getPlanOperationAnchor = () => Promise.reject(new Error("unused plan read"));
    export const getPlanWindow = (...args) => harness.getPlanWindow(...args);
    export const refreshInventory = () => Promise.reject(new Error("unused inventory action"));
    export const acknowledgeInventory = () => Promise.reject(new Error("unused inventory action"));
    export const restoreInventory = () => Promise.reject(new Error("unused inventory action"));
    export const markBridgeOperational = () => {};
    export const pickFolder = (...args) => harness.pickFolder(...args);
    export const planAgain = (...args) => harness.planAgain(...args);
    export const replaceTask = (...args) => harness.replaceTask(...args);
    export const prepareSetup = (...args) => harness.prepareSetup(...args);
    export const probeRecentPairs = () => harness.probeRecentPairs();
    export const startComparison = (...args) => harness.startComparison(...args);
    export const startStorage = (...args) => harness.startStorage(...args);
    export const getStorageWindow = (...args) => harness.getStorageWindow(...args);
    export const openStorageView = (...args) => harness.openStorageView(...args);
    export const updateStorageView = (...args) => harness.updateStorageView(...args);
    export const comparisonBlocker = (...args) => harness.comparisonBlocker(...args);
    export const getComparisonDetail = (...args) => harness.getComparisonDetail(...args);
    export const getComparisonWindow = (...args) => harness.getComparisonWindow(...args);
    export const openComparisonView = (...args) => harness.openComparisonView(...args);
    export const reviewAdoption = (...args) => harness.reviewAdoption(...args);
    export const commitAdoption = (...args) => harness.commitAdoption(...args);
    export const updateComparisonView = (...args) => harness.updateComparisonView(...args);
    export const readVolumes = () => { throw new Error("unexpected volume read"); };
    export const editSetup = (...args) => harness.editSetup(...args);
    export const readSetup = (...args) => harness.readSetup(...args);
    export const openSavedTask = (...args) => harness.openSavedTask(...args);
    export const startInventory = (...args) => harness.startInventory(...args);
    export const startPlan = (...args) => harness.startPlan(...args);
    export const startTaskDrain = (...args) => {
      if (harness.startTaskDrain) return harness.startTaskDrain(...args);
      const drain = { args, stopped: false };
      harness.drains.push(drain);
      return () => { drain.stopped = true; };
    };
    export const whenBridgeApiReady = () => Promise.resolve();
    // scenario ${scenarioId}
  `;
  const panelSource = `
    const harness = globalThis.setupAppHarness;
    export function createWorkPanel(callbacks, planCallbacks, _settings, inventoryCallbacks) {
      harness.probe.panels(callbacks);
      harness.callbacks = callbacks;
      harness.pages = { "sync-plan": planCallbacks, inventory: inventoryCallbacks };
      return {
        setupSelector: Object.assign(new HTMLElement("div", document), { hidden: true }),
        element: new HTMLElement("div", document),
        render(task, view) { harness.task = task; harness.draft = null; harness.model = task?.attempts.start.form ?? null; harness.setup = view?.setup ?? null; harness.settingsVisible = false; harness.historyVisible = false; },
        renderDraft(task, form, view) { harness.task = task; harness.draft = { form, view }; harness.model = null; },
        renderSettings() { harness.settingsVisible = true; },
        renderHistory() { harness.historyVisible = true; },
        focusPreviousRun() { (harness.previousRunFocus ??= []).push([harness.historyVisible, harness.task.id]); },
      };
    }
    // scenario ${scenarioId}
  `;
  const railSource = `
    const harness = globalThis.setupAppHarness;
    export function createTaskRail(callbacks) {
      harness.probe.rail(callbacks);
      harness.railCallbacks = callbacks;
      return {
        element: new HTMLElement("div", document),
        render(tasks, _selected, creating, _settingsVisible, _bulkControl, views, membership, batchControl) {
          harness.membership = membership;
          Object.assign(harness, { batchControl, bulk: _bulkControl });
          globalThis.causeHolderCheck([tasks, creating, _bulkControl, views]);
          harness.probe.render(...arguments);
          harness.railViews = views;
          harness.createStates.push(creating);
          harness.railTasks = tasks;
          harness.dispatchedPlanningRendered = tasks.some((task) =>
            task.attempts.start.form?.attempt?.kind === "sync-plan" && task.attempts.start.form.attempt.dispatched
            && task.attempts.start.form.attempt.running);
        },
      };
    }
    // scenario ${scenarioId}
  `;
  const readinessSource = `
    export const installReadinessReceiver = () => ({
      revision: () => 0,
      whenReceivedAfter: () => Promise.resolve("0".repeat(32)),
    });
  `;
  const appearanceSource = "export const installAppearanceReceiver = () => ({});";
  const themeSource = `
    export const installCombobox = () => ({});
    export const installThemeCombobox = (root) => root;
    export const installThemeSelector = () => ({
      invalidate() {}, refresh() { return Promise.resolve(); }, open() {},
    });
  `;
  const executionConfirmationSource = `
    const harness = globalThis.setupAppHarness;
    export const createExecutionConfirmation = (_roots, options = {}) => ({ element: new HTMLElement("div", document),
      show(request) {
        const shown = { id: options.id, open: true, ...request };
        harness.confirmations.push(shown);
        return () => { shown.open = false; };
      },
      update(request) { Object.assign(harness.confirmations.findLast(({ id }) => id === options.id), request); } });
    // scenario ${scenarioId}
  `;
  const real = await assetModules(process.argv[2]);
  const bridgeSource = bridgeBaseSource + `
    export const controlAllTasks = (...args) => harness.controlAllTasks(...args);
    export const controlIntegrity = () => { throw new Error("unused controlIntegrity"); };
    export const controlExecution = () => { throw new Error("unused controlExecution"); };
    export const cancelTaskSession = (...args) => harness.cancelTaskSession(...args);
    export const getPlanAnchor = () => { throw new Error("unused getPlanAnchor"); };
    export const getPlanDetail = () => { throw new Error("unused getPlanDetail"); };
    export const revealPlanMove = () => { throw new Error("unused revealPlanMove"); };
    export const mutatePlanSelection = () => { throw new Error("unused mutatePlanSelection"); };
    export const mutatePlanScope = () => { throw new Error("unused mutatePlanScope"); };
    export const mutatePlanHighlight = () => { throw new Error("unused mutatePlanHighlight"); };
    export const mutatePlanHighlightedSelection = () => { throw new Error("unused mutatePlanHighlightedSelection"); };
    export const openPlanView = (...args) => harness.openPlanView(...args);
    export const updatePlanView = () => { throw new Error("unused updatePlanView"); };
    export const startExecution = () => { throw new Error("unused startExecution"); };
    export const startInventoryIntegrity = () => { throw new Error("unused startInventoryIntegrity"); };
    export const setInventorySelection = () => { throw new Error("unused setInventorySelection"); };
    export class TerminalPresentationError extends BridgeTransportError {};
    export class TerminalSessionReleaseError extends BridgeTransportError {};
  `;
  const modules = await assetModules(process.argv[2], {
    "bridge.js": bridgeSource, "panels.js": panelSource, "rail.js": railSource,
    "row_menu.js": "export function installPathMenus() {}",
    "readiness.js": readinessSource, "appearance.js": appearanceSource, "theme.js": themeSource,
    "execution_confirmation.js": executionConfirmationSource, "render.js": renderSource,
    "close_finished.js": 'export const createCloseFinishedConfirmation = () => { throw new Error("unused close dialog"); };',
    "settings.js": settingsStub,
    "history.js": 'export const createHistoryPage = (createCommands) => { createCommands(() => {}); return {element:new HTMLElement("section",document),enter(){ globalThis.setupAppHarness.historyEntries = (globalThis.setupAppHarness.historyEntries ?? 0) + 1; },enterRun(origin){ globalThis.setupAppHarness.historyOrigins = [...globalThis.setupAppHarness.historyOrigins ?? [], origin]; },tasksChanged(){ globalThis.setupAppHarness.historyTasks = globalThis.setupAppHarness.historyOrigins?.map((taskId) => globalThis.setupAppHarness.history.taskOpen(taskId)); }}; };',
    // History's owner as app.js composes it: the probe acts as History's Open in Setup.
    "history_commands.js": 'export function createHistoryCommands(deps) { globalThis.setupAppHarness.history = deps; return {enter(){}}; }',
    "data.js": 'export const DATA_CONFIRMATIONS = {}; export const createDataPage = (createCommands) => { createCommands(() => {}, () => {}); return {element:new HTMLElement("section",document),enter(){}}; };',
    // Data's owner as app.js composes it: the probe acts as a restore that ended.
    "data_commands.js": 'export const createDataCommands = (deps) => { globalThis.setupAppHarness.data = deps; return {}; };',
    "about.js": 'export const installAboutNotices = () => ({element:new HTMLElement("div",document)});',
    "view_selector.js": 'export const createViewSelector = () => ({element:new HTMLElement("div",document),render(){}});',
    "task_status.js": `export * from ${JSON.stringify(real.url("task_status.js"))};`,
    "review_status.js": `export * from ${JSON.stringify(real.url("review_status.js"))};`,
  });
  await modules.load("app.js");
  await until(() => harness.model !== null, "initial Setup read");
  return harness;
}

const cases = new Map();

const comparing = {
  ...summary(), session_id:"a".repeat(32), request_id:"3".repeat(32), session_state:"active",
  session_kind:"comparison", task_kind:"comparison",
};
const comparisonForm = () => ({...defaultSnapshot(), setup_state:"frozen", task_kind:"comparison", record:true,
  source:{display:"C:\\A"}, target:{display:"C:\\B"}, options:null});

const scanningStorage = {...comparing, session_kind:"storage", task_kind:"storage"};
const storageForm = () => ({...defaultSnapshot(), setup_state:"frozen", task_kind:"storage",
  root:{display:"C:\\"}, options:null});

cases.set("storage-view", async () => {
  const h = await loadScenario({snapshot:storageForm(),
    initialSummary:{...scanningStorage, session_state:"completed", session_released:true}});
  installFakeDom();
  const {createBrowsePanel} = await importAsset(process.argv[2], "comparison.js");
  const root = {view_revision:0, sort_column:"filename", sort_direction:"ascending", crumbs:[], chart_root:null, siblings:[],
    chart:[{node_id:"photos", parent_id:null, name:"phot\u202Eos", depth:0, offset:"0", size:"80", logical:"16", unread:false},
      {node_id:null, parent_id:null, name:null, depth:0, offset:"80", size:"20", logical:"12", unread:false}],
    size:"100", logical:"28", scanned:"90", files:12, folders:3, unread:true, volume:true, used:"150", capacity:"200", total:5};
  const pages = [], scans = [], moves = [];
  for (const [patch, figures, reason] of [
    [{scanned:null, link_error:"id-limit"}, /50 B free.*150 B used of 200 B/, /hard-link tracking.*memory limit.*Folder totals/i],
    [{scanned:null, link_error:"missing-id"}, /50 B free.*150 B used of 200 B/, /file IDs.*unavailable/i],
    [{used:"60"}, /90 B scanned.*140 B free.*60 B used of 200 B/, /exceeds.*used/i],
    [{used:null, capacity:null}, /90 B scanned/, /drive.*unavailable/i],
    [{scanned:null, used:null, capacity:null}, /100 B on disk/, /drive.*unavailable/i],
  ]) {
    const sample = createBrowsePanel({
      ...h.callbacks, openStorageView:async () => ({...root, unread:false, total:0, ...patch}),
      getStorageWindow:async () => ({view_revision:0, offset:0, total:0, rows:[]}),
    }, {expanded:true}, "storage");
    sample.render(h.task, h.railViews.get(TASK_A));
    await turns();
    const note = sample.element.querySelector(".nami-plan-review__status");
    const totals = sample.element.querySelector(".nami-storage__stats").textContent;
    assert.ok(sample.element.querySelector(".nami-icicle").inert);
    assert.match(totals, figures);
    assert.doesNotMatch(totals, /—|other used/);
    assert.equal(note.getAttribute("role"), "status");
    const summary = sample.element.querySelector(".nami-plan-review__plan").querySelector(".nami-plan-review__summary");
    assert.ok(!summary.hidden && summary.contains(note));
    assert.match(note.textContent, reason);
    if (patch.link_error !== "id-limit") assert.doesNotMatch(note.textContent, /memory limit/);
    sample.suspend();
  }
  let current = root;
  const panel = createBrowsePanel({
    ...h.callbacks, openStorageView:async () => current, scanStorage:path => scans.push(path),
    updateStorageView:async (_task, revision, sort, focus) => {
      moves.push([revision, sort.sortColumn, focus]);
      const next = {...root, view_revision:revision+1, sort_column:sort.sortColumn, sort_direction:sort.sortDirection};
      if (focus) Object.assign(next, {crumbs:[{node_id:focus,name:"photos"}], files:11, folders:0, chart:[],
        volume:false, scanned:null, used:null, capacity:null, size:"80", logical:"16", limited:true, changed:true, sort_column:"size", sort_direction:"descending", total:2});
      const failure = {2:"unavailable", 3:"incomplete", 4:"unsupported-name", 6:"timeout"}[revision];
      if (failure) Object.assign(next, {listing_error:failure, total:0, limited:false, changed:false});
      return current = next;
    },
    getStorageWindow(_task, revision, offset, limit, anchor) {
      assert.deepEqual([offset, limit], [0, 256]);
      pages.push({reply:deferred(), revision, anchor});
      return pages.at(-1).reply.promise;
    },
  }, {expanded:true}, "storage");
  const show = () => panel.render(h.task, h.railViews.get(TASK_A));
  const rows = panel.element.querySelector(".nami-plan-review__rows");
  const list = panel.element.querySelector(".nami-plan-review__list");
  list.clientHeight = 250;
  list.clientWidth = 350;
  const button = label => panel.element.querySelectorAll("button").find(b => b.textContent === label || b.ariaLabel === label);
  function respond(i, ...entries) {
    const {revision, anchor, reply} = pages[i];
    reply.resolve({view_revision:revision, offset:0, total:entries.length, anchor_node_id:anchor, anchor_visible_index:null,
      rows:entries.map(([kind, display, size, fields], index) => ({
        node_id:display, visible_index:index, display, kind, size, logical:"16", is_container:kind === "folder", depth:0,
        files:0, folders:0, modified:null, position_in_set:index+1, set_size:entries.length,
        parent_visible_index:null, first_child_visible_index:null, expanded:null, ...fields,
      }))});
  }
  const folder = ["folder", "photos", "80", {files:11, unread:true}];
  const modified = String(BigInt(new Date(2026, 6, 8, 9, 5, 43).getTime()) * 1000000n);
  const file = ["file", "temp", "20", {owned:true, cloud:true, modified}];
  const gaps = [["skipped", "link", null, {unread:true, logical:null}],
    ["folder", "denied", null, {unread:true, logical:null}], ["file", "sparse", "0"]];
  show();
  await turns();
  panel.suspend();
  show();
  await turns();
  respond(1, folder, file, ...gaps);
  await turns();
  respond(0, ["file", "obsolete", "2"], file);
  await turns();
  assert.ok(!rows.textContent.includes("obsolete") && rows.textContent.includes("photos"), panel.element.textContent);
  assert.match(rows.textContent, /NamiSync.*Cloud/);
  assert.match(panel.element.textContent, /Some entries were skipped or couldn’t be read/);
  for (const label of ["Partial", "Unreadable", "Not scanned"]) assert.ok(rows.textContent.includes(label));
  assert.match(panel.element.textContent, /100 B on disk.*90 B scanned.*60 B other used.*50 B free.*150 B used of 200 B/);
  assert.ok(!rows.querySelector(".nami-progress"));
  assert.equal(rows.querySelector(".nami-tree-row").ariaDescription, "80% of scanned folder");
  const chart = panel.element.querySelector(".nami-icicle");
  assert.ok(chart.inert && !button("Show chart").hidden);
  button("Show chart").dispatch("click");
  assert.deepEqual(panel.element.querySelectorAll(".nami-plan-review__sort").map(b => b.textContent),
    ["Name", "Size", "Modified", "Contents"]);
  const [photos, temp] = rows.querySelectorAll(".nami-tree-row");
  assert.equal(photos.children[2].textContent, "—");
  assert.equal(photos.children[3].textContent, "11 files, 0 folders");
  assert.equal(temp.children[2].textContent, "2026-07-08 09:05");
  assert.equal(temp.children[2].title, temp.children[2].textContent);
  assert.ok(!chart.inert && chart.querySelector("svg").ariaHidden === "true");
  assert.match(chart.textContent, /phot⟦U\+202E⟧os/);
  assert.deepEqual(rows.querySelectorAll(".nami-file-row__name").map(cell => cell.title),
    ["photos Partial", "temp NamiSync · Cloud", "link Not scanned", "denied Unreadable", "sparse"]);
  assert.match(rows.querySelectorAll(".nami-storage__size").at(-1).title, /0 bytes on disk.*Logical size: 16 B/);
  assert.ok(button("Back").disabled);
  const [drive, folderBlock, otherBlock] = chart.querySelectorAll("g");
  const [gap, free] = chart.querySelectorAll("button");
  assert.equal(folderBlock.dataset.distance, "1");
  assert.match(drive.textContent, /C:.*100 B/);
  assert.match(folderBlock.textContent, /Logical size: 16 B/);
  assert.deepEqual([drive, folderBlock, otherBlock].map(item => item.querySelector("rect").style.height),
    ["100%", "80%", "20%"]);
  const weights = () => [chart.querySelector("svg"), gap, free].map(item => item.style.flexGrow);
  assert.deepEqual(weights(), [90, 60, 50]);
  assert.match(gap.textContent, /Other used space.*60 B/);
  assert.match(free.textContent, /Free space.*50 B/);
  drive.dispatch("click");
  gap.dispatch("click");
  assert.deepEqual(weights(), [1, 0, 0]);
  free.dispatch("click");
  assert.deepEqual(weights(), [90, 60, 50]);
  const row = rows.querySelector(".nami-tree-row");
  assert.match(row.querySelector(".nami-storage__size").title, /80 bytes on disk.*80%.*Logical size: 16 B/);
  row.dispatch("pointerenter");
  assert.ok(folderBlock.classList.contains("on-path"));
  row.dispatch("pointerleave");
  assert.ok(!folderBlock.classList.contains("on-path"));
  folderBlock.dispatch("pointerenter");
  assert.ok(row.classList.contains("nami-storage__match"));
  folderBlock.dispatch("pointerleave");
  otherBlock.dispatch("click");
  assert.equal(moves.length, 0);
  assert.ok(!button("Adopt checksums") && !button("Send to Sync"));
  const sizeSort = panel.element.querySelector("[data-sort-column=size]");
  sizeSort.dispatch("click");
  await turns();
  respond(2, file, folder, ...gaps);
  await turns();
  assert.deepEqual(moves, [[0, "size", null]]);
  chart.querySelectorAll("g")[1].dispatch("click");
  await turns();
  respond(3, ["file", "big", "60"], ["omitted", "Other files", "21", {files:10}]);
  await turns();
  assert.ok(sizeSort.disabled);
  assert.match(chart.querySelector(".is-current").textContent, /photos.*80 B/);
  assert.match(panel.element.querySelector(".nami-plan-review__plan").textContent, /Changed since scan.*only descending size order/);
  assert.match(rows.textContent, /10 other files.*21 B/);
  button("Rescan").dispatch("click");
  assert.deepEqual(scans, ["C:\\photos"]);
  button("Back").dispatch("click");
  await turns();
  respond(4);
  await turns();
  assert.match(panel.element.textContent, /folder is unavailable or has changed/);
  assert.ok(button("Compare").disabled);
  assert.match(panel.element.textContent, /100 B on disk/);
  assert.ok(!button("Rescan").disabled && !button("Forward").disabled && !sizeSort.disabled);
  for (const [revision, reason] of [[3, /couldn’t read all entry details/], [4, /name NamiSync doesn’t support/]]) {
    assert.ok(!button("Retry").hidden && !button("Retry").disabled);
    button("Retry").dispatch("click");
    assert.ok(button("Retry").disabled);
    await turns();
    respond(revision + 2);
    await turns();
    assert.deepEqual(moves.at(-1), [revision, "size", null]);
    assert.match(panel.element.textContent, reason);
    assert.match(rows.textContent, /File list unavailable/);
    assert.ok(!button("Forward").disabled);
  }
  button("Retry").dispatch("click");
  await turns();
  respond(7, folder, file, ...gaps);
  await turns();
  assert.ok(button("Retry").hidden && rows.textContent.includes("photos"));
  assert.deepEqual(scans, ["C:\\photos"]);
  button("Forward").dispatch("click");
  await turns();
  respond(8);
  await turns();
  assert.match(panel.element.textContent, /Listing files took too long/);
  assert.ok(!button("Retry").hidden && !button("Compare").disabled);
  button("Compare").dispatch("click");
  assert.deepEqual([h.model.browse.a, h.model.browse.home], ["C:\\photos", true]);
  panel.suspend();
  const {createStorageChart} = await importAsset(process.argv[2], "storage_chart.js");
  const preview = document.createElement("span");
  document.createElement("nav").append(preview);
  const plot = createStorageChart(rows, assert.fail, preview);
  plot.render({...root, used:"60", unread:true}, null, "C:\\", {});
  const blocks = plot.card.querySelectorAll("g");
  assert.deepEqual(blocks.map(item => [item.dataset.kind, item.querySelector("rect").style.height]),
    [["root", "100%"], ["folder", "80%"], ["other", "20%"]]);
  assert.equal(plot.card.querySelectorAll("button").length, 0);
  plot.render({...root, size:"0", chart:[], scanned:"0", used:"0"}, null, "C:\\", {});
  assert.deepEqual(plot.card.querySelectorAll("button").map(b => b.textContent), ["Free space200 B"]);
  for (const patch of [{capacity:null, used:null}, {capacity:null, used:null, scanned:null}, {scanned:null}]) {
    plot.render({...root, ...patch}, null, "C:\\", {});
    assert.deepEqual(plot.card.querySelectorAll("g").map(g => g.dataset.kind), ["root", "folder", "other"]);
    assert.equal(plot.card.querySelectorAll("button").length, 0);
  }
  const gib = n => String(BigInt(n) << 30n);
  const chart75 = [{...root.chart[1], offset:"0", size:gib(75), logical:root.logical}];
  plot.render({...root, chart:chart75, size:gib(75), capacity:gib(100), used:gib(80), scanned:gib(60)}, null, "C:\\", {});
  const example = plot.card.querySelectorAll("g");
  assert.deepEqual(example.map(g => [g.dataset.kind, g.querySelector("rect").style.height]),
    [["root", "100%"], ["other", "100%"]]);
  assert.deepEqual(plot.card.children.map(item => item.style.flexGrow), [60, 20, 20].map(n => Number(gib(n))));
  assert.match(example[0].textContent, /75.00 GiB/);
  const travel = [];
  const context = createStorageChart(rows, id => travel.push(id), preview);
  const crumbs = [{node_id:"album", name:"Album"}, {node_id:"day", name:"Day"}];
  const nested = {...root, volume:false, scanned:null, capacity:null, used:null, size:"60", chart_root:root, crumbs,
    chart:[{...root.chart[0], ...crumbs[0]}, root.chart[1],
      {...root.chart[0], ...crumbs[1], depth:1, size:"60", parent_id:"album"},
      {...root.chart[0], node_id:"sibling", name:"Sibling", depth:1, offset:"60", size:"20", parent_id:"album"},
      {...root.chart[0], node_id:"item", name:"Item", parent_id:"day", depth:2, size:"60"}]};
  context.render(nested, {nodeId:"item"}, "C:\\", {});
  const [scan, album, , day, sibling, item] = context.card.querySelectorAll("g");
  assert.deepEqual([scan, album, sibling, item].map(g => g.dataset.distance), ["2", "1", "outside", "1"]);
  assert.equal(scan.dataset.depth, "0");
  assert.equal(day.querySelector("rect").style.height, "60%");
  assert.ok(day.classList.contains("is-current") && item.classList.contains("on-path"));
  const match = document.createElement("div");
  match.classList.add("nami-tree-row");
  match.dataset.nodeId = "item";
  rows.append(match);
  context.decorate(match, {node_id:"item"});
  assert.ok(match.classList.contains("nami-storage__match"));
  sibling.dispatch("pointerenter");
  assert.equal(preview.textContent, ".. › Sibling");
  item.dispatch("pointerenter");
  assert.equal(preview.textContent, "Item");
  album.dispatch("pointerenter");
  assert.equal(preview.textContent, "");
  assert.ok(!match.classList.contains("nami-storage__match"));
  album.dispatch("pointerleave");
  assert.ok(match.classList.contains("nami-storage__match"));
  for (const g of [day, scan, album, item]) g.dispatch("click");
  assert.deepEqual(travel, [null, "album", "item"]);
  context.render({...nested, chart_root:{...nested, size:"80"}, chart:[
    {...nested.chart[2], parent_id:null, depth:0}, {...nested.chart[3], parent_id:null, depth:0}]}, null, "C:\\", {});
  assert.match(context.card.querySelector("g").textContent, /Album/);
  context.card.querySelector("g").dispatch("click");
  assert.equal(travel.at(-1), "album");
  context.render({...nested, chart_root:null, size:"0", chart:[],
    crumbs:[...crumbs, {node_id:"tiny", name:"Tiny"}]}, null, "C:\\");
  const tiny = context.card.querySelectorAll("g");
  assert.deepEqual(tiny.map(g => g.dataset.kind), ["ancestor", "ancestor", "root"]);
  assert.match(tiny[2].textContent, /Tiny.*0 B/);
  tiny[0].dispatch("click");
  tiny[1].dispatch("click");
  assert.deepEqual(travel.slice(-2), ["album", "day"]);
});

cases.set("storage-lost", async () => {
  const h = await loadScenario();
  const submitted = [];
  h.callbacks.onMode("browse");
  h.callbacks.editBrowse("a", "C:\\A");
  h.callbacks.editBrowse("record", true);
  h.callbacks.editBrowse("storage", "C:\\");
  h.startStorage = async (...args) => {
    submitted.push(args.slice(0,3));
    h.snapshot = storageForm();
    h.listTasks = async () => ({tasks:[scanningStorage]});
    throw new h.StartPlanUncertainError();
  };
  await h.callbacks.scanStorage();
  await until(() => h.model?.setup.task_kind === "storage", "recovered storage start");
  assert.deepEqual(submitted, [[TASK_A, null, "C:\\"]]);
  assert.deepEqual([h.model.browse.a, h.model.browse.record, h.model.browse.home], ["C:\\A", true, false]);
  assert.equal(h.drains.length, 1);
  assert.equal(called(h, "admit").length, 0);
  installFakeDom();
  const {createBrowsePanel} = await importAsset(process.argv[2], "comparison.js");
  const panel = createBrowsePanel(h.callbacks, {expanded:false}, "storage");
  deliver(h, liveSnapshot(scanningStorage.session_id, "running", {can_pause:false}));
  panel.render(h.task, h.railViews.get(TASK_A));
  assert.ok(!panel.element.querySelector(".nami-progress--indeterminate").hidden);
  const ended = terminalSnapshot(TASK_A, scanningStorage.session_id, 2);
  const error = "More than 1,000,000 folders. Choose a smaller folder.";
  deliver(h, {...ended, session_state:"refused", lifecycle_state:"refused",
    terminal_result:{...ended.terminal_result, error, disposition:"unrun", headline:"refused"}});
  panel.render(h.task, h.railViews.get(TASK_A));
  assert.ok(panel.element.textContent.includes(error));
  assert.ok(panel.element.querySelector(".nami-progress--indeterminate").hidden);
  panel.suspend();
});

cases.set("browse-replacement-stop", async () => {
  for (const lostUpdates of [false, true]) {
    const summary = lostUpdates ? comparing : scanningStorage;
    const h = await loadScenario({snapshot:lostUpdates ? comparisonForm() : storageForm(), initialSummary:summary});
    const id = summary.session_id;
    deliver(h, liveSnapshot(id, "held"));
    const reply = deferred();
    let stops = 0, starts = 0;
    h.cancelTaskSession = () => { stops++; return reply.promise; };
    h.startStorage = h.startComparison = async () => { starts++; throw new Error("unexpected replacement"); };
    if (lostUpdates) h.drains[0].args[3](new h.BridgeTransportError(), () => true);
    else void h.callbacks.onStop(h.task);
    h.callbacks.browseHome(true);
    if (lostUpdates) await h.callbacks.compare();
    else await h.callbacks.scanStorage();
    assert.equal(h.model.attempt, null, "no replacement behind an unavailable or pending Cancel");
    assert.equal(h.setup.browseBlock.code, lostUpdates ? "task_updates_stopped" : "browse_cancel_pending");
    if (lostUpdates) {
      h.railCallbacks.onRetryUpdates(TASK_A);
      h.drains[0].args[6](TASK_A, id);
      deliver(h, liveSnapshot(id, "held", {revision:2}));
    } else {
      reply.reject(new h.OutcomeUnavailableError());
      await turns();
      assert.equal(h.task.attempts.stop.refusal.code, "stop_unconfirmed");
    }
    assert.equal(h.setup.browseBlock, null);
    h.callbacks.editBrowse("storage", "C:\\edited");
    assert.equal(h.model.browse.storage, "C:\\edited");
    deliver(h, terminalSnapshot(TASK_A, id, 3));
    h.drains.at(-1).args[5](TASK_A, id);
    await turns();
    assert.deepEqual([stops, starts], [lostUpdates ? 0 : 1, 0]);
  }
});

cases.set("storage-resubmit", async () => {
  const h = await loadScenario({snapshot:storageForm(), initialSummary:scanningStorage});
  const submitted = [];
  deliver(h, liveSnapshot(scanningStorage.session_id, "running", {can_pause:false}));
  h.callbacks.browseHome(true);
  h.callbacks.editBrowse("a", "C:\\A");
  h.callbacks.editBrowse("b", "C:\\B");
  h.callbacks.editBrowse("record", true);
  const child = {...comparing, task_id:TASK_B, session_id:"b".repeat(32), request_id:"4".repeat(32),
    predecessor:{task_id:TASK_A, run_token:null, kept:null}};
  h.listTasks = async () => ({tasks:[{...scanningStorage, session_state:"canceled", session_released:true}]});
  h.startComparison = async (...args) => {
    submitted.push(args.slice(0,5));
    h.snapshot = comparisonForm();
    h.listTasks = async () => ({tasks:[child]});
    throw new h.StartPlanUncertainError();
  };
  await h.callbacks.compare();
  assert.deepEqual(called(h, "stop"), [["stop", TASK_A, scanningStorage.session_id]]);
  const ended = terminalSnapshot(TASK_A, scanningStorage.session_id, 2);
  deliver(h, {...ended, session_state:"canceled", lifecycle_state:"canceled",
    terminal_result:{...ended.terminal_result, headline:"canceled", canceled:true}});
  await turns();
  assert.deepEqual(submitted, []);
  h.drains.at(-1).args[5](TASK_A, scanningStorage.session_id);
  await until(() => h.model?.setup.task_kind === "comparison", "replacement reconciled from list");
  assert.deepEqual(submitted, [[TASK_A, scanningStorage.session_id, "C:\\A", "C:\\B", true]]);
  assert.equal(h.model.browse.storage, "C:\\");
  assert.equal(h.confirmations.length, 0);
});

cases.set("storage-handoff", async () => {
  const h = await loadScenario({snapshot:comparisonForm(),
    initialSummary:{...comparing, session_state:"completed", session_released:true}});
  const original = h.model;
  h.callbacks.browseHome(true);
  h.callbacks.browseHome(false);
  assert.equal(h.model, original);
  h.callbacks.browseHome(true);
  h.callbacks.editBrowse("storage", "\\\\host\\share");
  h.startStorage = async () => { throw Object.assign(new Error("remote"), {code:"planning_refused"}); };
  await h.callbacks.scanStorage();
  assert.equal(h.setup.startNotice.code, "storage_refused");
  assert.match(wording(h.setup.startNotice), /Network locations/);
  h.callbacks.browseHome(false);
  assert.equal(h.model, original);
  h.callbacks.browseHome(true);
  h.callbacks.editBrowse("storage", "C:\\");
  h.startStorage = async () => { throw Object.assign(new Error("full"), {code:"task_capacity"}); };
  await h.callbacks.scanStorage();
  assert.equal(h.model, original);
  assert.ok(h.setup.startNotice);
  const child = {...scanningStorage, task_id:TASK_B, session_id:"b".repeat(32), request_id:"4".repeat(32),
    predecessor:{task_id:TASK_A, run_token:null, kept:null}};
  h.startStorage = async () => {
    h.snapshot = storageForm();
    h.listTasks = async () => ({tasks:[child]});
    return child;
  };
  await h.callbacks.scanStorage();
  await until(() => h.model?.setup.task_kind === "storage", "admitted storage");
  assert.deepEqual([h.model.browse.a, h.model.browse.b, h.model.browse.record, h.model.browse.back],
    ["C:\\A", "C:\\B", true, undefined]);
});

cases.set("plan-target-space", async () => {
  const plan = completedPlan(TASK_A);
  const target = "D:\\Reviewed target";
  const h = await loadScenario({snapshot:frozenPlan, initialSummary:plan});
  const original = h.task;
  const review = original.review.review = {
    summary:{task_id:TASK_A, request_id:plan.request_id, target_path:target, insufficient_space:true},
    action:slot("review-action"), windowRequest:slot("window-request"), highlightRun:slot("highlight-run"),
    pending:null, window:{rows:[]},
  };
  const open = () => h.pages["sync-plan"].onTargetSpace(review);
  const scans = [];
  const create = h.createTask;
  h.createTask = async () => { throw Object.assign(new Error("full"), {code:"task_slot_reserved"}); };
  assert.equal(await open(), false);
  assert.equal(document.querySelector("#host-status").textContent, RAIL_FULL);
  assert.equal(h.task, original);
  h.createTask = create;
  const read = h.readSetup;
  const child = {...scanningStorage, task_id:TASK_B};
  const pending = deferred();
  let started = false;
  h.readSetup = async id => id !== TASK_B ? read(id) : {task_id:id, recents:null,
    snapshot:started ? {...storageForm(), root:{display:target}} : await pending.promise};
  h.listTasks = async () => ({tasks:[plan, child]});
  h.startStorage = async (...args) => {
    scans.push(args.slice(0,3));
    started = true;
    return child;
  };
  assert.equal(await open(), true);
  assert.equal(h.task.id, TASK_B);
  h.railCallbacks.onSelect(TASK_A);
  pending.resolve(defaultSnapshot());
  await until(() => h.railTasks.some(t => t.id === TASK_B && t.snapshot.taskKind === "storage"), "target scan admitted");
  assert.equal(h.task, original);
  assert.equal(original.review.review, review);
  assert.equal(original.snapshot.sessionId, plan.session_id);
  assert.deepEqual(scans, [[TASK_B, null, target]]);
  assert.deepEqual(h.calls, [["create"]]);
  h.railCallbacks.onSelect(TASK_B);
  await until(() => h.model?.setup.task_kind === "storage", "target Storage visible");
  assert.equal(h.model.setup.root.display, target);
  assert.equal(await open(), undefined, "an old Plan link cannot open from a different task");
  assert.equal(scans.length, 1);
  h.railCallbacks.onSelect(TASK_A);
  h.createTask = async () => ({task_id:TASK_C});
  h.readSetup = async id => id === TASK_C ? {task_id:id, snapshot:defaultSnapshot(), recents:null} : read(id);
  h.startStorage = async () => { throw Object.assign(new Error("unavailable"), {code:"planning_refused"}); };
  await open();
  await until(() => h.model?.browse.actionMessage?.code === "storage_refused", "rejected target scan");
  assert.equal(h.task.id, TASK_C);
  assert.equal(h.model.browse.storage, target);
  assert.equal(original.review.review, review);
});

cases.set("comparison-refusals", async () => {
  const saved = {...summary(), task_kind:"comparison", restore_state:"ready", prior_session_id:"7".repeat(32)};
  const completed = {...comparing, session_state:"completed", session_released:true};
  for (const state of [null, completed, saved]) {
    const h = await loadScenario(state ? {snapshot:comparisonForm(), initialSummary:state} : {});
    if (!state) {
      h.callbacks.onMode("browse");
      h.callbacks.editBrowse("a", "C:\\A");
      h.callbacks.editBrowse("b", "C:\\B");
      h.callbacks.editBrowse("record", true);
    }
    const form = h.model;
    for (const code of ["comparison_database_overlap", "comparison_unavailable"]) {
      h.startComparison = async () => { throw Object.assign(new Error("private"), {code}); };
      await h.callbacks.compare(state === completed);
      assert.equal(h.model, form);
      assert.equal(form.attempt, null);
      assert.equal(wording(state ? h.setup.startNotice : form.browse.actionMessage), ERROR_MESSAGES[code]);
      if (state === saved) {
        if (code === "comparison_database_overlap") h.callbacks.editBrowse("record", false);
        else h.callbacks.editBrowse("b", "D:\\Other");
        assert.equal(h.setup.startNotice, null);
        assert.ok(h.setup.restored.guidance.includes("Recording is off."));
      }
    }
  }
});

cases.set("comparison-lost", async () => {
  const h = await loadScenario();
  const submitted = [];
  h.callbacks.onMode("browse");
  h.callbacks.editBrowse("a", "C:\\B");
  h.callbacks.editBrowse("b", "C:\\A");
  h.callbacks.swapBrowse();
  assert.equal(h.model.browse.record, false);
  h.callbacks.editBrowse("record", true);
  h.startComparison = async (...args) => {
    submitted.push(args.slice(0,5));
    h.snapshot = comparisonForm();
    h.listTasks = async () => ({tasks:[comparing]});
    throw new h.StartPlanUncertainError();
  };
  await h.callbacks.compare();
  await until(() => h.model?.setup.task_kind === "comparison", "accepted start recovered in list");
  assert.deepEqual(submitted, [[TASK_A, null, "C:\\A", "C:\\B", true]]);
  assert.equal(h.model.browse.record, true);
  assert.equal(h.model.browse.home, false);
  assert.equal(h.drains.length, 1);
  assert.equal(called(h, "admit").length, 0);
});

for (const kind of ["comparison", "storage"]) cases.set("reopen-" + kind, async () => {
  const storage = kind === "storage";
  const saved = {...summary(), task_kind:kind, restore_state:"ready", prior_session_id:"7".repeat(32)};
  const h = await loadScenario({snapshot:storage ? storageForm() : comparisonForm(), initialSummary:saved});
  await turns();
  const digest = taskStatusDigest(h.task);
  assert.equal(digest.title, storage ? "Saved storage setup" : "Saved comparison");
  assert.equal(digest.progress.indeterminate, false);
  assert.equal(digest.sourcePath, storage ? "C:\\" : "C:\\A");
  assert.equal(h.model.browse.record, !storage);
  const read = h.readSetup;
  let repeats = 0;
  h.readSetup = id => {
    if (id === TASK_A) { repeats++; throw new h.BridgeTransportError(); }
    return read(id);
  };
  h.railCallbacks.onSelect(TASK_A);
  await turns();
  assert.equal(repeats, 0);
  assert.equal(taskStatusDigest(h.task).title, digest.title);
  if (!storage) {
    assert.ok(h.setup.restored.guidance.includes("Recording is on."));
    h.callbacks.editBrowse("record", false);
    assert.ok(h.setup.restored.guidance.includes("Recording is off."));
  }
  assert.deepEqual([h.drains.length, h.defaultReads, h.recentProbes, h.calls.length], [0, 0, 0, 0]);
  const submitted = [];
  const action = storage ? "startComparison" : "startStorage";
  if (storage) {
    h.callbacks.editBrowse("a", "E:\\one");
    h.callbacks.editBrowse("b", "F:\\two");
  } else h.callbacks.editBrowse("storage", "G:\\photos");
  const submit = () => storage ? h.callbacks.compare() : h.callbacks.scanStorage();
  h[action] = async () => { throw Object.assign(new Error("refused"), {code:"planning_refused"}); };
  await submit();
  assert.equal(h.task.id, TASK_A);
  assert.equal(h.model.browse[storage ? "a" : "storage"], storage ? "E:\\one" : "G:\\photos");
  h[action] = async (...args) => {
    submitted.push(args.slice(0,-1));
    h.snapshot = storage ? {...comparisonForm(), record:false, source:{display:"E:\\one"}, target:{display:"F:\\two"}}
      : {...storageForm(), root:{display:"G:\\photos"}};
    const child = {...(storage ? comparing : scanningStorage), task_id:TASK_B,
      predecessor:{task_id:TASK_A, run_token:null, kept:null}};
    h.listTasks = async () => ({tasks:[child]});
    throw new h.StartPlanUncertainError();
  };
  await submit();
  await until(() => h.task?.id === TASK_B, "saved Browse replacement recovered from the rail");
  assert.deepEqual(submitted, [[TASK_A, saved.prior_session_id,
    ...(storage ? ["E:\\one", "F:\\two", false] : ["G:\\photos"])]]);
  assert.equal(called(h, "stop").length, 0);
  assert.equal(h.confirmations.length, 0);
  assert.equal(h.drains.length, 1);
});

cases.set("comparison-resubmit", async () => {
  const h = await loadScenario({snapshot:comparisonForm(), initialSummary:comparing});
  const submitted = [];
  const old = h.task;
  deliver(h, liveSnapshot(comparing.session_id, "running", {can_pause:false}));
  const canceled = {...comparing, session_state:"canceled", session_released:true};
  const child = {...comparing, task_id:TASK_B, session_id:"b".repeat(32), request_id:"4".repeat(32),
    predecessor:{task_id:TASK_A, run_token:null, kept:null}};
  h.listTasks = async () => ({tasks:[canceled]});
  h.startComparison = async (...args) => {
    submitted.push(args.slice(0,5));
    h.listTasks = async () => ({tasks:[child]});
    throw new h.StartPlanUncertainError();
  };
  h.callbacks.browseHome(true);
  h.callbacks.swapBrowse();
  h.callbacks.editBrowse("record", false);
  await h.callbacks.compare();
  assert.deepEqual(called(h, "stop"), [["stop", TASK_A, comparing.session_id]]);
  const ended = terminalSnapshot(TASK_A, comparing.session_id, 2);
  deliver(h, {...ended, session_state:"canceled", lifecycle_state:"canceled",
    terminal_result:{...ended.terminal_result, headline:"canceled", canceled:true}});
  await turns();
  assert.deepEqual(submitted, [], "wait for release");
  h.drains.at(-1).args[5](TASK_A, comparing.session_id);
  await until(() => h.task?.id === TASK_B, "replacement reconciled from list");
  assert.deepEqual(submitted, [[TASK_A, comparing.session_id, "C:\\B", "C:\\A", false]]);
  assert.equal(h.confirmations.length, 0);
  assert.equal(old.snapshot.sessionReleased, true);
});

function comparisonWindow(revision, anchor, names) {
  return {view_revision:revision, offset:0, total:names.length, anchor_node_id:anchor,
    anchor_visible_index:anchor === null ? null : names.indexOf(anchor),
    rows:names.map((name, index) => ({
      node_id:name, visible_index:index, display:name, is_container:name === "second", depth:0, status:"only-a", items:2,
      a_size:String(index + 1), b_size:null, a_modified:null, b_modified:null, position_in_set:index+1,
      set_size:names.length, parent_visible_index:null, first_child_visible_index:null, expanded:null,
    }))};
}

cases.set("comparison-status", async () => {
  const h = await loadScenario({snapshot:comparisonForm(),
    initialSummary:{...comparing, session_state:"completed", session_released:true}});
  installFakeDom();
  const {createBrowsePanel} = await importAsset(process.argv[2], "comparison.js");
  const states = ["same", "only-a", "only-b", "case", "case-differs", "differs", "type", "unreadable", "folder"];
  const page = comparisonWindow(0, null, states);
  for (const row of page.rows) row.status = row.node_id;
  Object.assign(page.rows.at(-1), {is_container:true, status:"same", differences:3});
  const panel = createBrowsePanel({
    openComparisonView:async () => ({view_revision:0, sort_column:"filename", sort_direction:"ascending",
      filters:[], search_query:"", differences:7, crumbs:[], total:states.length}),
    getComparisonWindow:async () => page,
  }, {expanded:false});
  panel.element.querySelector(".nami-plan-review__list").clientHeight = 400;
  panel.render(h.task, h.railViews.get(TASK_A));
  await turns();
  const cells = panel.element.querySelectorAll(".nami-comparison__status");
  assert.deepEqual(cells.map(cell => cell.dataset.comparison), [...states.slice(0, -1), "differs"]);
  assert.deepEqual(cells.map(cell => cell.textContent), ["Same", "Only in A", "Only in B", "Case differs",
    "Case and metadata differ", "Differs", "Type mismatch", "Unreadable", "3 differences"]);
});

cases.set("comparison-view", async () => {
  const h = await loadScenario({snapshot:comparisonForm(),
    initialSummary:{...comparing, session_state:"completed", session_released:true}});
  installFakeDom();
  const {createBrowsePanel} = await importAsset(process.argv[2], "comparison.js");
  const view = {view_revision:0, sort_column:"filename", sort_direction:"ascending", filters:[],
    search_query:"", differences:2, crumbs:[], total:2, granularity_ns:"100", recorded:true};
  const pages = [], details = [];
  const adoptions = [], dismissals = [];
  const review = {token:"review", a:"C:\\A", b:"D:\\B", a_to_b:2, b_to_a:3, disagreements:1, empty_reason:null};
  let preview = Promise.resolve(review);
  let receipt = deferred();
  const panel = createBrowsePanel({
    renderTasks:() => { h.callbacks.renderTasks(); show(); },
    reviewAdoption:(task, request, node) => {
      const id = adoptions.push([task, request, node]);
      return {promise:preview, dismiss:() => dismissals.push(id)};
    },
    commitAdoption:async (...args) => {
      adoptions.push(args);
      return receipt.promise;
    },
    openComparisonView: async () => view,
    updateComparisonView: async (_task, revision, change, focus) => {
      assert.equal(revision, focus === null ? 0 : 1);
      return {...view, view_revision:revision + 1, sort_column:change.sortColumn,
        crumbs:focus ? [{node_id:focus,name:"new folder"}] : []};
    },
    getComparisonWindow(task, revision, offset, limit, anchor) {
      pages.push({reply:deferred(), revision, anchor});
      return pages.at(-1).reply.promise;
    },
    getComparisonDetail(task, revision, node) {
      details.push({reply:deferred(), revision, node});
      return details.at(-1).reply.promise;
    },
  }, {expanded:true});
  const show = () => panel.render(h.task, h.railViews.get(TASK_A));
  const rows = panel.element.querySelector(".nami-plan-review__rows");
  const list = panel.element.querySelector(".nami-plan-review__list");
  list.clientHeight = 250;
  const body = panel.element.querySelector(".nami-plan-review__detail-body");
  function respond(i, ...names) {
    const {revision, anchor, reply} = pages[i];
    reply.resolve(comparisonWindow(revision, anchor, names));
  }
  show();
  await turns();
  panel.suspend();
  show();
  await turns();
  respond(1, "first", "second");
  await turns();
  respond(0, "retired", "obsolete");
  await turns();
  assert.ok(rows.textContent.startsWith("first"), panel.element.textContent);
  const kept = cause("replace_kept_audit");
  const originalView = h.railViews.get(TASK_A);
  panel.render(h.task, {...originalView, keptNotice:kept});
  assert.ok(panel.element.textContent.includes(wording(kept)));
  panel.render(h.task, {...originalView, replaced:true});
  const rescan = panel.element.querySelectorAll("button").find(button => button.textContent === "Rescan");
  assert.equal(rescan.disabled, true);
  show();
  assert.equal(rescan.disabled, false);
  const dialog = panel.element.querySelector("dialog");
  document.documentElement.style.getPropertyPriority = () => "";
  globalThis.requestAnimationFrame = window.requestAnimationFrame;
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
  dialog.getAnimations = () => [];
  const adopt = panel.element.querySelectorAll("button").find(b => b.textContent === "Adopt checksums");
  adopt.dispatch("click");
  await turns();
  assert.deepEqual(adoptions, [[TASK_A, h.task.snapshot.requestId, null]]);
  assert.equal(h.railViews.get(TASK_A).closeBlockReason?.code, "close_wait_review");
  assert.ok(rescan.disabled);
  await h.callbacks.compare(true);
  assert.equal(h.task.attempts.start.form.attempt, null);
  const confirm = dialog.querySelector("[data-confirm-execution]");
  assert.ok(dialog.open && confirm.disabled && dialog.textContent.includes("1 conflicting"));
  const reverse = dialog.querySelectorAll("input")[1];
  reverse.checked = true;
  reverse.dispatch("change");
  assert.ok(!confirm.disabled && dialog.textContent.includes("B → A · 3 eligible"));
  confirm.dispatch("click");
  confirm.dispatch("click");
  await turns();
  assert.equal(adoptions.length, 2);
  assert.deepEqual(dismissals, []);
  assert.deepEqual(adoptions[1].slice(2), ["review", "b-to-a", 3]);
  assert.equal(h.railViews.get(TASK_A).closeBlockReason?.code, "close_wait_review");
  assert.ok(rescan.disabled);
  receipt.reject(new Error("lost reply"));
  await turns();
  assert.ok(panel.element.textContent.includes("Adoption outcome unknown"));
  assert.deepEqual(dismissals, [1]);
  assert.equal(h.railViews.get(TASK_A).closeBlockReason, null);
  assert.equal(rescan.disabled, false);
  while (document.frames.length) document.frames.shift()();
  assert.ok(!panel.element.textContent.includes(wording(kept)));
  rows.dispatch("focus");
  assert.equal(details[0].node, "first");
  const walk = item => [item, ...item.children.flatMap(walk)];
  walk(panel.element).find(item => item.dataset.sortColumn === "a-size").dispatch("click");
  await turns();
  assert.deepEqual([pages[2].revision, pages[2].anchor], [1, "first"]);
  respond(2, "second", "first");
  await turns();
  const answer = path => ({status:"only-a", a:{kind:"file", path, size:"1", modified:null, attributes:0}, b:null});
  details.at(-1).reply.resolve(answer("current"));
  await turns();
  details[0].reply.resolve(answer("stale"));
  await turns();
  assert.equal(details.at(-1).node, "first");
  assert.ok(body.textContent.includes("current") && !body.textContent.includes("stale"));
  rows.querySelector(".nami-tree-row").dispatch("click",{detail:2});
  await turns();
  assert.equal(pages.at(-1).revision, 2);
  assert.equal(body.textContent, "");
  assert.equal(rows.querySelector(".nami-tree-row"), null, "retire rows on entering a folder");
  pages.at(-1).reply.reject(new Error("no page"));
  await turns();
  assert.equal(rows.querySelector(".nami-tree-row"), null);
  assert.ok(panel.element.textContent.includes("Couldn’t load these items."));
  adopt.dispatch("click");
  await turns();
  dialog.querySelector("[data-cancel-execution]").dispatch("click");
  await turns();
  while (document.frames.length) document.frames.shift()();
  assert.deepEqual(dismissals, [1, 3]);
  const late = deferred();
  preview = late.promise;
  adopt.dispatch("click");
  panel.suspend();
  await turns();
  assert.deepEqual(dismissals, [1, 3, 4]);
  assert.equal(h.railViews.get(TASK_A).closeBlockReason, null);
  assert.equal(pages.at(-1).anchor, "second", "reopening reanchors the active node");
  assert.equal(body.textContent, "");
  respond(pages.length - 1, "first", "second");
  await turns();
  preview = Promise.resolve(review);
  adopt.dispatch("click");
  await turns();
  late.resolve(review);
  await turns();
  assert.ok(dialog.open && rescan.disabled, "late preview cannot release the newer review");
  assert.equal(dismissals.at(-1), 4);
  panel.suspend();
  await turns();
  assert.equal(dismissals.at(-1), 5);
  assert.equal(h.railViews.get(TASK_A).closeBlockReason, null);
  while (document.frames.length) document.frames.shift()();
  assert.ok(!dialog.open);
  respond(pages.length - 1, "first", "second");
  await turns();
  preview = Promise.resolve({refused:"maintenance"});
  adopt.dispatch("click");
  await turns();
  assert.ok(!dialog.open && !rescan.disabled && panel.element.textContent.includes("Database maintenance"));
  for (const [empty_reason, wording] of [
    ["missing", "original comparison folders in Inventory. Run Baseline"],
    ["stale", "choose different folders. Otherwise select Rescan"], ["present", "already have checksums"],
    ["no-match", "matching metadata"], ["unusable", "run Verify"], ["mixed", "Check Inventory"],
  ]) {
    preview = Promise.resolve({...review, a_to_b:0, b_to_a:0, disagreements:0, empty_reason});
    adopt.dispatch("click");
    await turns();
    assert.ok(dialog.open && confirm.disabled && dialog.textContent.includes(wording), dialog.textContent);
    dialog.querySelector("[data-cancel-execution]").dispatch("click");
    await turns();
    while (document.frames.length) document.frames.shift()();
  }
  preview = Promise.resolve({...review, b_to_a:0});
  for (const [result, message] of [
    [{refused:"maintenance"}, "No checksums adopted. Database maintenance"],
    [{refused:"write-failed", recording:"partial", adopted:0, skipped:0}, "None were adopted. Review again to retry. History is incomplete."],
  ]) {
    receipt = deferred();
    adopt.dispatch("click");
    await turns();
    confirm.dispatch("click");
    receipt.resolve(result);
    await turns();
    while (document.frames.length) document.frames.shift()();
    assert.ok(!rescan.disabled && panel.element.textContent.includes(message), panel.element.textContent);
  }
});

cases.set("comparison-search-retry", async () => {
  const h = await loadScenario({snapshot:comparisonForm(),
    initialSummary:{...comparing, session_state:"completed", session_released:true}});
  installFakeDom();
  const {createBrowsePanel} = await importAsset(process.argv[2], "comparison.js");
  for (const action of ["submit", "type", "newer", "clear"]) {
    const reopen = deferred(), updates = [];
    const matches = query => ["photo.jpg", "song.wav"].filter(name => name.includes(query));
    const result = (revision, query) => ({view_revision:revision, sort_column:"filename", sort_direction:"ascending",
      filters:[], search_query:query, differences:2, crumbs:[], total:matches(query).length});
    let opens = 0, view = result(0, action === "clear" ? "photo" : "");
    const panel = createBrowsePanel({
      openComparisonView:() => ++opens === 2 ? reopen.promise : view,
      updateComparisonView:(_task, revision, change) => {
        updates.push(change.searchQuery);
        return view = result(revision + 1, change.searchQuery);
      },
      getComparisonWindow(_task, revision, offset, limit, anchor) {
        if (opens === 1) throw new Error("no page");
        return comparisonWindow(revision, anchor, matches(view.search_query));
      },
    }, {expanded:false});
    const show = () => panel.render(h.task, h.railViews.get(TASK_A));
    const field = panel.element.querySelector("[data-action=comparison-search]");
    const clear = panel.element.querySelector("[data-action=comparison-search-clear]");
    const rows = panel.element.querySelector(".nami-plan-review__rows");
    const retry = panel.element.querySelectorAll("button").find(b => b.textContent === "Retry");
    panel.element.querySelector(".nami-plan-review__list").clientHeight = 250;
    show();
    await turns();
    assert.ok(!retry.hidden && !retry.disabled);
    retry.dispatch("click");
    assert.equal(opens, 2);
    const query = action === "clear" ? "" : "photo";
    if (action === "clear") {
      assert.ok(!clear.hidden);
      clear.dispatch("click");
    } else {
      field.value = query;
      field.dispatch("input");
      if (action !== "type") field.dispatch("keydown", {key:"Enter"});
      if (action === "newer") {
        field.value = "song";
        field.dispatch("input");
      }
    }
    assert.deepEqual(updates, []);
    reopen.resolve(view);
    await turns();
    assert.deepEqual([field.value, clear.hidden], [action === "newer" ? "song" : query, !query], action);
    if (action === "type") {
      assert.deepEqual(updates, []);
      field.dispatch("keydown", {key:"Enter"});
    }
    await turns();
    assert.deepEqual(updates, [query]);
    assert.equal(field.value, action === "newer" ? "song" : query);
    assert.ok(rows.textContent.includes("photo.jpg"));
    assert.equal(rows.textContent.includes("song.wav"), !query);
    field.value = "discarded";
    field.dispatch("input");
    panel.suspend();
    show();
    await turns();
    assert.deepEqual([field.value, clear.hidden], [query, !query], "fresh visit restores the accepted query");
    panel.suspend();
  }
});

cases.set("comparison-handoff", async () => {
  const h = await loadScenario({snapshot:comparisonForm(),
    initialSummary:{...comparing, session_state:"completed", session_released:true}});
  const read = h.readSetup;
  const reads = [];
  const original = h.model;
  h.readSetup = async (taskId = null) => {
    reads.push(taskId);
    return taskId === TASK_B ? {task_id:TASK_B, snapshot:defaultSnapshot(), recents:null} : read(taskId);
  };
  const create = h.createTask;
  const reports = [];
  const send = () => h.callbacks.sendToSync("C:\\A", "C:\\B", value => reports.push(value));
  h.createTask = async () => { throw Object.assign(new Error("full"), {code:"task_capacity"}); };
  assert.equal(await send(), false);
  assert.equal(reports.length, 1);
  assert.equal(h.model, original);
  h.createTask = create;
  h.listTasks = async () => ({tasks:[{...comparing, session_state:"completed", session_released:true}, summary(TASK_B)]});
  await send();
  await until(() => h.model?.mode === "sync-plan", "created Sync");
  assert.deepEqual([h.model.source.text, h.model.target.text, h.model.source.location,
    h.model.target.location, h.model.editable], ["C:\\A", "C:\\B", null, null, true]);
  h.railCallbacks.onSelect(TASK_A);
  await turns();
  assert.equal(h.model, original);
  assert.ok(!reads.includes(null), "no default recents for Browse or handoff");
  assert.ok(!reads.includes(TASK_A), "returning to Browse reuses the submitted Setup");
  assert.deepEqual(h.calls.map(([name]) => name), ["create"]);
});

cases.set("browse-drafts", async () => {
  const harness = await loadScenario({ extra: [summary(TASK_B)] });
  const { callbacks, model } = harness;
  callbacks.onEdit("source", "Sync source");
  callbacks.onMode("browse");
  callbacks.editBrowse("a", "First");
  callbacks.editBrowse("storage", "Folder");
  harness.pickFolder = async purpose => { assert.equal(purpose, "browse"); return "Second"; };
  await callbacks.pickBrowse("b");
  callbacks.onMode("inventory");
  callbacks.onMode("browse");
  assert.deepEqual([model.browse.a, model.browse.b, model.browse.storage], ["First", "Second", "Folder"]);
  const picker = deferred();
  harness.pickFolder = () => picker.promise;
  const waiting = callbacks.pickBrowse("a");
  harness.railCallbacks.onSelect(TASK_B);
  await until(() => harness.model !== model, "other setup");
  callbacks.onMode("browse");
  assert.equal(harness.model.browse.a, "");
  harness.railCallbacks.onSelect(TASK_A);
  picker.resolve("Stale");
  await waiting;
  assert.equal(model.browse.a, "First");
  assert.equal(model.source.text, "Sync source");
  assert.equal(harness.calls.some(([name]) => name === "admit"), false);
  callbacks.onMode("sync-plan");
  const blur = deferred();
  harness.admitLocation = () => blur.promise;
  const validating = callbacks.onValidate("source");
  await turns();
  callbacks.onMode("browse");
  harness.pickFolder = async () => { throw new Error("unavailable"); };
  await callbacks.pickBrowse("b");
  blur.reject(new Error("late Sync failure"));
  await validating;
  assert.equal(model.actionMessage.code, "folder_unconfirmed_review");
  assert.equal(model.browse.actionMessage.code, "folder_unconfirmed", "late blur keeps Browse feedback");
});

cases.set("navigation-retains-draft", async () => {
  const harness = await loadScenario();
  harness.callbacks.onEdit("source", "C:\\settings-draft");
  const retained = harness.model;
  const admission = deferred();
  harness.admitLocation = (_purpose, _candidate, delayed) => { delayed(); return admission.promise; };
  harness.callbacks.onValidate("source");
  await turns();
  assert.equal(retained.actionMessage.code, "folder_pending");
  harness.railCallbacks.onSettings();
  assert.equal(harness.settingsVisible, true);
  admission.resolve(choice("source", "1", "C:\\settings-draft"));
  await until(() => retained.source.location?.state === "resolved", "background admission while Settings is open");
  assert.equal(harness.settingsVisible, true, "background completion must not replace Settings");
  harness.railCallbacks.onSelect(TASK_A);
  await until(() => harness.settingsVisible === false, "return to retained task");
  assert.equal(harness.model, retained);
  assert.equal(retained.actionMessage, null);
  assert.equal(harness.model.source.text, "C:\\settings-draft");

  const checks = { source: deferred(), target: deferred() };
  harness.callbacks.onEdit("source", "C:\\one");
  harness.callbacks.onEdit("target", "C:\\two");
  harness.admitLocation = (purpose, _candidate, delayed) => { delayed(); return checks[purpose].promise; };
  harness.callbacks.onValidate("source");
  harness.callbacks.onValidate("target");
  await turns();
  checks.source.resolve(choice("source", "3", "C:\\one"));
  await turns();
  assert.equal(retained.actionMessage.code, "folder_pending", "target still owns its delay notice");
  checks.target.resolve(choice("target", "4", "C:\\two"));
  await turns();
  assert.equal(retained.actionMessage, null);

  const stale = deferred();
  harness.callbacks.onEdit("source", "C:\\stale-before-clear");
  harness.admitLocation = () => stale.promise;
  harness.callbacks.onValidate("source");
  const callCount = harness.calls.length;
  harness.callbacks.onEdit("source", "");
  assert.equal(harness.calls.length, callCount, "local clear does not call the bridge");
  stale.resolve(choice("source", "2", "C:\\stale-before-clear"));
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(retained.source.text, "");
  assert.equal(retained.source.candidate, null);
  assert.equal(retained.source.location, null, "late admission cannot restore a cleared field");
});

cases.set("create-from-null-selection", async () => {
  const harness = await loadScenario();
  harness.railCallbacks.onClose(TASK_A);
  await until(() => harness.railTasks.length === 0, "close sole selected task");
  const creation = deferred();
  harness.createTask = () => creation.promise;
  harness.railCallbacks.onCreate();
  harness.railCallbacks.onSettings();
  creation.resolve({ task_id: TASK_B });
  await until(() => harness.railTasks.some((task) => task.id === TASK_B), "retain unselected created task");
  assert.equal(harness.settingsVisible, true);
  harness.railCallbacks.onSelect(TASK_B);
  await until(() => harness.settingsVisible === false && harness.task?.id === TASK_B,
    "first task selection from a null prior selection");
});

cases.set("recent-pair-probe-coalescing", async () => {
  const pair = {
    mapping_id: "91",
    source: { location_id: "92", ledger_instance: LEDGERS.old, display: "S:\\source", last_used_at: "2026-09-11T00:00:00+00:00" },
    target: { location_id: "93", ledger_instance: LEDGERS.old, display: "T:\\target", last_used_at: "2026-09-11T00:00:00+00:00" },
    last_used_at: "2026-09-11T00:00:00+00:00",
  };
  const harness = await loadScenario({ recents: { sources: [], targets: [], pairs: [pair] } });
  await until(() => harness.setup.recentPairAvailability["91"]?.source === "online" &&
    harness.setup.recentPairAvailability["91"]?.target === "online", "initial online pair");
  const { readSetup } = harness;
  const earlier = deferred();
  let defaults = 0;
  harness.readSetup = id => id === undefined && ++defaults === 1 ? earlier.promise : readSetup(id);
  harness.railCallbacks.onSelect(TASK_A);
  harness.railCallbacks.onSelect(TASK_A);
  await turns();
  assert.equal(defaults, 2);
  earlier.resolve({ recents: EMPTY_RECENTS });
  await turns();
  assert.equal(harness.model.setup.recents.pairs[0].mapping_id, "91", "older defaults cannot erase newer recents");
  assert.equal(harness.recentProbes, 1, "startup and unchanged rereads share one check");
  harness.readSetup = readSetup;
  const observation = (sourceState, targetState, targetId = "93") => ({ ledger_instance: LEDGERS.old, pairs: [{
    mapping_id: "91", source_id: "92", target_id: targetId,
    source_state: sourceState, target_state: targetState,
  }] });
  const old = deferred();
  const fresh = deferred();
  let probes = 0;
  harness.probeRecentPairs = () => (++probes === 1 ? old : fresh).promise;
  harness.callbacks.onRefreshRecents();
  assert.deepEqual(harness.setup.recentPairAvailability["91"], { source: "checking", target: "checking" });
  const admissions = () => harness.calls.filter((call) => call[0] === "admit").length;
  const before = admissions();
  harness.railCallbacks.onSelect(TASK_A);
  await turns();
  const origin = harness.model;
  await harness.callbacks.onRecentPair(pair, { ...origin });
  await harness.callbacks.onRecentPair({ ...pair, target: { ...pair.target, location_id: "94" } }, origin);
  assert.equal(admissions(), before, "a stale draft or entry cannot select");
  await harness.callbacks.onRecentPair(pair, origin);
  assert.equal(admissions(), before + 2, "checking permits selection");
  harness.callbacks.onRefreshRecents();
  harness.callbacks.onRefreshRecents();
  assert.equal(probes, 1, "refreshes coalesce behind the pending request");
  old.resolve(observation("resolved", "resolved"));
  await until(() => probes === 2, "coalesced refresh");
  assert.deepEqual(harness.setup.recentPairAvailability["91"], { source: "checking", target: "checking" }, "superseded online reply ignored");
  fresh.resolve(observation("resolved", "offline"));
  await until(() => harness.setup.recentPairAvailability["91"]?.source === "online" &&
    harness.setup.recentPairAvailability["91"]?.target === "offline", "offline target");
  await harness.callbacks.onRecentPair(pair, origin);
  assert.equal(admissions(), before + 4, "selection checks both folders again after reconnect");
  assert.equal(origin.target.location.state, "resolved");
  harness.probeRecentPairs = () => Promise.resolve(observation("resolved", "resolved", "94"));
  harness.callbacks.onRefreshRecents();
  await until(() => harness.setup.recentPairAvailability["91"]?.source === "unknown" &&
    harness.setup.recentPairAvailability["91"]?.target === "unknown", "mismatched pair identity ignored");
  harness.probeRecentPairs = () => Promise.resolve(observation("ambiguous", "resolved"));
  harness.callbacks.onRefreshRecents();
  await until(() => harness.setup.recentPairAvailability["91"]?.source === "unavailable" &&
    harness.setup.recentPairAvailability["91"]?.target === "online", "ambiguous is not offline");
  harness.probeRecentPairs = () => Promise.reject(new Error("probe failed"));
  harness.callbacks.onRefreshRecents();
  await until(() => harness.setup.recentPairAvailability["91"]?.source === "unknown" &&
    harness.setup.recentPairAvailability["91"]?.target === "unknown", "failed probe stays unknown");
  assert.equal(admissions(), before + 4, "status probing never admits a UI choice");
  await harness.callbacks.onRecentPair(pair, origin);
  assert.equal(admissions(), before + 6, "failed checks also permit selection");

  const stale = deferred();
  const replacement = deferred();
  probes = 0;
  harness.probeRecentPairs = () => (++probes === 1 ? stale : replacement).promise;
  harness.callbacks.onRefreshRecents();
  harness.recents = structuredClone(harness.recents);
  harness.recents.pairs[0].target.location_id = "94";
  harness.railCallbacks.onSelect(TASK_A);
  await until(() => origin.setup.recents.pairs[0].target.location_id === "94", "same mapping, new target");
  stale.resolve(observation("resolved", "offline"));
  await until(() => probes === 2, "replacement probe");
  assert.equal(harness.setup.recentPairAvailability["91"].target, "checking");
  harness.railCallbacks.onSelect(TASK_A);
  await turns();
  replacement.resolve(observation("resolved", "resolved", "94"));
  await until(() => harness.setup.recentPairAvailability["91"].target === "online", "replacement result");
  assert.equal(probes, 2, "unchanged reread reuses an in-flight check");

  const { admitLocation } = harness;
  harness.admitLocation = (purpose, candidate) => purpose === "source" ? admitLocation(purpose, candidate)
    : Promise.resolve({ purpose, state: "offline", display: null, choice_id: null, detail: "Volume disconnected." });
  await harness.callbacks.onRecentPair(origin.setup.recents.pairs[0], origin);
  assert.equal(origin.source.location.state, "resolved");
  assert.equal(origin.target.text, pair.target.display);
  assert.equal(origin.target.location.state, "offline", "an online indication cannot grant a choice");
  assert.equal(origin.target.location.choice_id, null);
  assert.equal(origin.target.candidate.location_id, "94");
});

cases.set("recent-pairs-reload-when-setup-opens", async () => {
  const recentPair = (digit) => ({
    mapping_id: digit,
    source: { location_id: `${digit}1`, display: `S:\\${digit}`, last_used_at: "2026-09-11T00:00:00+00:00" },
    target: { location_id: `${digit}2`, display: `T:\\${digit}`, last_used_at: "2026-09-11T00:00:00+00:00" },
    last_used_at: "2026-09-11T00:00:00+00:00",
  });
  const pairIds = (taskId) => harness.railTasks.find((task) => task.id === taskId)
    ?.attempts.start.form?.setup.recents.pairs.map((pair) => pair.mapping_id).join(",");
  const harness = await loadScenario({ recents: { sources: [], targets: [], pairs: [recentPair("7")] } });
  await until(() => pairIds(TASK_A) === "7", "startup recents");
  // A sync started elsewhere adds a pair; the server returns a new recents value.
  harness.recents = { sources: [], targets: [], pairs: [recentPair("8"), recentPair("7")] };
  harness.railCallbacks.onCreate();
  await until(() => pairIds(TASK_B) === "8,7", "a new setup reads current recents");
  assert.equal(pairIds(TASK_A), "8,7", "an open editable setup takes the same recents");
  await until(() => harness.setup.recentPairAvailability["8"]?.source === "online", "the new pair is probed");
  assert.equal(harness.recentProbes, 2);
  const origin = harness.model;
  harness.recents = { sources: [], targets: [], pairs: [recentPair("9"), recentPair("8"), recentPair("7")] };
  harness.railCallbacks.onSelect(TASK_A);
  await until(() => pairIds(TASK_A) === "9,8,7", "selecting an editable setup re-reads recents");
  await harness.callbacks.onRecentPair(recentPair("8"), origin);
  assert.equal(harness.model.source.text, "", "the previous task cannot select in this one");
  assert.equal(harness.recentProbes, 3);
  harness.recents = { sources: [], targets: [], pairs: [recentPair("6"), recentPair("9")] };
  harness.railCallbacks.onClose(TASK_A);
  await until(() => harness.task?.id === TASK_B, "closing the selected task selects the next setup");
  await until(() => pairIds(TASK_B) === "6,9", "a setup selected by a close re-reads recents");
});

// M2-B3b: an id from Recents names a folder only in the ledger it was read from,
// and the service refuses another's, so no page copy has to be found and cleared.
const LEDGERS = Object.freeze({ old: "a".repeat(32), restored: "b".repeat(32) });
const ledgerPair = (digit, ledger) => ({
  mapping_id: digit,
  source: { location_id: `${digit}1`, ledger_instance: ledger, display: `S:\\${digit}`, last_used_at: "2026-09-11T00:00:00+00:00" },
  target: { location_id: `${digit}2`, ledger_instance: ledger, display: `T:\\${digit}`, last_used_at: "2026-09-11T00:00:00+00:00" },
  last_used_at: "2026-09-11T00:00:00+00:00",
});
// The service as the page meets it: the ledger open now, a slot per admitted
// choice with the ledger it came from, and one refusal for another ledger's.
async function ledgerScenario() {
  const harness = await loadScenario({ recents: { sources: [], targets: [], pairs: [ledgerPair("7", LEDGERS.old)] } });
  await until(() => harness.model.setup.recents.pairs.length === 1, "startup recents");
  let ledger = LEDGERS.old;
  const slots = new Map();
  const lapsed = (code) => Promise.reject(Object.assign(new Error(code), { code }));
  const admitted = (purpose, candidate) => {
    if (candidate.ledger_instance !== undefined && candidate.ledger_instance !== ledger) return lapsed("slot_unavailable");
    const id = `slot-${String(slots.size).padStart(32, "0")}`;
    slots.set(id, candidate.ledger_instance);
    return Promise.resolve({ ...choice(purpose, "1",
      candidate.path ?? `${purpose === "target" ? "T" : "S"}:\\${candidate.location_id[0]}`), choice_id: id });
  };
  harness.admitLocation = (purpose, candidate) => {
    harness.calls.push(["admit", purpose, structuredClone(candidate)]);
    return admitted(purpose, candidate);
  };
  const { startPlan, startInventory } = harness;
  harness.startPlan = (task, source, target, ...rest) => {
    const stale = [["source", source], ["target", target]]
      .filter(([, id]) => slots.get(id) !== undefined && slots.get(id) !== ledger).map(([name]) => name);
    if (stale.length > 0) return lapsed(stale.length === 2 ? "slot_unavailable" : `${stale[0]}_choice_unavailable`);
    return startPlan(task, source, target, ...rest);
  };
  harness.startInventory = (task, root, ...rest) =>
    slots.get(root) !== undefined && slots.get(root) !== ledger ? lapsed("slot_unavailable") : startInventory(task, root, ...rest);
  return { harness, callbacks: harness.callbacks, admitted,
    restore({ elsewhere = false } = {}) {
      ledger = LEDGERS.restored;
      harness.recents = { sources: [], targets: [], pairs: [ledgerPair("7", LEDGERS.restored)] };
      if (!elsewhere) harness.data.afterRestore("ledger");
    },
    starts: () => harness.calls.filter(([name]) => name === "start-plan" || name === "start-inventory").length };
}
const bothAgain = /Choose both folders again/;

// M2-B22: another process restored the ledger, so nothing told the page to read
// its list again. The probe reads the ledger open now, where the same ids can
// name other folders.
cases.set("ledger-restored-probe", async () => {
  const { harness, callbacks, restore, starts } = await ledgerScenario();
  const availability = () => harness.setup.recentPairAvailability["7"];
  const listed = () => harness.model.setup.recents.pairs[0].source.ledger_instance;
  await until(() => availability()?.source === "online", "the listed pair is available");
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  const form = harness.model;
  restore({ elsewhere: true });
  const { readSetup } = harness;
  const reread = deferred();
  let reads = 0;
  harness.readSetup = (...values) => { reads += 1; return reread.promise.then(() => readSetup(...values)); };
  const probes = harness.recentProbes;
  callbacks.onRefreshRecents();
  await until(() => reads === 1, "a reply from another ledger reads the list again");
  assert.deepEqual(availability(), { source: "unknown", target: "unknown" }, "it says nothing of the old list");
  assert.equal(listed(), LEDGERS.old, "nor gives its rows the new ledger");

  reread.resolve();
  await until(() => listed() === LEDGERS.restored && availability()?.source === "online"
    && availability()?.target === "online", "the restored ledger's list");
  await turns();
  assert.deepEqual([reads, harness.recentProbes - probes], [1, 2], "one read and one check of the new list");

  // The folders chosen before stay the old ledger's, and are refused until chosen again.
  for (const row of [form.source, form.target]) assert.equal(row.candidate.ledger_instance, LEDGERS.old);
  callbacks.onStartPlan();
  await until(() => form.attempt === null && form.actionMessage !== null, "a refused start");
  assert.match(wording(form.actionMessage), bothAgain);
  assert.equal(starts(), 0);
  await callbacks.onRecentPair(form.setup.recents.pairs[0], form);
  callbacks.onStartPlan();
  await until(() => starts() === 1, "the folders chosen again start");
});
cases.set("ledger-restored-draft", async () => {
  const { harness, callbacks, restore, starts } = await ledgerScenario();
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  const form = harness.model;
  assert.equal(form.source.candidate.ledger_instance, LEDGERS.old, "the choice names the ledger it came from");
  const availability = harness.recentProbes;
  restore();
  await until(() => form.setup.recents.pairs[0]?.source.ledger_instance === LEDGERS.restored, "the restored ledger's recents");
  assert.equal(harness.recentProbes, availability + 1, "the same ids from another ledger are checked again");
  // A pair listed before the restore selects nothing, though its ids are listed still.
  const admissions = harness.calls.length;
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), form);
  assert.equal(harness.calls.length, admissions);

  // Created however often, the old choice is refused and asked for again; its text stays.
  const create = async (expected) => {
    callbacks.onStartPlan();
    await until(() => form.attempt === null && form.actionMessage !== null, "a refused start");
    assert.match(wording(form.actionMessage), expected);
  };
  await create(bothAgain);
  for (const row of [form.source, form.target]) assert.deepEqual([row.candidate, row.location], [null, null]);
  assert.deepEqual([form.source.text, form.target.text], ["S:\\7", "T:\\7"]);
  const sent = harness.calls.length;
  await create(bothAgain);
  assert.equal(harness.calls.length, sent, "one refusal: a lapsed choice is not sent again");
  callbacks.onEdit("source", "C:\\typed");
  await create(/target folder selection is no longer available. Choose it again/);
  assert.equal(starts(), 0);
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.restored), form);
  callbacks.onStartPlan();
  await until(() => starts() === 1, "the folders chosen again start");
});

cases.set("ledger-restored-typed-and-inventory", async () => {
  const { harness, callbacks, restore, starts } = await ledgerScenario();
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  const form = harness.model;
  // Inventory never uses the target, so its old choice is not spoken of.
  callbacks.onMode("inventory");
  callbacks.onEdit("source", "C:\\typed");
  await callbacks.onValidate("source");
  restore();
  await turns();
  assert.equal(form.actionMessage, null);
  callbacks.onStartInventory();
  await until(() => starts() === 1, "a typed root is unaffected");
  assert.equal(form.actionMessage, null);
});

cases.set("ledger-restored-remembered-root", async () => {
  const { harness, callbacks, restore, starts } = await ledgerScenario();
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  const form = harness.model;
  callbacks.onMode("inventory");
  restore();
  await turns();
  for (const _again of [1, 2]) {
    callbacks.onStartInventory();
    await until(() => form.attempt === null && form.actionMessage !== null, "a refused root");
    assert.equal(wording(form.actionMessage), "That folder selection is no longer available. Choose it again.");
  }
  assert.equal(starts(), 0);
});

cases.set("ledger-restored-cancelled-browse", async () => {
  const { harness, callbacks, restore, starts } = await ledgerScenario();
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  callbacks.onEdit("target", "D:\\typed");
  await callbacks.onValidate("target");
  const form = harness.model;
  const browse = deferred();
  harness.pickFolder = () => browse.promise;
  const picking = callbacks.onPick("source");
  await turns();
  restore();
  await turns();
  browse.resolve(null);
  await picking;
  assert.equal(form.source.candidate.ledger_instance, LEDGERS.old, "cancelling puts the old choice back");
  for (const _again of [1, 2, 3]) {
    callbacks.onStartPlan();
    await until(() => form.attempt === null && form.actionMessage !== null, "a refused start");
    assert.match(wording(form.actionMessage), /source folder selection is no longer available. Choose it again/);
  }
  assert.equal(starts(), 0);
});

// A remembered folder on two drives: the drive chosen after the restore is of the old ledger's id.
cases.set("ledger-restored-drive-choice", async () => {
  const { harness, callbacks, admitted, restore, starts } = await ledgerScenario();
  harness.admitLocation = async (purpose, candidate) => {
    harness.calls.push(["admit", purpose, structuredClone(candidate)]);
    const reply = await admitted(purpose, candidate);
    return purpose === "target" || candidate.selected_mount !== null ? reply
      : { ...reply, state: "ambiguous", choice_id: null, candidates: ["S:\\", "U:\\"], detail: "Choose a mount." };
  };
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  const form = harness.model;
  assert.equal(form.source.location.state, "ambiguous");
  restore();
  await turns();
  callbacks.onMount("source", 1);
  await until(() => form.actionMessage !== null && !form.source.pending, "a refused drive choice");
  assert.deepEqual(harness.calls.findLast(([name]) => name === "admit").slice(1), ["source", {
    kind: "remembered_location", location_id: "71", ledger_instance: LEDGERS.old, selected_mount: "U:\\" }]);
  assert.match(wording(form.actionMessage), /source folder selection is no longer available. Choose it again/);
  assert.deepEqual([form.source.candidate, form.source.location, form.source.mountIndex], [null, null, null],
    "the drives of the old folder are no longer offered");
  assert.equal(starts(), 0);
});

cases.set("ledger-restored-queued-pairs", async () => {
  const { harness, callbacks, restore, starts } = await ledgerScenario();
  // Both verified Recent pairs predate the restore. A typed pair remains usable.
  const children = [TASK_B, TASK_C, `task-${"d".repeat(32)}`];
  harness.createTask = async () => ({ task_id: children.shift() });
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  await callbacks.onAddPair();
  await callbacks.onAddPair();
  callbacks.onEdit("source", "C:\\typed");
  callbacks.onEdit("target", "D:\\typed");
  await callbacks.onAddPair();
  const checking = deferred();
  const { prepareSetup } = harness;
  harness.prepareSetup = (options) => checking.promise.then(() => prepareSetup(options));
  callbacks.onStartBatch();
  await until(() => harness.setup.batch[0].stage === "preparing", "preparing the first pair");
  restore();
  checking.resolve();
  await until(() => !harness.setup.batchRunning, "the batch");
  const [inflight, queued, typed] = harness.setup.batch;
  for (const row of [inflight, queued]) {
    assert.equal(row.state, "refused");
    assert.match(wording(row.message), bothAgain);
  }
  assert.equal(typed.state, "created");
  assert.equal(starts(), 1, "only the typed pair started");
  // A refused pair is never started again by itself.
  callbacks.onStartBatch();
  await turns();
  assert.equal(starts(), 1);
});

cases.set("ledger-restored-checked-pair", async () => {
  const { harness, callbacks, restore, starts } = await ledgerScenario();
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  await callbacks.onAddPair();
  restore();
  callbacks.onStartBatch();
  await until(() => harness.setup.batch[0]?.state === "refused", "a choice admitted before the restore");
  assert.match(wording(harness.setup.batch[0].message), bothAgain);
  assert.equal(starts(), 0);
});

cases.set("history-restored", async () => {
  const { harness, callbacks } = await ledgerScenario();
  await callbacks.onRecentPair(ledgerPair("7", LEDGERS.old), harness.model);
  const reads = harness.recentProbes;
  harness.data.afterRestore("history");
  await turns();
  assert.equal(harness.recentProbes, reads, "History's own restore touches no Setup");
  const entered = harness.historyEntries ?? 0;
  harness.railCallbacks.onHistory();
  harness.data.afterRestore("history");
  assert.equal(harness.historyEntries, entered + 2, "a shown History page reads again");
});

cases.set("create-check-original", async () => {
  const harness = await loadScenario();
  let createRetries = 0;
  harness.createTask = (onDelayed) => {
    harness.calls.push(["create"]);
    return delayedOriginal(onDelayed, () => {
      createRetries += 1;
      harness.listTasks = () => Promise.resolve({ tasks: [summary(TASK_A), summary(TASK_B)] });
      return Promise.resolve({ task_id: TASK_B });
    });
  };
  harness.railCallbacks.onCreate();
  await until(
    () => globalThis.document.querySelector("#host-status").textContent === wording(SETUP_CHECK_SENTINEL),
    "new-task uncertainty guidance",
  );
  assert.equal(harness.createStates.at(-1).recovery.canCheck, true, "New task retains one read-only Check");
  assert.equal(harness.createStates.at(-1).running, true);
  assert.match(
    globalThis.document.querySelector("#host-status").textContent,
    /^Outcome unavailable\. Select Check outcome/,
    "the same-document retry retains its pending create guidance",
  );
  harness.railCallbacks.onCreate();
  harness.railCallbacks.onCreate();
  await turns();
  await until(() => createRetries >= 1, "new-task Check reaches the original owner");
  await until(() => harness.task?.id === TASK_B, "original create owner adopts the result");
  assert.equal(harness.calls.filter((call) => call[0] === "create").length, 1);
});

cases.set("create-fixed-unknown", async () => {
  const harness = await loadScenario();
  harness.createTask = (onDelayed) => {
    harness.calls.push(["create"]);
    onDelayed(fakeRecoveryHandle({ state: "fixed-unknown", message: CREATE_FIXED_SENTINEL }));
    return Promise.reject(new harness.TaskCreateUncertainError());
  };
  harness.railCallbacks.onCreate();
  await until(() => globalThis.document.querySelector("#host-status").textContent
    === wording(CREATE_FIXED_SENTINEL), "fixed-unknown create guidance");
  assert.equal(harness.createStates.at(-1).recovery.state, "fixed-unknown",
    "a fixed unknown create keeps New task fenced without an observation retry");
  harness.railCallbacks.onCreate();
  await turns();
  assert.equal(harness.calls.filter((call) => call[0] === "create").length, 1,
    "repeated New task gestures cannot create another task after a fixed unknown");
});

cases.set("clear-own-batch", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\first-source");
  callbacks.onEdit("target", "D:\\first-target");
  await callbacks.onAddPair();
  const firstOriginResult = harness.setup.batch[0];
  firstOriginResult.state = "created";
  harness.railCallbacks.onCreate();
  await until(() => harness.task?.id === TASK_B && harness.model !== null, "clear-results second origin");
  callbacks.onEdit("source", "E:\\second-source");
  callbacks.onEdit("target", "F:\\second-target");
  await callbacks.onAddPair();
  harness.setup.batch[0].state = "refused";
  callbacks.onClearBatchResults();
  assert.deepEqual(harness.setup.batch, [], "Clear results removes this origin's terminal rows");
  harness.railCallbacks.onSelect(TASK_A);
  assert.equal(harness.setup.batch[0], firstOriginResult, "Clear results retains terminal rows from other origins");
});

cases.set("close-pending-fence", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\closing-source");
  callbacks.onEdit("target", "D:\\closing-target");
  await callbacks.onAddPair();
  const beforeClose = harness.calls.length;
  const closing = deferred();
  harness.closeTask = (...values) => {
    harness.calls.push(["close", ...values]);
    return closing.promise;
  };
  harness.railCallbacks.onClose(TASK_A);
  await until(() => harness.setup.closePending, "origin close pending");
  callbacks.onStartBatch();
  await turns();
  assert.equal(harness.calls.slice(beforeClose).some((call) => call[0] === "prepare" || call[0] === "admit"), false);
  assert.equal(harness.setup.batch[0].state, "queued", "a pending close cannot launch queued batch work");
  closing.resolve({ task_id: TASK_A, session_id: null, disposition: "closed" });
  await until(() => !harness.railTasks.some((task) => task.id === TASK_A), "origin close completion");
});

cases.set("close-fixed-unknown", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\closing-source");
  callbacks.onEdit("target", "D:\\closing-target");
  await callbacks.onAddPair();
  const beforeClose = harness.calls.length;
  harness.closeTask = (...values) => {
    harness.calls.push(["close", ...values.slice(0, 2)]);
    values.at(-1)(fakeRecoveryHandle({ state: "fixed-unknown", message: CLOSE_FIXED_SENTINEL }));
    return Promise.reject(new harness.TaskCloseUncertainError());
  };
  harness.railCallbacks.onClose(TASK_A);
  await until(() => harness.setup.closePending && harness.railTasks.find(
    (task) => task.id === TASK_A)?.attempts.close?.recovery?.message === CLOSE_FIXED_SENTINEL,
  "fixed-unknown Close keeps its form fence");
  callbacks.onStartPlan();
  callbacks.onStartInventory();
  callbacks.onStartBatch();
  await callbacks.onAddPair();
  harness.railCallbacks.onClose(TASK_A);
  await turns();
  assert.equal(harness.calls.filter((call) => call[0] === "close").length, 1,
    "fixed-unknown Close offers no replay");
  assert.equal(harness.calls.slice(beforeClose).some((call) => ["prepare", "admit", "start-plan", "start-inventory"].includes(call[0])),
    false, "unresolved Close fences every start and batch replacement");
  assert.equal(harness.setup.batch.length, 1);
});

// A Close pressed while the blank task's start is out, over the bridge's own Close
// and drain (bridge.js). The host answers each only as the case says.
const RACED = "5".repeat(32);
const passed = async () => { for (let step = 0; step < 5; step += 1) await new Promise((resolve) => setTimeout(resolve, 0)); };
async function closeStartScenario() {
  const harness = await loadScenario();
  const start = deferred();
  const sent = [];
  window.pywebview = { api: { dispatch(raw) {
    if (raw.startsWith("ack:")) return Promise.resolve(true);
    const { request_id, command, payload } = JSON.parse(raw);
    const reply = deferred();
    const answer = async (response) => {
      reply.resolve({ transport_version: 1, response_token: request_id, response: { schema_version: 1, request_id, ...response } });
      await passed();
    };
    sent.push({ command, payload, settle: (result) => answer({ ok: true, result }),
      refuse: (code) => answer({ ok: false, error: { code, message: ERROR_MESSAGES[code] } }) });
    return reply.promise;
  } } };
  const bridge = await (await assetModules(process.argv[2])).load("bridge.js");
  bridge.markBridgeOperational();
  harness.startTaskDrain = bridge.startTaskDrain;
  harness.closeTask = (...values) => bridge.closeTask(...values).catch((error) => {
    throw error instanceof bridge.TaskCloseUncertainError ? new harness.TaskCloseUncertainError() : error;
  });
  let starts = 0;
  harness.startPlan = () => { starts += 1; return start.promise; };
  const listed = [summary()];
  harness.listTasks = () => Promise.resolve({ tasks: structuredClone(listed) });
  harness.callbacks.onEdit("source", "C:\\one");
  harness.callbacks.onEdit("target", "D:\\one");
  harness.callbacks.onStartPlan();
  await until(() => starts === 1, "the start is sent");
  harness.railCallbacks.onClose(TASK_A);
  await until(() => sent.length === 1, "Close is sent under it");
  assert.deepEqual([sent[0].command, sent[0].payload], ["close_task", { task_id: TASK_A, session_id: null }]);
  const receipt = { task_id: TASK_A, request_id: "4".repeat(32), session_id: RACED };
  return {
    harness, sent, listed, close: sent[0], task: harness.probe.task(TASK_A),
    of: (command) => sent.filter((entry) => entry.command === command),
    async started() {
      listed.splice(0, 1, { ...summary(), session_id: RACED, session_state: "active", session_kind: "sync-plan",
        task_kind: "sync-plan", request_id: receipt.request_id, plan_request_id: receipt.request_id });
      start.resolve(receipt);
      await passed();
    },
    async startRefused() { start.reject(refusal("task_unavailable")); await passed(); },
  };
}

// The host refuses that Close, or its answer is late or lost: the start won, and
// the task follows its session with Close usable, whichever answer comes first.
for (const [answer, code] of [["refused", "task_unavailable"], ["busy", "bridge_busy"], ["unknown", "internal_error"], ["late", null]]) {
  for (const order of code === null ? ["start-first"] : ["start-first", "close-first"]) {
    cases.set(`close-start-${answer}-${order}`, async () => {
      const { taskGroup, taskRecoveryActions } = await import(
        pathToFileURL(join(process.argv[2], "task_status.js")).href);
      const s = await closeStartScenario();
      const { harness, task, close } = s;
      if (order === "close-first") await close.refuse(code);
      await s.started();
      if (order === "start-first" && code !== null) await close.refuse(code);
      assert.equal(harness.probe.task(TASK_A), task);
      assert.equal(task.snapshot.sessionId, RACED);
      assert.deepEqual(s.of("read_task_snapshot").map(({ payload }) => payload.session_id), [RACED], "its session is followed, once");
      await s.of("read_task_snapshot")[0].settle(liveSnapshot(RACED, "running", { task_id: TASK_A }));
      assert.equal(task.snapshot.snapshot?.revision, 1, "its updates reach it");
      assert.equal(s.of("read_task_snapshot").length, 2);
      const view = harness.railViews.get(TASK_A);
      assert.deepEqual([taskStatusDigest(task, false, view).title, taskGroup(task, view), taskRecoveryActions(task).message, view.closeBlockReason],
        ["Planning", "active", null, null], "and it reads as the start it is");
      harness.railCallbacks.onClose(TASK_A);
      await passed();
      assert.deepEqual(s.of("close_task").map(({ payload }) => payload.session_id), [null, RACED], "Close names the session");
      if (code === null) {
        await close.refuse("task_unavailable");
        assert.equal(task.attempts.close.state, "sending", "the first answer, last, settles nothing of the second Close");
      }
      s.listed.length = 0;
      await s.of("close_task")[1].settle({ task_id: TASK_A, session_id: RACED, disposition: "closed" });
      assert.equal(harness.probe.task(TASK_A), undefined);
      assert.equal(s.of("read_task_snapshot").length, 2, "nothing follows a closed task");
    });
  }
}

// The host closed the task instead: it goes, and no answer of its start brings it back.
for (const order of ["start-first", "close-first", "receipt-last"]) {
  cases.set(`close-start-closed-${order}`, async () => {
    const s = await closeStartScenario();
    if (order === "start-first") {
      await s.startRefused();
      assert.notEqual(s.harness.probe.task(TASK_A), undefined, "a refused start leaves the task to its Close");
    }
    s.listed.length = 0;
    await s.close.settle({ task_id: TASK_A, session_id: null, disposition: "closed" });
    assert.equal(s.harness.probe.task(TASK_A), undefined);
    if (order === "close-first") await s.startRefused();
    if (order === "receipt-last") await s.started();
    assert.equal(s.harness.probe.task(TASK_A), undefined);
    assert.deepEqual(s.of("read_task_snapshot"), []);
  });
}

cases.set("page-wide-batch-cap", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\capacity-source");
  callbacks.onEdit("target", "D:\\capacity-target");
  for (let index = 0; index < 48; index += 1) await callbacks.onAddPair();
  assert.equal(harness.setup.batch.length, 48);
  assert.equal(harness.setup.batchFull, true);
  harness.railCallbacks.onCreate();
  await until(() => harness.task?.id === TASK_B && harness.model !== null, "capacity second origin");
  callbacks.onEdit("source", "E:\\other-source");
  callbacks.onEdit("target", "F:\\other-target");
  await callbacks.onAddPair();
  assert.equal(harness.setup.batchFull, true, "the 48-pair cap is page-wide across origins");
  assert.deepEqual(harness.setup.batch, []);
});

cases.set("batch-origin-ownership", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\origin-source");
  callbacks.onEdit("target", "D:\\origin-target");
  await callbacks.onAddPair();
  const originRow = harness.setup.batch[0];
  harness.railCallbacks.onCreate();
  await until(() => harness.task?.id === TASK_B && harness.model !== null, "fresh second task");
  assert.deepEqual(harness.setup.batch, [], "a fresh task does not inherit another Setup's batch");
  callbacks.onRemoveBatchRow(originRow);
  harness.railCallbacks.onSelect(TASK_A);
  assert.equal(harness.setup.batch[0], originRow, "cross-origin removal is refused and navigation restores the origin batch");
  callbacks.onRemoveBatchRow(originRow);
  assert.deepEqual(harness.setup.batch, [], "queued origin row is removable");
  await callbacks.onAddPair();
  harness.railCallbacks.onClose(TASK_A);
  await until(() => harness.calls.some((call) => call[0] === "close"), "origin close");
  await until(() => harness.task?.id === TASK_B && harness.model !== null, "closed origin selection");
  assert.deepEqual(harness.setup.batch, [], "confirmed origin close discards its queued rows");
});

cases.set("sync-batch-retained-in-inventory", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\sync-source");
  callbacks.onEdit("target", "D:\\sync-target");
  await callbacks.onAddPair();
  assert.equal(harness.setup.batch.length, 1, "sync Setup owns its queued row");
  callbacks.onMode("inventory");
  assert.deepEqual(harness.setup.batch, [], "Inventory hides the sync batch rows");
  assert.equal(harness.setup.batchFull, false, "Inventory has no batch cap");
  assert.equal(harness.setup.batchPending, false, "Inventory is not batch-pending");
  callbacks.onEdit("source", "I:\\inventory");
  callbacks.onStartInventory();
  await until(() => harness.calls.some((call) => call[0] === "start-inventory"), "inventory start with queued sync row");
  callbacks.onMode("sync-plan");
  assert.equal(harness.setup.batch.length, 1, "returning to Sync restores the retained row");
});

for (const mode of ["sync-plan", "inventory"]) {
  for (const outcome of ["resolved", "unresolved", "missing", "rejected", "edited"]) {
  cases.set(`blur-admission-${mode}-${outcome}`, async () => {
    const harness = await loadScenario();
    const callbacks = harness.callbacks;
    callbacks.onMode(mode);
    callbacks.onEdit("source", "C:\\source");
    if (mode === "sync-plan") callbacks.onEdit("target", "D:\\target");
    const rowName = mode === "sync-plan" ? "target" : "source";
    const purpose = mode === "sync-plan" ? "target" : "inventory";
    if (outcome !== "unresolved") {
      callbacks.onValidate(rowName);
      await until(() => harness.model[rowName].location !== null, "prior resolved choice");
      callbacks.onEdit(rowName, "E:\\changed");
      assert.equal(harness.model[rowName].location, null, "editing releases the earlier choice");
    }
    const check = deferred();
    const originalAdmit = harness.admitLocation;
    harness.admitLocation = (requestedPurpose, candidate) => {
      if (requestedPurpose !== purpose) return originalAdmit(requestedPurpose, candidate);
      harness.calls.push(["shared-check", requestedPurpose, structuredClone(candidate)]);
      return check.promise;
    };
    callbacks.onValidate(rowName);
    const start = mode === "sync-plan" ? callbacks.onStartPlan : callbacks.onStartInventory;
    const startCommand = mode === "sync-plan" ? "start-plan" : "start-inventory";
    start();
    start();
    assert.equal(harness.model.attempt?.running, true, `${mode}: activation waits for blur admission`);
    assert.equal(harness.model.attempt.dispatched, false);
    await turns();
    assert.equal(harness.calls.some((call) => call[0] === startCommand), false);
    if (outcome === "edited") {
      // The existing revision guard also covers an edit committed during the wait.
      harness.model[rowName].revision += 1;
      harness.model.revision += 1;
    }
    if (outcome === "rejected") check.reject(new Error("folder probe refused"));
    else check.resolve(outcome === "missing"
      ? { ...choice(purpose, "8"), state: "missing", choice_id: null, detail: "Reconnect this folder." }
      : choice(purpose, "8"));
    await until(() => harness.model.attempt === null, `${mode}: shared check settles`);
    const starts = harness.calls.filter((call) => call[0] === startCommand);
    const approved = outcome === "resolved" || outcome === "unresolved";
    assert.equal(starts.length, approved ? 1 : 0, `${mode}: ${outcome}`);
    if (approved) {
      assert.equal(starts[0][mode === "sync-plan" ? 3 : 2], CHOICE("8"), "uses the new check's approval");
      assert.equal(harness.model[rowName].pending, false);
      assert.equal(harness.model[rowName].admissionPromise, null);
    }
    assert.equal(harness.calls.filter((call) => call[0] === "shared-check").length, 1);
  });
  }
}

cases.set("pair-refusal-no-recheck", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\slow-source");
  callbacks.onEdit("target", "D:\\missing-target");
  const sourceCheck = deferred();
  const targetCheck = deferred();
  harness.admitLocation = (purpose) => {
    harness.calls.push(["admit", purpose]);
    return purpose === "source" ? sourceCheck.promise : targetCheck.promise;
  };
  callbacks.onValidate("target");
  callbacks.onStartPlan();
  await until(() => harness.calls.filter((call) => call[0] === "admit").length === 2, "both folder probes running");
  targetCheck.resolve({ ...choice("target", "2"), state: "missing", choice_id: null, detail: "Reconnect target." });
  await until(() => !harness.model.target.pending, "target refusal precedes source completion");
  sourceCheck.resolve(choice("source", "1"));
  await until(() => harness.model.attempt === null, "refused shared pair settles");
  assert.equal(harness.calls.filter((call) => call[0] === "admit").length, 2,
    "a target check settling during the source wait is not repeated");
  assert.equal(harness.calls.some((call) => call[0] === "start-plan"), false);
});

cases.set("sync-admission-refusal", async () => {
  const harness = await loadScenario();
  harness.callbacks.onEdit("source", "C:\\refused-source");
  const originalAdmit = harness.admitLocation;
  harness.admitLocation = () => { throw new Error("request refused before dispatch"); };
  harness.callbacks.onValidate("source");
  await until(() => !harness.model.source.pending, "synchronous admission refusal settles");
  assert.equal(harness.model.source.admissionPromise, null);
  harness.admitLocation = originalAdmit;
  harness.callbacks.onValidate("source");
  await until(() => harness.model.source.location?.state === "resolved", "fresh check after refusal");
});

for (const outcome of ["resolved", "edited", "missing", "rejected", "exit"]) {
  cases.set(`add-pair-awaits-${outcome}`, async () => {
    const harness = await loadScenario();
    const { callbacks } = harness;
    callbacks.onEdit("source", "C:\\queued-source");
    callbacks.onEdit("target", "D:\\queued-target");
    const check = deferred();
    let checks = 0;
    const { admitLocation } = harness;
    harness.admitLocation = (purpose, candidate) => {
      if (purpose === "source") return admitLocation(purpose, candidate);
      checks += 1;
      return check.promise;
    };
    callbacks.onValidate("target");
    const adding = callbacks.onAddPair();
    await turns();
    assert.equal(harness.setup.batch.length, 0, "no pair until both folders resolve");
    if (outcome === "exit") {
      assert.equal(globalThis.namiCloseBatch(1), 0);
      assert.equal(globalThis.namiStayOpen(1), true);
    }
    if (outcome === "edited") callbacks.onEdit("target", "D:\\later-target");
    if (outcome === "rejected") check.reject(new Error("refused"));
    else if (outcome === "missing") check.resolve({ ...choice("target", "8"), state: "missing", choice_id: null });
    else check.resolve(choice("target", "8", "D:\\queued-target"));
    await adding;
    assert.equal(checks, 1, "Add pair shares the pending blur check");
    assert.equal(harness.setup.batch.length, outcome === "resolved" ? 1 : 0);
    if (outcome !== "resolved") return;
    const [queued] = harness.setup.batch;
    assert.equal(queued.target.location.choice_id, CHOICE("8"));
    callbacks.onEdit("target", "D:\\later-target");
    assert.equal(queued.target.text, "D:\\queued-target");
    callbacks.onStartBatch();
    await until(() => queued.state === "created", "the queued pair starts");
    assert.equal(harness.calls.find((call) => call[0] === "start-plan")[3], CHOICE("8"));
    assert.equal(checks, 1);
  });
}

for (const rowName of ["source", "target"]) {
  cases.set(`batch-ignores-live-blur-${rowName}`, async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\queued-source");
  callbacks.onEdit("target", "D:\\queued-target");
  await callbacks.onAddPair();
  const form = harness.model;
  const queued = harness.setup.batch[0];
  callbacks.onOption("deletion_policy", "additive");
  const editedPath = "E:\\editable-folder";
  callbacks.onEdit(rowName, editedPath);
  const liveCheck = deferred();
  const originalAdmit = harness.admitLocation;
  harness.admitLocation = (purpose, candidate) => {
    if (candidate.path !== editedPath) return originalAdmit(purpose, candidate);
    harness.calls.push(["live-check", purpose, structuredClone(candidate)]);
    return liveCheck.promise;
  };
  callbacks.onValidate(rowName); // textbox blur immediately before activation
  callbacks.onStartBatch();
  callbacks.onStartBatch();
  assert.equal(harness.setup.batchRunning, true, `${rowName} blur does not refuse Create batch`);
  await until(() => queued.state === "created", "saved pair starts while live check remains pending");
  assert.equal(form[rowName].pending, true);
  assert.deepEqual(harness.calls.filter((call) => call[0] === "admit").map((call) => call.slice(1)), [
    ["source", { kind: "literal_path", path: "C:\\queued-source", selected_mount: null }],
    ["target", { kind: "literal_path", path: "D:\\queued-target", selected_mount: null }],
  ]);
  const starts = harness.calls.filter((call) => call[0] === "start-plan");
  assert.equal(starts.length, 1, "repeated activation keeps one batch start");
  assert.deepEqual(starts[0].slice(1, 4), [TASK_B, CHOICE("1"), CHOICE("2")]);
  assert.deepEqual(starts[0][4], DEFAULT_OPTIONS, "the queued options are independent of later edits");
  assert.equal(harness.calls.filter((call) => call[0] === "create").length, 1);
  assert.equal(harness.calls.filter((call) => call[0] === "live-check").length, 1);
  liveCheck.resolve({ ...choice(rowName, "8"), state: "missing", choice_id: null });
  await until(() => !form[rowName].pending, "unrelated live check settles");
  assert.equal(queued.state, "created", "live refusal does not rewrite the saved pair result");
  });
}

cases.set("gesture-and-retry-owner", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\source");
  callbacks.onEdit("target", "D:\\target");
  const pendingAdmission = deferred();
  harness.admitLocation = (purpose, candidate) => {
    harness.calls.push(["admit", purpose, structuredClone(candidate)]);
    return pendingAdmission.promise;
  };
  callbacks.onStartPlan();
  await until(() => harness.calls.some((call) => call[0] === "admit"), "delayed Start admission");
  const firstModel = harness.model;
  firstModel.options.deletion_policy = "additive";
  firstModel.revision += 1;
  pendingAdmission.resolve(choice("source", "1"));
  await until(() => firstModel.attempt === null, "stale form attempt abandoned");
  assert.equal(harness.calls.some((call) => call[0] === "prepare"), false);
  assert.equal(harness.calls.some((call) => call[0] === "start-plan"), false);

  callbacks.onOption("deletion_policy", "trash");
  harness.admitLocation = (purpose, candidate) => {
    harness.calls.push(["admit", purpose, structuredClone(candidate)]);
    return Promise.resolve(choice(purpose, purpose === "target" ? "2" : "1"));
  };
  const pendingPlan = deferred();
  harness.startPlan = (...values) => {
    values.at(-1)(fakeRecoveryHandle({ state: "pending", canCheck: true,
      check: async () => assert.fail("late delivery needs no Check") }));
    return pendingPlan.promise;
  };
  callbacks.onStartPlan();
  await until(() => firstModel.attempt?.dispatched === true, "planning dispatched");
  assert.equal(harness.dispatchedPlanningRendered, true,
    "planning state must repaint before the start response arrives");
  pendingPlan.resolve({ task_id: TASK_A, request_id: "4".repeat(32), session_id: "5".repeat(32) });
  await until(() => firstModel.attempt === null, "planning response settled");
  let planRetries = 0;
  harness.startPlan = (...values) => {
    harness.calls.push(["start-plan", ...values]);
    return delayedOriginal(values.at(-1), () => {
      planRetries += 1;
      return Promise.resolve({ task_id: TASK_A, request_id: "4".repeat(32), session_id: "5".repeat(32) });
    });
  };
  callbacks.onStartPlan();
  await until(() => firstModel.attempt?.recovery?.canCheck === true, "plan uncertainty retained");
  callbacks.onStartPlan();
  await until(() => planRetries === 1 && firstModel.attempt === null, "same plan retry closure");
  assert.equal(harness.calls.filter((call) => call[0] === "start-plan").length, 1);

  callbacks.onMode("inventory");
  assert.equal(firstModel.source.location, null, "mode change drops source-purpose authority");
  harness.pickFolder = (purpose) => {
    harness.calls.push(["pick", purpose]);
    return Promise.resolve(choice(purpose, "3", "I:\\inventory"));
  };
  callbacks.onPick("source");
  await until(() => firstModel.source.location?.purpose === "inventory", "inventory picker result");
  assert.deepEqual(harness.calls.findLast((call) => call[0] === "pick"), ["pick", "inventory"]);
  assert.equal(harness.model, firstModel, "editable Setup identity survives task refresh");
  assert.equal(firstModel.mode, "inventory");
  let inventoryRetries = 0;
  harness.startInventory = (...values) => {
    harness.calls.push(["start-inventory", ...values]);
    return delayedOriginal(values.at(-1), () => {
      inventoryRetries += 1;
      return Promise.resolve({ task_id: TASK_A, request_id: "6".repeat(32), session_id: "7".repeat(32) });
    });
  };
  callbacks.onStartInventory();
  await until(() => harness.model.attempt?.recovery?.canCheck === true, "inventory uncertainty retained");
  callbacks.onStartInventory();
  await until(() => inventoryRetries === 1 && firstModel.attempt === null, "same inventory retry closure");
  assert.equal(harness.calls.filter((call) => call[0] === "start-inventory").length, 1);

  callbacks.onMode("sync-plan");
  callbacks.onEdit("source", "C:\\clone");
  harness.admitLocation = (purpose, candidate) => {
    harness.calls.push(["admit", purpose, structuredClone(candidate)]);
    if (candidate.selected_mount === null) {
      return Promise.resolve({
        purpose, state: "ambiguous", choice_id: null, continuation_id: null,
        display: "C:\\clone", location_id: "11", candidates: ["C:\\", "E:\\"], detail: "Choose a mount.",
      });
    }
    return Promise.resolve(choice(purpose, "4", candidate.selected_mount));
  };
  callbacks.onValidate("source");
  await until(() => firstModel.source.location?.state === "ambiguous", "typed ambiguity");
  callbacks.onMount("source", 1);
  await until(() => firstModel.source.location?.state === "resolved", "typed ambiguity mount");
  assert.deepEqual(harness.calls.findLast((call) => call[0] === "admit").slice(1), [
    "source", { kind: "literal_path", path: "C:\\clone", selected_mount: "E:\\" },
  ]);

  const continuationId = CHOICE("c");
  harness.pickFolder = (purpose) => Promise.resolve({
    purpose, state: "ambiguous", choice_id: null, continuation_id: continuationId,
    display: "picker clone", location_id: "12", candidates: ["M:\\", "N:\\"], detail: "Choose a mount.",
  });
  harness.admitLocation = (purpose, candidate) => {
    harness.calls.push(["admit", purpose, structuredClone(candidate)]);
    return Promise.resolve(choice(purpose, "5", "N:\\"));
  };
  callbacks.onPick("source");
  await until(() => firstModel.source.continuationId === continuationId, "picker continuation");
  callbacks.onMount("source", 1);
  await until(() => firstModel.source.location?.state === "resolved", "picker continuation choice");
  assert.deepEqual(harness.calls.findLast((call) => call[0] === "admit").slice(1), [
    "source", { continuation_id: continuationId, mount_index: 1 },
  ]);

  const pair = {
    mapping_id: "21",
    source: { location_id: "22", ledger_instance: "c".repeat(32), display: "S:\\recent", last_used_at: "2026-09-11T00:00:00+00:00" },
    target: { location_id: "23", ledger_instance: "c".repeat(32), display: "T:\\recent", last_used_at: "2026-09-11T00:00:00+00:00" },
    last_used_at: "2026-09-11T00:00:00+00:00",
  };
  harness.recents.pairs.push(pair);
  callbacks.onRefreshRecents();
  await until(() => harness.setup.recentPairAvailability["21"]?.source === "online" &&
    harness.setup.recentPairAvailability["21"]?.target === "online", "recent pair probe");
  callbacks.onRecentPair(pair, firstModel);
  await until(() => firstModel.target.location?.state === "resolved", "recent pair admission");
  const recentAdmissions = harness.calls.filter((call) => call[0] === "admit").slice(-2);
  assert.deepEqual(recentAdmissions.map((call) => call.slice(1)), [
    ["source", { kind: "remembered_location", location_id: "22", ledger_instance: "c".repeat(32), selected_mount: null }],
    ["target", { kind: "remembered_location", location_id: "23", ledger_instance: "c".repeat(32), selected_mount: null }],
  ]);
});

cases.set("folder-drop", async () => {
  const harness = await loadScenario({ extra: [summary(TASK_B)] });
  const { callbacks, model } = harness;
  const files = [{}];
  callbacks.onEdit("source", "C:\\source");
  await callbacks.onValidate("source");
  const prior = model.source.location;
  for (const refusal of [null, false, { state: "missing" }]) {
    harness.pickFolder = async () => refusal;
    await callbacks.onPick("source", files);
    assert.equal(model.source.location, prior);
    assert.equal(model.actionMessage.code, refusal === false ? "drop_file" : "drop_folder");
  }
  const drop = deferred();
  harness.pickFolder = () => drop.promise;
  const waiting = callbacks.onPick("source", files);
  assert.equal(callbacks.pickerBusy(), true);
  harness.railCallbacks.onSelect(TASK_B);
  await until(() => harness.model !== model, "other task");
  harness.railCallbacks.onSelect(TASK_A);
  drop.resolve(choice("source", "3"));
  await waiting;
  assert.equal(callbacks.pickerBusy(), false);
  assert.equal(model.source.location, prior);
  const edit = callbacks.onPick("target", files);
  callbacks.onEdit("target", "typed");
  await edit;
  assert.equal(model.target.text, "typed");
  callbacks.onMode("inventory");
  harness.pickFolder = async (purpose, items) => {
    assert.equal(items, files);
    assert.equal(purpose, "inventory");
    return choice(purpose, "5");
  };
  await callbacks.onPick("source", files);
  assert.equal(model.source.location.purpose, "inventory");
  assert.equal(model.source.candidate, null);
});

cases.set("picker-cancel-preserves-choice", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\source");
  await callbacks.onValidate("source");
  await until(() => harness.model.source.location?.state === "resolved", "picker-cancel baseline");
  const baseline = {
    location: harness.model.source.location,
    candidate: structuredClone(harness.model.source.candidate),
    text: harness.model.source.text,
    revision: harness.model.source.revision,
    admissionRevision: harness.model.source.admissionRevision,
  };
  const cancel = deferred();
  harness.pickFolder = () => cancel.promise;
  callbacks.onPick("source");
  await until(() => harness.model.source.location === null, "picker pending state");
  cancel.resolve(null);
  await until(() => harness.model.source.location === baseline.location, "picker cancel restores authority");
  assert.deepEqual(harness.model.source.candidate, baseline.candidate);
  assert.equal(harness.model.source.text, baseline.text);
  assert.ok(harness.model.source.revision > baseline.revision);
  assert.ok(harness.model.source.admissionRevision > baseline.admissionRevision);

  const failed = deferred();
  harness.pickFolder = () => failed.promise;
  callbacks.onPick("source");
  failed.reject(new Error("picker failed"));
  await until(() => harness.model.source.location === baseline.location, "picker error restores authority");

  const staleCancel = deferred();
  harness.pickFolder = () => staleCancel.promise;
  callbacks.onPick("source");
  callbacks.onEdit("source", "C:\\replacement");
  staleCancel.resolve(null);
  await turns();
  assert.equal(harness.model.source.location, null, "stale picker cancel cannot restore old authority");
  assert.deepEqual(harness.model.source.candidate, {
    kind: "literal_path", path: "C:\\replacement", selected_mount: null,
  });
});

cases.set("plan-fixed-unknown", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\source");
  callbacks.onEdit("target", "D:\\target");
  harness.startPlan = (...values) => {
    harness.calls.push(["start-plan", ...values.slice(0, 4)]);
    values.at(-1)(fakeRecoveryHandle({ state: "fixed-unknown", message: PLAN_FIXED_SENTINEL }));
    return Promise.reject(new harness.StartPlanUncertainError());
  };
  callbacks.onStartPlan();
  await until(() => harness.model.attempt?.recovery?.state === "fixed-unknown", "fixed-unknown plan retained");
  assert.equal(harness.model.attempt.recovery.message, PLAN_FIXED_SENTINEL);
  const form = harness.model;
  callbacks.onStartPlan();
  callbacks.onStartInventory();
  callbacks.onMode("inventory");
  await callbacks.onAddPair();
  await turns();
  assert.equal(harness.model, form, "the same form retains the unknown intent");
  assert.equal(form.mode, "sync-plan", "mode replacement stays fenced");
  assert.equal(harness.setup.batch.length, 0, "unknown plan cannot seed a batch");
  assert.equal(harness.calls.filter((call) => call[0] === "start-plan").length, 1,
    "unknown plan cannot submit another effect");
  assert.equal(harness.calls.some((call) => call[0] === "start-inventory"), false);
});

cases.set("stale-edit-reply", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\original");
  callbacks.onEdit("target", "D:\\target");
  const original = deferred();
  harness.admitLocation = (purpose, candidate) => {
    harness.calls.push(["admit", purpose, structuredClone(candidate)]);
    if (candidate.path === "C:\\original") return original.promise;
    return Promise.resolve(choice(purpose, purpose === "source" ? "4" : "2", candidate.path));
  };
  callbacks.onValidate("source");
  await until(() => harness.model.source.pending, "original admission pending");
  assert.equal(harness.railViews.get(harness.task.id).closeBlockReason, null, "folder admission alone does not fence Close");
  callbacks.onEdit("source", "C:\\replacement");
  callbacks.onValidate("source");
  await until(() => harness.model.source.location?.choice_id === CHOICE("4"), "fresh choice admitted");
  original.resolve(choice("source", "1", "C:\\original"));
  await turns();
  assert.equal(harness.model.source.text, "C:\\replacement");
  assert.equal(harness.model.source.location.choice_id, CHOICE("4"), "late old admission cannot restore old authority");
  callbacks.onStartPlan();
  await until(() => harness.calls.some((call) => call[0] === "start-plan"), "latest choice feeds Start");
  assert.equal(harness.calls.find((call) => call[0] === "start-plan")[2], CHOICE("4"));
});

cases.set("frozen-inventory", async () => {
  const inventorySnapshot = {
    setup_state: "frozen", task_kind: "inventory", source: null, target: null,
    root: { display: "R:\\library" }, options: null, plan_again: null, can_edit: false,
  };
  const harness = await loadScenario({ snapshot: inventorySnapshot });
  assert.equal(harness.model.mode, "inventory");
  assert.equal(harness.model.source.text, "R:\\library");
  assert.equal(harness.model.source.candidate, null, "a frozen folder is shown, never sent");
  assert.equal(harness.model.target.text, "");
});

cases.set("frozen-plan", async () => {
  const planSnapshot = {
    setup_state: "frozen", task_kind: "sync-plan", can_edit: false,
    source: { display: "C:\\source" },
    target: { display: "D:\\target" }, root: null,
    options: structuredClone(DEFAULT_OPTIONS),
    plan_again: { source_state: "resolved", source_candidates: [], target_state: "resolved", target_candidates: [] },
  };
  const harness = await loadScenario({ snapshot: planSnapshot });
  let retries = 0;
  harness.planAgain = (...values) => {
    harness.calls.push(["plan-again", ...values]);
    return delayedOriginal(values.at(-1), () => {
      retries += 1;
      return Promise.resolve({ task_id: TASK_B, request_id: "8".repeat(32), session_id: "9".repeat(32) });
    });
  };
  harness.callbacks.onPlanAgain();
  await until(() => harness.model.attempt?.recovery?.canCheck === true, "Plan-again uncertainty retained");
  harness.callbacks.onPlanAgain();
  await until(() => retries === 1, "same Plan-again retry closure");
  assert.equal(harness.calls.filter((call) => call[0] === "plan-again").length, 1);
  assert.equal(harness.model.artifactReady, true);
});

for (const sessionState of ["active", "failed"]) {
  cases.set(`frozen-plan-session-${sessionState}`, async () => {
  const planSnapshot = {
    setup_state: "frozen", task_kind: "sync-plan", can_edit: false,
    source: { display: "C:\\source" },
    target: { display: "D:\\target" }, root: null,
    options: structuredClone(DEFAULT_OPTIONS), plan_again: null,
  };
  const harness = await loadScenario({
    snapshot: planSnapshot,
    initialSummary: {
      ...summary(),
      session_id: "5".repeat(32),
      session_state: sessionState,
      task_kind: "sync-plan",
      request_id: "6".repeat(32),
    },
  });
  assert.equal(harness.setup.sessionState, sessionState);
  assert.equal(harness.model.artifactReady, false, `${sessionState} start snapshot has no plan artifact`);
  assert.equal(harness.model.canPlanAgain, false);
  });
}

cases.set("mixed-batch-recovery", async () => {
  const harness = await loadScenario();
  const { callbacks } = harness;
  callbacks.onEdit("source", "C:\\source");
  callbacks.onEdit("target", "D:\\target");
  await callbacks.onAddPair();
  await callbacks.onAddPair();
  let creates = 0;
  let checks = 0;
  harness.createTask = onDelayed => {
    if (++creates === 1) {
      onDelayed(fakeRecoveryHandle({ state: "fixed-unknown", message: CREATE_FIXED_SENTINEL }));
      return Promise.reject(new harness.TaskCreateUncertainError());
    }
    return delayedOriginal(onDelayed, () => {
      checks += 1;
      return { task_id: TASK_B };
    });
  };
  callbacks.onStartBatch();
  await until(() => harness.setup.canCheckBatch, "second create can be observed");
  assert.equal(harness.setup.batchUnknown, true);
  callbacks.onStartBatch();
  await until(() => !harness.setup.batchRunning, "second create settled");
  assert.equal(harness.setup.canCheckBatch, false);
  assert.deepEqual(harness.setup.batch.map(row => row.state), ["unknown", "created"]);
  callbacks.onStartBatch();
  await turns();
  assert.deepEqual([creates, checks], [2, 1], "no replay or new batch");
});

cases.set("serial-batch", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  harness.pickFolder = (purpose) => Promise.resolve(choice(purpose, purpose === "source" ? "6" : "7"));
  callbacks.onPick("source");
  await until(() => harness.model.source.location?.state === "resolved", "resolved source picker");
  callbacks.onPick("target");
  await until(() => harness.model.target.location?.state === "resolved", "resolved picker pair");
  assert.equal(harness.model.source.candidate, null);
  await callbacks.onAddPair();
  const prepare = deferred();
  harness.prepareSetup = (options) => {
    harness.calls.push(["prepare", structuredClone(options)]);
    return prepare.promise;
  };
  let createRetries = 0;
  harness.createTask = (onDelayed) => {
    harness.calls.push(["create"]);
    return delayedOriginal(onDelayed, () => {
      createRetries += 1;
      harness.listTasks = () => Promise.resolve({ tasks: [summary(TASK_A), summary(TASK_B)] });
      return Promise.resolve({ task_id: TASK_B });
    });
  };
  let startRetries = 0;
  harness.startPlan = (...values) => {
    harness.calls.push(["start-plan", ...values]);
    return delayedOriginal(values.at(-1), () => {
      startRetries += 1;
      return Promise.resolve({ task_id: TASK_B, request_id: "4".repeat(32), session_id: "5".repeat(32) });
    });
  };
  callbacks.onStartBatch();
  callbacks.onStartBatch();
  await callbacks.onAddPair();
  assert.equal(harness.setup.batch.length, 1, "running batch rejects add and reentrant Start");
  prepare.resolve(structuredClone(DEFAULT_OPTIONS));
  await until(() => harness.setup.batch[0].stage === "creating"
    && harness.setup.batch[0].recovery?.canCheck === true, "create uncertainty retained");
  assert.equal(harness.setup.batch[0].stage, "creating");
  assert.ok(harness.railViews.get(TASK_A).closeBlockReason);
  harness.railCallbacks.onClose(TASK_A);
  await turns();
  assert.equal(harness.calls.some((call) => call[0] === "close"), false, "uncertain origin cannot be closed");
  callbacks.onStartBatch();
  await until(() => harness.setup.batch[0].stage === "starting" &&
    harness.setup.batch[0].state === "submitting" && harness.setup.batchRunning &&
    harness.railTasks.some((task) => task.id === TASK_B), "start uncertainty and child retained");
  assert.equal(createRetries, 1);
  assert.equal(harness.calls.filter((call) => call[0] === "create").length, 1);
  harness.railCallbacks.onSelect(TASK_B);
  assert.match(wording(harness.setup.batchMessage), /Task 1/, "the child points back to its batch origin");
  const startsBeforeBlockedChild = harness.calls.filter((call) => call[0] === "start-plan").length;
  callbacks.onStartPlan();
  callbacks.onMode("inventory");
  callbacks.onEdit("source", "I:\\blocked-inventory");
  const inventoryStartsBeforeBlockedChild = harness.calls.filter((call) => call[0] === "start-inventory").length;
  callbacks.onStartInventory();
  await turns();
  assert.deepEqual(harness.setup.batch, [], "Inventory does not expose the uncertain sync row");
  assert.equal(harness.setup.batchPending, true, "uncertain child ownership still guards Inventory");
  assert.match(wording(harness.setup.batchMessage), /Task 1/, "Inventory directs the child back to its batch origin");
  assert.equal(harness.calls.filter((call) => call[0] === "start-inventory").length,
    inventoryStartsBeforeBlockedChild, "uncertain batch child cannot start Inventory");
  harness.railCallbacks.onClose(TASK_B);
  await turns();
  assert.equal(harness.calls.filter((call) => call[0] === "start-plan").length, startsBeforeBlockedChild,
    "the uncertain batch child cannot start a separate plan");
  assert.equal(harness.calls.some((call) => call[0] === "close"), false,
    "the uncertain batch child cannot close before exact retry settles");
  harness.railCallbacks.onSelect(TASK_A);
  callbacks.onStartBatch();
  await until(() => startRetries === 1 && harness.setup.batch[0].state === "created", "batch start retry");
  assert.equal(harness.calls.filter((call) => call[0] === "start-plan").length, 1);
  assert.equal(harness.calls.filter((call) => call[0] === "admit").length, 0, "resolved picker rows need no candidate");
});

cases.set("form-owner", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  harness.pickFolder = (purpose) => Promise.resolve(choice(purpose, purpose === "source" ? "6" : "7"));
  callbacks.onPick("source");
  await until(() => harness.model.source.location?.state === "resolved", "form-owner source");
  callbacks.onPick("target");
  await until(() => harness.model.target.location?.state === "resolved", "form-owner locations");
  await callbacks.onAddPair();
  const formPrepare = deferred();
  let prepareCalls = 0;
  harness.prepareSetup = (options) => {
    harness.calls.push(["prepare", structuredClone(options)]);
    prepareCalls += 1;
    return prepareCalls === 1 ? formPrepare.promise : Promise.resolve(structuredClone(options));
  };
  callbacks.onStartPlan();
  await turns();
  assert.equal(prepareCalls, 0, "a pending origin batch blocks a separate form start");
  assert.equal(harness.setup.batchPending, true);
  assert.equal(harness.setup.batchMessage, null, "ordinary origin batch state needs no generic instruction");
  callbacks.onRemoveBatchRow(harness.setup.batch[0]);
  callbacks.onStartPlan();
  await until(() => prepareCalls === 1, "form starts after queued batch removal");
  formPrepare.resolve(structuredClone(DEFAULT_OPTIONS));
  await until(() => harness.model.attempt === null, "form owner released");
});

cases.set("batch-owner", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  harness.pickFolder = (purpose) => Promise.resolve(choice(purpose, purpose === "source" ? "8" : "9"));
  callbacks.onPick("source");
  await until(() => harness.model.source.location?.state === "resolved", "batch-owner source");
  callbacks.onPick("target");
  await until(() => harness.model.target.location?.state === "resolved", "batch-owner locations");
  await callbacks.onAddPair();
  const batchPrepare = deferred();
  harness.prepareSetup = (options) => {
    harness.calls.push(["prepare", structuredClone(options)]);
    return batchPrepare.promise;
  };
  callbacks.onStartBatch();
  await until(() => harness.setup.batchRunning, "active batch owner");
  callbacks.onStartPlan();
  await turns();
  assert.equal(harness.calls.filter((call) => call[0] === "start-plan").length, 0,
    "active batch blocks form submission");
  harness.model.options.deletion_policy = "additive";
  batchPrepare.resolve(structuredClone(DEFAULT_OPTIONS));
  await until(() => !harness.setup.batchRunning, "batch owner released");
  assert.equal(harness.setup.batch[0].options.deletion_policy, "trash",
    "the row retains the exact options frozen when it was added");
  callbacks.onStartPlan();
  await until(() => harness.calls.some((call) => call[0] === "start-plan" && call[1] === TASK_A),
    "form start resumes after batch owner");
});

cases.set("removed-later-row", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  harness.pickFolder = (purpose) => Promise.resolve(choice(purpose, purpose === "source" ? "8" : "9"));
  callbacks.onPick("source");
  await until(() => harness.model.source.location?.state === "resolved", "replacement source picker");
  callbacks.onPick("target");
  await until(() => harness.model.target.location?.state === "resolved", "replacement pair");
  await callbacks.onAddPair();
  await callbacks.onAddPair();
  const firstCreate = deferred();
  harness.createTask = (onDelayed) => {
    harness.calls.push(["create"]);
    return firstCreate.promise;
  };
  callbacks.onStartBatch();
  await until(() => harness.calls.filter((call) => call[0] === "create").length === 1, "first serial create");
  assert.equal(harness.calls.some((call) => call[0] === "start-plan"), false);
  callbacks.onRemoveBatchRow(harness.setup.batch[1]);
  assert.equal(harness.setup.batch.length, 1, "a later queued row is removable during the serial run");
  firstCreate.resolve({ task_id: TASK_B });
  await until(() => harness.setup.batch.every((row) => row.state === "created"), "retained row completes after create");
  assert.equal(harness.calls.filter((call) => call[0] === "start-plan").length, 1);
  assert.equal(harness.calls.filter((call) => call[0] === "create").length, 1);
});

cases.set("option-snapshot-canonicalization", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  harness.pickFolder = (purpose) => Promise.resolve(choice(purpose, purpose === "source" ? "4" : "5"));
  callbacks.onPick("source");
  await until(() => harness.model.source.location?.state === "resolved", "snapshot source");
  callbacks.onPick("target");
  await until(() => harness.model.target.location?.state === "resolved", "snapshot pair");

  harness.model.options.filters.push("remove-while-preparing/**");
  await callbacks.onAddPair();
  harness.model.options.filters[0] = "reject/**";
  await callbacks.onAddPair();
  harness.model.options.filters[0] = "first/**";
  await callbacks.onAddPair();
  harness.model.options.filters[0] = "second/**";
  harness.model.options.deletion_policy = "additive";
  harness.model.options.verify_after_execute = true;
  await callbacks.onAddPair();
  harness.model.options.filters[0] = "draft-after-add/**";

  assert.deepEqual(harness.setup.batch.map((row) => [
    row.options.filters[0], row.options.deletion_policy, row.options.verify_after_execute,
  ]), [
    ["remove-while-preparing/**", "trash", false],
    ["reject/**", "trash", false],
    ["first/**", "trash", false],
    ["second/**", "additive", true],
  ], "each Add pair clones the then-current filters and switches");

  const firstPrepare = deferred();
  harness.prepareSetup = (options) => {
    harness.calls.push(["prepare", structuredClone(options)]);
    if (options.filters[0] === "remove-while-preparing/**") return firstPrepare.promise;
    if (options.filters[0] === "reject/**") return Promise.reject(new harness.BridgeTransportError());
    return Promise.resolve({ ...structuredClone(options), filters: [...options.filters, "canonical/**"] });
  };
  let createIndex = 0;
  harness.createTask = (onDelayed) => {
    harness.calls.push(["create"]);
    createIndex += 1;
    return Promise.resolve({ task_id: createIndex === 1 ? TASK_B : TASK_C });
  };
  let exactRetries = 0;
  harness.startPlan = (...values) => {
    harness.calls.push(["start-plan", ...structuredClone(values.slice(0, 4))]);
    if (values[0] !== TASK_C) return Promise.resolve({ task_id: values[0], request_id: "4".repeat(32), session_id: "5".repeat(32) });
    return delayedOriginal(values.at(-1), () => {
      exactRetries += 1;
      return Promise.resolve({ task_id: TASK_C, request_id: "6".repeat(32), session_id: "7".repeat(32) });
    });
  };

  callbacks.onStartBatch();
  await until(() => harness.calls.some((call) => call[0] === "prepare"), "first row preparation");
  callbacks.onRemoveBatchRow(harness.setup.batch[0]);
  assert.equal(harness.setup.batch.length, 3, "the queued row being prepared remains removable");
  harness.model.options.filters[0] = "draft-while-preparing/**";
  firstPrepare.resolve({ ...structuredClone(harness.calls.find((call) => call[0] === "prepare")[1]), filters: ["remove-while-preparing/**", "canonical/**"] });
  await until(() => harness.setup.batch.at(-1).recovery?.canCheck === true, "pair-owned batch waits for original outcome");

  assert.deepEqual(harness.calls.filter((call) => call[0] === "prepare").map((call) => call[1].filters),
    [["remove-while-preparing/**"], ["reject/**"], ["first/**"], ["second/**"]],
    "each retained queued row is prepared from its own Add-pair snapshot");
  const submitted = harness.calls.filter((call) => call[0] === "start-plan");
  assert.deepEqual(submitted.map((call) => [call[4].filters, call[4].deletion_policy, call[4].verify_after_execute]), [
    [["first/**", "canonical/**"], "trash", false],
    [["second/**", "canonical/**"], "additive", true],
  ], "submission uses each row's canonical prepared options");
  assert.equal(harness.setup.batch.find((row) => row.options.filters[0] === "reject/**").state, "refused",
    "one preparation refusal does not stop later serial settlement");
  const preparesBeforeRetry = harness.calls.filter((call) => call[0] === "prepare").length;
  callbacks.onStartBatch();
  await until(() => exactRetries === 1, "uncertain row exact retry");
  assert.equal(harness.calls.filter((call) => call[0] === "prepare").length, preparesBeforeRetry,
    "an uncertain request retries without canonicalizing its options again");
});

for (const action of ["remove", "close"]) {
  cases.set(`abandoned-batch-admission-${action}`, async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\pending-batch-source");
  callbacks.onEdit("target", "D:\\pending-batch-target");
  await callbacks.onAddPair();
  const row = harness.setup.batch[0];
  const preparation = deferred();
  harness.prepareSetup = () => preparation.promise;
  callbacks.onStartBatch();
  await until(() => typeof row.abandonAdmission === "function", "batch settings pending");
  assert.equal(row.stage, "preparing");
  assert.equal(harness.calls.some((call) => call[0] === "create"), false);
  if (action === "remove") {
    callbacks.onRemoveBatchRow(row);
    await until(() => !harness.setup.batchRunning && harness.setup.batch.length === 0, "explicit row removal releases coordinator");
  } else {
    harness.closeTask = (...values) => {
      harness.calls.push(["close", ...values.slice(0, 2)]);
      harness.listTasks = () => Promise.resolve({ tasks: [] });
      return Promise.resolve({ task_id: TASK_A, session_id: null, disposition: "closed" });
    };
    harness.railCallbacks.onClose(TASK_A);
    await until(() => !harness.railTasks.some((task) => task.id === TASK_A), "origin Close during settings preparation");
  }
  preparation.resolve(structuredClone(DEFAULT_OPTIONS));
  await turns();
  assert.equal(harness.calls.some((call) => ["create", "start-plan"].includes(call[0])), false,
    "the late settings reply cannot continue a discarded batch row");
  });
}

cases.set("stale-picker-option-edit", async () => {
  const harness = await loadScenario();
  const picker = deferred();
  harness.pickFolder = () => picker.promise;
  harness.callbacks.onPick("source");
  await until(() => harness.model.source.pending, "picker holds its row");
  harness.callbacks.onOption("deletion_policy", "additive");
  picker.resolve(choice("source", "3"));
  await until(() => !harness.model.source.pending, "picker releases row after unrelated option edit");
  assert.equal(harness.model.source.location, null, "the stale result remains unadopted");
  assert.equal(harness.model.options.deletion_policy, "additive");
});

function submitSetup(harness, kind) {
  const setup = harness.probe.pages.setup;
  if (kind === "plan-again") return setup.onPlanAgain();
  setup.onMode(kind);
  setup.onEdit("source", "C:\\source");
  if (kind === "inventory") return setup.onStartInventory();
  setup.onEdit("target", "D:\\target");
  setup.onStartPlan();
}

const frozenPlan = { ...defaultSnapshot(), setup_state: "frozen", task_kind: "sync-plan",
  plan_again: { source_state: "resolved", target_state: "resolved" } };
const completedPlan = (taskId) => ({ ...summary(taskId), session_id: "1".repeat(32),
  request_id: "2".repeat(32), plan_request_id: "2".repeat(32), session_kind: "sync-plan",
  task_kind: "sync-plan", session_state: "completed", session_released: true });

for (const [kind, code] of [
  ["inventory", "admission_busy"], ["sync-plan", "admission_busy"],
  ["inventory", "database_overlap"], ["sync-plan", "database_overlap"],
  ["inventory", "maintenance_pending"], ["sync-plan", "maintenance_pending"],
  ["plan-again", "maintenance_pending"], ["inventory", "database_maintenance"],
  ["inventory", "ledger_restoring"], ["sync-plan", "ledger_restored"],
  ["plan-again", "task_capacity"], ["plan-again", "task_slot_reserved"],
]) {
  cases.set(`maintenance-refusal-${kind}-${code}`, async () => {
  const harness = await loadScenario(kind === "plan-again"
    ? { snapshot: frozenPlan, initialSummary: completedPlan(TASK_A) } : {});
  const task = harness.task;
  const form = task.attempts.start.form;
  let reloads = 0;
  harness.readSetup = () => { reloads += 1; throw new Error("unexpected setup reload"); };
  const refuse = () => Promise.reject(Object.assign(new Error("maintenance-guidance-sentinel"), { code }));
  harness.startPlan = harness.startInventory = harness.planAgain = refuse;
  submitSetup(harness, kind);
  await until(() => form.actionMessage, "admission refusal");
  assert.equal(task.attempts.start.form, form, "maintenance refusal retains the editable/frozen setup");
  assert.equal(form.attempt, null);
  // Plan again adds a task, so a full rail has to lose two.
  assert.equal(wording(form.actionMessage), code === "task_capacity"
    ? ERROR_MESSAGES[code].replace("a finished task,", "two finished tasks,") : ERROR_MESSAGES[code]);
  assert.equal(reloads, 0, "a refused admission cannot erase its feedback through setup reload");
  });
}

// Hold a real post-start list. Returning to the target before admission
// keeps the command in the background and exposes the stale-list race.
const observer = completedPlan("task-" + "d".repeat(32));
async function holdList(harness) {
  const target = harness.task.id;
  const { readSetup, planAgain, listTasks } = harness;
  const pending = deferred();
  let requested = false;
  harness.readSetup = (id) => id === observer.task_id
    ? Promise.resolve({ task_id: id, snapshot: frozenPlan }) : readSetup(id);
  harness.planAgain = async () => ({ task_id: "task-" + "e".repeat(32),
    session_id: "f".repeat(32), request_id: "d".repeat(32) });
  harness.listTasks = () => { requested = true; return pending.promise; };
  harness.probe.select(observer.task_id);
  await until(() => harness.model?.canPlanAgain, "observer ready");
  harness.callbacks.onPlanAgain();
  harness.probe.select(target);
  await until(() => requested, "post-start list");
  Object.assign(harness, { readSetup, planAgain, listTasks });
  return async (tasks) => {
    pending.resolve({ tasks: [observer, ...tasks] });
    await turns();
  };
}

for (const kind of ["inventory", "sync-plan"]) {
  for (const observation of ["failed", "stale"]) {
  cases.set(`admitted-start-${kind}-${observation}`, async () => {
    const harness = await loadScenario({ extra: [observer] });
    const task = harness.task;
    const start = { task_id: TASK_A, request_id: (kind === "inventory" ? "6" : "4").repeat(32),
      session_id: (kind === "inventory" ? "7" : "5").repeat(32) };
    const active = { ...start, task_kind: kind, session_state: "active", session_released: false,
      plan_request_id: kind === "sync-plan" ? start.request_id : null, session_kind: kind };
    const older = observation === "stale" ? await holdList(harness) : null;
    harness.listTasks = async () => {
      if (!older) throw new Error("list transport unavailable");
      return { tasks: [observer, active] };
    };
    submitSetup(harness, kind);
    await until(() => task.snapshot.sessionId === start.session_id, "admission before list observation");
    await turns();
    assert.equal(task.snapshot.sessionId, start.session_id, `${kind}: admitted session survives ${observation} list`);
    assert.equal(task.snapshot.requestId, start.request_id);
    assert.equal(task.snapshot.sessionState, "active");
    assert.equal(task.snapshot.sessionReleased, false);
    assert.equal(harness.drains.at(-1).args[1], start.session_id);
    assert.equal(harness.calls.filter(([name]) => name.startsWith("start-")).length, 1);
    if (older) {
      await older([summary()]);
      assert.equal(task.snapshot.sessionId, start.session_id, "an older task list cannot restore the pre-start shell");
      assert.equal(harness.drains.at(-1).args[1], start.session_id);
    }
  });
  }
}

cases.set("plan-again", async () => {
  const snapshot = {
    setup_state: "frozen", task_kind: "sync-plan", can_edit: false,
    source: { display: "C:\\source" },
    target: { display: "D:\\target" }, root: null,
    options: structuredClone(DEFAULT_OPTIONS),
    plan_again: { source_state: "resolved", source_candidates: [], target_state: "resolved", target_candidates: [] },
  };
  const originalSummary = { ...summary(), session_id: "1".repeat(32), request_id: "2".repeat(32),
    plan_request_id: "2".repeat(32), session_kind: "sync-plan",
    task_kind: "sync-plan", session_state: "completed", session_released: true };
  const harness = await loadScenario({ snapshot, initialSummary: originalSummary, extra: [observer] });
  const original = harness.task;
  original.review.review = { pending: null, action: slot("review-action"),
    windowRequest: slot("window-request"), highlightRun: slot("highlight-run") };
  const originalReview = original.review.review;
  harness.listTasks = () => Promise.reject(new Error("list transport unavailable"));
  harness.callbacks.onPlanAgain();
  await until(() => harness.task.id === TASK_B, "Plan again activates the admitted tab");
  const shell = harness.task;
  assert.equal(harness.calls.filter((call) => call[0] === "plan-again").length, 1);
  assert.equal(original.review.review, originalReview);
  assert.equal(original.snapshot.sessionId, originalSummary.session_id);
  assert.equal(shell.snapshot.sessionId, "9".repeat(32));
  assert.equal(shell.snapshot.requestId, "8".repeat(32));
  assert.equal(executionExists(shell), false, "fresh Plan-again admission cannot imply execution");
  assert.equal(shell.review.executionWindowDirty, false);
  const previousDrain = harness.drains.at(-1);
  assert.equal(previousDrain.args[1], shell.snapshot.sessionId);
  assert.equal(shell.snapshot.sessionState, "active");
  const publish = await holdList(harness);
  harness.railCallbacks.onSettings();
  shell.review.review = { pending: null, summary: { highlight_focus_node_id: null }, action: slot("review-action"),
    windowRequest: slot("window-request"), highlightRun: slot("highlight-run") };
  await publish([originalSummary, { ...summary(TASK_B), session_id: "a".repeat(32),
    execution_session_id: "a".repeat(32), request_id: "b".repeat(32), plan_request_id: shell.snapshot.planRequestId,
    session_kind: "sync-execution", task_kind: "sync-plan", session_state: "active", session_released: false }]);
  assert.equal(executionExists(shell), true, "execution's same-request transition remains intact");
  assert.equal(shell.review.executionWindowDirty, true);
  assert.equal(previousDrain.stopped, true, "session replacement stops its old drain");
  previousDrain.args[5](TASK_B, "9".repeat(32));
  assert.equal(shell.snapshot.sessionReleased, false, "the superseded drain cannot release the new session");
});

for (const state of ["mismatch", "advanced"]) {
  cases.set("plan-again-" + state, async () => {
    const origin = completedPlan(TASK_A);
    const harness = await loadScenario({ snapshot: frozenPlan, initialSummary: origin, extra: [observer] });
    const admission = deferred();
    harness.planAgain = () => admission.promise;
    harness.callbacks.onPlanAgain();
    const child = { ...completedPlan(TASK_B), session_id: "6".repeat(32),
      request_id: "7".repeat(32), plan_request_id: "7".repeat(32), session_released: false };
    if (state === "advanced") Object.assign(child, {
      plan_request_id: "8".repeat(32), execution_session_id: "a".repeat(32),
      session_kind: "verify", session_state: "active",
    });
    const publish = await holdList(harness);
    await publish([origin, child]);
    const listed = harness.probe.task(TASK_B);
    const drain = harness.drains.find(({ args }) => args[0] === TASK_B);
    let reads = 0;
    harness.listTasks = async () => { reads++; throw new Error("list transport unavailable"); };
    admission.resolve({ task_id: TASK_B, request_id: "8".repeat(32), session_id: "9".repeat(32) });
    await until(() => reads, "Plan again list");
    assert.equal(reads, 1);
    assert.equal(harness.probe.task(TASK_B), listed);
    assert.equal(listed.snapshot.sessionId, child.session_id);
    assert.equal(listed.snapshot.planRequestId, child.plan_request_id);
    assert.equal(drain.stopped, false);
    assert.equal(harness.task.id, TASK_A);
  });
}

for (const state of ["closed", "active", "batch-draft"]) {
  cases.set("late-create-" + state, async () => {
    const harness = await loadScenario({ extra: [observer] });
    const publish = await holdList(harness);
    const batch = state === "batch-draft";
    const { callbacks, railCallbacks, probe } = harness;
    let checks = 0;
    harness.createTask = delayed => delayedOriginal(delayed, () => {
      checks += 1;
      return { task_id: TASK_B };
    });
    if (batch) {
      callbacks.onEdit("source", "C:\\batch");
      callbacks.onEdit("target", "D:\\target");
      await callbacks.onAddPair();
      callbacks.onStartBatch();
      await until(() => harness.setup.canCheckBatch, "pending batch child");
    } else railCallbacks.onCreate();
    const child = state === "active" ? {
      ...summary(TASK_B), task_kind: "inventory", session_kind: "inventory", session_state: "active",
      session_id: "7".repeat(32), request_id: "8".repeat(32),
    } : summary(TASK_B);
    await publish([summary(), child]);
    const listed = probe.task(TASK_B);
    assert.ok(listed);
    const drain = harness.drains.find(({ args }) => args[0] === TASK_B);
    if (state === "closed") {
      railCallbacks.onClose(TASK_B);
      await until(() => !probe.task(TASK_B), "closed before Check");
    }
    if (batch) {
      probe.select(TASK_B);
      await until(() => harness.model !== null, "listed child form");
      callbacks.onEdit("source", "E:\\my-draft");
      probe.select(TASK_A);
      harness.listTasks = async () => ({ tasks: [observer, summary(), child] });
      callbacks.onStartBatch();
      await until(() => !harness.setup.batchRunning, "batch settled");
      assert.equal(harness.setup.batch[0].message.code, "batch_child_changed");
      assert.equal(listed.attempts.start.form.source.text, "E:\\my-draft");
      assert.equal(harness.calls.some(call => call[0] === "start-plan"), false);
    } else {
      railCallbacks.onCreate();
      await until(() => harness.createStates.at(-1) === null, "Check settled");
      if (state === "closed") assert.ok(!probe.task(TASK_B), "Check cannot reopen a closed tab");
      else {
        assert.equal(listed.snapshot.sessionId, child.session_id);
        assert.equal(drain.stopped, false);
      }
    }
    assert.equal(checks, 1);
  });
}

cases.set("delayed-plan-again-closed", async () => {
  const origin = completedPlan(TASK_A);
  const harness = await loadScenario({ snapshot: frozenPlan, initialSummary: origin, extra: [observer] });
  const admission = deferred();
  let submissions = 0;
  harness.planAgain = () => { submissions++; return admission.promise; };
  harness.callbacks.onPlanAgain();
  const child = { ...completedPlan(TASK_B), session_id: "9".repeat(32),
    request_id: "8".repeat(32), plan_request_id: "8".repeat(32) };
  const publish = await holdList(harness);
  await publish([origin, child]);
  assert.ok(harness.probe.task(TASK_B));
  harness.railCallbacks.onClose(TASK_B);
  await until(() => !harness.probe.task(TASK_B), "listed child closed");
  harness.listTasks = () => Promise.reject(new Error("list transport unavailable"));
  admission.resolve({ task_id: TASK_B, request_id: child.request_id, session_id: child.session_id });
  await until(() => harness.membership?.retry, "confirmed Plan again needs a list");
  assert.ok(!harness.probe.task(TASK_B), "late admission cannot reopen a closed child");
  let reads = 0;
  harness.listTasks = async () => { reads++; return { tasks: [observer, origin] }; };
  harness.membership.retry();
  await until(() => harness.membership === null, "membership retry settled");
  assert.equal(reads, 1);
  assert.equal(submissions, 1);
  assert.ok(!harness.probe.task(TASK_B));
});

for (const destination of ["settings", "task"]) {
  cases.set(`delayed-plan-again-${destination}`, async () => {
  const snapshot = {
    setup_state: "frozen", task_kind: "sync-plan", can_edit: false,
    source: { display: "C:\\source" },
    target: { display: "D:\\target" }, root: null,
    options: structuredClone(DEFAULT_OPTIONS),
    plan_again: { source_state: "resolved", source_candidates: [], target_state: "resolved", target_candidates: [] },
  };
  const harness = await loadScenario({ snapshot, initialSummary: {
    ...summary(), session_id: "1".repeat(32), request_id: "2".repeat(32),
    plan_request_id: "2".repeat(32), session_kind: "sync-plan",
    task_kind: "sync-plan", session_state: "completed", session_released: true,
  } });
  const admission = deferred();
  harness.planAgain = () => admission.promise;
  harness.listTasks = () => Promise.reject(new Error("list transport unavailable"));
  const retained = harness.model;
  harness.callbacks.onPlanAgain();
  harness.railCallbacks.onSettings();
  if (destination === "task") harness.railCallbacks.onSelect(TASK_A);
  await turns();
  assert.equal(harness.probe.task(TASK_A).attempts.start.form, retained,
    "returning to Setup cannot detach the original attempt");
  admission.resolve({ task_id: TASK_B, request_id: "8".repeat(32), session_id: "9".repeat(32) });
  await until(() => harness.probe.task(TASK_B), "admitted background task");
  assert.equal(harness.settingsVisible, destination === "settings");
  if (destination === "task") assert.equal(harness.task.id, TASK_A);
  });
}

for (const state of ["edited", "closed", "failed"]) {
  cases.set("batch-reconcile-" + state, async () => {
    const harness = await loadScenario({ extra: [observer] });
    const { callbacks, railCallbacks, probe } = harness;
    const publish = await holdList(harness);
    const batch = deferred();
    const manual = deferred();
    let creates = 0;
    harness.createTask = () => ++creates === 1 ? batch.promise : manual.promise;
    callbacks.onEdit("source", "C:\\batch");
    callbacks.onEdit("target", "D:\\target");
    await callbacks.onAddPair();
    callbacks.onStartBatch();
    await until(() => creates === 1, "batch child requested");
    if (state !== "failed") railCallbacks.onCreate();
    // This authoritative list omits the observer's child while Create is outstanding.
    await publish([summary()]);
    const pending = deferred();
    let reads = 0;
    harness.listTasks = () => { reads++; return pending.promise; };
    batch.resolve({ task_id: TASK_B });
    await until(() => reads, "fresh list after omission");
    assert.ok(!probe.task(TASK_B));
    const retained = [observer, summary(), summary(TASK_B)];
    if (state === "failed") {
      harness.listTasks = async () => { throw new Error("list transport unavailable"); };
      pending.reject(new Error("list transport unavailable"));
      await until(() => !harness.setup.batchRunning && harness.membership, "failed membership read");
      harness.listTasks = async () => ({ tasks: retained });
      harness.membership.retry();
      await until(() => probe.task(TASK_B) && !harness.membership, "retry reveals blank child");
    } else {
      // A concurrent Create reveals the child before the batch's own list lands.
      retained.push(summary(TASK_C));
      harness.listTasks = async () => ({ tasks: retained });
      manual.resolve({ task_id: TASK_C });
      await until(() => probe.task(TASK_B), "concurrent list reveals batch child");
      if (state === "closed") {
        probe.close(TASK_B);
        await until(() => !probe.task(TASK_B), "batch child closed");
        harness.listTasks = async () => ({ tasks: retained.filter(task => task.task_id !== TASK_B) });
      } else {
        probe.select(TASK_B);
        await until(() => harness.model !== null, "editable child");
        callbacks.onEdit("source", "E:\\my-draft");
      }
      probe.select(TASK_A);
      const restart = deferred();
      const current = harness.listTasks;
      harness.listTasks = () => { reads++; return restart.promise; };
      pending.resolve({ tasks: retained });
      await until(() => reads === 2, "superseded list restarts");
      assert.equal(harness.setup.batchRunning, true);
      if (state === "closed") assert.ok(!probe.task(TASK_B), "stale list cannot reopen the child");
      harness.listTasks = current;
      restart.resolve(await current());
      await until(() => !harness.setup.batchRunning, "batch stopped after list restart");
      if (state === "closed") assert.ok(!probe.task(TASK_B));
      else assert.equal(probe.task(TASK_B).attempts.start.form.source.text, "E:\\my-draft");
    }
    assert.equal(harness.setup.batch[0].state, "stopped");
    assert.equal(creates, state === "failed" ? 1 : 2);
    assert.equal(harness.calls.some(call => call[0] === "start-plan"), false);
  });
}

for (const observation of ["failed", "stale"]) {
  cases.set(`batch-start-${observation}`, async () => {
  const harness = await loadScenario({ extra: [observer] });
  const older = observation === "stale" ? await holdList(harness) : null;
  harness.pickFolder = (purpose) => Promise.resolve(choice(purpose, purpose === "source" ? "6" : "7"));
  harness.callbacks.onPick("source");
  await until(() => harness.model.source.location?.state === "resolved", "batch resolved source");
  harness.callbacks.onPick("target");
  await until(() => harness.model.target.location?.state === "resolved", "batch resolved target");
  await harness.callbacks.onAddPair();
  const start = { task_id: TASK_B, request_id: "4".repeat(32), session_id: "5".repeat(32) };
  const active = { ...start, task_kind: "sync-plan", session_state: "active", session_released: false,
    plan_request_id: start.request_id, session_kind: "sync-plan" };
  const startReply = deferred();
  harness.startPlan = (...values) => {
    harness.calls.push(["start-plan", ...values]);
    return startReply.promise;
  };
  harness.callbacks.onStartBatch();
  await until(() => harness.calls.some((call) => call[0] === "start-plan"), "batch dispatched original start");
  harness.listTasks = async () => {
    if (!older) throw new Error("list transport unavailable");
    return { tasks: [observer, summary(), active] };
  };
  startReply.resolve(start);
  await until(() => harness.setup.batch[0].state === "created", "batch admission");
  if (older) await older([summary()]);
  const child = harness.probe.task(TASK_B);
  assert.equal(child?.snapshot.sessionId, start.session_id, `batch: admitted session survives ${observation} list`);
  assert.equal(child?.snapshot.requestId, start.request_id);
  assert.equal(child?.snapshot.sessionState, "active");
  assert.equal(child?.snapshot.sessionReleased, false);
  assert.equal(harness.drains.at(-1).args[1], start.session_id);
  assert.equal(harness.setup.batch[0].state, "created");
  assert.equal(harness.calls.filter((call) => call[0] === "start-plan").length, 1);
  });
}

cases.set("batch-maintenance-refusal", async () => {
  const harness = await loadScenario();
  harness.callbacks.onEdit("source", "C:\\batch-source");
  harness.callbacks.onEdit("target", "D:\\batch-target");
  await harness.callbacks.onAddPair();
  harness.startPlan = () => Promise.reject(Object.assign(new Error("maintenance-guidance-sentinel"),
    { code: "maintenance_pending" }));
  harness.callbacks.onStartBatch();
  await until(() => harness.setup.batch[0].state === "refused", "batch refusal");
  assert.equal(wording(harness.setup.batch[0].message), ERROR_MESSAGES.maintenance_pending);
});

cases.set("batch-capacity-refusal", async () => {
  const harness = await loadScenario();
  harness.callbacks.onEdit("source", "C:\\batch-source");
  harness.callbacks.onEdit("target", "D:\\batch-target");
  await harness.callbacks.onAddPair();
  harness.createTask = () => Promise.reject(capacity());
  harness.callbacks.onStartBatch();
  await until(() => harness.setup.batch[0].state === "refused", "batch refusal");
  assert.equal(wording(harness.setup.batch[0].message), ERROR_MESSAGES.task_slot_reserved);
});

// One state owns the full-rail fact. Each place that reported a full-rail
// refusal shows it while it holds and stops claiming it once a close or a
// refresh drop frees a slot; a refusal that lands after a slot freed since its
// request went out shows the lasting text.
const RAIL_FULL = "The last of 128 task slots is kept for replacing a task. Close a finished task, then try again.";
const capacity = () => Object.assign(new Error("capacity-guidance-sentinel"), { code: "task_slot_reserved" });
const fullRailSurfaces = {
  create: {
    cleared: "Ready",
    late: "A task could not be created. Close an unused task or wait, then try again.",
    refuse(harness, reply) {
      harness.createTask = reply;
      harness.railCallbacks.onCreate();
    },
    shown: () => globalThis.document.querySelector("#host-status").textContent,
  },
  "plan-again": {
    cleared: "That task could not be started. Review the setup and try again.",
    late: "That task could not be started. Review the setup and try again.",
    refuse(harness, reply) {
      harness.planAgain = reply;
      harness.callbacks.onPlanAgain();
    },
    shown: (harness) => wording(harness.task.attempts.start.form.actionMessage),
  },
  batch: {
    cleared: "That pair could not be created. Review its folders and settings, then try again.",
    late: "That pair could not be created. Review its folders and settings, then try again.",
    async refuse(harness, reply, pair) {
      harness.callbacks.onEdit("source", `C:\\batch-source-${pair}`);
      harness.callbacks.onEdit("target", `D:\\batch-target-${pair}`);
      await harness.callbacks.onAddPair();
      harness.createTask = reply;
      harness.callbacks.onStartBatch();
    },
    shown: (harness) => wording(harness.setup.batch.at(-1)?.message),
  },
};
// Once the host marks the line as closing, no page write replaces its text: not
// a refusal, a late answer to a command sent before, nor a lapsed notice.
cases.set("host-closing-line", async () => {
  const { harness, listed } = await fullRailScenario(TASK_B);
  const line = globalThis.document.querySelector("#host-status");
  const hostWrites = (state, text) => {
    if (state === null) delete line.dataset.state;
    else line.dataset.state = state;
    line.textContent = text;
    line.hidden = false;
  };
  const { late, refuse } = fullRailSurfaces.create;
  const settled = () => until(() => harness.createStates.at(-1) === null, "the create attempt ends");
  refuse(harness, () => Promise.reject(capacity()));
  await until(() => line.textContent === RAIL_FULL, "a notice shows before the close");
  let delayed;
  const reply = deferred();
  refuse(harness, (onDelayed) => { delayed = onDelayed; return reply.promise; });
  await until(() => delayed !== undefined, "a command goes out before the close");
  const closes = "NamiSync closes when the restore finishes.";
  hostWrites("closing", closes);
  const kept = (what) => {
    assert.deepEqual([line.textContent, line.hidden, line.dataset.state], [closes, false, "closing"], what);
  };
  delayed(fakeRecoveryHandle({ state: "unavailable", canCheck: true, message: SETUP_CHECK_SENTINEL }));
  await turns();
  kept("a delay notice");
  reply.reject(new Error("refusal-sentinel"));
  await settled();
  kept("a late refusal");
  refuse(harness, () => Promise.reject(new Error("refusal-sentinel")));
  await settled();
  kept("a new refusal");
  listed.splice(listed.indexOf(TASK_B), 1);
  harness.railCallbacks.onClose(TASK_B);
  await until(() => !harness.probe.task(TASK_B), "a close frees a slot");
  await turns();
  kept("a lapsed full-rail notice");
  // The user kept the window after an incomplete close.
  hostWrites(null, "Close did not finish.");
  refuse(harness, () => Promise.reject(new Error("refusal-sentinel")));
  await until(() => line.textContent === late, "the page has its line again");
});

for (const [surface, { cleared, late, refuse, shown }] of Object.entries(fullRailSurfaces)) {
  for (const free of ["close", "refresh"]) {
    cases.set(`rail-full-${surface}-${free}`, async () => {
      const { harness, listed } = await fullRailScenario(TASK_B, TASK_C);
      let publish;
      const freeSlot = async (taskId) => {
        assert.ok(Boolean(harness.probe.task(taskId)));
        listed.splice(listed.indexOf(taskId), 1);
        if (free === "close") harness.railCallbacks.onClose(taskId);
        else await publish(listed.map(summary));
        await until(() => !Boolean(harness.probe.task(taskId)), `${free} frees a slot`);
        await turns();
      };
      if (free === "refresh" && surface === "batch") {
        // The batch requests a list itself when it finishes.
        const reply = deferred();
        const list = harness.listTasks;
        harness.listTasks = () => reply.promise;
        publish = (tasks) => {
          harness.listTasks = list;
          reply.resolve({ tasks: [observer, ...tasks] });
        };
      } else if (free === "refresh") publish = await holdList(harness);
      refuse(harness, () => Promise.reject(capacity()), 1);
      await until(() => shown(harness) === RAIL_FULL, "the refusal shows the full-rail text");
      await freeSlot(TASK_B);
      assert.equal(shown(harness), cleared, `${surface} stops claiming the rail is full after a ${free}`);
      if (surface === "create") assert.equal(globalThis.document.querySelector("#host-status").hidden, true);
      if (free === "refresh") publish = await holdList(harness);
      const reply = deferred();
      let requested = false;
      refuse(harness, () => { requested = true; return reply.promise; }, 2);
      await until(() => requested, `the ${surface} request goes out`);
      await freeSlot(TASK_C);
      reply.reject(capacity());
      await until(() => shown(harness) === late, `a ${surface} refusal after a ${free} shows the lasting text`);
      assert.notEqual(globalThis.document.querySelector("#host-status").textContent, RAIL_FULL);
    });
  }
}

// The task list as the host reports it; tests add or drop tasks explicitly.
async function fullRailScenario(...extra) {
  const harness = await loadScenario({ snapshot: { ...defaultSnapshot(), plan_again: frozenPlan.plan_again },
    extra: [observer, ...extra.map(summary)] });
  const listed = [TASK_A, ...extra];
  harness.listTasks = () => Promise.resolve({ tasks: [observer, ...listed.map(summary)] });
  return { harness, listed };
}

// A slot-taking start that another refusal saw as holding a slot, then fails
// definitively for another reason, released that slot; an uncertain outcome
// did not.
for (const [failing, refused, outcome] of [
  ["plan-again", "create", "refused"], ["create", "plan-again", "refused"],
  // A running batch fences Plan again. A manual Create can still see the full rail.
  ["batch", "create", "refused"], ["plan-again", "create", "uncertain"],
]) {
  cases.set(`rail-full-start-${outcome}-${failing}`, async () => {
    const { harness } = await fullRailScenario();
    const pending = deferred();
    let requested = false;
    fullRailSurfaces[failing].refuse(harness, () => { requested = true; return pending.promise; }, 1);
    await until(() => requested, `the ${failing} start goes out`);
    const shown = () => fullRailSurfaces[refused].shown(harness);
    fullRailSurfaces[refused].refuse(harness, () => Promise.reject(capacity()), 2);
    await until(() => shown() === RAIL_FULL, `the ${refused} refusal shows the full-rail text`);
    if (outcome === "uncertain") {
      pending.reject(new harness.StartPlanUncertainError());
      await turns();
      assert.equal(shown(), RAIL_FULL, "an uncertain start may still hold its slot");
    } else {
      pending.reject(Object.assign(new Error("maintenance-guidance-sentinel"), { code: "maintenance_pending" }));
      await until(() => shown() === fullRailSurfaces[refused].cleared,
        `a failed ${failing} start clears the full-rail text`);
      assert.notEqual(globalThis.document.querySelector("#host-status").textContent, RAIL_FULL);
    }
  });
}

// Clearing restores only a place that still shows the full-rail text.
cases.set("rail-full-guarded-restore", async () => {
  const { harness, listed } = await fullRailScenario(TASK_B);
  const publish = await holdList(harness);
  const { refuse, shown } = fullRailSurfaces["plan-again"];
  refuse(harness, () => Promise.reject(capacity()));
  await until(() => shown(harness) === RAIL_FULL, "the refusal shows the full-rail text");
  harness.task.attempts.start.form.actionMessage = NEWER_MESSAGE_SENTINEL;
  listed.splice(listed.indexOf(TASK_B), 1);
  await publish(listed.map(summary));
  await turns();
  assert.equal(Boolean(harness.probe.task(TASK_B)), false);
  assert.equal(harness.task.attempts.start.form.actionMessage, NEWER_MESSAGE_SENTINEL, "a newer message survives the clear");
});

// A place holding an earlier fact does not revive when a later fact sets.
cases.set("rail-full-two-facts", async () => {
  const { harness, listed } = await fullRailScenario(TASK_B, TASK_C);
  let publish = await holdList(harness);
  const form = fullRailSurfaces["plan-again"];
  const host = () => globalThis.document.querySelector("#host-status");
  form.refuse(harness, () => Promise.reject(capacity()));
  await until(() => form.shown(harness) === RAIL_FULL, "fact 1 shows on the Plan again form");
  listed.splice(listed.indexOf(TASK_B), 1);
  await publish(listed.map(summary));
  await turns();
  assert.equal(form.shown(harness), form.cleared, "fact 1 lapses on the form");
  publish = await holdList(harness);
  fullRailSurfaces.create.refuse(harness, () => Promise.reject(capacity()));
  await until(() => host().textContent === RAIL_FULL, "fact 2 shows on the host");
  await turns();
  assert.equal(form.shown(harness), form.cleared, "fact 1's place stays lapsed under fact 2");
  listed.splice(listed.indexOf(TASK_C), 1);
  await publish(listed.map(summary));
  await turns();
  assert.equal(host().textContent, fullRailSurfaces.create.cleared, "the host returns to Ready when fact 2 clears");
  assert.equal(host().hidden, true);
  assert.equal(form.shown(harness), form.cleared);
});

// A successful Plan again or batch create proves a slot was free.
for (const starter of ["plan-again", "batch"]) {
  cases.set(`rail-full-success-${starter}`, async () => {
    const { harness, listed } = await fullRailScenario();
    listed.push(TASK_B);
    // A batch edit clears the form message, so both observe the host notice.
    const refused = "create";
    const shown = () => fullRailSurfaces[refused].shown(harness);
    fullRailSurfaces[refused].refuse(harness, () => Promise.reject(capacity()), 1);
    await until(() => shown() === RAIL_FULL, `the ${refused} refusal shows the full-rail text`);
    fullRailSurfaces[starter].refuse(harness, () => Promise.resolve(starter === "plan-again"
      ? { task_id: TASK_B, request_id: "8".repeat(32), session_id: "9".repeat(32) }
      : { task_id: TASK_B }), 2);
    await until(() => Boolean(harness.probe.task(TASK_B)), `the ${starter} start succeeds`);
    await turns();
    assert.equal(shown(), fullRailSurfaces[refused].cleared, `a successful ${starter} start clears the text`);
  });
}

// Edit setup (M2-B9a): a draft of the host's record, its folders found afresh.
const DRAFT_OPTIONS = Object.freeze({
  filters: ["cache\\*", "*.tmp"],
  deletion_policy: "additive",
  trash_on_update: true,
  preservation: { preserve_ads: false, preserve_created: false, preserve_acl: true },
  propagate_source_casing: true,
  verify_after_execute: true,
});
const editablePlan = { ...defaultSnapshot(), setup_state: "frozen", task_kind: "sync-plan", can_edit: true,
  source: { display: "S:\\started" }, target: { display: "T:\\started" } };
const editableInventory = { ...editablePlan, task_kind: "inventory", source: null, target: null, options: null,
  root: { display: "R:\\started" } };
const completedInventory = (taskId, state = "completed") => ({ ...completedPlan(taskId), plan_request_id: null,
  session_kind: "inventory", task_kind: "inventory", session_state: state });
const unresolved = (purpose, state, display, detail) => ({ ...choice(purpose, "1", display), state, choice_id: null,
  location_id: null, detail });
const syncDraft = (task_id = TASK_A) => ({ task_id, task_kind: "sync-plan",
  source: choice("source", "5", "X:\\started"), target: choice("target", "6", "Y:\\started"),
  root: null, options: structuredClone(DRAFT_OPTIONS) });
const button = () => ({ focused: 0, focus() { this.focused += 1; } });
const editable = (harness) => harness.railViews.get(harness.task.id).canEditSetup;
async function draftScenario({ inventory = false, snapshot = inventory ? editableInventory : editablePlan,
  initialSummary = inventory ? completedInventory(TASK_A) : completedPlan(TASK_A) } = {}) {
  const harness = await loadScenario({ snapshot, initialSummary, extra: [observer] });
  const kind = inventory ? "inventory" : "sync-plan";
  const opened = [];
  harness.editSetup = (taskId, onDelayed) => {
    const reply = { taskId, onDelayed, ...deferred() };
    opened.push(reply);
    return reply.promise;
  };
  const open = (returnFocus) => harness.pages[kind].onEditSetup(harness.task, returnFocus);
  await until(() => harness.model?.setup.setup_state === "frozen", "the started task's Setup is read");
  return { harness, opened, open };
}
// Everything the draft must leave alone, by identity and by value.
function taskFacts(task) {
  const { form } = task.attempts.start;
  return { form, formValue: structuredClone({ options: form.options, source: form.source.text, target: form.target.text,
    editable: form.editable, revision: form.revision, message: form.actionMessage }),
    snapshot: { ...task.snapshot }, review: { ...task.review }, commands: { ...task.commands } };
}

cases.set("edit-setup-sync", async () => {
  const { harness, opened, open } = await draftScenario();
  const { task, callbacks } = harness;
  assert.equal(editable(harness), true);
  const before = taskFacts(task);
  const invoker = button();
  open(invoker);
  assert.deepEqual(opened.map(({ taskId }) => taskId), [TASK_A]);
  // Shown at once as the task has it, and locked until its folders are found.
  let { form, view } = harness.draft;
  assert.deepEqual([form.draft, form.editable, form.mode, form.source.text, form.target.text],
    [true, false, "sync-plan", "S:\\started", "T:\\started"]);
  assert.equal(form.actionMessage.code, "setup_draft_opening");
  assert.equal(view.closePending, false);
  callbacks.onEdit("source", "C:\\early");
  assert.equal(harness.draft.form.source.text, "S:\\started", "a locked draft takes no edit");
  open();
  assert.equal(opened.length, 1, "an open draft is not opened again");
  opened[0].onDelayed({});
  assert.equal(harness.draft.form.actionMessage.code, "setup_draft_pending");
  opened[0].resolve(syncDraft());
  await until(() => harness.draft.form.editable, "the draft's folders are found");
  ({ form } = harness.draft);
  // Every value is the host's answer, not the page's copy of the started Setup.
  assert.deepEqual(form.options, DRAFT_OPTIONS);
  assert.deepEqual([form.source.text, form.target.text], ["X:\\started", "Y:\\started"]);
  assert.deepEqual([form.source.location, form.target.location], [syncDraft().source, syncDraft().target]);
  assert.deepEqual([form.actionMessage, form.canPlanAgain, form.draft], [null, false, true]);
  // Its edits stay in the draft, with the Setup form's own folder checks.
  callbacks.onOption("verify_after_execute", false);
  callbacks.onAddFilter("*.bak");
  callbacks.onEdit("target", "D:\\typed");
  callbacks.onValidate("target");
  await until(() => form.target.location?.choice_id === CHOICE("2"), "a typed draft folder is checked");
  callbacks.onPick("source");
  await until(() => form.source.location?.choice_id === CHOICE("3"), "a picked draft folder is installed");
  assert.equal(callbacks.onApplyPreset(syncApplication(), task.attempts.start.form), false, "not into the task's own form");
  assert.equal(callbacks.onApplyPreset(syncApplication(), form), true);
  callbacks.onMode("inventory");
  assert.equal(form.mode, "sync-plan", "a draft keeps its task type");
  // Nothing of another type starts from it, queues or repeats.
  callbacks.onStartInventory();
  await callbacks.onAddPair();
  callbacks.onStartBatch();
  callbacks.onPlanAgain();
  await turns();
  assert.deepEqual(harness.calls.filter(([name]) => !["admit", "pick"].includes(name)), []);
  assert.deepEqual(taskFacts(task), before, "the task, its form, session and review are untouched");
  callbacks.onCloseDraft();
  assert.equal(harness.draft, null);
  assert.equal(harness.task, task);
  assert.equal(invoker.focused, 1, "Back returns focus to Edit setup");
  callbacks.onCloseDraft();
  callbacks.onOption("verify_after_execute", false);
  await until(() => harness.model !== before.form, "the task's Setup is read again, as on any return");
  const after = taskFacts(task);
  assert.deepEqual(after.formValue, before.formValue);
  assert.deepEqual([after.snapshot, after.commands], [before.snapshot, before.commands]);
  // Reopened, it is the host's record again; no edit was kept.
  open();
  opened[1].resolve(syncDraft());
  await until(() => harness.draft.form.editable, "the second draft");
  assert.deepEqual(harness.draft.form.options, DRAFT_OPTIONS);
  assert.equal(harness.draft.form.target.text, "Y:\\started");
  // Nor did any Add pair reach the page's one batch: a new Setup's is not full.
  for (let index = 0; index < 48; index += 1) await callbacks.onAddPair();
  harness.railCallbacks.onCreate();
  harness.snapshot = defaultSnapshot();
  await until(() => harness.task.id === TASK_B && harness.model !== null, "a new Setup");
  assert.equal(harness.setup.batchFull, false);
});

cases.set("edit-setup-inventory", async () => {
  // A canceled scan with no recorded result keeps its folder.
  const { harness, opened, open } = await draftScenario({ inventory: true,
    initialSummary: completedInventory(TASK_A, "canceled") });
  open();
  assert.deepEqual([harness.draft.form.mode, harness.draft.form.source.text], ["inventory", "R:\\started"]);
  const root = unresolved("inventory", "offline", "R:\\started", "volume offline");
  opened[0].resolve({ task_id: TASK_A, task_kind: "inventory", source: null, target: null, root, options: null });
  await until(() => harness.draft.form.editable, "the draft");
  const { form } = harness.draft;
  assert.deepEqual([form.mode, form.options, form.source.text, form.source.location], ["inventory", null, "R:\\started", root]);
  // An unfound folder is not looked up by its old path, which may now be another volume's.
  harness.callbacks.onValidate("source");
  await turns();
  assert.equal(harness.calls.some(([name]) => name === "admit"), false);
  assert.equal(form.source.location, root);
  harness.callbacks.onEdit("source", "R:\\typed");
  harness.callbacks.onValidate("source");
  await until(() => form.source.location?.state === "resolved", "a typed root is checked");
  assert.deepEqual(harness.calls.at(-1).slice(0, 2), ["admit", "inventory"]);
});

cases.set("edit-setup-no-ledger-id", async () => {
  // An answer that names one, as any folder choice may: the draft neither reads nor sends it.
  const { harness, opened, open } = await draftScenario();
  let reads = 0;
  const reply = syncDraft();
  for (const folder of [reply.source, reply.target]) {
    Object.defineProperty(folder, "location_id", { enumerable: true, get() { reads += 1; return "7"; } });
  }
  open();
  opened[0].resolve(reply);
  await until(() => harness.draft.form.editable, "the draft");
  const { form } = harness.draft;
  for (const side of ["source", "target"]) {
    assert.equal(form[side].candidate, null, "nothing to look the folder up by");
    harness.callbacks.onValidate(side);
  }
  await turns();
  harness.callbacks.onEdit("source", "S:\\typed");
  harness.callbacks.onValidate("source");
  await until(() => form.source.location?.display !== undefined && form.source.location !== reply.source, "a typed folder is checked");
  assert.equal(reads, 0);
  const admits = harness.calls.filter(([name]) => name === "admit");
  assert.deepEqual(admits.map((call) => call.slice(1, 3)),
    [["source", { kind: "literal_path", path: "S:\\typed", selected_mount: null }]]);
});

for (const away of ["back", "settings", "task", "reopened", "close"]) {
  cases.set(`edit-setup-late-${away}`, async () => {
    const { harness, opened, open } = await draftScenario();
    const { task } = harness;
    open();
    const left = harness.draft.form;
    const locked = structuredClone(left.actionMessage);
    if (away === "settings") harness.railCallbacks.onSettings();
    else if (away === "task") harness.railCallbacks.onSelect(observer.task_id);
    else if (away === "close") {
      harness.closeTask = async () => {
        harness.listTasks = async () => ({ tasks: [observer] });
        return { task_id: TASK_A, session_id: null, disposition: "closed" };
      };
      harness.railCallbacks.onClose(TASK_A);
      await until(() => harness.task?.id === observer.task_id, "closing the task leaves its draft");
    } else harness.callbacks.onCloseDraft();
    await turns();
    if (away === "reopened") {
      open();
      assert.equal(opened.length, 2);
      await turns();
    }
    const shown = harness.draft?.form ?? null;
    const form = task.attempts.start.form;
    const value = taskFacts(task).formValue;
    const renders = harness.createStates.length;
    opened[0].onDelayed({});
    opened[0].resolve(syncDraft());
    await turns();
    assert.equal(harness.createStates.length, renders, "a late draft reply renders nothing");
    assert.equal(harness.draft?.form ?? null, shown);
    assert.deepEqual([left.editable, left.actionMessage], [false, locked]);
    assert.equal(task.attempts.start.form, form);
    assert.deepEqual(taskFacts(task).formValue, value);
    if (away === "settings") {
      harness.railCallbacks.onSelect(TASK_A);
      assert.equal(harness.draft, null, "leaving the draft discarded it: the card shows the task");
      assert.equal(harness.task, task);
    }
    if (away === "reopened") {
      assert.equal(shown.actionMessage.code, "setup_draft_opening");
      opened[1].resolve({ ...syncDraft(), source: choice("source", "7", "Z:\\started") });
      await until(() => harness.draft.form.editable, "the second draft takes its own reply");
      assert.equal(harness.draft.form.source.text, "Z:\\started");
    }
  });
}

// A folder check still running when the draft goes belongs to nobody.
cases.set("edit-setup-late-check", async () => {
  const { harness, opened, open } = await draftScenario();
  open();
  opened[0].resolve(syncDraft());
  await until(() => harness.draft.form.editable, "the draft");
  const { form } = harness.draft;
  const check = deferred();
  harness.admitLocation = () => check.promise;
  harness.callbacks.onEdit("source", "C:\\typed");
  harness.callbacks.onValidate("source");
  harness.callbacks.onCloseDraft();
  await turns();
  const kept = harness.task.attempts.start.form;
  check.resolve(choice("source", "9", "C:\\typed"));
  await turns();
  assert.equal(form.source.location, null);
  assert.equal(harness.task.attempts.start.form, kept);
  assert.equal(kept.source.text, "S:\\started");
});

cases.set("edit-setup-unavailable", async () => {
  const { harness, opened, open } = await draftScenario();
  open();
  opened[0].reject(new Error("the task is gone"));
  await until(() => harness.draft.form.actionMessage.code === "setup_draft_unavailable", "the failure is said");
  assert.equal(harness.draft.form.editable, false);
  harness.callbacks.onCloseDraft();
  assert.equal(harness.task.id, TASK_A);
  assert.equal(harness.task.causes.error, null, "a failed draft marks nothing on the task");
  open();
  assert.equal(opened.length, 2, "and can be opened again");
});

// The host offers it; the page only withholds.
cases.set("edit-setup-offered", async () => {
  for (const [label, scenario] of Object.entries({
    "the host does not offer it": { snapshot: { ...editablePlan, can_edit: false } },
    "a session is active": { initialSummary: { ...completedPlan(TASK_A), session_state: "active", session_released: false } },
  })) {
    const { harness, opened, open } = await draftScenario(scenario);
    assert.equal(editable(harness), false, label);
    open();
    assert.deepEqual([opened.length, harness.draft], [0, null], label);
  }
  const { harness, opened, open } = await draftScenario({ snapshot: { ...editablePlan, plan_again: frozenPlan.plan_again } });
  const { task } = harness;
  const pending = deferred();
  harness.planAgain = () => pending.promise;
  harness.callbacks.onPlanAgain();
  assert.equal(editable(harness), false, "the task's own start is unsettled");
  open();
  assert.deepEqual([opened.length, harness.draft], [0, null]);
  pending.reject(capacity());
  await until(() => editable(harness), "a settled start offers it again");
  // A start whose outcome can never be read is not settled either.
  const { planAgain } = harness;
  harness.planAgain = (...values) => {
    values.at(-1)(fakeRecoveryHandle({ state: "fixed-unknown", message: PLAN_FIXED_SENTINEL }));
    return Promise.reject(new harness.StartPlanUncertainError());
  };
  harness.callbacks.onPlanAgain();
  await until(() => task.attempts.start.form.attempt?.running === false, "the start's outcome is unknown");
  assert.equal(editable(harness), false);
  task.attempts.start.form.attempt = null;
  harness.planAgain = planAgain;
  const closing = deferred();
  harness.closeTask = () => closing.promise;
  harness.railCallbacks.onClose(TASK_A);
  assert.equal(editable(harness), false, "the task is closing");
  open();
  assert.deepEqual([opened.length, harness.draft, harness.task], [0, null, task]);
});

// Presets (M2-B13b): setup_commands.js installs a validated application's server-minted
// choices as admitted ones, replacing a Sync preset's options too, or refuses
// it (false) and changes nothing.
const APPLIED_OPTIONS = Object.freeze({
  filters: ["*.tmp", "raw\\pattern"],
  deletion_policy: "additive",
  trash_on_update: true,
  preservation: { preserve_ads: false, preserve_created: false, preserve_acl: true },
  propagate_source_casing: true,
  verify_after_execute: true,
});
const syncApplication = (digit = "5") => ({
  disposition: "applied", reason: null,
  preset: { name: "Home", kind: "sync", source: "src", target: "dst", root: null },
  source: choice("source", digit, `S:\\preset-${digit}`), target: choice("target", "6", "T:\\preset-target"),
  root: null, options: structuredClone(APPLIED_OPTIONS),
});
const inventoryApplication = () => ({
  disposition: "applied", reason: null,
  preset: { name: "Archive", kind: "inventory", source: null, target: null, root: "archive" },
  source: null, target: null, root: choice("inventory", "7", "R:\\preset-root"), options: null,
});
// Every field an application may replace; a refusal must leave each as it was.
function formFields(form) {
  const row = ({ admissionPromise: _promise, ...fields }) => fields;
  return structuredClone({ mode: form.mode, revision: form.revision, actionMessage: form.actionMessage,
    options: form.options, source: row(form.source), target: row(form.target) });
}
function assertRefused(harness, application, label) {
  const form = harness.model;
  const before = formFields(form);
  const promises = [form.source.admissionPromise, form.target.admissionPromise];
  const calls = harness.calls.length;
  assert.equal(harness.callbacks.onApplyPreset(application, harness.model), false, `${label}: refused`);
  assert.deepEqual(formFields(form), before, `${label}: no field changed`);
  assert.deepEqual([form.source.admissionPromise, form.target.admissionPromise], promises, label);
  assert.equal(harness.calls.length, calls, `${label}: nothing sent`);
}

cases.set("apply-preset-sync-start", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\typed-before");
  callbacks.onOption("verify_after_execute", false);
  // A check of the typed path still running is dropped, not awaited by the start.
  const stale = deferred();
  harness.admitLocation = (...values) => {
    harness.calls.push(["admit", ...values]);
    return stale.promise;
  };
  callbacks.onValidate("source");
  await turns();
  const admissions = () => harness.calls.filter((call) => call[0] === "admit").length;
  assert.equal(admissions(), 1);
  const form = harness.model;
  const revision = form.revision;
  form.actionMessage = cause("folder_unconfirmed");
  const renders = harness.createStates.length;
  const application = syncApplication();
  assert.equal(callbacks.onApplyPreset(application, {...form}), false, "a different draft cannot install choices");
  assert.equal(callbacks.onApplyPreset(application, harness.model), true);
  assert.equal(harness.createStates.length, renders + 1, "exactly one render shows it");
  assert.equal(form.actionMessage, null, "an earlier folder message is cleared");
  application.options.filters.push("late");
  stale.resolve(choice("source", "9", "C:\\typed-before"));
  assert.equal(form.revision, revision + 1, "one edit");
  assert.equal(form.source.text, "S:\\preset-5");
  assert.equal(form.target.text, "T:\\preset-target");
  assert.equal(form.source.candidate, null, "nothing left to admit by path text");
  assert.deepEqual(form.options, APPLIED_OPTIONS, "every option is the preset's");
  callbacks.onStartPlan();
  assertRefused(harness, syncApplication("8"), "a starting form");
  await until(() => harness.calls.some((call) => call[0] === "start-plan"), "start with the applied choices");
  const start = harness.calls.find((call) => call[0] === "start-plan");
  assert.deepEqual(start.slice(1, 5), [TASK_A, CHOICE("5"), CHOICE("6"), APPLIED_OPTIONS]);
  assert.equal(admissions(), 1, "no folder is admitted again");
  assert.equal(form.source.text, "S:\\preset-5", "the dropped check changes nothing");
});

cases.set("apply-preset-inventory-start", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  harness.railCallbacks.onSettings();
  assertRefused(harness, syncApplication(), "Setup is hidden");
  harness.railCallbacks.onSelect(TASK_A);
  await until(() => !harness.settingsVisible, "return to Setup");
  callbacks.onMode("inventory");
  callbacks.onEdit("source", "I:\\typed-before");
  const options = structuredClone(harness.model.options);
  assert.equal(callbacks.onApplyPreset(inventoryApplication(), harness.model), true);
  assert.equal(harness.model.source.text, "R:\\preset-root");
  assert.deepEqual(harness.model.options, options, "an Integrity preset keeps the options");
  callbacks.onStartInventory();
  await until(() => harness.calls.some((call) => call[0] === "start-inventory"), "start with the applied root");
  const start = harness.calls.find((call) => call[0] === "start-inventory");
  assert.deepEqual(start.slice(1, 3), [TASK_A, CHOICE("7")]);
  assert.equal(harness.calls.some((call) => call[0] === "admit"), false, "the root is not admitted again");
});

cases.set("apply-preset-frozen", async () => {
  const harness = await loadScenario({ snapshot: {
    setup_state: "frozen", task_kind: "sync-plan", can_edit: false,
    source: { display: "C:\\source" },
    target: { display: "D:\\target" }, root: null,
    options: structuredClone(DEFAULT_OPTIONS), plan_again: null,
  } });
  assertRefused(harness, syncApplication(), "a frozen Setup");
});

cases.set("apply-preset-batch-running", async () => {
  const harness = await loadScenario();
  const callbacks = harness.callbacks;
  callbacks.onEdit("source", "C:\\queued-source");
  callbacks.onEdit("target", "D:\\queued-target");
  await callbacks.onAddPair();
  const preparation = deferred();
  harness.prepareSetup = () => preparation.promise;
  callbacks.onStartBatch();
  assert.equal(harness.setup.batchRunning, true);
  assert.equal(harness.model.attempt, null, "the batch holds no form attempt");
  assertRefused(harness, syncApplication(), "a running batch");
});

cases.set("apply-preset-close-pending", async () => {
  const harness = await loadScenario();
  const closing = deferred();
  harness.closeTask = (...values) => {
    harness.calls.push(["close", ...values]);
    return closing.promise;
  };
  harness.railCallbacks.onClose(TASK_A);
  await until(() => harness.setup.closePending, "close pending");
  assertRefused(harness, syncApplication(), "a pending close");
});

cases.set("apply-preset-kind-mismatch", async () => {
  const harness = await loadScenario();
  harness.callbacks.onEdit("source", "C:\\typed");
  assertRefused(harness, inventoryApplication(), "an Integrity preset on Sync");
  harness.callbacks.onMode("inventory");
  assertRefused(harness, syncApplication(), "a Sync preset on Integrity");
});

// Setup refuses while a start or close outcome is unresolved, as its other
// edits are fenced; each fence is set alone here.
cases.set("apply-preset-recovery-fences", async () => {
  const starting = await loadScenario();
  starting.startPlan = (...args) => {
    args.at(-1)(fakeRecoveryHandle({ state: "fixed-unknown", message: PLAN_FIXED_SENTINEL }));
    return Promise.reject(new starting.StartPlanUncertainError());
  };
  submitSetup(starting, "sync-plan");
  await until(() => starting.model.attempt?.running === false, "unconfirmed start");
  assertRefused(starting, syncApplication(), "a fixed start outcome");
  for (const state of ["fixed-unknown", "unavailable", "pending"]) {
    const harness = await loadScenario();
    const receipt = deferred();
    harness.closeTask = (...args) => {
      args.at(-1)(fakeRecoveryHandle({ state, canCheck: state !== "fixed-unknown", message: CLOSE_FIXED_SENTINEL }));
      return receipt.promise;
    };
    harness.probe.close(TASK_A);
    if (state !== "pending") receipt.reject(new harness.TaskCloseUncertainError());
    await turns();
    assertRefused(harness, syncApplication(), `${state} close outcome`);
    if (state === "pending") {
      receipt.reject(new Error("Close refused"));
      await turns();
      assert.equal(harness.callbacks.onApplyPreset(syncApplication(), harness.model), true, "it applies once Close clears");
    }
  }
});

// A folder picker still open when a preset applies answers into nothing: the
// applied row is a new edit, so neither its result nor its failure lands.
cases.set("apply-preset-during-picker", async () => {
  const harness = await loadScenario();
  const picking = deferred();
  harness.pickFolder = (purpose) => {
    harness.calls.push(["pick", purpose]);
    return picking.promise;
  };
  harness.callbacks.onPick("source");
  assert.equal(harness.callbacks.onApplyPreset(syncApplication(), harness.model), true);
  picking.reject(new Error("picker failed"));
  await turns();
  assert.equal(harness.model.source.location.choice_id, CHOICE("5"), "the applied folder stays");
  assert.equal(harness.model.actionMessage, null, "and no failure is reported for it");
});

// A Sync form without options (defaults unread) cannot take a Sync preset.
cases.set("apply-preset-no-options", async () => {
  const harness = await loadScenario({ snapshot: { ...defaultSnapshot(), options: null } });
  assertRefused(harness, syncApplication(), "a form without options");
});

// A failure part-way (here an application without options) leaves every
// field as it was: nothing is half applied.
cases.set("apply-preset-no-half-apply", async () => {
  const harness = await loadScenario();
  harness.callbacks.onEdit("source", "C:\\typed");
  const form = harness.model;
  const before = formFields(form);
  assert.throws(() => harness.callbacks.onApplyPreset({ ...syncApplication(), options: null }, harness.model), TypeError);
  assert.deepEqual(formFields(form), before);

  // A choice without a display leaves no typed text beside another folder's choice.
  const unnamed = syncApplication();
  unnamed.source.display = null;
  assert.equal(harness.callbacks.onApplyPreset(unnamed, harness.model), true);
  assert.equal(form.source.text, "");
});

// M2-B19: a Create refused because a folder choice expired or was evicted
// unchecks exactly that folder and says to choose it again; the other folder
// stays checked and nothing else is started.
const lapsed = (code) => Object.assign(new Error("lapsed-choice-sentinel"), { code });
for (const [code, unchecked] of [
  ["source_choice_unavailable", ["source"]],
  ["target_choice_unavailable", ["target"]],
  ["slot_unavailable", ["source", "target"]],
]) {
  cases.set(`lapsed-choice-${code}`, async () => {
    const harness = await loadScenario();
    assert.equal(harness.callbacks.onApplyPreset(syncApplication(), harness.model), true);
    harness.startPlan = (...values) => {
      harness.calls.push(["start-plan", ...values]);
      return Promise.reject(lapsed(code));
    };
    const revision = harness.model.revision;
    harness.callbacks.onStartPlan();
    await until(() => harness.model.attempt === null && harness.model.actionMessage !== null, "the refusal lands");
    const form = harness.model;
    assert.equal(form.revision, revision + 1, "unchecking is one edit of the form");
    for (const rowName of ["source", "target"]) {
      assert.equal(form[rowName].location === null, unchecked.includes(rowName),
        `${code}: ${rowName} is ${unchecked.includes(rowName) ? "unchecked" : "still checked"}`);
    }
    assert.equal(wording(form.actionMessage), ERROR_MESSAGES[code]);
    assert.equal(form.source.text, "S:\\preset-5", "the folder text stays to choose again");
    assert.equal(harness.calls.filter((call) => call[0] === "start-plan").length, 1);
  });
}

for (const purpose of ["target", "inventory"]) {
  cases.set(`changed-choice-${purpose}`, async () => {
    const harness = await loadScenario();
    const { callbacks } = harness;
    const inventory = purpose === "inventory";
    const side = inventory ? "source" : "target";
    const send = inventory ? "startInventory" : "startPlan";
    const create = inventory ? callbacks.onStartInventory : callbacks.onStartPlan;
    const code = `${purpose}_choice_changed`;
    const start = harness[send];
    const attempts = [];
    harness[send] = (...values) => {
      attempts.push(values[inventory ? 1 : 2]);
      return attempts.length === 1 ? Promise.reject(refusal(code)) : start(...values);
    };
    submitSetup(harness, inventory ? "inventory" : "sync-plan");
    await until(() => harness.model.attempt === null && harness.model.actionMessage !== null, "changed volume refused");
    assert.equal(wording(harness.model.actionMessage), ERROR_MESSAGES[code]);
    assert.equal(harness.model[side].location, null);
    const checks = called(harness, "admit").length;
    if (inventory) {
      callbacks.onMode("sync-plan");
      callbacks.onMode("inventory");
    }
    await callbacks.onValidate(side);
    await create();
    await turns();
    assert.equal(called(harness, "admit").length, checks, "blur and Create do not replace a changed choice");
    assert.equal(attempts.length, 1);
    assert.equal(wording(harness.model.actionMessage), ERROR_MESSAGES[code]);
    harness.admitLocation = async (role, candidate) => {
      assert.equal(role, purpose);
      return choice(role, "8", candidate.path);
    };
    await callbacks.onValidate(side, true);
    assert.equal(harness.model[side].location.choice_id, CHOICE("8"), "Enter checks the changed folder");
    assert.equal(attempts.length, 1, "checking the folder does not submit it");
    await create();
    await until(() => attempts.length === 2, "Create starts with the new choice");
    assert.equal(attempts[1], CHOICE("8"));
  });
}

cases.set("lapsed-choice-typed-rechecks", async () => {
  // A typed folder keeps its text, so Create checks only that folder again.
  const harness = await loadScenario();
  harness.callbacks.onEdit("source", "C:\\typed-source");
  harness.callbacks.onEdit("target", "D:\\typed-target");
  await harness.callbacks.onValidate("source");
  const checks = harness.calls.filter((call) => call[0] === "admit").length;
  await harness.callbacks.onValidate("source");
  assert.equal(harness.calls.filter((call) => call[0] === "admit").length, checks,
    "blur without editing cannot substitute another drive at the same path");
  let refusals = 1;
  harness.startPlan = (...values) => {
    harness.calls.push(["start-plan", ...values]);
    return refusals-- > 0 ? Promise.reject(lapsed("target_choice_unavailable"))
      : Promise.resolve({ task_id: values[0], request_id: "4".repeat(32), session_id: "5".repeat(32) });
  };
  harness.callbacks.onStartPlan();
  await until(() => harness.model.attempt === null && harness.model.actionMessage !== null, "the refusal lands");
  assert.equal(harness.model.target.location, null);
  assert.equal(harness.model.source.location.choice_id, CHOICE("1"));
  const admitted = harness.calls.filter((call) => call[0] === "admit").length;
  harness.callbacks.onStartPlan();
  await until(() => harness.calls.filter((call) => call[0] === "start-plan").length === 2, "the second Create");
  const again = harness.calls.filter((call) => call[0] === "admit").slice(admitted);
  assert.deepEqual(again.map((call) => call[1]), ["target"], "only the lapsed folder is checked again");
});

cases.set("lapsed-choice-inventory", async () => {
  const harness = await loadScenario();
  harness.callbacks.onMode("inventory");
  assert.equal(harness.callbacks.onApplyPreset(inventoryApplication(), harness.model), true);
  harness.startInventory = (...values) => {
    harness.calls.push(["start-inventory", ...values]);
    return Promise.reject(lapsed("slot_unavailable"));
  };
  harness.callbacks.onStartInventory();
  await until(() => harness.model.attempt === null && harness.model.actionMessage !== null, "the refusal lands");
  assert.equal(harness.model.source.location, null, "the root is unchecked");
  assert.equal(harness.model.source.text, "R:\\preset-root");
  assert.equal(wording(harness.model.actionMessage),
    "That folder selection is no longer available. Choose it again.");
});

// A lapsed picked or applied folder has no path to check again: a second
// Create keeps saying to choose it again, sends and admits nothing, until the
// folder is chosen again by Browse or a preset, after which Create starts.
for (const [origin, kind, code] of [
  ["preset", "sync-plan", "source_choice_unavailable"],
  ["picker", "sync-plan", "target_choice_unavailable"],
  ["preset-both", "sync-plan", "slot_unavailable"],
  ["inventory", "inventory", "slot_unavailable"],
]) {
  cases.set(`lapsed-second-create-${origin}`, async () => {
    const harness = await loadScenario();
    const callbacks = harness.callbacks;
    const inventory = kind === "inventory";
    if (inventory) {
      callbacks.onMode("inventory");
      assert.equal(callbacks.onApplyPreset(inventoryApplication(), harness.model), true);
    } else if (origin === "picker") {
      callbacks.onEdit("source", "C:\\typed-source");
      await callbacks.onPick("target");
    } else {
      assert.equal(callbacks.onApplyPreset(syncApplication(), harness.model), true);
    }
    const startName = inventory ? "start-inventory" : "start-plan";
    const starts = () => harness.calls.filter((call) => call[0] === startName).length;
    let refusals = 1;
    harness[inventory ? "startInventory" : "startPlan"] = (...values) => {
      harness.calls.push([startName, ...values]);
      return refusals-- > 0 ? Promise.reject(lapsed(code))
        : Promise.resolve({ task_id: values[0], request_id: "4".repeat(32), session_id: "5".repeat(32) });
    };
    const create = inventory ? callbacks.onStartInventory : callbacks.onStartPlan;
    create();
    await until(() => harness.model.attempt === null && harness.model.actionMessage !== null, "the refusal lands");
    const said = wording(harness.model.actionMessage);
    assert.equal(said, inventory ? "That folder selection is no longer available. Choose it again." : ERROR_MESSAGES[code]);
    const admitted = harness.calls.filter((call) => call[0] === "admit").length;
    for (const attempt of [1, 2]) {
      const renders = harness.createStates.length;
      create();
      await turns(20);
      assert.ok(harness.createStates.length > renders, `Create ${attempt} shows its guidance`);
      assert.equal(harness.model.attempt, null, `Create ${attempt} starts no attempt`);
      assert.equal(wording(harness.model.actionMessage), said, `Create ${attempt} keeps saying to choose it again`);
    }
    assert.equal(starts(), 1, "nothing is sent");
    assert.equal(harness.calls.filter((call) => call[0] === "admit").length, admitted, "nothing is admitted");

    // Choosing the folder again clears the guidance; Create then starts.
    if (origin === "picker") await callbacks.onPick("target");
    else if (inventory) await callbacks.onPick("source");
    else assert.equal(callbacks.onApplyPreset(syncApplication(), harness.model), true);
    assert.equal(harness.model.actionMessage, null, "choosing again clears the guidance");
    create();
    await until(() => starts() === 2, "Create starts after the folder is chosen again");
  });
}

// Any other start refusal keeps the folders checked and its own guidance.
cases.set("lapsed-choice-other-refusal", async () => {
  const harness = await loadScenario();
  assert.equal(harness.callbacks.onApplyPreset(syncApplication(), harness.model), true);
  harness.startPlan = () => Promise.reject(lapsed("planning_refused"));
  const revision = harness.model.revision;
  harness.callbacks.onStartPlan();
  await until(() => harness.model.attempt === null && harness.model.actionMessage !== null, "the refusal lands");
  assert.equal(harness.model.revision, revision, "the form is not edited");
  assert.equal(harness.model.source.location.choice_id, CHOICE("5"));
  assert.equal(harness.model.target.location.choice_id, CHOICE("6"));
  assert.equal(wording(harness.model.actionMessage), "That task could not be started. Review the setup and try again.");
});

// History's Open in Setup (M2-B6 O3) through New task's own attempt: one new
// task, its Setup the run's folders as typed text checked by ordinary
// admission, the current default options, and a note that says so.
const HISTORY_ENTRY = Object.freeze({
  source: "C:\\recorded\u202Esource", target: "D:\\recorded target", when: "started 2026-12-01 10:00",
});

cases.set("history-open-in-setup", async () => {
  const harness = await loadScenario();
  harness.railCallbacks.onHistory();
  assert.equal(harness.historyVisible, true);
  const creation = deferred();
  harness.createTask = () => { harness.calls.push(["create"]); return creation.promise; };
  const reports = [];
  const open = () => harness.history.openInSetup(HISTORY_ENTRY, (value) => reports.push(value));
  const first = open();
  // A second request while the first runs creates nothing and says why.
  assert.equal(await open(), false);
  assert.deepEqual(reports.map((value) => wording(value)),
    ["Another task is being created. Wait for it, then select Open in Setup again."]);
  creation.resolve({ task_id: TASK_B });
  assert.equal(await first, true);
  await until(() => harness.task?.id === TASK_B && harness.model?.origin != null, "the new task's Setup");
  assert.equal(harness.calls.filter((call) => call[0] === "create").length, 1, "one task is created");
  assert.equal(harness.historyVisible, false, "the new task's Setup replaces History");
  assert.equal(harness.railTasks.length, 2, "a new task; the existing one is untouched");
  const form = harness.model;
  assert.equal(form.mode, "sync-plan");
  assert.deepEqual(form.options, DEFAULT_OPTIONS, "the options are the current defaults");
  for (const purpose of ["source", "target"]) {
    const typed = { kind: "literal_path", path: HISTORY_ENTRY[purpose], selected_mount: null };
    assert.deepEqual(form[purpose].candidate, typed, `${purpose} is typed text`);
    assert.deepEqual(harness.calls.filter((call) => call[0] === "admit" && call[1] === purpose),
      [["admit", purpose, typed]], `${purpose} is checked once by ordinary admission`);
  }
  assert.equal(wording(form.origin.message),
    "Folders from the Sync run started 2026-12-01 10:00. Settings are the current defaults, not that run's.");
  assert.equal(form.origin.revision, form.revision, "the note shows");
  assert.equal(reports.length, 1, "a created task reports nothing more");
  harness.callbacks.onOption("verify_after_execute", true);
  assert.notEqual(form.origin.revision, form.revision, "a change ends the note");
  // Create plan sends the admitted choices and the options shown.
  harness.callbacks.onStartPlan();
  await until(() => harness.calls.some((call) => call[0] === "start-plan"), "Create plan");
  const start = harness.calls.find((call) => call[0] === "start-plan");
  assert.deepEqual(start.slice(1, 4), [TASK_B, CHOICE("1"), CHOICE("2")]);
  assert.deepEqual(start[4], { ...DEFAULT_OPTIONS, verify_after_execute: true });
});

// A list read can adopt the new task, and the user change its Setup, before the
// create answers (here the task is listed already). The run's folders then go
// nowhere: the user's change stays, with no note, and nothing is admitted.
for (const [name, change, kept] of [
  ["history-open-in-setup-edited", (callbacks) => callbacks.onEdit("source", "E:\\mine"),
    (form) => assert.equal(form.source.text, "E:\\mine")],
  ["history-open-in-setup-mode-switched", (callbacks) => callbacks.onMode("inventory"),
    (form) => assert.equal(form.mode, "inventory")],
]) {
  cases.set(name, async () => {
    const harness = await loadScenario({ extra: [summary(TASK_B)] });
    harness.railCallbacks.onSelect(TASK_B);
    await until(() => harness.task?.id === TASK_B && harness.model?.editable === true, "the listed task's Setup");
    change(harness.callbacks);
    const form = harness.model;
    const revision = form.revision;
    harness.railCallbacks.onHistory();
    const reports = [];
    assert.equal(await harness.history.openInSetup(HISTORY_ENTRY, (value) => reports.push(value)), true);
    await until(() => harness.task?.id === TASK_B && !harness.historyVisible, "the task's Setup");
    await turns();
    assert.equal(harness.calls.filter((call) => call[0] === "create").length, 1);
    assert.equal(harness.model, form, "the user's form is kept");
    kept(form);
    assert.equal(form.revision, revision, "the run's folders are not entered");
    assert.equal(form.origin, null, "no note");
    assert.equal(form.target.text, "");
    assert.deepEqual(harness.calls.filter((call) => call[0] === "admit"), [], "nothing is admitted");
    assert.deepEqual(reports, []);
  });
}

cases.set("history-open-in-setup-refused", async () => {
  const harness = await loadScenario();
  harness.railCallbacks.onHistory();
  const hostStatus = globalThis.document.querySelector("#host-status").textContent;
  harness.createTask = () => {
    harness.calls.push(["create"]);
    return Promise.reject(Object.assign(new Error("refused"), { code: "internal_error" }));
  };
  const reports = [];
  assert.equal(await harness.history.openInSetup(HISTORY_ENTRY, (value) => reports.push(value)), false);
  await turns();
  assert.deepEqual(reports.map((value) => wording(value)),
    ["A task could not be created. Close an unused task or wait, then try again."], "History says why");
  assert.equal(globalThis.document.querySelector("#host-status").textContent, hostStatus, "the host line is not used");
  assert.deepEqual(harness.railTasks.map((task) => task.id), [TASK_A], "no task is left behind");
  assert.equal(harness.historyVisible, true, "History stays");
  assert.equal(harness.calls.filter((call) => call[0] === "admit").length, 0);
});

// Stop (M2-B10a). While folders are checked no start was sent, so none is. A start
// already sent offers no Cancel until its session is known.
const { liveSnapshot, terminalSnapshot } = await import("./task_fixture.mjs");
const { stopAttempt } = await import(pathToFileURL(join(process.argv[2], "task_record.js")).href);
const { controlNotice } = await import(pathToFileURL(join(process.argv[2], "review_status.js")).href);
const { restartOffers, stopTarget, taskStatusDigest } = await import(pathToFileURL(join(process.argv[2], "task_status.js")).href);
const STARTED = {
  "sync-plan": { command: "startPlan", call: "start-plan", request_id: "4".repeat(32), session_id: "5".repeat(32), subject: "Planning" },
  inventory: { command: "startInventory", call: "start-inventory", request_id: "6".repeat(32), session_id: "7".repeat(32), subject: "Inventory scan" },
};
const called = (harness, name) => harness.calls.filter(([call]) => call === name);
const deliver = (harness, snapshot) => harness.drains.at(-1).args[2](snapshot);

// What the real review page of a kind says about the harness's task, and the Check and
// Cancel it offers. The page keeps its own fake document apart from the app's.
const PAGE_GLOBALS = ["document", "window", "Element", "HTMLElement", "HTMLInputElement", "getComputedStyle",
  "setTimeout", "clearTimeout"];
const PAGES = { "sync-plan": ["plan_review.js", "createPlanReviewPanel"], inventory: ["inventory_review.js", "createInventoryReviewPanel"] };
async function reviewPage(kind) {
  const keep = () => Object.fromEntries(PAGE_GLOBALS.map((name) => [name, globalThis[name]]));
  const own = keep();
  installFakeDom();
  const [asset, factory] = PAGES[kind];
  const panel = (await importAsset(process.argv[2], asset))[factory](new Proxy({}, { get: () => () => {} }), { expanded: false });
  const page = keep();
  Object.assign(globalThis, own);
  const walk = (root) => [root, ...root.children.flatMap(walk)];
  return ({ task, railViews }) => {
    const app = keep();
    Object.assign(globalThis, page);
    try {
      panel.render(task, railViews.get(task.id));
      const text = (part) => walk(panel.element).find((node) => node.classList.contains(`nami-plan-review__${part}`)).textContent;
      const offered = (name) => {
        const node = walk(panel.element).find((value) => value.dataset.control === name);
        return node.hidden || node.parentElement.hidden || node.disabled ? null : node.ariaLabel || node.textContent;
      };
      return { title: text("status-title"), status: text("status"), check: offered("check"), cancel: offered("cancel") };
    } finally { Object.assign(globalThis, app); }
  };
}

// How a sent start can fail to name its session, and what the page then says of the start alone.
const UNCONFIRMED = "Original outcome cannot be confirmed. Close and reopen NamiSync to review current state.";
const START_OUTCOMES = {
  delayed: { state: "pending", canCheck: true, code: "outcome_delayed",
    status: "Response delayed. Waiting for the original outcome; Check outcome is available." },
  lost: { state: "unavailable", canCheck: true, code: "outcome_unavailable",
    status: "Outcome unavailable. Select Check outcome to observe the original request, or close and reopen NamiSync to review current state." },
  unknown: { state: "fixed-unknown", canCheck: false, code: "outcome_unconfirmed", status: UNCONFIRMED },
};
async function sentStart(harness, kind) {
  const { command, call } = STARTED[kind];
  const reply = deferred();
  const recovery = fakeRecoveryHandle({ state: "submitting", canCheck: false, message: null, check: async () => {} });
  let present;
  harness[command] = (...values) => {
    harness.calls.push([call, ...values]);
    present = () => values.at(-1)(recovery);
    present();
    return reply.promise;
  };
  submitSetup(harness, kind);
  await until(() => called(harness, call).length === 1, "the start was sent");
  return {
    reply,
    async settle(outcome) {
      const { state, canCheck, code } = START_OUTCOMES[outcome];
      Object.assign(recovery, { state, canCheck, message: cause(code) });
      present();
      if (outcome === "unknown") reply.reject(new harness.StartPlanUncertainError());
      await turns();
    },
    recovery,
  };
}for (const [kind, started] of Object.entries(STARTED)) {
  const listed = { ...summary(), request_id: started.request_id, session_id: started.session_id, session_state: "active",
    task_kind: kind, session_kind: kind, plan_request_id: kind === "sync-plan" ? started.request_id : null };
  const reply = { task_id: TASK_A, request_id: started.request_id, session_id: started.session_id };

  // Every step the page waits for before it sends the start.
  for (const step of kind === "sync-plan" ? ["source", "target", "options"] : ["inventory"]) {
    cases.set(`stop-checking-${kind}-${step}`, async () => {
      const harness = await loadScenario();
      const check = deferred();
      const { admitLocation, prepareSetup } = harness;
      let held = 0;
      const hold = (value) => { held += 1; return check.promise.then(() => value); };
      harness.admitLocation = async (purpose, candidate) => purpose === step
        ? hold(choice(purpose, "1")) : admitLocation(purpose, candidate);
      harness.prepareSetup = async (options) => step === "options" ? hold(options) : prepareSetup(options);
      submitSetup(harness, kind);
      const { task, model: form } = harness;
      await until(() => held === 1, "the check waits");
      assert.deepEqual(stopTarget(task), { subject: "Folder check", canStop: true });
      harness.pages[kind].onStop(task);
      assert.deepEqual([form.attempt, wording(form.actionMessage)], [null, "Folder check canceled. Nothing was started."]);
      assert.equal(stopTarget(task), null);
      assert.equal(taskStatusDigest(task).title, "New task", "nothing is left running or canceled");
      check.resolve();
      await turns(40);
      assert.deepEqual([called(harness, started.call), called(harness, "stop"), harness.drains], [[], [], []],
        "the abandoned check never starts a session");
      assert.deepEqual([harness.model, form.editable, form.mode], [form, true, kind]);
      assert.ok(form.source.text.length > 0, "the folder stays chosen");
      // The same Setup starts again, and the note ends with the state it named.
      Object.assign(harness, { admitLocation, prepareSetup });
      harness.listTasks = async () => ({ tasks: [listed] });
      harness.callbacks[kind === "inventory" ? "onStartInventory" : "onStartPlan"]();
      assert.equal(form.actionMessage, null);
      await until(() => task.snapshot.sessionId === started.session_id, "the second start");
      assert.equal(called(harness, started.call).length, 1);
      assert.deepEqual(called(harness, "stop"), [], "the abandoned check's stop never reaches a later session");
    });
  }

  // Until a session is known the page says and offers only what concerns the start, however
  // its reply ends, and reads nothing more. A press that comes too late does nothing.
  const working = kind === "sync-plan" ? "Planning" : "Scanning";
  const resting = kind === "sync-plan" ? "Wait for the plan before reviewing changes." : "Review items or select files for integrity checks.";
  for (const [outcome, { canCheck, status }] of Object.entries(START_OUTCOMES)) {
    cases.set(`start-${outcome}-${kind}`, async () => {
      const page = await reviewPage(kind);
      const harness = await loadScenario();
      const { onStop } = harness.pages[kind];
      let lists = 0;
      harness.listTasks = async () => { lists += 1; return { tasks: [listed] }; };
      const start = await sentStart(harness, kind);
      onStop(harness.task);
      await turns();
      assert.deepEqual(page(harness), { title: working, status: resting, check: null, cancel: null });
      await start.settle(outcome);
      onStop(harness.task);
      await turns();
      assert.deepEqual(page(harness), { title: outcome === "unknown" ? "Outcome unknown" : working, status,
        check: canCheck ? "Check outcome" : null, cancel: null });
      assert.deepEqual([called(harness, "stop"), lists, called(harness, started.call).length], [[], 0, 1],
        "nothing is canceled, read or started for it");
    });
  }

  for (const [code, message] of [["admission_busy", "admission_busy"], ["bridge_busy", "task_start_refused"]]) {
    cases.set(`start-refused-${kind}-${code}`, async () => {
      const harness = await loadScenario();
      const original = harness[started.command];
      const { onStop } = harness.pages[kind];
      const start = await sentStart(harness, kind);
      onStop(harness.task);
      start.reply.reject(Object.assign(new Error("refused"), { code }));
      await turns();
      const { task, model: form } = harness;
      assert.deepEqual([form.attempt, form.editable, wording(form.actionMessage)], [null, true, wording(cause(message))]);
      harness[started.command] = original;
      harness.listTasks = async () => ({ tasks: [listed] });
      harness.callbacks[kind === "inventory" ? "onStartInventory" : "onStartPlan"]();
      await until(() => task.snapshot.sessionId === started.session_id, "the next start");
      assert.deepEqual(called(harness, "stop"), [], "the earlier press never reaches it");
    });
  }

  // A start whose reply was lost is recovered by the checked reply, or by a task list.
  for (const [via, outcome] of [["reply", "lost"], ["list", "lost"], ["list", "unknown"]]) {
    const recover = async (harness, row) => {
      const start = await sentStart(harness, kind);
      harness.pages[kind].onStop(harness.task);
      await start.settle(outcome);
      if (via === "list") return (await holdList(harness))([row]);
      harness.listTasks = async () => ({ tasks: [observer, row] });
      start.recovery.check = async () => {
        Object.assign(start.recovery, { state: "settled", canCheck: false, message: null });
        start.reply.resolve(reply);
      };
      harness.callbacks[kind === "inventory" ? "onStartInventory" : "onStartPlan"]();
      await turns(40);
    };

    cases.set(`start-recovered-active-${kind}-${via}-${outcome}`, async () => {
      const page = await reviewPage(kind);
      const harness = await loadScenario({ extra: [observer] });
      const { onStop } = harness.pages[kind];
      await recover(harness, listed);
      const { task } = harness;
      const cancel = `Cancel ${started.subject.toLowerCase()}`;
      assert.equal(task.snapshot.sessionId, started.session_id);
      assert.deepEqual([page(harness).title, page(harness).cancel], [working, cancel], "offered before any live status");
      deliver(harness, liveSnapshot(started.session_id, "running"));
      assert.equal(page(harness).cancel, cancel, "and with it");
      assert.doesNotMatch(page(harness).status, /Cancel/, "nothing was canceled yet");
      assert.deepEqual(called(harness, "stop"), [], "the press before the session was known sent nothing");
      const cancels = [["stop", TASK_A, started.session_id]];
      onStop(task);
      assert.deepEqual(called(harness, "stop"), cancels, "the press reaches the session, not the start still unanswered");
      onStop(task);
      await turns();
      assert.deepEqual(called(harness, "stop"), cancels, "one session, one cancel");
      assert.match(page(harness).status, /Cancel requested…/);
      assert.equal(page(harness).cancel, null);
      // The work finished first: the page says so, and nothing of the cancel stays.
      deliver(harness, terminalSnapshot(TASK_A, started.session_id, 2));
      const finished = page(harness);
      assert.equal(finished.title, kind === "sync-plan" ? "Plan ready" : "Inventory scan completed");
      assert.doesNotMatch(`${finished.title} ${finished.status}`, /cancel/i);
    });

    cases.set(`start-recovered-finished-${kind}-${via}-${outcome}`, async () => {
      const harness = await loadScenario({ extra: [observer] });
      const execution = { session_id: null, execution_revision: 0, result: null };
      const view = { view_revision: 1, highlight_revision: 0 };
      const opened = [];
      harness.openPlanView = harness.openInventoryView = async (id) => {
        if (id === TASK_A) opened.push(id);
        return { ...view, disposition: "opened", request_id: started.request_id, selection_revision: 0,
          selection_state: "reviewing", execution, visible_row_count: 0, filters: [] };
      };
      harness.getPlanWindow = harness.getInventoryWindow = async (_task, view_revision, offset) =>
        ({ ...view, disposition: "current", view_revision, offset, total: 0, rows: [], execution });
      await recover(harness, { ...listed, session_state: "completed", session_released: true });
      const { task } = harness;
      const review = () => kind === "sync-plan" ? task.review.review : task.review.inventoryReview;
      await until(() => review() !== null, "the recorded result opens");
      assert.deepEqual([review().summary.request_id, opened.length > 0], [started.request_id, true]);
      assert.deepEqual([task.causes.error, task.causes.inventoryError], [null, null]);
      const digest = taskStatusDigest(task);
      assert.deepEqual([digest.title, digest.state],
        kind === "sync-plan" ? ["Plan ready", "plan"] : ["Inventory scan completed", "completed"]);
      assert.doesNotMatch(`${digest.title} ${digest.detail}`, /cancel/i);
      assert.deepEqual([stopTarget(task), called(harness, "stop")], [null, []]);
    });
  }
  cases.set(`stop-session-${kind}`, async () => {
    const harness = await loadScenario({ initialSummary: listed });
    const { task } = harness;
    const { onStop } = harness.pages[kind];
    assert.deepEqual(stopTarget(task), { subject: started.subject, canStop: true }, "a named session can stop at once");
    deliver(harness, liveSnapshot(started.session_id, "running"));
    assert.deepEqual(stopTarget(task), { subject: started.subject, canStop: true });

    // A delayed reply offers Check, which settles the original request.
    harness.cancelTaskSession = (_task, session_id, onDelayed) => delayedOriginal(onDelayed, async () => ({
      code: "illegal-state", session_id, before: "completed", after: "completed", detail: "", accepted: false }));
    onStop(task);
    await until(() => task.attempts.stop?.recovery?.canCheck === true, "the stop's outcome can be checked");
    assert.equal(stopTarget(task).canStop, false, "no second request while the first is unresolved");
    harness.pages[kind].onCheckStop(task);
    await until(() => task.attempts.stop === null, "the checked stop came too late");

    // A lost reply is asked again; the message ends with the next request.
    harness.cancelTaskSession = () => Promise.reject(new harness.OutcomeUnavailableError());
    onStop(task);
    await until(() => task.attempts.stop?.pending === false, "the outcome is unknown");
    assert.equal(wording(task.attempts.stop.refusal), "Cancel could not be confirmed. Follow live status, or cancel again.");
    // A full bridge refuses before anything is sent, so no render says Cancel was requested.
    harness.cancelTaskSession = () => { throw Object.assign(new Error("busy"), { code: "bridge_busy" }); };
    const said = [];
    Object.defineProperty(harness, "railTasks", { set() { said.push(controlNotice(stopAttempt(task))); } });
    onStop(task);
    await until(() => task.attempts.stop?.pending === false, "the request was refused");
    assert.deepEqual([...new Set(said)], ["Cancel refused. Follow live status."]);

    // A reply that is not accepted asks nothing of the user.
    harness.cancelTaskSession = async (_task, session_id) => ({ code: "not-found", session_id, before: null, after: null,
      detail: "This task has already finished.", accepted: false });
    onStop(task);
    await turns();
    assert.equal(task.attempts.stop, null);

    // The live lifecycle can say canceling before the reply does: the reply then adds nothing.
    const accepted = { code: "accepted", session_id: started.session_id, before: "running", after: "canceling", detail: "", accepted: true };
    const slow = deferred();
    harness.cancelTaskSession = () => slow.promise;
    onStop(task);
    assert.equal(said.at(-1), "Cancel requested…", "a sent request shows at once");
    deliver(harness, liveSnapshot(started.session_id, "canceling", { revision: 2, lifecycle_changes: 1 }));
    slow.resolve(accepted);
    await turns();
    assert.equal(task.attempts.stop, null);

    // Nor does a reply lost after the lifecycle answered it.
    deliver(harness, liveSnapshot(started.session_id, "running", { revision: 3 }));
    const lost = deferred();
    harness.cancelTaskSession = () => lost.promise;
    onStop(task);
    deliver(harness, liveSnapshot(started.session_id, "canceling", { revision: 4, lifecycle_changes: 1 }));
    lost.reject(new harness.OutcomeUnavailableError());
    await turns();
    assert.equal(task.attempts.stop, null, "the live lifecycle already confirmed the cancel");

    deliver(harness, liveSnapshot(started.session_id, "running", { revision: 5 }));
    harness.cancelTaskSession = async (...values) => { harness.calls.push(["stop", ...values]); return accepted; };
    onStop(task);
    await turns();
    assert.deepEqual([task.attempts.stop.accepted, stopTarget(task).canStop], [true, false]);
    deliver(harness, liveSnapshot(started.session_id, "canceling", { revision: 6, lifecycle_changes: 1 }));
    assert.equal(task.attempts.stop, null, "the live lifecycle replaces the request");
    assert.equal(stopTarget(task).canStop, false);
    const ended = terminalSnapshot(TASK_A, started.session_id, 7);
    deliver(harness, { ...ended, session_state: "canceled", lifecycle_state: "canceled",
      terminal_result: { ...ended.terminal_result, headline: "canceled", canceled: true } });
    assert.equal(stopTarget(task), null);
    const digest = taskStatusDigest(task);
    assert.deepEqual([digest.title, digest.state], [`${started.subject} canceled`, "canceled"]);
    assert.equal(harness.model.source.text !== undefined, true, "the task keeps its Setup form");
    const stops = called(harness, "stop").length;
    onStop(task);
    await turns();
    assert.equal(called(harness, "stop").length, stops, "an ended session has no Stop");
    assert.equal(task.causes.error, null);
  });

  // A stop belongs to the session it was sent to, never to the task's next one.
  // After a start whose outcome is lost for good, a cancel's own missing reply keeps its Check.
  cases.set(`stop-check-${kind}`, async () => {
    const page = await reviewPage(kind);
    const harness = await loadScenario({ extra: [observer] });
    const start = await sentStart(harness, kind);
    await start.settle("unknown");
    await (await holdList(harness))([listed]);
    deliver(harness, liveSnapshot(started.session_id, "running"));
    let checks = 0;
    const recovery = fakeRecoveryHandle({ state: "unavailable", canCheck: true, message: cause("outcome_unavailable"),
      check: async () => { checks += 1; } });
    const answer = deferred();
    harness.cancelTaskSession = (_task, _session, present) => { present(recovery); return answer.promise; };
    harness.pages[kind].onStop(harness.task);
    await turns();
    assert.deepEqual(page(harness), { title: working, status: START_OUTCOMES.lost.status, check: "Check outcome", cancel: null });
    harness.pages[kind].onCheckStop(harness.task);
    await turns();
    assert.equal(checks, 1, "Check asks about the cancel");
    // Its answer returns the page to the start's own notice.
    answer.reject(new harness.OutcomeUnavailableError());
    await turns();
    const { check, cancel, status } = page(harness);
    assert.deepEqual([check, cancel], [null, `Cancel ${started.subject.toLowerCase()}`]);
    assert.ok(status.includes(UNCONFIRMED) && status.includes("Cancel could not be confirmed."), status);
  });

  cases.set(`stop-next-session-${kind}`, async () => {
    const harness = await loadScenario({ initialSummary: listed, extra: [observer] });
    const { task } = harness;
    deliver(harness, liveSnapshot(started.session_id, "running"));
    const replies = [];
    harness.cancelTaskSession = (_task, session_id) => {
      const answer = deferred();
      replies.push([session_id, answer]);
      return answer.promise;
    };
    harness.pages[kind].onStop(task);
    const next = "9".repeat(32);
    await (await holdList(harness))([{ ...listed, session_id: next }]);
    assert.equal(task.snapshot.sessionId, next, "the task moved to its next session");
    assert.deepEqual([replies.length, task.attempts.stop], [1, null], "the next session is not canceled");
    // Nor does the first stop's late reply settle one the next session is asked.
    harness.pages[kind].onStop(task);
    replies[0][1].resolve({ accepted: false });
    await turns();
    assert.deepEqual([replies.map(([id]) => id), task.attempts.stop?.pending], [[started.session_id, next], true]);
  });

  cases.set(`stop-canceled-view-${kind}`, async () => {
    const harness = await loadScenario({ initialSummary: listed });
    const { task } = harness;
    const refused = () => Object.assign(new Error("unavailable"), { code: "task_unavailable" });
    const opened = [], early = deferred();
    harness.openPlanView = harness.openInventoryView = (...values) => { opened.push(values); return early.promise; };
    harness.probe.select(TASK_A);
    await turns();
    assert.equal(opened.length, kind === "sync-plan" ? 1 : 0, "selecting a planning task asks for its plan");
    const ended = terminalSnapshot(TASK_A, started.session_id, 2);
    harness.listTasks = async () => ({ tasks: [{ ...listed, session_state: "canceled", session_released: true }] });
    deliver(harness, { ...ended, session_state: "canceled", lifecycle_state: "canceled",
      terminal_result: { ...ended.terminal_result, headline: "canceled", canceled: true } });
    early.reject(refused());
    await turns();
    harness.drains.at(-1).args[5](TASK_A, started.session_id);
    await turns();
    // A canceled plan is never asked for again. A canceled scan asks, since an earlier scan may be
    // recorded; none is no failure.
    assert.deepEqual([task.snapshot.sessionReleased, opened.length, task.causes.error, task.causes.inventoryError],
      [true, 1, null, null]);
    assert.equal(taskStatusDigest(task).title, `${started.subject} canceled`);
  });

  cases.set(`stop-late-${kind}`, async () => {
    const harness = await loadScenario({ initialSummary: listed });
    const { task } = harness;
    deliver(harness, liveSnapshot(started.session_id, "running"));
    const stop = deferred();
    harness.cancelTaskSession = () => stop.promise;
    harness.pages[kind].onStop(task);
    deliver(harness, terminalSnapshot(TASK_A, started.session_id, 2));
    assert.equal(task.attempts.stop, null, "the finished session ends its stop");
    stop.resolve({ code: "accepted", session_id: started.session_id, before: "running", after: "canceling", detail: "", accepted: true });
    await turns();
    assert.equal(task.attempts.stop, null, "a late reply brings nothing back");
    assert.notEqual(taskStatusDigest(task).state, "canceled");
  });
}

// The note says nothing was started, so it ends as the task's queued pairs start.
cases.set("stop-checking-note-batch", async () => {
  const harness = await loadScenario();
  const setup = harness.probe.pages.setup;
  const check = deferred();
  const { admitLocation } = harness;
  harness.admitLocation = (purpose, candidate) => check.promise.then(() => admitLocation(purpose, candidate));
  submitSetup(harness, "sync-plan");
  const { model: form } = harness;
  harness.pages["sync-plan"].onStop(harness.task);
  check.resolve();
  await setup.onAddPair();
  assert.equal(wording(form.actionMessage), "Folder check canceled. Nothing was started.", "queueing a pair starts nothing");
  harness.listTasks = async () => ({ tasks: [summary(), summary(TASK_B)] });
  setup.onStartBatch();
  assert.equal(form.actionMessage, null);
  await until(() => called(harness, "start-plan").length === 1, "a pair started");
  await turns();
  assert.equal(form.actionMessage, null);
});
// A finished task started again in its place (M2-B9b): Retry, or its Edit setup
// draft sent. The host below lists the older observer, the task, then a newer
// one, and answers each command only as the scenario tells it to.
const REPLACED_BY = TASK_C;
const newer = completedPlan(TASK_B);
cases.set("restored-close-fallback", async () => {
  const saved = { ...completedPlan(TASK_A), session_id: null, session_state: null, session_released: false,
    plan_request_id: null, request_id: null, session_kind: null, restore_state: "ready", prior_session_id: "1".repeat(32) };
  const harness = await loadScenario({ snapshot: editablePlan, initialSummary: saved,
    later: [{ ...saved, task_id: TASK_B, prior_session_id: "2".repeat(32) }] });
  assert.equal(harness.task.id, TASK_B);
  assert.equal(harness.probe.task(TASK_A).attempts.start.form, null);
  harness.railCallbacks.onClose(TASK_B);
  await until(() => harness.task?.id === TASK_A, "the other task is selected");
  await turns();
  assert.equal(harness.model?.setup.setup_state, "frozen");
  assert.equal(harness.setup.restored.canStart, true);
  assert.equal(harness.drains.length, 0);
});

for (const kind of ["execution", "verify", "paused-execution"]) cases.set(`interrupted-open-${kind}`, async () => {
  const execution = kind !== "verify";
  const saved = { ...(execution ? completedPlan(TASK_A) : completedInventory(TASK_A, "active")),
    session_state: "active", session_released: false, restore_state: "opening",
    session_kind: execution ? "sync-execution" : "verify" };
  const harness = await loadScenario({ initialSummary: saved, snapshot: execution ? editablePlan : editableInventory,
    extra: [observer] });
  Object.assign(window, { setTimeout, clearTimeout });
  const { task } = harness;
  const opens = [];
  harness.openSavedTask = async (...args) => opens.push(args);
  const id = saved.session_id;
  const check = async (allowed, title) => {
    await turns();
    const digest = taskStatusDigest(task);
    assert.equal(harness.setup.restored.opening, allowed);
    assert.equal(harness.setup.restored.guidance.includes("Open anyway"), allowed);
    assert.equal(digest.detail.includes("Open anyway"), allowed);
    assert.deepEqual(restartOffers(task), { retry: false, editSetup: false, planAgain: false });
    assert.match(digest.title, title);
    await harness.callbacks.onPlanAgain(button());
    assert.equal(opens.length, Number(allowed));
    opens.length = 0;
  };
  await check(false, /Checking task status/);
  if (kind === "paused-execution") {
    deliver(harness, liveSnapshot(id, "paused"));
    await check(true, /Could not open task/);
    assert.match(taskStatusDigest(task).detail, /Stop all/);
    harness.listTasks = async () => ({ tasks: [{ ...saved, session_id: null, session_kind: null,
      session_state: null, request_id: null, execution_session_id: null, plan_request_id: null,
      prior_session_id: id, restore_state: "interrupted" }] });
    harness.drains.at(-1).args[3]({ code: "task_unavailable" });
    await until(() => harness.setup.restored.interrupted, "invalid saved pause returns to Setup");
    assert.equal(harness.setup.restored.canStart, true);
    return;
  }
  deliver(harness, liveSnapshot(id, "held"));
  await check(true, /Could not open task/);
  deliver(harness, liveSnapshot(id, "canceling", { revision: 2, lifecycle_changes: 1, session_progress: "none" }));
  await check(false, /Canceling/);
  deliver(harness, liveSnapshot(id, "canceled", { revision: 3, lifecycle_changes: 2, session_progress: null, can_stop: false }));
  await check(false, /finishing/);
  const ended = terminalSnapshot(TASK_A, id, 4);
  Object.assign(saved, { session_state: "canceled", session_released: true });
  deliver(harness, { ...ended, session_state: "canceled", lifecycle_state: "canceled", started_at: null,
    terminal_result: { ...ended.terminal_result, disposition: "unrun", headline: "canceled", canceled: true } });
  harness.drains.at(-1).args[5](TASK_A, id);
  await check(false, /canceled/i);
  assert.equal(task.snapshot.sessionReleased, true);
  await (await holdList(harness))([saved]);
  await check(false, /canceled/i);
});

async function replaceScenario({ inventory = false, state = "canceled", released = true, restored = false,
  snapshot = inventory ? editableInventory : editablePlan } = {}) {
  const kind = inventory ? "inventory" : "sync-plan";
  const original = { ...(inventory ? completedInventory(TASK_A, state) : completedPlan(TASK_A)), session_state: state, session_released: released };
  if (restored) Object.assign(original, {
    prior_session_id: original.session_id, restore_state: restored === true ? "ready" : restored, session_id: null, session_state: null,
    session_kind: null, session_released: false, request_id: null, plan_request_id: null,
  });
  const harness = await loadScenario({ snapshot, initialSummary: original, extra: [observer], later: [newer] });
  harness.openInventoryView = () => Promise.reject(Object.assign(new Error("no scan"), { code: "task_unavailable" }));
  harness.editSetup = async (taskId) => inventory
    ? { task_id: taskId, task_kind: "inventory", source: null, target: null, options: null, root: choice("inventory", "8", "R:\\started") }
    : syncDraft(taskId);
  harness.probe.select(TASK_A);
  await until(() => harness.task?.id === TASK_A && harness.model?.setup.setup_state === "frozen", "the finished task is shown");
  await turns();
  const { task } = harness;
  const listed = [observer, original, newer];
  let lists = 0;
  harness.listTasks = () => { lists += 1; return Promise.resolve({ tasks: structuredClone(listed) }); };
  const sent = [];
  harness.replaceTask = (...values) => {
    const reply = { values, onDelayed: values[4], ...deferred() };
    sent.push(reply);
    return reply.promise;
  };
  const child = { ...completedPlan(REPLACED_BY), session_kind: kind, task_kind: kind, plan_request_id: inventory ? null : "c".repeat(32),
    request_id: "c".repeat(32), session_id: "d".repeat(32), session_state: "active", session_released: false };
  return {
    harness, task, sent, listed, child, kind, lists: () => lists, page: harness.pages[kind],
    receipt: { task_id: REPLACED_BY, request_id: child.request_id, session_id: child.session_id },
    // The host's own act: the new task stands after the one it replaces, which closes unless it is kept.
    replaceOnHost(kept = null, run = null) {
      const index = listed.findIndex((value) => value.task_id === TASK_A);
      listed.splice(index, kept === null ? 1 : 0);
      listed.splice(kept === null ? index : index + 1, 0,
        { ...child, predecessor: { task_id: TASK_A, run_token: run, kept } });
    },
    // The rail shows the newest first; the page keeps the host's order.
    rail: () => harness.railTasks.map((value) => value.id).reverse(),
    async retry(returnFocus = button()) {
      harness.pages[kind].onRetry(task, returnFocus);
      await turns();
      return returnFocus;
    },
    async draft() {
      harness.pages[kind].onEditSetup(task, button());
      await until(() => harness.draft?.form.editable, "the draft's folders are found");
      return harness.draft.form;
    },
    async start(returnFocus = button()) {
      harness.callbacks[inventory ? "onStartInventory" : "onStartPlan"](returnFocus);
      await until(() => sent.length > 0 || task.attempts.start.form.attempt === null, "the draft is sent");
      return returnFocus;
    },
    view: () => harness.railViews.get(TASK_A),
  };
}
const uncertainReply = (harness, reply) => {
  reply.onDelayed(fakeRecoveryHandle({ state: "fixed-unknown", message: PLAN_FIXED_SENTINEL }));
  reply.reject(new harness.StartPlanUncertainError());
};
const refusal = (code) => Object.assign(new Error("refusal-sentinel"), { code });

for (const inventory of [false, true]) {
  const name = inventory ? "inventory" : "sync";
  for (const restored of [true, "interrupted"]) cases.set(`${restored === true ? "restored" : restored}-${name}`, async () => {
    const scenario = await replaceScenario({ inventory, restored });
    const { harness, sent, task } = scenario;
    if (restored === "interrupted") {
      assert.equal(harness.setup.restored.interrupted, true);
      assert.match(harness.setup.restored.guidance, /interrupted.*unknown.*Retry/);
    }
    assert.equal(harness.drains.some(({ args }) => args[0] === TASK_A), false);
    const { callbacks } = harness;
    callbacks.onEditRestored(button());
    await until(() => harness.draft?.form.editable, "saved folders resolved");
    assert.equal(harness.draft.view.startWaits, false);
    callbacks.onCloseDraft();
    await until(() => !harness.draft && harness.task === task, "Back to saved Setup");
    assert.equal(sent.length, 0);
    callbacks.onPlanAgain(button());
    await turns();
    assert.deepEqual(sent.map(({ values }) => values.slice(0, 4)), [[TASK_A, "1".repeat(32), null, false]]);
    scenario.replaceOnHost();
    uncertainReply(harness, sent[0]);
    await until(() => harness.task.id === REPLACED_BY, "the one child answers the lost reply");
    assert.equal(sent.length, 1);
  });
  cases.set(`retry-${name}`, async () => {
    const scenario = await replaceScenario({ inventory });
    const { harness, task, sent, receipt } = scenario;
    const { label } = task;
    assert.equal(scenario.view().canRetry, true);
    await scenario.retry();
    assert.deepEqual(sent.map(({ values }) => values.slice(0, 4)), [[TASK_A, "1".repeat(32), null, false]],
      "Retry sends the task's own Setup, with no choices of the page");
    await scenario.retry();
    assert.equal(sent.length, 1, "one start at a time");
    scenario.replaceOnHost();
    sent[0].resolve(receipt);
    await until(() => harness.task.id === REPLACED_BY, "the new task opens");
    await turns();
    assert.deepEqual(scenario.rail(), [observer.task_id, REPLACED_BY, TASK_B], "in the old task's place");
    assert.equal(scenario.lists(), 1, "the task list is always read");
    assert.equal(harness.task.label, label, "under its label");
    assert.equal(harness.probe.selected, REPLACED_BY);
    assert.equal(harness.railViews.get(REPLACED_BY).keptNotice, null);
    assert.equal(harness.drains.at(-1).args[1], receipt.session_id, "its session is followed");
    // Labels go on where they were.
    harness.createTask = async () => ({ task_id: `task-${"9".repeat(32)}` });
    harness.railCallbacks.onCreate();
    await until(() => harness.railTasks.length === 4, "another task");
    assert.equal(new Set(harness.railTasks.map((value) => value.label)).size, 4);
  });

  cases.set(`draft-start-${name}`, async () => {
    const scenario = await replaceScenario({ inventory, state: "completed" });
    const { harness, task, sent, receipt } = scenario;
    assert.equal(scenario.view().canRetry, false, "a clean success offers no Retry");
    await scenario.retry();
    assert.equal(sent.length, 0);
    const form = await scenario.draft();
    if (!inventory) harness.callbacks.onOption("verify_after_execute", false);
    const before = taskFacts(task);
    await scenario.start();
    assert.deepEqual(sent.map(({ values }) => values.slice(0, 4)), [[TASK_A, "1".repeat(32), inventory
      ? { root_id: CHOICE("8") }
      : { source_id: CHOICE("5"), target_id: CHOICE("6"), options: { ...DRAFT_OPTIONS, verify_after_execute: false } }, false]]);
    assert.equal(form.attempt, task.attempts.start.form.attempt, "the attempt is the task's");
    assert.deepEqual(taskFacts(task), before, "and nothing else of the task changes");
    await scenario.start();
    harness.callbacks.onEdit("source", "C:\\late");
    assert.notEqual(form.source.text, "C:\\late", "a sent draft takes no edit");
    assert.equal(sent.length, 1);
    scenario.replaceOnHost();
    sent[0].resolve(receipt);
    await until(() => harness.draft === null && harness.task.id === REPLACED_BY, "the new task opens in the draft's place");
    assert.deepEqual(scenario.rail(), [observer.task_id, REPLACED_BY, TASK_B]);
  });

  // Previous run on the new task's page: History opens on that run with no command,
  // told which task to return to. Back to task goes there as the task's card does
  // and gives the link on the page then shown the focus. History hears of each rendered task
  // list, so it knows when that task has gone.
  cases.set(`previous-run-${name}`, async () => {
    const scenario = await replaceScenario({ inventory });
    const { harness, sent, receipt } = scenario;
    const { nav } = harness.history;
    await scenario.retry();
    scenario.replaceOnHost(null, "9".repeat(32));
    sent[0].resolve(receipt);
    await until(() => harness.task.id === REPLACED_BY, "the new task opens");
    await turns();
    const entered = harness.historyEntries;
    const asked = harness.calls.length;
    scenario.page.onPreviousRun(harness.task.snapshot.predecessor.run_token);
    assert.deepEqual({ ...nav.location }, { page: "history", taskId: REPLACED_BY, run: "9".repeat(32) });
    assert.deepEqual([harness.historyVisible, harness.historyEntries], [true, entered]);
    assert.deepEqual(harness.historyOrigins, [REPLACED_BY]);
    assert.equal(harness.probe.selected, REPLACED_BY);
    await turns();
    assert.equal(harness.calls.length, asked, "opening it sends no command");
    harness.probe.select(TASK_B);
    harness.railCallbacks.onHistory();
    assert.equal(harness.previousRunFocus, undefined);
    harness.history.showTask(REPLACED_BY);
    assert.deepEqual([nav.location.page, harness.previousRunFocus], ["task", [[false, REPLACED_BY]]]);
    assert.equal(harness.drains.at(-1).args[1], receipt.session_id, "as the card shows it");
    // The task closes while History shows its run.
    const deliverList = await holdList(harness);
    scenario.page.onPreviousRun("9".repeat(32));
    scenario.listed.splice(1, 1);
    await deliverList(scenario.listed);
    await until(() => harness.probe.task(REPLACED_BY) === undefined, "the task has gone");
    await turns();
    assert.deepEqual([nav.location.page, harness.historyTasks], ["history", [false, false]], "History stays, and was told");
  });

  cases.set(`replace-confirm-${name}`, async () => {
    for (const source of ["Retry", "Edit setup"]) {
      const scenario = await replaceScenario({ inventory });
      const { harness, task, sent, receipt } = scenario;
      const form = source === "Retry" ? null : await scenario.draft();
      const send = source === "Retry" ? scenario.retry : scenario.start;
      const before = taskFacts(task);
      const invoker = await send();
      const ask = async (reply) => {
        reply.resolve({ disposition: "confirmation-required", revision: 4, state: "reviewing", session: null, refusal: null });
        await turns();
      };
      await ask(sent[0]);
      const [asked] = harness.confirmations;
      assert.deepEqual([harness.confirmations.length, asked.id, asked.returnFocus], [1, "replace-confirmation", invoker]);
      assert.equal(sent.length, 1, "nothing is sent while the user is asked");
      asked.onCancel();
      await turns();
      assert.deepEqual([sent.length, task.attempts.start.form.attempt, task.causes.startMessage], [1, null, null], "Cancel sends and says nothing");
      assert.deepEqual(taskFacts(task), before);
      assert.equal(harness.draft?.form ?? null, form);
      asked.onConfirm();
      assert.equal(sent.length, 1, "a canceled question cannot confirm");
      sent.length = 0;
      await send();
      await ask(sent[0]);
      harness.confirmations[1].onConfirm();
      await turns();
      assert.deepEqual(sent.map(({ values }) => values[3]), [false, true]);
      assert.deepEqual(sent[1].values.slice(0, 3), sent[0].values.slice(0, 3), "the same start, now confirmed");
      scenario.replaceOnHost();
      sent[1].resolve(receipt);
      await until(() => harness.task.id === REPLACED_BY, "the confirmed start replaces the task");
      assert.equal(harness.confirmations.length, 2);
    }
  });
}

// A question for a page the user left is not asked; the task says so instead.
cases.set("replace-confirm-away", async () => {
  for (const source of ["Retry", "Edit setup"]) {
    const scenario = await replaceScenario();
    const { harness, task, sent } = scenario;
    if (source === "Edit setup") await scenario.draft();
    await (source === "Retry" ? scenario.retry : scenario.start)();
    harness.probe.select(TASK_B);
    sent[0].resolve({ disposition: "confirmation-required", revision: 4, state: "reviewing", session: null, refusal: null });
    await turns();
    assert.deepEqual([harness.confirmations.length, sent.length, harness.task.id], [0, 1, TASK_B]);
    assert.equal(wording(task.causes.startMessage),
      `Nothing was started, because it would discard this task's changed selection. Select ${source} to start again.`);
    assert.equal(scenario.view().canRetry, true);
  }
  // A task that is gone takes its question with it.
  const { harness, sent, retry, listed } = await replaceScenario();
  const publish = await holdList(harness);
  await retry();
  sent[0].resolve({ disposition: "confirmation-required", revision: 4, state: "reviewing", session: null, refusal: null });
  await turns();
  const [asked] = harness.confirmations;
  assert.equal(asked.open, true);
  await publish([listed[2]]);
  assert.equal(harness.probe.task(TASK_A), undefined);
  assert.equal(asked.open, false);
  asked.onConfirm();
  assert.equal(sent.length, 1);
});

// The question may wait behind another dialog: where the user is counts as its turn comes.
cases.set("replace-confirm-waited", async () => {
  for (const source of ["Retry", "Edit setup"]) {
    const scenario = await replaceScenario();
    const { harness, task, sent } = scenario;
    if (source === "Edit setup") await scenario.draft();
    await (source === "Retry" ? scenario.retry : scenario.start)();
    sent[0].resolve({ disposition: "confirmation-required", revision: 4, state: "reviewing", session: null, refusal: null });
    await turns();
    const [asked] = harness.confirmations;
    assert.equal(asked.onTurn(), true, "still here, it is asked");
    assert.notEqual(task.attempts.start.form.attempt, null);
    harness.probe.select(TASK_B);
    assert.equal(asked.onTurn(), false, "its page left, it is not");
    asked.onConfirm();
    await turns();
    assert.deepEqual([sent.length, harness.task.id], [1, TASK_B]);
    assert.equal(wording(task.causes.startMessage),
      `Nothing was started, because it would discard this task's changed selection. Select ${source} to start again.`);
    assert.equal(scenario.view().canRetry, true);
  }
});

const REFUSED = "This task could not be started again.";
const FOLDERS = "A folder of this task couldn't be found or used. Select Edit setup to check its folders.";
const DRAFT_LEFT = "The edited setup could not be started. Select Edit setup to try again.";
const FORM_REFUSED = "That task could not be started. Review the setup and try again.";
const own = (code) => [ERROR_MESSAGES[code], ERROR_MESSAGES[code], ERROR_MESSAGES[code]];
// What a refusal says: on the task after Retry, in the open draft, on the task once the draft was left.
const REFUSALS = {
  task_unavailable: [REFUSED, FORM_REFUSED, DRAFT_LEFT],
  planning_refused: [FOLDERS, FORM_REFUSED, DRAFT_LEFT],
  slot_unavailable: [FOLDERS, null, DRAFT_LEFT],
  source_choice_unavailable: [FOLDERS, null, DRAFT_LEFT],
  target_choice_unavailable: [FOLDERS, null, DRAFT_LEFT],
  source_choice_changed: [FOLDERS, ERROR_MESSAGES.source_choice_changed, DRAFT_LEFT],
  target_choice_changed: [FOLDERS, ERROR_MESSAGES.target_choice_changed, DRAFT_LEFT],
  inventory_choice_changed: [FOLDERS, ERROR_MESSAGES.inventory_choice_changed, DRAFT_LEFT],
  task_capacity: own("task_capacity"),
  task_slot_reserved: own("task_slot_reserved"),
  command_conflict: [REFUSED, FORM_REFUSED, DRAFT_LEFT],
  admission_busy: own("admission_busy"),
  maintenance_pending: own("maintenance_pending"),
  database_maintenance: own("database_maintenance"),
  ledger_restoring: own("ledger_restoring"),
  ledger_restored: ["The ledger was replaced after this task's folders were chosen. Select Edit setup and choose them again.",
    ERROR_MESSAGES.ledger_restored,
    "The ledger was replaced after this task's folders were chosen. Select Edit setup and choose them again."],
  observation_conflict: [REFUSED, FORM_REFUSED, DRAFT_LEFT],
  internal_error: [REFUSED, FORM_REFUSED, DRAFT_LEFT],
};
for (const [code, [retried, drafted, left]] of Object.entries(REFUSALS)) {
  cases.set(`replace-refusal-${code}`, async () => {
    for (const [source, expected] of [["retry", retried], ["draft", drafted], ["left", left]]) {
      const scenario = await replaceScenario({ inventory: code === "inventory_choice_changed" });
      const { harness, task, sent } = scenario;
      const form = source === "retry" ? null : await scenario.draft();
      if (form?.options) harness.callbacks.onOption("verify_after_execute", false);
      const edited = form && structuredClone({ options: form.options, source: form.source.text, target: form.target.text });
      const before = taskFacts(task);
      const rail = scenario.rail();
      await (source === "retry" ? scenario.retry : scenario.start)();
      if (source === "left") harness.callbacks.onCloseDraft();
      const known = task.attempts.start.form;
      sent[0].reject(refusal(code));
      await turns(40);
      assert.equal(known.attempt, null);
      assert.deepEqual([sent.length, scenario.rail(), harness.task.id], [1, rail, TASK_A], "nothing is sent again, and nothing moves");
      assert.deepEqual(taskFacts(task).formValue, before.formValue);
      assert.deepEqual([taskFacts(task).snapshot, taskFacts(task).review], [before.snapshot, before.review]);
      assert.equal(scenario.lists(), code === "task_unavailable" ? 1 : 0);
      if (source === "draft") {
        assert.equal(task.causes.startMessage, null, "the draft says it, once");
        assert.equal(harness.draft.form, form, "and stays open");
        assert.deepEqual({ options: form.options, source: form.source.text, target: form.target.text }, edited, "with its edits");
        assert.equal(form.editable, true);
        if (expected !== null) assert.equal(wording(form.actionMessage), expected);
        else assert.match(wording(form.actionMessage), /choose|again/i);
      } else {
        assert.equal(harness.draft, null);
        assert.equal(wording(task.causes.startMessage), expected);
        assert.equal(editable(harness), true, "Edit setup, which the text may name, is offered");
        assert.equal(scenario.view().canRetry, true);
      }
      // The next start clears it.
      if (source === "retry") {
        await scenario.retry();
        assert.deepEqual([sent.length, task.causes.startMessage], [2, null]);
      }
    }
  });
}

// At 127 of 128 tasks an ordinary start is refused and a replacement is not; at
// 128 both are. The refusal lapses once a task closes.
cases.set("replace-full-rail", async () => {
  const scenario = await replaceScenario({ snapshot: { ...editablePlan, plan_again: frozenPlan.plan_again } });
  const { harness, task, sent } = scenario;
  harness.planAgain = () => Promise.reject(refusal("task_slot_reserved"));
  harness.callbacks.onPlanAgain();
  await until(() => task.attempts.start.form.actionMessage, "Plan again is refused at 127");
  assert.equal(wording(task.attempts.start.form.actionMessage), RAIL_FULL);
  await scenario.retry();
  assert.equal(sent.length, 1, "Retry is sent all the same: it frees the slot it takes");
  sent[0].reject(refusal("task_capacity"));
  await turns();
  assert.equal(wording(task.causes.startMessage), ERROR_MESSAGES.task_capacity);
  scenario.listed.splice(2, 1);
  harness.closeTask = async () => ({ task_id: TASK_B, session_id: null, disposition: "closed" });
  harness.railCallbacks.onClose(TASK_B);
  await until(() => !harness.probe.task(TASK_B), "a close frees a slot");
  await turns();
  assert.notEqual(wording(task.causes.startMessage), ERROR_MESSAGES.task_capacity, "the full rail is no longer claimed");
});

// A lost reply. Check outcome asks for the original one; a list read answers too.
for (const source of ["retry", "draft"]) {
  const begin = async () => {
    const scenario = await replaceScenario();
    if (source === "draft") await scenario.draft();
    await (source === "retry" ? scenario.retry : scenario.start)();
    return scenario;
  };
  cases.set(`replace-lost-check-${source}`, async () => {
    const scenario = await begin();
    const { harness, task, sent, receipt } = scenario;
    let checks = 0;
    const recovery = fakeRecoveryHandle({ state: "unavailable", canCheck: true, message: SETUP_CHECK_SENTINEL,
      check: async () => { checks += 1; sent[0].resolve(receipt); } });
    sent[0].onDelayed(recovery);
    assert.equal(task.attempts.start.form.attempt.recovery, recovery);
    scenario.replaceOnHost();
    if (source === "retry") scenario.page.onCheckRetry(task);
    else harness.callbacks.onStartPlan(button());
    await until(() => harness.task.id === REPLACED_BY, "the check finds the original start");
    await turns();
    assert.deepEqual([checks, sent.length], [1, 1], "asked once, never sent again");
    assert.deepEqual(scenario.rail(), [observer.task_id, REPLACED_BY, TASK_B]);
  });

  cases.set(`replace-lost-list-${source}`, async () => {
    // The host started it, and its answer can never be read: the next list shows it.
    let scenario = await begin();
    scenario.replaceOnHost();
    uncertainReply(scenario.harness, scenario.sent[0]);
    await until(() => scenario.harness.task.id === REPLACED_BY, "the list shows the new task");
    assert.deepEqual([scenario.sent.length, scenario.rail()], [1, [observer.task_id, REPLACED_BY, TASK_B]]);
    // The host did not: the list shows no such task, and the user may start again.
    scenario = await begin();
    uncertainReply(scenario.harness, scenario.sent[0]);
    await until(() => scenario.task.attempts.start.form.attempt === null, "the list settles it");
    const { task, harness } = scenario;
    assert.equal(wording(source === "retry" ? task.causes.startMessage : harness.draft.form.actionMessage),
      source === "retry" ? REFUSED : FORM_REFUSED);
    assert.deepEqual([scenario.sent.length, scenario.rail()], [1, [observer.task_id, TASK_A, TASK_B]]);
    // No list either: the outcome stays unknown, says so, and nothing may start.
    scenario = await begin();
    const { listTasks } = scenario.harness;
    scenario.harness.listTasks = () => Promise.reject(new Error("list unavailable"));
    uncertainReply(scenario.harness, scenario.sent[0]);
    await turns(40);
    const { attempt } = scenario.task.attempts.start.form;
    assert.deepEqual([attempt.running, attempt.recovery.message], [false, PLAN_FIXED_SENTINEL]);
    assert.deepEqual([scenario.view().canRetry, scenario.view().canEditSetup], [false, false]);
    assert.notEqual(scenario.view().closeBlockReason, null, "Close waits too");
    await scenario.retry();
    assert.equal(scenario.sent.length, 1);
    // A later list still answers.
    scenario.harness.listTasks = listTasks;
    scenario.replaceOnHost();
    await (await holdList(scenario.harness))(scenario.listed.slice(1));
    await until(() => scenario.harness.probe.task(REPLACED_BY), "a later list shows the new task");
    assert.equal(scenario.harness.probe.task(TASK_A), undefined);
  });
}

// The reply arrives, but not the list: the page shows what the reply says.
cases.set("replace-list-unread", async () => {
  const scenario = await replaceScenario();
  const { harness, task, sent, receipt } = scenario;
  const { listTasks } = harness;
  await scenario.retry();
  harness.listTasks = () => Promise.reject(new Error("list unavailable"));
  scenario.replaceOnHost();
  sent[0].resolve(receipt);
  await until(() => harness.task.id === REPLACED_BY, "the new task opens");
  assert.deepEqual(scenario.rail(), [observer.task_id, TASK_A, REPLACED_BY, TASK_B], "after the old one, whose close is unknown");
  assert.equal(task.attempts.start.form.attempt, null);
  assert.equal(scenario.view().canRetry, false, "which is not started again");
  assert.equal(wording(harness.membership.message), "Task started again. Could not confirm whether the previous one closed.");
  harness.listTasks = listTasks;
  harness.membership.retry();
  await until(() => harness.probe.task(TASK_A) === undefined, "the list says it closed");
  await turns();
  assert.deepEqual([scenario.rail(), harness.task.id, harness.membership], [[observer.task_id, REPLACED_BY, TASK_B], REPLACED_BY, null]);
  assert.equal(harness.task.label, task.label);
});

// The user went elsewhere: a late reply opens nothing and marks no other task.
for (const away of ["settings", "task", "back", "close"]) {
  cases.set(`replace-late-${away}`, async () => {
    for (const outcome of ["started", "refused"]) {
      const scenario = await replaceScenario();
      const { harness, task, sent, receipt } = scenario;
      await scenario.draft();
      await scenario.start();
      if (away === "settings") harness.railCallbacks.onSettings();
      else if (away === "task") harness.probe.select(TASK_B);
      else harness.callbacks.onCloseDraft();
      await turns();
      if (away === "close") {
        // A list no longer names it.
        const publish = await holdList(harness);
        scenario.listed.splice(1, 1);
        await publish(scenario.listed.slice(1));
        assert.equal(harness.probe.task(TASK_A), undefined);
      }
      const shown = [harness.settingsVisible, harness.task?.id];
      const others = harness.railTasks.filter((value) => value !== task).map((value) => [value.id, structuredClone(value.causes)]);
      if (outcome === "started") {
        if (away !== "close") scenario.replaceOnHost();
        sent[0].resolve(receipt);
      } else sent[0].reject(refusal("maintenance_pending"));
      await turns(40);
      if (away === "back" && outcome === "started") {
        assert.equal(harness.task.id, REPLACED_BY, "the task shown is gone: the one in its place is shown");
      } else assert.deepEqual([harness.settingsVisible, harness.task?.id], shown, "the user stays where they are");
      for (const [id, causes] of others) assert.deepEqual(structuredClone(harness.probe.task(id).causes), causes);
      if (outcome === "refused" && away !== "close") {
        assert.equal(wording(task.causes.startMessage), ERROR_MESSAGES.maintenance_pending);
      }
      assert.equal(sent.length, 1);
    }
  });
}

// The task's own controls wait for its start; no other task's do.
cases.set("replace-fence", async () => {
  const scenario = await replaceScenario({ snapshot: { ...editablePlan, plan_again: frozenPlan.plan_again } });
  const { harness, sent } = scenario;
  const other = structuredClone({ ...harness.railViews.get(TASK_B) });
  assert.deepEqual([scenario.view().canPlanAgain, scenario.view().canRetry, scenario.view().canEditSetup], [true, true, true]);
  await scenario.retry();
  assert.deepEqual([scenario.view().canPlanAgain, scenario.view().canRetry, scenario.view().canEditSetup], [false, false, false]);
  harness.callbacks.onPlanAgain();
  scenario.page.onEditSetup(harness.task, button());
  harness.railCallbacks.onClose(TASK_A);
  await turns();
  assert.equal(harness.draft, null);
  assert.deepEqual(harness.calls.filter(([name]) => ["plan-again", "close"].includes(name)), []);
  assert.notEqual(harness.probe.task(TASK_A), undefined);
  assert.deepEqual(structuredClone({ ...harness.railViews.get(TASK_B) }), other);
  sent[0].reject(refusal("admission_busy"));
  await turns();
  assert.deepEqual([scenario.view().canPlanAgain, scenario.view().canRetry, scenario.view().canEditSetup], [true, true, true]);
});

// A list read before the host has answered cannot say that nothing started.
cases.set("replace-list-early", async () => {
  const scenario = await replaceScenario();
  const { harness, task, sent } = scenario;
  await scenario.retry();
  const { attempt } = task.attempts.start.form;
  await (await holdList(harness))(scenario.listed.slice(1));
  assert.equal(task.attempts.start.form.attempt, attempt);
  assert.deepEqual([task.causes.startMessage, scenario.view().canRetry, sent.length], [null, false, 1]);
  scenario.replaceOnHost();
  await (await holdList(harness))(scenario.listed.slice(1));
  assert.deepEqual([harness.probe.task(TASK_A), harness.probe.task(REPLACED_BY)?.label], [undefined, task.label], "a later one shows the new task");
});

// A list asked for before the command does not answer for it, though read after it.
cases.set("replace-list-older", async () => {
  const scenario = await replaceScenario();
  const { harness, task, sent } = scenario;
  const publish = await holdList(harness);
  await scenario.retry();
  const older = structuredClone(scenario.listed.slice(1));
  // The host started it; neither the answer nor a new list has arrived.
  scenario.replaceOnHost();
  const { listTasks } = harness, asked = deferred();
  harness.listTasks = () => asked.promise.then(listTasks);
  uncertainReply(harness, sent[0]);
  await turns();
  await publish(older);
  assert.deepEqual([task.causes.startMessage, harness.probe.task(TASK_A)], [null, task], "it does not say nothing was started");
  asked.resolve();
  await until(() => harness.task.id === REPLACED_BY, "the new list shows the new task");
  assert.equal(sent.length, 1);
});

// The host replaces a task only once it has released its session.
for (const inventory of [false, true]) {
  cases.set(`replace-unreleased-${inventory ? "inventory" : "sync"}`, async () => {
    const scenario = await replaceScenario({ inventory, released: false });
    const { harness, task, sent, listed } = scenario;
    assert.deepEqual([scenario.view().canRetry, scenario.view().canEditSetup], [false, true], "a draft may open already");
    await scenario.retry();
    const form = await scenario.draft();
    assert.equal(harness.draft.view.startWaits, true);
    await scenario.start();
    assert.deepEqual([sent.length, form.attempt, task.causes.startMessage], [0, null, null]);
    listed[1].session_released = true;
    await (await holdList(harness))(listed.slice(1));
    assert.equal(scenario.view().canRetry, true, "the release offers it");
    await scenario.draft();
    assert.equal(harness.draft.view.startWaits, false);
    await scenario.start();
    assert.equal(sent.length, 1);
  });
}

// The task changed under its open draft: Create asks again whether it can be replaced.
cases.set("draft-task-changed", async () => {
  const scenario = await replaceScenario();
  const { harness, sent } = scenario;
  const form = await scenario.draft();
  const mine = harness.probe.task(TASK_A);
  mine.attempts.inventoryAction = { pending: true, sessionId: mine.snapshot.sessionId };
  await scenario.start();
  assert.deepEqual([sent.length, form.attempt, harness.draft?.form], [0, null, form]);
  mine.attempts.inventoryAction = null;
  await scenario.start();
  assert.equal(sent.length, 1);
});

// Pairs queued before the form started as Integrity: no page shows them again.
// They do not hold the task's Retry, and end with it.
cases.set("replace-queued-pairs", async () => {
  const harness = await loadScenario();
  const { callbacks } = harness;
  callbacks.onEdit("source", "C:\\queued");
  callbacks.onEdit("target", "D:\\queued");
  for (let index = 0; index < 48; index += 1) await callbacks.onAddPair();
  assert.equal(harness.setup.batchFull, true);
  callbacks.onMode("inventory");
  callbacks.onEdit("source", "I:\\inventory");
  harness.openInventoryView = () => Promise.reject(Object.assign(new Error("no scan"), { code: "task_unavailable" }));
  const canceled = { ...completedInventory(TASK_A, "canceled"), request_id: "6".repeat(32), session_id: "7".repeat(32) };
  harness.listTasks = async () => ({ tasks: [canceled] });
  harness.snapshot = editableInventory;
  callbacks.onStartInventory();
  await until(() => harness.model?.setup.setup_state === "frozen" && harness.task.snapshot.sessionState === "canceled", "its scan was canceled");
  await turns(40);
  assert.deepEqual(harness.setup.batch, [], "the started task shows no pairs");
  assert.equal(harness.railViews.get(TASK_A).canRetry, true);
  const child = { ...canceled, task_id: TASK_C, request_id: "c".repeat(32), session_id: "d".repeat(32), session_state: "active",
    session_released: false, predecessor: { task_id: TASK_A, run_token: null, kept: null } };
  let sent = 0;
  harness.replaceTask = async () => {
    sent += 1;
    harness.listTasks = async () => ({ tasks: [child] });
    return { task_id: TASK_C, request_id: child.request_id, session_id: child.session_id };
  };
  harness.pages.inventory.onRetry(harness.task, button());
  await until(() => harness.task?.id === TASK_C, "the new task opens");
  assert.equal(sent, 1);
  harness.listTasks = async () => ({ tasks: [child, summary(TASK_B)] });
  harness.snapshot = defaultSnapshot();
  harness.railCallbacks.onCreate();
  await until(() => harness.task?.id === TASK_B && harness.model !== null, "a new task");
  await turns();
  callbacks.onEdit("source", "E:\\new");
  callbacks.onEdit("target", "F:\\new");
  await callbacks.onAddPair();
  assert.deepEqual([harness.setup.batchFull, harness.setup.batch.length], [false, 1], "the replaced task's pairs take no place");
});

// Pairs being created on another page hold Retry, as they hold every start.
cases.set("replace-while-batch", async () => {
  const scenario = await replaceScenario();
  const { harness, sent, listed } = scenario;
  const blank = "task-" + "5".repeat(32);
  listed.push(summary(blank));
  harness.snapshot = defaultSnapshot();
  harness.createTask = async () => ({ task_id: blank });
  harness.railCallbacks.onCreate();
  await until(() => harness.task?.id === blank && harness.model?.editable, "a blank task");
  harness.callbacks.onEdit("source", "C:\\source");
  harness.callbacks.onEdit("target", "D:\\target");
  await harness.callbacks.onAddPair();
  const prepare = deferred();
  harness.prepareSetup = () => prepare.promise;
  harness.callbacks.onStartBatch();
  harness.snapshot = editablePlan;
  harness.probe.select(TASK_A);
  await turns();
  assert.deepEqual([scenario.view().canEditSetup, scenario.view().canRetry], [true, false]);
  await scenario.retry();
  assert.equal(sent.length, 0);
  prepare.reject(new Error("refused"));
  await until(() => scenario.view().canRetry, "Retry is offered once the batch ends");
});

// A list without a batch's origin drops its queued pairs, not the one whose own
// task has a start outstanding: that task still waits for it.
cases.set("batch-origin-gone", async () => {
  const harness = await loadScenario({ extra: [observer] });
  const { callbacks } = harness;
  const publish = await holdList(harness);
  callbacks.onEdit("source", "C:\\source");
  callbacks.onEdit("target", "D:\\target");
  await callbacks.onAddPair();
  await callbacks.onAddPair();
  const reply = deferred();
  let starts = 0;
  harness.startPlan = () => { starts += 1; return reply.promise; };
  callbacks.onStartBatch();
  await until(() => starts === 1, "the first pair's start is sent");
  harness.listTasks = async () => ({ tasks: [observer, summary(TASK_B)] });
  await publish([summary(TASK_B)]);
  await until(() => !harness.probe.task(TASK_A), "a list without the origin");
  assert.notEqual(harness.railViews.get(TASK_B).closeBlockReason, null, "its Close waits for the start");
  reply.resolve({ task_id: TASK_B, request_id: "4".repeat(32), session_id: "5".repeat(32) });
  await until(() => harness.railViews.get(TASK_B).closeBlockReason === null, "the answer frees it");
  await turns();
  assert.equal(starts, 1, "the queued pair went with its origin");
});

// No card shows a batch pair's start, so the rail's groups read it from the view.
cases.set("batch-task-groups", async () => {
  const harness = await loadScenario();
  const { taskGroup } = await import(pathToFileURL(join(process.argv[2], "task_status.js")).href);
  const { callbacks } = harness;
  const groups = (...ids) => ids.map((id) => {
    const view = harness.railViews.get(id);
    return [taskGroup(harness.railTasks.find((task) => task.id === id), view), view.batchState, view.closeBlockReason?.code ?? null];
  });
  callbacks.onEdit("source", "C:\\source");
  callbacks.onEdit("target", "D:\\target");
  assert.deepEqual(groups(TASK_A), [["not-started", null, null]]);
  await callbacks.onAddPair();
  assert.deepEqual(groups(TASK_A), [["not-started", "queued", null]], "pairs not sent leave Close open");
  const reply = deferred();
  let delay;
  harness.startPlan = (...values) => { delay = values.at(-1); return reply.promise; };
  harness.listTasks = async () => ({ tasks: [summary(), summary(TASK_B)] });
  callbacks.onStartBatch();
  assert.deepEqual(groups(TASK_A), [["active", "submitting", null]], "Close can abandon settings preparation");
  await until(() => delay !== undefined, "the pair's start is sent");
  assert.deepEqual(groups(TASK_A, TASK_B),
    [["active", "submitting", "close_batch_active"], ["active", "submitting", "close_batch_pair"]]);
  delay(fakeRecoveryHandle({ state: "fixed-unknown", message: PLAN_FIXED_SENTINEL }));
  reply.reject(new harness.StartPlanUncertainError());
  await until(() => !harness.setup.batchRunning, "the batch ends");
  await turns();
  assert.deepEqual(groups(TASK_A, TASK_B),
    [["attention", "unknown", "close_batch_pair"], ["attention", "unknown", "close_batch_pair"]]);
});

// M2-B10c: Pause all stops the page's own batch between pairs, and Resume all
// goes on with it. The page states only what it did itself, whatever the host says.
const PAUSED = "Batch paused. Use Resume all to continue it.";
const NO_COUNTS = Object.freeze({ paused: 0, held: 0, already_pausing: 0, still_running: 0, resumed: 0, canceling: 0 });
async function haltScenario(pairs = 3) {
  const harness = await loadScenario();
  const { callbacks, railCallbacks } = harness;
  const { bulkControlAvailability, taskGroup, taskStatusDigest } = await import(pathToFileURL(join(process.argv[2], "task_status.js")).href);
  const listed = [summary()];
  harness.listTasks = async () => ({ tasks: [...listed] });
  // Each create, folder check and preparation can be held; children are numbered as the host creates them.
  const holds = new Map();
  const held = (name) => holds.get(name)?.promise ?? Promise.resolve();
  const created = [], started = [], admitted = [], prepared = [];
  harness.prepareSetup = async (options) => { prepared.push(options); await held("prepare"); return structuredClone(options); };
  harness.admitLocation = async (purpose, candidate) => {
    admitted.push(candidate.path);
    await held(purpose);
    return choice(purpose, purpose === "target" ? "2" : "1", candidate.path);
  };
  harness.createTask = async () => {
    const id = `task-${String(created.length + 1).padStart(32, "0")}`;
    created.push(id);
    await held("create");
    listed.push(summary(id));
    return { task_id: id };
  };
  harness.startPlan = async (id) => {
    const child = listed.find((value) => value.task_id === id);
    const session = String(started.length + 1).padStart(32, "a");
    started.push(id);
    Object.assign(child, { session_id: session, session_state: "active", session_kind: "sync-plan", task_kind: "sync-plan",
      request_id: session, plan_request_id: session });
    return { task_id: id, request_id: session, session_id: session };
  };
  const requests = [];
  harness.controlAllTasks = (action) => {
    const reply = deferred();
    requests.push({ action, reply, halted: action === "pause" ? harness.batchControl.resume : null });
    return reply.promise;
  };
  const add = async (count, name = "pair") => {
    for (let index = 1; index <= count; index += 1) {
      callbacks.onEdit("source", `C:\\${name}-${index}`);
      callbacks.onEdit("target", `D:\\${name}-${index}`);
      await callbacks.onAddPair();
    }
  };
  const secondTask = async () => {
    const { createTask } = harness;
    harness.createTask = async () => {
      harness.createTask = createTask;
      listed.push(summary(TASK_B));
      return { task_id: TASK_B };
    };
    railCallbacks.onCreate();
    await until(() => harness.task?.id === TASK_B && harness.model?.editable, "a second task");
  };
  await add(pairs);
  const origin = harness.model;
  const rows = [...harness.setup.batch];
  const view = (id = TASK_A) => harness.railViews.get(id);
  return {
    harness, callbacks, railCallbacks, created, started, admitted, prepared, requests, add, secondTask, origin, rows, view, listed,
    hold: (name) => { holds.set(name, deferred()); return () => { holds.get(name).resolve(); holds.delete(name); }; },
    states: () => rows.map((row) => row.state),
    offers: () => ({ ...bulkControlAvailability(harness.railTasks, harness.batchControl) }),
    group: (id = TASK_A) => taskGroup(harness.probe.task(id), view(id)),
    card: (id = TASK_A) => taskStatusDigest(harness.probe.task(id), true, view(id)).detail,
    notice: () => wording(harness.bulk?.message ?? null),
    // Long enough for a batch nothing stops to create every pair.
    settle: async () => { for (let index = 0; index < 20; index += 1) await new Promise((resolve) => setTimeout(resolve, 0)); },
    pause: async (reply = NO_COUNTS) => { railCallbacks.onPauseAll(); requests.at(-1).reply.resolve(reply); await turns(40); },
    resume: async (reply = NO_COUNTS) => { railCallbacks.onResumeAll(); requests.at(-1).reply.resolve(reply); await turns(40); },
  };
}

cases.set("batch-exit-page", async () => {
  const s = await haltScenario(0);
  assert.equal(s.harness.closeAtReady(1), 0, "the hook is installed before shell_ready");
  assert.equal(globalThis.namiStayOpen(1), true);
  await s.add(2);
  await s.secondTask();
  await s.add(47, "other");
  assert.equal(s.harness.setup.batch.length, 46);
  s.railCallbacks.onSettings();
  assert.equal(globalThis.namiCloseBatch(2), 48, "all origins, even away from Setup");
  const status = globalThis.document.querySelector("#host-status");
  assert.equal(status.textContent, "Pausing all tasks…");
  assert.equal(status.hidden, false);
  assert.equal(globalThis.namiStayOpen(1), false, "an earlier Stay cannot retire this close");
  assert.equal(globalThis.namiCloseBatch(2), 48);
  assert.equal(globalThis.namiStayOpen(2), true);
  assert.notEqual(status.textContent, "Pausing all tasks…");
});

cases.set("batch-exit-check", async () => {
  const s = await haltScenario(2);
  const release = s.hold("prepare");
  s.callbacks.onStartBatch();
  await until(() => s.prepared.length === 1, "preparing the pair");
  assert.equal(globalThis.namiStayOpen(1), true, "Stay can arrive before a delayed close");
  for (const stale of [1, "2", 1.5, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(globalThis.namiCloseBatch(stale), -2);
  }
  assert.equal(s.harness.batchControl.pause, true);
  assert.equal(globalThis.namiCloseBatch(2), 2, "preparation cannot lead to a submission");
  assert.equal(s.card(), PAUSED);
  assert.equal(globalThis.namiStayOpen(2), true);
  release();
  await s.settle();
  assert.deepEqual([s.states(), s.created.length, s.requests.length], [["queued", "queued"], 0, 0]);
  await s.resume();
  assert.equal(globalThis.namiCloseBatch(2), -2, "a late poll cannot halt the resumed batch");
  await until(() => s.started.length === 2, "Resume all starts both pairs");
});

cases.set("batch-exit-submission", async () => {
  const s = await haltScenario(3);
  const release = s.hold("create");
  const reply = deferred();
  const { startPlan } = s.harness;
  s.harness.startPlan = (...args) => reply.promise.then(() => startPlan(...args));
  s.callbacks.onStartBatch();
  await until(() => s.created.length === 1, "creating a child");
  assert.equal(globalThis.namiCloseBatch(1), -1);
  release();
  await until(() => s.rows[0].stage === "starting", "starting the plan");
  assert.equal(globalThis.namiCloseBatch(1), -1, "a blank task alone proves no admission");
  reply.resolve();
  await s.settle();
  assert.deepEqual(s.states(), ["created", "queued", "queued"]);
  assert.equal(globalThis.namiCloseBatch(1), 2);
  assert.equal(globalThis.namiStayOpen(1), true);
  assert.equal(s.card(), PAUSED);
  await s.resume();
  await until(() => s.rows[2].state === "created", "remaining pairs created");
  assert.equal(globalThis.namiCloseBatch(2), 0);
  assert.deepEqual(s.started, s.created);
});

cases.set("batch-exit-outcomes", async () => {
  const s = await haltScenario(3);
  const { createTask, startPlan } = s.harness;
  s.harness.createTask = async () => {
    s.harness.createTask = createTask;
    throw new s.harness.TaskCreateUncertainError();
  };
  s.harness.startPlan = async (...args) => {
    if (s.created.length === 1) throw new Error("refused");
    await startPlan(...args);
    throw new s.harness.StartPlanUncertainError();
  };
  s.callbacks.onStartBatch();
  await s.settle();
  assert.deepEqual(s.states(), ["unknown", "refused", "unknown"]);
  assert.equal(globalThis.namiCloseBatch(1), 2, "only the last child has a listed plan");
  const lost = await haltScenario(1);
  lost.harness.startPlan = async () => { throw new lost.harness.StartPlanUncertainError(); };
  lost.callbacks.onStartBatch();
  await lost.settle();
  assert.equal(globalThis.namiCloseBatch(1), -2, "a lost start reply without a listed plan is uncertain");
});

cases.set("batch-halt-before-first", async () => {
  const s = await haltScenario();
  assert.deepEqual(s.offers(), { pause: false, resume: false }, "queued pairs alone offer neither");
  const release = s.hold("prepare");
  s.callbacks.onStartBatch();
  assert.deepEqual(s.offers(), { pause: true, resume: false }, "Pause all is offered while only a batch runs");
  s.railCallbacks.onPauseAll();
  assert.equal(s.requests[0].halted, true, "the batch is halted before the command is sent");
  assert.equal(wording(s.harness.setup.batchMessage), "Batch paused.", "no Resume all while Pause all is in flight");
  assert.equal(s.card(), "Batch paused.");
  s.requests[0].reply.resolve(NO_COUNTS);
  release();
  await s.settle();
  assert.deepEqual([s.created.length, s.admitted.length], [0, 6], "a pair still being prepared goes no further");
  assert.deepEqual(s.states(), ["queued", "queued", "queued"]);
  assert.deepEqual([s.view().batchState, s.group(), s.view().closeBlockReason], ["queued", "not-started", null],
    "a halted batch is not submitting, and its task can close");
  assert.deepEqual([s.notice(), wording(s.harness.setup.batchMessage), s.card()], ["Batch paused.", PAUSED, PAUSED]);
  assert.deepEqual(s.offers(), { pause: false, resume: true });
  // Create batch and the task type wait for Resume all; the form does not.
  assert.deepEqual([s.harness.setup.batchRunning, s.harness.setup.batchHalted, s.harness.setup.modeLocked], [false, true, true]);
  s.callbacks.onStartBatch();
  s.callbacks.onMode("inventory");
  s.callbacks.onStartPlan();
  await s.settle();
  assert.deepEqual([s.admitted.length, s.origin.mode], [6, "sync-plan"]);
  // A pair added meanwhile joins the batch.
  await s.add(1, "later");
  await s.resume();
  await until(() => s.started.length === 4, "every pair is created");
  assert.equal(s.notice(), "Batch resumed.");
  assert.deepEqual(s.admitted.filter((path) => path.startsWith("C:")), ["C:\\pair-1", "C:\\pair-2", "C:\\pair-3", "C:\\later-1"]);
  await until(() => !s.harness.setup.batchRunning, "the batch ends");
  assert.deepEqual([s.harness.setup.batchMessage, s.harness.setup.modeLocked], [null, false]);
  assert.deepEqual(s.offers(), { pause: true, resume: true }, "the tasks it made run, and none has sent a snapshot yet");
});

cases.set("batch-halt-preparing", async () => {
  const s = await haltScenario(2);
  const release = s.hold("prepare");
  s.callbacks.onStartBatch();
  await until(() => s.rows[0].stage === "preparing", "preparing verified folders");
  assert.equal(s.rows[0].state, "submitting");
  await s.pause();
  assert.deepEqual([s.view().batchState, s.notice()], ["submitting", "Batch paused."]);
  release();
  await s.settle();
  assert.deepEqual([s.created.length, s.states()], [0, ["queued", "queued"]]);
  const [row] = s.rows;
  assert.deepEqual([row.stage, wording(row.message), row.source.location.choice_id, row.target.location.choice_id],
    [null, "Ready to create.", CHOICE("1"), CHOICE("2")], "both checks survive the pause");
  assert.equal(s.view().closeBlockReason, null);
  await s.resume();
  await until(() => s.started.length === 2, "both pairs are created");
  assert.equal(s.admitted.length, 4, "Resume never checks a captured path again");
  assert.deepEqual(s.states(), ["created", "created"]);
});

// The pair whose task is being created finishes; Resume all from another task's
// page goes on with the origin's next pair.
cases.set("batch-halt-creating", async () => {
  const s = await haltScenario();
  const release = s.hold("create");
  s.callbacks.onStartBatch();
  await until(() => s.created.length === 1, "the first task is being created");
  await s.pause({ ...NO_COUNTS, held: 1 });
  assert.equal(s.notice(), "Held 1; batch paused.");
  assert.deepEqual([s.view().batchState, s.group()], ["submitting", "active"], "the pair in flight is still being created");
  release();
  await s.settle();
  assert.deepEqual(s.states(), ["created", "queued", "queued"]);
  assert.deepEqual([s.prepared.length, s.created.length, s.started.length], [1, 1, 1], "no other pair was even prepared");
  assert.deepEqual([s.view().batchState, s.group(), s.card()], ["queued", "not-started", PAUSED]);
  s.railCallbacks.onSelect(s.created[0]);
  await turns();
  assert.equal(s.harness.task.id, s.created[0]);
  assert.equal(s.harness.setup.batchMessage, null, "a task no pair of which waits says nothing of it");
  await s.resume({ ...NO_COUNTS, resumed: 1 });
  assert.equal(s.notice(), "Resumed 1; batch resumed.");
  await until(() => s.started.length === 3, "the origin's other pairs are created");
  assert.equal(s.harness.task.id, s.created[0], "Resume all moves no one");
  assert.deepEqual(s.states(), ["created", "created", "created"]);
  assert.deepEqual(s.admitted.filter((path) => path.startsWith("C:")), ["C:\\pair-1", "C:\\pair-2", "C:\\pair-3"], "in order, once each");
  assert.deepEqual(s.started, s.created);
});

// Resume all while the pair in flight finishes: the same run goes on.
cases.set("batch-halt-resumed-in-flight", async () => {
  const s = await haltScenario();
  const release = s.hold("create");
  s.callbacks.onStartBatch();
  await until(() => s.created.length === 1, "the first task is being created");
  await s.pause();
  assert.deepEqual(s.offers(), { pause: false, resume: true });
  await s.resume();
  assert.deepEqual(s.offers(), { pause: true, resume: false });
  await s.settle();
  assert.equal(s.created.length, 1, "no second run beside it");
  release();
  await until(() => s.started.length === 3, "every pair is created");
  await s.settle();
  assert.deepEqual([s.created.length, s.states()], [3, ["created", "created", "created"]]);
});

// The last pair's task is being created: nothing is left to pause.
cases.set("batch-halt-last-pair", async () => {
  const s = await haltScenario(1);
  const release = s.hold("create");
  s.callbacks.onStartBatch();
  await until(() => s.created.length === 1, "the only task is being created");
  await s.pause();
  assert.deepEqual([s.notice(), s.harness.setup.batchMessage, s.offers()],
    ["Nothing to pause.", null, { pause: false, resume: false }], "Pause all is not offered for it");
  release();
  await until(() => !s.harness.setup.batchRunning, "the batch ends");
  assert.deepEqual([s.states(), s.view().batchState], [["created"], null]);
  // That run is over: the next one starts as usual.
  await s.add(1, "next");
  s.callbacks.onStartBatch();
  await until(() => s.started.length === 2, "a later batch runs");
});

// The host's answer changes nothing here: the batch stays paused until Resume
// all, and goes on at its click even if the host refuses that.
for (const [outcome, paused, resumed] of [
  ["refused", "Batch paused. Pause all did not run for other tasks. Check the task statuses, then use Pause all again if needed.",
    "Batch resumed. Resume all did not run for other tasks. Check the task statuses, then use Resume all again if needed."],
  ["unconfirmed", "Batch paused. Pause all could not be confirmed for other tasks. Check the task statuses, then use Pause all again if needed.",
    "Batch resumed. Resume all could not be confirmed for other tasks. Check the task statuses, then use Resume all again if needed."],
]) {
  cases.set(`batch-halt-${outcome}`, async () => {
    const s = await haltScenario();
    const error = () => outcome === "refused" ? new Error("bridge_busy") : new s.harness.OutcomeUnavailableError();
    const release = s.hold("create");
    s.callbacks.onStartBatch();
    await until(() => s.created.length === 1, "the first task is being created");
    s.railCallbacks.onPauseAll();
    release();
    await s.settle();
    assert.deepEqual([s.states(), s.card()], [["created", "queued", "queued"], "Batch paused."], "stopped before the host answers");
    assert.deepEqual(s.requests.length, 1);
    s.railCallbacks.onResumeAll();
    await s.settle();
    assert.deepEqual([s.requests.length, s.created.length], [1, 1], "Resume all waits for that answer and is not remembered");
    s.requests[0].reply.reject(error());
    await s.settle();
    assert.deepEqual([s.notice(), s.states(), s.created.length], [paused, ["created", "queued", "queued"], 1]);
    // The task it had made may be running: no snapshot has come from it.
    assert.deepEqual([s.card(), s.offers()], [PAUSED, { pause: true, resume: true }]);
    s.railCallbacks.onResumeAll();
    await until(() => s.started.length === 3, "the batch goes on at the click");
    s.requests[1].reply.reject(error());
    await turns();
    assert.equal(s.notice(), resumed);
    await s.settle();
    assert.deepEqual([s.states(), s.created.length], [["created", "created", "created"], 3]);
  });
}

// One batch at a time: another task's pairs wait for the halted one, whose
// closed origin takes its pairs along and frees them.
cases.set("batch-halt-second-origin", async () => {
  const s = await haltScenario(2);
  const { harness, callbacks } = s;
  const release = s.hold("prepare");
  callbacks.onStartBatch();
  await until(() => s.prepared.length === 1, "a pair is being prepared");
  await s.pause();
  release();
  await s.settle();
  await s.secondTask();
  assert.deepEqual([harness.setup.batchMessage, harness.setup.modeLocked, harness.setup.batchPending], [null, false, false],
    "a task without pairs is unaffected");
  await s.add(1, "other");
  assert.equal(wording(harness.setup.batchMessage),
    "The batch in Task 1 is paused. Use Resume all to continue it before creating this one.");
  assert.equal(s.card(TASK_B), wording(harness.setup.batchMessage));
  const [other] = harness.setup.batch;
  callbacks.onStartBatch();
  await s.settle();
  assert.deepEqual([other.state, s.created.length, s.prepared.length], ["queued", 0, 1], "one batch at a time");
  await s.pause();
  assert.equal(s.notice(), "Nothing to pause.");
  // A Close still in flight holds the batch; refused, it leaves it paused.
  const closing = deferred();
  harness.closeTask = () => closing.promise;
  s.railCallbacks.onClose(TASK_A);
  await turns();
  assert.deepEqual([s.offers().resume, wording(harness.setup.batchMessage)], [false, "The batch in Task 1 is paused."]);
  await s.resume();
  await s.settle();
  assert.deepEqual([s.notice(), s.prepared.length], ["Nothing to resume.", 1]);
  closing.reject(new Error("refused"));
  await turns();
  assert.deepEqual([s.offers().resume, s.card(TASK_A)], [true, "Close was refused. Retry close."],
    "a card with an error keeps its own words");
  harness.closeTask = async () => { s.listed.splice(s.listed.findIndex((value) => value.task_id === TASK_A), 1); return { disposition: "closed" }; };
  s.railCallbacks.onClose(TASK_A);
  await until(() => !harness.probe.task(TASK_A), "the origin closes");
  assert.deepEqual([s.offers().resume, harness.setup.batchMessage, harness.setup.batchHalted], [false, null, false]);
  callbacks.onStartBatch();
  await until(() => other.state === "created", "the other batch runs");
  await until(() => !harness.setup.batchRunning, "it ends");
  assert.equal(s.notice(), "Nothing to resume.");
  assert.deepEqual([s.prepared.length, s.started.length], [2, 1], "the closed origin's pairs are never sent");
});

// A list without the origin, while its pair is being prepared.
cases.set("batch-halt-origin-gone", async () => {
  const s = await haltScenario(2);
  const release = s.hold("prepare");
  s.callbacks.onStartBatch();
  await until(() => s.prepared.length === 1, "a pair is being prepared");
  s.harness.railCallbacks.onCreate();
  await until(() => s.harness.task?.id === s.created[0], "another task");
  await s.pause();
  s.listed.splice(0, 1);
  release();
  await until(() => !s.harness.probe.task(TASK_A) && !s.harness.setup.batchRunning, "the list drops the origin");
  assert.deepEqual([s.offers().resume, s.harness.setup.batchHalted], [false, false]);
  await s.resume();
  await s.settle();
  assert.deepEqual([s.notice(), s.created.length, s.started.length], ["Nothing to resume.", 1, 0]);
});

// Removing every pair the halted run had left ends it; a pair added later is a new batch.
cases.set("batch-halt-pairs-removed", async () => {
  const s = await haltScenario(2);
  const release = s.hold("prepare");
  s.callbacks.onStartBatch();
  await s.pause();
  release();
  await s.settle();
  assert.equal(s.notice(), "Batch paused.");
  for (const row of s.rows) s.callbacks.onRemoveBatchRow(row);
  assert.deepEqual([s.offers(), s.harness.setup.batchMessage, s.harness.setup.batchHalted],
    [{ pause: false, resume: false }, null, false]);
  assert.equal(s.notice(), null, "nothing is paused any more");
  await s.add(1, "new");
  assert.equal(s.harness.setup.batchHalted, false);
  s.callbacks.onStartBatch();
  await until(() => s.started.length === 1, "it runs at Create batch");
});

// An outcome unknown for good blocks a new batch, not the rest of the halted one.
cases.set("batch-halt-unknown", async () => {
  const s = await haltScenario(2);
  const { startPlan } = s.harness;
  const reply = deferred();
  let calls = 0;
  s.harness.startPlan = (...values) => {
    calls += 1;
    if (calls > 1) return startPlan(...values);
    values.at(-1)(fakeRecoveryHandle({ state: "fixed-unknown", message: PLAN_FIXED_SENTINEL }));
    return reply.promise;
  };
  s.callbacks.onStartBatch();
  await until(() => calls === 1, "the first start is sent");
  await s.pause();
  reply.reject(new s.harness.StartPlanUncertainError());
  await s.settle();
  assert.deepEqual([s.states(), s.view().batchState, s.group()], [["unknown", "queued"], "unknown", "attention"]);
  assert.equal(wording(s.harness.setup.batchMessage), PAUSED);
  s.callbacks.onStartBatch();
  await s.settle();
  assert.equal(calls, 1);
  await s.resume();
  await until(() => s.rows[1].state === "created", "the pair left is created");
  assert.deepEqual([s.rows[0].state, calls], ["unknown", 2], "the unknown start is not sent again");
});

// Leaving a folder field checks it, so a pair is usually added with the choice that
// gave. Resume must not silently replace an expired choice with the drive now at that path.
cases.set("batch-halt-checked-folders", async () => {
  const s = await haltScenario(0);
  const { harness, callbacks } = s;
  let made = 0, forgotten = 0;
  const { startPlan } = harness;
  harness.admitLocation = async (purpose, candidate) => {
    if (candidate.path === "C:\\mounted" && candidate.selected_mount === null) {
      s.admitted.push("which mount");
      return { purpose, state: "ambiguous", detail: null, display: candidate.path, candidates: ["C:\\", "E:\\"],
        choice_id: null, continuation_id: null };
    }
    s.admitted.push(candidate.path);
    made += 1;
    return { ...choice(purpose, "1", candidate.path), choice_id: `slot-${made}` };
  };
  harness.pickFolder = async (purpose) => {
    made += 1;
    return { ...choice(purpose, "1", "C:\\picked"), choice_id: `slot-${made}` };
  };
  harness.startPlan = (id, source, target, ...rest) => {
    for (const [side, slotId] of [["source", source], ["target", target]]) {
      if (Number(slotId.slice(5)) <= forgotten) throw Object.assign(new Error("lapsed"), { code: `${side}_choice_unavailable` });
    }
    return startPlan(id, source, target, ...rest);
  };
  for (const name of ["one", "two", "picked", "mounted"]) {
    if (name === "picked") await callbacks.onPick("source");
    else {
      callbacks.onEdit("source", `C:\\${name}`);
      await callbacks.onValidate("source");
      if (name === "mounted") await callbacks.onMount("source", 1);
    }
    callbacks.onEdit("target", `D:\\${name}`);
    await callbacks.onValidate("target");
    await callbacks.onAddPair();
  }
  const rows = [...harness.setup.batch];
  assert.ok(rows.every((row) => row.source.location.choice_id && row.target.location.choice_id), "added with their choices");
  const release = s.hold("prepare");
  callbacks.onStartBatch();
  await s.pause();
  release();
  await s.settle();
  forgotten = made;
  s.admitted.length = 0;
  await s.resume();
  await until(() => !harness.setup.batchRunning, "the batch ends");
  assert.deepEqual(s.admitted, [], "the original choices must reach host admission");
  for (const row of rows) {
    assert.deepEqual([row.state, wording(row.message)],
      ["refused", "That source folder selection is no longer available. Choose it again."]);
  }
});

// A mount without the folder is not kept: checked again, the folder offers every mount.
cases.set("mount-without-folder", async () => {
  const { harness, callbacks, origin } = await haltScenario(0);
  const asked = [];
  harness.admitLocation = async (purpose, candidate) => {
    asked.push(candidate.selected_mount);
    const reply = { purpose, detail: null, display: candidate.path, candidates: [], choice_id: null, continuation_id: null };
    return candidate.selected_mount === null ? { ...reply, state: "ambiguous", candidates: ["C:\\", "E:\\"] }
      : candidate.selected_mount === "E:\\" ? { ...reply, state: "missing" } : choice(purpose, "1", candidate.path);
  };
  callbacks.onEdit("source", "C:\\folder");
  await callbacks.onValidate("source");
  await callbacks.onMount("source", 1);
  assert.equal(origin.source.location.state, "missing");
  await callbacks.onValidate("source");
  assert.deepEqual([origin.source.location.state, asked], ["ambiguous", [null, "E:\\", null]]);
  await callbacks.onMount("source", 0);
  assert.equal(origin.source.location.state, "resolved");
  await callbacks.onValidate("source");
  assert.deepEqual([origin.source.location.state, asked.at(-1)], ["resolved", "C:\\"], "one that has it is kept");
});

// Resume all leaves the choices of other batches intact.
cases.set("batch-halt-other-choices", async () => {
  const s = await haltScenario(1);
  const release = s.hold("prepare");
  s.callbacks.onStartBatch();
  await s.pause();
  release();
  await s.settle();
  await s.secondTask();
  for (const [side, path] of [["source", "C:\\other"], ["target", "D:\\other"]]) {
    s.callbacks.onEdit(side, path);
    await s.callbacks.onValidate(side);
  }
  await s.callbacks.onAddPair();
  const [other] = s.harness.setup.batch;
  const choices = () => [other.source.location?.choice_id, other.target.location?.choice_id];
  const before = choices();
  assert.ok(before.every((id) => typeof id === "string"));
  await s.resume();
  await until(() => s.rows[0].state === "created", "the halted batch goes on");
  assert.deepEqual([other.state, choices()], ["queued", before]);
});

// The batch can still stop while preparing the last pair.
cases.set("batch-halt-last-check", async () => {
  const s = await haltScenario(1);
  const reply = deferred();
  s.harness.prepareSetup = () => reply.promise;
  s.callbacks.onStartBatch();
  await until(() => s.rows[0].stage === "preparing", "its settings are being prepared");
  assert.deepEqual(s.offers(), { pause: true, resume: false });
  await s.pause();
  assert.deepEqual([s.notice(), s.offers(), s.harness.setup.batchHalted], ["Batch paused.", { pause: false, resume: true }, true]);
  // A settings refusal leaves nothing paused.
  reply.reject(new Error("refused"));
  await s.settle();
  assert.deepEqual([s.states(), s.notice(), s.offers().resume], [["refused"], null, false]);
});

// The pair being created while the batch is halted still has its Check.
cases.set("batch-halt-check-outcome", async () => {
  const s = await haltScenario(2);
  const { startPlan } = s.harness;
  const reply = deferred();
  let checks = 0, sent = null;
  s.harness.startPlan = (...values) => {
    s.harness.startPlan = startPlan;
    sent = values;
    values.at(-1)(fakeRecoveryHandle({ state: "unavailable", canCheck: true, message: SETUP_CHECK_SENTINEL,
      check: async () => { checks += 1; } }));
    return reply.promise;
  };
  s.callbacks.onStartBatch();
  await until(() => sent !== null, "the first start is sent");
  await s.pause();
  assert.deepEqual([s.harness.setup.batchHalted, s.harness.setup.canCheckBatch], [true, true]);
  s.callbacks.onStartBatch();
  await s.settle();
  assert.deepEqual([checks, s.created.length], [1, 1], "it asks about that pair and starts no other");
  reply.resolve(await startPlan(...sent));
  await s.settle();
  assert.deepEqual(s.states(), ["created", "queued"]);
});

// Closing the origin while a pair is being prepared stops that pair, paused or not.
cases.set("batch-close-while-checking", async () => {
  const s = await haltScenario(2);
  const release = s.hold("prepare");
  s.callbacks.onStartBatch();
  await until(() => s.prepared.length === 1, "a pair is being prepared");
  s.harness.closeTask = async () => { throw new Error("refused"); };
  s.railCallbacks.onClose(TASK_A);
  release();
  await s.settle();
  assert.deepEqual([s.view().batchState, s.rows[1].state, s.created.length], ["queued", "queued", 0], "no submission remains");
  assert.deepEqual([s.harness.setup.batch, s.harness.setup.batchRunning], [[s.rows[1]], false]);
});

// Nobody can continue the batch of a task whose Close is unknown for good, so it
// holds no other task's batch, and says nothing of Resume all.
cases.set("batch-halt-close-unknown", async () => {
  const s = await haltScenario(2);
  const { harness, callbacks } = s;
  const release = s.hold("prepare");
  callbacks.onStartBatch();
  await s.pause();
  release();
  await s.settle();
  await s.secondTask();
  await s.add(1, "other");
  const [other] = harness.setup.batch;
  harness.closeTask = async (_id, _session, onDelayed) => {
    onDelayed(fakeRecoveryHandle({ state: "fixed-unknown", message: CLOSE_FIXED_SENTINEL }));
    throw new harness.TaskCloseUncertainError();
  };
  assert.equal(harness.setup.batchHalted, true);
  s.railCallbacks.onClose(TASK_A);
  await s.settle();
  assert.deepEqual([harness.setup.batchHalted, harness.setup.batchMessage, s.offers(), s.notice()],
    [false, null, { pause: false, resume: false }, null]);
  assert.doesNotMatch(s.card(TASK_A), /Resume all/);
  callbacks.onStartBatch();
  await until(() => other.state === "created", "the other batch runs");
  await until(() => !harness.setup.batchRunning, "it ends");
  assert.deepEqual([s.states(), s.created.length], [["queued", "queued"], 1], "the origin's pairs were not sent");
  assert.equal(s.harness.setup.batchMessage, null);
});

// A task with only settled pairs waits for no batch.
cases.set("batch-halt-settled-elsewhere", async () => {
  const s = await haltScenario(1);
  s.callbacks.onStartBatch();
  await until(() => s.rows[0].state === "created", "the first batch runs");
  await until(() => !s.harness.setup.batchRunning, "it ends");
  await s.secondTask();
  await s.add(2, "other");
  const release = s.hold("prepare");
  s.callbacks.onStartBatch();
  await s.pause();
  release();
  await s.settle();
  assert.equal(wording(s.harness.setup.batchMessage), PAUSED);
  s.railCallbacks.onSelect(TASK_A);
  await turns();
  assert.deepEqual([s.harness.task.id, s.harness.setup.batchHalted, s.harness.setup.batchMessage], [TASK_A, true, null]);
});

cases.set("batch-halt-cap", async () => {
  const s = await haltScenario(48);
  const release = s.hold("create");
  s.callbacks.onStartBatch();
  await until(() => s.created.length === 1, "the first task is being created");
  await s.pause();
  release();
  await s.settle();
  assert.deepEqual([s.harness.setup.batch.length, s.harness.setup.batchFull], [48, true]);
  await s.add(1, "over");
  assert.equal(s.harness.setup.batch.length, 48, "a halted batch keeps the 48-pair limit");
  await s.resume();
  await until(() => s.started.length === 48, "all 48 are created");
  assert.deepEqual([s.created.length, new Set(s.states()).size, s.states()[0]], [48, 1, "created"]);
});

// Stop all halts the batch at its click and ends what the page has not sent; a pair
// being created finishes, and what is queued waits for Resume all.
async function stopAllScenario(pairs) {
  const s = await haltScenario(pairs);
  const says = () => {
    const { countDetail, notes, ready, dismiss } = s.harness.confirmations.at(-1);
    return [countDetail, notes, ready, dismiss];
  };
  return { ...s, says, sent: () => s.requests.map(({ action }) => action),
    stop() { s.railCallbacks.onStopAll(() => null); return s.harness.confirmations.at(-1); } };
}
const QUEUED = "Queued pairs stay queued. Resume all would create them.";
const STARTING = "A task still starting is not counted. If it starts after the stop, use its own Cancel.";

cases.set("stop-all-batch", async () => {
  const s = await stopAllScenario(3);
  s.stop();
  assert.deepEqual([s.harness.confirmations, s.sent()], [[], []], "queued pairs alone are nothing to stop");
  const { startPlan } = s.harness;
  let release = null;
  s.harness.startPlan = (...values) => { release ??= s.hold("create"); return startPlan(...values); };
  s.callbacks.onStartBatch();
  await until(() => s.harness.drains.length === 1, "the first pair's task is listed");
  await until(() => s.created.length === 2, "the second is being created");
  const asked = s.stop();
  assert.deepEqual([asked.id, s.requests[0].halted, s.sent()], ["stop-all-confirmation", true, ["pause"]],
    "the batch is halted before Pause all is sent");
  assert.deepEqual(s.says(), ["Pausing all tasks…", [QUEUED, STARTING], false, "Keep paused"]);
  s.requests[0].reply.resolve({ ...NO_COUNTS, held: 1 });
  await s.settle();
  assert.deepEqual(s.says(), ["1 task can be stopped.", [QUEUED, STARTING], true, "Keep paused"]);
  release();
  await s.settle();
  assert.deepEqual([s.says(), s.states()], [["2 tasks can be stopped.", [QUEUED], true, "Keep paused"], ["created", "created", "queued"]]);
  asked.onConfirm();
  s.requests[1].reply.resolve({ ...NO_COUNTS, canceling: 2 });
  await s.settle();
  assert.deepEqual([s.sent(), s.notice(), s.states()[2], s.offers().resume],
    [["pause", "cancel"], "Cancel requested for 2 tasks.", "queued", true]);
  await s.resume();
  await until(() => s.started.length === 3, "Resume all creates it");
});

// The same folder check Cancel ends is ended by the confirm, and by nothing before it.
cases.set("stop-all-folder-check", async () => {
  for (const confirmed of [true, false]) {
    const s = await stopAllScenario(0);
    const { harness, callbacks } = s;
    callbacks.onEdit("source", "C:\\one");
    callbacks.onEdit("target", "D:\\one");
    const release = s.hold("source");
    callbacks.onStartPlan();
    await until(() => s.admitted.length === 1, "a folder is being checked");
    const asked = s.stop();
    s.requests[0].reply.resolve(NO_COUNTS);
    await s.settle();
    assert.deepEqual([s.says(), harness.model.attempt === null], [["1 task can be stopped.", [], true, "Close"], false],
      "nothing was paused, so nothing is kept so");
    if (confirmed) {
      asked.onConfirm();
      assert.deepEqual([harness.model.attempt, wording(harness.model.actionMessage)], [null, "Folder check canceled. Nothing was started."]);
      s.requests[1].reply.resolve(NO_COUNTS);
    } else asked.onCancel();
    release();
    await s.settle();
    assert.deepEqual([s.sent(), s.started.length], confirmed ? [["pause", "cancel"], 0] : [["pause"], 1]);
    if (confirmed) assert.equal(s.notice(), "Stopped 1 folder check. Nothing else was left to stop.");
  }
  // Its cancel refused or lost, the notice still names the check it ended.
  for (const [lost, said] of [
    [false, "Stopped 1 folder check. Stop all did not run for other tasks. Check the task statuses."],
    [true, "Stopped 1 folder check. Stop all could not be confirmed for other tasks. Check the task statuses."],
  ]) {
    const s = await stopAllScenario(0);
    s.callbacks.onEdit("source", "C:\\one");
    s.callbacks.onEdit("target", "D:\\one");
    const release = s.hold("source");
    s.callbacks.onStartPlan();
    await until(() => s.admitted.length === 1, "a folder is being checked");
    const asked = s.stop();
    s.requests[0].reply.resolve(NO_COUNTS);
    await s.settle();
    asked.onConfirm();
    s.requests[1].reply.reject(lost ? new s.harness.OutcomeUnavailableError() : new Error("bridge_busy"));
    release();
    await s.settle();
    assert.deepEqual([s.notice(), s.started.length], [said, 0]);
  }
});

// The dialog's note on a pair being created appears only after settings preparation.
cases.set("stop-all-batch-creating", async () => {
  const s = await stopAllScenario(1);
  const prepared = s.hold("prepare"), create = s.hold("create");
  const creating = () => [s.states()[0], s.harness.batchControl.creating];
  s.callbacks.onStartBatch();
  await until(() => s.prepared.length === 1, "its settings are being prepared");
  assert.deepEqual(creating(), ["submitting", false]);
  prepared();
  await until(() => s.created.length === 1, "its task is being created");
  assert.deepEqual(creating(), ["submitting", true]);
  create();
  await s.settle();
  assert.deepEqual(creating(), ["created", false]);
});

// A start already sent has no session to count, and is not abandoned.
cases.set("stop-all-start-sent", async () => {
  const s = await stopAllScenario(0);
  const { harness, callbacks } = s;
  const { startPlan } = harness;
  const reply = deferred();
  let sent = null;
  harness.startPlan = (...values) => { sent = values; return reply.promise; };
  callbacks.onEdit("source", "C:\\one");
  callbacks.onEdit("target", "D:\\one");
  callbacks.onStartPlan();
  await until(() => sent !== null, "the start is sent");
  const { startUnanswered, stoppableCount, taskCanStop } = await import(pathToFileURL(join(process.argv[2], "task_status.js")).href);
  const task = harness.probe.task(TASK_A);
  assert.deepEqual([startUnanswered(task), taskCanStop(task), stoppableCount([task])], [true, false, 0]);
  reply.resolve(await startPlan(...sent));
  await s.settle();
  assert.deepEqual([startUnanswered(task), taskCanStop(task)], [false, true], "its session is counted once the page knows it");
});

// Pause all refused before it is sent is answered at once; a dialog that cannot open sends nothing.
cases.set("stop-all-not-sent", async () => {
  const s = await stopAllScenario(1);
  s.callbacks.onStartBatch();
  await until(() => s.harness.drains.length === 1, "the pair's task is listed");
  const { controlAllTasks } = s.harness;
  s.harness.controlAllTasks = () => { throw new Error("closed"); };
  s.stop();
  assert.equal(s.says()[0], "Pause all did not run. Nothing was stopped. Close this, then select Stop all again in a moment.");
  s.harness.confirmations.at(-1).onCancel();
  s.harness.controlAllTasks = controlAllTasks;
  const push = s.harness.confirmations.push;
  s.harness.confirmations.push = () => { throw new Error("no dialog"); };
  s.railCallbacks.onStopAll(() => null);
  s.harness.confirmations.push = push;
  await s.settle();
  assert.deepEqual([s.sent(), s.notice()], [[], "Stop all did not run. Try again in a moment."]);
});

// Why a start was refused ends with the task's next Close or session.
for (const end of ["close", "session"]) {
  cases.set(`replace-refusal-ends-${end}`, async () => {
    const scenario = await replaceScenario();
    const { harness, task, sent } = scenario;
    await scenario.retry();
    sent[0].reject(refusal("planning_refused"));
    await turns();
    assert.equal(wording(task.causes.startMessage), FOLDERS);
    if (end === "close") {
      harness.closeTask = () => new Promise(() => {});
      harness.railCallbacks.onClose(TASK_A);
      await turns();
    } else {
      const publish = await holdList(harness);
      await publish([{ ...scenario.listed[1], session_id: "e".repeat(32) }, newer]);
    }
    assert.equal(harness.probe.task(TASK_A), task);
    assert.equal(task.causes.startMessage, null);
  });
}

// The old task stays while the host keeps it, and says why on the new one.
for (const [kept, says] of [
  ["audit-degraded", /^History recording degraded: the previous attempt stays in the task list/],
  ["close-failed", /^The previous task could not be closed\. Select Close on it to try again\.$/],
]) {
  cases.set(`replace-kept-${kept}`, async () => {
    const scenario = await replaceScenario({ snapshot: { ...editablePlan, plan_again: frozenPlan.plan_again } });
    const { harness, task, sent, receipt } = scenario;
    await scenario.retry();
    scenario.replaceOnHost(kept);
    sent[0].resolve(receipt);
    await until(() => harness.task.id === REPLACED_BY, "the new task opens");
    await turns();
    assert.deepEqual(scenario.rail(), [observer.task_id, TASK_A, REPLACED_BY, TASK_B]);
    const { label } = harness.task;
    assert.notEqual(label, task.label, "two listed tasks have two labels");
    assert.match(wording(harness.railViews.get(REPLACED_BY).keptNotice), says);
    assert.equal(scenario.view().keptNotice, null);
    // Only the task the host could not close says so itself, naming the Close it has.
    assert.equal(harness.railViews.get(REPLACED_BY).unclosedNotice, null);
    assert.deepEqual([wording(scenario.view().unclosedNotice), scenario.view().closeBlockReason], [kept === "close-failed"
      ? "This task was replaced but could not be closed. Select Close to try again." : null, null]);
    if (kept === "close-failed") {
      const { closeTask } = harness, reply = deferred();
      harness.closeTask = () => reply.promise;
      harness.railCallbacks.onClose(TASK_A);
      await turns();
      assert.notEqual(scenario.view().closeBlockReason, null);
      assert.equal(scenario.view().unclosedNotice, scenario.view().closeBlockReason, "no text directs to a Close that waits");
      reply.reject(new Error("refused"));
      await until(() => scenario.view().closeBlockReason === null, "the Close is refused");
      assert.equal(wording(scenario.view().unclosedNotice),
        "This task was replaced but could not be closed. Select Retry close to try again.");
      harness.closeTask = closeTask;
    }
    // Plan again stays only when the host kept the task for its audit.
    harness.probe.select(TASK_A);
    await turns();
    assert.deepEqual([scenario.view().replaced, scenario.view().canRetry, scenario.view().canEditSetup, scenario.view().canPlanAgain],
      [true, false, false, kept === "audit-degraded"]);
    await scenario.retry();
    scenario.page.onEditSetup(task, button());
    await turns();
    assert.deepEqual([sent.length, harness.draft], [1, null]);
    harness.probe.select(REPLACED_BY);
    scenario.listed.splice(1, 1);
    if (kept === "audit-degraded") {
      harness.closeTask = async () => ({ task_id: TASK_A, session_id: null, disposition: "closed" });
      harness.railCallbacks.onClose(TASK_A);
    } else await (await holdList(harness))(scenario.listed.slice(1));
    await until(() => harness.probe.task(TASK_A) === undefined, "the old task closes, or a list no longer names it");
    await turns();
    assert.equal(harness.railViews.get(REPLACED_BY).keptNotice, null, "the note ends with it");
    assert.equal(harness.probe.task(REPLACED_BY).label, label, "and the new task keeps the label the user knows");
  });
}

// Before it is sent, the draft's folder check can be canceled, and leaving cancels it.
for (const how of ["cancel", "back", "settings", "sent"]) {
  cases.set(`draft-check-${how}`, async () => {
    const scenario = await replaceScenario();
    const { harness, task, sent } = scenario;
    const form = await scenario.draft();
    harness.callbacks.onEdit("source", "C:\\typed");
    const check = deferred();
    harness.admitLocation = () => check.promise;
    harness.callbacks.onStartPlan(button());
    await turns();
    assert.deepEqual([form.attempt.dispatched, sent.length], [false, 0]);
    if (how === "sent") {
      check.resolve(choice("source", "9", "C:\\typed"));
      await until(() => sent.length === 1, "the draft is sent");
      harness.callbacks.onCancelCheck();
      assert.equal(form.attempt.dispatched, true, "nothing sent is canceled");
      harness.callbacks.onCloseDraft();
      assert.notEqual(task.attempts.start.form.attempt, null);
      assert.equal(task.causes.startMessage, null);
      return;
    }
    if (how === "cancel") harness.callbacks.onCancelCheck();
    else if (how === "back") harness.callbacks.onCloseDraft();
    else harness.railCallbacks.onSettings();
    assert.equal(wording(how === "cancel" ? form.actionMessage : task.causes.startMessage),
      "Folder check canceled. Nothing was started.");
    assert.equal(form.attempt, null);
    check.resolve(choice("source", "9", "C:\\typed"));
    await turns(40);
    assert.deepEqual([sent.length, harness.calls.some(([name]) => name === "prepare")], [0, false]);
    if (how === "cancel") {
      assert.equal(harness.draft.form, form);
      harness.callbacks.onStartPlan(button());
      await until(() => sent.length === 1, "the draft starts after all");
    }
  });
}
const scenario = process.argv[3];
if (scenario === "--list") {
  console.log(JSON.stringify([...cases.keys()]));
  process.exit(0);
}
assert.ok(cases.has(scenario), `unknown Setup app scenario: ${scenario}`);
await cases.get(scenario)();
await turns();
console.log("ok");
