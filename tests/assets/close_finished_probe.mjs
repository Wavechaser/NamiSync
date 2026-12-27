// Close finished tasks (M2-B10d) through the real app, rail, dialog and bridge closeTasks,
// over a stubbed host. argv[3]: "app", or "parity" with argv[4], every way a session can
// end and the host's own answer whether it is settled (tests/workflows/_settled_outcomes.py).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { assetModules, reviewProbeAssets } from "./asset_modules.mjs";
import { ElementFake, installTaskShell, walk } from "./task_shell_dom.mjs";
import { taskShellBridgeSource } from "./task_shell_bridge.mjs";
import { liveSnapshot, taskFixture, terminalSnapshot } from "./task_fixture.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";
import { observedRail, taskProbe, turns } from "./task_probe.mjs";
import { TestEventTarget } from "./_event_target.mjs";

assert.ok(["app", "parity"].includes(process.argv[3]), "a close scenario is required");
const { app } = installTaskShell();
const real = await assetModules(process.argv[2]);
const settledResult = (id, session, fields) => ({ ...terminalSnapshot(id, session, 9).terminal_result, ...fields });

if (process.argv[3] === "parity") {
  const { closeFinishedRule } = await real.load("task_status.js");
  const { createTaskRecord, observeDrain, observeRelease, observeSession } = await real.load("task_record.js");
  const FORM = { source: null, target: null, attempt: null, canPlanAgain: false, setup: { can_edit: false } };
  const SESSION = "5".repeat(32), EXECUTION = "6".repeat(32);
  const snapshotOf = (session, state, result) => ({ ...terminalSnapshot("task", session, 3), session_state: state,
    lifecycle_state: state, terminal_result: settledResult("task", session, result) });
  const ended = (kind, state, result, fields = {}) => taskFixture({ taskId: "task", label: "Task",
    taskKind: ["sync-plan", "sync-execution"].includes(kind) ? "sync-plan"
      : ["comparison", "storage"].includes(kind) ? kind : "inventory", sessionKind: kind,
    sessionId: SESSION, sessionState: state, sessionReleased: true, review: null, inventoryReview: null, error: null,
    inventoryError: null, startMessage: null, close: null, executionExists: kind === "sync-execution",
    executionAttempt: null, workPane: "plan", planRequestId: "2".repeat(32), form: FORM,
    snapshot: snapshotOf(SESSION, state, result), ...fields });
  const proposes = (task, view = null) => closeFinishedRule(task, view).withheld === null;
  const cases = JSON.parse(readFileSync(process.argv[4], "utf8"));
  let settled = 0;
  for (const value of cases) {
    assert.equal(proposes(ended(value.kind, value.state, value.result)), value.settled, value.name);
    assert.equal(proposes(ended(value.kind, value.state, value.result, { sessionReleased: false })), false, `unreleased ${value.name}`);
    settled += Number(value.settled);
  }
  for (const kind of ["comparison", "storage"]) {
    assert.equal(proposes(ended(kind, "completed", {integrity:"not-run"}, {scanUnread:true})), false);
  }
  assert.ok(settled > 0 && settled < cases.length, "the host's table holds both answers");
  // The host asks the execution too, which a later session replaces only as the session.
  const observe = (task, kind, session, state, result) => {
    const listing = { task_id: "task", session_id: session, session_state: "active", session_released: false, task_kind: "sync-plan",
      session_kind: kind, request_id: "9".repeat(32), predecessor: null, plan_request_id: "2".repeat(32), execution_session_id: EXECUTION };
    if (task === null) task = createTaskRecord(listing, "Task");
    else observeSession(task, listing);
    assert.equal(observeDrain(task, session, snapshotOf(session, state, result)), true);
    observeRelease(task, session, false);
    return task;
  };
  for (const value of cases.filter(({ kind }) => kind === "sync-execution")) {
    const task = observe(null, "sync-execution", EXECUTION, value.state, value.result);
    assert.equal(proposes(task), value.settled, `as its own session ${value.name}`);
    observe(task, "inventory", SESSION, "completed", { headline: "success", integrity: "not-run" });
    assert.equal(proposes(task), value.settled, `scanned after ${value.name}`);
  }
  // Its own Close or a batch pair holds a finished task whatever its card says.
  const { cause } = await real.load("causes.js");
  for (const view of [{ closeBlockReason: cause("close_wait") }, { batchState: "submitting" }]) {
    assert.equal(closeFinishedRule(ended("inventory", "completed", { integrity: "not-run" }), view).withheld, "busy");
  }
  // A start the page sent holds the task whatever the view says of its Close.
  assert.equal(closeFinishedRule(ended("inventory", "completed", { integrity: "not-run" },
    { inventoryAction: { kind: "integrity", pending: true, submissionStarted: true } })).withheld, "busy");
  console.log("ok");
  process.exit(0);
}

