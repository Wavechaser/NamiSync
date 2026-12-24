import assert from "node:assert/strict";
import { assetModules, reviewProbeAssets } from "./asset_modules.mjs";
import { installTaskShell, walk } from "./task_shell_dom.mjs";
import { taskShellBridgeSource } from "./task_shell_bridge.mjs";
import { liveSnapshot, taskFixture, taskWith, terminalSnapshot } from "./task_fixture.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";
import { observedRail, pageSnapshots, taskProbe, turns } from "./task_probe.mjs";

const { app } = installTaskShell();
const pageSnapshot = pageSnapshots();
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
assert.ok(["rail", "app", "stop"].includes(process.argv[3]), "a bulk scenario is required");
if (process.argv[3] === "rail") {
  const modules = await assetModules(process.argv[2], overrides);
  const { createTaskRail } = await modules.load("rail.js");
{
  // Pause all and Resume all: enablement comes from live capabilities, one
  // request at a time, and the result stays readable in the header notice.
  const bulkCalls = [];
  const bulkRail = createTaskRail({ ...Object.fromEntries(
    ["onCreate", "onSelect", "onClose", "onRetryUpdates", "onHistory", "onSettings"].map(name => [name, () => {}])),
  onPauseAll: () => bulkCalls.push("pause"), onResumeAll: () => bulkCalls.push("resume"),
  onStopAll: (returnFocus) => bulkCalls.push(["stop", returnFocus]) });
  const header = walk(bulkRail.element).find(element => element.classList.values.has("nami-task-rail__header"));
  const [pauseAll, resumeAll, stopAll] = walk(header).filter(element => element.classList.values.has("nami-task-rail__bulk"));
  const notice = walk(header).find(element => element.classList.values.has("nami-task-rail__notice"));
  assert.equal(notice.role, "status", "bulk results are announced");
  assert.deepEqual([pauseAll.ariaLabel, pauseAll.title, resumeAll.ariaLabel, resumeAll.title],
    ["Pause all", "Pause all", "Resume all", "Resume all"]);
  assert.deepEqual([stopAll.ariaLabel, stopAll.title], ["Stop all", "Stop all"]);
  assert.equal(pauseAll.classList.values.has("nami-button"), false, "bulk buttons stay distinct from New task");
  const session = "6".repeat(32);
  const live = (patch, label = "Bulk") => taskFixture({ taskId: `task-${label}`, label, sessionId: session,
    sessionKind: "sync-execution", sessionState: "active", executionExists: true, error: null,
    snapshot: pageSnapshot(`task-${label}`, session, patch) });
  const renderBulk = (tasks, bulk = null) => bulkRail.render(tasks, null, null, "task", bulk);
  renderBulk([]);
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [true, true], "an empty rail enables nothing");
  // Model focus only for the header buttons so the handoff can be observed.
  const createTask = walk(header).find(element => element.ariaLabel === "New task");
  for (const button of [pauseAll, resumeAll, stopAll, createTask]) button.focus = () => { document.activeElement = button; };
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
  // The page's own batch enables them with no session at all, or beside others.
  const batchBulk = (tasks, batch, views) => bulkRail.render(tasks, null, null, "task", null, views, null, batch);
  const blank = taskFixture({ taskId: "task-Bulk", label: "Bulk", sessionId: null, sessionKind: null, sessionState: null,
    executionExists: false, error: null, snapshot: null });
  batchBulk([blank], { pause: true, resume: false });
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [false, true], "a running batch can be paused");
  batchBulk([blank], { pause: false, resume: true },
    new Map([["task-Bulk", { batchState: "queued", batchPaused: cause("batch_paused", { resume: true }) }]]));
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [true, false], "a halted batch can be resumed");
  assert.deepEqual([cardTexts().includes("New task"), cardTexts().includes("Batch paused. Use Resume all to continue it.")], [true, true],
    "its task's card says so");
  batchBulk([live({ lifecycle_state: "running", can_pause: true })], { pause: false, resume: true });
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [false, false]);
  batchBulk([blank], { pause: false, resume: false });
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled], [true, true]);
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
  // Stop all is offered while a task can stop, and only while no request runs.
  for (const [lifecycle, offered] of [["pending", true], ["running", true], ["pausing", true], ["paused", true], ["canceling", false]]) {
    renderBulk([live({ lifecycle_state: lifecycle, can_stop: lifecycle !== "canceling" })]);
    assert.equal(stopAll.disabled, !offered, lifecycle);
  }
  renderBulk(both, { action: "resume", running: true, recovery: null, message: null });
  assert.equal(stopAll.disabled, true, "Stop all waits for the request in flight");
  // Its dialog asks where the focus goes as it closes: Stop all, else the first header button that can hold it.
  renderBulk(both);
  stopAll.click();
  const [, returnFocus] = bulkCalls.at(-1);
  assert.equal(returnFocus(), stopAll);
  renderBulk(both, { action: "pause", running: true, recovery: null, message: null });
  assert.equal(returnFocus(), pauseAll, "Pause all in flight, which offers its Check there");
  renderBulk([]);
  assert.equal(returnFocus(), createTask);
  // Its own cancel in flight: the button keeps the focus and then checks the outcome.
  stopAll.focus();
  const cancel = { action: "cancel", running: true, recovery: null, message: null };
  renderBulk(both, cancel);
  assert.deepEqual([stopAll.disabled, stopAll.ariaDisabled, pauseAll.disabled, resumeAll.disabled, notice.textContent],
    [false, "true", true, true, "Requesting cancel…"]);
  cancel.recovery = { canCheck: true, checking: false, message: cause("outcome_pending") };
  renderBulk(both, cancel);
  assert.deepEqual([stopAll.ariaDisabled, stopAll.ariaLabel], [null, "Check Stop all outcome"]);
  // A key held down is one press: the focus moves between these buttons meanwhile.
  const actions = walk(header).find((element) => element.classList.values.has("nami-task-rail__actions"));
  for (const [key, repeat, ignored] of [["Enter", true, true], [" ", true, true], ["Enter", false, false], ["Tab", true, false]]) {
    let prevented = false;
    for (const callback of actions.listeners.get("keydown")) callback({ key, repeat, preventDefault() { prevented = true; } });
    assert.equal(prevented, ignored, `${key} ${repeat}`);
  }
  delete document.activeElement;
}
} else if (process.argv[3] === "app") {
  const calls = [], bulkControls = [];
  globalThis.probe = taskProbe();
  globalThis.taskHarness = {
    listTasks: () => Promise.resolve({tasks: ["1", "2"].map((digit) => ({task_id: "task-"+digit.repeat(32), session_id: null, session_state: null, session_released: false, task_kind: null, request_id: null, plan_request_id: null, session_kind: null}))}),
    readSetup: () => Promise.resolve({snapshot: {setup_state:"default", task_kind:null,source:null,target:null,root:null,options:{filters:[],deletion_policy:"trash",trash_on_update:false,preservation:{preserve_ads:false,preserve_created:true,preserve_acl:false},propagate_source_casing:false,verify_after_execute:false},plan_again:null,can_edit:false},recents:{sources:[],targets:[],pairs:[]}}),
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
    "rail.js": observedRail(railModules),
    "panels.js": 'export const createWorkPanel = () => ({element: new HTMLElement("div"),setupSelector:{hidden:true},render(){},renderSettings(){}});',
    "view_selector.js": 'export const createViewSelector = () => ({element: new HTMLElement("div"),render(){}});',
    "readiness.js": 'export const installReadinessReceiver = () => ({revision: () => 0,whenReceivedAfter: () => Promise.resolve("0".repeat(32))});',
    "appearance.js": 'export const installAppearanceReceiver = () => ({});',
    "theme.js": 'export const installCombobox = () => ({}); export const installThemeCombobox = (root) => root; export const installThemeSelector = () => ({invalidate(){},refresh(){return Promise.resolve();},open(){}});',
    "settings.js": 'export const installSetupDefaults = () => ({open(){}});',
    "history.js": 'export const createHistoryPage = () => ({element: new HTMLElement("section"), enter(){}, tasksChanged(){}});',
    "data.js": 'export const DATA_CONFIRMATIONS = {}; export const createDataPage = (commands) => { commands(() => {}, {}); return {element: new HTMLElement("section"), enter(){}}; };',
    "data_commands.js": 'export const createDataCommands = (deps) => { globalThis.dataDeps = deps; return {}; };',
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
  assert.equal(appNotice.textContent, "Pause all could not be confirmed. Check the task statuses.",
    "no session could be paused, so Pause all is not named");
  press(appResumeAll);
  await turns();
  bulkControls.at(-1).reject(new Error("bridge_busy"));
  await turns();
  assert.equal(appNotice.textContent, "Resume all did not run. Try again in a moment.");

  // Each task is told whether Resume all can release it, not whether it can release any.
  const { observeSession, observeDrain } = await modules.load("task_record.js");
  const [paused, pausing] = ["1", "2"].map((digit) => probe.task("task-"+digit.repeat(32)));
  for (const [task, state] of [[paused, "paused"], [pausing, "pausing"]]) {
    const session = task.id.slice(-32);
    observeSession(task, { session_id: session, session_state: "active", session_released: false, task_kind: "sync-plan",
      request_id: null, plan_request_id: null, session_kind: "sync-execution" });
    observeDrain(task, session, { ...liveSnapshot(session, state), task_id: task.id });
  }
  const released = () => [paused, pausing].map((task) => probe.views.get(task.id).bulkResumeAvailable);
  press(appResumeAll);
  await turns();
  assert.deepEqual(released(), [false, false], "a request in flight offers no Resume all");
  bulkControls.at(-1).reject(new Error("bridge_busy"));
  await turns();
  assert.deepEqual(released(), [true, false]);
  // The notice names the button only while it can be used.
  press(appResumeAll);
  await turns();
  bulkControls.at(-1).reject(new OutcomeUnavailableErrorType(null, false));
  await turns();
  assert.equal(appNotice.textContent,
    "Resume all could not be confirmed. Check the task statuses, then use Resume all again if needed.");
  observeDrain(paused, "1".repeat(32), { ...liveSnapshot("1".repeat(32), "running"), task_id: paused.id });
  probe.select(paused.id);
  assert.equal(appResumeAll.disabled, true);
  assert.equal(appNotice.textContent, "Resume all could not be confirmed. Check the task statuses.");

  // The Data page names a task as its card does, an earlier run's finding included.
  const [execution, scan] = ["1".repeat(32), "3".repeat(32)];
  const ended = terminalSnapshot(paused.id, execution, 3);
  observeDrain(paused, execution, { ...ended, session_state: "failed", lifecycle_state: "failed",
    terminal_result: { ...ended.terminal_result, headline: "failed", filesystem: "failed", integrity: "not-run" } });
  observeSession(paused, { session_id: scan, session_state: "active", session_released: false, task_kind: "sync-plan",
    request_id: null, plan_request_id: null, session_kind: "inventory", execution_session_id: execution });
  observeDrain(paused, scan, terminalSnapshot(paused.id, scan, 3));
  assert.equal(globalThis.dataDeps.taskName(paused.id), `${paused.label}: Execution failed`);
}
} else {
  // Stop all through the real app, rail, causes and dialog. Four scans: two paused, one
  // waiting and one whose first snapshot has not come.
  const { ElementFake } = await import("./task_shell_dom.mjs");
  Object.assign(ElementFake.prototype, {
    showModal() { this.open = true; }, close() { this.open = false; }, getAnimations: () => [],
    focus() { document.activeElement = this; }, contains(value) { return walk(this).includes(value); },
    matches: () => false,
  });
  Object.defineProperty(ElementFake.prototype, "isConnected", { get: () => true });
  Object.assign(document.documentElement.style, { getPropertyPriority: () => "", removeProperty() {} });
  globalThis.requestAnimationFrame = (callback) => { queueMicrotask(callback); };
  globalThis.Element = ElementFake;
  const digits = ["1", "2", "3", "4"];
  const taskId = (digit) => `task-${digit.repeat(32)}`;
  const requests = [], drains = new Map(), listed = new Map(digits.map((digit) => [digit, {
    task_id: taskId(digit), session_id: digit.repeat(32), session_state: "active", session_released: false,
    task_kind: "inventory", session_kind: "inventory", request_id: digit.repeat(32), plan_request_id: null }]));
  globalThis.probe = taskProbe();
  globalThis.taskHarness = {
    listTasks: () => Promise.resolve({ tasks: [...listed.values()].map((value) => ({ ...value })) }),
    readSetup: () => Promise.reject(new Error("unread")),
    startTaskDrain(id, _session, onUpdate, onRefusal) { drains.set(id, { onUpdate, onRefusal }); return () => {}; },
    controlAllTasks(action, onDelayed) {
      return new Promise((resolve, reject) => requests.push({ action, onDelayed, reject,
        resolve: (counts) => resolve({ paused: 0, held: 0, already_pausing: 0, still_running: 0, resumed: 0, canceling: 0, ...counts }) }));
    },
  };
  installCauseHolderCheck(causeCodes());
  const modules = await assetModules(process.argv[2], {
    ...await reviewProbeAssets(process.argv[2], "refreshTasks"),
    "bridge.js": taskShellBridgeSource, "rail.js": observedRail(await assetModules(process.argv[2])),
    "icons.js": overrides["icons.js"],
    "panels.js": 'export const createWorkPanel = () => ({element: new HTMLElement("div"),setupSelector:{hidden:true},render(){},renderSettings(){}});',
    "view_selector.js": 'export const createViewSelector = () => ({element: new HTMLElement("div"),render(){}});',
    "readiness.js": 'export const installReadinessReceiver = () => ({revision: () => 0,whenReceivedAfter: () => Promise.resolve("0".repeat(32))});',
    "appearance.js": 'export const installAppearanceReceiver = () => ({});',
    "theme.js": 'export const installThemeCombobox = (root) => root; export const installThemeSelector = () => ({refresh(){return Promise.resolve();},open(){}});',
    "settings.js": 'export const installSetupDefaults = () => ({open(){}});',
    "history.js": 'export const createHistoryPage = () => ({element: new HTMLElement("section"), enter(){}, tasksChanged(){}});',
    "data.js": 'export const DATA_CONFIRMATIONS = {}; export const createDataPage = () => ({element: new HTMLElement("section"), enter(){}});',
    "data_commands.js": 'export const createDataCommands = () => ({});',
    "about.js": 'export const installAboutNotices = () => ({element: new HTMLElement("dialog")});',
  });
  const { OutcomeUnavailableError } = await modules.load("bridge.js");
  const { refreshTasks } = (await modules.load("app.js")).reviewProbe;
  await turns(40);
  const send = (digit, value) => drains.get(taskId(digit)).onUpdate(value);
  const show = (digit, state) => send(digit, { ...liveSnapshot(listed.get(digit).session_id, state), task_id: taskId(digit) });
  const end = (digit, state) => {
    const value = terminalSnapshot(taskId(digit), listed.get(digit).session_id, 9);
    send(digit, { ...value, session_state: state, lifecycle_state: state,
      terminal_result: { ...value.terminal_result, headline: state === "canceled" ? "canceled" : "success", canceled: state === "canceled" } });
  };
  const rail = walk(app).find((element) => element.classList.values.has("nami-task-rail"));
  const [pauseAll, resumeAll, stopAll] = walk(rail).filter((element) => element.classList.values.has("nami-task-rail__bulk"));
  const notice = () => walk(rail).find((element) => element.classList.values.has("nami-task-rail__notice")).textContent;
  const titles = () => walk(rail).filter((element) => element.classList.values.has("nami-task-card__title")).map((element) => element.textContent);
  const dialog = document.body.children.find((element) => element.id === "stop-all-confirmation");
  const part = (name) => walk(dialog).find((element) => element.id === `stop-all-confirmation-${name}`);
  const dismiss = walk(dialog).find((element) => "cancelExecution" in element.dataset);
  const confirm = walk(dialog).find((element) => "confirmExecution" in element.dataset);
  // Press a listener directly, so a guard is tested even where the button is disabled.
  const press = (button) => { for (const callback of button.listeners.get("click")) callback(); };
  const says = () => [dialog.open === true, part("count").textContent, confirm.disabled, dismiss.textContent];
  const sent = () => requests.map(({ action }) => action);
  const settled = () => turns(60);
  // Presses Stop all; counts: Pause all's answer, or null to leave it in flight.
  async function open(counts = { paused: 2 }) {
    requests.length = 0;
    press(stopAll);
    // Open, in the same turn as the click and before any answer.
    assert.deepEqual([says(), sent()], [[true, "Pausing all tasks…", true, "Keep paused"], ["pause"]]);
    assert.equal(document.activeElement, dismiss);
    if (counts === null) return;
    requests[0].resolve(counts);
    await settled();
  }
  async function closed() {
    await settled();
    assert.equal(dialog.open, false);
  }

  assert.equal(part("consequence").textContent, "Stopped tasks are canceled and keep the changes they already made. "
    + "If you do not stop them, what is paused stays paused until you resume it, and the rest goes on.");
  assert.equal(part("count").role, "status", "a changed count is announced");
  show("1", "paused");
  show("2", "held");
  show("3", "pending");
  assert.equal(stopAll.disabled, false);

  // Dismissed at each stage, by its button or Escape, it sends no cancel.
  const escape = () => { for (const callback of dialog.listeners.get("cancel")) callback({ preventDefault() {} }); };
  for (const leave of [() => press(dismiss), escape]) {
    await open(null);
    press(confirm);
    assert.equal(dialog.open, true, "it cannot be confirmed before Pause all answers");
    leave();
    await closed();
    assert.equal(stopAll.disabled, true, "Pause all is still in flight");
    assert.equal(document.activeElement, pauseAll, "the focus goes to the button that will offer its Check");
    press(stopAll);
    await settled();
    assert.deepEqual([dialog.open, sent()], [false, ["pause"]], "Stop all does nothing meanwhile");
    requests[0].resolve({ paused: 1, held: 1 });
    await settled();
    assert.deepEqual([dialog.open, sent(), notice()], [false, ["pause"], "Paused 1, held 1."], "a late answer opens and cancels nothing");
    await open();
    assert.deepEqual(says(), [true, "4 tasks can be stopped.", false, "Keep paused"]);
    leave();
    await closed();
    assert.deepEqual([sent(), document.activeElement === stopAll], [["pause"], true]);
  }

  // Pause all delayed, unconfirmed or refused: no confirm, and what to do instead.
  const checkable = (code) => ({ canCheck: true, checking: false, message: cause(code), check: () => Promise.resolve() });
  const NOT_YET = "Pause all has not answered yet. Nothing was stopped. ";
  await open(null);
  for (const [recovery, text] of [
    [checkable("outcome_delayed"), "Wait, or close this and select Check Pause all outcome."],
    [{ ...checkable("outcome_checking"), checking: true }, "Wait for its answer."],
    [checkable("outcome_unavailable"), "Close this, then select Check Pause all outcome."],
    [checkable("outcome_pending"), "Close this, then select Check Pause all outcome."],
  ]) {
    requests[0].onDelayed(recovery);
    assert.deepEqual(says(), [true, NOT_YET + text, true, "Close"]);
    press(confirm);
  }
  assert.equal(dialog.open, true);
  requests[0].reject(new OutcomeUnavailableError(null, false));
  await settled();
  const UNCONFIRMED = "Pause all could not be confirmed. Nothing was stopped. Close this and check the task statuses, then select Stop all again.";
  assert.deepEqual(says(), [true, UNCONFIRMED, true, "Close"]);
  press(confirm);
  press(dismiss);
  await closed();
  await open(null);
  requests[0].reject(new Error("bridge_busy"));
  await settled();
  assert.deepEqual(says(), [true, "Pause all did not run. Nothing was stopped. Close this, then select Stop all again in a moment.", true, "Close"]);
  press(confirm);
  press(dismiss);
  await closed();
  assert.deepEqual([sent(), notice()], [["pause"], "Pause all did not run. Try again in a moment."]);
  // An answer that comes while the dialog still waits is Pause all's answer like any other.
  await open(null);
  requests[0].onDelayed(checkable("outcome_delayed"));
  requests[0].resolve({ paused: 2 });
  await settled();
  assert.deepEqual(says(), [true, "4 tasks can be stopped.", false, "Keep paused"]);

  // Asked again while its dialog is open, it changes nothing.
  press(stopAll);
  assert.deepEqual([says(), sent()], [[true, "4 tasks can be stopped.", false, "Keep paused"], ["pause"]]);

  // The count follows the tasks while it is open: one that ends by itself, one that
  // appears; one whose updates stopped still counts, for the host cancels it too.
  end("4", "completed");
  assert.equal(says()[1], "3 tasks can be stopped.");
  drains.get(taskId("1")).onRefusal(new Error("stopped"));
  assert.equal(says()[1], "3 tasks can be stopped.");
  end("3", "completed");
  assert.equal(says()[1], "2 tasks can be stopped.");
  show("2", "canceling");
  assert.equal(says()[1], "1 task can be stopped.");
  confirm.focus();
  end("1", "completed");
  assert.deepEqual(says(), [true, "Nothing is left to stop.", true, "Close"]);
  assert.equal(document.activeElement, dismiss, "a confirm that is withdrawn passes its focus on");
  press(confirm);
  assert.deepEqual([dialog.open, sent()], [true, ["pause"]]);
  // Its tasks scan again.
  for (const [digit, session] of [["1", "a"], ["2", "b"], ["3", "c"]]) listed.get(digit).session_id = session.repeat(32);
  await refreshTasks();
  assert.deepEqual(says(), [true, "3 tasks can be stopped.", false, "Keep paused"], "sessions not seen yet are counted");
  press(dismiss);
  await closed();

  // Confirmed: one cancel, however often it is pressed, for hidden tasks too.
  probe.select(taskId("4"));
  await settled();
  walk(rail).find((element) => element.dataset.filter === "finished").click();
  const hidden = walk(rail).find((element) => element.classList.values.has("nami-task-rail__hidden"));
  assert.match(hidden.textContent, /^[23] tasks hidden by the filter\.$/);
  const before = titles();
  for (const [canceling, expected] of [[3, "Cancel requested for 3 tasks."], [1, "Cancel requested for 1 task."], [0, "Nothing was left to stop."]]) {
    await open();
    assert.equal(says()[1], "3 tasks can be stopped.");
    press(confirm);
    press(confirm);
    press(dismiss);
    assert.deepEqual([sent(), notice()], [["pause", "cancel"], "Requesting cancel…"]);
    await closed();
    assert.equal(document.activeElement, stopAll);
    press(stopAll);
    press(pauseAll);
    press(resumeAll);
    requests[1].resolve({ canceling });
    await settled();
    assert.deepEqual([sent(), notice(), dialog.open], [["pause", "cancel"], expected, false]);
    // The answer says only what was asked: no card says canceled, nor canceling.
    assert.deepEqual(titles(), before);
  }
  // Refused, or lost: what the notice says, and the button checks the original request.
  for (const [error, expected] of [
    [new Error("bridge_busy"), "Stop all did not run. Try again in a moment."],
    [new OutcomeUnavailableError(null, false), "Stop all could not be confirmed. Check the task statuses, then use Stop all again if needed."],
  ]) {
    await open();
    press(confirm);
    await closed();
    let checks = 0;
    requests[1].onDelayed({ ...checkable("outcome_unavailable"), check: () => { checks += 1; return Promise.resolve(); } });
    assert.equal(stopAll.ariaLabel, "Check Stop all outcome");
    press(stopAll);
    assert.deepEqual([checks, sent(), dialog.open], [1, ["pause", "cancel"], false]);
    requests[1].reject(error);
    await settled();
    assert.equal(notice(), expected);
  }

  // Each card reads Canceling and Canceled from its own snapshots; one that finished
  // before the cancel landed keeps its result.
  for (const digit of ["1", "2", "3"]) show(digit, "held");
  await open();
  press(confirm);
  await closed();
  end("2", "completed");
  requests[1].resolve({ canceling: 2 });
  await settled();
  assert.equal(notice(), "Cancel requested for 2 tasks.");
  const cards = (digit) => titles().at(-1 - digits.indexOf(digit));
  assert.deepEqual(["1", "2", "3"].map(cards), ["Paused, not started", "Inventory scan completed", "Paused, not started"]);
  for (const digit of ["1", "3"]) show(digit, "canceling");
  assert.deepEqual(["1", "3"].map(cards), ["Canceling inventory scan", "Canceling inventory scan"]);
  for (const digit of ["1", "3"]) end(digit, "canceled");
  assert.deepEqual(["1", "2", "3"].map(cards), ["Inventory scan canceled", "Inventory scan completed", "Inventory scan canceled"]);
  assert.equal(stopAll.disabled, true, "nothing is left to stop");

  // Scans that cannot pause: nothing is kept paused, so the dismissal does not say so.
  let round = 0;
  const again = async (state, fields = {}) => {
    round += 1;
    for (const digit of ["1", "2"]) {
      const id = listed.get(digit).session_id = `${digit}${round}`.repeat(16);
      await refreshTasks();
      send(digit, { ...liveSnapshot(id, state, fields), task_id: taskId(digit) });
    }
  };
  await again("running", { can_pause: false });
  await open({ still_running: 2 });
  assert.deepEqual([says(), notice()], [[true, "2 tasks can be stopped.", false, "Close"], "2 cannot pause and keep running."]);
  const work = taskId("3"), sentStart = { pending: true, submissionStarted: true };
  const notes = () => part("notes").children.map((line) => line.textContent);
  assert.deepEqual(notes(), []);
  probe.task(work).attempts.inventoryAction = sentStart;
  show("1", "paused");
  assert.deepEqual([says()[3], notes()], ["Keep paused", ["A task still starting is not counted. If it starts after the stop, use its own Cancel."]],
    "one paused earlier is kept so, and a start sent is named");
  probe.task(work).attempts.inventoryAction = null;
  press(dismiss);
  await closed();
  // Pause all counted some whose own snapshots still say otherwise.
  await again("running");
  await open({ paused: 2 });
  assert.equal(says()[3], "Keep paused");
  press(dismiss);
  await closed();
  // With nothing left to stop, no text names Stop all.
  for (const [error, dialogSays, noticeSays] of [
    [new Error("bridge_busy"), "Pause all did not run. Nothing was stopped. Close this.", "Stop all did not run."],
    [new OutcomeUnavailableError(null, false), "Pause all could not be confirmed. Nothing was stopped. Close this and check the task statuses.",
      "Stop all could not be confirmed. Check the task statuses."],
  ]) {
    await again("running");
    await open(null);
    for (const digit of ["1", "2"]) end(digit, "completed");
    requests[0].reject(error);
    await settled();
    assert.equal(says()[1], dialogSays);
    press(dismiss);
    await closed();
    await again("running");
    await open();
    press(confirm);
    for (const digit of ["1", "2"]) end(digit, "completed");
    requests[1].reject(error);
    await closed();
    assert.equal(notice(), noticeSays);
  }
}
console.log("ok");
