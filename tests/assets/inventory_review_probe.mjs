import { ReviewElement } from "./fake_dom.mjs";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { assetModules, reviewProbeAssets } from "./asset_modules.mjs";
import { blank, viewportBridgeSource, viewportSetup, viewportShell } from "./viewport_bridge.mjs";
import { assertSameNode, assertReviewDirections } from "./fake_dom_assertions.mjs";
import { liveSnapshot, taskAssign, taskFixture, taskWith, terminalSnapshot } from "./task_fixture.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";

process.env.TZ = "UTC";

class Style {
  constructor() { this.values = new Map(); }
  setProperty(key, value) { this.values.set(key, String(value)); }
  set blockSize(value) { this.setProperty("block-size", value); }
  get blockSize() { return this.values.get("block-size"); }
}
class ElementFake extends ReviewElement {
  get parentNode() { return this.parentElement; }
  constructor(tag, ownerDocument) {
    super();
    this.tagName = tag.toUpperCase(); this.ownerDocument = ownerDocument;
    this.children = []; this.parentElement = null; this.listeners = new Map(); this.captureListeners = new Map();
    this.dataset = {}; this.attributes = new Map(); this.style = new Style();
    this.className = ""; this.value = ""; this.textContent = "";
    this.hidden = false; this.disabled = false; this.scrollTop = 0; this.clientHeight = 280;
    this.classList = {
      add: (...values) => { this.className = [...new Set([...this.className.split(" "), ...values])].join(" "); },
      contains: (value) => this.className.split(" ").includes(value),
      toggle: (value, enabled) => {
        const values = new Set(this.className.split(" "));
        if (enabled) values.add(value); else values.delete(value);
        this.className = [...values].join(" ");
      },
    };
  }
  append(...values) {
    for (const value of values) {
      value.remove(); value.parentElement = this; this.children.push(value);
    }
  }
  replaceChildren(...values) {
    for (const child of this.children) {
      child.detachCount = (child.detachCount ?? 0) + 1;
      child.parentElement = null;
    }
    this.children = []; this.append(...values);
  }
  getBoundingClientRect() { return { left: 16, right: 176, height: 32, top: 200, bottom: 232, width: 160 }; }
  querySelector(selector) {
    return this.children.find((value) => value.classList.contains(selector.slice(1)))
      ?? this.children.map((value) => value.querySelector(selector)).find(Boolean) ?? null;
  }
  remove() {
    if (this.parentElement !== null) {
      this.detachCount = (this.detachCount ?? 0) + 1;
      this.parentElement.children = this.parentElement.children.filter((value) => value !== this);
    }
    this.parentElement = null;
  }
  addEventListener(key, value, options) {
    const listeners = options === true || options?.capture ? this.captureListeners : this.listeners;
    listeners.set(key, [...(listeners.get(key) ?? []), value]);
  }
  removeEventListener(key, value, options) {
    const listeners = options === true || options?.capture ? this.captureListeners : this.listeners;
    listeners.set(key, (listeners.get(key) ?? []).filter(item => item !== value));
  }
  setAttribute(key, value) { this.attributes.set(key, String(value)); }
  getAttribute(key) { return this.attributes.get(key) ?? null; }
  removeAttribute(key) { this.attributes.delete(key); }
  // Reflects the title attribute as a browser does.
  get title() { return this.attributes.get("title") ?? ""; }
  set title(value) { this.attributes.set("title", String(value)); }
  focus() {
    document.activeElement = this; this.dispatch("focus");
    for (const callback of documentListeners.get("focusin") ?? []) callback({target:this});
  }
  dispatch(key, fields = {}) {
    const event = { type: key, target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; },
      stopPropagation() { this.stopped = true; }, ...fields };
    const path = [];
    for (let node=this; node !== null; node=node.parentElement) path.push(node);
    // A browser runs the document's capture listeners first.
    for (const callback of documentCaptureListeners.get(key) ?? []) callback(event);
    for (const node of [...path].reverse()) {
      for (const callback of node.captureListeners.get(key) ?? []) callback(event);
      if (event.stopped) return;
    }
    for (const node of path) {
      for (const callback of node.listeners.get(key) ?? []) callback(event);
      if (event.stopped) return;
    }
  }
  click() {
    if (this.disabled) return;
    const checkbox = this.tagName === "INPUT" && this.type === "checkbox";
    if (checkbox) this.checked = !this.checked;
    this.dispatch("click");
    if (checkbox) this.dispatch("change");
  }
}
const frames = [];
const observers = [];
const documentListeners = new Map();
const documentCaptureListeners = new Map();
const viewListeners = new Map();
const captures = (options) => options === true || options?.capture === true;
globalThis.document = {
  addEventListener(key, callback, options) {
    documentListeners.set(key, [...(documentListeners.get(key) ?? []), callback]);
    if (captures(options)) documentCaptureListeners.set(key, [...(documentCaptureListeners.get(key) ?? []), callback]);
  },
  removeEventListener(key, callback, options) {
    documentListeners.set(key, (documentListeners.get(key) ?? []).filter((value) => value !== callback));
    if (captures(options)) documentCaptureListeners.set(key, (documentCaptureListeners.get(key) ?? []).filter((value) => value !== callback));
  },
  activeElement: null,
  createElement(tag) { return new ElementFake(tag, this); },
  defaultView: {
    innerHeight: 800,
    innerWidth: 1280,
    addEventListener(key, callback) { viewListeners.set(key, [...(viewListeners.get(key) ?? []), callback]); },
    removeEventListener(key, callback) { viewListeners.set(key, (viewListeners.get(key) ?? []).filter((value) => value !== callback)); },
    requestAnimationFrame(callback) { frames.push(callback); },
    ResizeObserver: class {
      constructor(callback) { this.callback = callback; this.disconnected = false; observers.push(this); }
      observe() {} disconnect() { this.disconnected = true; }
    },
  },
};
globalThis.window = document.defaultView;
document.body = new ElementFake("body", document);
globalThis.getComputedStyle = () => ({fontSize: "16px"});
globalThis.Element = ElementFake;
globalThis.HTMLElement = ElementFake;
const timers = new Map();
let timerId = 0;
globalThis.setTimeout = (callback, delay) => { timers.set(++timerId, { callback, delay }); return timerId; };
globalThis.clearTimeout = (id) => { timers.delete(id); };
const assetRoot = process.argv[2];
const modules = await assetModules(assetRoot);
const reviewStatusUrl = modules.url("review_status.js");
const { createInventoryReviewPanel: createPanel } = await modules.load("inventory_review.js");
const { cause, causeCodes, wording } = await modules.load("causes.js");
const { slot } = await modules.load("read_token.js");
// Every app render's message holders are null or table causes (cause_holders.mjs).
installCauseHolderCheck(causeCodes());
const createInventoryReviewPanel = (...args) => {
  const panel = createPanel(...args);
  return { ...panel, render(task, view) { panel.render(task, view); assertReviewDirections(panel.element, view?.bulkResumeAvailable === true); } };
};
const fixture = JSON.parse(await readFile(process.argv[3], "utf8"));
const viewChanges = [], details = [], pages = [], reloads = [], refreshes = [], visibility = [], checks = [];
const edits = [], selections = [], starts = [], controls = [], localClicks = [];
let pendingPage;
const pane = createInventoryReviewPanel({
  onViewChange: (...args) => viewChanges.push(args),
  onHighlight: (...args) => localClicks.push(args),
  onDetail: (...args) => details.push(args),
  onWindow: (...args) => { pages.push(args); return new Promise((resolve) => { pendingPage = resolve; }); },
  onReload: (task) => reloads.push(task),
  onRefresh: (...args) => refreshes.push(args),
  onEditSetup: (...args) => edits.push(args),
  onVisibility: (...args) => visibility.push(args),
  onSelect: (...args) => selections.push(args),
  onStart: (...args) => starts.push(args),
  onControl: (...args) => controls.push(args),
  onCheckOutcome: (task) => checks.push(task),
});
const review = { ...fixture.views.default, pending: null, message: null, detail: null, queuedSearchQuery: null, scrollTop: 0,
  action: slot("review-action") };
const permanentPointerListeners = (documentListeners.get("pointerdown") ?? []).length;
const task = taskFixture({ taskId: "inventory", taskKind: "inventory", sessionState: "completed", inventoryReview: review,
  requestId: fixture.views.default.summary.request_id,
  inventoryLoading: false, close: null, inventoryError: null, sessionReleased: true,
  inventoryViewUnconfirmed: false, inventoryAction: null });
// Controls follow the live snapshot's capabilities and wording its lifecycle.
const setControl = (value, state) => {
  value.snapshot.snapshot = { session_id: value.snapshot.sessionId, session_state: "active", phase: "verify", terminal_result: null,
    presentation: { value: 0, determinate: false, indeterminate: false },
    lifecycle_state: state === "held" ? "paused" : state, session_progress: state === "held" ? "none" : "continuation",
    can_pause: state === "running", can_resume: ["paused", "held"].includes(state), can_stop: state !== "canceling" };
};
const walk = (root) => [root, ...root.children.flatMap(walk)];
const find = (predicate) => walk(pane.element).find(predicate);
const action = (key) => find((value) => value.dataset.action === key);
const rowElements = () => walk(pane.element).filter((value) => value.getAttribute("role") === "treeitem");
const rowElement = (nodeId) => rowElements().find((value) => value.dataset.nodeId === nodeId);
const rowSelection = (nodeId) => walk(rowElement(nodeId))
  .find((value) => value.dataset.action === "inventory-select-row");
const text = (root) => [root.textContent, ...root.children.map(text)].join(" ");
const tick = async () => { await Promise.resolve(); await Promise.resolve(); };
pane.render(task);
assert.equal(review.activeNodeId ?? null, null, "a fresh review marks no row before focus or input");
assert.equal(rowElements().some((value) => value.dataset.active !== undefined), false);
const statusLine = find((value) => value.classList.contains("nami-plan-review__status"));
const statusSummary = find((value) => value.classList.contains("nami-plan-review__status-summary"));
const progressTrack = find((value) => value.classList.contains("nami-plan-review__progress"));
const statusCard = find((value) => value.classList.contains("nami-plan-review__summary"));
assert.equal(statusLine.parentElement.children.filter(value => value.tagName === "P").length, 2);
assert.equal(walk(statusCard).some(value => Object.hasOwn(value.dataset, "inventoryTaskFacts")
  || Object.hasOwn(value.dataset, "inventoryIntegrityFacts")), false, "selection and result counts live only in Details");
assert.doesNotMatch(statusSummary.textContent, /visible rows/);
assert.doesNotMatch(statusLine.textContent, /Current scan:|completed/);
assert.equal(progressTrack.hidden, false, "terminal track remains visible without inventing a percentage");
assert.equal(progressTrack.classList.contains("nami-progress--indeterminate"), false);
task.review.inventoryLoading = true;
pane.render(task);
assert.equal(find((value) => value.classList.contains("nami-plan-review__status")), statusLine);
assert.match(statusLine.textContent, /Loading inventory view…/);
assert.equal(progressTrack.classList.contains("nami-progress--indeterminate"), false,
  "reading a retained view does not animate completed task work");
task.review.inventoryLoading = false;
task.snapshot.sessionState = "active";
pane.render(task);
assert.equal(progressTrack.classList.contains("nami-progress--indeterminate"), true,
  "a scan without totals uses the shared indeterminate class");
task.snapshot.sessionId = "a".repeat(32);
task.snapshot.snapshot = { session_id: task.snapshot.sessionId, session_state: "active", phase: "inventory",
  presentation: { value: 37, determinate: true, indeterminate: false,
    items_done: 37, items_total: 100 }, terminal_result: null };
pane.render(task);
assert.equal(progressTrack.classList.contains("nami-progress--indeterminate"), false);
assert.equal(progressTrack.style.values.get("--nami-progress-value"), "37%");
task.snapshot.snapshot = { ...task.snapshot.snapshot, session_state: "completed" };
task.snapshot.sessionState = "completed";
pane.render(task);
assert.equal(progressTrack.hidden, false);
assert.equal(progressTrack.style.values.get("--nami-progress-value"), "37%",
  "terminal presentation retains the supplied value instead of fabricating 100%");
task.snapshot.snapshot = null;
pane.render(task);
action("inventory-refresh").click();
assert.deepEqual(refreshes.at(-1), [review, null, action("inventory-refresh")]);
{
  // Edit setup, as on the Plan page, but only for an Integrity task: a Sync
  // task's Setup is edited from its Plan (M2-B9a).
  const edit = action("edit-setup");
  assert.deepEqual([edit.hidden, edit.ariaLabel, edit.title], [true, "Edit setup", "Edit setup"]);
  task.attempts.start.form = { attempt: null, setup: { can_edit: true } };
  pane.render(task);
  assert.deepEqual([edit.hidden, edit.disabled], [false, true]);
  pane.render(task, { canEditSetup: true });
  edit.click();
  assert.deepEqual(edits, [[task, edit]]);
  review.pending = "view";
  pane.render(task, { canEditSetup: true });
  assert.equal(edit.disabled, true);
  review.pending = null;
  const withoutScan = createInventoryReviewPanel({});
  task.review.inventoryReview = null;
  task.snapshot.sessionState = "canceled";
  withoutScan.render(task, { canEditSetup: true });
  const offered = walk(withoutScan.element).find((value) => value.dataset.action === "edit-setup");
  assert.deepEqual([offered.hidden, offered.disabled], [false, false], "a scan stopped before a result keeps it");
  task.review.inventoryReview = review;
  task.snapshot.sessionState = "active";
  pane.render(task, { canEditSetup: true });
  assert.equal(edit.hidden, true);
  Object.assign(task.snapshot, { sessionState: "completed", taskKind: "sync-plan" });
  pane.render(task, { canEditSetup: true });
  assert.equal(edit.hidden, true);
  task.snapshot.taskKind = "inventory";
  task.attempts.start.form = null;
  pane.render(task);
}
assert.equal(rowElements().length, fixture.views.default.window.rows.length);
assert.deepEqual(walk(pane.element).filter((value) => value.dataset.nodeId !== undefined), rowElements(),
  "data-node-id uniquely identifies Inventory rows");
assert.equal(find((value) => value.getAttribute("role") === "tree").tabIndex, 0);
const selectionVisuals = walk(pane.element).filter((value) => value.tagName === "INPUT" && value.type === "checkbox");
assert.equal(selectionVisuals.length, rowElements().length + 1);
const locationSelection = action("inventory-select-location");
assert.equal(locationSelection.checked, review.summary.selection === "all");
assert.equal(locationSelection.indeterminate, review.summary.selection === "partial");
assert.equal(locationSelection.disabled, review.summary.selectable_file_count === 0);
for (const row of review.window.rows) {
  const checkbox = rowSelection(row.node_id);
  assert.equal(checkbox.checked, row.selection === "all");
  assert.equal(checkbox.indeterminate, row.selection === "partial");
  assert.equal(checkbox.disabled, !row.selectable);
}
const beforeSelectionClick = [viewChanges.length, details.length, refreshes.length, visibility.length];
locationSelection.checked = false;
locationSelection.dispatch("change");
assert.deepEqual(selections.at(-1), [review, null, false]);
const selectableRow = review.window.rows.find((row) => row.selectable);
const selectableCheckbox = rowSelection(selectableRow.node_id);
const detailCount = details.length;
selectableCheckbox.checked = false;
selectableCheckbox.dispatch("change");
assert.deepEqual(selections.at(-1), [review, selectableRow, false]);
assert.equal(details.length, detailCount, "checkbox change cannot activate the tree row");
assert.deepEqual([viewChanges.length, details.length, refreshes.length, visibility.length], beforeSelectionClick);
assert.match(action("inventory-select-location").ariaLabel, /matching files.*collapsed and off-window/i);
assert.match(selectableCheckbox.ariaLabel, /matching files.*collapsed and off-window|Select file/);
assert.match(find((value) => Object.hasOwn(value.dataset, "inventoryTaskFacts")).textContent,
  new RegExp(`^${review.summary.selected_file_count} of ${review.summary.selectable_file_count} files selected`));
const taskFacts = find((value) => Object.hasOwn(value.dataset, "inventoryTaskFacts")).textContent;
assert.ok(taskFacts.includes(`${review.summary.rollup.domain_count} items`));
assert.equal((taskFacts.match(/\bfiles\b/g) ?? []).length, 1, "task facts omit only the repeated file count");
assert.ok(taskFacts.includes(" · "), "task facts retain the item/size rollup");
assert.equal(action("inventory-baseline").disabled, review.summary.selected_file_count === 0);
const originalSummary = review.summary;
const originalWindow = review.window;
review.summary = {...review.summary, selected_file_count:review.summary.selectable_file_count,
  hidden_selected_file_count:0, selection:"all"};
review.window = {...review.window, rows:review.window.rows.map(row => row.selectable
  ? {...row, selection:"all"} : row)};
pane.render(task);
assert.equal(action("inventory-baseline").disabled, false);
action("inventory-baseline").click();
assert.deepEqual(starts.at(-1).slice(0, 2), [review, "baseline"]);
const baselineTrigger = action("inventory-baseline-menu");
const baselinePopup = find(value => value.ariaLabel === "Baseline actions");
baselineTrigger.parentElement.getBoundingClientRect = () => ({left:32, right:164, top:200, bottom:232, width:132, height:32});
baselineTrigger.click();
assert.equal(baselineTrigger.ariaExpanded, "true");
assert.equal(baselinePopup.hidden, false);
assert.equal(baselinePopup.style.values.get("inline-size"), "132px");
assert.equal(baselinePopup.style.values.get("left"), "32px");
baselinePopup.dispatch("keydown", {key:"Escape"});
assert.equal(baselineTrigger.ariaExpanded, "false");
assertSameNode(document.activeElement, baselineTrigger);
baselineTrigger.dispatch("keydown", {key:"ArrowDown"});
action("inventory-rebaseline").click();
assert.deepEqual(starts.at(-1), [review, "rebaseline", baselineTrigger]);
assert.equal(baselinePopup.hidden, true);
baselineTrigger.click();
const staleRebaseline = action("inventory-rebaseline");
const beforeStaleRebaseline = starts.length;
review.pending = "selection";
pane.render(task);
assert.equal(baselinePopup.hidden, true);
staleRebaseline.click();
assert.equal(starts.length, beforeStaleRebaseline);
review.pending = null;
pane.render(task);
assert.equal(action("inventory-refresh").textContent, "");
assert.equal(action("inventory-refresh").ariaLabel, "Refresh inventory");
assert.equal(action("inventory-refresh").classList.contains("nami-button--primary"), false);
assert.equal(action("inventory-verify").classList.contains("nami-button--primary"), true);
task.snapshot.sessionId = "b".repeat(32);
task.snapshot.sessionKind = "verify";
task.snapshot.sessionState = "active";
task.snapshot.sessionReleased = false;
setControl(task, "running");
review.summary = originalSummary;
review.window = originalWindow;
pane.render(task);
// The shared status card (review_status.js): one Pause/Resume toggle, and a
// Cancel that arms first because Verify can be paused instead.
const toggle = find((value) => value.dataset.control === "pause-resume");
const cancelControl = find((value) => value.dataset.control === "cancel");
const controlGroup = toggle.parentElement;
assert.equal(controlGroup.hidden, false);
assert.equal(toggle.dataset.action, "inventory-pause");
for (const [control, label] of [[toggle, "Pause verification"], [cancelControl, "Cancel verification"]]) {
  assert.equal(control.textContent, "");
  assert.equal(control.ariaLabel, label);
  assert.equal(control.title, label);
}
assert.equal(action("inventory-resume"), undefined, "Pause and Resume share one toggle");
toggle.click();
assert.deepEqual(controls.at(-1), [review, "pause"]);
pane.render(taskWith(task, { inventoryReview: null, inventoryLoading: true }));
assert.deepEqual([controlGroup.hidden, toggle.disabled], [false, false]);
toggle.click();
assert.deepEqual(controls.at(-1), [null, "pause"], "live Verify controls survive eviction");
task.attempts.inventoryAction = {pending:false, accepted:true};
pane.render(task);
assert.equal(toggle.disabled, true,
  "an accepted control remains visibly owned until live state changes");
assert.equal(cancelControl.disabled, true);
task.attempts.inventoryAction = null;
setControl(task, "pausing");
pane.render(task);
assert.deepEqual([toggle.disabled, toggle.dataset.action], [true, "inventory-pause"],
  "pausing keeps the toggle unavailable until the checkpoint settles");
setControl(task, "paused");
pane.render(task);
assert.deepEqual([controlGroup.hidden, toggle.dataset.action, toggle.ariaLabel], [false, "inventory-resume", "Resume verification"]);
assert.equal(walk(toggle).find(value => value.classList.contains("nami-icon--play-filled")).ariaHidden, "true");
toggle.click();
assert.deepEqual(controls.at(-1), [review, "resume"]);
const controlsBeforeCancel = controls.length;
cancelControl.click();
assert.equal(controls.length, controlsBeforeCancel, "Verify's first Cancel only arms");
assert.deepEqual([cancelControl.ariaLabel, cancelControl.ariaPressed], ["Confirm cancellation", "true"]);
cancelControl.click();
assert.deepEqual(controls.at(-1), [review, "cancel"]);
setControl(task, "held");
pane.render(task);
assert.deepEqual([controlGroup.hidden, toggle.dataset.action], [false, "inventory-resume"], "a held activity offers Resume");
assert.match(statusLine.textContent, /Verification was paused before it started\. Resume when ready\./);
task.snapshot.sessionKind = "inventory";
pane.render(task);
assert.deepEqual([controlGroup.hidden, toggle.hidden, cancelControl.disabled, cancelControl.ariaLabel],
  [false, true, false, "Cancel inventory scan"], "a held scan offers Cancel and no page Resume");
assert.match(statusLine.textContent, /Inventory scan was paused before it started\./,
  "a held scan points to the rail's Resume all");
task.snapshot.sessionKind = "verify";
setControl(task, "running");
task.snapshot.snapshot.can_pause = false;
pane.render(task);
assert.equal(toggle.disabled, true, "Pause follows can_pause, not the running label");
setControl(task, "canceling");
pane.render(task);
assert.equal(cancelControl.disabled, true, "Cancel follows can_stop");
{
  // An active Verify with its review loaded leads the facts with the shared
  // progress facts (task_status.js progressFacts), ahead of the ledger rollup.
  // The live status line carries none of them. A null rate or ETA is omitted;
  // the reducer decides when it is null (DESKTOP_UI, Presentation and responsiveness).
  const progressOf = (lifecycle, presentation) => {
    setControl(task, lifecycle);
    Object.assign(task.snapshot.snapshot.presentation, { value: 30, determinate: true, items_done: 3, items_total: 10,
      throughput_bytes_per_second: null, eta_seconds: null, ...presentation });
    pane.render(task);
    assert.doesNotMatch(statusLine.textContent, /\d+%|B\/s|remaining|of \d+ items/,
      `${lifecycle}: ticking numbers stay out of the live status line`);
    return statusSummary.textContent;
  };
  setControl(task, "running");
  pane.render(task);
  const rollup = statusSummary.textContent;
  assert.doesNotMatch(rollup, /of \d+ items|%/, "no counts before the session reports progress");
  assert.equal(progressOf("running", { throughput_bytes_per_second: 1536, eta_seconds: 65 }),
    `Verifying · 3 of 10 items · 30% · 1.50 KiB/s · 1 minute 5 seconds remaining · ${rollup}`);
  assert.equal(progressOf("running", { throughput_bytes_per_second: 1536 }), `Verifying · 3 of 10 items · 30% · 1.50 KiB/s · ${rollup}`,
    "an unknown ETA omits only the ETA");
  assert.equal(progressOf("running", { eta_seconds: 5 }), `Verifying · 3 of 10 items · 30% · 5 seconds remaining · ${rollup}`,
    "an unknown rate omits only the rate");
  assert.equal(progressOf("running", {}), `Verifying · 3 of 10 items · 30% · ${rollup}`);
  // The title names the paused run, which is not verifying: the facts drop the activity label.
  assert.equal(progressOf("paused", {}), `3 of 10 items · 30% · ${rollup}`, "a paused session keeps no rate, ETA or activity label");
  for (const [kind, label] of [["baseline", "Baselining"], ["rebaseline", "Rebaselining"]]) {
    task.snapshot.sessionKind = kind;
    assert.equal(progressOf("running", {}), `${label} · 3 of 10 items · 30% · ${rollup}`, `${kind} words its own activity`);
  }
  task.snapshot.sessionKind = "verify";
  task.snapshot.sessionState = "completed";
  task.snapshot.snapshot = { ...task.snapshot.snapshot, session_state: "completed" };
  pane.render(task);
  assert.equal(statusSummary.textContent, rollup, "a settled session shows only the rollup");
  task.snapshot.sessionState = "active";
  progressOf("running", { throughput_bytes_per_second: 1536, eta_seconds: 65 });
  task.attempts.drain.drainUnavailable = true;
  pane.render(task);
  assert.equal(statusSummary.textContent, rollup, "stopped updates show no stale rate or ETA");
  task.attempts.drain.drainUnavailable = false;
  setControl(task, "canceling");
  pane.render(task);
}
// Every wire lifecycle through the shared status card, worded for the session's
// kind. Interrupted keeps the paused wording; a terminal lifecycle on a
// still-active session (its record not yet landed) reads in progress with no
// controls. A scan's one page control is Cancel, so its paused guidance names Resume all.
// A complete scan leaves the guidance as the whole status line.
review.summary = {...originalSummary, scan_complete: true};
for (const [kind, lifecycle, headline, advisory, shown, toggleAction] of [
  ["verify", "pending", "Verification waiting to start", "Verification is waiting to start. It starts automatically.", true, "inventory-pause"],
  ["verify", "running", "Verification in progress", "Verification is in progress.", true, "inventory-pause"],
  ["verify", "pausing", "Pausing verification", "Pausing at the next safe checkpoint.", true, "inventory-pause"],
  ["verify", "paused", "Verification paused", "Verification is paused. Resume when ready.", true, "inventory-resume"],
  ["verify", "held", "Verification paused, not started", "Verification was paused before it started. Resume when ready.", true, "inventory-resume"],
  ["verify", "interrupted", "Verification paused", "Verification is paused. Resume when ready.", true, "inventory-resume"],
  ["verify", "canceling", "Canceling verification", "Canceling at the next safe checkpoint.", true, "inventory-pause"],
  ...["completed", "failed", "canceled", "refused"].map((state) =>
    ["verify", state, "Verification finishing", "Verification has stopped. Waiting for its final record.", false, "inventory-pause"]),
  ["baseline", "running", "Baseline in progress", "Baseline is in progress.", true, "inventory-pause"],
  ["rebaseline", "paused", "Rebaseline paused", "Rebaseline is paused. Resume when ready.", true, "inventory-resume"],
  ["inventory", "pending", null, "Inventory scan is waiting to start. It starts automatically.", true, "inventory-pause"],
  ["inventory", "paused", null, "Inventory scan is paused.", true, "inventory-resume"],
]) {
  task.snapshot.sessionKind = kind;
  setControl(task, lifecycle === "interrupted" ? "paused" : lifecycle);
  if (lifecycle === "interrupted") task.snapshot.snapshot.lifecycle_state = "interrupted";
  if (["completed", "failed", "canceled", "refused"].includes(lifecycle)) {
    Object.assign(task.snapshot.snapshot, {session_progress: null, can_pause: false, can_resume: false, can_stop: false});
  }
  pane.render(task);
  const title = find((value) => value.classList.contains("nami-plan-review__status-title")).textContent;
  if (headline !== null) assert.equal(title, headline, `${kind} ${lifecycle}`);
  assert.ok(statusLine.textContent.includes(advisory), `${kind} ${lifecycle}: ${statusLine.textContent}`);
  assert.equal(controlGroup.hidden, !shown, `${kind} ${lifecycle} controls`);
  assert.equal(toggle.hidden, kind === "inventory", `${kind} ${lifecycle} page Pause or Resume`);
  assert.equal(toggle.dataset.action, toggleAction, `${kind} ${lifecycle} toggle`);
}
// The current attempt supplies its action without execution-specific reply copies.
for (const kind of ["verify", "baseline", "rebaseline"]) {
  task.snapshot.sessionKind = kind;
  setControl(task, "pausing");
  task.attempts.inventoryAction = {kind:"integrity-control", actionName:"cancel", pending:false, accepted:true};
  pane.render(task);
  assert.ok(statusLine.textContent.includes("Cancel requested…"), kind);
  assert.doesNotMatch(statusLine.textContent, /xecution/);
}
// Cancel's arm belongs to one task session: replacing the session or leaving
// the pane (panels.js reuses it and calls dispose) disarms it.
task.snapshot.sessionKind = "verify";
task.attempts.inventoryAction = null;
setControl(task, "running");
pane.render(task);
const armedCancel = () => cancelControl.ariaPressed === "true";
cancelControl.click();
assert.ok(armedCancel());
task.snapshot.snapshot.lifecycle_changes = 2;
pane.render(task);
assert.ok(!armedCancel(), "a Pause and Resume between observations disarm Cancel");
cancelControl.click();
assert.ok(armedCancel());
const armedSession = task.snapshot.sessionId;
task.snapshot.sessionId = "c".repeat(32);
setControl(task, "running");
pane.render(task);
assert.ok(!armedCancel(), "a replaced session disarms Cancel");
task.snapshot.sessionId = armedSession;
setControl(task, "running");
pane.render(task);
cancelControl.click();
assert.ok(armedCancel());
pane.dispose();
pane.render(task);
assert.ok(!armedCancel(), "leaving the pane disarms Cancel");
const controlsAfterReturn = controls.length;
cancelControl.click();
assert.equal(controls.length, controlsAfterReturn, "the first Cancel after returning only arms");
setControl(task, "pausing");
pane.render(task);
// A lost control outcome's recovery supersedes only that control's request
// message; a view response lost meanwhile keeps its message and Reload view.
const lostOutcome = { state: "unavailable", checking: false, canCheck: true,
  message: cause("outcome_unavailable") };