Object.assign(ElementFake.prototype, {
  showModal() { this.open = true; }, close() { this.open = false; }, getAnimations: () => [], matches: () => false,
});
Object.defineProperty(ElementFake.prototype, "isConnected", { get: () => true });
Object.assign(document.documentElement.style, { getPropertyPriority: () => "", removeProperty() {} });
globalThis.requestAnimationFrame = (callback) => { queueMicrotask(callback); };
globalThis.Element = ElementFake;
// Only a short delay ends by itself; expire() ends the others.
const timers = new Map();
globalThis.setTimeout = (callback, milliseconds) => {
  const token = {};
  timers.set(token, { callback, milliseconds });
  if (milliseconds <= 250) queueMicrotask(() => { if (timers.delete(token)) callback(); });
  return token;
};
globalThis.clearTimeout = (token) => { timers.delete(token); };
const expire = (milliseconds) => {
  const found = [...timers].find(([, timer]) => timer.milliseconds === milliseconds);
  assert.ok(found, `a ${milliseconds} ms timer`);
  timers.delete(found[0]);
  found[1].callback();
};

// The host behind the bridge: each close_tasks waits for answer(), refuse() or a check.
const { ERROR_MESSAGES, cause, causeCodes } = await real.load("causes.js");
const closes = [], observations = [], controls = [];
let observed = () => null;
globalThis.chrome = window.chrome = { webview: new TestEventTarget() };
window.pywebview = { api: { dispatch(raw) {
  if (raw.startsWith("ack:")) return Promise.resolve(true);
  if (raw.startsWith("observe:")) {
    observations.push(raw);
    const response = observed(closes.at(-1).request);
    return Promise.resolve({ transport_version: 1, state: response === null ? "pending" : "ready", generation: 1,
      request_id: closes.at(-1).request.request_id, response_token: response === null ? null : "e".repeat(32), completion_token: null, response });
  }
  const request = JSON.parse(raw);
  assert.equal(request.command, "close_tasks", "the page sends the real bridge nothing else");
  return new Promise((resolve) => closes.push({ request, resolve }));
} } };
const reply = (request, body) => ({ schema_version: 1, request_id: request.request_id, ...body });
const dispositions = (request, by) => reply(request, { ok: true, result: {
  tasks: request.payload.tasks.map((task) => ({ ...task, disposition: by(task.task_id) })) } });
const failure = (request, code) => reply(request, { ok: false, error: { code, message: ERROR_MESSAGES[code] } });
const direct = (response) => ({ transport_version: 1, response_token: null, response });

const id = (key) => `task-${key.repeat(32)}`;
const listed = new Map(), drains = new Map(), moves = [];
let lists = 0, unread = false, stateNumber = 0;
const batch = new Map();
globalThis.probe = Object.assign(taskProbe(), { batch, moves });
globalThis.taskHarness = {
  listTasks: () => {
    lists += 1;
    return unread ? Promise.reject(new Error("unread")) : Promise.resolve({ tasks: [...listed.values()].map((value) => ({ ...value })) });
  },
  readSetup: (value) => Promise.resolve({ task_id: value ?? null, snapshot: { setup_state: "default", task_kind: null, source: null, target: null,
    root: null, options: { filters: [], deletion_policy: "trash", trash_on_update: false,
      preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false }, propagate_source_casing: false,
      verify_after_execute: false }, plan_again: null, can_edit: false }, recents: { sources: [], targets: [], pairs: [] } }),
  startTaskDrain(task, _session, onUpdate, onRefusal, _initial, onRelease) { drains.set(task, { onUpdate, onRefusal, onRelease }); return () => {}; },
  controlAllTasks: (action) => {
    controls.push(action);
    return Promise.resolve({ paused: 0, held: 0, already_pausing: 0, still_running: 1, resumed: 0, canceling: 0 });
  },
};
installCauseHolderCheck(causeCodes());

