// Review flow matrix (M2-A13c). Each review flow on one surface meets one
// boundary in two ways. A reply cell starts the flow with its bridge reply
// held, applies the boundary, then delivers the reply (success or failure).
// An entry cell applies the boundary first, then starts the flow. Every cell
// runs in a fresh instance of the real app.js with stub panels and a fake
// bridge; test_review_flow_matrix.py holds the expected table.
//
// Reply outcomes, observed from bridge calls the cell anchors by their
// arguments and from the state the page renders:
//   adopt   the held reply's data reached what the page shows
//   retire  the held reply was dropped
//   reread  after the release the flow sent its read again
//   reload  after the release the surface's whole review was read again
//   notice  a message on the task's causes or the flow's review appeared or
//           changed, shown now (task selected, Settings closed, its pane)
//   latent  such a message was stored while it is not shown
//   pending the shown review waits on a view change (its own indicator)
//   queued  the shown review holds a typed search unsent; the search field
//           shows it (U5)
// Entry outcomes: sent, or refused when the flow sent no read.
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { bridgeDouble, taskProbe } from "./task_probe.mjs";
import { assetModules } from "./asset_modules.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";
import { ElementFake } from "./task_shell_dom.mjs";

const [assetRoot, fixturePath, surface] = process.argv.slice(2);
if (!["plan", "inventory"].includes(surface)) throw new Error(`unknown surface ${surface}`);
const fixture = JSON.parse(await readFile(fixturePath, "utf8"));

globalThis.HTMLElement = ElementFake;
const element = (tag) => Object.assign(new ElementFake(tag), { dataset: {} });
globalThis.document = {
  body: element("body"), documentElement: element("html"),
  createElement: element, querySelector: () => element("div"),
};
globalThis.performance = { now: () => 0 };
// No cell runs a live session, so no cadence timer is due; none fires.
globalThis.window = { chrome: { webview: {} }, addEventListener() {},
  setTimeout() { return {}; }, clearTimeout() {} };

const inventory = fixture.views.default;
const TASK = inventory.summary.task_id;
const OTHER = `task-${"b".repeat(32)}`;
const EXECUTION_SESSION = "3".repeat(32);
const PLAN_REQUEST = "a".repeat(32);
const FOCUS = `node-${"c".repeat(32)}`;
const SIBLING = `node-${"d".repeat(32)}`;
const OPERATION = "operation-1";
const INVENTORY_NODE = fixture.detail.node_id;
// The offsets a window cell reads, and the searches the flow types.
const OFFSET = 256, NEWER_OFFSET = 512;
const FLOW_SEARCHES = new Set(["held", "newer-read"]);
// An executed sync task: both panes are reachable, Plan on "plan" and
// Inventory (its integrity review) on "verify".
const TASK_SUMMARY = { task_id: TASK, session_id: EXECUTION_SESSION, session_state: "completed",
  session_released: true, task_kind: "sync-plan", request_id: "4".repeat(32),
  plan_request_id: PLAN_REQUEST, session_kind: "sync-execution", execution_session_id: EXECUTION_SESSION };
const OTHER_SUMMARY = { task_id: OTHER, session_id: null, session_state: null, session_released: false,
  task_kind: null, request_id: null, plan_request_id: null, session_kind: null, execution_session_id: null };
const SESSION_CHANGE = { ...TASK_SUMMARY, session_id: "5".repeat(32), session_kind: "verify",
  request_id: "6".repeat(32) };

// A Plan-only task whose planning session is active and not yet released.
const PLAN_ACTIVE = { ...TASK_SUMMARY, session_id: "7".repeat(32), session_state: "active", session_released: false,
  session_kind: "sync-plan", request_id: PLAN_REQUEST, execution_session_id: null };

const PLAN_ONLY = { ...PLAN_ACTIVE, session_state: "completed", session_released: true };
const EXECUTING = { ...TASK_SUMMARY, session_state: "active", session_released: false };
const EXECUTION = { execution_revision: 1, session_id: EXECUTION_SESSION, result: null,
  failed_operation_count: 0, disk_capacity_failure_count: 0, has_successful_copied_files: true,
  gap: null, trash_location: null, refusal: null };
const unexecuted = { ...EXECUTION, execution_revision: 0, session_id: null };
const planExecution = () => cell.summary.session_kind === "sync-plan" ? unexecuted : server.execution ?? EXECUTION;
let server = null;
const planSummary = () => ({
  disposition: "opened", task_id: TASK, request_id: PLAN_REQUEST,
  view_revision: server.planRevision, selection_revision: 0, selection_state: planExecution().session_id === null ? "reviewing" : "committed",
  highlight_revision: 0, highlight_anchor_node_id: FOCUS, highlight_focus_node_id: FOCUS,
  highlight_focus_visible_index: 0, highlighted_count: 1,
  source_path: "C:\\source", target_path: "D:\\target",
  selected_operation_count: 1, selectable_operation_count: 1,
  scope_selected_operation_count: 1, scope_selectable_operation_count: 1, operation_count: 1,
  filter_counts: { all: 1, copy: 1, mkdir: 0, move: 0, rename: 0, update: 0, move_update: 0,
    trash: 0, delete: 0, noop: 0, blocked: 0, unsupported: 0, error: 0, notice: 0 },
  preflight_ready: true, preflight_refusal_count: 0, warning_count: 0,
  requires_destructive_confirmation: false, destructive_operation_count: 0,
  destructive_operation_counts: { update: 0, move_update: 0, trash: 0, delete: 0 },
  irreversible_operation_count: 0, irreversible_update_count: 0, required_bytes: "0",
  visible_row_count: 1000, matched_item_count: 1000, search_query: server.planQuery, filters: [],
  sort_column: "path", sort_direction: "ascending", collapsed_count: 0, execution: planExecution(),
});
// The execution facts once the host refused the execution.
const REFUSED_EXECUTION = { ...EXECUTION, execution_revision: 2, refusal: { origin: "preflight", codes: [] } };
const planRow = (nodeId, index, operationId) => ({
  node_id: nodeId, display: nodeId, depth: 0, is_container: false, visible_index: index,
  parent_visible_index: null, first_child_visible_index: null, position_in_set: index + 1,
  set_size: 1000, expanded: null, row_kind: "operation", operation_id: operationId,
  operation_kind: "copy", presentation_kind: "copy", prior_name: null, reason: null,
  blocked_reason: null, selection: "selected", highlighted: nodeId === FOCUS,
  selectable_operation_count: 1, selected_operation_count: 1, operation_count: 1, size: 1,
  mtime_ns: null, dependency_count: 0, risk: "none", move_peer_id: null, move_group: null,
  notice: null, selection_exclusion_reason: null, execution: null,
});
const planWindow = (revision, offset) => ({
  disposition: "current", view_revision: revision, highlight_revision: 0, offset, total: 1000,
  execution: planExecution(), rows: [planRow(FOCUS, offset, OPERATION), planRow(SIBLING, offset + 1, null)],
});
const inventorySummary = () => ({ ...inventory.summary, task_id: TASK, request_id: cell.summary.request_id,
  selected_file_count: Math.max(1, inventory.summary.selected_file_count ?? 0),
  view_revision: server.inventoryRevision, search_query: server.inventoryQuery });

const NEVER = () => new Promise(() => {});
// What the host answers each command, read when the command is sent.
const replies = {
  openPlanView: () => planSummary(),
  getPlanWindow: (_task, revision, offset) => planWindow(revision, offset),
  getPlanAnchor: () => ({ disposition: "current", index: 0 }),
  getPlanDetail: (_task, revision, nodeId) => ({ disposition: "current", view_revision: revision,
    node_id: nodeId, detail: {} }),
  getExecutionDetail: (_task, operationId, revision) => ({ disposition: "current",
    operation_id: operationId, execution_revision: revision }),
  updatePlanView: (_task, _revision, gesture) => {
    server.planRevision += 1;
    server.planQuery = gesture.searchQuery;
    return { ...planSummary(), disposition: "updated" };
  },
  openInventoryView: () => inventorySummary(),
  getInventoryWindow: (_task, revision, offset) => ({ ...inventory.window, view_revision: revision, offset }),
  getInventoryDetail: (_task, revision) => ({ ...fixture.detail, view_revision: revision }),
  updateInventoryView: (_task, _revision, gesture) => {
    server.inventoryRevision += 1;
    server.inventoryQuery = gesture.searchQuery;
    return { ...inventorySummary(), disposition: "updated" };
  },
};