task.attempts.inventoryAction = { kind: "integrity-control", sessionId: task.snapshot.sessionId, actionName: "pause",
  pending: true, recovery: lostOutcome, message: lostOutcome.message };
review.message = null;
pane.render(task);
const checkOutcome = find((value) => value.dataset.control === "check");
const reloadView = find((value) => value.dataset.control === "reload");
assert.ok(!statusLine.textContent.includes("Pause requested…") && statusLine.textContent.includes(wording(lostOutcome.message)),
  `the recovery supersedes its own request: ${statusLine.textContent}`);
assert.deepEqual([checkOutcome.hidden, reloadView.hidden], [false, true]);
review.reload = {source:"view", message:cause("view_unavailable", { reload: "Reload view" })};
pane.render(task);
assert.ok(statusLine.textContent.includes(wording(review.reload.message)) && statusLine.textContent.includes(wording(lostOutcome.message)),
  `a lost view response keeps its message beside the recovery: ${statusLine.textContent}`);
assert.deepEqual([checkOutcome.hidden, checkOutcome.textContent, reloadView.hidden, reloadView.textContent],
  [false, "Check outcome", false, "Reload view"], "Check outcome and Reload view both show");
reloadView.click();
assert.equal(reloads.at(-1), task);
checkOutcome.click();
assert.equal(checks.at(-1), task);
review.message = null;
review.reload = null;
review.reload = null;
// A lost Resume that never took effect leaves the session paused and its
// attempt pending: Resume stays refused, so the status names Check outcome only.
setControl(task, "paused");
task.attempts.inventoryAction = { kind: "integrity-control", sessionId: task.snapshot.sessionId, actionName: "resume",
  pending: true, recovery: lostOutcome, message: lostOutcome.message };
pane.render(task);
assert.deepEqual([toggle.dataset.action, toggle.disabled, checkOutcome.hidden], ["inventory-resume", true, false]);
assert.ok(statusLine.textContent.includes("Verification is paused.") && !/Resume/.test(statusLine.textContent),
  `a refused Resume is not named: ${statusLine.textContent}`);
task.attempts.inventoryAction = null;
// A finished integrity session points to its results once its record lands.
setControl(task, "running");
Object.assign(task.snapshot.snapshot, {lifecycle_state: "completed", session_progress: null,
  can_pause: false, can_resume: false, can_stop: false});
task.snapshot.sessionState = "completed";
pane.render(task);
assert.equal(statusLine.textContent, "Review item results in Details.");
assert.equal(controlGroup.hidden, true);
task.snapshot.sessionState = "active";
task.attempts.inventoryAction = null;
review.summary = originalSummary;
task.snapshot.sessionKind = "verify";
task.snapshot.snapshot = null;
task.snapshot.sessionId = null;
task.snapshot.sessionKind = "inventory";
task.snapshot.sessionState = "completed";
task.snapshot.sessionReleased = true;
pane.render(task);
assert.equal(find((value) => value.getAttribute("role") === "tree").style.values.get("--row-h"), "24px");
const filterTrigger = action("filter-menu");
const filterPopup = find((value) => value.classList.contains("nami-filter-menu__popup"));
const filterItem = (key) => find((value) => value.dataset.filter === key);
assert.equal(filterTrigger.children[3].textContent, "2/3");
assert.equal(filterTrigger.children[2].textContent, "Filters ·");
assert.equal(filterTrigger.ariaLabel, "Filters 2 of 3 items");
assert.equal(filterPopup.children.length, 12);
assert.equal(filterItem("all").ariaLabel, "All 2", "All excludes acknowledged items");
assert.equal(filterItem("acknowledged").ariaLabel, "Acknowledged 1");
assert.match(text(pane.element), /Displayed scan: Entire location · incomplete/);
assert.match(text(pane.element), /1 notices from this scan/);
assert.doesNotMatch(text(pane.element), /Other inventory items were not rescanned/);
for (const [scope, expected] of [
  [{kind: "item", path: "folder\\one.txt"}, "Item: folder\\one.txt"],
  [{kind: "folder", path: "folder"}, "Folder: folder (including subfolders)"],
  [{kind: "selection", path: null}, "Selected items"],
]) {
  review.summary = {...review.summary, scan_scope: scope};
  pane.render(task);
  assert.match(statusLine.textContent, /displayed scan is incomplete/);
  assert.match(statusLine.textContent, /Only the selected scope was rescanned/);
  assert.doesNotMatch(statusLine.textContent, /observed|notices from this scan|files selected/);
  const globalDetails = find((value) => value.classList.contains("nami-plan-review__global-diagnostics"));
  const fullScope = scope.path === null ? expected : expected.replace(scope.path, `${review.summary.root_path}\\${scope.path}`);
  assert.ok(text(globalDetails).includes(`Displayed scan: ${fullScope}`), "global details join the published root");
  assert.match(text(pane.element), /Other inventory items were not rescanned/);
  task.snapshot.requestId = "f".repeat(32);
  task.snapshot.sessionState = "refused";
  pane.render(task);
  assert.match(statusLine.textContent, /Showing the previous published scan/);
  assert.ok(text(globalDetails).includes(`Previous published scan: ${fullScope}`));
  assert.doesNotMatch(text(pane.element), /Current activity:/);
  task.snapshot.requestId = fixture.views.default.summary.request_id;
  task.snapshot.sessionState = "completed";
}
// After a canceled or failed Refresh the earlier scan stays, locked until the next Refresh: the status
// says so, and the facts are that scan's, never the ended run's times.
for (const ended of ["canceled", "failed"]) {
  const { requestId, sessionState, sessionReleased, snapshot, sessionKind } = task.snapshot;
  review.summary = fixture.views.default.summary;
  Object.assign(task.snapshot, { requestId: "f".repeat(32), sessionKind: "inventory", sessionState: ended,
    sessionReleased: true, snapshot: { ...terminalSnapshot(task.id, task.snapshot.sessionId, 9), session_state: ended,
      lifecycle_state: ended } });
  pane.render(task);
  const refreshAgain = /Showing the previous published scan\..*Select Refresh inventory again to select files or use Baseline or Verify\./;
  assert.match(statusLine.textContent, refreshAgain);
  assert.match(statusSummary.textContent, /^Previous scan: \d+ items/);
  assert.doesNotMatch(statusSummary.textContent, /Completed|elapsed/);
  assert.deepEqual([action("inventory-refresh").disabled, action("inventory-verify").disabled], [false, true]);
  task.snapshot.sessionReleased = false;
  pane.render(task);
  assert.doesNotMatch(statusLine.textContent, /Refresh inventory/, "no direction names a disabled Refresh");
  // A completed run keeps the ordinary facts.
  Object.assign(task.snapshot, { sessionReleased: true, sessionState: "completed" });
  pane.render(task);
  assert.doesNotMatch(statusLine.textContent, /Refresh inventory again/);
  assert.match(statusSummary.textContent, /elapsed/);
  Object.assign(task.snapshot, { requestId, sessionState, sessionReleased, snapshot, sessionKind });
}
review.summary = {...fixture.views.default.summary, scan_request_id: null,
  scan_scope: null, scan_complete: null, observed_count: null, missing_count: null};
pane.render(task);
assert.match(text(pane.element), /Current ledger · No inventory scan/);
assert.doesNotMatch(text(pane.element), /incomplete|observed|notices from this scan/);
review.summary = fixture.views.default.summary;
pane.render(task);
assert.ok(!rowElements().some((value) => text(value).includes("missing.txt")));
assert.ok(rowElements().every((value) => value.children.length === 7));
const real = fixture.views.default.window.rows.find((row) => row.row_id === "1");
const realElement = rowElements().find((value) => value.dataset.nodeId === real.node_id);
assert.equal(realElement.children[5].textContent, "2262-04-11 23:47");
assert.equal(realElement.children[5].title, "Own modified time: 2262-04-11 23:47");
assert.equal(realElement.querySelector(".nami-file-state-label").textContent, "Verified");
assert.equal(rowElements().find((value) => value.dataset.nodeId === fixture.views.default.window.rows.find((row) => row.warning !== null).node_id)
  .querySelector(".nami-file-row__notes").textContent, "read failed");
realElement.click();
assert.deepEqual(localClicks.at(-1), [review, "replace", real.node_id]);
assert.equal(details.length, 0, "the click owns its detail through local highlight");
const root = find((value) => value.getAttribute("role") === "tree");
const viewport = find((value) => value.classList.contains("nami-inventory-review__list"));
viewport.clientHeight += 24;
root.dispatch("keydown", { key: "Enter" });
assert.equal(details.at(-1)[1], real.node_id);
const folder = rowElements().find((value) => value.ariaExpanded === "true");
const disclosure = walk(folder).find((value) => value.classList.contains("nami-tree-row__disclosure"));
disclosure.click();
assert.deepEqual(viewChanges.at(-1)[1], { collapseNodeId: folder.dataset.nodeId, collapsed: true });
assert.equal(details.length, 1, "disclosure must not request detail");
const search = action("inventory-search");
search.value = "  literal.*  "; search.dispatch("input");
assert.equal([...timers.values()][0].delay, 150);
for (const timer of [...timers.values()]) timer.callback();
assert.deepEqual(viewChanges.at(-1)[1], { searchQuery: "  literal.*  " });
action("inventory-search-clear").click();
assert.deepEqual(viewChanges.at(-1)[1], { searchQuery: "" });
assert.equal(document.activeElement, search);
// The shared review toolbar (review_toolbar.js; Plan's probe checks the same rules).
const filterGroup = find((value) => value.classList.contains("nami-plan-review__filters"));
assert.equal(filterGroup.getAttribute("role"), "group", "the filter group exposes its label");
assert.equal(filterGroup.ariaLabel, "Filters");
const beforeTyping = viewChanges.length;
const timersBeforeTyping = timerId;
search.value = "typed"; search.dispatch("input");
search.value = "typed more"; search.dispatch("input");
assert.equal(viewChanges.length, beforeTyping, "typing waits for the debounce");
for (const [id, timer] of [...timers]) if (id > timersBeforeTyping) timer.callback();
assert.deepEqual(viewChanges.slice(beforeTyping).map(([, change]) => change), [{ searchQuery: "typed more" }],
  "a typing burst searches once");
const realNow = performance.now;
let now = Math.floor(realNow.call(performance)) - 10_000; // whole ms, in the past
performance.now = () => now;
try {
  const beforeSubmit = viewChanges.length;
  search.dispatch("keydown", { key: "Enter" });
  action("inventory-search-submit").click();
  now += 149;
  search.dispatch("keydown", { key: "Enter" });
  assert.equal(viewChanges.length, beforeSubmit + 1, "a second explicit submit inside 150 ms is throttled");
  now += 1;
  action("inventory-search-submit").click();
  assert.equal(viewChanges.length, beforeSubmit + 2);
} finally {
  performance.now = realNow;
}
// Each control is unavailable exactly while its command would refuse the request;
// Inventory actions do not hold the review request slot, but filters also wait
// while one is pending or accepted.
for (const [state, change, searchRefused, filtersRefused] of [
  ["pending action", { inventoryAction: { pending: true } }, false, true],
  ["accepted control", { inventoryAction: { accepted: true } }, false, true],
  ["selection", { pending: "selection" }, true, true], ["view read", { pending: "view" }, false, true],
  ["loading", { inventoryLoading: true }, true, true],
]) {
  task.attempts.inventoryAction = change.inventoryAction ?? null;
  task.review.inventoryLoading = change.inventoryLoading === true;
  review.pending = change.pending ?? null;
  pane.render(task);
  for (const name of ["inventory-search", "inventory-search-submit", "inventory-search-clear"]) {
    assert.equal(action(name).disabled, searchRefused, `${state} sets ${name}`);
  }
  assert.equal(filterTrigger.ariaDisabled, String(filtersRefused), `${state} filters`);
}
task.review.inventoryLoading = false;
review.pending = null;
task.attempts.inventoryAction = { pending: true };
pane.render(task);
const beforeActionSearch = viewChanges.length;
search.value = "during action";
action("inventory-search-submit").click();
assert.deepEqual(viewChanges.slice(beforeActionSearch).map(([, change]) => change),
  [{ searchQuery: "during action" }], "search follows its admission during a pending Inventory action");
task.attempts.inventoryAction = null;
pane.render(task);
// A reload that cancels the view read (review_commands.js readInventoryReview) keeps typed text
// while loading. A submitted search is never replayed to the replacing review.
{
  const fire = (from) => { for (const [id, timer] of [...timers]) if (id > from) { timers.delete(id); timer.callback(); } };
  const before = viewChanges.length;
  let fromTimer = timerId;
  search.value = "reloaded"; search.dispatch("input");
  fire(fromTimer);
  review.pending = "view"; pane.render(task);
  assert.equal(search.value, "reloaded", "a view read keeps typed text");
  review.pending = null; review.queuedSearchQuery = null; task.review.inventoryLoading = true; pane.render(task);
  assert.equal(search.value, "reloaded", "a reload that cancels the view read keeps typed text");
  const fresh = { ...review, summary: { ...review.summary }, pending: null, queuedSearchQuery: null };
  task.review.inventoryReview = fresh; task.review.inventoryLoading = false;
  fromTimer = timerId;
  pane.render(task);
  assert.equal(search.value, fresh.summary.search_query, "the replacing review adopts the confirmed query");
  fire(fromTimer);
  assert.deepEqual(viewChanges.slice(before).map(([owner, change]) => [owner === fresh, change]),
    [[false, { searchQuery: "reloaded" }]],
    "a search already submitted is never replayed");
  fresh.summary = { ...review.summary, search_query: "reloaded" };
  pane.render(task);
  task.review.inventoryReview = review;
  pane.render(task);
  assert.equal(search.value, review.summary.search_query);
}
// review_commands.js carries an already-submitted queued draft to the confirmed review;
// the toolbar must not also schedule a duplicate for that same new owner.
{
  const before = viewChanges.length;
  const fromTimer = timerId;
  search.value = "queued by app"; search.dispatch("input");
  for (const [id, timer] of [...timers]) if (id > fromTimer) { timers.delete(id); timer.callback(); }
  const fresh = {...review, queuedSearchQuery:"queued by app"};
  task.review.inventoryReview = fresh;
  const replacementTimer = timerId;
  pane.render(task);
  for (const [id, timer] of [...timers]) if (id > replacementTimer) { timers.delete(id); timer.callback(); }
  assert.equal(viewChanges.length, before + 1, "an app-owned queue is not resubmitted by the toolbar");
  fresh.queuedSearchQuery = null; fresh.pending = "view"; pane.render(task);
  fresh.pending = null; fresh.summary = {...review.summary, search_query:"queued by app"}; pane.render(task);
  task.review.inventoryReview = review; pane.render(task);
}
search.value = "draft"; search.dispatch("input");
const draftTimer = timerId;
document.activeElement = document.body;
pane.render(task);
assert.equal(search.value, "draft", "an unconfirmed draft survives a background render");
pane.dispose();
assert.equal(timers.has(draftTimer), false, "dispose clears the typing timer");
pane.render(task);
assert.equal(search.value, "draft", "the same review retains the unsent query");
review.queuedSearchQuery = null;
filterTrigger.click();
filterItem("acknowledged").focus();
filterItem("acknowledged").click();
assert.deepEqual(viewChanges.at(-1)[1], { filters: ["acknowledged"] });
review.pending = "view";
pane.render(task);
assert.equal(filterPopup.hidden, false);
assert.equal(document.activeElement, filterItem("acknowledged"));
const pendingChanges = viewChanges.length;
filterItem("present").click();
assert.equal(viewChanges.length, pendingChanges);
review.pending = null;
review.summary = { ...review.summary, filters: ["acknowledged"], matched_item_count: 1 };
pane.render(task);
assert.equal(filterTrigger.children[3].textContent, "1/3");
assert.equal(filterPopup.hidden, false);
filterItem("present").click();
assert.deepEqual(viewChanges.at(-1)[1], { filters: ["acknowledged", "present"] });
filterItem("all").click();
assert.deepEqual(viewChanges.at(-1)[1], { filters: [] });
review.summary = fixture.views.default.summary;
pane.render(task);
assert.equal(filterTrigger.children[3].textContent, "2/3");
assert.ok(!rowElements().some((value) => text(value).includes("missing.txt")), "All preserves default acknowledged hiding");
pane.dispose();
assert.equal(filterPopup.hidden, true);
assert.equal(documentListeners.get("pointerdown").length, permanentPointerListeners);
assert.equal(viewListeners.get("blur").length, 0);
pane.render(task);
for (const column of ["filename", "size", "mtime"]) {
  for (const [currentColumn, currentDirection, expectedColumn, expectedDirection] of [
    ["path", "ascending", column, "ascending"],
    [column, "ascending", column, "descending"],
    [column, "descending", "path", "ascending"],
  ]) {
    review.summary = {...review.summary, sort_column: currentColumn, sort_direction: currentDirection};
    pane.render(task);
    const sortButton = find((value) => value.dataset.sortColumn === column);
    const direction = currentColumn === column ? currentDirection : null;
    assert.equal(sortButton.ariaPressed, String(direction !== null), "a sort button's pressed state names its column");
    assert.equal(sortButton.ariaLabel, direction === null ? null : `${sortButton.children[0].textContent}, sorted ${direction}`);
    assert.equal(sortButton.parentElement.ariaSort, undefined, "the header carries no table sort attribute");
    const sortsBefore = viewChanges.length;
    sortButton.click();
    assert.equal(viewChanges.length, sortsBefore + 1, "one click requests one sort");
    assert.deepEqual(viewChanges.at(-1)[1], {sortColumn: expectedColumn, sortDirection: expectedDirection});
  }
}
// A page reused after dispose rebuilds its header without accumulating cells,
// listeners or observers, and a column drag in progress is released.
const headerRow = find((value) => value.classList.contains("nami-inventory-review__columns"));
const headerListeners = () => walk(headerRow).reduce((count, value) =>
  count + [...value.listeners.values()].reduce((sum, items) => sum + items.length, 0), 0);
const liveObservers = () => observers.filter((value) => !value.disconnected).length;
const reuseShape = () => [headerRow.children.length, headerListeners(), liveObservers()];
const reuseExpected = reuseShape();
assert.deepEqual(reuseExpected.slice(0, 1), [7]);
assert.equal(reuseExpected[2], 1, "the table controller's observer is the only one");
for (let round = 0; round < 3; round += 1) {
  const resizer = walk(headerRow).find((value) => value.getAttribute("role") === "separator");
  resizer.dispatch("pointerdown", {clientX: 100});
  assert.equal(viewListeners.get("pointermove").length, 1);
  pane.dispose();
  assert.deepEqual([headerRow.children.length, liveObservers()], [0, 0], "dispose releases the header and observer");
  assert.equal(viewListeners.get("pointermove").length, 0, "dispose releases a column drag");
  pane.render(task);
  assert.deepEqual(reuseShape(), reuseExpected);
  const sortsBefore = viewChanges.length;
  find((value) => value.dataset.sortColumn === "size").click();
  assert.equal(viewChanges.length, sortsBefore + 1, "a rebuilt sort button fires once per click");
}
assert.equal(headerRow.children[0].children[0], action("inventory-select-location"),
  "the page's select-all control returns to its header slot");
review.summary = fixture.views.default.summary;
review.detail = { row: real, state: "current", response: fixture.detail };
pane.render(task);
rowElements().find((value) => value.dataset.nodeId === real.node_id).click();
const refreshRow = rowElements().find(value => value.dataset.nodeId === real.node_id);
ownedContext(refreshRow, "contextmenu", {clientX:100, clientY:100});
action("row-refresh").click();
assert.deepEqual(refreshes.at(-1), [review, real.node_id, refreshRow]);
const detail = find((value) => value.ariaLabel === "Item details");
const taskDetails = find((value) => value.ariaLabel === "Task details");
assert.deepEqual([taskDetails.tagName, detail.tagName], ["SECTION", "SECTION"],
  "Task and Item details are labelled regions with Plan's names");
const pathFact = () => {
  const body = detail.children.find((value) => value.tagName === "DL");
  const index = body.children.findIndex((value) => value.tagName === "DT" && ["Path", "Path at scan time"].includes(value.textContent));
  return index === -1 ? null : body.children[index + 1].textContent;
};
assert.equal(pathFact(), `${review.summary.root_path}\\${fixture.detail.detail.row.path}`);
const establishedRoot = review.summary.root_path;
review.summary = { ...review.summary, root_path: null };
pane.render(task);
assert.equal(pathFact(), fixture.detail.detail.row.path, "an absent established root retains relative evidence");
review.summary = { ...review.summary, root_path: establishedRoot };
review.detail = { row: { ...real, row_id: null, is_container: true, display: "Child" },
  state: "current", response: { snapshot: { path: "Parent\\Child", warning: null }, detail: null } };
pane.render(task);
assert.equal(pathFact(), `${establishedRoot}\\Parent\\Child`, "synthetic folder details use the snapshot path rather than the basename");
for (const [message, shown] of [[undefined, wording(cause("details_unavailable"))], [cause("ledger_restored"), wording(cause("ledger_restored"), "review")]]) {
  review.detail = { row: real, state: "error", response: null, message };
  pane.render(task);
  assert.ok(text(detail).includes(shown), "a failed detail read shows its own cause, or else the general one");
}
review.detail = { row: real, state: "current", response: fixture.detail };
pane.render(task);
const diagnostics = find((value) => value.classList.contains("nami-inventory-review__diagnostics"));
assert.equal(diagnostics.hidden, true, "details start hidden without dropping selected evidence");
action("inventory-details").click();
assert.equal(diagnostics.hidden, false);
detail.focus();
action("inventory-details").click();
assert.equal(document.activeElement, action("inventory-details"));
assert.equal(diagnostics.hidden, true);
action("inventory-details").click();
assert.equal(find(value => value.dataset.action === "inventory-refresh-selected"), undefined,
  "selected Refresh is available only through the row context menu");
assert.equal(walk(pane.element).find((value) => value.getAttribute("role") === "radiogroup"), undefined,
  "the task function selector lives in the title strip, not on the page");
const checksumCell = realElement.querySelector(".nami-inventory-row__checksum");
assert.equal(checksumCell.textContent, real.recorded_checksum.slice(0, 8));
assert.ok(checksumCell.title.includes(real.recorded_checksum));
assert.match(text(detail), new RegExp(fixture.detail.detail.attestation.content.digest));
assert.doesNotMatch(text(detail), /Provenance/);
const detailLabels = () => detail.children.find(value => value.tagName === "DL").children
  .filter(value => value.tagName === "DT").map(value => value.textContent);
assert.deepEqual(detailLabels(), ["Path", "Checksum", "Observation time", "Attested size", "Attested modified",
  "Attested identity", "Observed size", "Observed modified", "Observed identity", "Last observed", "Last verified"]);
const detailGroups = detail.children.find(value => value.tagName === "DL").children;
assert.equal(detailGroups.find(value => value.classList.contains("nami-checksum")).textContent,
  fixture.detail.detail.attestation.content.digest);
assert.deepEqual(detailGroups.filter(value => value.classList.contains("nami-detail-divider"))
  .map(value => detailGroups[detailGroups.indexOf(value) + 1].textContent),
["Checksum", "Attested size", "Observed size", "Last observed"]);
assert.ok(detailGroups.filter(value => value.classList.contains("nami-detail-divider"))
  .every(value => value.ariaHidden === "true"));
assert.match(text(detail), /Observed modified 2262-04-11 23:47/);
assert.match(text(detail), /Attested modified 2262-04-11 23:47/);
assert.doesNotMatch(text(detail), /\bns\b|Algorithm|Observed kind|Current ledger evidence/);
for (const key of ["Last observed", "Last verified", "Observation time"]) {
  assert.ok(text(detail).includes(`${key} 2026-01-02 03:04`));
}
for (const key of ["Missing since", "Acknowledged", "Reappeared", "Verification invalidated"]) {
  assert.ok(!text(detail).includes(key), `${key} is omitted when inapplicable`);
}
// A fresh detail can have a different checksum source from the published window.
review.detail.response = structuredClone(fixture.detail);
review.detail.response.detail.attestation.content.provenance = "adopted";
review.detail.response.detail.row.verification_state = "unverified";
review.detail.response.detail.row.last_verified_at = null;
pane.render(task);
assert.match(text(detail), /Checksum source Adopted/);
assert.match(text(detail), /Present · Unverified/);
assert.doesNotMatch(text(detail), /Last verified/);
const dateKeys = ["last_observed_at", "last_verified_at", "missing_since", "acknowledged_at",
  "reappeared_at", "verification_invalidated_at"];
review.detail.response = { ...fixture.detail, detail: { ...fixture.detail.detail,
  row: { ...fixture.detail.detail.row, ...Object.fromEntries(dateKeys.map((key) => [key, "2026-12-31T23:04:59.999999+00:00"])) },
} };
process.env.TZ = "Asia/Shanghai";
pane.render(task);
for (const key of ["Last observed", "Last verified", "Missing since", "Acknowledged", "Reappeared", "Verification invalidated"]) {
  assert.ok(text(detail).includes(`${key} 2027-01-01 07:04`));
}
assert.match(text(detail), /Observed modified 2262-04-12 07:47/);
process.env.TZ = "UTC";
review.detail.response = fixture.invalidated_detail;
pane.render(task);
assert.doesNotMatch(text(detail), /Adopted/);
assert.match(text(detail), /Present · Mismatch/);
assert.match(text(detail), /Invalidation reason hash-mismatch/);
assert.match(text(detail), new RegExp(fixture.invalidated_detail.detail.attestation.content.digest));
const itemDetail = review.detail;
const notice =fixture.views.default.window.rows.find((row) => row.warning !== null);
review.detail = { row: notice, state: "current", response: fixture.snapshots[notice.node_id] };
pane.render(task);
assert.equal(pathFact(), `${establishedRoot}\\${fixture.snapshots[notice.node_id].snapshot.path}`);
review.detail = { row: notice, state: "current", response: { ...fixture.snapshots[notice.node_id],
  snapshot: { ...fixture.snapshots[notice.node_id].snapshot, path: null } } };