function replaced(source, from, to) {
  assert.equal(source.split(from).length, 2, `one place to patch: ${from}`);
  return source.replace(from, to);
}
const asset = (name) => readFileSync(join(process.argv[2], name), "utf8").replaceAll("\r\n", "\n");
const overrides = {
  ...await reviewProbeAssets(process.argv[2], "refreshTasks, nav, dialogs: { executionConfirmation }"),
  // The real closeTasks and its lost reply, beside the double for every other command.
  "real_bridge.js": asset("bridge.js"),
  "bridge.js": replaced(replaced(taskShellBridgeSource,
    "  export const closeTasks = (...args) => globalThis.taskHarness.closeTasks(...args);\n",
    '  import { OutcomeUnavailableError, closeTasks } from "./real_bridge.js";\n  export { OutcomeUnavailableError, closeTasks };\n'),
    `  export class OutcomeUnavailableError extends BridgeTransportError {
    constructor(retry, checkable = true) { super(); this.retry = retry; this.checkable = checkable; }
  }
`, "")
    .replace("openInventoryView = () => Promise.reject(new Error(\"unused inventory read\"))", "openInventoryView = () => new Promise(() => {})"),
  // A task's batch state as setup_commands.js names it, without a batch.
  "setup_commands.js": replaced(asset("setup_commands.js"), "  function batchTaskState(taskId) {\n",
    "  function batchTaskState(taskId) {\n    if (globalThis.probe.batch.has(taskId)) return globalThis.probe.batch.get(taskId);\n"),
  // Each move of the selection, by the task it goes to.
  "navigation.js": replaced(asset("navigation.js"), "    view.renew();\n", "    view.renew();\n    globalThis.probe.moves.push(taskId);\n"),
  "rail.js": observedRail(real),
  "icons.js": 'export const createIcon = (document) => document.createElement("svg");',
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
};

const summary = (key, session, kind = "inventory") => ({ task_id: id(key), session_id: session,
  session_state: session === null ? null : "active", session_released: false, task_kind: session === null ? null : "inventory",
  session_kind: session === null ? null : kind, request_id: session, plan_request_id: null });
// Each task's session kind, or null for one that has not started.
const MIXED = [["1", null], ["2", "inventory"], ["3", "verify"], ["4", "verify"], ["5", null], ["6", "inventory"], ["7", "verify"], ["8", "inventory"]];
for (const [key, kind] of MIXED) listed.set(id(key), summary(key, kind === null ? null : key.repeat(32), kind ?? undefined));

const modules = await assetModules(process.argv[2], overrides);
(await modules.load("real_bridge.js")).markBridgeOperational();
const { refreshTasks, nav, dialogs } = (await modules.load("app.js")).reviewProbe;
await turns(60);
const settled = () => turns(120);
const send = (key, value) => drains.get(id(key)).onUpdate({ ...value, task_id: id(key) });
const run = (key, state = "running") => send(key, liveSnapshot(listed.get(id(key)).session_id, state));
function end(key, result = {}, state = "completed", released = true) {
  const task = listed.get(id(key));
  const value = terminalSnapshot(task.task_id, task.session_id, 9 + (stateNumber += 1));
  send(key, { ...value, session_state: state, lifecycle_state: state,
    terminal_result: { ...value.terminal_result, integrity: task.session_kind === "verify" ? "verified" : "not-run", ...result } });
  task.session_state = state;
  if (released) release(key);
}
function release(key) {
  const task = listed.get(id(key));
  task.session_released = true;
  drains.get(id(key)).onRelease(task.task_id, task.session_id, false, task.check_unanswered ?? false, null);
}
const CANCELED = { headline: "canceled", canceled: true };

