import assert from "node:assert/strict";
import { assetModules } from "./asset_modules.mjs";
import { ElementFake } from "./task_shell_dom.mjs";
import { taskShellBridgeSource } from "./task_shell_bridge.mjs";
import { taskFixture, taskWith } from "./task_fixture.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";
globalThis.HTMLElement = ElementFake;
globalThis.HTMLSelectElement = ElementFake;
const app = new ElementFake("main");
const status = new ElementFake("p", "Starting...");
// index.html marks the status line while the page starts.
status.dataset = { state: "starting" };
const theme = new ElementFake("div");
const settings = new ElementFake("div");
const themeOptions = new ElementFake("div");
const body = new ElementFake("body");
globalThis.document = {
  documentElement: new ElementFake("html"),
  body,
  createElement(tagName) { return new ElementFake(tagName); },
  querySelector(selector) {
    return selector === "#app" ? app
      : selector === "#host-status" ? status
        : selector === "#settings-view" ? settings
          : selector === "#theme-options" ? themeOptions : theme;
  },
};

const windowListeners = new Map();
globalThis.window = {
  chrome: { webview: {} },
  addEventListener(name, callback) {
    const callbacks = windowListeners.get(name) ?? [];
    callbacks.push(callback);
    windowListeners.set(name, callbacks);
  },
};

const snapshotRevisions = new Map();
const pageSnapshot = (taskId, sessionId, facts = {}) => {
  const key = `${taskId}:${sessionId}`;
  const revision = (snapshotRevisions.get(key) ?? 0) + 1;
  snapshotRevisions.set(key, revision);
  const live = (facts.session_state ?? "active") === "active";
  // Capabilities follow the server matrix for the named lifecycle: a session
  // that left pending has run; this running kind cannot pause unless told.
  const lifecycle = live ? facts.lifecycle_state ?? "pending" : facts.session_state;
  const capabilities = !live || lifecycle === "pending" ? {}
    : ["paused", "interrupted"].includes(lifecycle) ? { session_progress: "continuation", can_resume: true }
      : lifecycle === "canceling" ? { session_progress: "continuation", can_stop: false }
        : { session_progress: "continuation" };
  return {
    wire_version: 7, task_id: taskId, session_id: sessionId, revision,
    session_state: "active", lifecycle_state: lifecycle, phase: null,
    progress_inconsistent: false, live_audit_degraded: false, active_item: null, last_settled_operation_id: null,
    last_settled_integrity_item_id: null,
    presentation: { item_percent: null,
      items_done: null, items_total: null, throughput_bytes_per_second: null,
      eta_seconds: null, value: 0, determinate: false, indeterminate: true },
    gap_first_missed_seq: null, terminal_result: null, started_at: null, ended_at: null,
    session_progress: live ? "none" : null, can_pause: false, can_resume: false, can_stop: live,
    ...capabilities,
    ...facts,
  };
};
function walk(root) { return [root, ...root.children.flatMap(walk)]; }
async function turns(count = 12) { for (let index = 0; index < count; index += 1) await Promise.resolve(); }
const real = await assetModules(process.argv[2]);
const { taskStatusDigest } = await real.load("task_status.js");
const { cause, causeCodes } = await real.load("causes.js");
const renderSource = 'export const renderText = (element, text) => { element.textContent = text; }; export const renderFilesystemText = (element, text) => { element.textContent = text; };'
  // The rail paints its bar with the real painter.
  + `export { paintProgress } from ${JSON.stringify(real.url("render.js"))};`;