pane.render(task);
assert.equal(pathFact(), "Unavailable", "a nullable warning path never becomes a path from its label");
review.detail = { row: notice, state: "current", response: fixture.snapshots[notice.node_id] };
pane.render(task);
assert.match(text(detail), /read failed/);
assert.doesNotMatch(text(detail), /Checksum/);
rowElements().find((value) => value.dataset.nodeId === notice.node_id).click();
ownedContext(rowElements().find(value => value.dataset.nodeId === notice.node_id), "contextmenu", {clientX:100, clientY:100});
assert.equal(find(value => value.ariaLabel === "Item actions").children.some(value => value.dataset.action === "row-refresh"), false);
assert.equal(action("inventory-acknowledge").hidden, true);
assert.equal(action("inventory-restore").hidden, true);
review.detail = itemDetail;
pane.render(task);
assert.notEqual(detail.children[1].getAttribute("title"), null, "an item's presence status has a tooltip");
Object.assign(review, fixture.views.acknowledged, { detail: null });
pane.render(task);
assert.equal(detail.children[1].getAttribute("title"), null, "the placeholder drops the item's status tooltip");
assert.deepEqual([detail.children[0].children[0].textContent, detail.children[1].textContent,
  detail.children[1].hidden, detail.children[2].children.length],
["Item details", "Highlight an item to see its details.", false, 0],
"with no highlighted item Details shows the placeholder and no facts");
assert.ok(rowElements().some((value) => text(value).includes("hidden")), "server ancestor context survives");
assert.ok(rowElements().some((value) => text(value).includes("missing.txt")));
assert.match(text(pane.element), /Acknowledged 1/);
Object.assign(review, fixture.views.maximum);
pane.render(task);
assert.equal(rowElements().length, 256, "render complete server window without growing beyond bound");
assert.match(text(pane.element), /Unavailable \(size overflow\)/);
viewport.scrollTop = 300 * 24; viewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.equal(pages.length, 1);
assert.equal(pages[0][0], review);
assert.equal(pages[0][1], 268, "downward placement retains 32 rows behind");
assert.equal(review.activeNodeId, notice.node_id, "a scroll past the window keeps the clicked row's node (M2-B15 D)");
const oldCount = rowElements().length;
pane.dispose();
pendingPage({window:fixture.tail, summary:review.summary});
await tick();
assert.equal(rowElements().length, oldCount, "retired page reply cannot mutate tree");
assert.equal(observers.at(-1).disconnected, true);
task.review.inventoryReview = { ...fixture.views.empty, pending: null, message: null, detail: null, queuedSearchQuery: null };
pane.render(task);
assert.equal(rowElements().length, 0);
assert.equal(task.review.inventoryReview.activeNodeId ?? null, null, "empty windows have no current action target");
assert.match(text(pane.element), /No items match/);
const reloadControl = action("inventory-reload");
assert.equal(reloadControl.parentElement.parentElement.classList.contains("nami-plan-review__action-buttons"), true,
  "reload is the shared cluster's outcome control");
for (const message of [cause("view_pending"), cause("updating_selected_files"), cause("inventory_view_changed")]) {
  task.review.inventoryReview.message = message;
  pane.render(task);
  assert.equal(reloadControl.hidden, true, "ordinary feedback does not expose reload");
}
task.review.inventoryReview.reload = {source:"view", message:null};
pane.render(task);
assert.equal(reloadControl.hidden, false);
task.review.inventoryReview.reload = null;
task.causes.inventoryError = cause("inventory_unavailable");
task.review.inventoryReloadAvailable = true;
task.snapshot.requestId = "f".repeat(32); task.snapshot.sessionState = "refused";
pane.render(task); action("inventory-reload").click();
assert.doesNotMatch(text(pane.element), /Current activity:/);
assert.match(text(pane.element), /Previous published scan/);
assert.equal(reloads.at(-1), task);
assert.equal(action("inventory-refresh").disabled, false, "prior publication may refresh current task");
assert.equal(action("inventory-refresh").hidden, false);
assert.equal(action("inventory-refresh").ariaLabel, "Refresh inventory",
  "app.js's refused-scan guidance names this control");
assert.equal(action("inventory-acknowledge").disabled, true, "prior publication cannot mutate visibility");
// app.js pairs the refused-scan error, which names Refresh inventory, with no Reload view.
const refusedScanError = "Inventory unavailable for the refused scan. Check the location, reconnect its drive if needed, then select Refresh inventory.";
task.causes.inventoryError = cause("inventory_refused_scan");
task.review.inventoryReloadAvailable = false;
task.review.inventoryReview.reload = {source:"view", message:null};
pane.render(task);
assert.equal(reloadControl.hidden, true, "a refused scan load outcome takes precedence over old view recovery");
assert.ok(statusLine.textContent.includes(refusedScanError),
  "the page prints the refused scan's direction while Refresh inventory is usable");
assert.deepEqual([action("inventory-refresh").hidden, action("inventory-refresh").disabled], [false, false]);
// A replaced ledger is stated whichever controls are usable, with or without rows; it directs to none while
// Edit setup, the page's one way to another folder choice, is not offered.
const replacedLedger = "The ledger was replaced after this folder was chosen.";
assert.equal(action("edit-setup").hidden, true);
const shownReview = task.review.inventoryReview;
task.causes.inventoryError = cause("ledger_restored");
for (const [review, inventoryLoading] of [[shownReview, false], [shownReview, true], [null, false]]) {
  task.review.inventoryReview = review;
  task.review.inventoryLoading = inventoryLoading;
  pane.render(task);
  assert.ok(statusLine.textContent.includes(replacedLedger));
  assert.doesNotMatch(statusLine.textContent, /Inventory view unavailable|Loading|Choose the folder|Edit setup/);
  assert.equal(reloadControl.hidden, true, "no Reload view: it would be refused again");
}
task.review.inventoryReview = shownReview;
task.review.inventoryLoading = false;
task.causes.inventoryError = cause("inventory_refused_scan");
task.review.inventoryReview.reload = null;
task.attempts.inventoryAction = { pending: true, recovery: { canCheck: true, checking: false }, message: cause("outcome_pending") };
pane.render(task);
assert.match(statusLine.textContent, /Original result is still pending/);
assert.match(statusLine.textContent, /Inventory view unavailable/);
assert.doesNotMatch(statusLine.textContent, /Refresh inventory/, "no direction names a disabled Refresh");
action("inventory-check-outcome").click();
assert.equal(checks.at(-1), task);
assert.equal(action("inventory-refresh").disabled, true);
{
  // Reload view and Check outcome still work while updates are lost: the lost
  // updates' sentence stands, and a usable one adds its own direction.
  const LOST = "Task updates stopped. Select Retry updates on this task.";
  const DELAYED = "View response delayed. Select Reload view to read its current state.";
  const UNAVAILABLE = "Inventory unavailable. Select Reload view to retry.";
  const PENDING = "Original result is still pending. Select Check outcome to observe the original request.";
  const reload = { source: "view", message: cause("view_delayed") };
  const lost = (fields, changes = {}) => {
    const value = taskWith(task, { inventoryError: null, inventoryAction: null, inventoryLoading: false,
      sessionKind: "verify", sessionState: "active", sessionReleased: false, drainUnavailable: true, recoveryRetry: () => {},
      inventoryReview: { ...shownReview, reload: null, ...changes }, ...fields });
    setControl(value, "running");
    return value;
  };
  const failed = { inventoryReview: null, inventoryError: cause("inventory_unavailable"), inventoryReloadAvailable: true };
  const checking = (value) => ({ inventoryAction: { kind: "integrity-control", actionName: "pause", pending: true,
    recovery: { state: "unavailable", canCheck: true, checking: value, message: cause("outcome_pending") } } });
  const checkControl = action("inventory-check-outcome");
  for (const [name, value, status, control, enabled] of [
    ["neither", lost({}), LOST],
    ["Reload", lost({}, { reload }), `${LOST} ${DELAYED}`, reloadControl, true],
    ["Reload while it reads", lost({ inventoryLoading: true }, { reload }), LOST, reloadControl, false],
    ["Reload after a failed first read", lost(failed), `${LOST} ${UNAVAILABLE}`, reloadControl, true],
    ["a Reload the unreleased session would refuse", lost({ ...failed, sessionState: "completed" }), LOST, reloadControl, true],
    ["Check", lost(checking(false)), `${LOST} ${PENDING}`, checkControl, true],
    ["Check while it checks", lost(checking(true)), LOST, checkControl, false],
  ]) {
    pane.render(value);
    assert.equal(statusLine.textContent, status, name);
    for (const button of [checkControl, reloadControl]) {
      assert.deepEqual([button.hidden, button.hidden || !button.disabled], [button !== control, button !== control || enabled], name);
    }
  }
  pane.render(lost({ close: { state: "sending", recovery: null } }, { reload }));
  assert.doesNotMatch(statusLine.textContent, /Reload view/, "a task that is closing reads nothing");
  for (const value of [lost(failed), lost(checking(false))]) {
    pane.render(value, { unclosedNotice: cause("replace_unclosed", { action: "Close" }) });
    assert.deepEqual([statusLine.textContent, reloadControl.hidden], [LOST, true], "a replaced task names neither control");
  }
  pane.render(task);
}
// Before its view loads, an active session's facts show only item counts,
// which the status line does not already state.
const beforeLoading = taskWith(task);
taskAssign(task, { inventoryError: null, inventoryAction: null, inventoryReview: null, inventoryLoading: true,
  sessionKind: "verify", sessionState: "active" });
setControl(task, "running");
pane.render(task);
assert.equal(statusSummary.hidden, true, "a loading view's facts repeat nothing from the status line");
task.snapshot.snapshot.presentation = { value: 0.3, determinate: true, indeterminate: false, items_done: 3, items_total: 10 };
pane.render(task);
assert.deepEqual([statusSummary.hidden, statusSummary.textContent], [false, "3 of 10 items."]);
Object.assign(task, beforeLoading);
pane.dispose();
const panelModules = await assetModules(assetRoot, {
  "setup.js": viewportSetup,
  "plan_review.js": "export const createPlanReviewPanel = (callbacks, detailsState) => { globalThis.workDetailsState = detailsState; return { element: document.createElement('div'), render() {}, suspend() {}, dispose() {} }; };",
  "inventory_review.js": `export * from ${JSON.stringify(modules.url("inventory_review.js"))};`,
});
const { createWorkPanel } = await panelModules.load("panels.js");
let startChecks = 0;
const workSearches = [], workControls = [];

const work = createWorkPanel({onStartInventory: () => { startChecks += 1; }}, {}, document.createElement("div"), {
  onViewChange: (...args) => workSearches.push(args), onControl: (...args) => workControls.push(args),
  onDetail() {}, onWindow() {}, onReload() {},
});
task.snapshot.sessionReleased = true; task.review.review = null;
work.render(task);
assert.ok(walk(work.element).some((value) => value.ariaLabel === "Inventory review"));
const workToggle = () => walk(work.element).find(value => value.dataset.action === "inventory-details");
assert.equal(workDetailsState.expanded, false, "new work panels start closed");
workToggle().click();
assert.equal(workDetailsState.expanded, true, "both renderer instances receive the work-panel flag");
work.renderSettings();
assert.ok(!walk(work.element).some((value) => value.ariaLabel === "Inventory review"));
const nextTask = taskWith(task, { taskId:"new-inventory-task", inventoryReview:{...fixture.views.default, detail:null}});
work.render(nextTask);
assert.equal(workToggle().ariaExpanded, "true", "Settings and a new task preserve disclosure");
assert.doesNotMatch(text(walk(work.element).find(value => value.ariaLabel === "Item details")), /Checksum/,
  "sharing disclosure never reuses another task's item facts");
workToggle().click();
work.render(task);
assert.equal(workToggle().ariaExpanded, "false", "manual close propagates back to another task");
// A retained, hidden Integrity page suspends its local interaction without
// losing the originating search draft or confirming an earlier Cancel arm.
const switchingTask = taskWith(task, { taskKind:"sync-plan", executionExists:true,
  workPane:"verify", sessionKind:"verify", sessionState:"active", sessionReleased:false,
  inventoryAction:null, inventoryError:null, inventoryLoading:false});
setControl(switchingTask, "running");
work.render(switchingTask);
const switchingControl = walk(work.element).find(value => value.dataset.action === "inventory-cancel");
const switchingSearch = walk(work.element).find(value => value.dataset.action === "inventory-search");
switchingControl.click();
assert.equal(switchingControl.ariaPressed, "true");
switchingSearch.value = "originating inventory query";
const workTypingTimers = new Set(timers.keys());
switchingSearch.dispatch("input");
const workTypingTimer = [...timers.keys()].find(id => !workTypingTimers.has(id));
switchingTask.review.workPane = "plan";
work.render(switchingTask);
assert.equal(switchingControl.ariaPressed, "false", "leaving the retained page disarms Cancel");
assert.equal(timers.has(workTypingTimer), false,
  "a hidden page cannot submit its waiting search");
assert.equal(workSearches.length, 0);
switchingTask.review.workPane = "verify";
work.render(switchingTask);
assert.equal(switchingSearch.value, "originating inventory query");
for (const [id, timer] of [...timers]) if (timer.delay === 0) {
  timers.delete(id); timer.callback();
}
assert.deepEqual(workSearches, [], "only the return read flushes a retained search");
assert.equal(switchingTask.review.inventoryReview.queuedSearchQuery, switchingSearch.value);
switchingControl.click();
assert.equal(workControls.length, 0, "the first Cancel after returning only arms");
work.renderSettings();
const pendingInventory = taskFixture({ taskId: "pending-inventory", label: "Pending", taskKind: null,
  sessionState: null, sessionReleased: false, inventoryReview: null, review: null,
  form: { source: {text: "C:\\pending"}, attempt: { kind: "inventory", running: true, dispatched: false } } });
work.render(pendingInventory);
const pendingPane = () => walk(work.element).find((value) => value.ariaLabel === "Inventory review");
const pendingTitle = () => walk(pendingPane()).find((value) => value.classList.contains("nami-plan-review__status-title"));
assert.equal(pendingTitle().textContent, "Checking folders");
assert.equal(walk(pendingPane()).find((value) => value.classList.contains("nami-inventory-review__content")).hidden, false);
assert.equal(walk(pendingPane()).some((value) => value.getAttribute("role") === "treeitem"), false);
pendingInventory.attempts.start.form.attempt.dispatched = true;
work.render(pendingInventory);
assert.equal(pendingTitle().textContent, "Scanning");
pendingInventory.attempts.start.form.attempt.recovery = {canCheck: true, checking: false, message: cause("outcome_unavailable")};
work.render(pendingInventory);
walk(pendingPane()).find((value) => value.dataset.action === "inventory-check-outcome").click();
assert.equal(startChecks, 1, "start recovery reuses the original setup action");
pendingInventory.attempts.start.form.attempt.running = false;
work.render(pendingInventory);
assert.equal(pendingTitle().textContent, "Outcome unknown");
assert.equal(walk(pendingPane()).find((value) => value.classList.contains("nami-plan-review__progress")).classList.contains("nami-progress--indeterminate"), false);
pendingInventory.attempts.start.form.attempt = null;
work.render(pendingInventory, { setup: null });
assert.equal(walk(work.element).some((value) => value.ariaLabel === "Inventory review"), false,
  "refused admission returns to Setup");
pendingInventory.snapshot.taskKind = "inventory"; pendingInventory.snapshot.sessionState = "active";
work.render(pendingInventory);
assert.equal(pendingTitle().textContent, "Scanning", "native active start renders before session release");
pendingInventory.snapshot.sessionId = "a".repeat(32);
pendingInventory.snapshot.sessionState = "failed";
pendingInventory.causes.inventoryError = cause("inventory_unavailable");
work.render(pendingInventory);
assert.equal(pendingTitle().textContent, "Inventory scan failed", "terminal failure keeps its admitted shell before release");
assert.equal(walk(pendingPane()).find((value) => value.classList.contains("nami-plan-review__progress")).classList.contains("nami-progress--indeterminate"), false);

// Exercise the app's fetch and the real pane/tree publication seam together.
const shellNodes = new Map();
document.querySelector = (key) => {
  if (!shellNodes.has(key)) shellNodes.set(key, document.createElement("div"));
  return shellNodes.get(key);
};
document.body = document.createElement("body");
document.documentElement = document.createElement("html");
globalThis.window = { ...document.defaultView, setTimeout, clearTimeout, chrome: { webview: {} }, addEventListener() {} };
let viewportReply = null;
let liveReview = null;
let spaceModel = null;
const viewportCalls = [];
const viewportPromises = [];
const assertProjectedWindow = (actual, expected, message) => {
  assert.equal(actual.offset, expected.offset, message);
  assert.equal(actual.total, expected.total, message);
  assert.deepEqual(actual.rows, expected.rows, message);
};
globalThis.inventoryViewportPromises = viewportPromises;
const liveDetails = [], liveRefreshes = [], liveHighlights = [];
let admitInitial, delayInitial, startInitial, initialStarts = 0;
globalThis.inventoryViewportHarness = {
  admitLocation: () => new Promise((resolve) => { admitInitial = resolve; }),
  startInventoryIntegrity: async (task_id, request_id) => ({task_id, request_id, session_id: "7".repeat(32)}),
  startInventory: (...args) => { delayInitial = args.at(-1); initialStarts += 1; return new Promise((resolve) => { startInitial = resolve; }); },
  openInventoryView: () => Promise.resolve(spaceModel?.server ?? fixture.views.maximum.summary),
  setInventorySelection: async (...args) => {
    spaceModel.selections.push(["row", ...args]);
    return spaceModel.server;
  },
  setInventoryHighlightedSelection: async (...args) => {
    spaceModel.selections.push(["highlight", ...args]);
    const server = spaceModel.server;
    return args[3] === server.highlight_revision ? server : {...server, disposition:"conflict"};
  },
  getInventoryWindow: (...args) => {
    viewportCalls.push(args);
    if (spaceModel !== null) {
      const {server, indexOf} = spaceModel;
      if (args[2] >= 240) return (viewportReply?.promise ?? Promise.resolve(fixture.tail)).then(window => ({...window,
        highlight_revision:server.highlight_revision, anchor_node_id:args[4], anchor_visible_index:0}));
      const anchor = indexOf(server.highlight_anchor_node_id);
      const focus = server.highlight_focus_visible_index;
      return Promise.resolve({...fixture.views.maximum.window, highlight_revision:server.highlight_revision,
        rows:fixture.views.maximum.window.rows.map(row => ({...row,
          highlighted:row.visible_index >= Math.min(anchor, focus) && row.visible_index <= Math.max(anchor, focus)}))});
    }
    const capturedHighlight = liveReview?.highlightReceipt?.highlight_revision
      ?? liveReview?.summary.highlight_revision ?? 0;
    return (viewportReply?.promise ?? Promise.resolve(args[2] >= 240 ? fixture.tail
      : liveReview?.window?.offset === 0 ? liveReview.window : fixture.views.maximum.window))
      .then(window => {
        const nomination = args[4] === null ? {} : {anchor_node_id:args[4],
          anchor_visible_index:[...fixture.views.maximum.window.rows, ...fixture.views.middle.window.rows,
            ...fixture.views.default.window.rows].find(row => row.node_id === args[4])?.visible_index ?? null};
        return {...window, highlight_revision:capturedHighlight, ...nomination};
      });
  },
  mutateInventoryHighlight: (taskId, view, revision, gesture, nodeId) => {
    liveHighlights.push([gesture, nodeId]);
    const rows = [...fixture.views.maximum.window.rows, ...fixture.views.middle.window.rows,
      ...fixture.views.default.window.rows];
    const index = rows.find(row => row.node_id === nodeId).visible_index;
    const row = rows.find(row => row.visible_index === index && (liveReview.window.total > 100
      ? fixture.views.maximum.window.rows.includes(row) || fixture.views.middle.window.rows.includes(row)
      : fixture.views.default.window.rows.includes(row)));
    return Promise.resolve({...liveReview.summary, highlight_revision:revision+1,
      highlight_anchor_node_id:row.node_id, highlight_focus_node_id:row.node_id,
      highlight_focus_visible_index:index, highlighted_count:1});
  },
  getInventoryDetail: (...args) => {
    liveDetails.push(args);
    return Promise.resolve(fixture.snapshots[args[2]] ?? fixture.detail);
  },
  refreshInventory: (...args) => {
    liveRefreshes.push(args.slice(0, 5));
    return Promise.reject(Object.assign(new Error("capacity"), { code: "inventory_capacity" }));
  },
};
const appOverrides = {
  ...await reviewProbeAssets(assetRoot, "panel, readInventory"),
  "bridge.js": viewportBridgeSource("inventoryViewportHarness", [{
    task_id: fixture.views.maximum.summary.task_id, session_id: "3".repeat(32), session_state: "completed",
    session_released: true, task_kind: "inventory", request_id: fixture.views.maximum.summary.request_id,
    plan_request_id: null, session_kind: "inventory", execution_session_id: null,
  }]),
  "panels.js": `import { createWorkPanel as create } from ${JSON.stringify(panelModules.url("panels.js"))};
    export function createWorkPanel(setup, plan, settings, inventory) {
      const panel = create(setup, plan, settings, { ...inventory, onWindow(...args) {
        const promise = inventory.onWindow(...args);
        globalThis.inventoryViewportPromises.push(promise);
        return promise;
      }});
      globalThis.viewport.panels(setup, plan, settings, inventory);
      return panel;
    }`,
  ...viewportShell,
  "appearance.js": "export const installAppearanceReceiver = () => {};",
  "theme.js": "export const installCombobox = () => ({}); export const installThemeCombobox = () => ({}); export const installThemeSelector = () => ({ refresh() {} });",
  "settings.js": "export const installSetupDefaults = () => ({ open() {} });",
  "about.js": "export const installAboutNotices = () => ({ element: document.createElement('dialog') });",
  "execution_confirmation.js": "export const createExecutionConfirmation = () => ({ element: document.createElement('dialog') });",
  "task_status.js": `export * from ${JSON.stringify(modules.url("task_status.js"))};`,
  "review_status.js": `export * from ${JSON.stringify(reviewStatusUrl)};`,
};
const appModules = await assetModules(assetRoot, appOverrides);
const { reviewProbe: app } = await appModules.load("app.js");
const probe = globalThis.viewport;
await new Promise((resolve) => setImmediate(resolve));
const initialTask = probe.task(blank.task_id);
probe.pages.setup.onMode("inventory");
probe.pages.setup.onEdit("source", "C:\\initial");
probe.pages.setup.onStartInventory();
const initialPane = () => walk(app.panel.element).find((value) => value.ariaLabel === "Inventory review");
const initialTitle = () => walk(initialPane()).find((value) => value.classList.contains("nami-plan-review__status-title"));
assert.equal(initialTitle().textContent, "Checking folders");
assert.equal(walk(initialPane()).some((value) => value.getAttribute("role") === "treeitem"), false);
for (let count = 0; count < 20 && typeof admitInitial !== "function"; count += 1) await Promise.resolve();
assert.equal(typeof admitInitial, "function", "the loading attempt reaches folder admission");
admitInitial({purpose: "inventory", choice_id: "initial", display: "C:\\initial", continuation_id: null});
for (let count = 0; count < 12; count += 1) await Promise.resolve();
assert.equal(initialTitle().textContent, "Scanning");
let initialChecks = 0;
delayInitial({canCheck: true, checking: false, message: cause("outcome_delayed"), check: async () => {
  initialChecks += 1;
  startInitial({task_id: initialTask.id, request_id: fixture.views.default.summary.request_id,
    session_id: "9".repeat(32)});
}});
walk(initialPane()).find((value) => value.dataset.action === "inventory-check-outcome").click();
await new Promise((resolve) => setImmediate(resolve));
assert.equal(initialStarts, 1); assert.equal(initialChecks, 1);
assert.equal(initialTitle().textContent, "Scanning", "adopted active scan retains its loading shell");
assert.equal(walk(initialPane()).some((value) => value.getAttribute("role") === "treeitem"), false,
  "Inventory cannot publish rows before session release");
const liveTask = probe.task(fixture.views.maximum.summary.task_id);
const settle = async () => { for (let count = 0; count < 24; count += 1) await Promise.resolve(); };
probe.select(liveTask.id); await settle();
liveReview = liveTask.review.inventoryReview;
const treeRoot = walk(app.panel.element).find((value) => value.getAttribute("role") === "tree");
const treeViewport = walk(app.panel.element).find((value) => value.classList.contains("nami-inventory-review__list"));
treeViewport.clientHeight += 24;
const firstLiveRow = () => treeRoot.children.find((value) => value.getAttribute("role") === "treeitem");
const initialWindow = liveReview.window;
const initialNode = firstLiveRow().dataset.nodeId;
const delayedViewport = () => {
  let resolve;
  const promise = new Promise((accept) => { resolve = accept; });
  return { resolve, promise };
};
viewportReply = delayedViewport();
treeViewport.scrollTop = 300 * 24; treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.equal(viewportCalls.at(-1)[2], 268);
assert.equal(liveReview.activeNodeId, null, "a viewport gap clears the active target");
treeViewport.scrollTop = 280 * 24; treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.equal(viewportCalls.length, 2, "the second viewport intent waits behind the initial read");
treeViewport.scrollTop = 0; treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.equal(viewportPromises.length, 2, "reversal replaces intent behind the same physical read");
viewportReply.resolve(fixture.tail); await settle();
assert.equal(await viewportPromises[0], null);
assert.equal(viewportCalls.length, 2, "covered return prevents queued follow-up work");
assert.equal(liveReview.window === initialWindow, true, "retired viewport reply must not enter cached app state");
app.panel.render(liveTask);
assert.equal(firstLiveRow().dataset.nodeId, initialNode, "later render cannot adopt a rejected window");

// Multiple changing positions share one read. Its overlapping response enters
// both the tree and the app cache immediately, before scrolling has stopped.
for (const input of ["wheel", "pointerdown", "touchstart"]) {
viewportReply = delayedViewport();
const burstRead = viewportReply;
const burstCalls = viewportCalls.length;
const burstPromises = viewportPromises.length;
for (const index of [256, 260, 264, 268, 272, 276, 280, 288]) {
  treeRoot.dispatch(input);
  treeViewport.scrollTop = index * 24; treeViewport.dispatch("scroll");
  while (frames.length) frames.shift()();
}
assert.equal(viewportCalls.length, burstCalls + 1);
assert.equal(viewportPromises.length, burstPromises + 1);
assert.equal(liveReview.pending, null, "viewport reads do not enter action-pending state");
assert.equal(liveTask.attempts.inventoryAction, null);
burstRead.resolve(fixture.tail); await settle();
assertProjectedWindow((await viewportPromises[burstPromises]).window, fixture.tail);
assertProjectedWindow(liveReview.window, fixture.tail);
assert.equal(treeViewport.scrollTop, 288 * 24);
assert.equal(viewportCalls.length, burstCalls + 1, "the first covering reply needs no replacement RPC");
assert.equal(treeRoot.children.filter((value) => value.getAttribute("role") === "treeitem").length,
  fixture.tail.rows.length);
assert.ok(fixture.tail.rows.length <= 256);
Object.assign(liveReview, fixture.views.maximum, { scrollTop: 0 });
app.panel.render(liveTask);
while (frames.length) frames.shift()();
}

// Failed or refused reads settle only their generation. No automatic retry
// occurs at rest, but a changed user viewport can fetch again.
for (const failure of ["error", "conflict"]) {
  const callsBefore = viewportCalls.length;
  viewportReply = delayedViewport();
  treeViewport.scrollTop = 270 * 24; treeViewport.dispatch("scroll");
  while (frames.length) frames.shift()();
  assert.equal(viewportCalls.length, callsBefore + 1);
  viewportReply.resolve(failure === "error"
    ? Promise.reject(new Error("temporary read failure"))
    : { disposition: "conflict" });
  await settle();
  while (frames.length) frames.shift()();
  assert.equal(viewportCalls.length, callsBefore + 1, "failure does not busy-retry");
  viewportReply = delayedViewport();
  treeViewport.scrollTop = 280 * 24; treeViewport.dispatch("scroll");
  while (frames.length) frames.shift()();
  assert.equal(viewportCalls.length, callsBefore + 2, "changed scrolling retries the failed read");
  viewportReply.resolve(fixture.tail); await settle();
  assertProjectedWindow(liveReview.window, fixture.tail);
  Object.assign(liveReview, fixture.views.maximum, { scrollTop: 0, message: null });
  app.panel.render(liveTask);
  while (frames.length) frames.shift()();
}