const rail = walk(app).find((element) => element.classList.values.has("nami-task-rail"));
const byAction = (name) => walk(rail).find((element) => element.dataset.action === name);
const entry = byAction("close-finished"), stopAll = byAction("stop-all"), trigger = byAction("action-menu");
const check = walk(rail).find((element) => element.classList.values.has("nami-task-rail__check"));
const notice = () => walk(rail).find((element) => element.classList.values.has("nami-task-rail__notice")).textContent;
const membership = () => walk(rail).filter((element) => element.classList.values.has("nami-task-rail__notice"))[1];
const reason = () => entry.children[2].hidden ? null : entry.children[2].textContent;
const cards = () => walk(rail).filter((element) => element.dataset.taskLabel !== undefined).length;
const press = (control, event) => {
  const shown = control.ariaDisabled;
  control.ariaDisabled = "false";
  for (const callback of control.listeners.get("click")) callback(event);
  if (control.ariaDisabled === "false") control.ariaDisabled = shown;
};
// Built when first asked for.
let dialog = null, cancel, confirm, boxes;
function find() {
  dialog = document.body.children.find((element) => element.id === "close-finished-confirmation");
  [cancel, confirm] = ["cancelExecution", "confirmExecution"].map((name) => walk(dialog).find((element) => name in element.dataset));
  boxes = Object.fromEntries(walk(dialog).filter((element) => element.dataset.choice !== undefined)
    .map((element) => [element.dataset.choice, element]));
}
const part = (name) => walk(dialog).find((element) => element.id === `close-finished-confirmation-${name}`);
const labels = () => Object.values(boxes).filter((box) => box.parentNode.hidden !== true)
  .map((box) => `${box.checked ? "x" : "-"} ${box.parentNode.children[1].textContent}`);
const notes = () => part("notes").children.map((line) => line.textContent);
const count = () => part("count").textContent;
const tick = (name, ticked) => { boxes[name].checked = ticked; boxes[name].dispatch("change"); };
const proposal = (request = closes.at(-1).request) => request.payload.tasks.map((task) => task.task_id.at(-1)).sort().join("");
const open = () => {
  press(entry);
  if (dialog === null) find();
  assert.equal(dialog.open, true, "it opens in the turn of the click");
};
async function closed() {
  await settled();
  assert.deepEqual([dialog.open, document.activeElement === trigger], [false, true], "the focus goes back to the menu's trigger");
}
const respond = async (response) => { closes.at(-1).resolve(direct(response)); await settled(); };
const OPEN = "Tasks that are active, ready for review or need attention stay open.";
const LOST_FOLDERS = "Closing a task that has not started discards the folders and settings entered in it.";
const HIDDEN = "This includes tasks hidden by the filter.";
const RULE = " A task is kept when closing it could lose something you may need, or when it is busy or has changed.";
const ALONE = " You can still close it on its own.";

// Not one task can go: an entry in reach, and why it cannot be used.
for (const key of ["2", "3", "4", "6", "7", "8"]) run(key);
batch.set(id("1"), "queued").set(id("5"), "queued");
await refreshTasks();
assert.equal(reason(), "Nothing to close.");
press(entry);
assert.ok(!document.body.children.some((element) => element.id === "close-finished-confirmation"));
// Only one that has not started: its box is not ticked, yet the entry says no untruth.
batch.delete(id("1"));
await refreshTasks();
assert.equal(reason(), null, "ticking Not started gives something to close");
probe.select(id("7"));
open();
assert.deepEqual([labels(), count(), confirm.disabled], [["x Finished (0)", "- Not started (1)"], "No tasks are chosen to close.", true]);
press(confirm);
assert.equal(dialog.open, true);
// Asked again while it is open, neither it nor Stop all does anything.
press(entry);
press(stopAll);
await settled();
assert.deepEqual([dialog.open, count(), notice(), controls], [true, "No tasks are chosen to close.", "", []]);
press(cancel);
tick("not-started", true);
await closed();
// Nor does it over the Stop all dialog, whose Pause all has answered.
press(stopAll);
await settled();
press(entry);
const stopDialog = document.body.children.find((element) => element.id === "stop-all-confirmation");
press(walk(stopDialog).find((element) => "cancelExecution" in element.dataset));
await settled();
assert.deepEqual([controls, stopDialog.open, dialog.open], [["pause"], false, false]);