const overrides = {
  "render.js": renderSource,
  "icons.js": 'export const createIcon = (document) => document.createElement("svg");',
  "task_status.js": `export * from ${JSON.stringify(real.url("task_status.js"))};`,
};
assert.ok(["rail", "app"].includes(process.argv[3]), "a bulk scenario is required");
if (process.argv[3] === "rail") {
  const modules = await assetModules(process.argv[2], overrides);
  const { createTaskRail } = await modules.load("rail.js");
{
  // Pause all and Resume all: enablement comes from live capabilities, one
  // request at a time, and the result stays readable in the header notice.
  const bulkCalls = [];
  const bulkRail = createTaskRail({ ...Object.fromEntries(
    ["onCreate", "onSelect", "onClose", "onRetryUpdates", "onSettings"].map(name => [name, () => {}])),
  onPauseAll: () => bulkCalls.push("pause"), onResumeAll: () => bulkCalls.push("resume") });
  const header = walk(bulkRail.element).find(element => element.classList.values.has("nami-task-rail__header"));
  const [pauseAll, resumeAll] = walk(header).filter(element => element.classList.values.has("nami-task-rail__bulk"));
  const notice = walk(header).find(element => element.classList.values.has("nami-task-rail__notice"));
  assert.equal(notice.role, "status", "bulk results are announced");
  assert.deepEqual([pauseAll.ariaLabel, pauseAll.title, resumeAll.ariaLabel, resumeAll.title],
    ["Pause all", "Pause all", "Resume all", "Resume all"]);
  assert.equal(pauseAll.classList.values.has("nami-button"), false, "bulk buttons stay distinct from New task");
  const session = "6".repeat(32);
  const live = (patch, label = "Bulk") => taskFixture({ taskId: `task-${label}`, label, sessionId: session,
    sessionKind: "sync-execution", sessionState: "active", executionExists: true, error: null,
    snapshot: pageSnapshot(`task-${label}`, session, patch) });
  const renderBulk = (tasks, bulk = null) => bulkRail.render(tasks, null, null, false, bulk);
  renderBulk([]);
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [true, true], "an empty rail enables nothing");
  // Model focus only for the header buttons so the handoff can be observed.
  const createTask = walk(header).find(element => element.ariaLabel === "New task");
  for (const button of [pauseAll, resumeAll, createTask]) button.focus = () => { document.activeElement = button; };
  renderBulk([live({})]);
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [false, true], "a queued session can be held");
  const cardTexts = () => walk(walk(bulkRail.element).find(element => element.dataset?.taskLabel === "Bulk"))
    .map(element => element.textContent);
  assert.ok(cardTexts().includes("Waiting to start"), "a queued task reads as waiting, not running");
  for (const sessionKind of ["inventory", "sync-plan"]) {
    const queued = taskWith(live({}), { sessionKind, taskKind: sessionKind === "inventory" ? "inventory" : "sync",
      executionExists: false });
    assert.equal(taskStatusDigest(queued).title, "Waiting to start", `a queued ${sessionKind} does not read as active`);
    assert.equal(taskStatusDigest(queued).progress.indeterminate, false, "a waiting task shows no activity");
  }
  renderBulk([live({ lifecycle_state: "running" })]);
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [true, true],
    "a running kind that cannot pause enables nothing");
  const held = live({ lifecycle_state: "paused", session_progress: "none" });
  renderBulk([held]);
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [true, false]);
  const heldCard = walk(bulkRail.element).find(element => element.dataset?.taskLabel === "Bulk");
  assert.ok(walk(heldCard).some(element => element.textContent === "Paused, not started"),
    "a held task reads as not started in the rail");
  renderBulk([live({ lifecycle_state: "pending", session_progress: "continuation" })]);
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [false, true],
    "a released run waiting to start can be held again");
  assert.ok(!walk(heldCard).some(element => /paused/i.test(element.textContent ?? "")),
    "a resumed task drops its paused label before it runs");
  assert.ok(cardTexts().includes("Waiting to start"), "a resumed task waiting its turn reads as waiting");
  renderBulk([live({ lifecycle_state: "running" })]);
  assert.ok(!cardTexts().includes("Waiting to start"), "a running task does not read as waiting");
  // A released start swallowed by a Gap reads running once recovery reports it.
  renderBulk([live({ lifecycle_state: "running", can_pause: true })]);
  assert.ok(!cardTexts().includes("Waiting to start"), "a recovered start does not read as waiting");
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [false, true]);
  const both = [live({ lifecycle_state: "paused" }, "Paused"), live({ lifecycle_state: "running",
    can_pause: true }, "Running")];
  renderBulk(both);
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [false, false]);
  pauseAll.click();
  assert.deepEqual(bulkCalls, ["pause"]);
  const attempt = { action: "pause", running: true, recovery: null, message: null };
  resumeAll.focus();
  renderBulk(both, attempt);
  assert.equal(document.activeElement, pauseAll, "focus leaves a bulk button that becomes disabled");
  assert.deepEqual([pauseAll.disabled, pauseAll.ariaDisabled, resumeAll.disabled], [false, "true", true],
    "the invoked button keeps focus but reports itself unavailable; the other is disabled");
  assert.equal(notice.textContent, "Pausing all tasks…");
  attempt.recovery = { canCheck: true, checking: false, message: cause("outcome_pending") };
  renderBulk(both, attempt);
  assert.deepEqual([pauseAll.disabled, pauseAll.ariaDisabled, pauseAll.ariaLabel, pauseAll.title],
    [false, null, "Check Pause all outcome", "Check Pause all outcome"]);
  assert.equal(notice.textContent, "Original result is still pending. Select Check outcome to observe the original request.");
  assert.equal(resumeAll.disabled, true, "the other bulk action waits for the pending one");
  attempt.recovery.checking = true;
  renderBulk(both, attempt);
  assert.equal(pauseAll.ariaDisabled, "true", "a check in progress cannot be repeated");
  Object.assign(attempt, { running: false, recovery: null, message: cause("bulk_result", { action: "pause", counts: { paused: 1 } }) });
  renderBulk([], attempt);
  assert.deepEqual([pauseAll.disabled, pauseAll.ariaDisabled, pauseAll.ariaLabel], [true, null, "Pause all"]);
  assert.equal(document.activeElement, createTask, "with both bulk buttons disabled, focus moves to New task");
  assert.equal(notice.textContent, "Paused 1.", "the result stays until the next bulk request");
  delete document.activeElement;
}
} else {
  const calls = [], bulkControls = [];
  globalThis.taskHarness = {
    listTasks: () => Promise.resolve({tasks: [{task_id: "task-"+"1".repeat(32), session_id: null, session_state: null, session_released: false, task_kind: null, request_id: null, plan_request_id: null, session_kind: null}]}),
    readSetup: () => Promise.resolve({snapshot: {setup_state:"default", task_kind:null,source:null,target:null,root:null,options:{filters:[],deletion_policy:"trash",trash_on_update:false,preservation:{preserve_ads:false,preserve_created:true,preserve_acl:false},propagate_source_casing:false,verify_after_execute:false},plan_again:null},recents:{sources:[],targets:[],pairs:[]}}),
    controlAllTasks(action, onDelayed) {
      calls.push(["control-all",action]);
      return new Promise((resolve,reject) => bulkControls.push({resolve,reject}));
    },
  };
  // The app's rail checks that every render's message holders are null or table causes.
  const railModules = await assetModules(process.argv[2], { ...overrides });
  installCauseHolderCheck(causeCodes());
  Object.assign(overrides, {
    "bridge.js": taskShellBridgeSource,
    "rail.js": `import { createTaskRail as createRail } from ${JSON.stringify(railModules.url("rail.js"))};
      export function createTaskRail(callbacks) {
        const rail = createRail(callbacks);
        return { ...rail, render(...args) { globalThis.causeHolderCheck(args); rail.render(...args); } };
      }`,
    "panels.js": 'export const createWorkPanel = () => ({element: new HTMLElement("div"),render(){},renderSettings(){}});',
    "view_selector.js": 'export const createViewSelector = () => ({element: new HTMLElement("div"),render(){}});',
    "readiness.js": 'export const installReadinessReceiver = () => ({revision: () => 0,whenReceivedAfter: () => Promise.resolve("0".repeat(32))});',
    "appearance.js": 'export const installAppearanceReceiver = () => ({});',
    "theme.js": 'export const installThemeCombobox = (root) => root; export const installThemeSelector = () => ({invalidate(){},refresh(){return Promise.resolve();},open(){}});',
    "settings.js": 'export const installSetupDefaults = () => ({open(){}});',
    "about.js": 'export const installAboutNotices = () => ({element: new HTMLElement("dialog")});',
    "execution_confirmation.js": 'export const createExecutionConfirmation = () => ({element:new HTMLElement("dialog"),show(){}});',
  });
  const modules = await assetModules(process.argv[2], overrides);
  const { OutcomeUnavailableError: OutcomeUnavailableErrorType } = await modules.load("bridge.js");
  await modules.load("app.js");
  await turns();
{
  // The app owns one bulk request at a time and turns its counts or failure
  // into a notice that names the next step.
  const appHeader = walk(app).find(element => element.classList.values.has("nami-task-rail__header"));
  const [appPauseAll, appResumeAll] = walk(appHeader)
    .filter(element => element.classList.values.has("nami-task-rail__bulk"));
  const appNotice = walk(appHeader).find(element => element.classList.values.has("nami-task-rail__notice"));
  // Invoke listeners directly so the handler's own guard is tested even if
  // the button state were stale.
  const press = (button) => { for (const callback of button.listeners.get("click")) callback(); };
  const bulkCallCount = () => calls.filter(call => call[0] === "control-all").length;
  for (const [action, button, counts, expected] of [
    ["pause", appPauseAll, {paused: 2, held: 3, already_pausing: 0, still_running: 1},
      "Paused 2, held 3; 1 cannot pause and keeps running."],
    ["pause", appPauseAll, {paused: 0, held: 1, already_pausing: 2, still_running: 2},
      "Held 1; 2 already pausing; 2 cannot pause and keep running."],
    ["pause", appPauseAll, {paused: 0, held: 0, already_pausing: 0, still_running: 0}, "Nothing to pause."],
    ["resume", appResumeAll, {resumed: 4}, "Resumed 4."],
    ["resume", appResumeAll, {resumed: 0}, "Nothing to resume."],
  ]) {
    const before = bulkCallCount();
    press(button);
    await turns();
    assert.equal(bulkCallCount(), before + 1);
    assert.deepEqual(calls.filter(call => call[0] === "control-all").at(-1), ["control-all", action]);
    assert.equal(appPauseAll.disabled || appPauseAll.ariaDisabled === "true", true, "in flight blocks Pause all");
    assert.equal(appResumeAll.disabled || appResumeAll.ariaDisabled === "true", true, "in flight blocks Resume all");
    press(appPauseAll);
    press(appResumeAll);
    await turns();
    assert.equal(bulkCallCount(), before + 1, "a second press cannot submit a duplicate bulk request");
    bulkControls.at(-1).resolve(counts);
    await turns();
    assert.equal(appNotice.textContent, expected);
  }
  press(appPauseAll);
  await turns();
  bulkControls.at(-1).reject(new OutcomeUnavailableErrorType(null, false));
  await turns();
  assert.equal(appNotice.textContent,
    "Pause all could not be confirmed. Check the task statuses, then use Pause all again if needed.");
  press(appResumeAll);
  await turns();
  bulkControls.at(-1).reject(new Error("bridge_busy"));
  await turns();
  assert.equal(appNotice.textContent, "Resume all did not run. Try again in a moment.");
}
}
console.log("ok");