// Keyboard replacement shares the app read pump: an old scroll cannot receive
// its result, and only the authoritative endpoint may reveal keyboard focus.
viewportReply = delayedViewport();
const beforeKeyboard = viewportReply;
const keyboardCalls = viewportCalls.length;
treeViewport.scrollTop = 256 * 24; treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
treeViewport.scrollTop = 280 * 24; treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
const queuedScroll = viewportPromises.at(-1);
treeRoot.dispatch("keydown", {key:"End"}); await settle();
assert.equal(viewportCalls.length, keyboardCalls+1);
viewportReply = delayedViewport();
beforeKeyboard.resolve(fixture.tail); await settle();
assert.equal(await queuedScroll, null, "keyboard intent retires the held scroll response");
assert.equal(viewportCalls.length, keyboardCalls+2, "only the latest keyboard lookup follows the retired scroll");
const keyboardLookup = viewportReply;
viewportReply = null;
keyboardLookup.resolve(fixture.tail);
await settle();
assert.equal(liveReview.localNodeId, fixture.tail.rows.at(-1).node_id);
assert.equal(liveHighlights.length, 0, "End resolves the local row without host highlight");
assert.equal(treeRoot.getAttribute("aria-activedescendant"), treeRoot.children.at(-2).id);
assert.equal(treeViewport.scrollTop, 301*24-(treeViewport.clientHeight-24));

const resetNavigation = () => {
  Object.assign(liveReview, fixture.views.maximum, {scrollTop:0, message:null, highlightReceipt:null,
    stagedRevision:null, localNodeId:null, reload:null});
  app.panel.render(liveTask);
  while (frames.length) frames.shift()();
  // No commit or scroll moves the active row (M2-B15 D), so a control's focus
  // marks the last fully visible row, row 10, for the keys that follow.
  const row = treeRoot.children.find((value) => value.dataset.nodeId === liveReview.window.rows[10].node_id);
  treeRoot.dispatch("focusin", {target:walk(row).find((value) => value.tagName === "INPUT")});
  assert.equal(treeRoot.getAttribute("aria-activedescendant"), row.id);
};
resetNavigation();
// Outside input retires the held absolute endpoint. Reentry follows the active
// row, even when the server's retained focus differs from it.
for (const [input, fail] of [["pointerdown",false], ["wheel",false], ["touchstart",false], ["keydown",true]]) {
  const row = liveReview.window.rows[10];
  liveReview.summary = {...liveReview.summary, highlight_focus_node_id:row.node_id,
    highlight_anchor_node_id:row.node_id, highlight_focus_visible_index:10, highlighted_count:1};
  viewportReply = delayedViewport();
  const interrupted = viewportReply;
  treeRoot.dispatch("keydown", {key:"End"}); await settle();
  for (const callback of documentListeners.get(input) ?? []) {
    callback({target:document.createElement("button"), key:"ArrowDown"});
  }
  const activeBefore = Number(treeRoot.getAttribute("aria-activedescendant").match(/row-(\d+)$/)[1]);
  treeRoot.dispatch("keydown", {key:"ArrowDown"});
  assert.notEqual(treeRoot.getAttribute("aria-activedescendant"), firstLiveRow().id.replace(/row-\d+$/, "row-300"));
  viewportReply = null;
  interrupted.resolve(fail ? Promise.reject(new Error("retired outside-input failure")) : fixture.tail);
  await settle();
  assert.equal(liveReview.localNodeId, liveReview.window.rows[activeBefore + 1].node_id,
    "outside input clears the held endpoint before keyboard reentry from the active row");
  assert.equal(treeRoot.getAttribute("aria-activedescendant"),
    firstLiveRow().id.replace(/row-\d+$/, `row-${activeBefore + 1}`));
  resetNavigation();
}

viewportReply = delayedViewport();
const heldNavigation = viewportReply;
const heldNavigationCalls = viewportCalls.length;
treeRoot.dispatch("keydown", {key:"End"}); await settle();
for (let index=0; index<25; index+=1) treeRoot.dispatch("keydown", {key:"ArrowDown"});
for (let index=0; index<5; index+=1) treeRoot.dispatch("keydown", {key:"ArrowUp"});
assert.equal(viewportCalls.length, heldNavigationCalls+1, "held keys share one admitted endpoint lookup");
viewportReply = null;
heldNavigation.resolve(fixture.tail); await settle();
assert.equal(viewportCalls.length, heldNavigationCalls+1, "repeats in the pending page need no second read");
assert.equal(liveReview.localNodeId, fixture.tail.rows.at(-6).node_id,
  "edge repeats clamp each event before reversing five rows");
assert.equal(treeRoot.getAttribute("aria-activedescendant"), firstLiveRow().id.replace(/row-\d+$/, `row-${fixture.tail.total-6}`));
resetNavigation();

for (const cancel of [() => firstLiveRow().click(),
  ...["wheel","pointerdown","touchstart"].map(input => () => treeRoot.dispatch(input)),
  ...["ctrlKey","altKey","metaKey"].map(modifier =>
    () => treeRoot.dispatch("keydown", {key:"ArrowDown", [modifier]:true})),
  () => app.panel.renderSettings()]) {
  viewportReply = delayedViewport();
  const held = viewportReply;
  const retainedWindow = liveReview.window;
  const callsBefore = viewportCalls.length;
  treeRoot.dispatch("keydown", {key:"End"}); await settle();
  treeRoot.dispatch("keydown", {key:"End"});
  cancel();
  assert.equal(viewportCalls.length, callsBefore+1, "replacement and cancellation cannot overlap reads");
  viewportReply = null;
  held.resolve(Promise.reject(new Error("retired viewport failure")));
  await settle();
  assertProjectedWindow(liveReview.window, retainedWindow, "a canceled endpoint cannot replace the retained row scope");
  assert.equal(liveReview.message, null, "retired lookup errors are silent");
  resetNavigation();
}

// Flush only the keyboard detail debounce. Range replies remain under the server model.
const flushDetail = async () => {
  const pending = [...timers].filter(([, timer]) => timer.delay === 100);
  assert.equal(pending.length, 1, "only the last keyboard step can own a detail timer");
  const [id, timer] = pending[0];
  timers.delete(id);
  timer.callback();
  await settle();
};
{
  const strictMutation = globalThis.inventoryViewportHarness.mutateInventoryHighlight;
  const liveItems = () => treeRoot.children.filter((value) => value.getAttribute("role") === "treeitem");
  const activeIndex = () => liveItems().findIndex((value) => value.id === treeRoot.getAttribute("aria-activedescendant"));
  const interruptWith = (name, event) => {
    for (const callback of documentListeners.get(name) ?? []) callback(event);
  };
  const modelServer = () => {
    const rows = liveReview.window.rows;
    const rowAt = (index) => rows.find((row) => row.visible_index === index);
    const indexOf = (nodeId) => rows.find((row) => row.node_id === nodeId).visible_index;
    const model = {server: liveReview.summary, sent: [], held: [], hold: false, fail: null};
    globalThis.inventoryViewportHarness.mutateInventoryHighlight = (_id, _view, revision, gesture, nodeId) => {
      model.sent.push([revision, gesture, nodeId]);
      const failure = model.fail;
      model.fail = null;
      if (failure === "throw") return Promise.reject(new Error("highlight transport failed"));
      if (failure === "conflict") {
        // Another writer moved the highlight to row 20 first.
        model.server = {...model.server, highlight_revision:model.server.highlight_revision + 1,
          highlight_anchor_node_id:rowAt(20).node_id, highlight_focus_node_id:rowAt(20).node_id,
          highlight_focus_visible_index:20, highlighted_count:1};
      }
      let reply;
      if (revision !== model.server.highlight_revision) reply = {...model.server, disposition:"conflict"};
      else {
        const server = model.server;
        const index = indexOf(nodeId);
        const extending = gesture === "extend";
        const anchor = extending && server.highlight_anchor_node_id !== null ? server.highlight_anchor_node_id
          : rowAt(index).node_id;
        model.server = {...server, disposition:"applied", highlight_revision:revision + 1,
          highlight_anchor_node_id:anchor, highlight_focus_node_id:rowAt(index).node_id,
          highlight_focus_visible_index:index, highlighted_count:Math.abs(indexOf(anchor) - index) + 1};
        reply = model.server;
      }
      return model.hold ? new Promise((resolve) => model.held.push(() => resolve(reply))) : Promise.resolve(reply);
    };
    model.release = async () => { model.held.shift()(); await settle(); };
    model.rowAt = rowAt;
    model.indexOf = indexOf;
    return model;
  };
  const clickRow = async (index, modifiers) => {
    liveItems().find((value) => value.dataset.nodeId === liveReview.window.rows[index].node_id).dispatch("click", modifiers);
    await settle(); await liveReview.highlightQueue; await settle();
  };
  const down = (shiftKey = false) => treeRoot.dispatch("keydown", {key:"ArrowDown", shiftKey});

  // Shift+Down can land while Space is paging the active folder back in.
  {
    resetNavigation();
    const model = spaceModel = modelServer();
    model.selections = [];
    await clickRow(5);
    await clickRow(0, {shiftKey:true});
    treeRoot.dispatch("wheel");
    treeViewport.scrollTop = 288 * 24;
    treeViewport.dispatch("scroll");
    while (frames.length) frames.shift()();
    await settle();
    assert.equal(activeIndex(), -1);
    assert.equal(liveReview.activeNodeId, model.rowAt(0).node_id);
    model.hold = true;
    down(true);
    await settle();
    assert.equal(model.held.length, 1);
    assert.equal(liveReview.summary.highlighted_count, 6);
    interruptWith("keydown", {target:treeRoot, key:" "});
    treeRoot.dispatch("keydown", {key:" "});
    await settle();
    model.hold = false;
    await model.release();
    await liveReview.highlightQueue; await settle();
    assert.deepEqual(model.selections, [], "detached Space cannot retarget a range to the folder");
    assert.equal(liveReview.summary.highlight_revision, model.server.highlight_revision);
    assert.match(app.panel.element.querySelector(".nami-plan-review__status").textContent,
      /Highlight the intended items again/);
    spaceModel = null;
  }

  // Space while a range extension is still pending must not fall back to
  // the displayed folder when the server has already changed the set.
  {
    resetNavigation();
    const model = spaceModel = modelServer();
    model.selections = [];
    await clickRow(5);
    await clickRow(0, {shiftKey:true});
    assert.ok(model.rowAt(0).is_container && liveReview.summary.highlighted_count === 6);
    model.hold = true;
    down(true);
    await settle();
    assert.equal(model.held.length, 1);
    assert.equal(activeIndex(), 0, "Shift waits for the range before moving the active row");
    const painted = liveReview.summary;
    assert.notEqual(painted.highlight_revision, model.server.highlight_revision);
    const box = liveItems()[0].querySelector(".nami-checkbox");
    const selected = !box.checked;
    interruptWith("keydown", {target:treeRoot, key:" "});
    treeRoot.dispatch("keydown", {key:" "});
    await model.release();
    await liveReview.highlightQueue; await settle();
    assert.deepEqual(model.selections, [["highlight", painted.task_id, painted.request_id,
      painted.view_revision, painted.highlight_revision, selected]], "no replay or fallback to the folder");
    assert.equal(activeIndex(), 0);
    assert.equal(liveItems()[0].querySelector(".nami-checkbox").checked, !selected);
    assert.match(app.panel.element.querySelector(".nami-plan-review__status").textContent,
      /Highlight the intended items again/);
    spaceModel = null;
  }

  // End leaves the displayed range on a folder until its destination page
  // arrives. Space cannot reinterpret that range as the whole folder.
  {
    resetNavigation();
    const model = spaceModel = modelServer();
    model.selections = [];
    await clickRow(5);
    await clickRow(0, {shiftKey:true});
    assert.ok(model.rowAt(0).is_container && liveReview.summary.highlighted_count === 6);
    viewportReply = delayedViewport();
    treeRoot.dispatch("keydown", {key:"End"});
    await settle();
    assert.equal(activeIndex(), 0);
    assert.equal(viewportCalls.at(-1)[2], fixture.tail.total - 1 - 32);
    interruptWith("keydown", {target:treeRoot, key:" "});
    treeRoot.dispatch("keydown", {key:" "});
    await settle();
    viewportReply.resolve(fixture.tail);
    viewportReply = null;
    await settle();
    assert.deepEqual(model.selections.map(call => [call[0], call[4]]), [["highlight", model.server.highlight_revision]],
      "Space before End's page arrives keeps the displayed range, never the former range's folder");
    spaceModel = null;
  }

  // A burst of loaded travel restores row scope even for a host-marked file.
  {
    resetNavigation();
    const model = spaceModel = modelServer();
    model.selections = [];
    await clickRow(5);
    await clickRow(0, {shiftKey:true});
    const [reads, detailsBefore, mutations] = [viewportCalls.length, liveDetails.length, model.sent.length];
    const before = liveItems();
    for (let index = 1; index <= 5; index += 1) {
      down();
      assert.equal(activeIndex(), index);
      assert.equal(liveReview.localNodeId, model.rowAt(index).node_id);
    }
    await settle();
    assert.equal(liveReview.stagedRevision, null);
    assert.equal(liveReview.window.rows[5].highlighted, true, "host marks still include the local row");
    assert.deepEqual(liveItems().filter(item => item.dataset.highlighted === "true").map(item => item.dataset.nodeId),
      [model.rowAt(5).node_id], "only the local row paints after leaving a range");
    liveItems().forEach((item, index) => assertSameNode(item, before[index]));
    assert.deepEqual([viewportCalls.length, liveDetails.length, model.sent.length], [reads, detailsBefore, mutations]);
    await flushDetail();
    assert.equal(liveDetails.length, detailsBefore + 1);
    assert.equal(liveReview.detail.row.node_id, model.rowAt(5).node_id);
    const original = liveReview.window;
    for (const index of [288, 0]) {
      treeRoot.dispatch("wheel");
      treeViewport.scrollTop = index * 24;
      treeViewport.dispatch("scroll");
      while (frames.length) frames.shift()();
      await settle();
    }
    assert.ok(liveReview.window !== original && liveReview.window.rows[5].highlighted);
    assert.equal(liveReview.stagedRevision, null, "rereading old marks cannot restore the set");
    assert.equal(activeIndex(), 5);
    const selected = !liveItems()[5].querySelector(".nami-checkbox").checked;
    treeRoot.dispatch("keydown", {key:" "});
    await settle();
    assert.deepEqual(model.selections, [["row", model.server.task_id, model.server.request_id,
      model.server.view_revision, model.rowAt(5).node_id, selected]]);
    spaceModel = null;
  }

  // Down twice then Shift+Down stages from the last active row.
  {
    resetNavigation();
    const model = modelServer();
    await clickRow(5);
    down();
    down();
    down(true);
    await settle(); await liveReview.highlightQueue;
    assert.deepEqual(model.sent.map(([, gesture, node]) => [gesture, model.indexOf(node)]),
      [["replace", 7], ["extend", 8]]);
    assert.equal(liveReview.stagedRevision, model.server.highlight_revision);
    assert.equal(activeIndex(), 8);
  }

  for (const [key, from, to] of [["ArrowRight", 0, 1], ["ArrowLeft", 5, 0]]) {
    resetNavigation();
    const model = modelServer();
    await clickRow(from);
    interruptWith("keydown", {target:treeRoot, key});
    treeRoot.dispatch("keydown", {key});
    assert.equal(activeIndex(), to);
    assert.equal(liveReview.localNodeId, model.rowAt(to).node_id);
    assert.deepEqual(model.sent, [], "loaded parent and child travel is local");
  }

  // Failure or retirement of a range seed can never publish that seed as a set.
  for (const ending of ["throw", "conflict", "retire"]) {
    resetNavigation();
    const model = modelServer();
    await clickRow(5);
    if (ending === "retire") model.hold = true;
    else model.fail = ending;
    down(true);
    await settle();
    if (ending === "retire") {
      down();
      await model.release();
    }
    await liveReview.highlightQueue; await settle();
    assert.equal(model.sent.length, 1, "the refused gesture is never retried");
    assert.equal(liveReview.stagedRevision, null);
    assert.equal(activeIndex(), ending === "retire" ? 7 : 5,
      "a plain Down continues from the pending target, an unconfirmed range alone cannot move focus");
    if (ending !== "retire") assert.ok(liveReview.reload);
  }
  globalThis.inventoryViewportHarness.mutateInventoryHighlight = strictMutation;
  resetNavigation();
}
app.panel.render(liveTask);
const restoredTree = walk(app.panel.element).find((value) => value.getAttribute("role") === "tree");
// Continue the existing witnesses using the recreated controller/root.
assert.equal(restoredTree, treeRoot);
viewportReply = delayedViewport();
treeViewport.scrollTop = 300 * 24; treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
viewportReply.resolve(fixture.tail); await settle();
assertProjectedWindow(liveReview.window, fixture.tail, "accepted viewport reply becomes the retained window");
assert.equal(firstLiveRow().dataset.nodeId, fixture.tail.rows[0].node_id);
assert.notEqual(liveReview.activeNodeId, null, "accepted viewport retains active identity");
const acceptedScroll = treeViewport.scrollTop;
app.panel.render(liveTask);
assert.equal(treeViewport.scrollTop, acceptedScroll, "rendering the accepted window preserves scrolling");
assert.equal(firstLiveRow().dataset.nodeId, fixture.tail.rows[0].node_id);
viewportReply = null;
Object.assign(liveReview, fixture.views.default, { scrollTop: 0 });
app.panel.render(liveTask);
const liveFolder = fixture.views.default.window.rows.find((row) => row.row_kind === "folder");
const liveFile = fixture.views.default.window.rows.find((row) => row.row_id === "1");
const liveRow = (nodeId) => treeRoot.children.find((value) => value.dataset.nodeId === nodeId);
liveRow(liveFolder.node_id).click();
await settle();
const cardSelection = liveReview.detail;
assert.equal(cardSelection.row.node_id, liveFolder.node_id);
assert.deepEqual(cardSelection.response, fixture.snapshots[liveFolder.node_id]);
const liveDiagnostics = walk(app.panel.element).find((value) => value.classList.contains("nami-plan-review__diagnostics"));
assert.equal(liveDiagnostics.hidden, true);
const beforeArrowDetails = liveDetails.length;
treeRoot.dispatch("keydown", {key: "ArrowDown"});
await flushDetail();
assert.equal(treeRoot.getAttribute("aria-activedescendant"), liveRow(liveFile.node_id).id);
assert.equal(liveReview.detail.row.node_id, liveFile.node_id, "arrows update the card's displayed item");
assert.equal(liveDetails.length, beforeArrowDetails + 1, "accepted highlight reads current details");
assert.equal(liveDiagnostics.hidden, true);
ownedContext(liveRow(liveFile.node_id), "contextmenu", {clientX:100, clientY:100});
const liveRefreshSelected = walk(app.panel.element).find(value => value.dataset.action === "row-refresh");
liveRefreshSelected.click();
liveRefreshSelected.click();
await settle();
assert.equal(liveRefreshes.length, 1, "the page submits one original Refresh despite a pending repeated click");
assert.equal(liveRefreshes[0][0], liveTask.id);
assert.equal(liveRefreshes[0][1], liveTask.snapshot.requestId);
assert.equal(liveRefreshes[0][3], liveReview.summary.view_revision);
assert.equal(liveRefreshes[0][4], liveFile.node_id, "Refresh selected follows the current active row, not the card");
// Retained active identity is independent of both the card and server highlight focus.
resetNavigation();
const retainedLiveRow = liveReview.window.rows[10];
liveReview.detail = cardSelection;
const retainedCard = liveReview.detail;
liveReview.summary = {...liveReview.summary, highlight_focus_node_id:liveReview.window.rows[90].node_id,
  highlight_focus_visible_index:90};
ownedContext(liveRow(retainedLiveRow.node_id), "contextmenu", {clientX:200, clientY:200});
walk(app.panel.element).find(value => value.classList.contains("nami-row-menu")).dispatch("keydown", {key:"Escape"});
assert.notEqual(retainedCard.row.node_id, retainedLiveRow.node_id);
liveReview.window = {...fixture.tail, anchor_node_id:retainedLiveRow.node_id, anchor_visible_index:10};
liveReview.passiveRevealWindow = liveReview.window;
liveReview.follow = {hasTarget:true, eligible:true, enabled:true, scrollOffset:280};
app.panel.render(liveTask);
treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.equal(treeRoot.getAttribute("aria-activedescendant"), null);
assert.equal(liveReview.activeNodeId, retainedLiveRow.node_id);
assert.equal(liveReview.detail, retainedCard);
const beforeRetainedRefresh = liveRefreshes.length;
probe.pages.inventory.onRefresh(liveReview, retainedLiveRow.node_id); await settle();
assert.equal(liveRefreshes.length, beforeRetainedRefresh + 1);
assert.equal(liveRefreshes.at(-1)[4], retainedLiveRow.node_id,
  "app admission accepts retained off-window active identity independent of the card");
const beforeRetainedArrow = viewportCalls.length;
treeRoot.dispatch("keydown", {key:"ArrowDown", shiftKey:true});
await settle(); await liveReview.highlightQueue;
assert.deepEqual(liveHighlights.at(-1), ["extend", fixture.views.maximum.window.rows[11].node_id],
  "first off-window Shift arrow starts from retained active index, not server focus");
assert.ok(viewportCalls.slice(beforeRetainedArrow).some(args => args[4] === retainedLiveRow.node_id),
  "app window wrapper nominates retained identity");
// A same-window passive reveal must use the same retained origin on reentry.
liveReview.summary = {...liveReview.summary, highlight_focus_node_id:liveReview.window.rows[90].node_id,
  highlight_focus_visible_index:90};
liveReview.passiveRevealWindow = liveReview.window;
liveReview.follow.scrollOffset = 20;
app.panel.render(liveTask);
const beforeLocalArrow = liveHighlights.length;
treeRoot.dispatch("keydown", {key:"ArrowDown"});
assert.equal(liveReview.localNodeId, fixture.views.maximum.window.rows[12].node_id);
assert.equal(liveHighlights.length, beforeLocalArrow);
const beforeReloadReview = liveReview;
const beforeReloadNode = liveReview.activeNodeId;
const liveDetailsToggle = walk(app.panel.element).find(value => value.dataset.action === "inventory-details");
liveDetailsToggle.click();
assert.equal(liveDetailsToggle.ariaExpanded, "true");
const retainedKeyboardListener = treeRoot.listeners.get("keydown")[0];
treeRoot.focus();
viewportReply = delayedViewport();
const reloadingReview = app.readInventory(liveTask, "invalidated");
await settle();
assert.equal(liveDetailsToggle.ariaExpanded, "true", "a reread keeps expanded task details mounted");
assertSameNode(document.activeElement, treeRoot, "a reread keeps tree focus");
viewportReply.resolve({...fixture.tail});
await reloadingReview;
viewportReply = null;
liveReview = liveTask.review.inventoryReview;
assert.notEqual(liveReview, beforeReloadReview, "explicit reload replaces the review owner");
assertSameNode(walk(app.panel.element).find(value => value.getAttribute("role") === "tree"), treeRoot,
  "replacement publishes into the mounted tree");
assertSameNode(treeRoot.listeners.get("keydown")[0], retainedKeyboardListener,
  "replacement keeps the live tree controller");
assert.equal(liveDetailsToggle.ariaExpanded, "true", "replacement preserves details expansion");
assertSameNode(document.activeElement, treeRoot, "replacement cannot reclaim focus");
assert.equal(liveReview.detail, null, "replacement retires the old selected evidence");
assert.equal(liveReview.activeNodeId, beforeReloadNode, "reload retains a node proved visible in its new view");
assert.equal(treeRoot.getAttribute("aria-activedescendant"), null, "reload may retain an off-window identity without ARIA");
assert.equal(liveReview.activeRefreshTarget.node_id, beforeReloadNode);
treeRoot.focus();
viewportReply = delayedViewport();
globalThis.inventoryViewportHarness.openInventoryView = async () =>
  ({...fixture.views.maximum.summary, selected_file_count: 1});
const focusMovedReload = app.readInventory(liveTask, "invalidated");
await settle();
const searchDuringReload = walk(app.panel.element).find(value => value.type === "search");
searchDuringReload.focus();
viewportReply.resolve({...fixture.tail});
await focusMovedReload; viewportReply = null;
liveReview = liveTask.review.inventoryReview;
assertSameNode(document.activeElement, searchDuringReload,
  "refresh completion does not steal DOM focus after the user moves to search");
// A real manual scroll during selection settlement disables app-owned Follow.
// Its synchronous render and later progress retain the active Refresh target.
const blockedFollowAnchors = [];
globalThis.inventoryViewportHarness.getInventoryItemAnchor = (...args) => {
  blockedFollowAnchors.push(args);
  return Promise.resolve({disposition:"current", view_revision:liveReview.summary.view_revision,
    node_id:fixture.views.maximum.window.rows[60].node_id, index:60});
};
probe.pages.inventory.onStart(liveReview, "verify");
await settle();
assert.equal(liveTask.snapshot.sessionKind, "verify");
liveReview.window = {...fixture.views.maximum.window, anchor_node_id:liveReview.activeNodeId,
  anchor_visible_index:12};
liveReview.passiveRevealWindow = liveReview.window;
liveReview.scrollTop = 0;
liveReview.follow = {sessionId:liveTask.snapshot.sessionId, enabled:true, eligible:true, hasTarget:true,
  reads:slot("follow"), anchorIndex:20, scrollOffset:20};
const blockedFollowReads = liveReview.follow.reads.token;
app.panel.render(liveTask);
treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
const blockedFollowNode = liveReview.activeNodeId;
const blockedRefreshTarget = liveReview.activeRefreshTarget;
const blockedFollowDetails = liveReview.detail;
const blockedFollowHighlights = liveHighlights.length;
assert.equal(liveReview.follow.reads.token, blockedFollowReads, "a scroll within the Follow target keeps its reads");
// The page's own scroll write for a new window goes through the table, so even
// during the user's gesture its scroll is not the user's and Follow stays on.
assert.ok(treeViewport.scrollTop > 0);
treeViewport.dispatch("wheel");
liveReview.window = {...liveReview.window};
liveReview.scrollTop = 0;
app.panel.render(liveTask);
assert.equal(treeViewport.scrollTop, 0);
treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.deepEqual([liveReview.follow.enabled, liveReview.follow.reads.token], [true, blockedFollowReads],
  "a page's routed scroll write keeps Follow on");
// An explicit Follow offset, such as Go to current, writes during the gesture.
treeViewport.dispatch("wheel");
liveReview.follow.scrollOffset = 30;
liveReview.follow.scrollExplicit = true;
app.panel.render(liveTask);
assert.equal(treeViewport.scrollTop, 30 * 24, "an explicit Follow offset writes during the user's gesture");
treeViewport.dispatch("scroll");
while (frames.length) frames.shift()();
liveReview.operation = {kind:"selection"};
app.panel.render(liveTask);
treeViewport.dispatch("wheel");
treeViewport.scrollTop = 40 * 24;
treeViewport.dispatch("scroll");
assert.equal(liveReview.follow.enabled, false, "blocked scroll-away disables Follow through the real app callback");
assert.notEqual(liveReview.follow.reads.token, blockedFollowReads, "blocked scroll-away retires Follow reads");
liveRow(fixture.views.maximum.window.rows[30].node_id).click();
treeRoot.dispatch("keydown", {key:"Home"});
while (frames.length) frames.shift()();
assert.equal(liveReview.activeNodeId, blockedFollowNode);
assert.deepEqual(liveReview.activeRefreshTarget, blockedRefreshTarget);
assert.equal(liveReview.detail, blockedFollowDetails);
assert.equal(liveHighlights.length, blockedFollowHighlights, "blocked row gestures remain inert");
liveReview.operation = null;
probe.drains.get(liveTask.id).update({session_id:liveTask.snapshot.sessionId,
  session_state:"active", lifecycle_state:"running", session_progress:"continuation", phase:"verify",
  active_item:{item_id:"1:60", item_type:"integrity"}, presentation:{item_percent:25}});