// The mixed rail. Withheld: queued pairs, a check canceled part way, one running, one to look at.
// The host also reports a file unanswered after a check canceled part way.
listed.get(id("3")).check_unanswered = listed.get(id("4")).check_unanswered = true;
end("2");
end("3");
end("4", { ...CANCELED, integrity: "incomplete" }, "canceled");
end("7", { headline: "mismatch", integrity: "mismatch" });
end("8");
probe.select(id("8"));
await settled();
open();
assert.deepEqual([labels()[0], count(), notes().at(-1)], ["x Finished (2)", "1 task can be closed.",
  "1 task stays open because some files still need to be checked or acknowledged. You can still close it on its own."]);
press(cancel);
await closed();
listed.get(id("3")).check_unanswered = false;
await refreshTasks();
open();
assert.equal(document.activeElement, cancel, "it opens on Cancel");
assert.deepEqual([part("title").textContent, part("consequence").textContent, cancel.textContent, confirm.textContent], ["Close finished tasks",
  "Closing removes a task from the list, with its plan and results. Your files and History do not change.", "Cancel", "Close tasks"]);
const PART_WAY = "1 run canceled while checking files stays open. It may have found a problem before it stopped.";
assert.deepEqual([labels(), count(), notes()], [["x Finished (3)", "- Not started (1)", "x Keep the current task"], "2 tasks can be closed.", [OPEN, PART_WAY]]);
// Its boxes come before its buttons, and are plain checkboxes that Space changes.
const order = walk(dialog);
assert.ok(Object.values(boxes).every((box) => box.type === "checkbox" && order.indexOf(box) < order.indexOf(cancel)));
assert.ok(order.indexOf(cancel) < order.indexOf(confirm));
tick("not-started", true);
assert.deepEqual([labels()[1], count(), notes()], ["x Not started (1)", "3 tasks can be closed.",
  [OPEN, PART_WAY, "1 task with queued pairs stays open.", LOST_FOLDERS]]);
tick("keep", false);
assert.equal(count(), "4 tasks can be closed.");
// The current one is of a group that is not ticked: there is nothing to keep.
tick("finished", false);
assert.deepEqual([labels(), count(), notes()], [["- Finished (3)", "x Not started (1)"], "1 task can be closed.", [OPEN, "1 task with queued pairs stays open.", LOST_FOLDERS]]);
tick("finished", true);
assert.equal(labels()[2], "- Keep the current task", "the box returns as it was left");
// A box that goes takes no focus with it.
boxes.keep.focus();
tick("finished", false);
assert.equal(document.activeElement, boxes.finished);
tick("finished", true);
tick("keep", true);
tick("not-started", false);

// While it is open the set only shrinks. One that finishes meanwhile is not closed unseen.
end("6");
assert.deepEqual([labels()[0], count(), notes()], ["x Finished (3)", "2 tasks can be closed.",
  [OPEN, PART_WAY, "1 task that is busy, new or changed since this opened stays open."]]);
probe.task(id("2")).attempts.inventoryAction = { kind: "integrity", pending: true, submissionStarted: true };
await refreshTasks();
assert.deepEqual([labels()[0], count()], ["x Finished (2)", "1 task can be closed."]);
probe.task(id("2")).attempts.inventoryAction = null;
await refreshTasks();
assert.deepEqual([labels()[0], count(), notes().at(-1)], ["x Finished (2)", "1 task can be closed.",
  "2 tasks that are busy, new or changed since this opened stay open."], "a task that left does not come back");