let cell = null;
globalThis.flowBridge = (name, args) => {
  if (name === "startTaskDrain") {
    if (args[0] === TASK) cell.update = args[2];
    return () => {};
  }
  if (name === "whenBridgeApiReady" || name === "acknowledgeShellReady" || name === "markBridgeOperational") return;
  if (name === "echoReadiness") return { acknowledged: true };
  if (name === "listTasks") {
    cell.listed = true;
    return { tasks: [cell.summary, OTHER_SUMMARY, ...cell.others] };
  }
  if (name === "readSetup") return args[0] === undefined || args[0] === OTHER ? NEVER() : { snapshot: {
    setup_state: "frozen", task_kind: "sync-plan", options: null, source: null, target: null, plan_again: {},
  } };
  if (name === "planAgain") return new Promise((resolve, reject) => cell.starts.push({ resolve, reject }));
  // A witness that ends its Close holds the host's reply to reject it later.
  if (name === "closeTask") {
    cell.closeCalls += 1;
    return new Promise((_resolve, reject) => { cell.closeHeld = { reject, args }; });
  }
  // A highlight mutation's reply is held for the witness to lose.
  if (name === "mutateInventoryHighlight") return new Promise((_resolve, reject) => { cell.loseMutation = reject; });
  if (replies[name] === undefined) return Promise.reject(new Error(`unused bridge command ${name}`));
  // The offset the page already shows: a background refresh rereads it.
  const call = { name, args, shownOffset: cell.task === null ? null : review(cell.task)?.window?.offset };
  cell.calls.push(call);
  if (cell.holdForever?.(call)) {
    cell.holdForever = null;
    return NEVER();
  }
  if (cell.refuse?.(call)) {
    cell.refuse = null;
    return Promise.reject(new Error("refused reply"));
  }
  if (cell.refuseAll?.(call)) return Promise.reject(new Error("refused reply"));
  let value = replies[name](...args);
  // A host whose view moved on answers a window read for an older revision stale.
  if (cell.staleWindows && name === "getPlanWindow" && args[1] !== server.planRevision) {
    value = { ...value, disposition: "stale" };
  }
  for (const slot of ["hold", "extraHold"]) {
    if (!cell[slot]?.(call)) continue;
    cell[slot] = null;
    let resolve, reject;
    const promise = new Promise((accept, refuse) => { resolve = accept; reject = refuse; });
    cell[slot === "hold" ? "held" : "extra"] = { resolve, reject, call, value: { ...value, __held: true } };
    return promise;
  }
  return Promise.resolve(value);
};

const appSource = await readFile(join(assetRoot, "app.js"), "utf8");
const modules = await assetModules(assetRoot, {
  // Only the later review and table cases still need internal read triggers.
  "app.js": `${appSource}\nexport { requestReviewRead, PLAN_SURFACE, INVENTORY_SURFACE,
    readPlanDetail, refreshInventoryOverlay };\n`,
  "bridge.js": bridgeDouble("globalThis.flowBridge", assetRoot),
  "readiness.js": "export const installReadinessReceiver = () => ({ revision: () => 0, whenReceivedAfter: () => Promise.resolve('ready') });",
  "view_selector.js": `export const createViewSelector = (_name, change) => {
    globalThis.probe.pane = change;
    return { element: new HTMLElement('div'), render() {} };
  };`,
  "appearance.js": "export const installAppearanceReceiver = () => ({});",
  "theme.js": "export const installThemeCombobox = (root) => root; export const installThemeSelector = () => ({ open() {}, refresh() {}, invalidate() {} });",
  "settings.js": "export const installSetupDefaults = () => ({ open() {} });",
  "about.js": "export const installAboutNotices = () => ({ element: new HTMLElement('dialog') });",
  "execution_confirmation.js": "export const createExecutionConfirmation = () => ({ element: new HTMLElement('dialog'), show() {} });",
  "rail.js": `export const createTaskRail = (callbacks) => {
    globalThis.probe.rail(callbacks);
    return { element: new HTMLElement('nav'), render(...args) {
      globalThis.causeHolderCheck(args);
      globalThis.probe.render(...args);
      globalThis.probe.settingsOpen = args[3];
      globalThis.flowRendered();
    } };
  };`,
  "panels.js": `export const createWorkPanel = (...args) => {
    globalThis.probe.panels(...args);
    return { element: new HTMLElement('section'), render() {}, renderSettings() {} };
  };`,
});
const { causeCodes } = await modules.load("causes.js");
const { TaskCloseUncertainError } = await modules.load("bridge.js");
installCauseHolderCheck(causeCodes());

async function settle() {
  for (let index = 0; index < 24; index += 1) await new Promise((resolve) => setImmediate(resolve));
}

const plan = (task) => task.review.review;
const integrity = (task) => task.review.inventoryReview;
const review = surface === "plan" ? plan : integrity;
const focusedRow = (task) => plan(task).window.rows.find((row) => row.node_id === FOCUS);
const isLoad = (call) => call.name === (surface === "plan" ? "openPlanView" : "openInventoryView")
  && call.args[0] === TASK;
// A window read at a cell offset the page does not already show.
const isWindow = (name) => (call) => call.name === name && call.args[0] === TASK
  && [OFFSET, NEWER_OFFSET].includes(call.args[2]) && call.args[2] !== call.shownOffset;
const isSearch = (name, queries) => (call) => call.name === name && call.args[0] === TASK
  && queries.has(call.args[2]?.searchQuery);
// The rows the page shows: Plan's from the review, Inventory's as its
// window callback received them or from the review.
const shownWindow = (task) => surface === "plan" ? plan(task)?.window
  : cell.pageWindow ?? integrity(task)?.window;
const planWindowRead = (offset) => (_app, task) => {
  probe.pages.plan.onWindow(plan(task), offset, (window) => window.offset === offset, () => {});
};
const inventoryWindowRead = (offset) => async (_app, task) => {
  const page = await probe.pages.inventory.onWindow(integrity(task), offset);
  if (page !== null) cell.pageWindow = page.window;
};
// Each flow: the read it sends (anchored by arguments the cell controls), how
// it starts and starts again, and where an adopted reply lands.
const FLOWS = {
  plan: {
    load: { read: isLoad, start: (app, task) => app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated"),
      adopted: (task) => plan(task)?.summary?.__held === true },
    // The review's first read, when the task is first shown with no review.
    "first-load": { read: isLoad, first: true,
      start: (app, task) => app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated"),
      adopted: (task) => plan(task)?.summary?.__held === true },
    window: { read: isWindow("getPlanWindow"), start: planWindowRead(OFFSET), again: planWindowRead(NEWER_OFFSET),
      adopted: (task) => shownWindow(task)?.__held === true },
    detail: { read: (call) => call.name === "getPlanDetail" && call.args[2] === FOCUS,
      start: (app, task) => app.readPlanDetail(plan(task), focusedRow(task)),
      adopted: (task) => plan(task)?.planDetail?.response?.__held === true },
    "execution-detail": { read: (call) => call.name === "getExecutionDetail" && call.args[1] === OPERATION,
      start: (_app, task) => probe.pages.plan.onExecutionDetail(plan(task), focusedRow(task)),
      adopted: (task) => plan(task)?.executionDetail?.response?.__held === true },
    view: { read: isSearch("updatePlanView", FLOW_SEARCHES),
      start: (_app, task) => probe.pages.plan.onViewChange(plan(task), { searchQuery: "held" }),
      again: (_app, task) => probe.pages.plan.onViewChange(plan(task), { searchQuery: "newer-read" }),
      adopted: (task) => plan(task)?.summary?.__held === true },
  },
  inventory: {
    load: { read: isLoad, start: (app, task) => app.requestReviewRead(app.INVENTORY_SURFACE, task, "invalidated"),
      adopted: (task) => integrity(task)?.summary?.__held === true },
    "first-load": { read: isLoad, first: true,
      start: (app, task) => app.requestReviewRead(app.INVENTORY_SURFACE, task, "invalidated"),
      adopted: (task) => integrity(task)?.summary?.__held === true },
    window: { read: isWindow("getInventoryWindow"), start: inventoryWindowRead(OFFSET),
      again: inventoryWindowRead(NEWER_OFFSET), adopted: (task) => shownWindow(task)?.__held === true },
    detail: { read: (call) => call.name === "getInventoryDetail" && call.args[2] === INVENTORY_NODE,
      start: (_app, task) => probe.pages.inventory.onDetail(integrity(task), INVENTORY_NODE),
      adopted: (task) => integrity(task)?.detail?.response?.__held === true },
    view: { read: isSearch("updateInventoryView", FLOW_SEARCHES),
      start: (_app, task) => probe.pages.inventory.onViewChange(integrity(task), { searchQuery: "held" }),
      again: (_app, task) => probe.pages.inventory.onViewChange(integrity(task), { searchQuery: "newer-read" }),
      adopted: (task) => integrity(task)?.summary?.__held === true },
  },
}[surface];
const VIEW_COMMAND = surface === "plan" ? "updatePlanView" : "updateInventoryView";
const pages = () => probe.pages[surface];