await settle();
while (frames.length) frames.shift()();
assert.equal(liveReview.follow.enabled, false, "later accepted progress cannot resume overridden Follow");
assert.deepEqual(blockedFollowAnchors, []);
assert.equal(treeViewport.scrollTop, 40 * 24);
assert.equal(liveReview.activeNodeId, blockedFollowNode);
assert.deepEqual(liveReview.activeRefreshTarget, blockedRefreshTarget);
probe.drains.get(liveTask.id).update({session_id:liveTask.snapshot.sessionId, session_state:"completed",
  phase:null, active_item:null, presentation:{item_percent:null}});
probe.drains.get(liveTask.id).release();
app.panel.render(liveTask);
assert.equal(liveReview.activeRefreshTarget.node_id, blockedFollowNode);
app.panel.renderSettings();
const menuCalls = [];
const menuPane = createInventoryReviewPanel({
  onViewChange: (...args) => menuCalls.push(["view", ...args]),
  onDetail: (...args) => menuCalls.push(["detail", ...args]),
  onWindow: async () => null, onReload: () => {}, onCheckOutcome: () => {},
  onRefresh: (...args) => menuCalls.push(["refresh", ...args]),
  onVisibility: (...args) => menuCalls.push(["visibility", ...args]),
});
const menuRows = fixture.views.default.window.rows.map((row) => row.row_id === "1"
  ? { ...row, presence: "missing", acknowledged: false } : row);
const menuReview = { ...fixture.views.default, pending: null, detail: null,
  window: { ...fixture.views.default.window, rows: menuRows }, action: slot("review-action") };
const menuTask = taskWith(task, { inventoryReview: menuReview, inventoryLoading: false,
  close: null, inventoryAction: null,
  sessionState: "completed", sessionReleased: true,
  requestId: menuReview.summary.request_id, inventoryViewUnconfirmed: false });
menuPane.render(menuTask);
const menuWalk = () => walk(menuPane.element);
const menuTree = menuWalk().find((value) => value.getAttribute("role") === "tree");
const menuPopup = menuWalk().find((value) => value.classList.contains("nami-row-menu"));
const menuRow = (row) => menuWalk().find((value) => value.dataset.nodeId === row.node_id);
const missingRow = menuRows.find((row) => row.row_id === "1");
const menuFolder = menuRows.find((row) => row.row_kind === "folder");
const menuNotice = menuRows.find((row) => row.warning !== null);
menuReview.detail = { row: menuFolder, state: "current", response: { snapshot: { path: "folder", warning: null }, detail: null } };
menuPane.render(menuTask);
function ownedContext(target, type, fields = {}) {
  let prevented = false, stopped = false;
  target.dispatch(type, {...fields, preventDefault() { prevented = true; },
    stopPropagation() { stopped = true; this.stopped = true; }});
  assert.equal(prevented, true, "owned context gestures suppress browser fallback");
  assert.equal(stopped, true, "owned context gestures do not reach another owner");
}
const menuPointer = (row) => ownedContext(menuRow(row), "contextmenu", {clientX: 1279, clientY: 799});
function checkSavedMenu() {
  menuTask.snapshot.restoreState = "check";
  menuPane.render(menuTask);
  menuPointer(missingRow);
  assert.deepEqual(menuPopup.children.map(item => item.textContent), ["Show details"]);
  menuPopup.children[0].click();
  assert.deepEqual(menuCalls.at(-1), ["detail", menuReview, missingRow.node_id]);
  menuTask.snapshot.restoreState = null;
  menuPane.render(menuTask);
}
menuPointer(missingRow);
assert.equal(menuCalls.length, 0, "right-click has no read or mutation effect");
assert.equal(menuReview.detail.row, menuFolder, "opening context preserves unrelated details");
assert.deepEqual(menuPopup.children.map((item) => item.textContent), ["Show details", "Refresh selected", "Acknowledge missing"]);
assert.equal(menuTree.getAttribute("aria-activedescendant"), menuRow(missingRow).id);
menuPopup.children[2].click();
assert.deepEqual(menuCalls.at(-1), ["visibility", menuReview, "acknowledge", missingRow.node_id]);
assert.equal(menuPopup.hidden, true);
assert.equal(document.activeElement, menuTree);
menuTree.dispatch("keydown", {key: "F10", shiftKey: true});
assert.equal(menuPopup.hidden, false, "keyboard context uses the tree active row");
menuPopup.children[0].click();
assert.deepEqual(menuCalls.at(-1), ["detail", menuReview, missingRow.node_id]);
assert.equal(menuWalk().find((value) => value.classList.contains("nami-plan-review__diagnostics")).hidden, false);
menuPointer(missingRow);
menuPopup.children[1].click();
assert.deepEqual(menuCalls.at(-1), ["refresh", menuReview, missingRow.node_id, menuRow(missingRow)]);
menuPointer(menuFolder);
assert.equal(menuPopup.children.some((value) => value.dataset.action === "row-acknowledge"), false,
  "missing descendant counts do not authorize context acknowledgement of a present folder");
assert.ok(menuPopup.children.some((value) => value.dataset.action === "row-refresh"));
menuPointer(menuNotice);
assert.deepEqual(menuPopup.children.map((item) => item.textContent), ["Show details"]);
menuReview.detail = { row: missingRow, state: "current", response: fixture.detail };
menuPane.render(menuTask);
assert.equal(menuPopup.children.some(value => value.dataset.action === "row-refresh"), false,
  "a notice has no Refresh action even when an eligible card is retained");
menuPointer(menuFolder);
menuWalk().find((value) => value.dataset.action === "inventory-acknowledge").click();
assert.deepEqual(menuCalls.at(-1), ["visibility", menuReview, "acknowledge", missingRow.node_id],
  "acknowledgement retains the card item while a different row is active");
menuReview.detail = { ...menuReview.detail, row: { ...missingRow, acknowledged: true } };
menuPane.render(menuTask);
menuWalk().find((value) => value.dataset.action === "inventory-restore").click();
assert.deepEqual(menuCalls.at(-1), ["visibility", menuReview, "restore", missingRow.node_id],
  "Restore retains the card item while a different row is active");
menuReview.window = {...menuReview.window, rows:menuReview.window.rows.map(row =>
  row.node_id === missingRow.node_id ? {...row, acknowledged:true} : row)};
menuPane.render(menuTask);
menuPointer(missingRow);
const restoreMissing = menuPopup.children.find(value => value.dataset.action === "row-restore");
assert.equal(restoreMissing.textContent, "Restore missing");
restoreMissing.click();
assert.deepEqual(menuCalls.at(-1), ["visibility", menuReview, "restore", missingRow.node_id]);
checkSavedMenu();
menuReview.window = {...menuReview.window, rows:menuReview.window.rows.map(row =>
  row.node_id === missingRow.node_id ? {...row, acknowledged:false} : row)};
checkSavedMenu();
menuPane.render(menuTask);
menuPointer(missingRow);
const overlayRefresh = menuPopup.children.find(value => value.dataset.action === "row-refresh");
const overlayInvoker = menuRow(missingRow);
menuReview.window = {...menuReview.window, rows:menuReview.window.rows.map(row => ({...row}))};
menuPane.render(menuTask);
assert.equal(menuPopup.hidden, false, "same-node overlay does not close an owned menu");
assert.notEqual(menuRow(missingRow), overlayInvoker);
overlayRefresh.click();
assert.deepEqual(menuCalls.at(-1), ["refresh", menuReview, missingRow.node_id, menuRow(missingRow)],
  "overlay action uses the current row element");
const replacedField = (owner, key, replacement) => () => {
  const original = owner[key];
  owner[key] = replacement;
  return () => { owner[key] = original; };
};
// A renewed action token cannot be put back; a menu opened later captures the new one.
for (const [key, invalidate] of [["view_revision", replacedField(menuReview.summary, "view_revision", 19)],
  ["request_id", replacedField(menuReview.summary, "request_id", "f".repeat(32))],
  ["action", () => { menuReview.action.renew(); return () => {}; }],
  ["restoreState", replacedField(menuTask.snapshot, "restoreState", "check")],
  ["sessionId", replacedField(menuTask.snapshot, "sessionId", "e".repeat(32))]]) {
  menuPointer(missingRow);
  const stale = menuPopup.children[0];
  const restore = invalidate();
  menuPane.render(menuTask);
  assert.equal(menuPopup.hidden, true, `${key} invalidates the menu`);
  const callCount = menuCalls.length;
  stale.click();
  assert.equal(menuCalls.length, callCount);
  restore();
  menuPane.render(menuTask);
}
menuPointer(missingRow);
const staleAcknowledge = menuPopup.children[2];
menuReview.pending = "view";
menuPane.render(menuTask);
const menuBeforeStale = menuCalls.length;
menuPointer(missingRow);
ownedContext(menuTree, "keydown", {key: "F10", shiftKey: true});
assert.equal(menuPopup.hidden, true);
staleAcknowledge.click();
assert.equal(menuCalls.length, menuBeforeStale);
assert.equal(menuPopup.hidden, true);
menuReview.pending = null;
menuTask.review.inventoryViewUnconfirmed = true;
menuPane.render(menuTask);
menuPointer(missingRow);
assert.deepEqual(menuPopup.children.map((item) => item.textContent), ["Show details", "Refresh selected"]);
menuTask.attempts.close = {state:"sending"};
menuPane.render(menuTask);
assert.equal(menuPopup.hidden, true);
menuTask.attempts.close = null;
menuTask.review.inventoryViewUnconfirmed = false;
menuPane.render(menuTask);
menuPointer(missingRow);
menuPopup.dispatch("keydown", {key: "Escape"});
assert.equal(document.activeElement, menuTree);
assert.equal(menuTree.getAttribute("aria-activedescendant"), menuRow(missingRow).id);
menuTree.dispatch("keydown", {key: "ContextMenu"});
assert.equal(menuPopup.hidden, false);
const missingInvoker = menuRow(missingRow);
// A node leaves the view only with a new view revision, whose window's
// anchor reports the active node gone.
menuReview.summary = {...menuReview.summary, view_revision:menuReview.summary.view_revision + 1};
menuReview.window = {...menuReview.window, rows:menuRows.filter(row => row !== missingRow),
  view_revision:menuReview.summary.view_revision, anchor_node_id:missingRow.node_id, anchor_visible_index:null};
const beforeMissingOwner = menuCalls.length;
ownedContext(missingInvoker, "contextmenu", {clientX: 200, clientY: 200});
assert.equal(menuCalls.length, beforeMissingOwner, "a missing current-window node cannot dispatch");
menuPane.render(menuTask);
assert.equal(menuPopup.hidden, true);
ownedContext(missingInvoker, "contextmenu", {clientX: 200, clientY: 200});
assert.equal(menuPopup.hidden, true);
assert.equal(menuCalls.length, beforeMissingOwner);
// It returns in another view; no active node is nominated now.
menuReview.summary = {...menuReview.summary, view_revision:menuReview.summary.view_revision + 1};
menuReview.window = {...menuReview.window, rows:menuRows, view_revision:menuReview.summary.view_revision,
  anchor_node_id:null, anchor_visible_index:null};
menuPane.render(menuTask);
menuPointer(missingRow);
assert.equal(menuPopup.hidden, false);
menuPane.dispose();
assert.equal(menuPopup.hidden, true, "dispose closes an open row menu");
staleAcknowledge.click();
assert.equal(menuCalls.length, menuBeforeStale);
const folderCalls = [];
const folderPane = createInventoryReviewPanel({
  onViewChange: () => {}, onDetail: () => {}, onWindow: async () => null,
  onReload: () => {}, onCheckOutcome: () => {}, onRefresh: () => {},
  onVisibility: (...args) => folderCalls.push(args),
});
const folderReview = {...fixture.missing_folder, pending:null, detail:null, action:slot("review-action")};
const folderTask = taskWith(menuTask, { inventoryReview:folderReview,
  requestId:folderReview.summary.request_id});
folderPane.render(folderTask);
const folderDomain = folderReview.window.rows.find(row => row.row_id === "3");
assert.equal(folderDomain.is_container, true);
assert.equal(folderDomain.presence, "missing");
const folderElement = walk(folderPane.element).find(value => value.dataset.nodeId === folderDomain.node_id);
ownedContext(folderElement, "contextmenu", {clientX: 200, clientY: 200});
const folderPopup = walk(folderPane.element).find(value => value.classList.contains("nami-row-menu"));
assert.ok(folderPopup.children.some(value => value.dataset.action === "row-acknowledge"));
assert.equal(folderPopup.children.some(value => /restore/i.test(value.textContent)), false);
folderPopup.children.find(value => value.dataset.action === "row-acknowledge").click();
assert.deepEqual(folderCalls, [[folderReview, "acknowledge", folderDomain.node_id]]);
folderReview.detail = {row: folderDomain, state: "loading"};
folderPane.render(folderTask);
assert.doesNotMatch(text(folderPane.element), /Folder not fully local|undefined/);
folderReview.detail = {row:folderDomain, state:"current", response:{detail:{...fixture.detail.detail,
  row:{...fixture.detail.detail.row, presence:"missing", missing_since:"2026-01-02T03:04:00+00:00"},
  observed:{...fixture.detail.detail.observed, kind:"directory"}}}};
folderPane.render(folderTask);
const folderDetails = walk(folderPane.element).find(value => value.ariaLabel === "Item details");
assert.match(text(folderDetails), /Folder scope.*Observed modified.*Last observed/);
assert.doesNotMatch(text(folderDetails), /verified|Verification|Checksum|Attested|Algorithm|Observed size/i);
assert.equal(folderDetails.children.at(-1).hidden, false, "folder advisory accompanies eligible actions");
const savedFolderRollup = folderDomain.rollup;
folderReview.detail.row = {...folderDomain, rollup:{...savedFolderRollup, missing:0, acknowledged:0}};
folderPane.render(folderTask);
assert.equal(folderDetails.children.at(-2).hidden, true);
assert.equal(folderDetails.children.at(-1).hidden, true, "folder advisory hides with all actions");
folderReview.detail.row = folderDomain;
folderPane.render(folderTask);
assert.equal(folderDetails.children.at(-2).children[0].textContent, "Acknowledge all");
assert.equal(folderDetails.children.at(-2).children[1].textContent, "Restore all");
folderPane.dispose();
const presentationRows = [
  {...real, node_id:"presence-return", reappeared:true, verification_state:"unverified"},
  {...real, node_id:"presence-mismatch", reappeared:true, verification_state:"mismatched"},
  {...real, node_id:"presence-missing", presence:"missing", acknowledged:true},
  {...real, node_id:"partial-folder", row_id:null, presence:null, verification_state:null,
    is_container:true, expanded:false, rollup:{...real.rollup, size_partial:true, size_overflow:false}},
  {...real, node_id:"overflow-folder", row_id:null, presence:null, verification_state:null,
    is_container:true, expanded:false, rollup:{...real.rollup, size_partial:false, size_overflow:true}},
  {...real, node_id:"adopted", checksum_provenance:"adopted", verification_state:"unverified"},
].map((row, index) => ({...row, visible_index:index}));
const presentationReview = {...fixture.views.default, pending:null, detail:null,
  window:{...fixture.views.default.window, offset:0, total:presentationRows.length, rows:presentationRows},
  action:slot("review-action")};
const presentationTask = taskWith(menuTask, { inventoryReview:presentationReview});
const copiedStarts = [];
const presentationPane = createInventoryReviewPanel({onViewChange:()=>{}, onDetail:()=>{},
  onWindow:async()=>null, onReload:()=>{}, onCheckOutcome:()=>{}, onRefresh:()=>{}, onVisibility:()=>{},
  onCopiedStart:(...args)=>copiedStarts.push(args)});
presentationPane.render(presentationTask);
const presented = walk(presentationPane.element).filter(value => value.getAttribute("role") === "treeitem");
assert.deepEqual(presented.map(value => value.querySelector(".nami-file-state-label").textContent),
  ["Reappeared", "Mismatch", "Missing", "", "", "Unverified"]);
assert.deepEqual(presented.map(value => value.querySelector(".nami-file-row__notes").textContent),
  ["", "", "Acknowledged", "Partial size", "Size overflow", "Adopted"]);
assert.equal(presented[5].querySelector(".nami-inventory-row__checksum").title, `Adopted checksum: ${real.recorded_checksum}`);
assert.equal(presented[0].querySelector(".nami-inventory-row__checksum").textContent, real.recorded_checksum.slice(0, 8));
assert.equal(presented[1].querySelector(".nami-integrity-row__presence").dataset.integrity, "mismatched");
for (const [patch, expected] of [[{presence:"present", verification_state:"unverified", reappeared:false}, "Present"],
  [{presence:"missing"}, "Missing"], [{presence:"present", reappeared:true}, "Reappeared"],
  [{presence:"unsupported"}, "Unsupported"], [{presence:"present", verification_state:"error", reappeared:false}, "Error"]]) {
  presentationReview.window = {...presentationReview.window, rows:[{...folderDomain, ...patch}]};
  presentationPane.render(presentationTask);
  const state = presentationPane.element.querySelector(".nami-integrity-row__presence");
  assert.equal(state.querySelector(".nami-file-state-label").textContent, expected);
}
// A missing cell value reads "—"; the tooltip keeps the detail wording.
presentationReview.window = {...presentationReview.window, rows:[{...real, node_id:"missing-values",
  size:null, mtime_ns:null, recorded_checksum:null, visible_index:0}]};
presentationPane.render(presentationTask);
const missingValues = walk(presentationPane.element).find(value => value.getAttribute("role") === "treeitem");
assert.deepEqual([".nami-inventory-row__checksum", ".nami-inventory-row__size", ".nami-inventory-row__modified"]
  .map(selector => missingValues.querySelector(selector).textContent), ["—", "—", "—"]);
assert.equal(missingValues.querySelector(".nami-inventory-row__size").title, "Own file size: Unavailable.");
// A scan notice is not an item: its item cells stay blank even with values present.
presentationReview.window = {...presentationReview.window, rows:[{...real, node_id:"notice-values",
  warning:notice.warning, visible_index:0}]};
presentationPane.render(presentationTask);
const noticeValues = walk(presentationPane.element).find(value => value.getAttribute("role") === "treeitem");
assert.deepEqual([".nami-inventory-row__checksum", ".nami-inventory-row__size", ".nami-inventory-row__modified"]
  .map(selector => noticeValues.querySelector(selector).textContent), ["", "", ""]);
presentationReview.window = {...presentationReview.window, rows:presentationRows};
presentationPane.render(presentationTask);
const scanTitleTask = taskWith(presentationTask, { taskKind:"inventory", sessionKind:"inventory",
  inventoryError:null, snapshot:null});
for (const [sessionState, title] of [["completed", "Inventory scan completed"],
  ["refused", "Inventory scan did not start"], ["failed", "Inventory scan failed"],
  ["canceled", "Inventory scan canceled"], ["active", "Scanning"]]) {
  presentationPane.render(taskWith(scanTitleTask, { sessionState}));
  assert.equal(presentationPane.element.querySelector(".nami-plan-review__status-title").textContent, title);
}
presentationPane.render(taskWith(scanTitleTask, { sessionState:"refused", inventoryError:task.causes.inventoryError}));
assert.equal(presentationPane.element.querySelector(".nami-plan-review__status-title").textContent,
  "Scan did not start", "retained inventory errors keep their distinct headline");
// A complete terminal result, as the bridge validates one; each case overrides what it tests.
const endedResult = (overrides = {}) => ({headline:"success", filesystem:"completed", integrity:"verified",
  recording:"ok", audit:"ok", disposition:"ran", canceled:false, phases:[{phase:"verify"}],
  bytes_done:"0", bytes_total:"0", error:null, recording_degraded_items:0, recording_issues:[],
  omitted_detail_count:0, presentation_omitted_detail_count:0, review_refusal:null, ...overrides});
for (const [phase, label] of [["baseline", "Baseline"], ["verify", "Verification"], ["rebaseline", "Rebaseline"]]) {
  presentationTask.snapshot.sessionState = "completed";
  presentationTask.snapshot.snapshot = {terminal_result: {phases: [{phase}]}};
  // The title names the current session's own run: a scan is never titled by
  // an integrity phase (M2-B7 O5, S1).
  presentationTask.snapshot.sessionKind = "inventory";
  presentationPane.render(presentationTask);
  assert.equal(presentationPane.element.querySelector(".nami-plan-review__status-title").textContent, "Inventory scan completed");
  presentationTask.snapshot.sessionKind = phase;
  presentationPane.render(presentationTask);
  assert.equal(presentationPane.element.querySelector(".nami-plan-review__status-title").textContent, `${label} completed`);
}
presentationTask.snapshot.sessionKind = "inventory";
const overlayItem = {row_id:real.row_id, result:"verified", reason:null, recording:"ok",
  record_disposition:null, detail_omitted_count:0};
const overlay = {request_id:"c".repeat(32), session_id:"d".repeat(32), mode:"verify",
  location_id:presentationReview.summary.location_id, revision:1, complete:false, gap:true, outcome:null,
  items:[overlayItem]};
presentationTask.snapshot.requestId = overlay.request_id;
presentationTask.snapshot.sessionId = overlay.session_id;
presentationTask.snapshot.sessionKind = "verify";
presentationTask.snapshot.sessionState = "active";
presentationTask.snapshot.sessionReleased = false;
presentationTask.snapshot.snapshot = null;
presentationReview.window = {...presentationReview.window, integrity:overlay};
presentationReview.detail = {row:presentationRows[0], state:"current", response:{...fixture.detail,
  detail:{...fixture.detail.detail, attestation:null}, integrity:overlay}};
presentationPane.render(presentationTask);
assert.equal(walk(presentationPane.element).some(value => Object.hasOwn(value.dataset, "inventoryIntegrityFacts")), false,
  "task details omit the retained-window result paragraph");
assert.match(presentationPane.element.querySelector('.nami-plan-review__status').textContent,
  /Integrity event history has gaps/);
// While a Resume request is pending the toggle refuses Resume, so the paused
// wording names none.
presentationPane.render(taskWith(presentationTask, {
  snapshot:liveSnapshot(overlay.session_id, "paused"),
  inventoryAction:{kind:"integrity-control", sessionId:overlay.session_id, actionName:"resume",
    pending:true, accepted:false, recovery:null, refusal:null}}));
assert.match(presentationPane.element.querySelector('.nami-plan-review__status').textContent,
  /Verification is paused\. Inventory/);
presentationPane.render(presentationTask);
assert.doesNotMatch(presentationPane.element.querySelector('.nami-plan-review__status').textContent, /paused/);
assert.equal(walk(presentationPane.element).find(value => Object.hasOwn(value.dataset, "integrityState")).dataset.integrityState,
  "verified");
assert.ok(walk(presentationPane.element).some(value => value.classList.contains("nami-file-state-label")
  && value.textContent === "Verified"));
const resultPresence = walk(presentationPane.element).find(value => Object.hasOwn(value.dataset, "integrityState"));
assert.equal(resultPresence.classList.contains("nami-integrity-row__presence"), true);
assert.equal(resultPresence.parentElement.querySelector(".nami-file-row__notes").children.length, 0);
presentationReview.window = {...presentationReview.window, integrity:{...overlay, items:[]}};
presentationTask.snapshot.snapshot = {session_id:overlay.session_id, session_state:"active", phase:"verify",
  presentation:{value:25, determinate:true, indeterminate:false, items_done:0, items_total:1}, terminal_result:null};
presentationTask.snapshot.progressPresentation = {phase:"verify", itemPercent:25,
  activeItem:{item_type:"integrity", item_id:`${overlay.location_id}:${real.row_id}`}};
presentationPane.render(presentationTask);
const progressRow = walk(presentationPane.element).find(value => value.dataset.nodeId === "presence-return");
const progressCheckbox = progressRow.querySelector(".nami-checkbox");
const progressPresence = progressRow.querySelector(".nami-integrity-row__presence");
progressCheckbox.focus();
const activeBar = () => progressPresence.querySelector(".nami-progress");
assert.equal(activeBar().ariaValueNow, "25");
const originalTrack = activeBar();
assert.equal(originalTrack.style.values.get("--nami-progress-step"), "0ms");
presentationTask.snapshot.progressPresentation = {...presentationTask.snapshot.progressPresentation, itemPercent:70};
presentationPane.render(presentationTask);
assert.equal(activeBar().ariaValueNow, "70");
assertSameNode(activeBar(), originalTrack, "progress keeps the live track attached");
assert.equal(originalTrack.detachCount ?? 0, 0);
const glide = parseInt(originalTrack.style.values.get("--nami-progress-step"), 10);
assert.ok(glide >= 50 && glide <= 400);
assertSameNode(progressCheckbox.parentElement.parentElement, progressRow, "progress retains the row");
assertSameNode(document.activeElement, progressCheckbox, "progress retains checkbox focus");
for (const patch of [{itemPercent:null}, {activeItem:{item_type:"integrity", item_id:"foreign:row"}}]) {
  const saved = presentationTask.snapshot.progressPresentation;
  presentationTask.snapshot.progressPresentation = {...saved, ...patch};
  presentationPane.render(presentationTask);
  assert.equal(activeBar(), null, "unknown percentage or another item cannot display a determinate bar");
  if (patch.itemPercent === null) assert.equal(progressPresence.querySelector(".nami-file-state-label").textContent, "Verifying");
  presentationTask.snapshot.progressPresentation = saved;
}
for (const patch of [{sessionState:"completed"}, {sessionKind:"inventory"},
  {snapshot:{...presentationTask.snapshot.snapshot, session_id:"foreign-session"}}]) {
  const saved = taskWith(presentationTask);
  taskAssign(presentationTask, patch);
  presentationPane.render(presentationTask);
  assert.equal(activeBar(), null, "only the current active integrity session supplies progress");
  Object.assign(presentationTask, saved);
}
presentationReview.window = {...presentationReview.window, integrity:overlay};
presentationPane.render(presentationTask);
assert.equal(walk(presentationPane.element).some(value => value.classList.contains("nami-progress--inline")), false,
  "settled current-session result supersedes an active item sample");
presentationTask.snapshot.snapshot = null;
presentationTask.snapshot.progressPresentation = null;
for (const [mode, owner, result] of [["baseline", "Baseline", "baselined"],
  ["rebaseline", "Rebaseline", "baselined"]]) {
  presentationReview.window = {...presentationReview.window,
    integrity:{...overlay, mode, items:[{...overlayItem, result}]}};
  presentationPane.render(presentationTask);
  assert.ok(walk(presentationPane.element).some(value => value.classList.contains("nami-file-state-label")
    && value.textContent === "Baselined"), `${owner} has a compact row result label`);
  assert.ok(walk(presentationPane.element).some(value => value.dataset.integrityState === "baselined"
    && value.title.startsWith(`${owner} · Baselined`)), `${owner} remains in the result tooltip`);
}
presentationReview.window = {...presentationReview.window, integrity:overlay};
presentationPane.render(presentationTask);
assert.match(text(walk(presentationPane.element).find(value => value.ariaLabel === "Item details")),
  /Checksum No baseline evidence.*Verification result Verified/,
  "ordinary detail remains visible when ledger attestation is absent");
const ordinaryDetailText = text(walk(presentationPane.element).find(value => value.ariaLabel === "Item details"));
const retainedDetailBody = presentationPane.element.querySelector(".nami-plan-review__detail-body");
const retainedDetailFacts = [...retainedDetailBody.children];
let detailTextWrites = 0;
for (const node of retainedDetailFacts) {
  let value = node.textContent;
  Object.defineProperty(node, "textContent", {get() { return value; },
    set(next) { value = next; detailTextWrites += 1; this.replaceChildren(); }});
}
presentationPane.render(presentationTask);
for (const [index, node] of retainedDetailFacts.entries()) assertSameNode(retainedDetailBody.children[index], node,
  "unchanged Inventory detail facts retain their nodes");
assert.equal(detailTextWrites, 0, "unchanged Inventory detail facts retain their text nodes");
assert.match(ordinaryDetailText, /Recording OK/);
presentationReview.window = {...presentationReview.window,
  integrity:{...overlay, items:[{...overlayItem, record_disposition:"applied"}]}};