// Another task shown since is kept too, and the first stays kept.
nav.go({ taskId: id("3") });
await refreshTasks();
assert.deepEqual([count(), confirm.disabled], ["No tasks are chosen to close.", true]);
confirm.focus();
press(confirm);
assert.equal(dialog.open, true, "a press on a confirm that is not ready is not taken");
nav.go({ taskId: id("8") });
// Escape cancels, and a held key answers nothing.
let prevented = false;
for (const callback of dialog.listeners.get("keydown")) callback({ key: "Enter", repeat: true, preventDefault() { prevented = true; } });
assert.equal(prevented, true);
dialog.dispatch("cancel");
await closed();
assert.equal(closes.length, 0, "nothing was sent");
// One that ran again unseen is another session, so its result was not seen either.
open();
assert.equal(labels()[0], "x Finished (4)");
Object.assign(listed.get(id("6")), { session_id: "e".repeat(32), session_state: "completed", session_released: true });
await refreshTasks();
assert.deepEqual([labels()[0], count(), probe.task(id("6")).snapshot.sessionId], ["x Finished (3)", "2 tasks can be closed.", "e".repeat(32)]);
press(cancel);
await closed();

// Hidden by the filter, a task is still proposed, and a note says so. One that is hidden and
// not proposed has no such note.
walk(rail).find((element) => element.dataset.filter === "finished").click();
assert.ok(walk(rail).some((element) => element.textContent.endsWith("hidden by the filter.")), "some are hidden");
open();
assert.deepEqual([count(), notes()], ["3 tasks can be closed.", [OPEN, PART_WAY]]);
press(cancel);
await closed();
walk(rail).find((element) => element.dataset.filter === "all").click();
walk(rail).find((element) => element.dataset.filter === "attention").click();
open();
assert.deepEqual([labels()[0], count(), notes()], ["x Finished (4)", "3 tasks can be closed.", [OPEN, PART_WAY, HIDDEN]]);
// Confirmed by a pointer whose press began on it; the proposal names each task's session.
confirm.dispatch("pointerdown");
press(confirm, { detail: 1 });
press(confirm, { detail: 1 });
await settled();
assert.deepEqual([closes.length, proposal()], [1, "236"]);
assert.deepEqual(closes[0].request.payload.tasks.find((task) => task.task_id === id("3")), { task_id: id("3"), session_id: "3".repeat(32) });
assert.deepEqual([notice(), reason(), stopAll.children[2].textContent], ["Closing tasks…", ...Array(2).fill("Waiting for Close finished tasks to answer.")]);
assert.ok(["2", "3", "6"].every((key) => probe.task(id(key)).attempts.close === null), "no task is marked as closing");
press(entry);
press(stopAll);
await settled();
assert.deepEqual([closes.length, dialog.open], [1, false]);
const readBefore = lists;
await respond(dispositions(closes[0].request, () => "closed"));
for (const key of ["2", "3", "6"]) listed.delete(id(key));
assert.deepEqual([notice(), cards(), probe.selected, lists], ["Closed 3 tasks.", 5, id("8"), readBefore]);
walk(rail).find((element) => element.dataset.filter === "all").click();

// Adds finished tasks and shows the first.
async function finished(keys, current = keys[0]) {
  for (const key of keys) listed.set(id(key), summary(key, `${key}${(stateNumber += 1).toString().padStart(3, "0")}`.repeat(8)));
  await refreshTasks();
  for (const key of keys) { run(key); end(key); }
  probe.select(id(current));
  await settled();
}
async function confirmAll({ keep = true, notStarted = false } = {}) {
  open();
  if (!keep) tick("keep", false);
  if (notStarted) tick("not-started", true);
  press(confirm);
  await closed();
}

// Some kept, and the current one closed: all go, then one move to the newest left.
await finished(["a", "c", "d", "e"]);
moves.length = 0;
await confirmAll({ keep: false });
assert.equal(proposal(), "8acde");
await respond(dispositions(closes.at(-1).request, (task) => [id("8"), id("a"), id("c")].includes(task) ? "closed" : "kept"));
for (const key of ["8", "a", "c"]) listed.delete(id(key));
assert.equal(notice(), `Closed 3 tasks. 2 were kept open.${RULE}${ALONE}`);
assert.deepEqual(moves, [probe.selected], "one move, to a task still open");
assert.equal(probe.selected, id("e"), "the newest");
// Once no kept task can be closed by itself, the notice stops saying so.
const holding = { kind: "integrity", pending: true, submissionStarted: true };
for (const key of ["d", "e"]) probe.task(id(key)).attempts.inventoryAction = holding;
await refreshTasks();
assert.equal(notice(), `Closed 3 tasks. 2 were kept open.${RULE}`);
for (const key of ["d", "e"]) probe.task(id(key)).attempts.inventoryAction = null;
// All kept.
await confirmAll({ keep: false });
await respond(dispositions(closes.at(-1).request, () => "kept"));
assert.equal(notice(), `No task was closed. 2 were kept open.${RULE}${ALONE}`);
await confirmAll();
await respond(dispositions(closes.at(-1).request, () => "kept"));
assert.deepEqual([proposal(), notice()], ["d", `No task was closed. 1 was kept open.${RULE}${ALONE}`]);

