import assert from "node:assert/strict";
import { assetModules, reviewProbeAssets, settingsStub } from "./asset_modules.mjs";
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
globalThis.Element = HTMLElement;
const overrides = {
  "render.js": `export * from ${JSON.stringify(real.url("render.js"))};`,
  "icons.js": 'export const createIcon = (document) => document.createElement("svg");',
  "task_status.js": `export * from ${JSON.stringify(real.url("task_status.js"))};`,
};
// The header's Actions menu: its trigger, its entries, and whether each can be used.
const byAction = (root, id) => walk(root).find((element) => element.dataset.action === id);
const bulkEntries = (root) => ["pause-all", "resume-all", "stop-all", "close-finished"].map((id) => byAction(root, id));
const usable = (entry) => entry.ariaDisabled !== "true";
const checkButton = (root) => walk(root).find((element) => element.classList.values.has("nami-task-rail__check"));
// Press a control's listeners as if it could be used, so that the handler's own guard is
// tested where the control's state would hide it.
const press = (control) => {
  const shown = control.ariaDisabled;
  control.ariaDisabled = "false";
  for (const callback of control.listeners.get("click")) callback();
  if (control.ariaDisabled === "false") control.ariaDisabled = shown;
};
assert.ok(["rail", "app", "stop"].includes(process.argv[3]), "a bulk scenario is required");
if (process.argv[3] === "rail") {
  const modules = await assetModules(process.argv[2], overrides);
  const { createTaskRail } = await modules.load("rail.js");
{
  // Pause all and Resume all: enablement comes from live capabilities, one
  // request at a time, and the result stays readable in the header notice.
  const bulkCalls = [], creations = [];
  const bulkRail = createTaskRail({ ...Object.fromEntries(
    ["onSelect", "onClose", "onRetryUpdates", "onHistory", "onSettings"].map(name => [name, () => {}])),
  onCreate: () => creations.push("create"),
  onPauseAll: () => bulkCalls.push("pause"), onResumeAll: () => bulkCalls.push("resume"),
  onStopAll: (returnFocus) => bulkCalls.push(["stop", returnFocus]),
  onCloseFinished: (returnFocus) => bulkCalls.push(["close", returnFocus]) });
  const header = walk(bulkRail.element).find(element => element.classList.values.has("nami-task-rail__header"));
  const [pauseAll, resumeAll, stopAll, closeFinished] = bulkEntries(header);
  const trigger = byAction(header, "action-menu"), menu = pauseAll.parentNode, check = checkButton(header);
  const reason = (entry) => entry.children[2].hidden ? null : entry.children[2].textContent;
  const reasons = () => [pauseAll, resumeAll, stopAll, closeFinished].map(reason);
  const notice = walk(header).find(element => element.classList.values.has("nami-task-rail__notice"));
  assert.equal(notice.role, "status", "bulk results are announced");
  assert.deepEqual([trigger.ariaLabel, trigger.title, trigger.children.length, menu.role, menu.ariaLabel, menu.hidden, trigger.ariaExpanded],
    ["Actions", "Actions", 1, "menu", "Actions", true, "false"]);
  assert.deepEqual(menu.children.map((entry) => [entry.role, entry.children[1].textContent]),
    [["menuitem", "Pause all"], ["menuitem", "Resume all"], ["menuitem", "Stop all"], ["menuitem", "Close finished tasks"]]);
  const NONE = ["Nothing can be paused now.", "Nothing can be resumed now.", "Nothing can be stopped now.", "Nothing to close."];
  assert.deepEqual(reasons(), NONE, "before the first render nothing is offered");
  const session = "6".repeat(32);
  const live = (patch, label = "Bulk") => taskFixture({ taskId: `task-${label}`, label, sessionId: session,
    sessionKind: "sync-execution", sessionState: "active", executionExists: true, error: null,
    snapshot: pageSnapshot(`task-${label}`, session, patch) });
  const renderBulk = (tasks, bulk = null) => bulkRail.render(tasks, null, null, "task", bulk);
  renderBulk([]);
  assert.deepEqual([usable(pauseAll), usable(resumeAll), usable(stopAll)], [false, false, false], "an empty rail enables nothing");
  assert.deepEqual([pauseAll.disabled, resumeAll.disabled, stopAll.disabled], [false, false, false], "a disabled entry stays in reach");
  assert.equal(pauseAll.ariaLabel, "Pause all. Nothing can be paused now.", "and its name says why");
  renderBulk([live({})]);
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [true, false], "a queued session can be held");
  const cardTexts = () => walk(walk(bulkRail.element).find(element => element.dataset?.taskLabel === "Bulk"))
    .map(element => element.textContent);
  assert.ok(cardTexts().includes("Waiting to start"), "a queued task reads as waiting, not running");
  for (const session_progress of ["none", "continuation"]) {
    renderBulk([live({ external_wait: true, session_progress })]);
    assert.ok(cardTexts().includes("Waiting for volume"));
    assert.ok(cardTexts().includes("Another NamiSync is using it."));
    assert.ok(walk(bulkRail.element).some(node => /another NamiSync process/i.test(node.title)));
    assert.deepEqual([usable(pauseAll), usable(resumeAll), usable(stopAll)], [true, false, true]);
  }
  renderBulk([live({})]);
  assert.ok(!cardTexts().includes("Another NamiSync is using it."));
  assert.ok(!walk(bulkRail.element).some(node => /another NamiSync process/i.test(node.title)));
  for (const sessionKind of ["inventory", "sync-plan", "comparison", "storage"]) {
    const queued = taskWith(live({}), { sessionKind, taskKind: sessionKind,
      executionExists: false });
    assert.equal(taskStatusDigest(queued).title, "Waiting to start", `a queued ${sessionKind} does not read as active`);
    assert.equal(taskStatusDigest(queued).progress.indeterminate, false, "a waiting task shows no activity");
  }
  for (const [state, enabled] of [["pending", [true, false, true]], ["paused", [false, true, true]], ["running", [false, false, true]]]) {
    const scan = live({ lifecycle_state: state, session_progress: state === "running" ? "started" : "none", can_pause:false });
    renderBulk([taskWith(scan, {sessionKind:"storage", taskKind:"storage", executionExists:false})]);
    assert.deepEqual([usable(pauseAll), usable(resumeAll), usable(stopAll)], enabled, "Storage " + state);
  }
  renderBulk([live({ lifecycle_state: "running" })]);
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [false, false],
    "a running kind that cannot pause enables nothing");
  renderBulk([live({ lifecycle_state: "paused", session_progress: "continuation",
    resume_notice: "Reconnect the drive.", live_audit_degraded: true })]);
  assert.ok(cardTexts().some(text => text.includes("Reconnect the drive") && text.includes("History recording degraded")));
  const held = live({ lifecycle_state: "paused", session_progress: "none" });
  renderBulk([held]);
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [false, true]);
  const heldCard = walk(bulkRail.element).find(element => element.dataset?.taskLabel === "Bulk");
  assert.ok(walk(heldCard).some(element => element.textContent === "Paused, not started"),
    "a held task reads as not started in the rail");
  renderBulk([live({ lifecycle_state: "pending", session_progress: "continuation" })]);
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [true, false],
    "a released run waiting to start can be held again");
  assert.ok(!walk(heldCard).some(element => /paused/i.test(element.textContent ?? "")),
    "a resumed task drops its paused label before it runs");
  assert.ok(cardTexts().includes("Waiting to start"), "a resumed task waiting its turn reads as waiting");
  renderBulk([live({ lifecycle_state: "running" })]);
  assert.ok(!cardTexts().includes("Waiting to start"), "a running task does not read as waiting");
  // A released start swallowed by a Gap reads running once recovery reports it.
  renderBulk([live({ lifecycle_state: "running", can_pause: true })]);
  assert.ok(!cardTexts().includes("Waiting to start"), "a recovered start does not read as waiting");
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [true, false]);
  // The page's own batch enables them with no session at all, or beside others.
  const batchBulk = (tasks, batch, views) => bulkRail.render(tasks, null, null, "task", null, views, null, batch);
  const blank = taskFixture({ taskId: "task-Bulk", label: "Bulk", sessionId: null, sessionKind: null, sessionState: null,
    executionExists: false, error: null, snapshot: null });
  batchBulk([blank], { pause: true, resume: false });
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [true, false], "a running batch can be paused");
  batchBulk([blank], { pause: false, resume: true },
    new Map([["task-Bulk", { batchState: "queued", batchPaused: cause("batch_paused", { resume: true }) }]]));
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [false, true], "a halted batch can be resumed");
  assert.deepEqual([cardTexts().includes("New task"), cardTexts().includes("Batch paused. Use Resume all.")], [true, true],
    "its task's card says so");
  batchBulk([live({ lifecycle_state: "running", can_pause: true })], { pause: false, resume: true });
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [true, true]);
  batchBulk([blank], { pause: false, resume: false });
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [false, false]);
  const both = [live({ lifecycle_state: "paused" }, "Paused"), live({ lifecycle_state: "running",
    can_pause: true }, "Running")];
  renderBulk(both);
  assert.deepEqual([usable(pauseAll), usable(resumeAll)], [true, true]);
  // Before its first snapshot a task may be running or paused: nothing says it cannot be used.
  const unseen = (fields = {}) => taskWith(live({}), { sessionKind: "inventory", taskKind: "inventory", executionExists: false, snapshot: null, ...fields });
  renderBulk([unseen()]);
  assert.deepEqual([cardTexts().includes("Scanning"), reasons()], [true, [null, null, null, "Nothing to close."]]);
  renderBulk([unseen({ stop: { pending: true } })]);
  assert.deepEqual(reasons(), NONE, "one already being canceled offers nothing");
  renderBulk([unseen({ sessionState: "completed" })]);
  assert.deepEqual(reasons(), NONE);
  // The menu by keyboard: Down and a click open it at its first entry, Up at its last.
  const key = (value) => menu.dispatch("keydown", { key: value });
  const focused = () => document.activeElement?.dataset.action;
  const [top, list, history, settings] = bulkRail.element.children;
  document.defaultView.innerWidth = 1024;
  const context = (target) => bulkRail.element.dispatch("contextmenu", { target, clientX: 70, clientY: 520 });
  for (const target of [top, trigger, history, settings]) {
    context(target);
    assert.ok(menu.hidden);
  }
  renderBulk([]);
  context(list);
  const newTask = menu.children[0];
  assert.deepEqual(menu.children.map(item => item.dataset.action), ["new-task", "pause-all", "resume-all", "stop-all", "close-finished"]);
  assert.deepEqual([focused(), newTask.ariaLabel, reasons()], ["new-task", "New task", NONE]);
  key("ArrowUp");
  assert.equal(document.activeElement, closeFinished);
  closeFinished.click();
  assert.deepEqual([bulkCalls, menu.hidden], [[], false]);
  key("Home");
  for (const recovery of [null, { state: "fixed-unknown" }, { canCheck: true, checking: true }]) {
    bulkRail.render([], null, { running: true, recovery });
    newTask.click();
    assert.deepEqual([creations, menu.hidden, usable(newTask), focused()], [[], false, false, "new-task"]);
  }
  bulkRail.render([], null, { running: true, recovery: { canCheck: true, checking: false } });
  assert.equal(newTask.children[1].textContent, "Check new task outcome");
  newTask.click();
  assert.deepEqual([creations, menu.hidden, focused()], [["create"], true, "action-menu"]);
  for (const [event, dismiss] of [[{ key: "ContextMenu" }, "Escape"], [{ key: "F10", shiftKey: true }, "Tab"]]) {
    list.dispatch("keydown", { target: list.children[0], ...event });
    assert.equal(document.activeElement, newTask);
    key(dismiss);
    assert.deepEqual([menu.hidden, focused(), menu.children.length], [true, "action-menu", 4]);
  }
  for (const [open, entry] of [[() => trigger.click(), "pause-all"], [() => trigger.dispatch("keydown", { key: "ArrowDown" }), "pause-all"],
    [() => trigger.dispatch("keydown", { key: "ArrowUp" }), "close-finished"]]) {
    open();
    assert.deepEqual([menu.hidden, trigger.ariaExpanded, focused()], [false, "true", entry]);
    key("Escape");
    assert.deepEqual([menu.hidden, trigger.ariaExpanded, focused()], [true, "false", "action-menu"]);
  }
  trigger.click();
  const visited = [];
  for (const value of ["ArrowDown", "ArrowDown", "ArrowDown", "ArrowDown", "ArrowUp", "Home", "End"]) { key(value); visited.push(focused()); }
  assert.deepEqual(visited, ["resume-all", "stop-all", "close-finished", "pause-all", "close-finished", "pause-all", "close-finished"]);
  // Tab moves on: the focus leaves for another control, which closes it.
  trigger.parentNode.dispatch("focusout", { relatedTarget: resumeAll });
  assert.equal(menu.hidden, false, "between its own entries it stays open");
  trigger.parentNode.dispatch("focusout", { relatedTarget: byAction(header, "filter-menu") });
  assert.equal(menu.hidden, true);
  // A resize places it again and a list that scrolls by itself leaves it; what moves the trigger, a press elsewhere and a lost window close it.
  // Its listeners on the page and the window last as long as it is open.
  const listening = new Map();
  for (const target of [document, document.defaultView]) {
    for (const [method, change] of [["addEventListener", 1], ["removeEventListener", -1]]) {
      const original = target[method];
      target[method] = function counted(name, ...rest) { listening.set(name, (listening.get(name) ?? 0) + change); return original.call(this, name, ...rest); };
    }
  }
  document.defaultView.innerHeight = 240;
  trigger.click();
  assert.equal(menu.style.getPropertyValue("max-block-size"), "200px", "it is placed as it opens");
  assert.deepEqual([...listening].sort(), [["blur", 1], ["pointerdown", 1], ["resize", 1], ["scroll", 1], ["visibilitychange", 1]]);
  trigger.click();
  assert.deepEqual([menu.hidden, trigger.ariaExpanded, [...listening.values()]], [true, "false", [0, 0, 0, 0, 0]], "a second click closes it");
  trigger.click();
  document.defaultView.innerHeight = 200;
  document.defaultView.dispatch("resize");
  assert.deepEqual([menu.hidden, focused(), menu.style.getPropertyValue("max-block-size")], [false, "pause-all", "160px"]);
  document.defaultView.innerHeight = 800;
  document.dispatch("scroll", { target: new header.constructor("div") });
  assert.equal(menu.hidden, false);
  for (const [target, name, event] of [[document, "scroll", { target: bulkRail.element }], [document, "pointerdown", { target: notice }],
    [document.defaultView, "blur", {}]]) {
    if (menu.hidden) trigger.click();
    target.dispatch(name, event);
    assert.equal(menu.hidden, true, name);
  }
  // An entry that cannot be used does nothing and keeps the menu; one that can closes it, hands the focus back, then acts.
  renderBulk([live({ lifecycle_state: "running", can_pause: true })]);
  assert.deepEqual(reasons(), [null, "Nothing can be resumed now.", null, "Nothing to close."]);
  trigger.click();
  resumeAll.click();
  assert.deepEqual([bulkCalls, menu.hidden], [[], false]);
  const act = bulkCalls.push;
  bulkCalls.push = (value) => { act.call(bulkCalls, [value, menu.hidden, focused()]); };
  pauseAll.click();
  delete bulkCalls.push;
  assert.deepEqual(bulkCalls.splice(0), [["pause", true, "action-menu"]]);
  renderBulk(both);
  pauseAll.click();
  assert.deepEqual(bulkCalls, ["pause"]);
  const attempt = { action: "pause", running: true, recovery: null, message: null };
  const WAITING = Array(4).fill("Waiting for Pause all to answer.");
  resumeAll.focus();
  renderBulk(both, attempt);
  assert.equal(document.activeElement, resumeAll, "an entry that can no longer be used keeps the focus");
  assert.deepEqual([reasons(), check.hidden], [WAITING, true], "every entry waits for the request in flight");
  assert.equal(notice.textContent, "Pausing all tasks…");
  attempt.recovery = { canCheck: true, checking: false, message: cause("outcome_pending") };
  renderBulk(both, attempt);
  assert.deepEqual([check.hidden, check.textContent, usable(check)], [false, "Check Pause all outcome", true]);
  assert.deepEqual(reasons(), WAITING, "its entry still waits");
  check.click();
  assert.deepEqual(bulkCalls, ["pause", "pause"], "the check goes to the action that asked");
  assert.equal(notice.textContent, "Original result is still pending. Select Check outcome to observe the original request.");
  attempt.recovery.checking = true;
  check.focus();
  renderBulk(both, attempt);
  check.click();
  assert.deepEqual([usable(check), bulkCalls.length, document.activeElement === check], [false, 2, true], "a check in progress cannot be repeated");
  Object.assign(attempt, { running: false, recovery: null, message: cause("bulk_result", { action: "pause", counts: { paused: 1 } }) });
  renderBulk([], attempt);
  assert.deepEqual([check.hidden, reasons()], [true, NONE]);
  assert.equal(document.activeElement, trigger, "the check that leaves hands its focus to the menu's trigger");
  assert.equal(notice.textContent, "Paused 1.", "the result stays until the next bulk request");
  // Stop all is offered while a task can stop, and only while no request runs.
  for (const [lifecycle, offered] of [["pending", true], ["running", true], ["pausing", true], ["paused", true], ["canceling", false]]) {
    renderBulk([live({ lifecycle_state: lifecycle, can_stop: lifecycle !== "canceling" })]);
    assert.deepEqual([usable(stopAll), reason(stopAll)], [offered, offered ? null : NONE[2]], lifecycle);
  }
  renderBulk(both, { action: "resume", running: true, recovery: null, message: null });
  assert.equal(reason(stopAll), "Waiting for Resume all to answer.", "Stop all waits for the request in flight");
  // Its dialog returns the focus to the menu's trigger, which is always there to take it.
  renderBulk(both);
  stopAll.click();
  assert.deepEqual(bulkCalls.at(-1), ["stop", trigger]);
  // Its own cancel in flight, then a check of its outcome.
  const cancel = { action: "cancel", running: true, recovery: null, message: null };
  renderBulk(both, cancel);
  assert.deepEqual([reasons(), notice.textContent, trigger.disabled], [Array(4).fill("Waiting for Stop all to answer."), "Requesting cancel…", false]);
  cancel.recovery = { canCheck: true, checking: false, message: cause("outcome_pending") };
  renderBulk(both, cancel);
  assert.equal(check.textContent, "Check Stop all outcome");
  // Close finished tasks needs one task to close, a blank one too, and works in the same way.
  const setup = { source: null, target: null, attempt: null, setup: { can_edit: false } };
  renderBulk([taskWith(blank, { form: setup })]);
  assert.deepEqual([usable(closeFinished), reason(closeFinished)], [true, null]);
  closeFinished.click();
  assert.deepEqual(bulkCalls.at(-1), ["close", trigger]);
  const closing = { action: "close", running: true, recovery: null, message: null };
  renderBulk(both, closing);
  assert.deepEqual([reasons(), notice.textContent], [Array(4).fill("Waiting for Close finished tasks to answer."), "Closing tasks…"]);
  closing.recovery = { canCheck: true, checking: false, message: cause("outcome_pending") };
  renderBulk(both, closing);
  assert.equal(check.textContent, "Check Close finished tasks outcome");
  check.click();
  assert.deepEqual(bulkCalls.at(-1), ["close", trigger]);
  // A key held down is one press: the focus moves between these controls meanwhile.
  const controls = walk(header).find((element) => element.classList.values.has("nami-task-rail__controls"));
  assert.ok(controls.contains(stopAll) && controls.contains(trigger));
  for (const [key, repeat, ignored] of [["Enter", true, true], [" ", true, true], ["Enter", false, false], ["Tab", true, false]]) {
    let prevented = false;
    for (const callback of controls.listeners.get("keydown")) callback({ key, repeat, preventDefault() { prevented = true; } });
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
    "settings.js": settingsStub,
    "history.js": 'export const createHistoryPage = () => ({element: new HTMLElement("section"), enter(){}, tasksChanged(){}});',
    "data.js": 'export const DATA_CONFIRMATIONS = {}; export const createDataPage = (commands) => { commands(() => {}, {}); return {element: new HTMLElement("section"), enter(){}}; };',
    "data_commands.js": 'export const createDataCommands = (deps) => { globalThis.dataDeps = deps; return {}; };',
    "about.js": 'export const installAboutNotices = () => ({element: new HTMLElement("dialog")});',
    "execution_confirmation.js": 'export const createExecutionConfirmation = () => ({element:new HTMLElement("dialog"),show(){}});',
    "close_finished.js": 'export const createCloseFinishedConfirmation = () => { throw new Error("unused close dialog"); };',
  });
  const modules = await assetModules(process.argv[2], overrides);
  const { OutcomeUnavailableError: OutcomeUnavailableErrorType } = await modules.load("bridge.js");
  await modules.load("app.js");
  await turns();
{
  // The app owns one bulk request at a time and turns its counts or failure
  // into a notice that names the next step.
  const appHeader = walk(app).find(element => element.classList.values.has("nami-task-rail__header"));
  const [appPauseAll, appResumeAll] = bulkEntries(appHeader);
  const appNotice = walk(appHeader).find(element => element.classList.values.has("nami-task-rail__notice"));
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
    assert.deepEqual([usable(appPauseAll), usable(appResumeAll)], [false, false], "in flight blocks both");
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
  assert.equal(usable(appResumeAll), false);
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
    "settings.js": settingsStub,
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
  const [pauseAll, resumeAll, stopAll] = bulkEntries(rail);
  const trigger = byAction(rail, "action-menu"), check = checkButton(rail);
  const notice = () => walk(rail).find((element) => element.classList.values.has("nami-task-rail__notice")).textContent;
  const titles = () => walk(rail).filter((element) => element.classList.values.has("nami-task-card__title")).map((element) => element.textContent);
  const dialog = document.body.children.find((element) => element.id === "stop-all-confirmation");
  const part = (name) => walk(dialog).find((element) => element.id === `stop-all-confirmation-${name}`);
  const dismiss = walk(dialog).find((element) => "cancelExecution" in element.dataset);
  const confirm = walk(dialog).find((element) => "confirmExecution" in element.dataset);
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
  assert.equal(usable(stopAll), true);

  // Dismissed at each stage, by its button or Escape, it sends no cancel.
  const escape = () => { for (const callback of dialog.listeners.get("cancel")) callback({ preventDefault() {} }); };
  for (const leave of [() => press(dismiss), escape]) {
    await open(null);
    press(confirm);
    assert.equal(dialog.open, true, "it cannot be confirmed before Pause all answers");
    leave();
    await closed();
    assert.equal(usable(stopAll), false, "Pause all is still in flight");
    assert.equal(document.activeElement, trigger);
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
    assert.deepEqual([sent(), document.activeElement === trigger], [["pause"], true]);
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
    assert.deepEqual([check.hidden, check.textContent], [false, "Check Pause all outcome"], "the control it names is in view");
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
    assert.equal(document.activeElement, trigger);
    press(stopAll);
    press(pauseAll);
    press(resumeAll);
    requests[1].resolve({ canceling });
    await settled();
    assert.deepEqual([sent(), notice(), dialog.open], [["pause", "cancel"], expected, false]);
    // The answer says only what was asked: no card says canceled, nor canceling.
    assert.deepEqual(titles(), before);
  }
  // Refused, or lost: what the notice says, and Check asks after the original request.
  for (const [error, expected] of [
    [new Error("bridge_busy"), "Stop all did not run. Try again in a moment."],
    [new OutcomeUnavailableError(null, false), "Stop all could not be confirmed. Check the task statuses, then use Stop all again if needed."],
  ]) {
    await open();
    press(confirm);
    await closed();
    let checks = 0;
    requests[1].onDelayed({ ...checkable("outcome_unavailable"), check: () => { checks += 1; return Promise.resolve(); } });
    assert.equal(check.textContent, "Check Stop all outcome");
    press(check);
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
  assert.equal(usable(stopAll), false, "nothing is left to stop");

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