presentationReview.detail.response = {...presentationReview.detail.response, integrity:presentationReview.window.integrity};
presentationPane.render(presentationTask);
assert.match(text(walk(presentationPane.element).find(value => value.ariaLabel === "Item details")), /Recording OK · applied/);
presentationReview.detail.response = {...presentationReview.detail.response, integrity:overlay};
assert.doesNotMatch(ordinaryDetailText, /Record disposition/);
presentationReview.window = {...presentationReview.window,
  integrity:{...overlay, revision:2, complete:true, gap:false, outcome:"completed", items:[]}};
presentationTask.snapshot.sessionState = "completed";
presentationTask.snapshot.sessionReleased = true;
presentationTask.snapshot.snapshot = {session_id:overlay.session_id, session_state:"completed", phase:"verify",
  presentation:{value:100, determinate:true, indeterminate:false, items_done:0, items_total:0},
  terminal_result:endedResult({headline:"partial", error:"One result needs review"})};
presentationPane.render(presentationTask);
assert.equal(walk(presentationPane.element).some(value => Object.hasOwn(value.dataset, "inventoryIntegrityFacts")), false);
assert.equal(walk(presentationPane.element).some(value => Object.hasOwn(value.dataset, "integrityState")), false,
  "terminal zero-result replacement removes the live subset");
assert.equal(presentationPane.element.querySelector(".nami-plan-review__status-title").textContent,
  "Verification needs review", "terminal reconciliation is not presented as successful completion");
assert.match(presentationPane.element.querySelector('.nami-plan-review__status').textContent, /One result needs review/);
assert.doesNotMatch(presentationPane.element.querySelector('.nami-plan-review__status').textContent, /event history has gaps/);
presentationPane.render(taskWith(presentationTask, { snapshot:{...presentationTask.snapshot.snapshot,
  terminal_result:endedResult({headline:"verification-incomplete", integrity:"baselined"})}}));
assert.equal(presentationPane.element.querySelector('.nami-plan-review__status-title').textContent, 'Baseline created');
assert.match(presentationPane.element.querySelector('.nami-plan-review__status').textContent,
  /new baselines, not verification/);
{
  // An ended run states degraded item recording and audit on the card whatever its
  // headline, and Details keep the axes and issues (task_status.js owns the words).
  const card = presentationPane.element.querySelector(".nami-plan-review__summary");
  const titleOf = () => presentationPane.element.querySelector(".nami-plan-review__status-title").textContent;
  const statusOf = () => presentationPane.element.querySelector(".nami-plan-review__status").textContent;
  const axesOf = () => walk(presentationPane.element).find(value => Object.hasOwn(value.dataset, "inventoryRunAxes"));
  const issuesOf = () => walk(presentationPane.element).find(value => Object.hasOwn(value.dataset, "inventoryRunIssues"));
  const RECORDING = "Item recording degraded: some item results may not be saved. This does not affect your files.";
  const AUDIT = "History recording degraded: some or all of this run may be missing from History. This does not affect your files.";
  const issue = {reason:"final-flush-failed", detail:"ledger-sentinel"};
  const recording = {recording:"degraded", recording_degraded_items:2, recording_issues:[issue]};
  const issues = "Recording Final flush failed: ledger-sentinel · 2 items have degraded recording";
  for (const [sessionState, facts, title, tone, warnings, axesText, issuesText] of [
    ["completed", {headline:"mismatch", integrity:"mismatch", audit:"degraded"}, "Verification needs review",
      "error", [AUDIT], "Item recording: OK · Audit: Degraded", ""],
    ["failed", {headline:"failed", filesystem:"failed", ...recording}, "Verification needs review",
      "error", [RECORDING], "Item recording: Degraded · Audit: OK", issues],
    ["completed", {headline:"degraded", audit:"degraded"}, "Verification completed",
      "degraded", [AUDIT], "Item recording: OK · Audit: Degraded", ""],
    ["canceled", {headline:"canceled", canceled:true, ...recording, audit:"degraded"}, "Verification canceled",
      "degraded", [RECORDING, AUDIT], "Item recording: Degraded · Audit: Degraded", issues],
    // A canceled run says what it had found by then.
    ["canceled", {headline:"canceled", canceled:true, integrity:"modified"}, "Verification canceled",
      "degraded", ["A checked file had been modified."], "Item recording: OK · Audit: OK", ""],
    ["canceled", {headline:"canceled", canceled:true, integrity:"missing"}, "Verification canceled",
      "degraded", ["A checked file was missing."], "Item recording: OK · Audit: OK", ""],
    ["canceled", {headline:"mismatch", canceled:true, integrity:"mismatch"}, "Verification needs review",
      "error", [], "Item recording: OK · Audit: OK", ""],
    ["canceled", {headline:"canceled", canceled:true, integrity:"incomplete"}, "Verification canceled",
      "canceled", [], "Item recording: OK · Audit: OK", ""],
    ["completed", {headline:"verification-incomplete", integrity:"incomplete"}, "Verification incomplete",
      "degraded", [], "Item recording: OK · Audit: OK", ""],
  ]) {
    const label = facts.headline;
    presentationPane.render(taskWith(presentationTask, {sessionState, inventoryError:null, snapshot:{...presentationTask.snapshot.snapshot,
      session_state:sessionState, terminal_result:endedResult(facts),
      started_at:"2026-09-22T02:00:00Z", ended_at:"2026-09-22T02:01:05Z"}}));
    assert.equal(titleOf(), title, label);
    // The time line is worded by how the session ended.
    assert.match(presentationPane.element.querySelector(".nami-plan-review__status-summary").textContent,
      new RegExp(`^${sessionState[0].toUpperCase()}${sessionState.slice(1)} \\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2} · 1m 5s elapsed · `), label);
    assert.equal(card.dataset.status, tone, label);
    for (const warning of warnings) assert.ok(statusOf().includes(warning), `${label}: card states ${warning}`);
    if (!warnings.length) assert.doesNotMatch(statusOf(), /degraded/i, label);
    if (label === "degraded") assert.doesNotMatch(statusOf(), /Verification incomplete/, label);
    assert.equal(axesOf().textContent, axesText, label);
    assert.equal(axesOf().hidden, false, label);
    assert.equal(issuesOf().textContent, issuesText, label);
    assert.equal(issuesOf().hidden, issuesText === "", label);
  }
  // A created baseline keeps its title when an axis degraded; the warning follows and the card is not the clean kind.
  presentationPane.render(taskWith(presentationTask, {sessionState:"completed", inventoryError:null,
    snapshot:{...presentationTask.snapshot.snapshot, session_state:"completed",
      terminal_result:endedResult({headline:"verification-incomplete", integrity:"baselined", audit:"degraded"})}}));
  assert.equal(titleOf(), "Baseline created");
  assert.equal(card.dataset.status, "degraded");
  assert.ok(statusOf().includes(AUDIT));
  // What the run did stays stated beside the warning (M2-B7 O5, F3).
  assert.ok(statusOf().includes("Files without prior checksums received new baselines, not verification."),
    "a degraded Baseline created keeps its baseline sentence");
  // An inventory scan whose History recording degraded says so, and does not read completed (F6).
  {
    presentationPane.render(taskWith(presentationTask, {sessionKind:"inventory", sessionState:"completed", inventoryError:null,
      snapshot:{...presentationTask.snapshot.snapshot, session_state:"completed", phase:"inventory",
        terminal_result:endedResult({headline:"success", audit:"degraded"})}}));
    assert.equal(titleOf(), "Inventory scan completed", "a scan is titled by its own run");
    assert.ok(statusOf().includes(AUDIT), "a scan's degraded History recording is stated");
    assert.equal(card.dataset.status, "degraded", "a scan with a warning does not read completed");
    // A scan's result error is its own advice on the card (endedRunStatement).
    presentationPane.render(taskWith(presentationTask, {sessionKind:"inventory", sessionState:"completed", inventoryError:null,
      snapshot:{...presentationTask.snapshot.snapshot, session_state:"completed", phase:"inventory",
        terminal_result:endedResult({headline:"success", error:"scan-error-sentinel"})}}));
    assert.ok(statusOf().includes("scan-error-sentinel"), "a scan's result error shows on the card");
  }
  // The axes belong to the ended run: a running session shows none.
  presentationPane.render(taskWith(presentationTask, {sessionState:"active", snapshot:{...presentationTask.snapshot.snapshot,
    session_state:"active", terminal_result:null}}));
  assert.equal(axesOf().hidden, true, "a running session has no run axes");
  // A live run's degraded audit leads the card's status in the same words
  // (task_status.js liveWarnings) and changes no title or tone; the reducer
  // drops it at the terminal state, and the result's own warning follows.
  for (const lifecycle of ["running", "paused"]) {
    const live = (degraded) => taskWith(presentationTask, {sessionState:"active", inventoryError:null,
      snapshot:{...presentationTask.snapshot.snapshot, session_state:"active", lifecycle_state:lifecycle,
        terminal_result:null, live_audit_degraded:degraded}});
    presentationPane.render(live(false));
    const [title, tone, status] = [titleOf(), card.dataset.status, statusOf()];
    assert.doesNotMatch(status, /History recording degraded/, lifecycle);
    presentationPane.render(live(true));
    assert.deepEqual([titleOf(), card.dataset.status], [title, tone], `${lifecycle}: the live warning changes no title or tone`);
    assert.equal(statusOf(), `${AUDIT} ${status}`, `${lifecycle}: the live warning leads the status`);
    assert.equal(walk(presentationPane.element).find(value => value.classList.contains("nami-plan-review__progress")).dataset.lifecycle,
      lifecycle === "paused" ? "paused" : undefined, `${lifecycle}: the card bar takes the shared lifecycle cue`);
  }
  presentationPane.render(taskWith(presentationTask, {sessionState:"completed", inventoryError:null,
    snapshot:{...presentationTask.snapshot.snapshot, session_state:"completed", lifecycle_state:"completed",
      live_audit_degraded:false, terminal_result:endedResult({headline:"degraded", integrity:"verified", audit:"degraded"})}}));
  assert.equal(statusOf().split(AUDIT).length - 1, 1, "the ended run states the result's warning once");
}
presentationPane.render(presentationTask);
presentationReview.window = {...presentationReview.window,
  integrity:{...overlay, revision:3, complete:true, gap:false, outcome:"completed"}};
presentationReview.summary = {...presentationReview.summary, scan_request_id:overlay.request_id};
presentationTask.snapshot.requestId = "e".repeat(32);
presentationTask.snapshot.sessionId = "f".repeat(32);
presentationTask.snapshot.sessionKind = "inventory";
presentationTask.snapshot.sessionState = "active";
presentationTask.snapshot.sessionReleased = false;
presentationTask.snapshot.snapshot = null;
presentationPane.render(presentationTask);
assert.equal(walk(presentationPane.element).find(value => Object.hasOwn(value.dataset, "integrityState")).dataset.integrityState,
  "verified", "a pending or failed Refresh retains the prior publication and its result");
presentationTask.snapshot.sessionState = "failed";
presentationTask.snapshot.sessionReleased = true;
presentationPane.render(presentationTask);
assert.equal(presentationPane.element.querySelector(".nami-integrity-row__presence").dataset.integrityState,
  "verified", "a failed Refresh cannot supersede the last published evidence");

const savedFreshnessSummary = presentationReview.summary;
const savedFreshnessWindow = presentationReview.window;
const savedFreshnessDetail = presentationReview.detail;
const changedRow = {...presentationRows[0], reappeared:false, verification_state:"modified"};
const changedDetail = {...fixture.detail,
  detail:{...fixture.detail.detail, row:{...fixture.detail.detail.row, verification_state:"modified"}}};
for (const [result, expected] of [["verified", "Verified"], ["baselined", "Baselined"],
  ["mismatched", "Mismatch"], ["error", "Error"]]) {
  const retained = {...overlay, complete:true, gap:false, outcome:"completed",
    items:[{...overlayItem, result, recording:result === "error" ? "degraded" : "ok",
      reason:result === "error" ? "read-error" : null}]};
  presentationReview.window = {...savedFreshnessWindow, rows:[changedRow], integrity:retained};
  presentationReview.detail = {row:changedRow, state:"current", response:{...changedDetail, integrity:retained}};
  presentationReview.summary = {...savedFreshnessSummary, scan_request_id:"newer-scan"};
  taskAssign(presentationTask, {sessionId:overlay.session_id, sessionKind:"verify", sessionState:"active"});
  presentationPane.render(presentationTask);
  const state = () => presentationPane.element.querySelector(".nami-integrity-row__presence");
  assert.equal(state().querySelector(".nami-file-state-label").textContent, expected,
    "current-session results remain visible over the previous ledger publication");
  presentationTask.snapshot.sessionState = "completed";
  presentationPane.render(presentationTask);
  assert.equal(state().querySelector(".nami-file-state-label").textContent, expected,
    "current terminal results retain their result and recording truth");
  taskAssign(presentationTask, {sessionId:"newer-scan-session", sessionKind:"inventory",
    requestId:"newer-scan", sessionState:"completed", sessionReleased:true});
  presentationReview.summary = {...presentationReview.summary, request_id:"newer-scan"};
  presentationReview.window = {...presentationReview.window};
  presentationPane.render(presentationTask);
  assert.equal(state().querySelector(".nami-file-state-label").textContent, "Modified",
    "a newer scan publication supersedes the historical result in the primary row");
  assert.equal(state().dataset.integrity, "modified");
  assert.equal(Object.hasOwn(state().dataset, "integrityState"), false);
  const detailText = text(walk(presentationPane.element).find(value => value.ariaLabel === "Item details"));
  assert.match(detailText, /Present · Modified/);
  assert.ok(detailText.includes(`Last verification ${expected}`), "historical outcome stays separate in item details, named as the last run's");
  if (result === "error") assert.match(detailText, /Result reason read-error.*Recording degraded/);
  const rowElement = state().parentElement;
  presentationReview.summary = {...presentationReview.summary,
    view_revision:presentationReview.summary.view_revision+1, selected_file_count:0};
  presentationPane.render(presentationTask);
  assert.equal(state().querySelector(".nami-file-state-label").textContent, "Modified",
    "selection and view revisions cannot restore superseded evidence");
  assertSameNode(state().parentElement, rowElement, "freshness publication retains the mounted row");
}
presentationReview.summary = savedFreshnessSummary;
for (const [result, expected] of [["mismatched", "Mismatch"], ["error", "Error"]]) {
  presentationReview.window = {...savedFreshnessWindow, rows:[{...changedRow, reappeared:false}],
    integrity:{...overlay, revision:4, items:[{...overlayItem, result}]}};
  presentationReview.detail = {row:{...changedRow, verification_state:"verified"}, state:"current",
    response:{...changedDetail, integrity:overlay}};
  presentationTask.snapshot.sessionId = overlay.session_id;
  presentationPane.render(presentationTask);
  const header = presentationPane.element.querySelector(".nami-plan-review__detail-status");
  assert.equal(header.querySelector(".nami-file-state-label").textContent, `Present · ${expected}`,
    "newer window results replace an older exact-detail result in the leading status");
  assert.equal(header.dataset.integrity, result);
  assert.match(text(walk(presentationPane.element).find(value => value.ariaLabel === "Item details")),
    /Previous Verification result Verified/);
}
presentationReview.detail = {row:{...changedRow, verification_state:"verified"}, state:"current", response:changedDetail};
presentationReview.window = {...savedFreshnessWindow, rows:[changedRow], integrity:null};
presentationPane.render(presentationTask);
assert.equal(presentationPane.element.querySelector(".nami-plan-review__detail-status").querySelector(".nami-file-state-label").textContent,
  "Present · Modified", "fresh ledger evidence replaces a stale selected-row status");
const previousBaseline = {...overlay, request_id:"previous-baseline-request", session_id:"previous-baseline-session",
  mode:"baseline", revision:9, items:[{...overlayItem, result:"baselined"}]};
presentationReview.summary = {...savedFreshnessSummary, scan_request_id:previousBaseline.request_id};
presentationReview.window = {...savedFreshnessWindow, rows:[changedRow], integrity:previousBaseline};
presentationReview.detail = {row:changedRow, state:"current", response:{...changedDetail, integrity:overlay}};
taskAssign(presentationTask, {sessionId:overlay.session_id, sessionKind:"verify", sessionState:"active",
  snapshot:{session_id:overlay.session_id, session_state:"active", phase:"verify", terminal_result:null,
    presentation:{value:25, determinate:true, indeterminate:false, items_done:0, items_total:1}},
  progressPresentation:{itemPercent:25, activeItem:{item_type:"integrity", item_id:`${overlay.location_id}:${real.row_id}`}}});
presentationPane.render(presentationTask);
const settledHeader = presentationPane.element.querySelector(".nami-plan-review__detail-status");
assert.equal(settledHeader.querySelector(".nami-file-state-label").textContent, "Present · Verified",
  "the exact current-session result suppresses progress using its own session");
assert.ok(settledHeader.title.startsWith("Verification · Verified"),
  "the chosen result supplies its own activity name rather than the older window's Baseline");
assert.equal(settledHeader.querySelector(".nami-progress"), null);
assert.equal(presentationPane.element.querySelector(".nami-integrity-row__presence").querySelector(".nami-progress").ariaValueNow,
  "25", "the table retains its own earlier publication and live progress context");
presentationTask.snapshot.progressPresentation = null;
presentationReview.summary = savedFreshnessSummary;
presentationReview.window = savedFreshnessWindow;
presentationReview.detail = savedFreshnessDetail;