// One that failed offers its own Close again; the list is read once.
let reads = lists;
await confirmAll({ keep: false });
await respond(dispositions(closes.at(-1).request, (task) => task === id("d") ? "failed" : "kept"));
assert.deepEqual([lists - reads, notice()], [1, `No task was closed. 1 was kept open. 1 could not be closed.${RULE}${ALONE}`]);
assert.deepEqual([probe.task(id("d")).attempts.close?.state, probe.task(id("d")).causes.error?.code], ["failed", "close_refused"]);
assert.equal(probe.views.get(id("d")).unclosedNotice?.code, "close_refused", "failed after retirement");
assert.equal(probe.views.get(id("e")).unclosedNotice, null, "a kept task remains usable");
assert.ok(walk(rail).some((element) => element.ariaLabel === `Retry close for ${probe.task(id("d")).label}`));
// That it now needs attention keeps it out of the next one.
await confirmAll({ keep: false });
assert.equal(proposal(), "e");
// Refused before it ran: nothing changed, and nothing is read or sent again.
reads = lists;
await respond(failure(closes.at(-1).request, "bridge_busy"));
assert.deepEqual([notice(), lists - reads], ["Close finished tasks did not run. Try again in a moment.", 0]);
run("e", "running");

// A blank one that failed has no Close to retry, so its card says nothing.
probe.select(id("7"));
await confirmAll({ notStarted: true });
assert.deepEqual(closes.at(-1).request.payload.tasks.find((task) => task.task_id === id("1")), { task_id: id("1"), session_id: null });
await respond(dispositions(closes.at(-1).request, () => "failed"));
assert.deepEqual([probe.task(id("1")).attempts.close, probe.task(id("1")).causes.error], [null, null]);

// The answer is late: the notice, and Check, which asks after the one request.
await finished(["f"], "7");
await confirmAll();
let sent = closes.length;
expire(5000);
await settled();
assert.equal(check.textContent, "Check Close finished tasks outcome");
assert.deepEqual([check.hidden, reason()], [false, "Waiting for Close finished tasks to answer."]);
observed = (request) => dispositions(request, () => "closed");
press(check);
await settled();
listed.delete(id("f"));
assert.deepEqual([closes.length, dialog.open, notice().startsWith("Closed "), check.hidden], [sent, false, true, true]);
observed = () => null;
assert.ok(observations.length >= 2);

// Its answer is lost: never sent again. The list is read once, and says what is open.
for (const key of [...listed.keys()]) if (probe.task(key)?.snapshot.sessionReleased && !["4", "7"].some((kept) => key === id(kept))) listed.delete(key);
await finished(["9", "0"], "9");
moves.length = 0;
[reads, sent] = [lists, closes.length + 1];
await confirmAll({ keep: false });
listed.delete(id("0"));
await respond(failure(closes.at(-1).request, "internal_error"));
assert.deepEqual([closes.length, lists - reads, notice(), membership().hidden],
  [sent, 1, "Close finished tasks could not be confirmed. The list shows the tasks that are still open.", true]);
assert.equal(probe.task(id("0")), undefined);
// The read fails too: that is said, beside Retry task list.
await finished(["b"], "7");
unread = true;
[reads, sent] = [lists, closes.length + 1];
await confirmAll();
await respond(failure(closes.at(-1).request, "internal_error"));
assert.deepEqual([closes.length, lists - reads, notice(), membership().hidden, membership().textContent], [sent, 1,
  "Close finished tasks could not be confirmed.", false, "The task list could not be read, so it may still show closed tasks."]);