// Each boundary returns null once applied, or the reason it cannot be.
const BOUNDARIES = {
  none: () => null,
  "select-other": () => { probe.select(OTHER); return null; },
  settings: () => { probe.settings(); return null; },
  pane: (_app, task) => {
    probe.pane(surface === "plan" ? "verify" : "plan");
    if (task.review.workPane !== (surface === "plan" ? "verify" : "plan")) throw new Error("pane switch refused");
    return null;
  },
  close: () => { probe.close(TASK); return null; },
  "newer-action": (_app, task, flow, entry) => {
    if (review(task) === null) return "no review exists yet to act on";
    if (flow === "view" && !entry) return "every other action on the review waits for the pending view change; a newer view gesture is newer-read";
    // A search typed into the same review; its own reply never arrives.
    cell.holdForever = isSearch(VIEW_COMMAND, new Set(["newer-action"]));
    pages().onViewChange(review(task), { searchQuery: "newer-action" });
    return null;
  },
  session: async () => { await listAgain(SESSION_CHANGE); return null; },
  "newer-read": (app, task, flow, entry) => {
    // Before an entry, the earlier read is still in flight.
    if (entry) cell.holdForever = FLOWS[flow].read;
    void (FLOWS[flow].again ?? FLOWS[flow].start)(app, task);
    return null;
  },
};

// The messages stored for the task: its causes and the flow's own review's.
function stored(task) {
  const view = {};
  const code = (value) => value?.code === "view_pending" ? null : value?.code ?? null;
  view.error = code(task.causes.error);
  view["inventory-error"] = code(task.causes.inventoryError);
  const shownReview = review(task);
  view.message = code(shownReview?.message);
  view.reload = code(shownReview?.reload?.message);
  view["plan-detail"] = shownReview?.planDetail?.state === "error" ? code(shownReview.planDetail.message) : null;
  view["execution-detail"] = shownReview?.executionDetail?.state === "error"
    ? code(shownReview.executionDetail.message) : null;
  view["inventory-detail"] = shownReview?.detail?.state === "error" ? "error" : null;
  return view;
}

let instance = 0;
async function runCell(flow, boundary, mode) {
  const spec = FLOWS[flow];
  const entry = mode === "entry";
  if (entry && spec.first) return { outcome: "n/a", reason: "a first load starts when the review is first shown; the load row covers entry" };
  const { app, task } = await freshReview(TASK_SUMMARY, spec.first ? spec.read : null, boundary === "session" ? 1 : 0);
  globalThis.flowRendered = () => {
    if (cell.released && spec.adopted(task)) cell.adopted = true;
  };
  if (!spec.first && (review(task) === null || review(task).pending !== null)) throw new Error("setup did not read the review");
  if (entry) {
    const reason = await BOUNDARIES[boundary](app, task, flow, true);
    if (reason !== null) return { outcome: "n/a", reason };
    await settle();
    const before = cell.calls.length;
    void spec.start(app, task);
    await settle();
    return { outcome: cell.calls.slice(before).some(spec.read) ? "sent" : "refused" };
  }
  if (!spec.first) {
    cell.hold = spec.read;
    void spec.start(app, task);
    await settle();
  }
  if (cell.held === null) throw new Error(`${flow} did not send its read`);
  const reason = await BOUNDARIES[boundary](app, task, flow, false);
  if (reason !== null) return { outcome: "n/a", reason };
  await settle();
  const before = stored(task);
  const sent = cell.calls.length;
  cell.released = true;
  if (mode === "success") cell.held.resolve(cell.held.value);
  else cell.held.reject(new Error("held reply failed"));
  await settle();
  if (spec.adopted(task)) cell.adopted = true;
  const after = stored(task);
  // Shown now: the task is selected, Settings is closed and its pane shows the flow's review.
  const visible = probe.selected === TASK && !probe.settingsOpen
    && (task.review.workPane === "verify") === (surface === "inventory");
  const later = cell.calls.slice(sent);
  const tokens = [cell.adopted ? "adopt" : "retire"];
  if (later.some(spec.read)) tokens.push("reread");
  if (spec.read !== isLoad && later.some(isLoad)) tokens.push("reload");
  if (Object.entries(after).some(([key, code]) => code !== null && code !== before[key])) tokens.push(visible ? "notice" : "latent");
  if (review(task)?.pending === "view") tokens.push("pending");
  if (review(task)?.queuedSearchQuery != null) tokens.push("queued");
  return { outcome: tokens.join("+") };
}

const unhandled = [];
process.on("unhandledRejection", (error) => { unhandled.push(String(error?.stack ?? error)); });
const cells = [];
for (const flow of Object.keys(FLOWS)) {
  for (const boundary of Object.keys(BOUNDARIES)) {
    for (const mode of ["success", "failure", "entry"]) {
      let result;
      try {
        result = await runCell(flow, boundary, mode);
      } catch (error) {
        result = { outcome: `error: ${error.message}` };
      }
      cells.push({ flow, boundary, mode, ...result });
    }
  }
}
// A search typed during a Plan load that merges into the shown review in place
// (a foreground window read holds the table) is sent when the load ends.
async function searchAfterMergedLoad() {
  const { app, task } = await freshReview();
  let mergedHeld = false;
  globalThis.flowRendered = () => { if (plan(task)?.summary?.__held === true) mergedHeld = true; };
  cell.hold = isWindow("getPlanWindow");
  planWindowRead(OFFSET)(app, task);
  await settle();
  cell.hold = isLoad;
  void app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  await settle();
  const load = cell.held;
  const shown = plan(task);
  pages().onViewChange(shown, { searchQuery: "typed-during-load" });
  await settle();
  const queued = shown.queuedSearchQuery;
  load.resolve(load.value);
  await settle();
  return { queued, merged: plan(task) === shown && mergedHeld,
    loading: task.review.reviewLoading,
    sent: cell.calls.some(isSearch("updatePlanView", new Set(["typed-during-load"]))) };
}
// A fresh app whose surface shows its review read.
// A first read to hold, if any, is held as the task is first shown.
async function freshReview(summary = TASK_SUMMARY, firstHold = null, refreshes = 0) {
  server = { planRevision: 0, planQuery: "", inventoryRevision: 0, inventoryQuery: "" };
  cell = { calls: [], held: null, released: false, adopted: false, task: null, pageWindow: null,
    summary, starts: [], others: [], closeCalls: 0 };
  // Each background Plan again completion triggers one host listing without
  // navigating away from the review or changing its own session.
  for (let index = 1; index <= refreshes; index += 1) {
    const id = String(index).padStart(32, "0");
    cell.others.push({ ...PLAN_ONLY, task_id: `task-${id}`, session_id: id, request_id: id,
      plan_request_id: id, session_released: false });
  }
  globalThis.probe = taskProbe();
  globalThis.flowRendered = () => {};
  const app = await import(`${modules.url("app.js")}?cell=${++instance}`);
  await settle();
  for (const other of cell.others) {
    probe.select(other.task_id);
    await settle();
    probe.pages.setup.onPlanAgain();
  }
  const task = cell.task = probe.task(TASK);
  cell.hold = firstHold;
  probe.select(TASK);
  await settle();
  if (surface === "inventory") { probe.pane("verify"); await settle(); }
  return { app, task };
}
async function listAgain(summary) {
  cell.listed = false;
  cell.summary = summary;
  const id = String(cell.others.length).padStart(32, "a");
  const child = { ...PLAN_ACTIVE, task_id: `task-${id}`, session_id: id, request_id: id, plan_request_id: id };
  cell.others.push(child);
  cell.starts.shift().resolve({ task_id: child.task_id, session_id: id, request_id: id });
  await settle();
  if (!cell.listed) throw new Error("Plan again did not refresh the task list");
}