// A failed run (for example a resume refused because the ledger was replaced)
// or a canceled run keeps its results as an account of that run; the row's
// primary state comes from the ledger rows, which a reload reads from the
// current ledger. Run-outcome results (error, canceled) attest nothing and stay.
// The released payload carries the run's outcome, so a later Refresh (pending or
// failed) that keeps the run's scan publication cannot restore the run's label.
{
  const ledgerRow = {...presentationRows[0], reappeared:false, verification_state:"unverified"};
  const ledgerDetail = {...fixture.detail, detail:{...fixture.detail.detail, attestation:null,
    row:{...fixture.detail.detail.row, verification_state:"unverified", reappeared_at:null}}};
  const rowState = () => presentationPane.element.querySelector(".nami-integrity-row__presence");
  const rowLabel = () => rowState().querySelector(".nami-file-state-label").textContent;
  const detailHeader = () => presentationPane.element.querySelector(".nami-plan-review__detail-status");
  const detailText = () => text(walk(presentationPane.element).find(value => value.ariaLabel === "Item details"));
  const runTask = (ran, sessionState) => taskAssign(presentationTask, {sessionId:ran.session_id,
    requestId:ran.request_id, sessionKind:ran.mode, sessionState, sessionReleased:sessionState !== "active",
    snapshot:null, progressPresentation:null});
  const refreshTask = (sessionState) => taskAssign(presentationTask, {sessionId:"9".repeat(32),
    requestId:"8".repeat(32), sessionKind:"inventory", sessionState, sessionReleased:sessionState !== "active",
    snapshot:null, progressPresentation:null});
  const show = (integrity, scanRequestId = savedFreshnessSummary.scan_request_id) => {
    presentationReview.summary = {...savedFreshnessSummary, scan_request_id:scanRequestId};
    presentationReview.window = {...savedFreshnessWindow, rows:[ledgerRow], integrity};
    presentationReview.detail = {row:ledgerRow, state:"current", response:{...ledgerDetail, integrity}};
  };
  const assertLedgerState = (message, account) => {
    assert.equal(rowLabel(), "Unverified", message);
    assert.equal(rowState().dataset.integrity, "unverified");
    assert.equal(Object.hasOwn(rowState().dataset, "integrityState"), false);
    assert.equal(rowState().title, "Present · Unverified");
    assert.equal(detailHeader().querySelector(".nami-file-state-label").textContent, "Present · Unverified");
    assert.equal(Object.hasOwn(detailHeader().dataset, "integrityState"), false);
    assert.ok(detailText().includes(account), "Details keep the run's result, labelled as that run's account");
  };
  for (const [mode, owner, result, expected] of [["baseline", "Baseline", "baselined", "Baselined"],
    ["verify", "Verification", "verified", "Verified"], ["rebaseline", "Rebaseline", "baselined", "Baselined"],
    ["verify", "Verification", "mismatched", "Mismatch"], ["verify", "Verification", "modified", "Modified"],
    ["verify", "Verification", "missing", "Missing"], ["baseline", "Baseline", "unsupported", "Unsupported"]]) {
    const ran = {...overlay, mode, revision:5, complete:false, gap:false, outcome:null, items:[{...overlayItem, result}]};
    for (const sessionState of ["failed", "canceled", "refused"]) {
      const account = `${owner} result (run ${sessionState}) ${expected}`;
      show(ran);
      runTask(ran, "active");
      presentationPane.render(presentationTask);
      assert.equal(rowLabel(), expected, "a running session's reported result is the row's live account");
      // The terminal update arrives before release reloads the rows; until the
      // released payload arrives, the run's own terminal state decides.
      runTask(ran, sessionState);
      presentationPane.render(presentationTask);
      assertLedgerState(`a ${sessionState} ${mode} run's ${result} result is not the current ledger's attestation`, account);
      // Release republishes the run's own scan with the outcome in the payload.
      show({...ran, revision:6, complete:true, outcome:sessionState}, ran.request_id);
      presentationPane.render(presentationTask);
      assertLedgerState(`a released ${sessionState} run keeps the ledger state`, account);
      for (const refresh of ["active", "failed"]) {
        refreshTask(refresh);
        presentationPane.render(presentationTask);
        assertLedgerState(`a ${refresh === "active" ? "pending" : "failed"} Refresh after a ${sessionState} run keeps the ledger state`, account);
        assert.doesNotMatch(detailText(), /Previous /, "the displayed scan's run is still current, not previous");
      }
    }
    show({...ran, revision:6, complete:true, outcome:"completed"}, ran.request_id);
    runTask(ran, "completed");
    presentationPane.render(presentationTask);
    for (const refresh of [null, "active", "failed"]) {
      if (refresh !== null) {
        refreshTask(refresh);
        presentationPane.render(presentationTask);
      }
      assert.equal(rowLabel(), expected, "a completed run's result remains the row's state, also across a pending or failed Refresh");
      assert.equal(rowState().dataset.integrityState, result);
      assert.ok(rowState().title.startsWith(`${owner} · ${expected}`));
      assert.ok(detailText().includes(`${owner} result ${expected}`));
      assert.doesNotMatch(detailText(), /\(run /);
    }
  }
  for (const [result, expected] of [["error", "Error"], ["canceled", "Canceled"]]) {
    for (const sessionState of ["failed", "canceled"]) {
      const ran = {...overlay, revision:7, complete:true, gap:false, outcome:sessionState,
        items:[{...overlayItem, result, reason:result === "error" ? "read-error" : "canceled"}]};
      show(ran, ran.request_id);
      for (const owner of [() => runTask(ran, sessionState), () => refreshTask("failed")]) {
        owner();
        presentationPane.render(presentationTask);
        assert.equal(rowLabel(), expected, `a ${sessionState} run keeps its per-item ${result} outcome on the row`);
        assert.equal(rowState().dataset.integrityState, result);
      }
    }
  }
  // An item the ended run could not record (recording not ok) is not in the
  // ledger, so the row keeps the run's result marked Not recorded instead of
  // showing the older ledger state (here Verified); a recorded result still drops.
  {
    const verifiedRow = {...ledgerRow, verification_state:"verified"};
    const unrecordedItem = {...overlayItem, result:"mismatched", reason:"recording-stale",
      recording:"degraded", record_disposition:"stale"};
    const showVerified = (integrity) => {
      show(integrity, integrity.request_id);
      presentationReview.window = {...presentationReview.window, rows:[verifiedRow]};
      presentationReview.detail = {...presentationReview.detail, row:verifiedRow};
    };
    const ran = {...overlay, mode:"verify", revision:8, complete:false, gap:false, outcome:null, items:[unrecordedItem]};
    showVerified(ran);
    runTask(ran, "active");
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Mismatch", "a running session shows the run's result without a marker");
    const mounted = rowState();
    for (const sessionState of ["failed", "canceled", "refused"]) {
      runTask(ran, sessionState);
      presentationPane.render(presentationTask);
      assert.equal(rowLabel(), "Mismatch · Not recorded",
        `a ${sessionState} run keeps the mismatch it could not record, marked, over the ledger's Verified`);
      assert.equal(rowState().dataset.integrityState, "mismatched");
      assert.equal(rowState().dataset.integrity, "mismatched");
      assert.equal(rowState().title, "Verification · Mismatch · recording-stale · degraded · stale",
        "the tooltip keeps the recording and its disposition");
      assert.equal(detailHeader().querySelector(".nami-file-state-label").textContent, "Present · Mismatch · Not recorded");
      assert.ok(detailText().includes(`Verification result (run ${sessionState}) Mismatch`));
      runTask(ran, "active");
      presentationPane.render(presentationTask);
      assert.equal(rowLabel(), "Mismatch", "the marker leaves with the ended state");
    }
    assertSameNode(rowState(), mounted, "the marker repaints the mounted cell");
    // The released payload and a later Refresh keep the marker.
    showVerified({...ran, revision:9, complete:true, outcome:"canceled"});
    for (const owner of [() => runTask(ran, "canceled"), () => refreshTask("active"), () => refreshTask("failed")]) {
      owner();
      presentationPane.render(presentationTask);
      assert.equal(rowLabel(), "Mismatch · Not recorded", "the marker survives release and a later Refresh");
    }
    // The marker follows the window: a recorded item of the same ended run drops to the ledger state.
    runTask(ran, "canceled");
    showVerified({...ran, revision:10, complete:true, outcome:"canceled", items:[{...unrecordedItem,
      recording:"ok", record_disposition:null, reason:null}]});
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Verified", "a recorded mismatch of an ended run shows the ledger state");
    assert.equal(rowState().title, "Present · Verified");
    assert.equal(Object.hasOwn(rowState().dataset, "integrityState"), false);
    showVerified({...ran, revision:11, complete:true, outcome:"canceled"});
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Mismatch · Not recorded", "a window change to an unrecorded item restores the marker");
    // Error and canceled items stay unmarked; a completed run marks an unrecorded item too.
    for (const [result, expected] of [["error", "Error"], ["canceled", "Canceled"]]) {
      showVerified({...ran, revision:12, complete:true, outcome:"canceled", items:[{...unrecordedItem, result}]});
      presentationPane.render(presentationTask);
      assert.equal(rowLabel(), expected, `a degraded ${result} item of an ended run is not marked`);
    }
    // An item still reported by the running session is not marked until the run settles,
    // then the same mounted cell gains the marker, also when the run completed.
    showVerified({...ran, revision:13, complete:false, outcome:null});
    runTask(ran, "active");
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Mismatch", "a running session's unrecorded item is not marked yet");
    // The terminal state alone (before release reloads the rows) already marks the mounted cell.
    const settling = rowState();
    runTask(ran, "completed");
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Mismatch · Not recorded", "a completed run marks an item the ledger never received");
    assert.equal(rowState().title, "Verification · Mismatch · recording-stale · degraded · stale");
    assertSameNode(rowState(), settling, "the marker repaints the mounted cell");
    assert.ok(detailText().includes("Verification result Mismatch"), "a completed run has no run-outcome suffix");
    showVerified({...ran, revision:14, complete:true, outcome:"completed"});
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Mismatch · Not recorded", "release keeps the marker");
    // A recorded item of a completed run keeps its label unmarked.
    showVerified({...ran, revision:15, complete:true, outcome:"completed", items:[{...unrecordedItem,
      recording:"ok", record_disposition:null, reason:null}]});
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Mismatch", "a recorded item of a completed run is not marked");

    // M2-B7 O5 (F1, S1): a later scan publication does not retire the run's
    // account. The window still carries the kept run (its result and items),
    // so the row keeps the item the ledger never received, marked, the card
    // states the scan and attributes the kept run's warning, and Details keep
    // the run's axes and outcome, named as the last run with its end time. A
    // new integrity run retires it.
    const statusOf = () => presentationPane.element.querySelector(".nami-plan-review__status").textContent;
    const titleOf = () => presentationPane.element.querySelector(".nami-plan-review__status-title").textContent;
    const axesOf = () => walk(presentationPane.element).find(value => Object.hasOwn(value.dataset, "inventoryRunAxes"));
    const keptResult = endedResult({headline:"mismatch", integrity:"mismatch", recording:"degraded",
      recording_degraded_items:1, recording_issues:[{reason:"recording-stale", detail:null}]});
    // The run's end, in the page's local format (format.js formatLocalDateTime).
    const endedAt = "2026-12-18T17:29:05.123456+00:00";
    const endedDate = new Date(endedAt);
    const pad = (part) => String(part).padStart(2, "0");
    const ended = `${endedDate.getFullYear()}-${pad(endedDate.getMonth() + 1)}-${pad(endedDate.getDate())} ${pad(endedDate.getHours())}:${pad(endedDate.getMinutes())}`;
    const last = `Last verification (ended ${ended})`;
    const kept = {...ran, revision:16, complete:true, outcome:"completed", result:keptResult, ended_at:endedAt,
      items:[unrecordedItem, {...unrecordedItem, row_id:"recorded-row", recording:"ok", reason:null, record_disposition:null}]};
    showVerified(kept);
    presentationReview.summary = {...presentationReview.summary, scan_request_id:"8".repeat(32)};
    refreshTask("completed");
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Mismatch · Not recorded", "after Refresh the row keeps the run's unrecorded mismatch");
    assert.equal(rowState().dataset.integrityState, "mismatched");
    assert.equal(detailHeader().querySelector(".nami-file-state-label").textContent, "Present · Mismatch · Not recorded");
    assert.ok(detailText().includes(`${last} Mismatch`), "Details name the finding as the last run's, with its end");
    assert.equal(titleOf(), "Inventory scan completed", "the card names the current scan, not the kept run");
    assert.ok(statusOf().includes(`${last}: Item recording degraded. This does not affect your files.`),
      "the card attributes the kept run's warning to that run, with its end");
    assert.equal(axesOf().textContent, `${last}: needs review · Item recording: Degraded · Audit: OK`,
      "Details keep the kept run's outcome and axes, named as the last run");
    // A kept run that failed with clean axes does not read as a clean run.
    presentationReview.window = {...presentationReview.window, integrity:{...kept, outcome:"failed",
      result:endedResult({headline:"failed", filesystem:"failed"})}};
    presentationPane.render(presentationTask);
    assert.equal(axesOf().textContent, `${last}: needs review · Item recording: OK · Audit: OK`,
      "Details state a failed kept run's outcome");
    // Without a known end, the same name stands without a time.
    presentationReview.window = {...presentationReview.window, integrity:{...kept, ended_at:undefined}};
    presentationPane.render(presentationTask);
    assert.ok(statusOf().includes("Last verification: Item recording degraded."), "an unknown end is not invented");
    showVerified(kept);
    presentationReview.summary = {...presentationReview.summary, scan_request_id:"8".repeat(32)};
    presentationPane.render(presentationTask);
    // The kept finding is the run's dated observation: a row the later scan
    // found missing, or modified where the run's mismatch required unchanged
    // metadata, shows its current state; Details keep the finding as previous.
    const keptDetail = presentationReview.detail;
    for (const [rowChange, expected, header] of [
      [{presence:"missing", verification_state:"unverified"}, "Missing", "Missing"],
      [{verification_state:"modified"}, "Modified", "Present · Modified"]]) {
      const changed = {...verifiedRow, ...rowChange};
      presentationReview.window = {...presentationReview.window, rows:[changed]};
      presentationReview.detail = {row:changed, state:"current", response:{...keptDetail.response,
        detail:{...keptDetail.response.detail, row:{...keptDetail.response.detail.row, ...rowChange}}}};
      presentationPane.render(presentationTask);
      assert.equal(rowLabel(), expected, `a ${expected.toLowerCase()} row shows its current state over the run's finding`);
      assert.equal(Object.hasOwn(rowState().dataset, "integrityState"), false);
      assert.equal(detailHeader().querySelector(".nami-file-state-label").textContent, header,
        `${expected}: the detail header drops the marker`);
      assert.ok(detailText().includes(`${last} Mismatch`),
        `${expected}: Details keep the run's finding as the last run's`);
    }
    // A created baseline the ledger never received does not need unchanged
    // metadata, so a Modified ledger state keeps its marker.
    presentationReview.window = {...presentationReview.window, rows:[{...verifiedRow, verification_state:"modified"}],
      integrity:{...kept, items:[{...unrecordedItem, result:"baselined"}]}};
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Baselined · Not recorded", "an unrecorded baseline keeps its marker on a Modified row");
    showVerified(kept);
    presentationReview.summary = {...presentationReview.summary, scan_request_id:"8".repeat(32)};
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Mismatch · Not recorded", "an unchanged row keeps the marker");
    // A later scan's ledger state still decides a row whose item the run recorded.
    presentationReview.window = {...presentationReview.window, rows:[{...verifiedRow, row_id:"recorded-row"}]};
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Verified", "a recorded item falls to the later scan's ledger state");
    presentationReview.window = {...presentationReview.window, rows:[verifiedRow]};
    // A new integrity run retires the kept run: its own account replaces it.
    const next = {...ran, request_id:"7".repeat(32), session_id:"6".repeat(32), revision:1, complete:false,
      outcome:null, items:[]};
    show(next, "8".repeat(32));
    presentationReview.window = {...presentationReview.window, rows:[verifiedRow]};
    runTask(next, "active");
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Verified", "a new integrity run clears the kept marker");
    assert.doesNotMatch(statusOf(), /Last verification/, "a new integrity run clears the attributed warning");
    // A window answered before the new run started, landing after it, does not
    // bring the earlier run's items or axes back.
    showVerified(kept);
    presentationReview.summary = {...presentationReview.summary, scan_request_id:"8".repeat(32)};
    runTask(next, "active");
    presentationPane.render(presentationTask);
    assert.equal(rowLabel(), "Verified", "a late window of the earlier run does not restore its marker");
    assert.equal(axesOf().hidden, true, "a late window of the earlier run does not restore its axes");
    assert.doesNotMatch(statusOf(), /Last verification/, "nor its attributed warning");
  }
  runTask(overlay, "active");
  presentationReview.summary = savedFreshnessSummary;
  presentationReview.window = savedFreshnessWindow;
  presentationReview.detail = savedFreshnessDetail;
}

taskAssign(presentationTask, {taskKind:"sync-plan", executionExists:true, workPane:"verify",
  sessionKind:"inventory", sessionState:"completed", sessionReleased:true, snapshot:null,
  requestId:presentationReview.summary.request_id, planRequestId:"original-plan", executionSessionId:"original-execution",
  originalExecutionFact:{planRequestId:"original-plan", execution:{session_id:"original-execution",
    execution_revision:7, has_successful_copied_files:true}}});
presentationPane.render(presentationTask);
const presentationAction = key => walk(presentationPane.element).find(value => value.dataset.action === key);
assert.equal(presentationAction("inventory-baseline").parentElement.hidden, false);
assert.equal(presentationAction("inventory-baseline-menu").parentElement.hidden, false);
assert.equal(presentationAction("inventory-verify").hidden, false);
assert.equal(presentationAction("inventory-verify").textContent, "Verify selected");
assert.equal(presentationAction("verify-copied-files").hidden, false);
presentationAction("verify-copied-files").click();
assert.deepEqual(copiedStarts, [[presentationReview]]);
const retainedCopiedFact = presentationTask.snapshot.originalExecutionFact;
// A run re-listed before its Plan read has no reported copies yet.
presentationTask.snapshot.originalExecutionFact = null;
presentationPane.render(presentationTask);
assert.equal(presentationAction("verify-copied-files").hidden, true,
  "Verify copied waits for the run's reported copies");
presentationTask.snapshot.originalExecutionFact = retainedCopiedFact;
presentationReview.summary = {...presentationReview.summary, selected_file_count:1};
presentationTask.snapshot.originalExecutionFact = {...retainedCopiedFact,
  execution:{...retainedCopiedFact.execution, has_successful_copied_files:false}};
presentationPane.render(presentationTask);
assert.equal(presentationAction("verify-copied-files").disabled, true);
presentationAction("verify-copied-files").click();
assert.equal(copiedStarts.length, 1, "a known-empty copied scope cannot start");
assert.match(text(presentationPane.element), /Execution copied no files successfully\. Use Verify selected to check the selected files\./);
assert.equal(presentationAction("inventory-verify").disabled, false, "selected Verify stays independent");
const copiedRequest = presentationTask.snapshot.requestId;
presentationTask.snapshot.requestId = "foreign-publication";
presentationPane.render(presentationTask);
assert.equal(presentationAction("inventory-verify").disabled, true);
assert.doesNotMatch(text(presentationPane.element), /Use Verify selected/,
  "a previous publication cannot direct to its disabled verification action");
presentationTask.snapshot.requestId = copiedRequest;
const copiedSummary = presentationReview.summary;
presentationTask.snapshot.sessionKind = "sync-execution";
presentationReview.summary = {...copiedSummary, scan_request_id:null, selected_file_count:0, selectable_file_count:0};
presentationPane.render(presentationTask);
assert.equal(walk(presentationPane.element).find(value => value.classList.contains("nami-plan-review__status-title")).textContent,
  "Current ledger", "the ledger does not claim an inventory scan");
assert.match(text(presentationPane.element), /There are no files available for verification/);
assert.doesNotMatch(text(presentationPane.element), /Use Verify selected/);
presentationTask.snapshot.originalExecutionFact = retainedCopiedFact;
presentationPane.render(presentationTask);
assert.equal(walk(presentationPane.element).find(value => value.classList.contains("nami-plan-review__status-title")).textContent,
  "Current ledger", "copied files also do not turn a ledger publication into a scan");
{
  // A sync execution with linked verification titles the pane with that
  // verification's outcome, as Plan's linked Verify view does, and its facts
  // carry the run's time line.
  const statusPart = name => walk(presentationPane.element).find(value => value.classList.contains(name)).textContent;
  for (const [integrity, title] of [["verified", "Verification completed"], ["mismatch", "Verification mismatch"]]) {
    presentationTask.snapshot.originalExecutionFact = {...retainedCopiedFact, execution:{...retainedCopiedFact.execution,
      started_at:"2026-09-22T02:00:00Z", ended_at:"2026-09-22T02:01:05Z",
      result:{headline:"completed", integrity, phases:[{phase:"execute", status:"completed", items_done:2, items_total:2, error:null},
        {phase:"verify", status:"completed", items_done:2, items_total:2, error:null}]}}};
    presentationPane.render(presentationTask);
    assert.equal(statusPart("nami-plan-review__status-title"), title, `a linked verification reads ${title}`);
    assert.match(statusPart("nami-plan-review__status-summary"), /^Completed \d{4}-\d{2}-\d{2} \d{2}:\d{2} · 1m 5s elapsed · /,
      "the ended execution's time line leads the facts");
  }
  for (const [facts, ended] of [[{canceled:true, status:"canceled"}, "Canceled"], [{canceled:false, status:"failed"}, "Ended"]]) {
    const { execution } = presentationTask.snapshot.originalExecutionFact;
    presentationTask.snapshot.originalExecutionFact = {...retainedCopiedFact, execution:{...execution, result:{...execution.result,
      filesystem:"completed", canceled:facts.canceled, phases:[execution.result.phases[0], {...execution.result.phases[1], status:facts.status}]}}};
    presentationPane.render(presentationTask);
    assert.equal(statusPart("nami-plan-review__status-title"), `Verification ${facts.status}`);
    assert.match(statusPart("nami-plan-review__status-summary"), new RegExp(`^${ended} \\d{4}-`), "never Completed beside it");
  }
  presentationTask.snapshot.originalExecutionFact.execution.started_at = null;
  presentationPane.render(presentationTask);
  assert.doesNotMatch(statusPart("nami-plan-review__status-summary"), /Completed|Failed|Ended|elapsed/, "a run that never started states no completion");
  presentationTask.snapshot.originalExecutionFact = retainedCopiedFact;
}
presentationReview.summary = copiedSummary;
for (const unknown of [null,
  {...retainedCopiedFact, execution:{...retainedCopiedFact.execution, has_successful_copied_files:null}},
  {...presentationTask.snapshot.originalExecutionFact, planRequestId:"foreign-plan"},
  {...presentationTask.snapshot.originalExecutionFact, execution:{...presentationTask.snapshot.originalExecutionFact.execution, session_id:"foreign-execution"}},
]) {
  presentationTask.snapshot.originalExecutionFact = unknown;
  presentationPane.render(presentationTask);
  assert.equal(presentationAction("verify-copied-files").disabled, false, "unavailable/foreign truth is not empty");
  assert.doesNotMatch(text(presentationPane.element), /Execution copied no files successfully/);
}
presentationTask.snapshot.originalExecutionFact = retainedCopiedFact;
presentationPane.render(presentationTask);
presentationPane.dispose();

// An asynchronously committed viewport must use its candidate result session,
// before the controller publishes that window back to the review owner.
const settledTailRow = fixture.tail.rows.find(row => !row.is_container && row.row_id !== null);
const settledTail = {...fixture.tail, integrity:{...overlay,
  location_id:fixture.views.maximum.summary.location_id, session_id:"current-tail",
  items:[{...overlayItem, row_id:settledTailRow.row_id}]}};
const tailReview = {...fixture.views.maximum, pending:null, message:null, detail:null,
  queuedSearchQuery:null, scrollTop:0, window:{...fixture.views.maximum.window, integrity:null}, action:slot("review-action")};
const tailTask = taskWith(presentationTask, { inventoryReview:tailReview, taskKind:"inventory",
  sessionKind:"verify", sessionId:"current-tail", sessionState:"active", sessionReleased:false,
  snapshot:{session_id:"current-tail", session_state:"active", presentation:{value:99}},
  progressPresentation:{itemPercent:99, activeItem:{item_type:"integrity",
    item_id:`${tailReview.summary.location_id}:${settledTailRow.row_id}`}}});
let nextTailWindow = Promise.resolve({window:settledTail, summary:tailReview.summary});
let tailWindowRequests = 0;
const tailPane = createInventoryReviewPanel({onWindow:()=>{ tailWindowRequests += 1; return nextTailWindow; }});
tailPane.render(tailTask);
const tailViewport = tailPane.element.querySelector(".nami-inventory-review__list");
tailViewport.scrollTop = 300 * 24;
tailViewport.dispatch("scroll");
while (frames.length) frames.shift()();
await Promise.resolve(); await Promise.resolve();
assert.equal(tailReview.window, settledTail);
const settledPresence = walk(tailPane.element).find(value => value.dataset.nodeId === settledTailRow.node_id)
  .querySelector(".nami-integrity-row__presence");
assert.equal(settledPresence.querySelector(".nami-progress"), null);
assert.equal(settledPresence.querySelector(".nami-file-state-label").textContent, "Verified");
tailPane.render(tailTask);
assert.equal(settledPresence.querySelector(".nami-file-state-label").textContent, "Verified");
let retireTailWindow;
nextTailWindow = new Promise(resolve => { retireTailWindow = resolve; });
tailViewport.scrollTop = 0;
tailViewport.dispatch("scroll");
while (frames.length) frames.shift()();
await tick();
assert.equal(tailWindowRequests, 2, "the retired candidate reached the viewport read seam");
tailReview.window = {...settledTail};
tailPane.render(tailTask);
const staleSummary = {...tailReview.summary, highlight_revision:tailReview.summary.highlight_revision + 1};
retireTailWindow({summary:staleSummary, window:{...fixture.views.maximum.window,
  highlight_revision:staleSummary.highlight_revision,
  integrity:{...settledTail.integrity, revision:settledTail.integrity.revision + 1, items:[]}}});
await tick();
assert.equal(tailReview.window.offset, settledTail.offset, "retired viewport cannot replace the accepted window");
assert.equal(tailReview.summary, fixture.views.maximum.summary, "retired viewport cannot replace the accepted summary");
tailTask.snapshot.progressPresentation = {...tailTask.snapshot.progressPresentation, itemPercent:98};
tailPane.render(tailTask);
assert.equal(settledPresence.querySelector(".nami-file-state-label").textContent, "Verified",
  "a rejected viewport cannot replace the accepted row's ordinary result decorations");
tailPane.dispose();

// A passive selection receipt keeps the live outer viewport and focused checkbox.
const highlightCalls = [], highlightedSelections = [], followCalls = [], followOverrides = [];
const alignedDetails = [], alignedSelections = [], alignedRefreshes = [];
const alignedReview = {...fixture.views.maximum, pending:null, message:null, detail:null,
  queuedSearchQuery:null, scrollTop:0, action:slot("review-action")};
const alignedTail = {
  window:{...fixture.tail, highlight_revision:1, rows:fixture.tail.rows.map(row => ({...row, highlighted:true}))},
  summary:{...alignedReview.summary, highlight_revision:1, highlighted_count:fixture.tail.rows.length,
    highlight_anchor_node_id:fixture.tail.rows[0].node_id, highlight_focus_node_id:fixture.tail.rows.at(-1).node_id,
    highlight_focus_visible_index:fixture.tail.rows.at(-1).visible_index},
};
const alignedTask = taskWith(task, { taskKind:"inventory", requestId:alignedReview.summary.request_id,
  sessionState:"completed", sessionReleased:true, inventoryReview:alignedReview,
  close: null, inventoryLoading:false, inventoryAction:null});
const alignedPane = createInventoryReviewPanel({
  onHighlight:(...args) => highlightCalls.push(args),
  onHighlightedSelect:(...args) => highlightedSelections.push(args),
  onNavigateCurrent:(...args) => followCalls.push(args),
  onFollowOverride:(...args) => followOverrides.push(args),
  onDetail:(...args) => alignedDetails.push(args), onWindow:async () => alignedTail,
  onSelect:(...args) => alignedSelections.push(args),
  onRefresh:(...args) => alignedRefreshes.push(args),
});
alignedPane.render(alignedTask);
const alignedTree = alignedPane.element.querySelector(".nami-inventory-review__rows");
const alignedViewport = alignedPane.element.querySelector(".nami-inventory-review__list");
const alignedRows = () => alignedTree.children.filter(value => value.dataset.nodeId !== undefined);
for (const [properties, gesture] of [[{}, "replace"], [{ctrlKey:true}, "toggle"],
  [{shiftKey:true}, "extend"], [{ctrlKey:true, shiftKey:true}, "add-range"]]) {
  alignedRows()[1].dispatch("click", properties);
  const nodeId = alignedReview.window.rows[1].node_id;
  assert.ok(highlightCalls.at(-1)[0] === alignedReview);
  assert.deepEqual(highlightCalls.at(-1).slice(1), [gesture, nodeId,
    ...(gesture === "replace" ? [] : [false, undefined, 1, nodeId])]);
}
alignedTree.dispatch("keydown", {key:"ArrowDown", shiftKey:true});
assert.deepEqual(highlightCalls.at(-1), [alignedReview, "extend", alignedReview.window.rows[2].node_id, true, 2, 1],
  "Shift+Down names the row below the active row");
alignedTree.dispatch("keydown", {key:"Escape"});
assert.deepEqual(highlightCalls.at(-1), [alignedReview, "clear", null]);
{
  // Table keys pressed on a row checkbox still reach the table; only the
  // active row's checkbox is a Tab stop.
  const box = alignedRows()[1].querySelector(".nami-checkbox");
  const before = [highlightCalls.length, alignedDetails.length];
  const prevented = {};
  for (const key of ["ArrowDown", "Escape", "Home", "End", "Enter", " "]) {
    prevented[key] = false;
    box.dispatch("keydown", {key, preventDefault() { prevented[key] = true; }});
  }
  assert.deepEqual(prevented, {ArrowDown:true, Escape:true, Home:true, End:true, Enter:true, " ":false},
    "the table consumes its keys on a row checkbox and leaves Space to the checkbox");
  assert.deepEqual(highlightCalls.slice(before[0]).map(call => [call[1], call[4] ?? null]),
    [["replace", 2], ["clear", null], ["replace", 0], ["replace", alignedReview.window.total - 1]]);
  assert.deepEqual(alignedDetails.slice(before[1]).map(call => call[1]), [alignedReview.window.rows[0].node_id],
    "Enter activates the row reached by Home while End waits for its page");
  const stops = alignedRows().map(row => [row.dataset.active === "true", row.querySelector(".nami-checkbox").tabIndex]);
  assert.deepEqual(stops, alignedRows().map(row => [row.dataset.active === "true", row.dataset.active === "true" ? 0 : -1]),
    "only the active row's checkbox is a Tab stop");
  assert.equal(stops.filter(([active]) => active).length, 1);
  alignedRows()[1].click();
}
{
  const sort = walk(alignedPane.element).find(element => element.dataset.sortColumn === "filename");
  sort.focus({preventScroll:true});
  const top = alignedViewport.scrollTop;
  alignedReview.pending = "view";
  alignedPane.render(alignedTask);
  assert.equal(sort.disabled, true);
  assertSameNode(document.activeElement, alignedTree, "disabling Inventory's focused sort returns focus to its tree");
  assert.equal(alignedViewport.scrollTop, top, "sort focus restoration keeps the Inventory viewport");
  alignedReview.pending = null;
  alignedPane.render(alignedTask);
}
{
  const top = alignedViewport.scrollTop;
  alignedViewport.dispatch("wheel");
  assert.equal(alignedPane.userGesture(), true);
  alignedReview.follow = {scrollOffset:top / 24 + 3, scrollExplicit:false};
  alignedPane.render(alignedTask);
  assert.equal(alignedViewport.scrollTop, top, "a Follow tick writes nothing during the user's gesture");
  while (frames.length) frames.shift()();
  await Promise.resolve();
  assert.equal(alignedViewport.scrollTop, top, "ending travel never replays a missed jump");
  delete alignedReview.follow;
}
{
  // A manual scroll leaves Inventory's active row on its node. Up/Down after
  // it continue from the active row, so a partly clipped active row is not
  // skipped and Shift+Down extends from it.
  const activeId = alignedTree.getAttribute("aria-activedescendant");
  assert.equal(activeId, alignedRows()[1].id);
  const wheel = (top) => {
    alignedViewport.dispatch("wheel");
    alignedViewport.scrollTop = top;
    alignedViewport.dispatch("scroll");
    while (frames.length) frames.shift()();
  };
  wheel(24 + 7);
  assert.equal(alignedTree.getAttribute("aria-activedescendant"), activeId,
    "a wheel that partly clips Inventory's active row leaves it active");
  alignedTree.dispatch("keydown", {key:"ArrowDown"});
  const belowActive = alignedReview.window.rows[2].node_id;
  assert.deepEqual(highlightCalls.at(-1), [alignedReview, "replace", belowActive, true, 2, 1],
    "Down after a wheel continues from Inventory's active row");
  alignedTree.dispatch("keydown", {key:"ArrowDown", shiftKey:true});
  assert.deepEqual(highlightCalls.at(-1).slice(1), ["extend", alignedReview.window.rows[3].node_id, true, 3, 2],
    "Shift+Down after a wheel extends from the active row to the row below");
  // A focused row checkbox whose row leaves the rendered window returns focus
  // to the list root; the fake leaves focus on the removed checkbox where
  // Chromium would drop it to the document.
  const box = alignedRows()[1].querySelector(".nami-checkbox");
  box.focus();
  wheel(280 * 24);
  for (let index = 0; index < 4; index += 1) await tick();
  while (frames.length) frames.shift()();
  assert.equal(alignedReview.window, alignedTail.window);
  assert.equal(alignedReview.summary, alignedTail.summary, "an accepted page adopts its highlight with its rows");
  assert.equal(alignedTree.contains(box), false);
  assert.equal(alignedTree.getAttribute("aria-activedescendant"), null,
    "Inventory's active row outside the rendered window is detached");
  assertSameNode(document.activeElement, alignedTree,
    "a focused checkbox whose row leaves the window returns focus to the list");
}
alignedViewport.scrollTop = 280 * 24;
alignedViewport.dispatch("scroll");
const alignedCheckbox = alignedRows()[5].querySelector(".nami-checkbox");
assert.notEqual(alignedCheckbox.ariaLabel, "Select highlighted files only", "a page cannot stage its own marks");
alignedReview.stagedRevision = alignedReview.summary.highlight_revision;
alignedReview.localNodeId = alignedReview.summary.highlight_focus_node_id;
alignedPane.render(alignedTask);
assert.equal(alignedCheckbox.ariaLabel, "Select highlighted files only");
alignedCheckbox.focus();
alignedCheckbox.checked = true;
alignedCheckbox.dispatch("change");
assert.deepEqual(highlightedSelections.at(-1), [alignedReview, true]);
const retainedTop = alignedViewport.scrollTop;
alignedViewport.dispatch("scroll");
assert.equal(alignedReview.viewport.nodeId,
  alignedReview.window.rows.find(row => row.visible_index === Math.floor(retainedTop / 24)).node_id);
assert.equal(alignedReview.viewport.delta, retainedTop % 24);
alignedViewport.scrollTop += 7;
alignedViewport.dispatch("scroll");
assert.equal(alignedReview.viewport.delta, (retainedTop + 7) % 24, "viewport captures the partially visible item offset");
alignedViewport.scrollTop = retainedTop;
alignedViewport.dispatch("scroll");
alignedReview.pending = "selection";
alignedPane.render(alignedTask);
assert.equal(Boolean(alignedCheckbox.disabled), true);
// Chromium blurs a focused checkbox when the pending render disables it.
document.activeElement = document.body;
alignedReview.window = {...alignedReview.window, rows:alignedReview.window.rows.map(row => ({...row, selection:"all"}))};
alignedPane.render(alignedTask);
alignedReview.pending = null;
alignedPane.render(alignedTask);
assert.equal(alignedViewport.scrollTop, retainedTop, "selection replacement preserves nonzero outer viewport");
assertSameNode(document.activeElement, alignedRows()[5].querySelector(".nami-checkbox"),
  "selection replacement restores the checked row's checkbox focus");

for (const interruption of ["focus", "input", "outside", "dispose"]) {
  alignedRows()[5].querySelector(".nami-checkbox").focus();
  alignedReview.pending = "selection";
  alignedPane.render(alignedTask);
  document.activeElement = document.body;
  if (interruption === "focus") {
    walk(alignedPane.element).find(value => value.dataset.action === "inventory-search").focus();
    document.activeElement = document.body;
  } else if (interruption === "input") alignedViewport.dispatch("pointerdown");
  else if (interruption === "outside") {
    for (const callback of documentListeners.get("keydown") ?? []) callback({target:document.body, key:"Tab"});
  } else alignedPane.dispose();
  alignedReview.window = {...alignedReview.window, rows:[...alignedReview.window.rows]};
  alignedPane.render(alignedTask);
  alignedReview.pending = null;
  alignedPane.render(alignedTask);
  assertSameNode(document.activeElement, document.body,
    `settled selection cannot restore checkbox focus after newer ${interruption}`);
}
const alignedHeader = walk(alignedPane.element).find(value => value.dataset.action === "inventory-select-location");
alignedHeader.focus();
alignedReview.pending = "selection";
alignedPane.render(alignedTask);
assert.equal(Boolean(alignedHeader.disabled), true);
document.activeElement = document.body;
alignedReview.pending = null;
alignedPane.render(alignedTask);
assertSameNode(document.activeElement, alignedHeader, "settled selection restores the matching-scope header checkbox");

// Copied-file verification renders the same bounded ordinary result generation.
const maximumRows = fixture.views.maximum.window.rows;
const costItems = maximumRows.filter(row => row.row_id !== null).map(row => ({...overlayItem, row_id:row.row_id}));
taskAssign(alignedTask, {taskKind: "sync-plan", executionExists: true});
alignedTask.review.workPane = "verify";
alignedReview.summary = fixture.views.maximum.summary;
alignedReview.window = {...fixture.views.maximum.window,
  integrity:{...overlay, request_id:alignedTask.snapshot.requestId, session_id:alignedTask.snapshot.sessionId,
    location_id:alignedReview.summary.location_id, items:costItems}};
alignedPane.render(alignedTask);
assert.equal(walk(alignedPane.element).filter(value => Object.hasOwn(value.dataset, "integrityState")).length,
  maximumRows.filter(row => row.row_id !== null && !row.is_container).length);
const alignedAction = name => walk(alignedPane.element).find(value => value.dataset.action === name);
assert.equal(alignedAction("inventory-refresh").classList.contains("nami-button--primary"), false);
assert.equal(alignedAction("verify-copied-files").classList.contains("nami-button--primary"), true);
alignedTask.snapshot.taskKind = "inventory"; alignedPane.render(alignedTask);
assert.equal(alignedAction("inventory-refresh").classList.contains("nami-button--primary"), false);
alignedReview.follow = {hasTarget:true, eligible:true, enabled:false};
alignedPane.render(alignedTask);
assert.equal(alignedAction("go-current-item").hidden, false);
assert.equal(alignedAction("toggle-item-follow").hidden, false);
for (const [action, label, title, glyph] of [
  ["go-current-item", "Go to current item", "Go to current item", "navigation-location-target"],
  ["toggle-item-follow", "Autoscroll", "Turn on autoscroll", "location-arrow"],
]) {
  const control = alignedAction(action);
  assert.equal(control.textContent, "");
  assert.equal(control.ariaLabel, label);
  assert.equal(control.title, title);
  assert.ok(control.parentElement.classList.contains("nami-plan-review__floating-control"));
  assert.equal(control.classList.contains("nami-button--primary"), action === "toggle-item-follow");
  assert.equal(walk(control).find(value => value.classList.contains(`nami-icon--${glyph}`)).ariaHidden, "true");
}
assert.equal(alignedAction("toggle-item-follow").ariaPressed, "false");
alignedAction("go-current-item").click();
alignedAction("toggle-item-follow").click();
assert.deepEqual(followCalls, [[alignedReview, false], [alignedReview, true]]);
for (const actionState of [{pending:true}, {accepted:true}]) {
  alignedTask.attempts.inventoryAction = actionState;
  alignedPane.render(alignedTask);
  assert.equal(alignedAction("go-current-item").disabled, false,
    "unrelated integrity action feedback leaves current-item navigation usable");
  assert.equal(alignedAction("toggle-item-follow").disabled, false);
}
alignedTask.attempts.inventoryAction = null;
for (const reason of ["close", "loading", "view"]) {
  alignedTask.attempts.close = reason === "close" ? {state:"sending"} : null;
  alignedTask.review.inventoryLoading = reason === "loading";
  alignedReview.pending = reason === "view" ? "view" : null;
  alignedPane.render(alignedTask);
  const beforeBlocked = followCalls.length;
  alignedAction("go-current-item").click();
  alignedAction("toggle-item-follow").click();
  assert.equal(alignedAction("go-current-item").disabled, true);
  assert.equal(alignedAction("toggle-item-follow").disabled, true);
  assert.equal(followCalls.length, beforeBlocked, `${reason} keeps navigation fenced`);
}
alignedTask.attempts.close = null;
alignedTask.review.inventoryLoading = false;
alignedReview.pending = null;
alignedReview.follow.enabled = true;
alignedPane.render(alignedTask);
assert.deepEqual([alignedAction("toggle-item-follow").hidden, alignedAction("toggle-item-follow").ariaPressed,
  alignedAction("toggle-item-follow").title], [false, "true", "Turn off autoscroll"],
"the toggle stays while autoscroll is on, offering to turn it off");
assert.equal(alignedAction("toggle-item-follow").classList.contains("nami-button--primary"), false);
alignedAction("toggle-item-follow").click();
assert.deepEqual(followOverrides.at(-1), [alignedReview], "turning off goes through the Follow override");
alignedReview.follow.hasTarget = false;
alignedPane.render(alignedTask);
assert.equal(alignedAction("go-current-item").hidden, true);
assert.equal(alignedAction("toggle-item-follow").hidden, true);
assert.equal(alignedAction("go-current-item").parentElement.parentElement.hidden, true,
  "with no target the floating controls hide together");

// The production Inventory panel routes passive publication and reveal through
// its real tree, including the next programmatic frame and ordinary overlay.
Object.assign(alignedReview, fixture.views.maximum, {pending:null, scrollTop:0,
  detail:{row:real, state:"current", response:fixture.detail},
  follow:{hasTarget:true, eligible:true, enabled:true, scrollOffset:null}});
alignedPane.render(alignedTask);
alignedRows()[1].click();
const passiveActive = alignedTree.getAttribute("aria-activedescendant");
const passiveNode = alignedRows()[1].dataset.nodeId;
const passiveCheckbox = alignedAction("inventory-select-location");
passiveCheckbox.focus();
const passiveDetail = alignedReview.detail;
const passiveSummary = alignedReview.summary;
const passiveCallbacks = [highlightCalls.length, alignedSelections.length, alignedDetails.length];
const checkPassiveCustody = () => {
  assert.equal(alignedReview.detail, passiveDetail);
  assert.equal(alignedReview.summary, passiveSummary);
  assert.deepEqual([highlightCalls.length, alignedSelections.length, alignedDetails.length], passiveCallbacks);
  assertSameNode(document.activeElement, passiveCheckbox, "passive reveal retains checkbox focus");
  assert.equal(passiveCheckbox.checked, passiveSummary.selection === "all");
};
const publishPassive = (window, index) => {
  alignedReview.window = {...window, rows:[...window.rows]};
  alignedReview.passiveRevealWindow = alignedReview.window;
  alignedReview.follow.scrollOffset = index;
  alignedPane.render(alignedTask);
  alignedViewport.dispatch("scroll");
  while (frames.length) frames.shift()();
  assert.equal(alignedReview.follow.scrollOffset, null);
  assert.equal(alignedReview.passiveRevealWindow, null);
  checkPassiveCustody();
};
publishPassive(fixture.views.maximum.window, 20);
assert.equal(alignedViewport.scrollTop, 20 * 24, "passive navigation uses the requested context offset");
assert.equal(alignedTree.getAttribute("aria-activedescendant"), passiveActive);
assert.equal(alignedReview.activeRefreshTarget.node_id, passiveNode);
const samePageTop = alignedViewport.scrollTop;
publishPassive(fixture.tail, 280);
assert.ok(alignedViewport.scrollTop > samePageTop, "off-window passive target is revealed");
assert.equal(alignedTree.getAttribute("aria-activedescendant"), null);
assert.equal(alignedReview.activeRefreshTarget.node_id, passiveNode, "off-window active target remains retained");
alignedReview.window = {...fixture.tail, rows:[...fixture.tail.rows]};
alignedPane.render(alignedTask);
alignedViewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.equal(alignedTree.getAttribute("aria-activedescendant"), null,
  "ordinary overlay/frame does not attach ARIA to a replacement");
assert.equal(alignedReview.activeRefreshTarget.node_id, passiveNode);
checkPassiveCustody();
// A later ordinary publication may bring the old row back. Programmatic
// viewport restoration restores the retained identity's ARIA target.
alignedReview.scrollTop = 0;
alignedReview.window = {...fixture.views.maximum.window, rows:[...fixture.views.maximum.window.rows]};
alignedPane.render(alignedTask);
alignedViewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.ok(alignedRows().some(row => row.dataset.nodeId === passiveNode), "the old row is represented again");
assert.equal(alignedTree.getAttribute("aria-activedescendant"), passiveActive,
  "ordinary row return/frame restores retained identity's ARIA");
assert.equal(alignedReview.activeRefreshTarget.node_id, passiveNode);
checkPassiveCustody();
alignedReview.pending = "view";
alignedPane.render(alignedTask);
alignedRows()[3].click();
alignedTree.dispatch("keydown", {key:"Home"});
assert.equal(alignedReview.activeNodeId, passiveNode, "pending view cannot change a nominated active identity");
alignedReview.pending = null;
alignedReview.summary = {...alignedReview.summary, view_revision:alignedReview.summary.view_revision + 1};
alignedReview.window = {...fixture.tail, anchor_node_id:passiveNode, anchor_visible_index:35};
alignedReview.scrollTop = 280 * 24;
alignedPane.render(alignedTask);
assert.equal(alignedReview.activeNodeId, passiveNode, "new revision's exact off-window anchor retains the row");
assert.equal(alignedTree.getAttribute("aria-activedescendant"), null, "new anchor window detaches the row");
assert.equal(alignedReview.activeRefreshTarget.node_id, passiveNode);
const replacementWindow = {...alignedReview.window};
const replacementReview = {...alignedReview, window:replacementWindow, passiveRevealWindow:replacementWindow};
const replacementFocus = alignedAction("inventory-refresh");
replacementFocus.focus();
alignedPane.render(taskWith(alignedTask, { inventoryReview:replacementReview}));
assert.equal(alignedViewport.scrollTop, 280 * 24, "review replacement starts at the restored viewport");
assert.equal(replacementReview.activeNodeId, passiveNode, "viewport restoration retains the off-window active identity");
assert.equal(alignedTree.getAttribute("aria-activedescendant"), null);
assertSameNode(document.activeElement, replacementFocus, "review restoration cannot take focus from the toolbar");
alignedPane.render(alignedTask);
alignedReview.window = {...alignedReview.window, anchor_visible_index:null};
alignedPane.render(alignedTask);
assert.equal(alignedReview.activeNodeId, null, "exact disappearance clears identity during publication");
alignedViewport.dispatch("scroll");
while (frames.length) frames.shift()();
assert.equal(alignedReview.activeNodeId, null, "exact disappearance clears identity");
assert.equal(alignedReview.activeRefreshTarget, null);
assert.equal(alignedTree.getAttribute("aria-activedescendant"), null);
alignedPane.dispose();
{
  // A keyboard step in the same view repaints highlight in place: row
  // elements stay and the checkbox's highlighted-selection route moves.
  const stepSelections = [], stepHighlighted = [];
  const source = fixture.views.maximum;
  const first = source.window.rows.findIndex((row, index) => row.selectable
    && source.window.rows[index + 1]?.selectable && source.window.rows[index + 2] !== undefined);
  assert.ok(first >= 0);
  const highlightAt = (index, revision) => ({...source.window, highlight_revision:revision,
    rows:source.window.rows.map((row, at) => ({...row, highlighted:at === index}))});
  const stepReview = {...source, pending:null, message:null, detail:null, queuedSearchQuery:null, scrollTop:0,
    summary:{...source.summary, highlight_revision:1, highlighted_count:1,
      highlight_focus_node_id:source.window.rows[first].node_id,
      highlight_focus_visible_index:source.window.rows[first].visible_index},
    window:highlightAt(first, 1), stagedRevision:1, localNodeId:source.window.rows[first].node_id};
  const stepTask = taskWith(task, { taskKind:"inventory", requestId:stepReview.summary.request_id,
    sessionState:"completed", sessionReleased:true, inventoryReview:stepReview,
    close: null, inventoryLoading:false, inventoryAction:null});
  const stepPane = createInventoryReviewPanel({onHighlight() {}, onDetail() {}, onWindow:async () => null,
    onSelect:(...args) => stepSelections.push(args), onHighlightedSelect:(...args) => stepHighlighted.push(args)});
  stepPane.render(stepTask);
  const stepTree = stepPane.element.querySelector(".nami-inventory-review__rows");
  const stepRows = () => stepTree.children.filter(value => value.dataset.nodeId !== undefined);
  const stepRow = (index) => stepRows().find(value => value.dataset.nodeId === source.window.rows[index].node_id);
  const step = (index, revision, change = (row) => row) => {
    stepReview.summary = {...stepReview.summary, highlight_revision:revision,
      highlight_focus_node_id:source.window.rows[index].node_id,
      highlight_focus_visible_index:source.window.rows[index].visible_index};
    const window = highlightAt(index, revision);
    stepReview.stagedRevision = revision;
    stepReview.localNodeId = stepReview.summary.highlight_focus_node_id;
    stepReview.window = {...window, rows:window.rows.map(change)};
    stepReview.keyboardRevealWindow = stepReview.window;
    stepPane.render(stepTask);
  };
  const before = stepRows();
  assert.ok(before.length > first + 2);
  step(first + 1, 2);
  const after = stepRows();
  assert.equal(after.length, before.length);
  after.forEach((value, index) => assertSameNode(value, before[index],
    "an Inventory keyboard step keeps every unchanged row element"));
  const [left, right] = [stepRow(first), stepRow(first + 1)];
  assert.deepEqual([left.dataset.highlighted, left.ariaSelected, right.dataset.highlighted, right.ariaSelected],
    ["false", "false", "true", "true"], "highlight state moves on reused rows");
  assert.equal(right.dataset.active, "true");
  assert.notEqual(left.dataset.active, "true");
  assert.equal(stepTree.getAttribute("aria-activedescendant"), right.id);
  const rightBox = right.querySelector(".nami-checkbox");
  assert.deepEqual([left.querySelector(".nami-checkbox").tabIndex, rightBox.tabIndex], [-1, 0],
    "the Tab stop moves with the active row on reused rows");
  // Stale DOM flags cannot redirect selection away from the committed rows.
  right.dataset.highlighted = "false";
  left.dataset.highlighted = "true";
  rightBox.checked = true;
  rightBox.dispatch("change");
  assert.deepEqual([stepHighlighted.length, stepSelections.length], [1, 0],
    "a reused newly highlighted row selects the highlighted files");
  assert.ok(stepHighlighted[0][0] === stepReview && stepHighlighted[0][1] === true);
  const leftBox = left.querySelector(".nami-checkbox");
  leftBox.checked = true;
  leftBox.dispatch("change");
  assert.deepEqual([stepHighlighted.length, stepSelections.length], [1, 1],
    "a reused formerly highlighted row selects only itself");
  assert.ok(stepSelections[0][0] === stepReview);
  assert.deepEqual(stepSelections[0].slice(1), [stepReview.window.rows[first], true]);
  right.dataset.highlighted = "true";
  left.dataset.highlighted = "false";
  stepReview.summary = {...stepReview.summary, highlighted_count:2};
  const changed = source.window.rows[first + 2].node_id;
  const changedBefore = stepRow(first + 2);
  step(first, 3, (row) => row.node_id === changed ? {...row, selection:"all"} : row);
  assert.notEqual(stepRow(first + 2), changedBefore, "a row whose data changed is rebuilt");
  assertSameNode(stepRow(first), left, "the newly highlighted row is reused");
  assert.equal(left.dataset.highlighted, "true");
  assert.equal(leftBox.ariaLabel, "Select highlighted files only", "a reused row repaints its checkbox label");
  assert.notEqual(rightBox.ariaLabel, "Select highlighted files only");
  {
    // Plain Space on the list clicks the active row's checkbox as a click on
    // it does: the highlighted files from a highlighted row, else the row.
    const space = () => {
      let prevented = false;
      stepTree.dispatch("keydown", {key:" ", preventDefault() { prevented = true; }});
      return prevented;
    };
    assert.equal(stepTree.getAttribute("aria-activedescendant"), left.id);
    leftBox.checked = false;
    assert.equal(space(), true, "Space on Inventory's list is the active row's");
    assert.deepEqual([stepHighlighted.length, stepSelections.length], [2, 1],
      "Space on a highlighted active row selects the highlighted files");
    assert.ok(stepHighlighted[1][0] === stepReview && stepHighlighted[1][1] === true);
    rightBox.checked = false;
    rightBox.focus();
    rightBox.dispatch("focusin");
    assert.equal(stepTree.getAttribute("aria-activedescendant"), right.id);
    stepTree.focus();
    assert.equal(space(), true);
    assert.deepEqual([stepHighlighted.length, stepSelections.length], [2, 2],
      "Space on a plain active row selects only that row");
    assert.deepEqual(stepSelections[1].slice(1), [stepReview.window.rows[first + 1], true]);
  }
  stepPane.dispose();
}
const recallRequests = [];
const recallPane = createInventoryReviewPanel({
  onViewChange: (_owner, patch) => recallRequests.push(patch), onDetail() {},
  onWindow() {}, onReload() {}, onCheckOutcome() {}, onRefresh() {}, onVisibility() {},
});
const recallReview = { ...fixture.views.default, pending: null, message: null, detail: null, queuedSearchQuery: null,
  summary: { ...fixture.views.default.summary, recall_item_count: 1 },
  window: { ...fixture.views.default.window,
    rows: fixture.views.default.window.rows.map((row, index) => ({ ...row, recall: index === 0 })) },
};
recallPane.render(taskFixture({ taskId: "recall", requestId: recallReview.summary.request_id,
  taskKind: "inventory", inventoryReview: recallReview, sessionState: "completed", sessionReleased: true }));
const recallIndicator = walk(recallPane.element).find((item) => item.classList.contains("nami-file-row__availability"));
assert.equal(recallIndicator.getAttribute("role"), "img");
assert.equal(recallIndicator.ariaLabel, "Not fully available locally. Access may retrieve content through your provider.");
assert.equal(recallIndicator.title, recallIndicator.ariaLabel);
assert.equal(recallIndicator.children[0].ariaHidden, "true");
assert.ok(recallIndicator.children[0].classList.contains("nami-icon--cloud"));
walk(recallPane.element).find((item) => item.dataset.action === "filter-menu").click();
assert.equal(walk(recallPane.element).find((item) => item.dataset.filter === "recall").children[1].textContent, "Remote files");
walk(recallPane.element).find((item) => item.dataset.filter === "recall").click();
assert.deepEqual(recallRequests.at(-1), {filters: ["recall"]});
const recallTask = taskFixture({ taskId: "recall", requestId: recallReview.summary.request_id,
  taskKind: "inventory", inventoryReview: recallReview, sessionState: "completed", sessionReleased: true });
recallPane.render(recallTask);
assert.equal(walk(recallPane.element).filter((item) => item.classList.contains("nami-file-row__availability")).length, 1);
recallReview.window = { ...recallReview.window, rows: recallReview.window.rows.map((item) => ({ ...item, recall: false })) };
recallPane.render(recallTask);
assert.equal(walk(recallPane.element).filter((item) => item.classList.contains("nami-file-row__availability")).length, 0);
recallPane.dispose();

// The table controller's one resize observation refits Inventory's columns.
const refitPane = createInventoryReviewPanel({ onViewChange() {}, onDetail() {}, onWindow() {} });
const refitTask = taskFixture({ taskId: "refit", requestId: recallReview.summary.request_id, taskKind: "inventory",
  inventoryReview: { ...recallReview }, sessionState: "completed", sessionReleased: true });
refitPane.render(refitTask);
const refitCells = walk(refitPane.element).find((value) => value.classList.contains("nami-inventory-review__columns")).children;
const refitResizer = walk(refitCells[2]).find((value) => value.getAttribute("role") === "separator");
assert.equal(refitResizer.ariaValueNow, "160");
refitCells[2].getBoundingClientRect = () => ({ left: 16, right: 216, height: 32, top: 200, bottom: 232, width: 200 });
const refitObserver = observers.filter((value) => !value.disconnected).at(-1);
refitObserver.callback([]);
assert.equal(refitResizer.ariaValueNow, "200", "a list resize refits the header's resizers");
while (frames.length) frames.shift()();
refitPane.dispose();

// Compatible ordinary-integrity windows retain only their shared row DOM.
for (const mode of ["baseline", "verify", "rebaseline"]) {
  const sourceRows = fixture.views.maximum.window.rows;
  const reusedReview = {...fixture.views.maximum, pending:null, message:null, detail:null,
    queuedSearchQuery:null, scrollTop:0,
    window:{...fixture.views.maximum.window, rows:sourceRows.slice(0, 8), integrity:null}};
  const reusedTask = taskFixture({taskId:`reuse-${mode}`, taskKind:"inventory", sessionKind:mode,
    sessionId:"e".repeat(32), sessionState:"active", sessionReleased:false,
    requestId:reusedReview.summary.request_id, inventoryReview:reusedReview,
    snapshot:{session_id:"e".repeat(32), session_state:"active", phase:mode,
      presentation:{value:20, determinate:true, indeterminate:false, items_done:1, items_total:8},
      terminal_result:null}});
  const selectedNodes = [];
  const reusedPane = createInventoryReviewPanel({onDetail() {}, onWindow() {},
    onSelect:(_review, row) => selectedNodes.push(row.node_id), onViewChange() {}});
  const viewport = reusedPane.element.querySelector(".nami-inventory-review__list");
  viewport.clientHeight = 4 * 24 + 24;
  const rowsForReuse = () => walk(reusedPane.element).filter(value => value.getAttribute("role") === "treeitem");
  const target = sourceRows.slice(1, 8).find(row => !row.is_container && row.warning === null);
  assert.ok(target !== undefined);
  reusedTask.snapshot.progressPresentation = {activeItem:{item_type:"integrity",
    item_id:`${reusedReview.summary.location_id}:${target.row_id}`}, itemPercent:20};
  reusedPane.render(reusedTask);
  const original = rowsForReuse();
  const originalById = new Map(original.map(row => [row.dataset.nodeId, row]));
  const originalDetachCounts = new Map(original.map(row => [row.dataset.nodeId, row.detachCount ?? 0]));
  const activeRow = originalById.get(target.node_id);
  const oldPresence = activeRow.children[2].children[0];
  const oldClick = activeRow.listeners.get("click")[0];
  reusedTask.snapshot.progressPresentation = {activeItem:null, itemPercent:null};
  reusedReview.window = {...reusedReview.window, offset:1,
    rows:sourceRows.slice(1, 9).map(row => ({...row})),
    integrity:{...overlay, location_id:reusedReview.summary.location_id,
      session_id:reusedTask.snapshot.sessionId, request_id:reusedTask.snapshot.requestId, mode,
      items:[{...overlayItem, row_id:target.row_id, result:mode === "verify" ? "verified" : "baselined"}]}};
  reusedPane.render(reusedTask);
  for (const row of rowsForReuse().slice(0, 7)) {
    assertSameNode(row, originalById.get(row.dataset.nodeId), `${mode} retains overlapping row DOM`);
    assert.equal(row.detachCount ?? 0, originalDetachCounts.get(row.dataset.nodeId),
      `${mode} leaves overlapping rows attached`);
  }
  assert.deepEqual(rowsForReuse().map(row => row.dataset.nodeId),
    reusedReview.window.rows.map(row => row.node_id), "window order remains exact");
  assertSameNode(activeRow.listeners.get("click")[0], oldClick, "overlap retains the original handler");
  assert.notEqual(activeRow.children[2].children[0], oldPresence, "settlement replaces live progress cells");
  assert.match(text(activeRow.children[2]), mode === "verify" ? /Verified/ : /Baselined/);
  assert.equal(original[0].parentElement, null, "departed rows are detached");
  const settledPresence = activeRow.children[2].children[0];
  const cell = activeRow.children[3];
  const digest = "c".repeat(32);
  reusedReview.window = {...reusedReview.window, rows:reusedReview.window.rows.map(row =>
    row.node_id === target.node_id ? {...row, has_baseline:true, recorded_checksum:digest,
      checksum_provenance:"adopted"} : row)};
  reusedPane.render(reusedTask);
  assert.equal(cell.textContent, digest.slice(0, 8), "patch the existing checksum cell");
  assert.equal(cell.title, "Adopted checksum: " + digest);
  assert.ok(activeRow.children[6].textContent.includes("Adopted"));
  reusedReview.window = {...reusedReview.window, rows:reusedReview.window.rows.map(row => ({...row}))};
  reusedPane.render(reusedTask);
  assertSameNode(activeRow.children[2].children[0], settledPresence, "unchanged presence creates no new cell contents");
  reusedReview.window = {...reusedReview.window, offset:0, rows:sourceRows.slice(0, 8)};
  reusedPane.render(reusedTask);
  assert.notEqual(rowsForReuse()[0], original[0], "returning departed rows are rebuilt without an off-window DOM cache");
  const changedRow = {...target, display:"updated name", selection:"none"};
  reusedReview.window = {...reusedReview.window,
    rows:reusedReview.window.rows.map(row => row.node_id === target.node_id ? changedRow : row)};
  reusedPane.render(reusedTask);
  const changedElement = rowsForReuse().find(row => row.dataset.nodeId === target.node_id);
  assert.notEqual(changedElement, activeRow, "changed structure rebuilds the affected row");
  assert.match(text(changedElement), /updated name/);
  // A subsequent ordinary render updates the retained control's enabled state.
  reusedTask.snapshot.sessionState = "completed"; reusedTask.snapshot.sessionReleased = true;
  reusedPane.render(reusedTask);
  const changedCheckbox = changedElement.children[0].children[0];
  changedCheckbox.checked = true; changedCheckbox.dispatch("change");
  assert.equal(selectedNodes.at(-1), target.node_id, "current rebuilt handlers dispatch the represented node");
  const beforeNewSession = rowsForReuse()[0];
  reusedTask.snapshot.sessionId = "f".repeat(32); reusedTask.snapshot.sessionState = "active";
  reusedReview.window = {...reusedReview.window}; reusedPane.render(reusedTask);
  assert.notEqual(rowsForReuse()[0], beforeNewSession, "a new session cannot reuse prior-session decorations");
  reusedPane.dispose();
}

// Return view: panels.js disposes the Integrity page when the user leaves for
// Settings or another task. The review reopens at its left viewport; when that
// row is gone, with the highlight revealed, else at the top.
{
  const leftPages = [];
  const leftWork = createWorkPanel({}, {}, document.createElement("div"), {
    onViewChange() {}, onDetail() {}, onReload() {},
    onWindow: (...args) => { leftPages.push(args); return new Promise(() => {}); },
  });
  const leftTask = (taskId) => taskFixture({ taskId, taskKind: "inventory", sessionState: "completed",
    requestId: fixture.views.maximum.summary.request_id, inventoryLoading: false, close: null,
    inventoryError: null, sessionReleased: true, inventoryViewUnconfirmed: false, inventoryAction: null,
    inventoryReview: { ...fixture.views.maximum, pending: null, message: null, detail: null, queuedSearchQuery: null,
      scrollTop: 0, action: slot("review-action") } });
  const shownTask = leftTask("inventory-left");
  const leftReview = shownTask.review.inventoryReview;
  while (frames.length) frames.shift()();
  leftWork.render(shownTask);
  const leftViewport = walk(leftWork.element).find((value) => value.classList.contains("nami-inventory-review__list"));
  leftViewport.scrollTop = 100 * 24;
  leftViewport.dispatch("scroll");
  while (frames.length) frames.shift()();
  const leftAnchor = leftReview.viewport.nodeId;
  leftWork.renderSettings();
  leftWork.render(shownTask);
  assert.equal(leftViewport.scrollTop, 100 * 24, "returning from Settings reopens Integrity where it was left");
  leftWork.render(leftTask("inventory-other"));
  assert.equal(leftViewport.scrollTop, 0, "another task's review opens at its own position");
  leftWork.render(shownTask);
  assert.equal(leftViewport.scrollTop, 100 * 24, "returning from another task reopens Integrity where it was left");
  // A hidden viewport reads 0 (panels.js hides a review page while its task
  // shows the peer page), so leaving from there keeps the last shown position.
  leftWork.element.children[0].children[0].hidden = true;
  leftViewport.scrollTop = 0;
  leftWork.renderSettings();
  assert.deepEqual([leftReview.scrollTop, leftReview.viewport.nodeId], [100 * 24, leftAnchor],
    "leaving a hidden review keeps its last shown viewport and anchor");
  leftWork.render(shownTask);
  assert.equal(leftViewport.scrollTop, 100 * 24, "a review left while hidden reopens where it was last shown");
  // Rows gone while away: the highlight is revealed, else the top shows.
  leftWork.renderSettings();
  const fewerRows = fixture.views.maximum.window.rows.slice(0, 40);
  Object.assign(leftReview, { window: { ...fixture.views.maximum.window, total: 40, rows: fewerRows },
    summary: { ...fixture.views.maximum.summary }, localNodeId: fewerRows[30].node_id, stagedRevision: null });
  leftWork.render(shownTask);
  const revealedTop = leftViewport.scrollTop;
  assert.ok(revealedTop <= 30 * 24 && 31 * 24 <= revealedTop + leftViewport.clientHeight - 24,
    "a left viewport whose row is gone reveals the highlight");
  leftWork.renderSettings();
  Object.assign(leftReview, { window: { ...leftReview.window, total: 10, rows: fewerRows.slice(0, 10) },
    summary: { ...fixture.views.maximum.summary }, localNodeId: null });
  leftWork.render(shownTask);
  assert.equal(leftViewport.scrollTop, 0, "without a highlight a left viewport whose row is gone shows the top");
  while (frames.length) frames.shift()();
  assert.equal(leftPages.length, 0, "reopening within the window reads no rows");
  leftWork.render(null);
}
process.stdout.write("ok\n");