const retry = walk(rail).find((element) => element.textContent === "Retry task list" && element.hidden !== true);
assert.ok(retry, "and the list can be read again");
unread = false;
press(retry);
await settled();
assert.deepEqual([notice(), membership().hidden, closes.length],
  ["Close finished tasks could not be confirmed. The list shows the tasks that are still open.", true, sent]);

// Another confirmation is open: this one waits its turn, and opens with what is true then.
await finished(["2", "3"], "7");
dialogs.executionConfirmation.show({ returnFocus: trigger, onCancel() {}, onConfirm() {}, destructiveOperationCount: 1 });
press(entry);
await settled();
assert.equal(dialog.open, false);
probe.task(id("2")).attempts.inventoryAction = holding;
await refreshTasks();
press(walk(dialogs.executionConfirmation.element).find((element) => "cancelExecution" in element.dataset));
await settled();
assert.equal(dialog.open, true);
assert.match(notes().at(-1), /^1 task that is busy/);
press(cancel);
await closed();
probe.task(id("2")).attempts.inventoryAction = null;

// A dialog that cannot open sends nothing, says so, and the next press tries again.
const showModal = ElementFake.prototype.showModal;
ElementFake.prototype.showModal = () => { throw new Error("no dialog"); };
sent = closes.length;
press(entry);
await settled();
assert.deepEqual([notice(), closes.length], ["Close finished tasks did not run. Try again in a moment.", sent]);
ElementFake.prototype.showModal = showModal;

// Every task it could close goes while it is open: nothing is left to choose from.
open();
for (const key of [...listed.keys()]) if (![id("4"), id("7")].includes(key)) listed.delete(key);
await refreshTasks();
assert.deepEqual([labels(), count(), confirm.disabled], [["x Finished (0)", "- Not started (0)"], "Nothing to close.", true]);
press(cancel);
await closed();

// Settings stays shown while the task behind it closes; the last one leaves an empty rail.
batch.clear();
for (const key of [...listed.keys()]) listed.delete(key);
// Before that, a kept current task that is not the newest: the selection does not move.
await finished(["2", "3"], "2");
moves.length = 0;
await confirmAll();
assert.equal(proposal(), "3");
await respond(dispositions(closes.at(-1).request, () => "closed"));
assert.deepEqual([notice(), probe.selected, cards(), moves], ["Closed 1 task.", id("2"), 1, []]);
for (const key of ["2", "3"]) listed.delete(id(key));
await finished(["a", "c"], "a");
probe.settings();
assert.equal(probe.page, "settings");
moves.length = 0;
await confirmAll({ keep: false });
await respond(dispositions(closes.at(-1).request, () => "closed"));
for (const key of ["a", "c"]) listed.delete(id(key));
assert.deepEqual([notice(), probe.page, probe.selected, cards(), moves], ["Closed 2 tasks.", "settings", null, 0, [null]]);
assert.equal(reason(), "Nothing to close.");
// A separate Close sent before the bulk answer still owns its own reply.
await finished(["a", "b"]);
await confirmAll();
let refuse;
taskHarness.closeTask = () => new Promise((_, reject) => { refuse = reject; });
probe.close(id("b"));
await respond(dispositions(closes.at(-1).request, () => "failed"));
assert.equal(probe.task(id("b")).attempts.close.state, "sending");
refuse(Object.assign(new Error("busy"), { code: "bridge_busy" }));
await settled();
assert.equal(probe.views.get(id("b")).unclosedNotice?.code, "close_refused", "the bulk failure still holds");

await finished(["c", "d"]);
await confirmAll({ keep: false });
await respond(dispositions(closes.at(-1).request, (task) => task === id("c") ? "save_refused" : "save_uncertain"));
assert.equal(probe.task(id("c")).causes.error?.code, "save_refused");
assert.equal(probe.views.get(id("c")).unclosedNotice, null);
assert.equal(probe.views.get(id("d")).unclosedNotice?.code, "save_uncertain");
assert.equal(probe.views.get(id("d")).closeBlockReason?.code, "save_uncertain");
console.log("ok");