function endPlanning() {
  cell.update({ update_type: "record" }, { session_id: PLAN_ACTIVE.session_id, session_state: "completed",
    lifecycle_state: "completed", phase: null, active_item: null, presentation: { item_percent: null } });
}

const sentSearches = (from) => cell.calls.slice(from).filter((call) => call.name === VIEW_COMMAND)
  .map((call) => call.args[2].searchQuery);

// The newest typed search wins: a view change fails with a search typed
// meanwhile (kept queued), then the user types a newer one.
async function newerSearchWins() {
  const { task } = await freshReview();
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  pages().onViewChange(review(task), { searchQuery: "abc" });
  await settle();
  // Its automatic reload fails too (U8), so the kept search stays queued.
  cell.refuse = isLoad;
  cell.held.reject(new Error("held reply failed"));
  await settle();
  const queued = review(task).queuedSearchQuery;
  const mark = cell.calls.length;
  pages().onViewChange(review(task), { searchQuery: "abcd" });
  await settle();
  return { queued, sent: sentSearches(mark), query: review(task).summary.search_query,
    queuedAfter: review(task).queuedSearchQuery };
}

// A search typed during a load, with Settings opened before the load ends, is
// sent when the user returns to the review.
async function searchAfterSettingsReturn() {
  const { app, task } = await freshReview();
  cell.hold = isLoad;
  void (surface === "plan" ? app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated") : app.requestReviewRead(app.INVENTORY_SURFACE, task, "invalidated"));
  await settle();
  pages().onViewChange(review(task), { searchQuery: "abc" });
  await settle();
  probe.settings();
  await settle();
  cell.held.resolve(cell.held.value);
  await settle();
  const queuedAtEnd = review(task)?.queuedSearchQuery ?? null;
  probe.select(TASK);
  await settle();
  if (surface === "inventory") { probe.pane("verify"); await settle(); }
  return { queuedAtEnd, sent: sentSearches(0), queuedAfter: review(task)?.queuedSearchQuery ?? null,
    query: review(task).summary.search_query };
}

// U8: a failed view change reads its review again once, by itself; the view
// unavailable message and Reload view appear only if that read fails too. A
// search typed meanwhile is sent once the read confirms the view.
async function viewFailureReloads(reloadFails) {
  const { task } = await freshReview();
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  pages().onViewChange(review(task), { searchQuery: "abc" });
  await settle();
  const mark = cell.calls.length;
  if (reloadFails) cell.refuse = isLoad;
  cell.held.reject(new Error("held reply failed"));
  await settle();
  const later = cell.calls.slice(mark);
  return { reloads: later.filter(isLoad).length, sent: sentSearches(mark),
    reload: review(task).reload?.message?.code ?? null, message: review(task).message?.code ?? null,
    loadError: loadError(task), queued: review(task).queuedSearchQuery, query: review(task).summary.search_query };
}
// U5: a search typed while a view change that keeps Follow (a collapse) is
// pending turns Follow off at once, and is queued.
async function searchDuringPendingViewLeavesFollow() {
  const { task } = await freshReview();
  review(task).follow.enabled = true;
  cell.hold = (call) => call.name === VIEW_COMMAND;
  pages().onViewChange(review(task), { collapseNodeId: surface === "plan" ? FOCUS : INVENTORY_NODE, collapsed: true });
  await settle();
  const before = { pending: review(task).pending, follow: review(task).follow.enabled };
  pages().onViewChange(review(task), { searchQuery: "abc" });
  await settle();
  return { before, follow: review(task).follow.enabled, queued: review(task).queuedSearchQuery };
}
// The surface's own load error, shown on the task's rail and status.
const loadError = (task) => (surface === "plan" ? task.causes.error : task.causes.inventoryError)?.code ?? null;
const loadsSince = (mark) => cell.calls.slice(mark).filter(isLoad).length;

// A view change whose delayed notice showed, then failed, leaves no notice once
// its automatic read succeeds.
async function delayedThenFailed() {
  const { task } = await freshReview();
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  cell.held.call.args[3]();
  await settle();
  const delayed = review(task).reload?.message?.code ?? null;
  const mark = cell.calls.length;
  cell.held.reject(new Error("held reply failed"));
  await settle();
  return { delayed, reloads: loadsSince(mark), reload: review(task).reload?.message?.code ?? null };
}

// U3/U10: task refreshes read no unconfirmed view, shown or not; only a
// return to it or Reload view does.
async function refreshesWhileUnconfirmed() {
  const results = {};
  for (const away of ["shown", "select-other", "settings", "close"]) {
    const { task } = await freshReview(TASK_SUMMARY, null, 5);
    cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
    pages().onViewChange(review(task), { searchQuery: "held" });
    await settle();
    cell.refuseAll = isLoad;
    cell.held.reject(new Error("held reply failed"));
    await settle();
    if (away === "select-other") probe.select(OTHER);
    else if (away === "settings") probe.settings();
    else if (away === "close") probe.close(TASK);
    await settle();
    const mark = cell.calls.length;
    for (let refresh = 0; refresh < 5; refresh += 1) { await listAgain(TASK_SUMMARY); }
    results[away] = loadsSince(mark);
  }
  return results;
}

// Plan: a view change that fails while a load runs is read again once that
// load ends.
async function failureDuringLoad() {
  const { app, task } = await freshReview();
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  cell.extraHold = isLoad;
  void app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  await settle();
  const mark = cell.calls.length;
  cell.held.reject(new Error("held reply failed"));
  await settle();
  const atFailure = { reloads: loadsSince(mark), reload: review(task).reload?.message?.code ?? null };
  cell.extra.resolve(cell.extra.value);
  await settle();
  return { atFailure, reloads: loadsSince(mark), reload: review(task).reload?.message?.code ?? null,
    unconfirmed: task.review.planViewUnconfirmed !== null };
}

// A view change fails while away; the read on return fails too. Only Reload
// view shows, for an ended session and (Plan) a running execution alike.
async function returnReadFails() {
  const results = {};
  // A running execution has no Verify pane to switch to (verifyPaneAvailable),
  // and its Inventory review is not read while it runs.
  const cases = [["ended", TASK_SUMMARY, "select-other"], ["ended", TASK_SUMMARY, "pane"],
    ...(surface === "plan" ? [["active", EXECUTING, "select-other"]] : [])];
  const [ownPane, otherPane] = surface === "plan" ? ["plan", "verify"] : ["verify", "plan"];
  for (const [session, summary, away] of cases) {
    const { task } = await freshReview(summary);
    cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
    pages().onViewChange(review(task), { searchQuery: "held" });
    await settle();
    if (away === "select-other") probe.select(OTHER);
    else probe.pane(otherPane);
    await settle();
    cell.held.reject(new Error("held reply failed"));
    await settle();
    cell.refuseAll = isLoad;
    const mark = cell.calls.length;
    if (away === "select-other") probe.select(TASK);
    else probe.pane(ownPane);
    await settle();
    results[`${session}-${away}`] = { shown: review(task) !== null, reloads: loadsSince(mark),
      reload: review(task)?.reload?.message?.code ?? null, loadError: loadError(task) };
  }
  return results;
}

// Plan: switching pane away and back while the automatic read runs ends with
// the view confirmed and the search typed meanwhile sent.
async function paneBounceDuringRecovery() {
  const { task } = await freshReview();
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  pages().onViewChange(review(task), { searchQuery: "abc" });
  await settle();
  cell.extraHold = isLoad;
  const mark = cell.calls.length;
  cell.held.reject(new Error("held reply failed"));
  await settle();
  probe.pane("verify");
  await settle();
  probe.pane("plan");
  await settle();
  cell.extra.resolve(cell.extra.value);
  await settle();
  return { reloads: loadsSince(mark), sent: sentSearches(mark), reload: review(task).reload?.message?.code ?? null,
    unconfirmed: task.review.planViewUnconfirmed !== null };
}

// Plan: the host applied the change but its reply was lost, so the window the
// review still shows is stale; the failed automatic read is the only one.
async function staleWindowFailure() {
  const { task } = await freshReview();
  cell.staleWindows = true;
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  cell.refuseAll = isLoad;
  const mark = cell.calls.length;
  cell.held.reject(new Error("held reply failed"));
  await settle();
  return { reloads: loadsSince(mark), reload: review(task).reload?.message?.code ?? null, loadError: loadError(task) };
}

// U8 while away: a view change that fails while its review is not shown reads
// nothing then; returning to the review reads it again and sends the search
// typed meanwhile.
async function viewFailureWhileAway() {
  const results = {};
  for (const away of ["select-other", "settings", "pane"]) {
    const { task } = await freshReview();
    cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
    pages().onViewChange(review(task), { searchQuery: "held" });
    await settle();
    pages().onViewChange(review(task), { searchQuery: "abc" });
    await settle();
    if (away === "select-other") probe.select(OTHER);
    else if (away === "settings") probe.settings();
    else probe.pane(surface === "plan" ? "verify" : "plan");
    await settle();
    const mark = cell.calls.length;
    cell.held.reject(new Error("held reply failed"));
    await settle();
    const loadsAway = cell.calls.slice(mark).filter(isLoad).length;
    const back = cell.calls.length;
    if (away === "pane") probe.pane(surface === "plan" ? "plan" : "verify");
    else {
      probe.select(TASK);
      await settle();
      if (surface === "inventory") probe.pane("verify");
    }
    await settle();
    results[away] = { loadsAway, loadsOnReturn: cell.calls.slice(back).filter(isLoad).length,
      sent: sentSearches(back), reload: review(task).reload?.message?.code ?? null };
  }
  return results;
}

// Plan, step 6 review read owner: Reload after a failed load reads once. On a
// session that ended before its release the failed load is the first one; on a
// released ended session a review was read before (base read nothing there).
async function reloadAfterFailedLoad() {
  const results = {};
  {
    const { task } = await freshReview(PLAN_ACTIVE, isLoad);
    endPlanning();
    cell.held.reject(new Error("held reply failed"));
    await settle();
    const failed = loadError(task);
    const mark = cell.calls.length;
    pages().onReloadPlan(task);
    await settle();
    results.endedUnreleased = { failed, reloads: loadsSince(mark), shown: review(task) !== null };
  }
  {
    const { app, task } = await freshReview();
    cell.refuse = isLoad;
    await app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
    await settle();
    const mark = cell.calls.length;
    pages().onReloadPlan(task);
    await settle();
    results.endedReleased = { reloads: loadsSince(mark), reload: review(task).reload?.message?.code ?? null };
  }
  return results;
}

// Plan: a view change fails while away and the session ends before its
// release; selecting the task again recovers the view (base left it unconfirmed).
async function returnRecoversUnreleased() {
  const { task } = await freshReview(PLAN_ACTIVE);
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  probe.select(OTHER);
  await settle();
  endPlanning();
  cell.held.reject(new Error("held reply failed"));
  await settle();
  const mark = cell.calls.length;
  probe.select(TASK);
  await settle();
  return { reloads: loadsSince(mark), unconfirmed: task.review.planViewUnconfirmed !== null };
}

// Plan: a first load retired by a pane switch reads on switching back (base
// left the Plan pane without a review).
async function paneBackAfterRetiredFirstLoad() {
  const { task } = await freshReview(TASK_SUMMARY, isLoad);
  probe.pane("verify");
  await settle();
  cell.held.resolve(cell.held.value);
  await settle();
  const retired = review(task) === null;
  const mark = cell.calls.length;
  probe.pane("plan");
  await settle();
  return { retired, reloads: loadsSince(mark), shown: review(task) !== null };
}

// Plan: returning to an unconfirmed view whose review session no longer
// matches recovers it; when that read fails only Reload view shows.
async function returnRecoveryAfterSessionChange() {
  const { task } = await freshReview(TASK_SUMMARY, null, 1);
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  probe.select(OTHER);
  await settle();
  cell.held.reject(new Error("held reply failed"));
  await settle();
  // The review was read for another session than the task's current one.
  await listAgain(SESSION_CHANGE);
  cell.refuseAll = isLoad;
  const mark = cell.calls.length;
  probe.select(TASK);
  await settle();
  return { reloads: loadsSince(mark), loadError: loadError(task), reload: review(task).reload?.message?.code ?? null };
}

// Plan: Reload view whose read merges into the shown review in place (a
// foreground window read holds the table) leaves no review_unavailable.
async function retryMergedInPlace() {
  const { app, task } = await freshReview();
  cell.refuse = isLoad;
  await app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  await settle();
  const shown = review(task);
  const before = shown.reload?.message?.code ?? null;
  cell.hold = isWindow("getPlanWindow");
  planWindowRead(OFFSET)(app, task);
  await settle();
  const mark = cell.calls.length;
  pages().onRetryOutcome(shown);
  await settle();
  return { before, reloads: loadsSince(mark), merged: review(task) === shown,
    reload: review(task).reload?.message?.code ?? null };
}

// M2-A13c step 6 commit 2a. Plan, U6: the host refuses the execution while a
// load runs; a forced load requested then is served after it and shows the
// refusal (base dropped the request).
async function forcedLoadDuringLoad() {
  const { app, task } = await freshReview();
  cell.hold = isLoad;
  void app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  await settle();
  server.execution = REFUSED_EXECUTION;
  const mark = cell.calls.length;
  void app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  await settle();
  const atRequest = loadsSince(mark);
  cell.held.resolve(cell.held.value);
  await settle();
  return { atRequest, reloads: loadsSince(mark), message: review(task).message?.code ?? null };
}

// Plan, U6: a load that merges into the shown review in place (a foreground
// window read holds the table) states the refusal its summary carries, as a
// fresh adoption does.
async function mergedLoadRefusal() {
  const { app, task } = await freshReview();
  const shown = review(task);
  cell.hold = isWindow("getPlanWindow");
  planWindowRead(OFFSET)(app, task);
  await settle();
  server.execution = REFUSED_EXECUTION;
  await app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  await settle();
  return { merged: review(task) === shown, message: review(task).message?.code ?? null };
}

// Plan: a load that merges in place with no refusal to state keeps a message
// written during the load (here a view change's conflict notice).
async function mergedKeepsMessage() {
  const { app, task } = await freshReview();
  const shown = review(task);
  cell.hold = isWindow("getPlanWindow");
  planWindowRead(OFFSET)(app, task);
  await settle();
  const { cause } = await modules.load("causes.js");
  const read = app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  shown.message = cause("plan_view_changed");
  await read;
  await settle();
  return { merged: review(task) === shown, message: review(task).message?.code ?? null };
}

// Plan: a load that fails while a foreground window read holds the table
// reports once and marks no window to reread (base reread the window, found it
// stale and forced a second load).
async function failedLoadOpensOnce() {
  const { app, task } = await freshReview();
  cell.hold = isWindow("getPlanWindow");
  planWindowRead(OFFSET)(app, task);
  await settle();
  cell.refuse = isLoad;
  const mark = cell.calls.length;
  await app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  await settle();
  // The host's view moves on, so a window reread would find the shown one stale.
  server.planRevision += 1;
  cell.staleWindows = true;
  cell.held.resolve(cell.held.value);
  await settle();
  return { opens: loadsSince(mark), reload: review(task).reload?.message?.code ?? null };
}

// Plan, U3: reads a pending Close stopped are served once the Close fails: a
// load in flight when the Close starts (its reply lands during the Close), and
// a task refresh asked for during the Close while no review is held.
async function closeFailureResumes() {
  const results = {};
  {
    const { app, task } = await freshReview();
    const before = review(task);
    cell.hold = isLoad;
    void app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
    await settle();
    probe.close(TASK);
    await settle();
    const mark = cell.calls.length;
    cell.held.resolve(cell.held.value);
    await settle();
    const retired = !(review(task)?.summary?.__held === true);
    cell.closeHeld.reject(new Error("close refused"));
    await settle();
    // Current: the served read replaced the review shown before the Close.
    results.loadInFlight = { retired, reloads: loadsSince(mark), loading: task.review.reviewLoading,
      current: review(task) !== before && review(task)?.summary?.__held !== true };
  }
  {
    const { task } = await freshReview(TASK_SUMMARY, isLoad, 1);
    cell.held.reject(new Error("first read failed"));
    await settle();
    probe.close(TASK);
    await settle();
    const mark = cell.calls.length;
    await listAgain(TASK_SUMMARY);
    const duringClose = loadsSince(mark);
    cell.closeHeld.reject(new Error("close refused"));
    await settle();
    results.refreshDuringClose = { duringClose, reloads: loadsSince(mark), shown: review(task) !== null };
  }
  return results;
}

// Inventory: a view change reply that lands after a Close started and failed
// with a checkable outcome is dropped; only the Close's action renew retires it.
async function viewReplyAfterFailedClose() {
  const { task } = await freshReview();
  cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
  pages().onViewChange(review(task), { searchQuery: "held" });
  await settle();
  probe.close(TASK);
  await settle();
  // An unresolved Close holds the review, so no return load replaces it.
  cell.closeHeld.args[2]({ canCheck: true, message: null, check: async () => {} });
  cell.closeHeld.reject(new TaskCloseUncertainError("close outcome unknown"));
  await settle();
  const closeBlocked = probe.views.get(TASK).closeBlockReason !== null;
  cell.held.resolve(cell.held.value);
  await settle();
  return { closeBlocked, adopted: review(task)?.summary?.__held === true };
}

// Inventory: a Close that fails with a checkable outcome holds the review, as
// on Plan, also when the Close's return read adopts a new one (a stored load
// failure is read on return, U10): no view change or integrity start is sent.
async function closeOutcomeHoldsAfterReturnRead() {
  const results = {};
  const bridge = globalThis.flowBridge;
  globalThis.flowBridge = (name, args) => {
    if (name !== "startInventoryIntegrity") return bridge(name, args);
    cell.calls.push({ name, args });
    return NEVER();
  };
  // Each gesture on its own review: either one sent would hold back the other.
  // returnReadFails: the return read fails too, so the review it began on stays.
  for (const key of ["withoutClose", "control", "storedFailure", "returnReadFails"]) for (const gesture of ["view", "start"]) {
    const { app, task } = await freshReview();
    if (key === "storedFailure" || key === "returnReadFails") {
      cell.refuse = isLoad;
      await app.requestReviewRead(app.INVENTORY_SURFACE, task, "invalidated");
      await settle();
    }
    const mark = cell.calls.length;
    if (key !== "withoutClose") {
      probe.close(TASK);
      await settle();
      cell.closeHeld.args[2]({ canCheck: true, message: null, check: async () => {} });
      if (key === "returnReadFails") cell.refuse = isLoad;
      cell.closeHeld.reject(new TaskCloseUncertainError("close outcome unknown"));
      await settle();
    }
    const returnReads = loadsSince(mark);
    const shown = integrity(task);
    const sent = cell.calls.length;
    if (gesture === "view") pages().onViewChange(shown, { searchQuery: "during-outcome" });
    else pages().onStart(shown, "verify", null);
    await settle();
    results[key] = { returnReads, sent: [...(results[key]?.sent ?? []),
      ...cell.calls.slice(sent).map((call) => call.name)
        .filter((name) => [VIEW_COMMAND, "startInventoryIntegrity"].includes(name))] };
  }
  globalThis.flowBridge = bridge;
  return results;
}

// Plan, U10: a first read that fails after Settings opens is not read again by
// task refreshes while Settings stays open; closing Settings reads it once.
async function firstReadUnderSettings() {
  await freshReview(TASK_SUMMARY, isLoad, 3);
  probe.settings();
  await settle();
  cell.refuseAll = isLoad;
  cell.held.reject(new Error("first read failed"));
  await settle();
  const mark = cell.calls.length;
  for (let index = 0; index < 3; index += 1) { await listAgain(TASK_SUMMARY); }
  const refreshes = loadsSince(mark);
  const closed = cell.calls.length;
  probe.select(TASK);
  await settle();
  cell.refuseAll = null;
  return { refreshes, onClose: loadsSince(closed) };
}

// M2-A13c step 6 commit 2b. U9: a load that fails beside the review it keeps
// shows only Reload view; U10: the stored failure is read again on a return or
// Reload view, never on a task refresh.
async function storedLoadFailure() {
  const { app, task } = await freshReview(TASK_SUMMARY, null, 3);
  const surfaceOf = surface === "plan" ? app.PLAN_SURFACE : app.INVENTORY_SURFACE;
  cell.refuse = isLoad;
  await app.requestReviewRead(surfaceOf, task, "invalidated");
  await settle();
  const failed = { loadError: loadError(task), reload: review(task)?.reload?.message?.code ?? null };
  let mark = cell.calls.length;
  for (let refresh = 0; refresh < 3; refresh += 1) { await listAgain(TASK_SUMMARY); }
  const refreshes = loadsSince(mark);
  probe.select(OTHER);
  await settle();
  // The return's read fails too, so Reload view has a failure to retry.
  cell.refuse = isLoad;
  mark = cell.calls.length;
  probe.select(TASK);
  await settle();
  const onReturn = loadsSince(mark);
  mark = cell.calls.length;
  if (surface === "plan") pages().onRetryOutcome(review(task));
  else pages().onReload(task);
  await settle();
  return { failed, refreshes, onReturn, onReload: loadsSince(mark),
    reload: review(task)?.reload?.message?.code ?? null, loadError: loadError(task) };
}

// Plan, U10: a failed first read is not retried by each task refresh (it was
// on every adoption); returning to the task reads it.
async function firstReadFailure() {
  const { task } = await freshReview(TASK_SUMMARY, isLoad, 3);
  cell.held.reject(new Error("first read failed"));
  await settle();
  const failed = loadError(task);
  let mark = cell.calls.length;
  for (let refresh = 0; refresh < 3; refresh += 1) { await listAgain(TASK_SUMMARY); }
  const refreshes = loadsSince(mark);
  probe.select(OTHER);
  await settle();
  mark = cell.calls.length;
  probe.select(TASK);
  await settle();
  return { failed, refreshes, onReturn: loadsSince(mark), shown: review(task) !== null };
}

// Plan, U9: Reload on a session that ended before its release, with a review
// held, fails: Reload view is the one message (base added plan_unavailable).
async function endedUnreleasedReloadFails() {
  const { task } = await freshReview(PLAN_ACTIVE);
  endPlanning();
  cell.refuse = isLoad;
  const mark = cell.calls.length;
  pages().onReloadPlan(task);
  await settle();
  return { reloads: loadsSince(mark), loadError: loadError(task), reload: review(task)?.reload?.message?.code ?? null };
}

// Inventory: a new Gap under the shown review, with no load running, rereads it
// at once (it only marked the view unconfirmed and waited for a refresh).
const gapSnapshot = (seq) => ({ session_id: EXECUTION_SESSION,
  session_state: "completed", lifecycle_state: "completed", session_progress: null, phase: "verify",
  active_item: null, gap_first_missed_seq: seq,
  presentation: { value: 100, determinate: true, indeterminate: false, item_percent: null } });
async function gapWhileShown() {
  const { task } = await freshReview();
  const mark = cell.calls.length;
  cell.update(null, gapSnapshot(1));
  await settle();
  return { reads: loadsSince(mark), unconfirmed: task.review.inventoryViewUnconfirmed };
}

// Inventory: a highlight mutation lost while a load runs invalidates the view
// only through its invalidation slot, so the load's adoption is unconfirmed
// and the review is read again after it.
async function lostMutationDuringLoad() {
  const { task } = await freshReview();
  // The table's keyboard travel names a row of the shown window.
  const row = integrity(task).window.rows[0];
  pages().onHighlight(integrity(task), "replace", row.node_id, true, row.visible_index, null);
  await settle();
  const sent = typeof cell.loseMutation === "function";
  // A Gap starts a load beside the pending mutation.
  cell.hold = isLoad;
  const mark = cell.calls.length;
  cell.update(null, gapSnapshot(1));
  await settle();
  cell.loseMutation(new Error("lost highlight reply"));
  await settle();
  const extra = cell.calls.length;
  const load = cell.held;
  cell.hold = isLoad;
  load?.resolve(load.value);
  await settle();
  const result = { sent, adoptedUnconfirmed: integrity(task)?.summary?.__held === true && task.review.inventoryViewUnconfirmed,
    readAgain: loadsSince(extra), reads: loadsSince(mark) };
  // Named for the read-token witness (test_frontend_static.py), which runs this probe alone.
  if (sent && !(result.adoptedUnconfirmed && result.readAgain === 1)) {
    throw new Error("a highlight mutation lost during a load reads the review again after it");
  }
  return result;
}

// Inventory: an overlay refresh retired by navigation keeps its demand, so the
// return reads the overlay again, as Plan's execution window refresh does.
async function overlayDemandAfterNavigation() {
  const { app, task } = await freshReview({ ...TASK_SUMMARY, task_kind: "inventory", session_kind: "verify",
    plan_request_id: null, execution_session_id: null });
  const overlay = (call) => call.name === "getInventoryWindow" && call.args[0] === TASK;
  cell.hold = overlay;
  void app.refreshInventoryOverlay(task);
  await settle();
  const held = cell.held;
  probe.select(OTHER);
  await settle();
  held?.resolve(held.value);
  await settle();
  const mark = cell.calls.length;
  probe.select(TASK);
  await settle();
  return { held: held !== null, onReturn: cell.calls.slice(mark).filter(overlay).length };
}

// U9: a stored Reload view, then a read that settles with its own "changed"
// message (on return, or on Reload view): that message is the only one.
const messages = (task) => ({ loadError: loadError(task), reload: review(task)?.reload?.message?.code ?? null,
  message: review(task)?.message?.code ?? null });
async function changedAfterStoredFailure(byReload) {
  const { app, task } = await freshReview();
  cell.refuse = isLoad;
  await app.requestReviewRead(surface === "plan" ? app.PLAN_SURFACE : app.INVENTORY_SURFACE, task, "invalidated");
  await settle();
  const failed = messages(task);
  // The retry's window read answers stale: the view changed meanwhile.
  const name = surface === "plan" ? "getPlanWindow" : "getInventoryWindow";
  const original = replies[name];
  replies[name] = (...args) => { replies[name] = original; return { ...original(...args), disposition: "stale" }; };
  if (byReload) {
    if (surface === "plan") pages().onReloadPlan(task); else pages().onReload(task);
    await settle();
  } else {
    probe.select(OTHER); await settle();
    probe.select(TASK); await settle();
  }
  replies[name] = original;
  return { failed, settled: messages(task) };
}

// U10: a stored Reload view belongs to its session; a new session's refresh
// reads its review (Inventory: a released verify session; Plan: an active execution).
async function newSessionAfterStoredFailure() {
  const { app, task } = await freshReview(surface === "plan" ? PLAN_ONLY : TASK_SUMMARY, null, 1);
  cell.refuse = isLoad;
  await app.requestReviewRead(surface === "plan" ? app.PLAN_SURFACE : app.INVENTORY_SURFACE, task, "invalidated");
  await settle();
  const mark = cell.calls.length;
  await listAgain(surface === "plan" ? EXECUTING : SESSION_CHANGE);
  return { reads: loadsSince(mark), ...messages(task) };
}

// U10: a failed first read (no review kept) belongs to its session too: a new
// session's refresh reads once and leaves no old message; within the same
// session only a return reads it.
async function firstReadFailureSessions() {
  const failFirst = async () => {
    const { task } = await freshReview(surface === "plan" ? PLAN_ONLY : TASK_SUMMARY, isLoad, 1);
    cell.held.reject(new Error("first read failed"));
    await settle();
    return { task, failed: loadError(task), kept: review(task) !== null };
  };
  let { task, failed, kept } = await failFirst();
  let mark = cell.calls.length;
  await listAgain(surface === "plan" ? EXECUTING : SESSION_CHANGE);
  const newSession = { reads: loadsSince(mark), ...messages(task) };
  ({ task } = await failFirst());
  mark = cell.calls.length;
  await listAgain(cell.summary);
  const refresh = loadsSince(mark);
  probe.select(OTHER); await settle();
  mark = cell.calls.length;
  probe.select(TASK); await settle();
  return { failed, kept, newSession, sameSession: { refresh, onReturn: loadsSince(mark) } };
}

// Plan, M2-A13c fix: Reload view (a stored failure) pressed while a selection
// change is pending is not lost: it is read once the selection settles, and
// the selection's own reply is adopted, so nothing stays pending.
async function reloadDuringSelection() {
  const bridge = globalThis.flowBridge;
  let selections = [];
  globalThis.flowBridge = (name, args) => name !== "mutatePlanSelection" ? bridge(name, args)
    : new Promise((resolve, reject) => { selections.push({ resolve, reject }); });
  try {
    const { app, task } = await freshReview(PLAN_ONLY);
    cell.refuse = isLoad;
    await app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
    await settle();
    const before = review(task).reload?.message?.code ?? null;
    pages().onSelect(review(task), focusedRow(task), false);
    await settle();
    const pendingAtReload = review(task).pending;
    const mark = cell.calls.length;
    pages().onRetryOutcome(review(task));
    await settle();
    const atReload = { reads: loadsSince(mark), pending: review(task).pending, ...messages(task) };
    let adopted = false;
    globalThis.flowRendered = () => { if (review(task)?.summary?.__selection === true) adopted = true; };
    selections[0].resolve({ ...replies.openPlanView(), disposition: "applied", __selection: true });
    await settle();
    globalThis.flowRendered = () => {};
    const settled = { reads: loadsSince(mark), adopted, pending: review(task).pending, ...messages(task) };
    selections = [];
    pages().onSelect(review(task), focusedRow(task), true);
    await settle();
    return { before, pendingAtReload, atReload, settled, selectsAgain: selections.length };
  } finally {
    globalThis.flowBridge = bridge;
  }
}

// Plan, M2-A13c fix: after a stored failure, a return read that finds the view
// changed says "Select the task to retry"; selecting the task (in place, or
// from another task) reads the review once and the message clears.
async function changedThenSelect() {
  const { app, task } = await freshReview(TASK_SUMMARY, null, 2);
  const original = replies.getPlanWindow;
  // A stored failure, then a return whose window read answers stale.
  const direct = async () => {
    cell.refuse = isLoad;
    await app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated"); await settle();
    replies.getPlanWindow = (...args) => { replies.getPlanWindow = original; return { ...original(...args), disposition: "stale" }; };
    probe.select(OTHER); await settle();
    probe.select(TASK); await settle();
    replies.getPlanWindow = original;
    return messages(task).message;
  };
  const results = {};
  for (const from of ["in-place", "other"]) {
    const changed = await direct();
    // U10: a task refresh does not read it.
    let mark = cell.calls.length;
    await listAgain(TASK_SUMMARY);
    const refreshes = loadsSince(mark);
    if (from === "other") { probe.select(OTHER); await settle(); }
    mark = cell.calls.length;
    probe.select(TASK); await settle();
    results[from] = { changed, refreshes, reads: loadsSince(mark), message: messages(task).message };
  }
  return results;
}

// Plan, M2-A13c review action helper: Reload view pressed on a view change's
// delayed notice retires the change (its reply is dropped) and leaves nothing
// pending. The review read shows the query if the host applied it; if not,
// search is open to type it again. A search typed while it was pending is sent
// after the read, and a later one at once.
async function reloadDuringPendingView() {
  const results = {};
  for (const host of ["applied", "unapplied", "typed"]) {
    const { task } = await freshReview();
    cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
    pages().onViewChange(review(task), { searchQuery: "held" });
    await settle();
    // The probe's host applies a view change when it is sent; this one never arrives.
    if (host === "unapplied") Object.assign(server, { planRevision: 0, planQuery: "" });
    cell.held.call.args[3]();
    await settle();
    const delayed = { pending: review(task).pending, reload: review(task).reload?.message?.code ?? null };
    if (host === "typed") { pages().onViewChange(review(task), { searchQuery: "typed" }); await settle(); }
    const mark = cell.calls.length;
    pages().onRetryOutcome(review(task));
    await settle();
    const atReload = { reads: loadsSince(mark), pending: review(task).pending, query: review(task).summary.search_query,
      ...messages(task) };
    pages().onViewChange(review(task), { searchQuery: "later" });
    await settle();
    cell.held.resolve(cell.held.value);
    await settle();
    results[host] = { delayed, atReload, sent: sentSearches(mark), pending: review(task).pending,
      query: review(task).summary.search_query, heldAdopted: review(task).summary.__held === true };
  }
  return results;
}

// Plan, M2-A13c review action helper: Reload view pressed on a move
// destination's delayed notice retires the reveal and leaves nothing pending;
// a later reveal and search are sent.
async function reloadDuringDelayedReveal() {
  const bridge = globalThis.flowBridge;
  const reveals = [];
  globalThis.flowBridge = (name, args) => name !== "revealPlanMove" ? bridge(name, args)
    : new Promise((resolve) => { reveals.push({ resolve, args }); });
  try {
    const { task } = await freshReview();
    pages().onRevealMove(review(task), SIBLING);
    await settle();
    reveals[0].args[3]();
    await settle();
    const delayed = { pending: review(task).pending, reload: review(task).reload?.message?.code ?? null };
    const mark = cell.calls.length;
    pages().onRetryOutcome(review(task));
    await settle();
    const atReload = { reads: loadsSince(mark), pending: review(task).pending, ...messages(task) };
    reveals[0].resolve({ summary: { ...planSummary(), __reveal: true }, index: 0 });
    await settle();
    const dropped = review(task).summary.__reveal !== true;
    const searched = cell.calls.length;
    pages().onViewChange(review(task), { searchQuery: "later" });
    await settle();
    pages().onRevealMove(review(task), SIBLING);
    await settle();
    return { delayed, atReload, dropped, sent: sentSearches(searched), revealsAgain: reveals.length - 1 };
  } finally {
    globalThis.flowBridge = bridge;
  }
}

// A merged Reload must keep the original Plan again outstanding, then let
// the user start another after the host refuses that first attempt.
async function reloadDuringPlanAgain() {
  const { app, task } = await freshReview();
  cell.refuse = isLoad;
  await app.requestReviewRead(app.PLAN_SURFACE, task, "invalidated");
  await settle();
  const shown = review(task);
  cell.hold = isWindow("getPlanWindow");
  planWindowRead(OFFSET)(app, task);
  await settle();
  pages().onPlanAgain(shown);
  await settle();
  const atStart = { sent: cell.starts.length, reload: shown.reload?.message?.code ?? null };
  const mark = cell.calls.length;
  pages().onRetryOutcome(shown);
  await settle();
  pages().onPlanAgain(shown);
  await settle();
  const atReload = { reads: loadsSince(mark), merged: review(task) === shown, sent: cell.starts.length };
  cell.starts[0].reject(new Error("plan again refused"));
  await settle();
  pages().onPlanAgain(review(task));
  await settle();
  return { atStart, atReload, afterRefusal: cell.starts.length };
}

// Plan, review action helper: a Close started during a delayed view change
// retires it and marks the view unconfirmed; when the Close is refused, the
// return reads the review once (U8) and no notice of the change stays.
async function closeDuringDelayedView() {
  const results = {};
  for (const notice of ["delayed", "pending"]) {
    const { task } = await freshReview();
    cell.hold = isSearch(VIEW_COMMAND, new Set(["held"]));
    pages().onViewChange(review(task), { searchQuery: "held" });
    await settle();
    if (notice === "delayed") cell.held.call.args[3]();
    await settle();
    probe.close(TASK);
    await settle();
    const mark = cell.calls.length;
    cell.closeHeld.reject(new Error("close refused"));
    await settle();
    results[notice] = { reads: loadsSince(mark), pending: review(task).pending,
      reload: review(task).reload?.message?.code ?? null, message: review(task).message?.code ?? null,
      unconfirmed: task.review.planViewUnconfirmed !== null };
  }
  return results;
}

// Inventory, review action helper: a Close during a pending selection retires
// it, so the reply cannot reopen the review or allow another Close.
async function closeDuringSelection() {
  const bridge = globalThis.flowBridge;
  const selections = [];
  globalThis.flowBridge = (name, args) => name !== "setInventorySelection" ? bridge(name, args)
    : new Promise((resolve) => { selections.push({ resolve }); });
  try {
    const { task } = await freshReview();
    const shown = integrity(task);
    pages().onSelect(shown, INVENTORY_NODE, false);
    await settle();
    const atSelect = { sent: selections.length, pending: shown.pending };
    probe.close(TASK);
    await settle();
    selections[0]?.resolve({ ...inventorySummary(), disposition: "applied" });
    await settle();
    const closeBlocked = probe.views.get(TASK).closeBlockReason !== null;
    probe.close(TASK);
    pages().onViewChange(integrity(task), { searchQuery: "after-selection" });
    await settle();
    return { atSelect, closeBlocked, closes: cell.closeCalls, searches: sentSearches(0) };
  } finally {
    globalThis.flowBridge = bridge;
  }
}

// The old reply arrives after the superseding transition has settled.
async function lateReply(flow, failure) {
  const { app, task } = await freshReview();
  cell.hold = flow.read;
  void flow.start(app, task);
  await settle();
  const old = cell.held;
  const mark = cell.calls.length;
  pages().onViewChange(review(task), { searchQuery: "latest" });
  await settle();
  if (flow === FLOWS.load) {
    probe.close(TASK);
    await settle();
    cell.closeHeld.reject(new Error("close refused"));
    await settle();
  }
  const before = shownWindow(task).view_revision;
  if (failure) old.reject(new Error("late failure"));
  else old.resolve(old.value);
  await settle();
  const current = review(task);
  return { reloads: loadsSince(mark), searches: sentSearches(mark), query: current.summary.search_query,
    before, after: shownWindow(task).view_revision, adoptedOld: flow.adopted(task),
    reload: current.reload?.message?.code ?? null };
}

const witnesses = {
  lateLoadAfterClose: [await lateReply(FLOWS.load, false), await lateReply(FLOWS.load, true)],
  lateWindowAfterView: [await lateReply(FLOWS.window, false), await lateReply(FLOWS.window, true)],
  viewFailureWhileAway: await viewFailureWhileAway(),
  viewFailureReloads: await viewFailureReloads(false),
  viewFailureReloadFails: await viewFailureReloads(true),
  delayedThenFailed: await delayedThenFailed(),
  refreshesWhileUnconfirmed: await refreshesWhileUnconfirmed(), returnReadFails: await returnReadFails(),
  storedLoadFailure: await storedLoadFailure(),
  changedOnReturn: await changedAfterStoredFailure(false), changedOnReload: await changedAfterStoredFailure(true),
  newSessionAfterStoredFailure: await newSessionAfterStoredFailure(),
  firstReadFailureSessions: await firstReadFailureSessions(),
  ...(surface === "plan" ? { searchAfterMergedLoad: await searchAfterMergedLoad(),
    failureDuringLoad: await failureDuringLoad(),
    staleWindowFailure: await staleWindowFailure(),
    firstReadFailure: await firstReadFailure(), endedUnreleasedReloadFails: await endedUnreleasedReloadFails(),
    paneBounceDuringRecovery: await paneBounceDuringRecovery(), reloadAfterFailedLoad: await reloadAfterFailedLoad(),
    returnRecoversUnreleased: await returnRecoversUnreleased(),
    paneBackAfterRetiredFirstLoad: await paneBackAfterRetiredFirstLoad(),
    returnRecoveryAfterSessionChange: await returnRecoveryAfterSessionChange(),
    retryMergedInPlace: await retryMergedInPlace(), forcedLoadDuringLoad: await forcedLoadDuringLoad(),
    mergedLoadRefusal: await mergedLoadRefusal(), mergedKeepsMessage: await mergedKeepsMessage(), failedLoadOpensOnce: await failedLoadOpensOnce(),
    closeFailureResumes: await closeFailureResumes(), firstReadUnderSettings: await firstReadUnderSettings(),
    reloadDuringSelection: await reloadDuringSelection(), changedThenSelect: await changedThenSelect(),
    reloadDuringPendingView: await reloadDuringPendingView(),
    reloadDuringDelayedReveal: await reloadDuringDelayedReveal(),
    reloadDuringPlanAgain: await reloadDuringPlanAgain(), closeDuringDelayedView: await closeDuringDelayedView() } : {
    closeDuringSelection: await closeDuringSelection(), gapWhileShown: await gapWhileShown(), lostMutationDuringLoad: await lostMutationDuringLoad(),
    overlayDemandAfterNavigation: await overlayDemandAfterNavigation(), viewReplyAfterFailedClose: await viewReplyAfterFailedClose(),
    closeOutcomeHoldsAfterReturnRead: await closeOutcomeHoldsAfterReturnRead() }),
  newerSearchWins: await newerSearchWins(),
  searchDuringPendingViewLeavesFollow: await searchDuringPendingViewLeavesFollow(),
  searchAfterSettingsReturn: await searchAfterSettingsReturn(),
};
process.stdout.write(JSON.stringify({ surface, cells, unhandled, witnesses }));
