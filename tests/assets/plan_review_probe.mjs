import { ReviewElement } from "./fake_dom.mjs";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname } from "node:path";
import { assetModules, reviewProbeAssets } from "./asset_modules.mjs";
import { blank, viewportBridgeSource, viewportSetup, viewportShell } from "./viewport_bridge.mjs";
import { assertSameNode, assertReviewDirections } from "./fake_dom_assertions.mjs";
import { fakeRecoveryHandle } from "./fake_recovery_handle.mjs";
import { taskAssign, taskFixture, taskWith } from "./task_fixture.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";

const ROW_HEIGHT = 24;
process.env.TZ = "UTC";

class ClassList {
  constructor(owner) { this.owner = owner; this.values = new Set(); }
  add(...values) { for (const value of values) this.values.add(value); }
  toggle(value, force = !this.contains(value)) {
    if (force) this.add(value);
    else {
      this.values.delete(value);
      this.owner.className = this.owner.className.split(/\s+/).filter((item) => item !== value).join(" ");
    }
    return force;
  }
  contains(value) {
    return this.values.has(value) || this.owner.className.split(/\s+/).includes(value);
  }
}

class Style {
  constructor() { this.values = new Map(); }
  setProperty(name, value) { this.values.set(name, String(value)); }
  getPropertyValue(name) { return this.values.get(name) ?? ""; }
  get blockSize() { return this.getPropertyValue("block-size"); }
  set blockSize(value) { this.setProperty("block-size", value); }
}

class ElementFake extends ReviewElement {
  [Symbol.for("nodejs.util.inspect.custom")]() {
    return `ElementFake<${this.tagName.slice(0, 24)}>`;
  }
  get textContent() { return this._textContent ?? ""; }
  set textContent(value) {
    if (this.ownerDocument?.textWriteTargets?.has(this)) this.ownerDocument.textWriteCount += 1;
    this._textContent = value;
    for (const child of this.children ?? []) child.parentElement = null;
    this.children = [];
  }
  constructor(tagName, ownerDocument) {
    super();
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.parentElement = null;
    this.className = "";
    this.classList = new ClassList(this);
    this.dataset = {};
    this.style = new Style();
    this.listeners = new Map();
    this.attributes = new Map();
    this.value = "";
    this.textContent = "";
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.indeterminate = false;
    this.scrollTop = 0;
    this.clientHeight = 0;
  }

  append(...values) {
    for (const value of values) {
      if (value.tagName === "#FRAGMENT") {
        this.append(...value.children);
        value.children = [];
      } else {
        value.remove?.();
        value.parentElement = this;
        this.children.push(value);
      }
    }
  }


  focus(options) {
    this.ownerDocument.activeElement = this;
    this.focusOptions = options;
    // An unprevented focus scrolls its target into view; the tree root starts at offset 0.
    if (this.ownerDocument.focusScrollRoot && !options?.preventScroll) {
      this.ownerDocument.focusScrollRoot.scrollTop = 0;
    }
  }

  replaceChildren(...values) {
    for (const child of this.children) child.parentElement = null;
    this.children = [];
    this.append(...values);
  }

  replaceWith(value) {
    if (this.parentElement === null) return;
    const index = this.parentElement.children.indexOf(this);
    this.parentElement.children[index] = value;
    value.parentElement = this.parentElement;
    this.parentElement = null;
  }

  remove() {
    if (this.parentElement === null) return;
    this.detachCount = (this.detachCount ?? 0) + 1;
    this.parentElement.children = this.parentElement.children.filter((item) => item !== this);
    const viewport = this.parentElement.scrollClampViewport;
    if (viewport) {
      const extent = ROW_HEIGHT + this.parentElement.children.reduce((height, child) => height
        + (child.dataset.nodeId !== undefined ? ROW_HEIGHT
          : parseFloat(child.style.getPropertyValue("block-size")) || 0), 0);
      viewport.scrollTop = Math.min(viewport.scrollTop, Math.max(0, extent - viewport.clientHeight));
    }
    this.parentElement = null;
  }

  addEventListener(name, callback) {
    const listeners = this.listeners.get(name) ?? [];
    listeners.push(callback);
    this.listeners.set(name, listeners);
  }

  removeEventListener(name, callback) {
    this.listeners.set(name, (this.listeners.get(name) ?? []).filter((item) => item !== callback));
  }

  dispatch(name, properties = {}) {
    const event = { type: name, target: this, currentTarget: this, preventDefault() {}, stopPropagation() {}, ...properties };
    for (const callback of this.listeners.get(name) ?? []) callback(event);
  }

  getBoundingClientRect() {
    const index = this.parentElement?.children.indexOf(this) ?? -1;
    const widths = [32, 300, 130, 112, 100, 112, 300];
    return { left: 16, right: 116, height: 32, top: 200, bottom: 232, width: this.classList.contains("nami-file-list__header-cell")
      ? this.measuredWidth ?? widths[index] : 100 };
  }

  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  removeAttribute(name) { this.attributes.delete(name); }

  querySelector(selector) {
    const className = selector.startsWith(".") ? selector.slice(1) : null;
    for (const child of this.children) {
      if (className !== null && child.classList.contains(className)) return child;
      const nested = child.querySelector?.(selector);
      if (nested !== null && nested !== undefined) return nested;
    }
    return null;
  }
}

class DocumentFake {
  elementsCreated = 0;

  constructor() {
    this.activeElement = null;
    this.documentElement = new ElementFake("html", this);
    this.listeners = new Map();
    this.defaultView = {
      innerHeight: 800,
      innerWidth: 1280,
      frames: [],
      observers: [],
      listeners: new Map(),
      addEventListener(name, callback) {
        const listeners = this.listeners.get(name) ?? [];
        listeners.push(callback);
        this.listeners.set(name, listeners);
      },
      removeEventListener(name, callback) {
        this.listeners.set(name, (this.listeners.get(name) ?? []).filter((item) => item !== callback));
      },
      dispatch(name, properties = {}) {
        for (const callback of this.listeners.get(name) ?? []) callback(properties);
      },
      ResizeObserver: class {
        constructor(callback) {
          this.callback = callback;
          this.observeCount = 0;
          document.defaultView.observers.push(this);
        }
        observe(element) { this.observed = element; this.observeCount += 1; }
        disconnect() { this.observed = null; }
        trigger() { if (this.observed !== null) this.callback(); }
      },
      requestAnimationFrame: (callback) => {
        this.defaultView.frames.push(callback);
        return this.defaultView.frames.length;
      },
      flushAnimationFrame: () => {
        const callbacks = this.defaultView.frames.splice(0);
        for (const callback of callbacks) callback();
      },
    };
  }
  addEventListener(name, callback) { this.listeners.set(name, [...(this.listeners.get(name) ?? []), callback]); }
  removeEventListener(name, callback) { this.listeners.set(name, (this.listeners.get(name) ?? []).filter((value) => value !== callback)); }
  dispatch(name, event = {}) { for (const callback of this.listeners.get(name) ?? []) callback(event); }
  createElement(tagName) {
    this.elementsCreated += 1;
    return new ElementFake(tagName, this);
  }
  createDocumentFragment() { return new ElementFake("#fragment", this); }
}

globalThis.Element = ElementFake;
globalThis.HTMLElement = ElementFake;
globalThis.HTMLInputElement = ElementFake;
globalThis.document = new DocumentFake();
globalThis.window = Object.assign(document.defaultView, {setTimeout, clearTimeout});
globalThis.getComputedStyle = () => ({ fontSize: "16px" });

const assetRoot = dirname(process.argv[2]);
const modules = await assetModules(assetRoot);
const rowMenuUrl = modules.url("row_menu.js");
const { createPlanReviewPanel: rawReviewPanel } = await modules.load("plan_review.js");
const { cause, causeCodes, wording } = await modules.load("causes.js");
const { slot } = await modules.load("read_token.js");
// Every app render's message holders are null or table causes (cause_holders.mjs).
installCauseHolderCheck(causeCodes());
const createPlanReviewPanel = (...args) => {
  const panel = rawReviewPanel(...args);
  // app.js derives a view beside the task for each render; this probe's tasks
  // can plan again unless a case's view says otherwise.
  return { ...panel, render(task, view = {}) {
    panel.render(task, { canPlanAgain: true, ...view });
    assertReviewDirections(panel.element, view.bulkResumeAvailable === true);
  } };
};

const calls = [];
const callbacks = Object.fromEntries([
  "onViewChange", "onWindow", "onSelect", "onScopeSelect", "onExecute", "onControl", "onPlanAgain", "onEditSetup", "onCheckPlan", "onTargetSpace",
  "onHighlight", "onHighlightedSelect", "onExecutionDetail", "onFollowOverride", "onNavigateCurrent", "onRevealMove", "onNavigationInterrupt",
].map((name) => [name, (...args) => calls.push([name, ...args])]));

const sharedDetailsState = {expanded:false};
const panel = createPlanReviewPanel(callbacks, sharedDetailsState);
const initialFilterTrigger = findAction(panel.element, "filter-menu");
assert.equal(initialFilterTrigger.children[2].textContent, "Filters");
assert.equal(initialFilterTrigger.children[3].textContent, "");
assert.equal(initialFilterTrigger.ariaLabel, "Filters");
const planAgainButton = findAction(panel.element, "plan-again");
const planAgainIcon = planAgainButton.children[0];
assert.ok(planAgainIcon?.classList.contains("nami-icon--arrow-reset"));
for (const action of ["execute", "plan-again", "pause", "cancel"]) {
  assert.equal(findAction(panel.element, action).disabled, true,
    `fresh panel must not advertise ${action} before a review loads`);
}
const hostile = "<img src=x onerror=alert(1)>\u202e海";
const row = {
  node_id: `node-${"1".repeat(32)}`,
  display: hostile,
  depth: 1,
  is_container: true,
  visible_index: 10,
  parent_visible_index: 0,
  first_child_visible_index: 11,
  position_in_set: 1,
  set_size: 1,
  expanded: true,
  row_kind: "operation-group",
  operation_id: null,
  operation_kind: null,
  presentation_kind: null,
  prior_name: null,
  reason: null,
  blocked_reason: null,
  selection: "mixed",
  selectable_operation_count: 2,
  selected_operation_count: 1,
  operation_count: 2,
  size: null,
  mtime_ns: null,
  dependency_count: 2,
  risk: "none",
  move_peer_id: null,
  move_group: null,
  notice: null,
  selection_exclusion_reason: null,
  execution: null,
};
const summary = {
  disposition: "opened",
  task_id: `task-${"2".repeat(32)}`,
  request_id: "3".repeat(32),
  view_revision: 0,
  selection_revision: 0,
  selection_state: "reviewing",
  source_path: `C:\\${hostile}`,
  target_path: "D:\\target",
  selected_operation_count: 1,
  selectable_operation_count: 2,
  operation_count: 2,
  scope_selected_operation_count: 1,
  scope_selectable_operation_count: 2,
  preflight_ready: false,
  insufficient_space: false,
  preflight_refusal_count: 1,
  warning_count: 1,
  requires_destructive_confirmation: true,
  destructive_operation_count: 1,
  destructive_operation_counts: { update: 1, move_update: 0, trash: 0, delete: 0 },
  irreversible_operation_count: 1,
  irreversible_update_count: 1,
  required_bytes: "4096",
  visible_row_count: 1000,
  matched_item_count: 180,
  search_query: "",
  filters: [],
  filter_counts: { all: 180, copy: 100, move: 10, update: 5, trash: 2,
    mkdir: 0, rename: 0, move_update: 0, delete: 0, noop: 0, blocked: 0,
    error: 0, unsupported: 0, notice: 1 },
  sort_column: "path",
  sort_direction: "ascending",
  collapsed_count: 0,
};
const review = {
  summary,
  window: {
    disposition: "current", view_revision: 0, highlight_revision: 0,
    offset: 10, total: 1000,
    execution: {
      execution_revision: 0, session_id: null, result: null,
      failed_operation_count: null, disk_capacity_failure_count: null,
      has_successful_copied_files: null,
      gap: null, trash_location: null,
    },
    rows: [row],
  },
  pending: null,
  message: cause("plan_failed_review"),
  action: slot("review-action"),
};
// The table keeps a review's left viewport on its record (data_table.js); the
// records this probe spreads from this one stand for new reviews, which have none.
Object.defineProperty(review, "scrollTop", { value: undefined, writable: true, enumerable: false });
const task = taskFixture({
  review,
  error: null,
  executionExists: false,
  sessionState: "completed",
  close: null,
  executionAttempt: null,
});

// Pages word the live snapshot's lifecycle and act from its capabilities;
// restate the server's matrix for a named state. "pending" is a released run
// waiting to start; "held" is paused before it ever started.
function withControl(value, state) {
  const lifecycle = state === "held" ? "paused" : state;
  value.snapshot.snapshot = {
    phase: null, terminal_result: null, progress_inconsistent: false,
    presentation: { value: 0, determinate: false, indeterminate: false, items_done: null,
      items_total: null, throughput_bytes_per_second: null, eta_seconds: null },
    ...(value.snapshot.snapshot ?? {}),
    session_id: value.snapshot.sessionId, session_state: "active", lifecycle_state: lifecycle,
    session_progress: state === "held" ? "none" : "continuation",
    can_pause: state === "running", can_resume: ["paused", "held"].includes(state),
    can_stop: state !== "canceling",
  };
  return value;
}

const notice = {
  ...row,
  node_id: `node-${"4".repeat(32)}`,
  display: "Preflight refused",
  visible_index: 11,
  first_child_visible_index: null,
  expanded: null,
  is_container: false,
  row_kind: "notice",
  selection: "disabled",
  selectable_operation_count: 0,
  selected_operation_count: 0,
  operation_count: 0,
  notice: "Partial size: overflow",
  risk: "irreversible",
  blocked_reason: "unsupported",
  selection_exclusion_reason: hostile,
};
review.window.rows.push(notice);

panel.render(task);
assert.equal(panel.element.dataset.pending, "");
{
  // The task function selector lives in the title strip (view_selector_probe);
  // the page carries none.
  assert.equal(findByDataset(panel.element, "action", "pane-plan"), null);
  assert.equal(findByDataset(panel.element, "action", "pane-verify"), null);
}
const tierStatus = findByClass(panel.element, "nami-plan-review__status-title");
const executeButton = findByClass(panel.element, "nami-button--primary");
assert.equal(tierStatus.textContent, "Plan ready");
assert.equal(executeButton.disabled, true);
const spaceButton = findAction(panel.element, "target-space");
assert.equal(spaceButton.hidden, true, "a refusal count alone does not establish a shortfall");
review.summary = {...summary, insufficient_space:true};
panel.render(task);
assert.equal(spaceButton.hidden, false, "the refusal row need not be in the painted window");
assert.equal(spaceButton.textContent, "See what’s using target space");
panel.render(task, {setup:{batchRunning:true}});
assert.equal(spaceButton.disabled, true);
panel.render(task, {creatingTask:true});
assert.equal(spaceButton.disabled, true);
panel.render(task);
assert.equal(spaceButton.disabled, false);
spaceButton.dispatch("click");
assert.deepEqual(calls.pop(), ["onTargetSpace", review]);
review.summary = { ...summary, preflight_ready: true, preflight_refusal_count: 0,
  selected_operation_count: 0 };
panel.render(task);
assert.equal(spaceButton.hidden, true);
panel.render(taskWith(task, {review:{...review,
  message:cause("execution_refused", {origin:"preflight", codes:["insufficient_space"]})}}));
assert.equal(spaceButton.hidden, false, "an admission refusal has no execution session yet");
assert.equal(tierStatus.textContent, "Plan ready");
assert.equal(executeButton.disabled, true);
review.summary = { ...summary, preflight_ready: true, preflight_refusal_count: 0 };
panel.render(task);
assert.equal(tierStatus.textContent, "Plan ready");
assert.equal(executeButton.disabled, false);
{
  // An accepted execution ends Execute, even while a failed refresh leaves the
  // pre-execution summary shown.
  const executionId = "8".repeat(32);
  panel.render(taskWith(task, { executionExists: true, sessionKind: "sync-execution", sessionState: "active",
    sessionId: executionId, executionSessionId: executionId }));
  assert.equal(review.summary.selection_state, "reviewing");
  assert.deepEqual([executeButton.hidden, executeButton.disabled], [true, true],
    "the stale summary cannot offer the accepted execution again");
  panel.render(taskWith(task, { executionAttempt: { state: "submitting",
    recovery: { canCheck: true, checking: false } } }));
  assert.deepEqual([executeButton.hidden, executeButton.disabled, executeButton.textContent],
    [false, false, "Check outcome"], "a pending admission keeps its Check outcome");
  // A Plan read during the admission may show the selection committing; the
  // admission is still unresolved and keeps its Check outcome.
  review.summary = { ...review.summary, selection_state: "committing" };
  panel.render(taskWith(task, { executionAttempt: { state: "submitting",
    recovery: { canCheck: true, checking: false } } }));
  assert.deepEqual([executeButton.hidden, executeButton.disabled, executeButton.textContent],
    [false, false, "Check outcome"], "a committing summary keeps the pending admission's Check outcome");
  review.summary = { ...review.summary, selection_state: "reviewing" };
  // An uncertain admission cannot be checked: no Check outcome, no Execute.
  panel.render(taskWith(task, { executionAttempt: { state: "uncertain",
    recovery: { state: "fixed-unknown", canCheck: false, checking: false, message: cause("outcome_unconfirmed") } } }));
  assert.equal(executeButton.textContent, "Execute");
  assert.equal(executeButton.hidden || executeButton.disabled, true, "an uncertain admission offers no Execute");
  panel.render(task);
  assert.deepEqual([executeButton.hidden, executeButton.disabled], [false, false]);
}
{
  // The records app.js reaches once it learns an Execute admission's execution
  // exists (task_shell_probe drives the flows, rev9 scenarios name them): the
  // learning settled the admission, so no Check outcome or Execute remains and
  // the pane words the execution. The wrapper's assertReviewDirections fails
  // any "Select Check outcome" direction without an enabled Check.
  const planSession = "6".repeat(32);
  const executionId = "9".repeat(32);
  const viewReload = { source: "view", message: cause("view_unavailable", { reload: "Reload view" }) };
  const planCompleted = { session_id: planSession, session_state: "completed", lifecycle_state: "completed",
    session_progress: null, phase: null, terminal_result: null, progress_inconsistent: false,
    presentation: { value: 0, determinate: false, indeterminate: false } };
  const okResult = { headline: "success", filesystem: "completed", integrity: "verified", recording: "ok", audit: "ok",
    disposition: "ran", canceled: false, error: null,
    phases: [{ phase: "execute", status: "completed", items_done: 1, items_total: 1 }], bytes_done: "1", bytes_total: "1",
    recording_degraded_items: 0, recording_issues: [], omitted_detail_count: 0, presentation_omitted_detail_count: 0,
    review_refusal: null };
  const executionFact = (result) => ({ execution_revision: 1, session_id: executionId, result,
    failed_operation_count: result ? 0 : null, disk_capacity_failure_count: result ? 0 : null,
    has_successful_copied_files: result ? true : null, gap: null, trash_location: null, refusal: null });
  // A forced Plan read after the Plan session's release named the execution.
  const afterRelease = { sessionId: planSession, sessionKind: "sync-plan", sessionState: "active", sessionReleased: true,
    snapshot: planCompleted, executionSessionId: executionId };
  // The list re-adopted the task on its execution session.
  const relisted = { sessionId: executionId, sessionKind: "sync-execution", sessionState: "active", sessionReleased: false,
    snapshot: null, executionSessionId: executionId };
  const shown = (state, fields, result = null) => ({ ...review, pending: null, message: null, reload: null, recovery: null,
    summary: { ...review.summary, selection_state: state, execution: executionFact(result) },
    window: { ...review.window, execution: executionFact(result) }, ...fields });
  // The pre-execution review a failed or conflicting window read leaves shown.
  const stale = (fields) => ({ ...review, pending: null, message: null, reload: null, recovery: null,
    summary: { ...review.summary, selection_state: "reviewing" }, ...fields });
  const linkedVerify = { ...relisted, workPane: "verify", linkedVerificationStarted: true,
    snapshot: { session_id: executionId, session_state: "active", lifecycle_state: "running",
      session_progress: "continuation", phase: "verify", active_item: null, terminal_result: null,
      progress_inconsistent: false, gap_first_missed_seq: null, can_pause: true, can_resume: false, can_stop: true,
      presentation: { value: 0, determinate: false, indeterminate: true, items_done: null, items_total: null,
        throughput_bytes_per_second: null, eta_seconds: null } } };
  for (const [name, fields, title] of [
    ["pathB: window conflict", { ...afterRelease,
      review: stale({ message: cause("execution_refresh_retry") }) }, "Execution"],
    ["pathB2: window read failed", { ...afterRelease, review: stale({ reload: viewReload }) }, "Execution"],
    ["pathC: committed read", { ...afterRelease, review: shown("committed") }, "Execution in progress"],
    ["pend-relist, lost reply re-listed", { ...relisted, review: shown("reviewing") }, "Execution in progress"],
    ["lost reply, then a committed Plan read", { ...relisted, review: shown("committed") }, "Execution in progress"],
    ["uncertain re-listed or pend-read-fail-refuse, Plan read failed", { ...relisted,
      review: shown("reviewing", { reload: viewReload }) }, "Execution in progress"],
    ["r3 linked verification after a lost or uncertain reply", { ...linkedVerify, review: shown("reviewing") },
      "Verification in progress"],
    ["r3 a reviewing summary names the execution", { ...afterRelease, review: shown("reviewing", {}, okResult) },
      "Execution completed"],
    ["lostreply-verify: re-adopted on the linked Verify session", { ...afterRelease, sessionKind: "verify",
      sessionId: "4".repeat(32), snapshot: null, review: shown("committed", {}, okResult) }, "Execution completed"],
  ]) {
    panel.render(taskWith(task, fields));
    assert.equal(findByClass(panel.element, "nami-plan-review__status-title").textContent, title, `${name}: wording`);
    assert.deepEqual([executeButton.hidden, executeButton.disabled, executeButton.textContent], [true, true, "Execute"],
      `${name}: no Check outcome or Execute`);
  }
  {
    // A separate Verify has custody. The previous Plan window predates Execute.
    panel.render(taskWith(task, { ...relisted, sessionKind: "verify", sessionId: "4".repeat(32),
      snapshot: { ...linkedVerify.snapshot, session_id: "4".repeat(32), lifecycle_state: "paused" },
      review: stale({}) }));
    assert.equal(findByClass(panel.element, "nami-plan-review__status-title").textContent,
      "Execution result unavailable");
    assert.doesNotMatch(findByClass(panel.element, "nami-plan-review__status").textContent,
      /Execution (paused|in progress)/);
    const reload = findAction(panel.element, "plan-reload");
    assert.deepEqual([reload.hidden, reload.disabled], [false, false]);
  }
  {
    // While the review is read again (its own retry, U10), Reload view waits and its message hides.
    const failedView = { ...afterRelease, review: stale({ reload: viewReload }) };
    const viewReloadControl = findAction(panel.element, "plan-reload");
    const statusText = () => findByClass(panel.element, "nami-plan-review__status").textContent;
    panel.render(taskWith(task, failedView));
    assert.deepEqual([viewReloadControl.hidden, viewReloadControl.disabled], [false, false]);
    assert.match(statusText(), /View response unavailable/);
    panel.render(taskWith(task, { ...failedView, reviewLoading: true }));
    assert.deepEqual([viewReloadControl.hidden, viewReloadControl.disabled], [false, true],
      "Reload view waits while the review is read again");
    assert.doesNotMatch(statusText(), /View response unavailable/, "the stored failure hides while it is read again");
  }
  panel.render(task);
}
const planGap = { session_id: "7".repeat(32), session_state: "completed",
  gap_first_missed_seq: 4, presentation: {value:0, determinate:false, indeterminate:false} };
panel.render(taskWith(task, { sessionId: planGap.session_id, snapshot: planGap }));
assert.doesNotMatch(findByClass(panel.element, "nami-plan-review__status").textContent, /event history has gaps/,
  "a Plan-session Gap cannot be labeled as execution history loss");
assert.equal(findByClass(panel.element, "nami-plan-review__execution").hidden, true);
panel.render(taskWith(task, { review: null, reviewLoading: true }));
for (const action of ["execute", "plan-again", "pause", "cancel"]) {
  const control = findAction(panel.element, action);
  assert.equal(control.disabled, true, `loading review must disable ${action}`);
  const beforeClick = calls.length;
  control.dispatch("click");
  assert.equal(calls.length, beforeClick, `null review must not dispatch ${action}`);
}
assert.equal(findByClass(panel.element, "nami-plan-review__control-group").hidden, true);
panel.render(taskWith(task, { review: null, reviewLoading: false, error: cause("review_unavailable") }));
assert.equal(executeButton.disabled, true, "failed review cannot leave Execute available");
assert.equal(findAction(panel.element, "plan-reload").hidden, true, "only a failed Plan read offers Reload view");
{
  // A failed first read of the selected task offers Reload view, which reads that task's Plan again.
  const PLAN_UNAVAILABLE = "Plan unavailable. Select Reload view to retry.";
  const reloads = [];
  const reloadPanel = createPlanReviewPanel({ ...callbacks, onReloadPlan: (value) => reloads.push(value) });
  const unread = taskWith(task, { review: null, reviewLoading: false, sessionKind: "sync-plan", sessionState: "completed",
    sessionReleased: true, executionExists: false, error: cause("plan_unavailable") });
  reloadPanel.render(unread);
  const reload = findAction(reloadPanel.element, "plan-reload");
  assert.deepEqual([reload.hidden, reload.disabled, reload.textContent], [false, false, "Reload view"]);
  assert.equal(findByClass(reloadPanel.element, "nami-plan-review__status-title").textContent, "Plan unavailable");
  assert.equal(findByClass(reloadPanel.element, "nami-plan-review__status").textContent, PLAN_UNAVAILABLE);
  assert.doesNotMatch(findByClass(reloadPanel.element, "nami-plan-review__status").textContent, /Select the task/);
  reload.dispatch("click");
  assert.deepEqual(reloads, [unread], "Reload view reads the shown task's Plan");
  const closing = taskWith(unread, { close: {state:"sending"} });
  reloadPanel.render(closing);
  assert.equal(reload.disabled, true, "Close fences Reload view");
  assert.equal(findByClass(reloadPanel.element, "nami-plan-review__status").textContent, "Plan view unavailable.");
  reload.dispatch("click");
  assert.equal(reloads.length, 1);
  // The selected task's unread Plan states no outcome while it loads.
  reloadPanel.render(taskWith(unread, { error: null, reviewLoading: true }));
  assert.equal(reload.hidden, true);
  assert.equal(findByClass(reloadPanel.element, "nami-plan-review__status-title").textContent, "Plan ready");
  assert.equal(findByClass(reloadPanel.element, "nami-plan-review__status-summary").textContent, "Loading the plan…");
  reloadPanel.dispose();
}
for (const [population, axis, row_limit, byte_limit, detail] of [
  ["domain", "rows", 120000, null, /120,000 plan items/],
  ["informational", "rows", 120000, null, /120,000 notices/],
  ["domain", "retained-bytes", null, "134217728", /128.00 MiB of plan data/],
  ["informational", "retained-bytes", null, "201326592", /192.00 MiB of notice data/],
  ["domain", "logical-bytes", null, "9223372036854775807", /estimated space required exceeds 9,223,372,036,854,775,807 bytes/],
]) {
  const limited = taskWith(task, { review: null, sessionKind: "sync-plan", sessionId: planGap.session_id,
    snapshot: {...planGap, session_state: "refused", presentation: {},
      terminal_result: {review_refusal: {reason: "review_fact_limit_exceeded", tree_kind: "plan",
        population, axis, row_limit, byte_limit}}}});
  panel.render(limited);
  assert.equal(tierStatus.textContent, "Plan limit exceeded");
  assert.match(findByClass(panel.element, "nami-plan-review__status-summary").textContent, detail);
  assert.equal(findByClass(panel.element, "nami-plan-review__status").textContent, "", "no direction while Edit setup is not offered");
  assert.equal(findAction(panel.element, "edit-setup").hidden, true);
  assert.equal(executeButton.disabled, true);
  panel.render(taskWith(limited, { form: { setup: { can_edit: true }, attempt: null } }));
  assert.equal(findByClass(panel.element, "nami-plan-review__status").textContent, "Select Edit setup to choose a smaller folder pair.");
  assert.equal(findAction(panel.element, "edit-setup").hidden, false);
}
panel.render(task);
assert.equal(executeButton.disabled, false, "loaded review restores its allowed action");
review.summary = summary;
panel.render(task);
document.defaultView.flushAnimationFrame();
assert.ok(findText(panel.element, hostile));
assert.ok(findText(panel.element, "1 destructive"), "plan diagnostics retain destructive context");
assert.ok(findText(panel.element, "4.00 KiB required"));
assert.ok(findText(panel.element, "planning issues"));
assert.ok(findText(panel.element, "Source:"));
assert.ok(findText(panel.element, "Target:"));
assert.ok(findText(panel.element, "Plan ready"));
assert.ok(findByClass(panel.element, "nami-plan-review__progress"));
assert.equal(findText(panel.element, "Plan review"), false);
assert.equal(findText(panel.element, "Status"), false);
const grid = findByClass(panel.element, "nami-file-list__grid--plan");
const sizeResizer = findByDataset(panel.element, "column", "size");
assert.ok(grid && sizeResizer);
sizeResizer.dispatch("pointerdown", { clientX: 100 });
window.dispatch("pointermove", { clientX: 120 });
assert.equal(grid.style.getPropertyValue("--nami-file-column-size"), "120.000px");
assert.equal(grid.style.getPropertyValue("--nami-file-column-notes"), "280.000px");
window.dispatch("pointerup");
assert.equal(window.listeners.get("pointermove").length, 0);
sizeResizer.dispatch("keydown", { key: "ArrowRight" });
assert.equal(grid.style.getPropertyValue("--nami-file-column-size"), "128.000px");
assert.equal(grid.style.getPropertyValue("--nami-file-column-notes"), "272.000px");
const actionResizer = findByDataset(panel.element, "column", "primary");
actionResizer.dispatch("pointerdown", { clientX: 200 });
window.dispatch("pointermove", { clientX: 0 });
assert.equal(grid.style.getPropertyValue("--nami-file-column-primary"), "96.000px",
  "dragging Action respects the same 6rem minimum as its default track");
window.dispatch("pointerup");
const renderedRow = findByDataset(panel.element, "nodeId", row.node_id);
assert.deepEqual(renderedRow.children.map((cell) => cell.dataset.fileColumn),
  ["selection", "name", "primary", "secondary", "size", "secondary", "notes"]);
const planCard = findByClass(panel.element, "nami-plan-review__plan");
const statusCard = findByClass(panel.element, "nami-plan-review__summary");
const footerMessage = findByClass(panel.element, "nami-plan-review__status");
assert.equal(footerMessage.hidden, false, "actionable warnings remain visible");
const statusActions = findByClass(panel.element, "nami-plan-review__actions");
const statusMeta = findByClass(panel.element, "nami-plan-review__status-meta");
assert.ok(statusActions.parentElement === statusCard, "actions live in the status card");
assert.ok(statusMeta.parentElement === statusCard, "facts and feedback live in the status card");
assert.equal(statusMeta.children.filter(value => value.tagName === "P").length, 2,
  "only facts and status remain beside Details");
const planDisclosure = findAction(panel.element, "toggle-execution-details");
const planDiagnostics = findByClass(panel.element, "nami-plan-review__diagnostics");
const planItemPane = findByClass(panel.element, "nami-plan-review__detail");
const cardProgress = findByClass(panel.element, "nami-plan-review__progress");
assert.ok(planDisclosure.parentElement === statusMeta, "disclosure shares the detailed status line");
assert.ok(planDiagnostics.parentElement === panel.element && !statusCard.contains(planDiagnostics),
  "Details spans the central cards as a Plan-root sibling");
assert.ok(cardProgress.parentElement === statusCard, "progress remains in the central status card");
planDisclosure.dispatch("click");
assert.equal(planDiagnostics.hidden, false, "Plan exposes the shared Details area");
assert.equal(findByClass(planItemPane, "nami-plan-review__detail-status").textContent,
  "Highlight an item to see its details.", "unfocused Plan has an item placeholder");
review.summary = { ...summary, highlight_focus_node_id: row.node_id, highlight_revision: 1 };
panel.render(task);
assert.ok(findText(planItemPane, "Planned action"), "focused Plan row reveals planned facts");
row.highlighted = true;
review.stagedRevision = review.window.highlight_revision = 2;
review.summary = {...review.summary, highlighted_count:2, highlight_revision:2};
panel.render(task);
const scopedCheckbox = findByClass(panel.element, "nami-plan-review__rows").children
  .find(value => value.dataset.nodeId === row.node_id).querySelector(".nami-checkbox");
assert.equal(scopedCheckbox.ariaLabel, "Select highlighted operations only");
review.summary = {...review.summary, highlighted_count:1, highlight_revision:3};
panel.render(task);
assert.equal(scopedCheckbox.ariaLabel, `Select ${row.display}`, "singleton scope restores the row label");
review.stagedRevision = null;
row.highlighted = false;
assert.ok(findText(planItemPane, hostile.replace("\u202e", "⟦U+202E⟧")));
assert.ok(findText(planItemPane, "Dependencies"));
assert.ok(findText(planItemPane, "1 of 2 selected"));
assert.ok(findText(planItemPane, "Operations"));
assert.ok(findText(findByClass(panel.element, "nami-plan-review__plan-breakdown"), "Copy 100"));
assert.ok(findText(findByClass(panel.element, "nami-plan-review__global-status"), wording(review.message)));
row.mtime_ns = "0";
panel.render(task);
assert.ok(findText(planItemPane, "Modified"));
assert.ok(findText(planItemPane, "1970-01-01 00:00"));
row.mtime_ns = null;
panel.render(task);
assert.ok(!findText(planItemPane, "Modified"), "missing time has no invented detail");
planDisclosure.dispatch("click");
assert.equal(planDiagnostics.hidden, true);
review.summary = summary;
panel.render(task);
assert.equal(planDiagnostics.hidden, true, "highlight updates do not reopen a collapsed card");
assertSameNode(findAction(panel.element, "plan-again"), planAgainButton);
assertSameNode(planAgainButton.children[0], planAgainIcon, "normal Plan again keeps its icon");
assert.equal(planAgainButton.children.length, 1);
assert.equal(planAgainButton.textContent, "");
assert.equal(planAgainButton.ariaLabel, "Plan again");
assert.equal(planAgainButton.title, "Plan again");
task.snapshot.sessionState = "active";
panel.render(task);
assert.equal(planAgainButton.hidden, false, "a ready Plan retains Plan again before execution");
task.snapshot.sessionState = "completed";
review.pending = "plan-again";
task.attempts.start.form = { attempt: { recovery: fakeRecoveryHandle({ canCheck: true, message: cause("outcome_checking") }) } };
panel.render(task);
assertSameNode(planAgainButton.children[0], planAgainIcon, "Check outcome keeps the same icon");
assert.equal(planAgainButton.children.length, 1);
assert.equal(planAgainButton.textContent, "");
assert.equal(planAgainButton.ariaLabel, "Check outcome");
assert.equal(planAgainButton.title, "Check outcome");
review.pending = null;
task.attempts.start.form = null;
panel.render(task);
assertSameNode(planAgainButton.children[0], planAgainIcon, "settled Plan again keeps the same icon");
assert.equal(planAgainButton.children.length, 1);
assert.equal(planAgainButton.textContent, "");
assert.equal(planAgainButton.ariaLabel, "Plan again");
assert.equal(planAgainButton.title, "Plan again");
{
  // Edit setup shows only where the host offers a draft, with or without a
  // plan, and the page's own withholding only disables it (M2-B9a).
  const edit = findAction(panel.element, "edit-setup");
  assert.deepEqual([edit.hidden, edit.ariaLabel, edit.title, edit.textContent], [true, "Edit setup", "Edit setup", ""]);
  task.attempts.start.form = { attempt: null, setup: { can_edit: true } };
  panel.render(task);
  assert.deepEqual([edit.hidden, edit.disabled], [false, true]);
  edit.dispatch("click");
  panel.render(task, { canEditSetup: true });
  assert.deepEqual([edit.hidden, edit.disabled], [false, false]);
  const sent = calls.length;
  edit.dispatch("click");
  assert.deepEqual(calls.slice(sent - 1).filter(([name]) => name === "onEditSetup"), [["onEditSetup", task, edit]]);
  review.pending = "view";
  panel.render(task, { canEditSetup: true });
  assert.equal(edit.disabled, true);
  review.pending = null;
  task.snapshot.sessionState = "active";
  panel.render(task, { canEditSetup: true });
  assert.equal(edit.hidden, true, "a started session ends the offer before the next Setup read");
  task.snapshot.sessionState = "completed";
  const withoutPlan = createPlanReviewPanel(callbacks);
  withoutPlan.render(taskWith(task, { review: null, sessionState: "canceled" }), { canEditSetup: true });
  const offered = findAction(withoutPlan.element, "edit-setup");
  assert.deepEqual([offered.hidden, offered.disabled], [false, false], "planning stopped before a plan keeps it");
  task.attempts.start.form = null;
  panel.render(task);
  assert.equal(edit.hidden, true);
}
const executionRecovery = { state: "fixed-unknown", canCheck: false, checking: false,
  message: cause("outcome_invalid_result"), check: () => Promise.resolve(null) };
const recoveryPanel = createPlanReviewPanel(callbacks);
const recoveryFooter = findByClass(recoveryPanel.element, "nami-plan-review__status");
task.attempts.executionAttempt = { state: "uncertain", recovery: executionRecovery };
review.pending = "outcome";
review.message = cause("plan_failed_review");
recoveryPanel.render(task);
assert.equal(findAction(recoveryPanel.element, "plan-again").hidden, true,
  "unsettled execution admission cannot expose Plan again");
assert.ok(findText(recoveryFooter, wording(executionRecovery.message)),
  "uncertain Execute shows its own recovery guidance");
assert.equal(findText(recoveryFooter, wording(review.message)), false);
assert.equal(findAction(recoveryPanel.element, "execute").disabled, true);
const reconstructedReview = { ...review, window: { ...review.window } };
task.review.review = reconstructedReview;
recoveryPanel.render(task);
assert.ok(findText(recoveryFooter, wording(executionRecovery.message)),
  "review reconstruction retains the execution owner guidance");
assert.equal(findAction(recoveryPanel.element, "execute").disabled, true);
recoveryPanel.dispose();
task.review.review = review;
task.attempts.executionAttempt = null;
review.pending = null;
review.message = null;
panel.render(task);
assert.equal(footerMessage.hidden, false, "idle status keeps review guidance visible");
assert.equal(footerMessage.textContent, "Review the selected changes before executing.");
review.message = cause("view_pending");
panel.render(task);
assert.equal(footerMessage.hidden, false, "in-flight feedback remains visible");
panel.render(task);
assert.ok(findByDataset(panel.element, "nodeId", row.node_id) === renderedRow,
  "unchanged review rendering preserves row controls and focus");
review.pending = "view";
panel.render(task);
assert.ok(findByDataset(panel.element, "nodeId", row.node_id) === renderedRow,
  "pending control disable does not rebuild the row window");
assert.equal(findByClass(renderedRow, "nami-checkbox").disabled, true);
assert.ok(findByClass(panel.element, "nami-plan-review__plan") === planCard,
  "pending rendering preserves the Plan card identity");
assert.ok(findByClass(panel.element, "nami-plan-review__summary") === statusCard,
  "pending rendering preserves the status card identity");
review.pending = null;
panel.render(task);
assert.ok(findByDataset(panel.element, "nodeId", row.node_id) === renderedRow,
  "settled rendering preserves the row identity");
assert.equal(findByClass(renderedRow, "nami-checkbox").disabled, false);
document.defaultView.flushAnimationFrame();
assert.equal(renderedRow.dataset.folder, "false", "operation groups remain non-folder rows");
assert.ok(findText(renderedRow, hostile.replace("\u202e", "⟦U+202E⟧")));
assert.equal(findText(renderedRow, "Risk: none"), false);
assert.equal(findText(renderedRow, "deps"), false);
const renderedNotice = findByDataset(panel.element, "nodeId", notice.node_id);
assert.equal(renderedNotice.dataset.folder, "false");
assert.ok(findText(renderedNotice, hostile), "notice context renders as inert text");
assert.ok(findText(renderedNotice, "Partial size: overflow"), "overflow note remains visible");
assert.ok(findText(renderedNotice, "Risk: irreversible"));
assert.ok(findText(renderedNotice, "Unsupported item"), "notices do not hide blockers");
assert.deepEqual(["nami-plan-row__checksum", "nami-file-row__size", "nami-plan-row__modified"]
  .map((name) => findByClass(renderedNotice, name).textContent), ["", "", ""],
  "a notice is not an item, so its item cells stay blank");
assert.equal(findByClass(renderedRow, "nami-plan-row__checksum").textContent, "—",
  "a planned row has no checksum before execution evidence");
const groupDisclosure = findByClass(renderedRow, "nami-file-row__disclosure");
groupDisclosure.dispatch("click");
assert.deepEqual(calls.at(-1).slice(0, 2), ["onViewChange", review]);
assert.deepEqual(calls.at(-1)[2], {
  collapseNodeId: row.node_id,
  collapsed: true,
});

const planRows = findByClass(panel.element, "nami-plan-review__rows");
renderedRow.dispatch("click", { shiftKey: true });
assert.deepEqual(calls.at(-1), ["onHighlight", review, "extend", row.node_id, false, undefined, row.visible_index, row.node_id]);
assertSameNode(document.activeElement, planRows, "a row click focuses the tree root");
assert.equal(planRows.getAttribute("aria-activedescendant"), renderedRow.id);
assert.equal(renderedRow.dataset.active, "true", "the clicked row is the active row");
renderedRow.dispatch("click", { ctrlKey: true });
assert.deepEqual(calls.at(-1), ["onHighlight", review, "toggle", row.node_id, false, undefined, row.visible_index, row.node_id]);
renderedRow.dispatch("click", { ctrlKey: true, shiftKey: true });
assert.deepEqual(calls.at(-1), ["onHighlight", review, "add-range", row.node_id, false, undefined, row.visible_index, row.node_id]);
planRows.dispatch("keydown", { key: "ArrowDown", shiftKey: true, target: planRows });
const rowBelow = review.window.rows.find((value) => value.visible_index === row.visible_index + 1);
assert.deepEqual(calls.at(-1), ["onHighlight", review, "extend", rowBelow.node_id, true,
  row.visible_index + 1, row.visible_index], "Shift+Down names the row below the active row");
planRows.dispatch("keydown", { key: "Escape", target: planRows });
assert.deepEqual(calls.at(-1), ["onHighlight", review, "clear", null]);
{
  // Only the active row's checkbox or pill is a Tab stop, through a repaint in
  // place and a replacement of the same rows.
  const planTabStops = () => walk(planRows).filter((node) => node.tagName === "INPUT" || node.tagName === "BUTTON")
    .map((node) => {
      let rowNode = node;
      while (rowNode.dataset.nodeId === undefined) rowNode = rowNode.parentElement;
      return [rowNode.dataset.nodeId, node.tabIndex];
    });
  const activeStops = () => planTabStops().map(([nodeId]) => [nodeId,
    findByDataset(planRows, "nodeId", nodeId).dataset.active === "true" ? 0 : -1]);
  assert.ok(planTabStops().filter(([, index]) => index === -1).length > 0, "other rows' controls are present");
  assert.deepEqual(planTabStops(), activeStops(), "only the active row's controls are Tab stops");
  review.pending = "view";
  panel.render(task);
  review.pending = null;
  panel.render(task);
  assert.deepEqual(planTabStops(), activeStops(), "a repaint in place keeps the Tab stops");
  review.window = { ...review.window };
  panel.render(task);
  assert.deepEqual(planTabStops(), activeStops(), "replaced rows keep the Tab stops on the active row");
  assert.equal(planTabStops().filter(([, index]) => index === 0).length > 0, true);
}

const retiredBox = findByClass(renderedRow, "nami-checkbox");
const beforeRetiredBox = calls.length;
retiredBox.dispatch("change");
assert.equal(calls.length, beforeRetiredBox, "a replaced checkbox no longer targets the review");
const checkbox = findByClass(findByDataset(planRows, "nodeId", row.node_id), "nami-checkbox");
checkbox.checked = false;
checkbox.dispatch("change");
assert.deepEqual(calls.at(-1), ["onSelect", review, row, false]);
{
  // Plain Space on the list clicks the active row's checkbox as a click on it
  // does: onSelect on a plain row, onHighlightedSelect on a highlighted one.
  const activeCheckbox = () => findByClass(findByDataset(planRows, "nodeId", row.node_id), "nami-checkbox");
  // As HTMLElement.click() on a checkbox: it toggles and fires change.
  const nativeClick = (box) => { box.click = () => { box.checked = !box.checked; box.dispatch("change"); }; };
  const space = () => {
    let prevented = false;
    planRows.dispatch("keydown", { key: " ", target: planRows, preventDefault() { prevented = true; } });
    return prevented;
  };
  assert.equal(planRows.getAttribute("aria-activedescendant"), findByDataset(planRows, "nodeId", row.node_id).id);
  nativeClick(activeCheckbox());
  activeCheckbox().checked = false;
  assert.equal(space(), true, "Space on the list is the active row's");
  assert.deepEqual(calls.at(-1), ["onSelect", review, row, true], "Space selects the active row as its checkbox does");
  const plainWindow = review.window;
  review.summary = {...review.summary, highlight_revision:4};
  review.stagedRevision = review.summary.highlight_revision;
  review.window = { ...plainWindow, highlight_revision:review.stagedRevision, rows: plainWindow.rows.map((value) =>
    value.node_id === row.node_id ? { ...value, highlighted: true } : value) };
  panel.render(task);
  assert.equal(findByDataset(planRows, "nodeId", row.node_id).dataset.highlighted, "true");
  // A stale visual flag cannot redirect a range to a recursive folder change.
  findByDataset(planRows, "nodeId", row.node_id).dataset.highlighted = "false";
  nativeClick(activeCheckbox());
  activeCheckbox().checked = true;
  assert.equal(space(), true);
  assert.deepEqual(calls.at(-1), ["onHighlightedSelect", review, false],
    "Space on a highlighted row selects the highlighted set as its checkbox does");
  review.stagedRevision = null;
  review.window = plainWindow;
  panel.render(task);
}

const scopeCheckbox = findByClass(panel.element, "nami-plan-review__scope-checkbox");
assert.ok(scopeCheckbox);
assert.equal(scopeCheckbox.indeterminate, true);
scopeCheckbox.checked = true;
scopeCheckbox.dispatch("change");
assert.deepEqual(calls.at(-1), ["onScopeSelect", review, true]);
{
  // A committed selection disables the row and scope checkboxes, and so does
  // an accepted execution while a failed refresh still shows the reviewing
  // summary (task_record.js selectionCommitted).
  const reviewing = review.summary;
  const selectionControls = () => [
    findByClass(findByDataset(panel.element, "nodeId", row.node_id), "nami-checkbox").disabled, scopeCheckbox.disabled];
  review.summary = { ...reviewing, selection_state: "committed" };
  panel.render(task);
  assert.deepEqual(selectionControls(), [true, true], "a committed selection offers no selection control");
  assert.equal(findByClass(panel.element, "nami-plan-review__plan-diagnostics").hidden, false,
    "a direct commitment with no desktop session retains Plan diagnostics");
  review.summary = { ...reviewing, selection_state: "committing" };
  panel.render(task);
  assert.deepEqual(selectionControls(), [true, true], "a committing selection offers no selection control");
  review.summary = { ...reviewing, selection_state: "save_uncertain" };
  panel.render(task);
  assert.deepEqual(selectionControls(), [true, true]);
  assert.equal(executeButton.hidden, true);
  assert.ok(findText(panel.element, wording(cause("save_uncertain"))));
  review.summary = reviewing;
  panel.render(taskWith(task, { executionExists: true }));
  assert.deepEqual(selectionControls(), [true, true],
    "an accepted execution offers no selection control, whatever summary is shown");
  // An open Execute attempt holds the rows even on a review read again with
  // no pending action (review_commands.js builds a fresh review on a forced Plan read).
  assert.equal(review.pending, null);
  panel.render(taskWith(task, { executionAttempt: { state: "uncertain",
    recovery: { state: "fixed-unknown", canCheck: false, checking: false, message: cause("outcome_unconfirmed") } } }));
  assert.equal(selectionControls()[0], true, "an open Execute attempt offers no row selection");
  const reviewControls = () => [selectionControls()[1], findAction(panel.element, "plan-search").disabled,
    findAction(panel.element, "filter-menu").ariaDisabled === "true", findByDataset(panel.element, "sortColumn", "filename").disabled,
    findAction(panel.element, "go-current-operation").disabled];
  assert.deepEqual(reviewControls(), [true, true, true, true, true],
    "an open Execute attempt holds scope, search, filters, sort and Go to current like a pending action");
  panel.render(task);
  assert.deepEqual(reviewControls(), [false, false, false, false, false]);
  assert.deepEqual(selectionControls(), [false, false]);
}

const sizeSort = findByDataset(panel.element, "sortColumn", "size");
const nameSort = findByDataset(panel.element, "sortColumn", "filename");
assert.ok(sizeSort && nameSort);
sizeSort.dispatch("click");
assert.deepEqual(calls.at(-1), ["onViewChange", review,
  { sortColumn: "size", sortDirection: "ascending" }]);
review.summary = { ...review.summary, sort_column: "size", sort_direction: "ascending" };
panel.render(task);
sizeSort.dispatch("click");
assert.deepEqual(calls.at(-1), ["onViewChange", review,
  { sortColumn: "size", sortDirection: "descending" }]);
review.summary = { ...review.summary, sort_direction: "descending" };
panel.render(task);
nameSort.dispatch("click");
assert.deepEqual(calls.at(-1), ["onViewChange", review,
  { sortColumn: "filename", sortDirection: "ascending" }]);
review.summary = { ...review.summary, sort_column: "filename", sort_direction: "ascending" };
panel.render(task);
nameSort.dispatch("click");
review.summary = { ...review.summary, sort_direction: "descending" };
panel.render(task);
nameSort.dispatch("click");
assert.deepEqual(calls.at(-1), ["onViewChange", review,
  { sortColumn: "path", sortDirection: "ascending" }]);

const filterTrigger = findAction(panel.element, "filter-menu");
const filterPopup = findByClass(panel.element, "nami-filter-menu__popup");
const filterItem = (key) => findByDataset(filterPopup, "filter", key);
const allFilter = filterItem("all");
assert.equal(allFilter.ariaChecked, "true");
assert.equal(allFilter.ariaLabel, "All 180");
assert.equal(filterItem("copy").ariaLabel, "Copy 100");
assert.equal(filterItem("mkdir").ariaLabel, "Create folder 0");
assert.equal(filterTrigger.children[3].textContent, "180/180");
assert.equal(filterTrigger.children[2].textContent, "Filters ·");
assert.equal(filterTrigger.ariaLabel, "Filters 180 of 180 items");
assert.ok(filterTrigger.children[0].classList.contains("nami-icon--filter"));
assert.ok(filterTrigger.children[1].classList.contains("nami-icon--filter-filled"));
assert.ok(filterTrigger.children[4].classList.contains("nami-icon--chevron-down"));
assert.ok(filterTrigger.children[5].classList.contains("nami-icon--chevron-down-filled"));
// Shown trigger icons as [filter, chevron] glyph names.
const triggerGlyphs = ["filter", "filter-filled", "chevron-down", "chevron-down-filled"].map((name) => `nami-icon--${name}`);
const triggerIcons = () => [0, 1, 4, 5].filter((index) => !filterTrigger.children[index].hidden)
  .map((index) => triggerGlyphs.find((name) => filterTrigger.children[index].classList.contains(name)));
assert.deepEqual(triggerIcons(), ["nami-icon--filter", "nami-icon--chevron-down"], "a neutral trigger shows Regular icons");
assert.equal(filterTrigger.dataset.active, "false");
assert.equal(filterPopup.children.length, 15);
const beforeOpen = calls.length;
filterTrigger.dispatch("click");
assert.equal(filterPopup.hidden, false);
assert.equal(calls.length, beforeOpen, "opening the menu never filters");
for (const key of ["copy", "mkdir", "move", "rename", "update", "move_update", "trash", "delete",
  "error", "unsupported", "blocked", "noop", "notice"]) {
  const item = filterItem(key);
  item.focus();
  item.dispatch("click");
  assert.deepEqual(calls.at(-1)[2].filters, new Set([...review.summary.filters, key]));
  review.pending = "view";
  panel.render(task);
  assert.equal(filterPopup.hidden, false, "pending renders retain the popup");
  assertSameNode(document.activeElement, item, "pending retains category focus");
  const beforePendingClick = calls.length;
  item.dispatch("click");
  assert.equal(calls.length, beforePendingClick, "pending selection cannot enqueue a request");
  review.pending = null;
  review.summary = { ...review.summary, filters: [...review.summary.filters, key] };
  panel.render(task);
  assert.equal(filterPopup.hidden, false);
  assert.equal(item.ariaChecked, "true");
  assertSameNode(document.activeElement, item, "settlement retains category focus");
}
assert.equal(filterTrigger.children[3].textContent, "180/180", "category count never replaces item count");
assert.equal(filterTrigger.dataset.active, "true");
assert.deepEqual(triggerIcons(), ["nami-icon--filter-filled", "nami-icon--chevron-down-filled"],
  "an active trigger is accented and shows Filled icons");
review.pending = "view";
panel.render(task);
assert.deepEqual(triggerIcons(), ["nami-icon--filter-filled", "nami-icon--chevron-down-filled"],
  "a pending request keeps the active trigger's Filled icons");
review.pending = null;
panel.render(task);
filterItem("copy").dispatch("click");
assert.deepEqual(calls.at(-1)[2].filters, new Set(review.summary.filters.filter((key) => key !== "copy")));
allFilter.dispatch("click");
assert.deepEqual(calls.at(-1)[2].filters, new Set());
assert.equal(filterPopup.hidden, false, "All also keeps the menu open");
review.summary = { ...summary, search_query: "literal search", filters: [] };
panel.render(task);
assert.equal(filterTrigger.children[3].textContent, "180/180", "the accepted summary owns item count");
filterPopup.dispatch("keydown", { key: "End" });
assertSameNode(document.activeElement, filterItem("recall"));
filterPopup.dispatch("keydown", { key: "Home" });
assertSameNode(document.activeElement, allFilter);
filterPopup.dispatch("keydown", { key: "ArrowUp" });
assertSameNode(document.activeElement, filterItem("recall"));
review.pending = "view";
panel.render(task);
assert.equal(filterTrigger.ariaDisabled, "true");
assert.equal(filterTrigger.disabled, false, "pending trigger remains a valid Escape focus target");
filterPopup.dispatch("keydown", { key: "Escape" });
assert.equal(filterPopup.hidden, true);
assertSameNode(document.activeElement, filterTrigger, "Escape returns trigger focus");
review.pending = null;
panel.render(task);
filterTrigger.dispatch("keydown", { key: "ArrowUp" });
assertSameNode(document.activeElement, filterItem("recall"));
document.dispatch("pointerdown", { target: panel.element });
assert.equal(filterPopup.hidden, true);
filterTrigger.dispatch("click");
filterTrigger.parentElement.dispatch("focusout", { relatedTarget: panel.element });
assert.equal(filterPopup.hidden, true);
filterTrigger.dispatch("click");
document.dispatch("scroll", { target: filterPopup });
assert.equal(filterPopup.hidden, false, "menu scrolling stays usable");
document.dispatch("scroll", { target: panel.element });
assert.equal(filterPopup.hidden, true, "outside scrolling dismisses");
filterTrigger.dispatch("click");
const beforeResize = document.activeElement;
document.defaultView.dispatch("resize");
assert.equal(filterPopup.hidden, false, "resizing places it again");
assertSameNode(document.activeElement, beforeResize, "and keeps its focus");
document.dispatch("scroll", { target: findByClass(panel.element, "nami-plan-review__list") });
assert.equal(filterPopup.hidden, false, "a list that scrolls beside the trigger leaves it open");
document.defaultView.dispatch("blur");
assert.equal(filterPopup.hidden, true);
filterTrigger.dispatch("click");
document.hidden = true;
document.dispatch("visibilitychange");
assert.equal(filterPopup.hidden, true);
document.hidden = false;
filterTrigger.dispatch("click");
panel.dispose();
assert.equal(filterPopup.hidden, true);
assert.equal(document.listeners.get("pointerdown").length, 0,
  "disposed panels leave no document pointer listener, the table's interrupt listener included");
assert.equal(document.defaultView.listeners.get("blur").length, 0);
panel.render(task);
filterTrigger.dispatch("click");
panel.render(taskWith(task, { taskId: "another-task" }));
assert.equal(filterPopup.hidden, true, "context replacement closes the menu");
panel.render(task);
review.summary = summary;
panel.render(task);
assert.equal(
  calls.filter(([name]) => name === "onScopeSelect").length,
  1,
  "filter navigation does not imply scoped selection",
);

const search = findAction(panel.element, "plan-search");
review.pending = "view";
panel.render(task);
assert.equal(search.disabled, false, "a pending view refresh keeps search editable");
review.pending = null;
panel.render(task);
search.value = hostile;
search.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 175));
assert.deepEqual(calls.at(-1), ["onViewChange", review, { searchQuery: hostile }]);
search.value = "immediate";
search.dispatch("input");
search.dispatch("keydown", { key: "Enter" });
assert.deepEqual(calls.at(-1), ["onViewChange", review, { searchQuery: "immediate" }]);
const immediateCount = calls.length;
findAction(panel.element, "plan-search-submit").dispatch("click");
search.dispatch("keydown", { key: "Enter" });
assert.equal(calls.length, immediateCount, "manual search uses one shared repeat guard");
await new Promise((resolve) => setTimeout(resolve, 175));
assert.equal(calls.length, immediateCount, "manual search cancels the trailing input timer");
const clearSearch = findAction(panel.element, "plan-search-clear");
search.value = "clear this";
search.dispatch("input");
assert.equal(clearSearch.hidden, false);
clearSearch.dispatch("click");
assert.equal(search.value, "");
assert.ok(document.activeElement === search, "clearing search returns focus to its input");
assert.equal(clearSearch.hidden, true);
assert.deepEqual(calls.at(-1), ["onViewChange", review, { searchQuery: "" }]);
// The shared review toolbar (review_toolbar.js; Inventory's probe checks the same rules).
const filterGroup = findByClass(panel.element, "nami-plan-review__filters");
assert.equal(filterGroup.attributes.get("role"), "group", "the filter group exposes its label");
assert.equal(filterGroup.ariaLabel, "Filters");
const beforeTyping = calls.length;
search.value = "typed";
search.dispatch("input");
search.value = "typed more";
search.dispatch("input");
assert.equal(calls.length, beforeTyping, "typing waits for the debounce");
await new Promise((resolve) => setTimeout(resolve, 175));
assert.deepEqual(calls.slice(beforeTyping), [["onViewChange", review, { searchQuery: "typed more" }]],
  "a typing burst searches once");
review.pending = "view"; // review_commands.js holds the view read for the sent query
document.activeElement = null;
panel.render(task);
assert.equal(search.value, "typed more", "an unconfirmed draft survives a background render");
review.pending = null;
review.summary = { ...review.summary, search_query: "typed more" };
panel.render(task);
review.summary = summary;
panel.render(task);
assert.equal(search.value, summary.search_query, "a confirmed draft follows later server queries");
const viewCalls = (from) => calls.slice(from).filter(([name]) => name === "onViewChange");
// A conflict returns the server's query; the field shows it once nothing waits.
let beforeDraft = calls.length;
search.value = "conflicted";
search.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 175));
review.pending = "view";
panel.render(task);
review.pending = null;
review.summary = { ...summary, search_query: "restored" };
panel.render(task);
assert.equal(search.value, "restored", "a conflict restores the server query");
assert.equal(viewCalls(beforeDraft).length, 1);
// A search queued behind a view read keeps the typed text until it is read.
search.value = "older";
search.dispatch("input");
await new Promise((resolve) => setTimeout(resolve, 175));
review.pending = "view";
panel.render(task);
search.value = "newer";
search.dispatch("input");
search.dispatch("keydown", { key: "Enter" });
review.queuedSearchQuery = "newer"; // review_commands.js queues it behind the read
review.pending = null;
review.summary = { ...summary, search_query: "older" };
panel.render(task);
assert.equal(search.value, "newer", "a queued search keeps the typed text");
review.queuedSearchQuery = null;
review.summary = { ...summary, search_query: "newer" };
panel.render(task);
review.summary = summary;
panel.render(task);
assert.equal(search.value, summary.search_query);
// A same-task review replacement keeps the draft and sends it once to the new review.
beforeDraft = calls.length;
search.value = "originating plan query";
search.dispatch("input");
panel.suspend();
await new Promise((resolve) => setTimeout(resolve, 175));
assert.deepEqual(viewCalls(beforeDraft), [], "a hidden Plan retains its draft without submitting it");
panel.render(task);
await new Promise((resolve) => setTimeout(resolve, 10));
assert.deepEqual(viewCalls(beforeDraft), [], "only the visible read sends the unsent draft");
assert.equal(review.queuedSearchQuery, "originating plan query");
assert.equal(search.value, review.queuedSearchQuery);
review.queuedSearchQuery = null;
review.summary = {...summary, search_query:"originating plan query"};
panel.render(task);
review.summary = summary;
panel.render(task);
beforeDraft = calls.length;
search.value = "carried";
search.dispatch("input");
filterTrigger.dispatch("click");
const replacement = { ...review, summary: { ...summary } };
task.review.review = replacement;
panel.render(task);
assert.equal(filterPopup.hidden, true, "a same-task review replacement closes the menu");
assert.equal(search.value, "carried", "a same-task review replacement keeps typed text");
await new Promise((resolve) => setTimeout(resolve, 175));
assert.deepEqual(viewCalls(beforeDraft), [["onViewChange", replacement, { searchQuery: "carried" }]],
  "typed text goes once to the replacing review");
replacement.summary = { ...summary, search_query: "carried" };
panel.render(task);
task.review.review = review;
panel.render(task);
assert.equal(search.value, summary.search_query);
// Another task never receives this draft. The original review keeps it until return.
beforeDraft = calls.length;
search.value = "dropped";
search.dispatch("input");
panel.render(taskWith(task, { taskId: "another-task" }));
assert.equal(search.value, summary.search_query, "another task resets typed text");
panel.render(task);
await new Promise((resolve) => setTimeout(resolve, 175));
assert.deepEqual(viewCalls(beforeDraft), [], "the toolbar cannot submit a hidden draft");
assert.equal(review.queuedSearchQuery, "dropped");
review.queuedSearchQuery = null;
// A debounce that fires while search is refused waits, then sends once admitted.
beforeDraft = calls.length;
search.value = "deferred";
search.dispatch("input");
review.pending = "pause";
panel.render(task);
await new Promise((resolve) => setTimeout(resolve, 175));
assert.deepEqual(viewCalls(beforeDraft), [], "a refused search waits");
panel.render(task);
assert.equal(search.value, "deferred", "a waiting search keeps its typed text");
review.pending = null;
panel.render(task);
await new Promise((resolve) => setTimeout(resolve, 10));
assert.deepEqual(viewCalls(beforeDraft), [["onViewChange", review, { searchQuery: "deferred" }]],
  "a deferred search is sent once search is admitted");
panel.render(task);
await new Promise((resolve) => setTimeout(resolve, 175));
assert.equal(viewCalls(beforeDraft).length, 1, "a deferred search is sent once");
review.summary = { ...summary, search_query: "deferred" };
panel.render(task);
review.summary = summary;
panel.render(task);
assert.equal(search.value, summary.search_query);
// Dispose retains the draft for the return read.
beforeDraft = calls.length;
search.value = "abandoned";
search.dispatch("input");
review.pending = "pause";
panel.render(task);
await new Promise((resolve) => setTimeout(resolve, 175));
panel.dispose();
review.pending = null;
panel.render(task);
await new Promise((resolve) => setTimeout(resolve, 10));
assert.deepEqual(viewCalls(beforeDraft), [], "dispose cancels the typing timer");
assert.equal(search.value, "abandoned");
review.queuedSearchQuery = null;
// Clear searches at once, outside the submit repeat guard.
const realNow = performance.now;
const frozenNow = Math.floor(realNow.call(performance)); // whole ms: exact arithmetic
let clock = frozenNow;
performance.now = () => clock;
beforeDraft = calls.length;
search.value = "guarded";
search.dispatch("keydown", { key: "Enter" });
clearSearch.dispatch("click");
search.dispatch("keydown", { key: "Enter" });
assert.deepEqual(viewCalls(beforeDraft).map(([, , change]) => change.searchQuery), ["guarded", ""],
  "Clear is not throttled; a repeat submit is");
clock = frozenNow + 150;
search.dispatch("keydown", { key: "Enter" });
assert.equal(viewCalls(beforeDraft).length, 3, "the repeat guard lasts 150 ms");
performance.now = realNow;
panel.render(task);
assert.equal(search.value, summary.search_query);
// Each control is unavailable exactly while its command would refuse the request;
// a Plan control request holds the review request slot.
for (const [state, change, searchRefused, filtersRefused] of [
  ["control request", { pending: "pause" }, true, true], ["outcome", { pending: "outcome" }, true, true],
  ["loading", { reviewLoading: true }, false, true], ["view read", { pending: "view" }, false, true],
]) {
  review.pending = change.pending ?? null;
  panel.render(taskWith(task, { reviewLoading: change.reviewLoading === true }));
  for (const action of ["plan-search", "plan-search-submit", "plan-search-clear"]) {
    assert.equal(findAction(panel.element, action).disabled, searchRefused, `${state} sets ${action}`);
  }
  assert.equal(filterTrigger.ariaDisabled, String(filtersRefused), `${state} filters`);
}
review.pending = null;
panel.render(task);
assert.equal(search.disabled, false);
assert.equal(filterTrigger.ariaDisabled, "false");

assert.ok(
  findByDataset(panel.element, "action", "destructive-confirmation") === null,
  "the stale persistent acknowledgment control is absent",
);
const firstExecuteButton = findAction(panel.element, "execute");
firstExecuteButton.dispatch("click");
assert.ok(calls.at(-1)[0] === "onExecute" && calls.at(-1)[1] === review
  && calls.at(-1)[2] === firstExecuteButton, "Execute preserves review and invoker identity");

panel.render(task, { canPlanAgain: false });
assert.equal(findAction(panel.element, "plan-again").disabled, true);

review.summary = {
  ...summary,
  request_id: "5".repeat(32),
  selection_revision: 1,
  destructive_operation_count: 2,
  destructive_operation_counts: { update: 1, move_update: 0, trash: 0, delete: 1 },
  irreversible_operation_count: 2,
};
panel.render(task);
const secondExecuteButton = findAction(panel.element, "execute");
secondExecuteButton.dispatch("click");
assert.ok(calls.at(-1)[0] === "onExecute" && calls.at(-1)[1] === review
  && calls.at(-1)[2] === secondExecuteButton,
"later Execute preserves review and invoker identity");
assert.ok(findByDataset(panel.element, "action", "destructive-confirmation") === null, "the destructive acknowledgment control remains absent");

// The execution section below runs the Plan as executing; the table checks
// after it drop the accepted execution, so its rows stay selectable.
const beforeExecution = { executionSessionId: task.snapshot.executionSessionId, reviewSessionId: task.review.reviewSessionId };
taskAssign(task, { sessionKind: "sync-execution", sessionState: "active", executionExists: true });
withControl(task, "running");
panel.render(task);
assert.equal(planAgainButton.hidden, true, "active execution cannot expose Plan again");
const beforeHiddenPlanAgain = calls.length;
planAgainButton.dispatch("click");
assert.equal(calls.length, beforeHiddenPlanAgain);
const pauseToggle = findAction(panel.element, "pause");
assert.ok(pauseToggle.classList.contains("nami-button--secondary"));
assert.equal(findByClass(pauseToggle, "nami-icon--pause").hidden, false);
assert.equal(findByClass(pauseToggle, "nami-icon--play-filled").hidden, true);
assert.equal(pauseToggle.textContent, "");
assert.equal(pauseToggle.ariaLabel, "Pause execution");
assert.equal(pauseToggle.title, "Pause execution");
pauseToggle.dispatch("click");
assert.deepEqual(calls.at(-1), ["onControl", review, "pause"]);
withControl(task, "pausing");
panel.render(task);
assert.equal(findAction(panel.element, "pause").disabled, true);
assert.equal(findByDataset(panel.element, "action", "resume"), null);
assert.equal(findAction(panel.element, "cancel").disabled, false);
withControl(task, "paused");
panel.render(task);
assert.equal(statusCard.dataset.status, "paused", "paused execution headline uses the attention color");
assertSameNode(findAction(panel.element, "resume"), pauseToggle,
  "authoritative pause retains the toggle and its focus identity");
assert.ok(pauseToggle.classList.contains("nami-button--primary"));
assert.equal(pauseToggle.textContent, "");
assert.equal(pauseToggle.ariaLabel, "Resume execution");
assert.equal(pauseToggle.title, "Resume execution");
assert.equal(findByClass(pauseToggle, "nami-icon--play-filled").hidden, false);
assert.equal(findByClass(pauseToggle, "nami-icon--pause").hidden, true);
findAction(panel.element, "resume").dispatch("click");
assert.deepEqual(calls.at(-1), ["onControl", review, "resume"]);
withControl(task, "pending");
panel.render(task);
assert.equal(findAction(panel.element, "pause").disabled, true);
assert.equal(findByDataset(panel.element, "action", "resume"), null);
assert.equal(findAction(panel.element, "cancel").disabled, false);
assert.doesNotMatch(statusCard.textContent, /paused/i, "a released run does not keep the stale paused label");
withControl(task, "held");
panel.render(task);
assertSameNode(findAction(panel.element, "resume"), pauseToggle, "a held run offers Resume");
assert.equal(pauseToggle.disabled, false);
assert.equal(findByClass(panel.element, "nami-plan-review__status-title").textContent,
  "Execution paused, not started", "a held run is distinct from a paused run with progress");
assert.ok(footerMessage.textContent.includes(
  "Execution was paused before it started. Resume when ready. To change its setup, select Cancel execution first."));
withControl(task, "running");
task.snapshot.snapshot.can_pause = false;
panel.render(task);
assert.equal(findAction(panel.element, "pause").disabled, true,
  "Pause follows the server capability, not the running label");
task.snapshot.snapshot.can_stop = false;
panel.render(task);
assert.equal(findAction(panel.element, "cancel").disabled, true, "Cancel follows can_stop");
withControl(task, "running");
panel.render(task);
const cancelButton = findAction(panel.element, "cancel");
const originalNow = performance.now;
const originalSetTimeout = globalThis.setTimeout;
const originalClearTimeout = globalThis.clearTimeout;
let controlNow = 0;
let cancelTimeout = null;
performance.now = () => controlNow;
globalThis.setTimeout = (callback, delay) => {
  assert.equal(delay, 5000);
  cancelTimeout = callback;
  return callback;
};
globalThis.clearTimeout = (callback) => {
  if (cancelTimeout === callback) cancelTimeout = null;
};
const beforeArm = calls.length;
assert.ok(cancelButton.classList.contains("nami-button--secondary"));
assert.equal(findByClass(cancelButton, "nami-icon--stop").hidden, false);
assert.equal(findByClass(cancelButton, "nami-icon--stop-filled").hidden, true);
cancelButton.dispatch("click");
assert.equal(calls.length, beforeArm, "first Cancel click arms without a command");
assert.ok(cancelButton.classList.contains("nami-button--primary"));
assert.equal(findByClass(cancelButton, "nami-icon--stop-filled").hidden, false);
controlNow = 4999;
panel.render(task);
cancelButton.dispatch("click");
assert.deepEqual(calls.at(-1), ["onControl", review, "cancel"]);
assert.equal(cancelButton.ariaPressed, "false", "submission disarms immediately");
assert.equal(cancelTimeout, null);

cancelButton.dispatch("click");
const beforeExpiry = calls.length;
const rowsBeforeExpiry = findByClass(panel.element, "nami-plan-review__rows").children;
controlNow += 5000;
cancelTimeout();
assert.equal(cancelButton.ariaPressed, "false");
assert.equal(findByClass(panel.element, "nami-plan-review__rows").children, rowsBeforeExpiry,
  "expiry repaints only the Cancel button");
assert.equal(calls.length, beforeExpiry);
cancelButton.dispatch("click");
controlNow += 4999;
panel.render(task);
controlNow += 1;
cancelButton.dispatch("click");
assert.equal(calls.length, beforeExpiry,
  "ordinary renders do not extend the deadline, even when its timer is late");
assert.equal(cancelButton.ariaPressed, "true", "an expired click starts a fresh arm");
const taskIdBeforeArm = task.id;
task.id = "task-cancel-switch";
panel.render(task);
assert.equal(cancelButton.ariaPressed, "false", "switching tasks disarms");
task.id = taskIdBeforeArm;
panel.render(task);
cancelButton.dispatch("click");
const sessionBeforeArm = task.snapshot.sessionId;
task.snapshot.sessionId = "cancel-session-switch";
panel.render(task);
assert.equal(cancelButton.ariaPressed, "false", "switching sessions disarms");
task.snapshot.sessionId = sessionBeforeArm;
panel.render(task);
cancelButton.dispatch("click");
review.pending = "selection";
panel.render(task);
assert.equal(cancelButton.ariaPressed, "false", "unavailable controls disarm");
review.pending = null;
panel.render(task);
cancelButton.dispatch("click");
task.attempts.drain.drainUnavailable = true;
panel.render(task);
assert.equal(cancelButton.ariaPressed, "false", "a stopped drain disarms");
task.attempts.drain.drainUnavailable = false;
const disposalPanel = createPlanReviewPanel(callbacks, sharedDetailsState);
disposalPanel.render(task);
assert.equal(findAction(disposalPanel.element, "toggle-execution-details").ariaExpanded, String(sharedDetailsState.expanded));
const disclosureBeforeDispose = sharedDetailsState.expanded;
const disposalCancel = findAction(disposalPanel.element, "cancel");
disposalCancel.dispatch("click");
disposalPanel.dispose();
assert.equal(sharedDetailsState.expanded, disclosureBeforeDispose, "disposing a page never closes app-session Details");
assert.equal(disposalCancel.ariaPressed, "false", "leaving the panel disarms");
assert.equal(cancelTimeout, null);
panel.render(task);
performance.now = originalNow;
globalThis.setTimeout = originalSetTimeout;
globalThis.clearTimeout = originalClearTimeout;
document.defaultView.flushAnimationFrame();
task.attempts.drain.drainUnavailable = true;
panel.render(task);
for (const action of ["pause", "cancel"]) {
  assert.equal(findAction(panel.element, action).disabled, true,
    "a stopped task drain offers no execution controls");
}
task.attempts.drain.drainUnavailable = false;
taskAssign(task, beforeExecution);

const viewport = findByClass(panel.element, "nami-plan-review__list");
viewport.clientHeight = 2 * ROW_HEIGHT;
const interruptsBeforeOutsideInput = calls.filter(([name]) => name === "onNavigationInterrupt").length;
for (const name of ["pointerdown", "keydown"]) {
  document.dispatch(name, {target: document.createElement("button"), key: "ArrowDown"});
}
assert.equal(calls.filter(([name]) => name === "onNavigationInterrupt").length,
  interruptsBeforeOutsideInput + 2, "outside pointer and control keys retire navigation");
document.dispatch("pointerdown", {target: viewport});
assert.equal(calls.filter(([name]) => name === "onNavigationInterrupt").length,
  interruptsBeforeOutsideInput + 3, "the table's document capture retires navigation for input inside the table too");
document.dispatch("keydown", {target: planRows, key: "ArrowDown"});
assert.equal(calls.filter(([name]) => name === "onNavigationInterrupt").length,
  interruptsBeforeOutsideInput + 3, "the table's own Up/Down travel keeps navigation");
const savedFocusNode = review.summary.highlight_focus_node_id;
review.summary.highlight_focus_node_id = review.window.rows[0].node_id;
panel.render(task);
planRows.focus({ preventScroll: true });
document.focusScrollRoot = viewport;
viewport.scrollTop = ROW_HEIGHT * 400;
review.window = { ...review.window };
panel.render(task);
assert.equal(viewport.scrollTop, ROW_HEIGHT * 400, "replacing rows keeps focus without revealing its offscreen row");
const actualActiveRow = planRows.getAttribute("aria-activedescendant");
review.summary.highlight_focus_node_id = review.window.rows[1].node_id;
review.window = { ...review.window };
panel.render(task);
assertSameNode(document.activeElement, planRows, "the tree root keeps focus across row replacement");
assert.equal(planRows.getAttribute("aria-activedescendant"), actualActiveRow,
  "fresh reconciliation of a retired highlight cannot move the active row from a later pointer or checkbox");
review.summary.highlight_focus_node_id = review.window.rows[0].node_id;
review.window = { ...review.window };
review.keyboardRevealWindow = review.window;
panel.render(task);
assert.equal(viewport.scrollTop, review.window.rows[0].visible_index * ROW_HEIGHT,
  "an explicit keyboard response reveals even the same endpoint row");
assert.equal(review.keyboardRevealWindow, null, "keyboard reveal is consumed by its accepted window");
{
  // A focused row checkbox regains focus on the replacement row's checkbox.
  const nodeId = review.window.rows[0].node_id;
  const replacedRow = findByDataset(panel.element, "nodeId", nodeId);
  const replacedCheckbox = replacedRow.children[0].children[0];
  assert.equal(replacedCheckbox.disabled, false);
  replacedCheckbox.focus({ preventScroll: true });
  review.window = { ...review.window };
  panel.render(task);
  const replacementRow = findByDataset(panel.element, "nodeId", nodeId);
  assert.ok(replacementRow !== replacedRow && !planRows.contains(replacedRow), "the new window replaces the row");
  assertSameNode(document.activeElement, replacementRow.children[0].children[0],
    "a focused row checkbox regains focus after its row is replaced");
  const beforeDisable = viewport.scrollTop;
  review.pending = "selection";
  panel.render(task);
  assert.equal(replacementRow.children[0].children[0].disabled, true);
  assertSameNode(document.activeElement, planRows, "disabling an attached focused checkbox returns focus to its tree");
  assert.equal(viewport.scrollTop, beforeDisable, "disabled-control focus restoration preserves the viewport");
  review.pending = null;
  panel.render(task);
  assertSameNode(document.activeElement, replacementRow.children[0].children[0],
    "reenabling the active row returns focus to the checkbox a pending request disabled");
  review.pending = "selection";
  panel.render(task);
  assertSameNode(document.activeElement, planRows, "a second pending request again falls back to the tree");
  const elsewhere = document.createElement("button");
  elsewhere.focus({ preventScroll: true });
  document.dispatch("focusin", { target: elsewhere });
  planRows.focus({ preventScroll: true });
  review.pending = null;
  panel.render(task);
  assertSameNode(document.activeElement, planRows, "focus that moved on meanwhile is not reclaimed");
  findByDataset(panel.element, "nodeId", nodeId).children[0].children[0].focus({ preventScroll: true });
  review.pending = "selection";
  panel.render(task);
  assertSameNode(document.activeElement, planRows, "the checkbox's return is armed again");
  document.dispatch("pointerdown", { target: planRows });
  review.pending = null;
  panel.render(task);
  assertSameNode(document.activeElement, planRows, "a table interaction meanwhile cancels the checkbox's return");
  findByDataset(panel.element, "nodeId", nodeId).children[0].children[0].focus({ preventScroll: true });
  review.pending = "selection";
  panel.render(task);
  assertSameNode(document.activeElement, planRows, "the checkbox's return is armed before travel");
  review.summary.highlight_focus_node_id = review.window.rows[1].node_id;
  review.window = { ...review.window };
  review.keyboardRevealWindow = review.window;
  panel.render(task);
  assert.equal(findByDataset(panel.element, "nodeId", nodeId).dataset.active, undefined,
    "keyboard travel moved the active row off the disabled checkbox's row");
  review.pending = null;
  panel.render(task);
  assertSameNode(document.activeElement, planRows, "travel to another row cancels the checkbox's return");
  review.summary.highlight_focus_node_id = nodeId;
  review.window = { ...review.window };
  review.keyboardRevealWindow = review.window;
  panel.render(task);
  const focusedSort = findByDataset(panel.element, "sortColumn", "filename");
  focusedSort.focus({preventScroll: true});
  review.pending = "view";
  panel.render(task);
  assert.equal(focusedSort.disabled, true);
  assertSameNode(document.activeElement, planRows, "disabling the focused sort returns focus to its tree");
  review.pending = null;
  panel.render(task);
  const selectAll = findByClass(panel.element, "nami-plan-review__scope-checkbox");
  assert.equal(selectAll.disabled, false);
  selectAll.focus({preventScroll: true});
  const beforeSelectAll = viewport.scrollTop;
  review.pending = "selection";
  panel.render(task);
  assert.equal(selectAll.disabled, true);
  assertSameNode(document.activeElement, planRows, "disabling the focused select-all returns focus to its tree");
  assert.equal(viewport.scrollTop, beforeSelectAll, "the select-all fallback preserves the viewport");
  review.pending = null;
  panel.render(task);
  assertSameNode(document.activeElement, selectAll, "reenabling the select-all returns focus to it");
}
document.focusScrollRoot = null;
review.summary.highlight_focus_node_id = savedFocusNode;
viewport.clientHeight = (ROW_HEIGHT - 1) + ROW_HEIGHT;
viewport.scrollTop = ROW_HEIGHT * 10;
const coveredWindowCallCount = calls.filter(([name]) => name === "onWindow").length;
viewport.dispatch("scroll");
viewport.scrollTop = ROW_HEIGHT * 10 + 1;
viewport.dispatch("scroll");
assert.equal(document.defaultView.frames.length, 1, "rapid scrolls share one frame");
document.defaultView.flushAnimationFrame();
assert.equal(
  calls.filter(([name]) => name === "onWindow").length,
  coveredWindowCallCount,
  "a covered viewport does not refetch",
);

review.follow = { anchorIndex: 10, hasTarget: true, eligible: true, enabled: true };
panel.render(task);
for (const [action, label, title, glyph] of [
  ["go-current-operation", "Go to current operation", "Go to current operation", "navigation-location-target"],
  ["toggle-operation-follow", "Autoscroll", "Turn off autoscroll", "location-arrow"],
]) {
  const control = findAction(panel.element, action);
  assert.equal(control.textContent, "");
  assert.equal(control.ariaLabel, label);
  assert.equal(control.title, title);
  assert.ok(control.parentElement.classList.contains("nami-plan-review__floating-control"));
  assert.equal(control.hidden, false, "both show while autoscroll is on");
  assert.equal(control.classList.contains("nami-button--primary"), false, "Go, and Autoscroll while on, are neutral");
  assert.equal(findByClass(control, `nami-icon--${glyph}`).ariaHidden, "true");
}
const followToggle = () => findAction(panel.element, "toggle-operation-follow");
const followGlyph = () => [...followToggle().children].filter((icon) => !icon.hidden)
  .map((icon) => ["nami-icon--location-arrow", "nami-icon--location-arrow-filled"].find((name) => icon.classList.contains(name)));
assert.equal(followToggle().ariaPressed, "true");
assert.ok(followToggle().classList.contains("nami-button--secondary"));
assert.deepEqual(followGlyph(), ["nami-icon--location-arrow"], "neutral while on shows Regular artwork");
for (const reason of ["close", "loading", "view"]) {
  review.pending = reason === "view" ? "view" : null;
  panel.render(taskWith(task, { close:reason === "close" ? {state:"sending"} : null, reviewLoading:reason === "loading"}));
  const beforeBlocked = calls.filter(([name]) => name === "onNavigateCurrent").length;
  const control = findAction(panel.element, "go-current-operation");
  assert.equal(control.disabled, true);
  control.dispatch("click");
  assert.equal(calls.filter(([name]) => name === "onNavigateCurrent").length, beforeBlocked,
    `${reason} keeps current-operation navigation fenced`);
  assert.equal(followToggle().disabled, false, `${reason} never fences turning autoscroll off`);
}
review.pending = null;
panel.render(task);
assert.equal(findAction(panel.element, "go-current-operation").disabled, false);
followToggle().dispatch("click");
assert.deepEqual(calls.at(-1), ["onFollowOverride", review], "the toggle turns autoscroll off through the Follow override");
review.follow.enabled = false;
panel.render(task);
assert.deepEqual([followToggle().hidden, followToggle().ariaPressed, followToggle().title],
  [false, "false", "Turn on autoscroll"], "the toggle stays, offering to turn on");
assert.ok(followToggle().classList.contains("nami-button--primary"));
assert.equal(followToggle().classList.contains("nami-button--secondary"), false);
assert.deepEqual(followGlyph(), ["nami-icon--location-arrow-filled"], "accented while off shows Filled artwork");
followToggle().dispatch("click");
assert.deepEqual(calls.at(-1), ["onNavigateCurrent", review, true]);
review.pending = "view";
panel.render(task);
assert.equal(followToggle().disabled, true, "turning on is fenced like Go");
review.pending = null;
review.follow.eligible = false;
panel.render(task);
assert.deepEqual([followToggle().hidden, followToggle().disabled, followToggle().title],
  [false, true, "Autoscroll needs path order with no search or filters"]);
assert.deepEqual(followGlyph(), ["nami-icon--location-arrow-filled"], "a disabled toggle keeps its Filled artwork while off");
review.follow.eligible = true;
for (const interrupted of [false, true]) {
  review.follow.enabled = true;
  review.pending = "view";
  panel.render(task);
  followToggle().focus({ preventScroll: true });
  followToggle().dispatch("click");
  review.follow.enabled = false;
  panel.render(task);
  assert.equal(followToggle().disabled, true);
  assertSameNode(document.activeElement, planRows, "turning autoscroll off during a request lends focus to the tree");
  if (interrupted) planRows.dispatch("pointerdown", { target: planRows });
  review.pending = null;
  panel.render(task);
  assertSameNode(document.activeElement, interrupted ? planRows : followToggle(),
    interrupted ? "a table interaction meanwhile keeps focus in the tree" : "focus returns once the toggle is usable");
}
review.follow.enabled = true;
panel.render(task);
const overrideCount = calls.filter(([name]) => name === "onFollowOverride").length;
viewport.dispatch("wheel");
viewport.scrollTop = ROW_HEIGHT * 10 + 1;
viewport.dispatch("scroll");
document.defaultView.flushAnimationFrame();
assert.equal(
  calls.filter(([name]) => name === "onFollowOverride").length,
  overrideCount + 1,
  "the panel reports manual viewport bounds to the shared Follow decision",
);
assert.deepEqual(calls.findLast(([name]) => name === "onFollowOverride").slice(2), [10, 10]);

viewport.scrollTop = ROW_HEIGHT * 300;
viewport.dispatch("scroll");
viewport.scrollTop = ROW_HEIGHT * 400;
viewport.dispatch("scroll");
document.defaultView.flushAnimationFrame();
assert.deepEqual(calls.at(-1).slice(0, 3), ["onWindow", review, 368]);
const overlapsMovingViewport = calls.at(-1)[3];
assert.equal(overlapsMovingViewport({offset: 368, rows: Array(256)}), true);
assert.equal(overlapsMovingViewport({offset: 0, rows: Array(256)}), false);
const windowCallCount = calls.filter(([name]) => name === "onWindow").length;
const settleWindow = calls.at(-1)[4];
settleWindow?.();
viewport.dispatch("scroll");
document.defaultView.flushAnimationFrame();
assert.equal(
  calls.filter(([name]) => name === "onWindow").length,
  windowCallCount,
  "the same uncovered range is requested once",
);
viewport.clientHeight = (0) + ROW_HEIGHT;
panel.render(task);
document.defaultView.flushAnimationFrame();
viewport.clientHeight = (ROW_HEIGHT - 1) + ROW_HEIGHT;
panel.render(task);
document.defaultView.flushAnimationFrame();
assert.equal(calls.filter(([name]) => name === "onWindow").length, windowCallCount + 1,
  "a hidden-to-visible viewport retries its dropped offset");
const newerSettlement = calls.at(-1)[4];
settleWindow?.();
viewport.dispatch("scroll");
document.defaultView.flushAnimationFrame();
assert.equal(calls.filter(([name]) => name === "onWindow").length, windowCallCount + 1,
  "an old completion cannot clear the newer pending request");
newerSettlement?.("retired");
panel.render(task);
document.defaultView.flushAnimationFrame();
assert.equal(calls.filter(([name]) => name === "onWindow").length, windowCallCount + 2,
  "navigation retirement allows the same offset on visible re-entry");
viewport.clientHeight = (0) + ROW_HEIGHT;
calls.at(-1)[4]();
viewport.clientHeight = (ROW_HEIGHT - 1) + ROW_HEIGHT;
document.defaultView.flushAnimationFrame();
assert.equal(calls.filter(([name]) => name === "onWindow").length, windowCallCount + 3,
  "a zero-height settlement retries after restoration before the next frame");
viewport.scrollTop = ROW_HEIGHT * 10;
viewport.dispatch("scroll");
document.defaultView.flushAnimationFrame();
assert.deepEqual(calls.at(-2), ["onWindow", review, null]);
assert.equal(calls.at(-1)[2], 0, "reverse travel prefetches toward the beginning");

review.pending = "selection";
panel.render(task);
assert.equal(panel.element.dataset.pending, "selection");
assert.equal(findAction(panel.element, "pause").disabled, true);

task.snapshot.sessionId = "a".repeat(32);
task.attempts.executionControlAttempt = { sessionId: task.snapshot.sessionId,
  recovery: fakeRecoveryHandle({ canCheck: true }) };
review.pending = "pause";
panel.render(task);
const controlCheck = findAction(panel.element, "retry-outcome");
assert.ok(statusActions.contains(controlCheck), "control recovery stays in the top action row");
assert.equal(controlCheck.hidden, false);
assert.equal(controlCheck.disabled, false, "ordinary control Check is available while idle");
task.attempts.executionControlAttempt.recovery.checking = true;
panel.render(task);
assert.equal(controlCheck.disabled, true, "ordinary control Check is disabled while running");
task.attempts.executionControlAttempt.recovery.checking = false;
panel.render(task);
assert.equal(controlCheck.disabled, false, "ordinary control Check returns after observation");
// Plan's one outcome control is named by what retryReviewOutcome does first:
// a checkable control outcome, then a reload, then the review's own outcome.
// The status line names only that visible step.
const controlReload = findAction(panel.element, "plan-reload");
const outcomeShown = () => [controlCheck.hidden, controlReload.hidden].join();
const CHECK_MESSAGE = cause("outcome_unavailable");
const RELOAD_MESSAGE = cause("plan_detail_changed");
const namesOnly = (shown, hidden, label) => {
  const text = findByClass(panel.element, "nami-plan-review__status").textContent;
  assert.ok(text.includes(`Select ${shown}`) && !text.includes(`Select ${hidden}`), `${label}: ${text}`);
};
const [savedRecovery, savedRefresh, savedMessage] = [review.recovery, review.reload, review.message];
// app.js mirrors an ordinary control attempt's recovery into the review's.
review.recovery = task.attempts.executionControlAttempt.recovery = fakeRecoveryHandle({ canCheck: true, message: CHECK_MESSAGE });
review.message = null;
review.reload = {source:"detail", message: RELOAD_MESSAGE};
panel.render(task);
assert.equal(outcomeShown(), "false,true", "a checkable control outcome comes before the reload");
namesOnly("Check outcome", "Reload view", "a control outcome to check");
Object.assign(task.attempts.executionControlAttempt, { independent: true, message: null });
review.recovery = null;
panel.render(task);
assert.equal(outcomeShown(), "true,false", "an independent Cancel waits for a fixed review outcome");
namesOnly("Reload view", "Check outcome", "an independent Cancel's Check waits behind the reload");
review.recovery = fakeRecoveryHandle({ state: "fixed-unknown", canCheck: false,
  message: cause("outcome_unconfirmed") });
panel.render(task);
assert.equal(outcomeShown(), "false,true", "a fixed review outcome lets the independent Cancel check first");
namesOnly("Check outcome", "Reload view", "an independent Cancel to check");
task.attempts.executionControlAttempt = null;
panel.render(task);
assert.equal(outcomeShown(), "true,false", "a fixed review outcome with nothing to check offers the reload");
namesOnly("Reload view", "Check outcome", "a fixed outcome's warning keeps the reload named");
assert.match(findByClass(panel.element, "nami-plan-review__status").textContent, /Original outcome cannot be confirmed/,
  "the fixed outcome's warning stays beside the reload");
task.attempts.executionControlAttempt = {sessionId:task.snapshot.sessionId, actionName:"pause", pending:false,
  accepted:false, refusal:cause("control_refused", { action: "pause" })};
review.message = cause("plan_view_changed");
panel.render(task);
const independentStatus = findByClass(panel.element, "nami-plan-review__status").textContent;
assert.ok(independentStatus.includes("View changed. Current view restored.") && independentStatus.includes("Pause refused.")
  && independentStatus.includes("Original outcome cannot be confirmed") && independentStatus.includes("Reload view"),
  "a settled refusal cannot hide independently owned foreground, reload or fixed-outcome notices");
task.attempts.executionControlAttempt = null;
review.message = null;
// E3: a lost, checkable review outcome while the view awaits a reload.
review.pending = "outcome";
review.recovery = fakeRecoveryHandle({ canCheck: true, message: CHECK_MESSAGE });
panel.render(task);
assert.equal(outcomeShown(), "true,false", "with a checkable recovery the reload still comes first");
assert.equal(controlReload.textContent, "Reload view");
namesOnly("Reload view", "Check outcome", "the review's Check waits behind the reload");
review.reload = null;
review.message = null;
panel.render(task);
assert.equal(outcomeShown(), "false,true", "without a reload the review's own outcome is checked");
assert.equal(controlCheck.textContent, "Check outcome");
namesOnly("Check outcome", "Reload view", "after the reload the recovery shows with Check");
[review.recovery, review.reload, review.message] = [savedRecovery, savedRefresh, savedMessage];
review.pending = "pause";
task.attempts.executionControlAttempt = null;
task.snapshot.sessionId = null;
review.pending = null;
panel.render(task);
const beforeDispose = calls.length;
viewport.scrollTop = ROW_HEIGHT * 400;
const nextReview = { ...review, window: { ...review.window, offset: 0 } };
task.review.review = nextReview;
panel.render(task);
assert.equal(viewport.scrollTop, 0, "switching reviews starts within retained rows");
document.defaultView.flushAnimationFrame();
assert.equal(calls.length, beforeDispose, "task switch does not fetch the old viewport");
viewport.clientHeight = (ROW_HEIGHT * 400) + ROW_HEIGHT;
task.review.review = { ...nextReview, window: { ...nextReview.window, rows: Array.from({length: 256},
  (_, index) => ({ ...row, node_id: `node-${String(index).padStart(32, "0")}`, visible_index: index })) } };
panel.render(task);
document.defaultView.flushAnimationFrame();
panel.render(task);
document.defaultView.flushAnimationFrame();
assert.equal(calls.length, beforeDispose, "tall viewport does not refetch the same bounded window");
task.review.review = { ...review, window: { ...review.window, total: 0, rows: [] },
  summary: { ...summary, matched_item_count: 0, filter_counts: { ...summary.filter_counts, all: 0 } } };
panel.render(task);
assert.ok(findText(panel.element, "Plan is empty"));
task.review.review = { ...review, window: { ...review.window, total: 0, rows: [] } };
panel.render(task);
assert.ok(findText(panel.element, "No items match this view."), "search and filters share Inventory's empty text");
search.value = "stale";
search.dispatch("input");
task.review.review = null;
panel.render(task);
assert.equal(findByClass(panel.element, "nami-plan-review__table-card").hidden, false);
assert.equal(findByClass(panel.element, "nami-plan-review__rows").children.length, 0,
  "loading cannot retain the previous plan rows");
assert.equal(findByClass(panel.element, "nami-plan-review__toolbar").hidden, true);
task.review.review = review;
panel.render(task);
assert.equal(findByClass(panel.element, "nami-plan-review__settings").children.length, 2,
  "loading must not detach the two semantic-setting rows");
task.review.review = null;
panel.render(task);
findAction(panel.element, "plan-again").dispatch("click");
assert.equal(calls.length, beforeDispose, "loading review actions cannot reuse stale review identity");
panel.dispose();
await new Promise((resolve) => setTimeout(resolve, 175));
assert.equal(calls.length, beforeDispose, "disposed debounce cannot target a later task");

function walk(root) {
  return [root, ...root.children.flatMap(walk)];
}

function findByClass(root, className) {
  return walk(root).find((item) => item.classList.contains(className)) ?? null;
}

function findByDataset(root, name, value) {
  return walk(root).find((item) => item.dataset[name] === value) ?? null;
}

function findAction(root, action) {
  const found = findByDataset(root, "action", action);
  assert.ok(found, `missing ${action} control`);
  return found;
}

function findText(root, text) {
  return walk(root).some((item) => item.textContent.includes(text));
}

function detailFact(root, label) {
  const body = findByClass(root, "nami-plan-review__detail-body");
  const index = body.children.findIndex((item) => item.tagName === "DT" && item.textContent === label);
  return index === -1 ? null : body.children[index + 1].textContent;
}

const terminologyPanel = createPlanReviewPanel({ ...Object.fromEntries([
  "onViewChange", "onWindow", "onSelect", "onScopeSelect", "onExecute", "onControl",
  "onPlanAgain", "onHighlight", "onHighlightedSelect", "onExecutionDetail", "onFollowOverride", "onNavigateCurrent", "onRevealMove",
].map((name) => [name, () => {}])) });
function terminologyRow(patch) {
  const specimen = { ...row, row_kind: "operation", operation_id: "5".repeat(32), operation_kind: "noop", presentation_kind: patch.operation_kind ?? "noop", reason: null, ...patch };
  terminologyPanel.render(taskWith(task, { review: { ...review,
    window: { ...review.window, rows: [specimen] } } }));
  return findByDataset(terminologyPanel.element, "nodeId", specimen.node_id);
}
for (const reason of ["source_only", "metadata_match", "identity_rename", "required_directory"]) {
  const rendered = terminologyRow({ reason });
  assert.equal(findByDataset(rendered, "fileColumn", "notes").textContent, "", reason);
  assert.ok(findText(rendered, "No change"));
}
for (const [reason, label] of [
  ["metadata_changed", "File metadata changed"], ["target_only", "Only in target"],
  ["directory_cleanup", "Remove unneeded folder"], ["case_collision", "Conflicting name casing"],
  ["future_reason_unclassified", "future_reason_unclassified"],
  ["constructor", "constructor"], ["__proto__", "__proto__"],
]) assert.ok(findText(terminologyRow({ reason }), label), reason);
assert.ok(findText(terminologyRow({ reason: "source_only", blocked_reason: "blocked_dependency" }), "Required operation is blocked"));
assert.ok(findText(terminologyRow({ reason: "source_only", blocked_reason: "blocked_dependency" }), "Only in source"));
assert.ok(findText(terminologyRow({ reason: "metadata_match", risk: "irreversible" }), "Metadata matches"));
assert.ok(findText(terminologyRow({ selection_exclusion_reason: "incomplete-scan" }), "Scan incomplete"));
assert.ok(findText(terminologyRow({ notice: "metadata_match" }), "metadata_match"), "free-form notices are never hidden or rewritten");
assert.ok(findText(terminologyRow({ notice: hostile }), hostile), "unknown notes stay inert and visible");
assert.ok(findText(terminologyRow({ row_kind: "prior-operation", move_peer_id: row.node_id }), "Previous location"));
for (const [operation_kind, label] of [["mkdir", "Create folder"],
  ["trash", "Move to trash"], ["delete", "Delete"], ["move_update", "Move + update"]]) {
  assert.ok(findText(terminologyRow({ operation_kind }), label));
}
for (const operation_kind of ["recase", "move"]) {
  const renamed = terminologyRow({ operation_kind, presentation_kind: "rename", prior_name: "old-name.txt" });
  assert.ok(findText(renamed, "Rename"));
  assert.equal(findByClass(renamed, "nami-plan-row__previous").textContent, "renamed from old-name.txt");
}
// The old-location title shows a prior name's layout characters as visible codes, like its text.
const hostileRename = terminologyRow({ operation_kind: "move", presentation_kind: "rename", prior_name: "old‮name.txt" });
assert.equal(findByClass(hostileRename, "nami-plan-row__previous").title, "renamed from old⟦U+202E⟧name.txt");
const moved = terminologyRow({ operation_kind: "move", presentation_kind: "move" });
assert.equal(findByClass(moved, "nami-plan-row__previous").textContent, "moved from another folder");
assert.equal(findByClass(moved, "nami-plan-row__previous").title, "moved from another folder");
const changedMove = terminologyRow({ operation_kind: "move_update", presentation_kind: "move_update" });
assert.ok(findText(changedMove, "Move + update"));
assert.equal(findByClass(changedMove, "nami-plan-row__previous").textContent, "previous location available in details");
terminologyPanel.dispose();

const moveCalls = [];
const movePanel = createPlanReviewPanel({ ...Object.fromEntries([
  "onViewChange", "onWindow", "onSelect", "onScopeSelect", "onExecute", "onControl",
  "onPlanAgain", "onHighlight", "onHighlightedSelect", "onExecutionDetail", "onFollowOverride", "onNavigateCurrent", "onRevealMove",
].map((name) => [name, (...args) => moveCalls.push([name, ...args])])) });
const moveRow = { ...row, row_kind: "prior-group", operation_kind: null,
  selection: "disabled", selectable_operation_count: 0, selected_operation_count: 0,
  operation_count: 0, display: "2 items moved to destination\\nested",
  move_peer_id: `node-${"9".repeat(32)}`,
  move_group: { count: 2, destination_display: "…\\nested" } };
const moveReview = { ...review, window: { ...review.window, rows: [moveRow] } };
movePanel.render(taskWith(task, { review: moveReview }));
const moveElement = findByDataset(movePanel.element, "nodeId", moveRow.node_id);
const movePill = findByClass(moveElement, "nami-plan-move-pill");
assert.ok(movePill);
assert.equal(movePill.ariaLabel, moveRow.display);
assert.equal(movePill.title, moveRow.display);
assert.equal(findByClass(moveElement, "nami-plan-move-pill__count").textContent, "2 items moved to");
assertSameNode(findByClass(moveElement, "nami-plan-move-pill__destination").parentElement, findByClass(moveElement, "nami-badge"));
assert.equal(findByClass(moveElement, "nami-plan-move-pill__destination").textContent, "…\\nested");
assert.equal(findByClass(moveElement, "nami-checkbox"), null);
assert.deepEqual(["nami-plan-row__checksum", "nami-file-row__size", "nami-plan-row__modified"]
  .map((name) => findByClass(moveElement, name).textContent), ["", "", ""],
  "a move group label is not an item, so its item cells stay blank");
movePill.dispatch("click");
moveElement.dispatch("click", { target: movePill });
assert.deepEqual(moveCalls.map(([name]) => name), ["onRevealMove"]);
assert.equal(moveCalls[0][2], moveRow.node_id);
// Enter on the active move row opens its destination; a click on the row does not.
const moveReveals = () => moveCalls.filter(([name]) => name === "onRevealMove").length;
const moveRoot = findByClass(movePanel.element, "nami-plan-review__rows");
moveElement.dispatch("click", { target: findByClass(moveElement, "nami-file-row__name-text") });
assert.equal(moveReveals(), 1, "a row click never opens the move destination");
moveRoot.dispatch("keydown", { key: "Enter", target: moveRoot });
assert.equal(moveReveals(), 2, "Enter on the active move row opens its destination");
assert.equal(moveCalls.filter(([name]) => name === "onRevealMove").at(-1)[2], moveRow.node_id);
findByClass(moveElement, "nami-file-row__disclosure").dispatch("click");
assert.equal(moveCalls.at(-1)[0], "onViewChange");
assert.equal(moveCalls.at(-1)[2].collapseNodeId, moveRow.node_id);
moveReview.pending = "view";
movePanel.render(taskWith(task, { review: moveReview }));
assert.equal(movePill.disabled, true);
moveRoot.dispatch("keydown", { key: "Enter", target: moveRoot });
assert.equal(moveReveals(), 2, "Enter on a move row whose pill is disabled does not open its destination");
const moveViewport = findByClass(movePanel.element, "nami-plan-review__list");
moveViewport.scrollTop = ROW_HEIGHT * 400;
moveReview.pending = null;
moveReview.moveScrollOffset = 0;
movePanel.render(taskWith(task, { review: moveReview }));
assert.equal(moveViewport.scrollTop, 0, "move conflict restores the loaded first window to the viewport");
assert.equal(moveReview.moveScrollOffset, null, "the move viewport instruction is consumed once");
// During the user's wheel gesture a Follow tick writes nothing, while Go to
// current (an explicit Follow write) and a move reveal write at once.
moveViewport.dispatch("wheel");
assert.equal(movePanel.userGesture(), true);
moveReview.follow = { ...moveReview.follow, scrollOffset: 2, scrollExplicit: false };
movePanel.render(taskWith(task, { review: moveReview }));
assert.equal(moveViewport.scrollTop, 0, "a Follow tick writes nothing during the user's gesture");
moveReview.follow = { ...moveReview.follow, scrollOffset: 2, scrollExplicit: true };
movePanel.render(taskWith(task, { review: moveReview }));
assert.equal(moveViewport.scrollTop, 2 * ROW_HEIGHT, "Go to current writes during the user's gesture");
moveReview.moveScrollOffset = 3;
movePanel.render(taskWith(task, { review: moveReview }));
assert.equal(moveViewport.scrollTop, 3 * ROW_HEIGHT, "a move reveal writes during the user's gesture");
for (let frame = 0; frame < 8; frame += 1) document.defaultView.flushAnimationFrame();
await Promise.resolve();
assert.equal(moveViewport.scrollTop, 3 * ROW_HEIGHT, "ending the gesture never undoes the explicit move");
movePanel.dispose();
{
  // A follow window the app publishes in the same view is passive: the first
  // Down moves from the row the user left active, not the window's first row.
  const followCalls = [];
  const followPanel = createPlanReviewPanel({ ...Object.fromEntries([
    "onViewChange", "onWindow", "onSelect", "onScopeSelect", "onExecute", "onControl",
    "onPlanAgain", "onHighlight", "onHighlightedSelect", "onExecutionDetail", "onFollowOverride", "onNavigateCurrent", "onRevealMove",
  ].map((name) => [name, (...args) => { followCalls.push([name, ...args]); return new Promise(() => {}); }])) });
  const followWindow = (offset) => ({ ...review.window, view_revision: 7, offset, total: 2000,
    rows: Array.from({ length: 256 }, (_, index) => ({ ...row,
      node_id: `node-${(offset + index).toString(16).padStart(32, "0")}`, visible_index: offset + index,
      is_container: false, row_kind: "operation", expanded: null })) });
  const followReview = { ...review, window: followWindow(0), follow: null };
  followPanel.render(taskWith(task, { review: followReview }));
  findByClass(followPanel.element, "nami-plan-review__list").clientHeight = 16 * ROW_HEIGHT;
  const followRoot = findByClass(followPanel.element, "nami-plan-review__rows");
  findByDataset(followPanel.element, "nodeId", followReview.window.rows[10].node_id).dispatch("click");
  followReview.window = followWindow(1496);
  followReview.follow = { scrollOffset: 1496 };
  followPanel.render(taskWith(task, { review: followReview }));
  const followBefore = followCalls.length;
  followRoot.dispatch("keydown", { key: "ArrowDown", target: followRoot });
  document.defaultView.flushAnimationFrame();
  const afterFollow = followCalls.slice(followBefore);
  assert.deepEqual(afterFollow.filter(([name]) => name === "onHighlight").map((call) => call.slice(2)),
    [["replace", null, true, 11, 10]],
    "Down after a follow window travels from the retained active row, not the window's first rows");
  assert.equal(afterFollow.filter(([name]) => name === "onWindow").length, 1,
    "the table pages in the target once");
  followPanel.dispose();
}

const detailCalls = [];
const executionPanel = createPlanReviewPanel({ ...Object.fromEntries([
  "onViewChange", "onWindow", "onSelect", "onScopeSelect", "onExecute", "onControl",
  "onPlanAgain", "onHighlight", "onHighlightedSelect", "onExecutionDetail", "onFollowOverride", "onNavigateCurrent", "onRevealMove",
].map((name) => [name, (...args) => {
  if (name === "onExecutionDetail") detailCalls.push(args);
}])) });
const operationId = "5".repeat(32);
const terminalResult = {
  headline: "partial", filesystem: "failed", integrity: "mismatch",
  recording: "degraded", audit: "degraded", disposition: "ran", canceled: false,
  phases: [{ phase: "execute", status: "failed", error: hostile }],
  bytes_done: "0", bytes_total: "0", error: "mixed I/O failure",
  recording_degraded_items: 1,
  recording_issues: [{ reason: "final-flush-failed", detail: hostile }],
  omitted_detail_count: 2, presentation_omitted_detail_count: 3, review_refusal: null,
};
const executionSummary = {
  execution_revision: 9, session_id: "6".repeat(32), result: terminalResult,
  failed_operation_count: 2, disk_capacity_failure_count: 1,
  has_successful_copied_files: true,
  gap: { minimum_first_missed_seq: 4, maximum_first_missed_seq: 8 },
  trash_location: `D:\\${hostile}`,
};
const executionRow = {
  ...row, node_id: `node-${"7".repeat(32)}`, display: "zero-byte.bin",
  is_container: true, row_kind: "operation-group", operation_id: operationId,
  operation_kind: "copy", presentation_kind: "copy", selection: "selected", selectable_operation_count: 1,
  selected_operation_count: 1, operation_count: 1, size: "0",
  execution: {
    operation: { result: "succeeded", reason: null, recording: "degraded",
      recording_reason: "record-write-failed", detail_omitted_count: 2 },
    automatic_verification: { result: "mismatched", reason: "hash-mismatch",
      recording: "ok", record_disposition: "noop", detail_omitted_count: 3 },
    evidence: { state: "superseded", content: null },
  },
};
const executionReviewState = {
  ...review, summary: { ...summary, selection_state: "committed",
    highlight_focus_node_id: executionRow.node_id, highlight_revision: 1 },
  window: { ...review.window, execution: executionSummary, rows: [executionRow], total: 1 },
  executionDetail: null,
  planDetail: { nodeId: executionRow.node_id, state: "current", response: { detail: {
    path: `Case\\${hostile}`, prior_path: "Previous\\OriginalCase.txt",
    move_destination_path: null, path_origin: "target", source_path: "SourceCase\\Original.txt", notice: hostile,
  } } },
};
executionPanel.render(taskWith(task, { review: { ...executionReviewState,
  window: { ...executionReviewState.window, execution: { ...executionSummary, session_id: null } } } }));
assert.ok(findText(executionPanel.element, `D:\\target\\Case\\${hostile.replace("\u202e", "⟦U+202E⟧")}`),
  "full planned paths remain safely visible before execution");
assert.ok(findText(executionPanel.element, "D:\\target\\Previous\\OriginalCase.txt"),
  "planned details retain the complete original-case previous path");
assert.ok(findText(executionPanel.element, hostile), "full diagnostic text remains inert before execution");
const targetPlannedDetail = executionReviewState.planDetail;
for (const [origin, path, expected] of [
  ["source", "SourceCase\\Notice.txt", `C:\\${hostile.replace("\u202e", "⟦U+202E⟧")}\\SourceCase\\Notice.txt`],
  ["target", "TargetCase\\Notice.txt", "D:\\target\\TargetCase\\Notice.txt"],
  ["source", "", `C:\\${hostile.replace("\u202e", "⟦U+202E⟧")}`],
  ["target", "", "D:\\target"],
]) {
  executionReviewState.planDetail = { ...targetPlannedDetail, response: { detail: {
    path, path_origin: origin, prior_path: "Previous\\OriginalCase.txt",
    move_destination_path: "", source_path: null, notice: null,
  } } };
  executionPanel.render(taskWith(task, { review: { ...executionReviewState,
    window: { ...executionReviewState.window, execution: { ...executionSummary, session_id: null } } } }));
  assert.equal(detailFact(executionPanel.element, origin === "source" ? "Source path" : "Target path"), expected, `${origin} planned path uses its established root`);
  assert.equal(detailFact(executionPanel.element, "Previous path"), "D:\\target\\Previous\\OriginalCase.txt");
  assert.equal(detailFact(executionPanel.element, "Move destination"), "D:\\target", "root destination uses the target root");
}
executionReviewState.planDetail = targetPlannedDetail;
const executionTask = taskWith(task, { review: executionReviewState, executionExists: true,
  executionSessionId: executionSummary.session_id, sessionState: "failed" });
const paneTask = taskWith(executionTask, { taskKind:"sync-plan", workPane:"plan",
  executionSessionId:executionSummary.session_id, sessionId:executionSummary.session_id,
  sessionKind:"sync-execution", sessionReleased:true });
executionPanel.render(paneTask);
assert.equal(findAction(executionPanel.element, "target-space").hidden, false, "mixed failure keeps the space link");
assert.equal(findAction(executionPanel.element, "plan-again").hidden, false, "terminal execution restores Plan again");

const liveTerminalReview = { ...executionReviewState, window: {
  ...executionReviewState.window, execution: { ...executionSummary, result: null,
    started_at: null, ended_at: null },
} };
const terminalPageSnapshot = (result, patch = {}) => ({
  wire_version: 8, external_wait: false, session_id: executionSummary.session_id, session_state: "failed",
  terminal_result: result, started_at: "2026-09-23T01:00:00+00:00",
  ended_at: "2026-09-23T01:01:05+00:00",
  progress_inconsistent: false, phase: null, gap_first_missed_seq: null,
  presentation: { value: 0, determinate: false, indeterminate: false,
    items_done: null, items_total: null, throughput_bytes_per_second: null,
    eta_seconds: null },
  ...patch,
});
executionPanel.render(taskWith(executionTask, { review: liveTerminalReview,
  sessionId: executionSummary.session_id,
  snapshot: terminalPageSnapshot(terminalResult, { progress_inconsistent: true }) }));
assert.equal(findByClass(executionPanel.element, "nami-plan-review__status-summary").textContent,
  "Execution needs review · Failed 2026-09-23 01:01 · 1m 5s elapsed · Some progress updates were inconsistent.",
  "terminal snapshot updates the card before retained-window capture");
assert.ok(findText(executionPanel.element, "Some progress updates were inconsistent."));
executionPanel.render(taskWith(executionTask, { review: liveTerminalReview,
  sessionId: executionSummary.session_id, snapshot: null }));
assert.equal(findByClass(executionPanel.element, "nami-plan-review__status-summary").textContent,
  "Execution failed",
  "terminal state remains visible when no result was retained");
assert.ok(findText(executionPanel.element, "No retained execution result is available."));
executionPanel.render(taskWith(executionTask, { review: null, error: null }));
const initialDiagnostics = findByClass(executionPanel.element, "nami-plan-review__diagnostics");
assert.equal(initialDiagnostics.hidden, true, "an initial null review has no diagnostics row");
assert.equal(findByClass(executionPanel.element, "nami-plan-review__execution-issues").hidden, true);
assert.equal(findByClass(executionPanel.element, "nami-plan-review__execution-trash").hidden, true);
executionPanel.render(executionTask);
const executionContent = findByClass(executionPanel.element, "nami-plan-review__content");
const executionDiagnostics = findByClass(executionPanel.element, "nami-plan-review__diagnostics");
const executionIssues = findByClass(executionPanel.element, "nami-plan-review__execution-issues");
const executionTrash = findByClass(executionPanel.element, "nami-plan-review__execution-trash");
const globalDiagnostics = findByClass(executionPanel.element, "nami-plan-review__global-diagnostics");
const executionDetailCard = findByClass(executionPanel.element, "nami-plan-review__detail");
const executionStatusCard = findByClass(executionPanel.element, "nami-plan-review__summary");
const detailsToggle = findAction(executionPanel.element, "toggle-execution-details");
const executionStatus = findByClass(executionPanel.element, "nami-plan-review__status");
assert.ok(executionContent, "table and diagnostics share one bounded content region");
assert.ok(executionDiagnostics, "variable diagnostics share one explicit grid row");
assert.ok(findByClass(executionPanel.element, "nami-plan-review__table-card").parentElement === executionContent,
  "the table remains in the bounded content region");
assert.ok(executionDiagnostics.parentElement === executionPanel.element,
  "the full-height Details pane belongs to the Plan grid");
assert.ok(globalDiagnostics.parentElement === executionDiagnostics,
  "global execution facts occupy one Details column");
assert.ok(executionIssues.parentElement === globalDiagnostics,
  "global issues remain in the global Details column");
assert.ok(executionTrash.parentElement === globalDiagnostics,
  "trash location remains in the global Details column");
assert.ok(executionDetailCard.parentElement === executionDiagnostics,
  "operation detail remains in the Details pane");
assert.equal(detailsToggle.ariaExpanded, "false");
assert.equal(executionDiagnostics.hidden, true, "Details is folded by default");
assert.equal(executionStatus.hidden, false, "a compact gap warning remains visible while Details is folded");
assert.match(executionStatus.textContent, /Execution event history has gaps/);
assert.ok(executionStatusCard.contains(executionStatus), "gap advice belongs to the folded status card");
assert.equal(findByClass(executionPanel.element, "nami-plan-review__execution-alert"), null);
detailsToggle.dispatch("click");
assert.equal(detailsToggle.ariaExpanded, "true");
assert.equal(executionDiagnostics.hidden, false);
assert.equal(executionDetailCard.hidden, false, "expanded Details always includes an item pane");
assert.equal(executionIssues.tabIndex, 0, "terminal diagnostics remain keyboard-scrollable");
assert.equal(executionIssues.ariaLabel, "Execution issues");
assert.equal(executionTrash.tabIndex, 0, "the literal trash location remains keyboard-scrollable");
assert.equal(executionTrash.ariaLabel, "Trash location");
assert.equal(executionDetailCard.tabIndex, 0, "operation detail remains keyboard-scrollable");
assert.equal(executionDetailCard.ariaLabel, "Item details");
assert.equal(globalDiagnostics.tabIndex, 0, "global card remains keyboard-scrollable");
assert.equal(globalDiagnostics.ariaLabel, "Task details");
assert.deepEqual([globalDiagnostics.tagName, executionDetailCard.tagName], ["SECTION", "SECTION"],
  "Task and Item details are labelled regions");
assert.ok(findText(executionPanel.element, "Execution needs review"));
assert.ok(findText(executionPanel.element, "Filesystem: Failed"));
assert.ok(findText(executionPanel.element, "Automatic verification: Mismatch"));
assert.ok(findText(executionPanel.element, "producer details omitted"));
assert.ok(findText(executionPanel.element, "presentation details omitted"));
assert.ok(findText(executionPanel.element, "Gaps observed from event 4 through 8"));
assert.ok(findText(executionPanel.element, "Trash location:"));
assert.ok(findText(executionPanel.element, "Operation: Completed"));
assert.ok(findText(executionPanel.element, "Automatic verification: Mismatch"));
assert.ok(findText(executionPanel.element, "Stored evidence: Superseded"));
assertSameNode(findByClass(executionPanel.element, "nami-plan-review__detail-button"), null,
  "rows use authoritative highlight instead of a separate detail button");
assert.ok(findText(executionDetailCard, "Operation"));
assert.ok(findText(executionDetailCard, "zero-byte.bin"));
assert.equal(detailCalls.length, 0, "rendering a focused row does not bypass the highlight controller");
executionReviewState.executionDetail = {
  operationId, executionRevision: 9,
  state: "current",
  response: {
    disposition: "current", execution_revision: 9, operation_id: operationId,
    operation: {
      item_type: "operation", phase: "execute", item_id: operationId, kind: "copy",
      path: `OperationCase\\${hostile}`, result: "succeeded", reason: null,
      detail: { message: hostile, continued: false,
        backup_path: ".synctrash\\backup.txt", mutation_destination: "Moved\\Destination.txt",
        prior_path: "Previous\\Original.txt", published_path: "Published\\Current.txt",
        trash_path: ".synctrash\\removed.txt" }, recording: "degraded",
      recording_reason: "record-write-failed", recording_detail: hostile,
      detail_omitted_count: 1,
    },
    automatic_verification: {
      item_type: "integrity", phase: "verify", item_id: operationId,
      row_id: null, location_id: null, kind: "integrity", path: `VerificationCase\\${hostile}`,
      result: "mismatched", reason: "hash-mismatch", detail: hostile,
      read_strategy: "windows-unbuffered", recording: "ok",
      record_disposition: "noop", detail_omitted_count: 1,
    },
    evidence: { state: "unrecorded", content: null },
  },
};
executionPanel.render(executionTask);
const detailBody = findByClass(executionPanel.element, "nami-plan-review__detail-body");
const planLabels = detailBody.children.filter(value => value.tagName === "DT").map(value => value.textContent);
assert.ok(planLabels.indexOf("Operation recording") < planLabels.indexOf("Target path"));
assert.ok(planLabels.indexOf("Target path") < planLabels.indexOf("Selection"));
assert.ok(planLabels.indexOf("Selection") < planLabels.indexOf("Auto verification"));
assert.ok(planLabels.indexOf("Auto verification") < planLabels.indexOf("Stored evidence"));
assert.ok(detailBody.children.filter(value => value.classList.contains("nami-detail-divider"))
  .every(value => value.ariaHidden === "true"));
assert.equal(detailFact(executionPanel.element, "Execution path"), null);
for (const [label, path] of [["Verification path", `VerificationCase\\${hostile}`],
  ["Backup path", ".synctrash\\backup.txt"], ["Mutation destination", "Moved\\Destination.txt"],
  ["Prior path", "Previous\\Original.txt"], ["Published path", "Published\\Current.txt"],
  ["Trash path", ".synctrash\\removed.txt"]]) {
  assert.equal(detailFact(executionPanel.element, label), `D:\\target\\${path.replace("\u202e", "⟦U+202E⟧")}`,
    "execution path facts belong to the reviewed target");
}
assert.ok(findText(detailBody, hostile), "hostile detail remains literal text");
assert.equal(walk(detailBody).some((item) => item.tagName === "IMG"), false);
const retainedPlanDetail = executionReviewState.planDetail;
executionReviewState.planDetail = { nodeId: executionRow.node_id, state: "error",
  message: cause("plan_detail_changed") };
executionPanel.render(executionTask);
assert.ok(findText(executionDetailCard, "Plan changed. Select Reload view to read current details."),
  "planned-detail failures remain visible alongside a current execution detail");
assert.ok(findText(detailBody, "Operation recording"), "execution facts remain available during planned-detail failure");
executionPanel.render(taskWith(executionTask, { close: { state: "failed", retired: true } }));
assert.ok(!findText(executionDetailCard, "Plan changed. Select Reload view to read current details."),
  "a retired task no longer directs to Reload view in Details");
assert.ok(findText(detailBody, "Operation recording"), "retirement keeps the facts already read");
const operationRead = executionReviewState.executionDetail;
executionReviewState.executionDetail = { ...operationRead, state: "error", message: cause("operation_detail_retry") };
executionPanel.render(taskWith(executionTask, { close: { state: "failed", retired: true } }));
assert.ok(!findText(executionDetailCard, "Highlight the item again to retry operation detail."));
executionReviewState.executionDetail = operationRead;
executionReviewState.planDetail = retainedPlanDetail;
executionPanel.render(executionTask);
detailsToggle.dispatch("click");
assert.equal(executionDiagnostics.hidden, true, "user collapse folds retained detail");
executionPanel.render(executionTask);
assert.equal(executionDiagnostics.hidden, true, "routine render preserves collapse");
executionReviewState.window = { ...executionReviewState.window };
executionPanel.render(executionTask);
assert.equal(executionDiagnostics.hidden, true, "window adoption preserves collapse");
assert.ok(findText(detailBody, hostile), "collapsed detail still refreshes its content");
detailsToggle.dispatch("click");
assert.equal(executionDiagnostics.hidden, false);
const retainedResponse = executionReviewState.executionDetail.response;
executionReviewState.executionDetail = null;
executionPanel.render(executionTask);
assert.equal(executionDetailCard.hidden, false, "item pane remains with planned facts after detail retirement");
assert.ok(findText(executionDetailCard, "Operation"));

executionReviewState.executionDetail = {
  operationId, executionRevision: 9, state: "loading", response: null, message: null,
};
executionPanel.render(executionTask);
assert.equal(executionDiagnostics.hidden, false, "new row Details request opens the pane");
assert.ok(findText(executionDetailCard, "Loading operation detail"));
executionReviewState.executionDetail.state = "current";
executionReviewState.executionDetail.response = retainedResponse;
executionPanel.render(executionTask);
assert.ok(findText(detailBody, hostile), "loading-to-result refreshes the same detail");
const retainedDetailNodes = [...detailBody.children];
document.textWriteTargets = new Set([detailBody, ...retainedDetailNodes,
  ...retainedDetailNodes.flatMap(node => node.children)]);
document.textWriteCount = 0;
executionPanel.render(executionTask);
for (const [index, node] of retainedDetailNodes.entries()) assertSameNode(detailBody.children[index], node,
  "unchanged Plan detail facts retain their nodes");
assert.equal(document.textWriteCount, 0, "unchanged Plan details retain their text nodes");
document.textWriteTargets = null;
const retainedDetailFocus = executionReviewState.summary.highlight_focus_node_id;
executionReviewState.summary.highlight_focus_node_id = null;
executionPanel.render(executionTask);
assert.equal(detailBody.children.length, 0, "clearing detail focus trims all retained facts");
executionReviewState.summary.highlight_focus_node_id = retainedDetailFocus;
executionPanel.render(executionTask);
assert.ok(findText(detailBody, hostile), "restoring detail focus rebuilds current facts");
detailsToggle.focus();
detailsToggle.dispatch("click");
assert.equal(executionDiagnostics.hidden, true);
executionReviewState.executionDetail = { ...executionReviewState.executionDetail,
  response: { ...retainedResponse, operation: { ...retainedResponse.operation, result: "failed" } } };
executionPanel.render(executionTask);
assert.equal(executionDiagnostics.hidden, true, "a changed focused detail never reopens deliberate collapse");
detailsToggle.dispatch("click");

const quietResult = {
  ...terminalResult,
  headline: "success", filesystem: "completed", integrity: "verified",
  recording: "ok", audit: "ok",
  phases: [{ phase: "execute", status: "completed", error: null }],
  error: null, recording_degraded_items: 0, recording_issues: [],
  omitted_detail_count: 0, presentation_omitted_detail_count: 0,
};
for (const issuesVisible of [false, true]) {
  for (const trashVisible of [false, true]) {
      const visibilityReview = {
        ...executionReviewState,
        window: {
          ...executionReviewState.window,
          execution: {
            ...executionSummary,
            result: { ...quietResult, error: issuesVisible ? hostile : null },
            failed_operation_count: 0,
            disk_capacity_failure_count: 0,
            gap: null,
            trash_location: trashVisible ? `D:\\${hostile}` : null,
          },
        },
        executionDetail: null,
      };
      executionPanel.render(taskWith(executionTask, {
        review: visibilityReview,
      }));
      assert.equal(executionIssues.hidden, !issuesVisible);
      assert.equal(executionTrash.hidden, !trashVisible);
      assert.equal(executionDetailCard.hidden, false, "item pane is present with or without execution facts");
      assert.equal(globalDiagnostics.hidden, false, "secondary execution facts keep the global column available");
      if (executionDiagnostics.hidden) detailsToggle.dispatch("click");
      assert.equal(executionDiagnostics.hidden, false);
      assert.ok(findText(executionDetailCard, "Operation"));
  }
}

function assertNullReviewDiagnostics(error) {
  executionPanel.render(taskWith(executionTask, {
    review: null,
    error,
    sessionState: error === null ? "planning" : "failed",
  }));
  assert.equal(executionDiagnostics.hidden, true);
  assert.equal(executionDiagnostics.dataset.status, "none");
  assert.equal(executionIssues.hidden, true);
  assert.equal(executionIssues.textContent, "");
  assert.equal(executionTrash.hidden, true);
  assert.equal(executionTrash.textContent, "");
  assert.equal(executionDetailCard.parentElement.hidden, true);
}

executionPanel.render(executionTask);
if (executionDiagnostics.hidden) detailsToggle.dispatch("click");
assert.equal(executionDiagnostics.hidden, false);
assert.ok(executionIssues.textContent.includes(hostile));
assert.ok(findText(executionTrash, "Trash location:"));
assertNullReviewDiagnostics(null);
executionPanel.render(executionTask);
if (executionDiagnostics.hidden) detailsToggle.dispatch("click");
assert.equal(executionDiagnostics.hidden, false);
assert.ok(executionIssues.textContent.includes(hostile));
assert.ok(findText(executionTrash, "Trash location:"));
assertNullReviewDiagnostics(cause("review_unavailable"));
executionPanel.render(executionTask);
if (executionDiagnostics.hidden) detailsToggle.dispatch("click");
assert.equal(executionDiagnostics.hidden, false);
assert.ok(executionIssues.textContent.includes(hostile));
assert.ok(findText(executionTrash, "Trash location:"));

const capacityResult = {
  ...terminalResult,
  headline: "failed", filesystem: "failed", integrity: "verified",
  recording: "ok", audit: "ok",
  phases: [{ phase: "execute", status: "failed", error: "disk capacity" }],
  error: null, recording_degraded_items: 0, recording_issues: [],
  omitted_detail_count: 0, presentation_omitted_detail_count: 0,
};
const capacityRow = {
  ...executionRow,
  display: "capacity.bin",
  execution: {
    operation: {
      result: "failed", reason: "disk-capacity", recording: "ok",
      recording_reason: null, detail_omitted_count: 0,
    },
    automatic_verification: {
      result: "verified", reason: null, recording: "ok",
      record_disposition: "noop", detail_omitted_count: 0,
    },
    evidence: {
      state: "recorded-copy",
      content: { digest: "abcdef0123456789abcdef0123456789" },
    },
  },
};
const capacityReview = {
  ...executionReviewState,
  window: {
    ...executionReviewState.window,
    rows: [capacityRow],
    execution: {
      ...executionSummary,
      result: capacityResult,
      failed_operation_count: 1,
      disk_capacity_failure_count: 1,
      has_successful_copied_files: false,
    },
  },
  executionDetail: null,
};
executionPanel.render(taskWith(executionTask, {
  review: capacityReview, sessionId: executionSummary.session_id,
  snapshot: terminalPageSnapshot(capacityResult),
}));
assert.ok(findText(executionPanel.element, "Needs target space"));
const executionSpace = findAction(executionPanel.element, "target-space");
assert.equal(executionSpace.hidden, false);
executionPanel.render(taskWith(executionTask, {
  review: capacityReview, sessionId: "9".repeat(32), executionSessionId: "9".repeat(32),
  snapshot: terminalPageSnapshot(terminalResult, {
    session_id: "9".repeat(32),
  }),
}));
assert.equal(findByClass(executionPanel.element, "nami-plan-review__status-title").textContent,
  "Execution needs review",
  "a different session's capacity counts cannot replace snapshot result");
assert.equal(executionSpace.hidden, true);
assert.equal(findByClass(executionPanel.element, "nami-plan-review__execution-trash").hidden, true,
  "a different session's trash location is not current guidance");
const refusedResult = {...quietResult, disposition:"unrun", filesystem:"refused", headline:"refused"};
for (const code of ["insufficient_space", "source_drift"]) {
  const execution = {...executionSummary, result:refusedResult, failed_operation_count:0, disk_capacity_failure_count:0,
    refusal:{origin:"preflight", codes:[code]}};
  executionPanel.render(taskWith(executionTask, {
    review:{...capacityReview, window:{...capacityReview.window, execution}}, sessionId:executionSummary.session_id,
    snapshot:terminalPageSnapshot(refusedResult),
  }));
  assert.equal(executionSpace.hidden, code !== "insufficient_space");
}
executionPanel.render(taskWith(executionTask, {
  review: capacityReview, sessionId: executionSummary.session_id,
  sessionState: "active",
  snapshot: terminalPageSnapshot(null, { session_state: "active", started_at: null,
    ended_at: null }),
}));
assert.equal(findByClass(executionPanel.element, "nami-plan-review__status-title").textContent,
  "Execution in progress",
  "active snapshot does not inherit the retained terminal window result");
assert.equal(executionSpace.hidden, true);
executionPanel.render(taskWith(executionTask, {
  review: capacityReview, sessionId: executionSummary.session_id,
  snapshot: terminalPageSnapshot(capacityResult),
}));
const capacityIntent = walk(executionPanel.element).find(
  (item) => item.dataset?.lifecycle === "capacity",
);
assert.ok(capacityIntent, "the exact disk-capacity failure has its closed lifecycle key");
assert.ok(findText(capacityIntent, "Failed"), "capacity row retains the literal failed result");
assert.ok(findText(executionPanel.element, "Operation: Failed (Disk capacity)"));
assert.ok(findText(executionPanel.element, "Automatic verification: Verified"));
assert.ok(findText(executionPanel.element, "Stored evidence: Recorded copy"),
  "capacity presentation preserves every independent row axis");
assert.ok(findText(executionPanel.element, "abcdef01"), "only stored evidence supplies the checksum");

const quietDetailReview = {
  ...capacityReview,
  window: {
    ...capacityReview.window,
    execution: { ...executionSummary, session_id: null, result: null, gap: null, trash_location: null },
  },
  executionDetail: { operationId, state: "loading", response: null, message: null },
};
const quietDetailTask = taskWith(executionTask, { review: quietDetailReview });
executionPanel.render(quietDetailTask);
if (executionDiagnostics.hidden) detailsToggle.dispatch("click");
executionDetailCard.focus();
detailsToggle.dispatch("click");
assert.ok(document.activeElement === detailsToggle,
  "whole-pane collapse returns hidden-content focus to its disclosure");
detailsToggle.dispatch("click");
executionDetailCard.focus();
executionPanel.render(taskWith(quietDetailTask, { review: null }));
assert.ok(document.activeElement === findByClass(executionPanel.element, "nami-plan-review__status-title"),
  "null review returns hidden-detail focus to visible status");
executionPanel.dispose();

const livePanel = createPlanReviewPanel(callbacks);
const liveRow = {
  ...executionRow, execution: null, is_container: false, row_kind: "operation",
};
const liveReview = {
  ...executionReviewState,
  window: {
    ...executionReviewState.window,
    rows: [liveRow], total: 1,
    execution: { ...executionSummary, session_id: "8".repeat(32), result: null, gap: null, trash_location: null },
  },
  executionDetail: null,
};
const liveTask = taskWith(executionTask, {
  review: liveReview, sessionState: "active",
  sessionId: "8".repeat(32),
  executionSessionId: "8".repeat(32),
  reviewSessionId: "8".repeat(32),
  progressPresentation: {
    phase: "execute", activeItem: { item_id: operationId, item_type: "operation" },
    itemPercent: 10,
  },
});
liveTask.snapshot.executionPresentation = liveTask.snapshot.progressPresentation;
// Replay the same eight copy receipts with more unchanged rows in view.
// Count even transient elements that a final DOM-size check would miss.
function refreshAllocations(windowSize) {
  const rows = Array.from({length: windowSize}, (_, index) => {
    const id = (index + 1).toString(16).padStart(32, "0");
    return {...liveRow, operation_id: id, node_id: `node-${id}`, display: `file-${index}.bin`, visible_index: index};
  });
  const review = {...liveReview, planDetail: null, window: {...liveReview.window, rows, total: windowSize}};
  const task = taskWith(liveTask, { review, executionPresentation: null, progressPresentation: null});
  const panel = createPlanReviewPanel(callbacks);
  panel.render(task);
  const allocations = [];
  for (let index = 0; index < 8; index += 1) {
    const next = structuredClone(review.window);
    next.execution.execution_revision += 1;
    next.rows[index].execution = {operation: executionRow.execution.operation, automatic_verification: null, evidence: null};
    review.window = next;
    const before = document.elementsCreated;
    panel.render(task);
    allocations.push(document.elementsCreated - before);
    const rendered = findByDataset(panel.element, "nodeId", rows[index].node_id);
    assert.equal(findByClass(rendered, "nami-plan-row__intent").dataset.lifecycle, "completed");
  }
  panel.dispose();
  return allocations;
}
const narrowRefresh = refreshAllocations(8);
const wideRefresh = refreshAllocations(64);
for (const [index, count] of wideRefresh.entries()) {
  assert.ok(count <= narrowRefresh[index],
    `copy receipt ${index + 1} created ${count} elements with 64 rows vs ${narrowRefresh[index]} with 8`);
}

// Retain only the intersection of ordinary Follow/scroll windows, with current
// row facts in the existing event handlers.
function overlapAllocations(windowSize) {
  const makeRow = (index) => ({...liveRow, node_id: `overlap-${index}`,
    operation_id: (index + 1).toString(16).padStart(32, "0"),
    display: `overlap-${index}.bin`, visible_index: index});
  const rows = Array.from({length: windowSize}, (_, index) => makeRow(index));
  const review = {...liveReview, window: {...liveReview.window, rows, offset: 0, total: 512}};
  const task = taskWith(liveTask, { review, progressPresentation: null, executionPresentation: null});
  const panel = createPlanReviewPanel(callbacks);
  panel.render(task);
  const departing = findByDataset(panel.element, "nodeId", rows[0].node_id);
  const retained = findByDataset(panel.element, "nodeId", rows[1].node_id);
  const retainedParent = retained.parentElement;
  const retainedDetachCount = retained.detachCount ?? 0;
  retained.focus({preventScroll:true});
  const listenerCount = [...retained.listeners.values()].reduce((sum, items) => sum + items.length, 0);
  const nextRows = Array.from({length: windowSize}, (_, index) => makeRow(index + 1));
  nextRows[0].execution = {operation: executionRow.execution.operation, automatic_verification: null, evidence: null};
  review.window = {...review.window, offset: 1, rows: nextRows};
  const before = document.elementsCreated;
  panel.render(task);
  const allocations = document.elementsCreated - before;
  assertSameNode(findByDataset(panel.element, "nodeId", rows[1].node_id), retained);
  assertSameNode(retained.parentElement, retainedParent);
  assert.equal(retained.detachCount ?? 0, retainedDetachCount,
    "overlapping rows stay attached throughout the publication");
  assertSameNode(document.activeElement, retained, "window advancement preserves retained row focus");
  assert.deepEqual(retainedParent.children.filter(node => node.dataset.nodeId !== undefined)
    .map(node => node.dataset.nodeId), nextRows.map(row => row.node_id));
  assert.equal(findByDataset(panel.element, "nodeId", rows[0].node_id), null);
  assert.equal([...retained.listeners.values()].reduce((sum, items) => sum + items.length, 0), listenerCount);
  assert.equal(findByClass(retained, "nami-plan-row__intent").dataset.lifecycle, "completed");
  const checkbox = findByClass(retained, "nami-checkbox");
  checkbox.dispatch("change", {currentTarget: {checked: true}});
  assertSameNode(calls.at(-1)[2], nextRows[0], "retained handler consumes the current row object");
  review.window = {...review.window, offset: 0, rows};
  panel.render(task);
  assert.ok(findByDataset(panel.element, "nodeId", rows[0].node_id) !== departing,
    "a departed row has no off-window DOM cache");
  const beforeChange = findByDataset(panel.element, "nodeId", rows[1].node_id);
  review.window = {...review.window, rows: rows.map((row, index) => index === 1 ? {...row, display: "changed.bin"} : row)};
  panel.render(task);
  assert.ok(findByDataset(panel.element, "nodeId", rows[1].node_id) !== beforeChange,
    "changed static facts rebuild the affected row");
  panel.dispose();
  return allocations;
}
const overlapCounts = [8, 64, 256].map(overlapAllocations);
assert.deepEqual(overlapCounts, [overlapCounts[0], overlapCounts[0], overlapCounts[0]],
  "one entering row and one changed execution row allocate independently of retained window width");
{
  const rows = Array.from({length:72}, (_, index) => ({...liveRow, node_id:`move-passive-${index}`,
    operation_id:(index + 1).toString(16).padStart(32, "0"), visible_index:index}));
  const review = {...liveReview, summary:{...liveReview.summary, highlight_focus_node_id:rows[10].node_id},
    window:{...liveReview.window, rows:rows.slice(0,32), total:72, offset:0}};
  const task = taskWith(liveTask, { review, progressPresentation:null, executionPresentation:null});
  const panel = createPlanReviewPanel(callbacks);
  panel.render(task);
  const viewport = findByClass(panel.element, "nami-plan-review__list");
  const body = findByClass(panel.element, "nami-plan-review__rows");
  viewport.clientHeight = 9 * ROW_HEIGHT;
  findByDataset(panel.element, "nodeId", rows[16].node_id).dispatch("click");
  const active = body.getAttribute("aria-activedescendant");
  body.focus({preventScroll:true});
  review.summary = {...review.summary, view_revision:review.summary.view_revision + 1};
  review.window = {...review.window, view_revision:review.summary.view_revision, rows:rows.slice(40), offset:40};
  review.moveScrollOffset = 40;
  panel.render(task);
  document.defaultView.flushAnimationFrame();
  assert.equal(body.getAttribute("aria-activedescendant"), null,
    "a move that expands the view detaches the old off-window active row without choosing another");
  assert.equal(viewport.scrollTop, 40 * ROW_HEIGHT);
  assertSameNode(document.activeElement, body, "the passive move does not transfer keyboard focus");
  review.window = {...review.window, rows:rows.slice(0,32), offset:0};
  panel.render(task);
  assert.equal(body.getAttribute("aria-activedescendant"), active,
    "the old active identity returns independently of the server highlight");
  panel.dispose();
}
{
  // M2-B15 B1: a move reveal whose view expands rows above the active row
  // shifts every index. The panel reports the active node to the app, whose
  // read anchors it in the new view (review_commands.js anchorPlanActive); Down then names
  // the row below the node's new index, not the row after its old one.
  const rows = Array.from({length:72}, (_, index) => ({...liveRow, node_id:`move-shift-${index}`,
    operation_id:(index + 1).toString(16).padStart(32, "0"), visible_index:index}));
  const review = {...liveReview, summary:{...liveReview.summary, highlight_focus_node_id:rows[10].node_id},
    window:{...liveReview.window, rows:rows.slice(0,32), total:72, offset:0}};
  const task = taskWith(liveTask, { review, progressPresentation:null, executionPresentation:null});
  const panel = createPlanReviewPanel(callbacks);
  panel.render(task);
  const body = findByClass(panel.element, "nami-plan-review__rows");
  findByClass(panel.element, "nami-plan-review__list").clientHeight = 9 * ROW_HEIGHT;
  findByDataset(panel.element, "nodeId", rows[16].node_id).dispatch("click");
  body.focus({preventScroll:true});
  assert.equal(review.activeNodeId, rows[16].node_id, "the panel reports the active node to the app");
  review.summary = {...review.summary, view_revision:review.summary.view_revision + 1};
  review.window = {...review.window, view_revision:review.summary.view_revision, total:172, offset:140,
    anchor_node_id:rows[16].node_id, anchor_visible_index:116,
    rows:rows.slice(40).map((row) => ({...row, visible_index:row.visible_index + 100}))};
  review.moveScrollOffset = 140;
  panel.render(task);
  document.defaultView.flushAnimationFrame();
  assert.equal(body.getAttribute("aria-activedescendant"), null);
  const before = calls.length;
  body.dispatch("keydown", {key:"ArrowDown"});
  assert.deepEqual(calls.slice(before).filter(([name]) => name === "onHighlight").map((call) => call.slice(2)),
    [["replace", null, true, 117, 116]],
    "Down after a move reveal names the row below the active node's index in the new view");
  panel.dispose();
}
for (const retainedIndex of [null, 0]) {
  const rows = Array.from({length:32}, (_, index) => ({...liveRow, node_id:`clamp-${index}`,
    operation_id:(index + 1).toString(16).padStart(32, "0"), visible_index:index}));
  const review = {...liveReview, window:{...liveReview.window, rows, total:32, offset:0}};
  const task = taskWith(liveTask, { review, progressPresentation:null, executionPresentation:null});
  const panel = createPlanReviewPanel(callbacks);
  panel.render(task);
  const viewport = findByClass(panel.element, "nami-plan-review__list");
  const body = findByClass(panel.element, "nami-plan-review__rows");
  viewport.clientHeight = 9 * ROW_HEIGHT;
  viewport.scrollTop = 16 * ROW_HEIGHT;
  body.scrollClampViewport = viewport;
  review.window = {...review.window, rows:rows.map((row, index) => index === retainedIndex ? row
    : {...row, display:`replacement-${index}`})};
  panel.render(task);
  assert.equal(viewport.scrollTop, 16 * ROW_HEIGHT,
    "full and sparse-overlap publications restore scroll after transient extent collapse");
  review.summary = {...review.summary, highlight_focus_node_id:rows[31].node_id};
  review.window = {...review.window, rows:review.window.rows.map(row => ({...row, display:row.display + "-next"}))};
  review.keyboardRevealWindow = review.window;
  findByDataset(panel.element, "nodeId", rows[16].node_id).focus({preventScroll:true});
  panel.render(task);
  assert.ok(viewport.scrollTop > 16 * ROW_HEIGHT, "keyboard reveal follows scroll restoration");
  panel.dispose();
}
{
  // A keyboard step in the same view repaints highlight in place: row elements
  // stay while highlight and the active row move; a row whose data changed is rebuilt.
  const stepRows = Array.from({length:40}, (_, index) => ({...row, node_id:`step-${index}`, visible_index:index,
    parent_visible_index:null, first_child_visible_index:null, expanded:null, highlighted:index === 0}));
  const stepReview = {...review, message:null, summary:{...summary, highlight_revision:1, highlighted_count:1,
    highlight_focus_node_id:stepRows[0].node_id, highlight_focus_visible_index:0},
  window:{...review.window, offset:0, total:40, highlight_revision:1, rows:stepRows}};
  const stepTask = taskWith(task, { review:stepReview});
  const stepPanel = createPlanReviewPanel(callbacks);
  stepPanel.render(stepTask);
  const stepBody = findByClass(stepPanel.element, "nami-plan-review__rows");
  const stepViewport = findByClass(stepPanel.element, "nami-plan-review__list");
  stepViewport.clientHeight = 9 * ROW_HEIGHT;
  const shown = (index) => findByDataset(stepPanel.element, "nodeId", stepRows[index].node_id);
  const before = stepRows.map((_, index) => shown(index));
  const step = (focus, changed = null) => {
    const highlightRevision = stepReview.summary.highlight_revision + 1;
    stepReview.summary = {...stepReview.summary, highlight_revision:highlightRevision,
      highlight_focus_node_id:stepRows[focus].node_id, highlight_focus_visible_index:focus};
    stepReview.window = {...stepReview.window, highlight_revision:highlightRevision,
      rows:stepRows.map((value, index) => ({...value, highlighted:index === focus,
        ...(index === changed ? {selection:"all"} : {})}))};
    stepReview.keyboardRevealWindow = stepReview.window;
    stepPanel.render(stepTask);
  };
  step(1);
  stepRows.forEach((_, index) => assertSameNode(shown(index), before[index],
    "a keyboard step in the same view keeps every unchanged row element"));
  assert.equal(before[0].dataset.highlighted, "false");
  assert.equal(before[0].ariaSelected, "false");
  assert.equal(before[1].dataset.highlighted, "true");
  assert.equal(before[1].ariaSelected, "true");
  assert.equal(before[0].dataset.active, undefined);
  assert.equal(before[1].dataset.active, "true");
  assert.equal(stepBody.getAttribute("aria-activedescendant"), before[1].id);
  step(20, 5);
  assert.ok(shown(5) !== before[5], "a row whose data changed is rebuilt");
  assertSameNode(shown(20), before[20]);
  assert.equal(before[20].dataset.highlighted, "true");
  assert.equal(before[20].dataset.active, "true");
  assert.ok(stepViewport.scrollTop > 0, "the in-place keyboard step still reveals its offscreen row");
  // A keyboard step that also changes the rows' paint state rebuilds them.
  let stepFocus = 20;
  for (const [label, change] of [
    ["the verification view", () => { stepTask.review.workPane = "verify"; }],
    ["committed selection", () => { stepReview.summary = {...stepReview.summary, selection_state:"committed"}; }],
  ]) {
    const kept = shown(30);
    change();
    stepFocus += 1;
    step(stepFocus);
    assert.ok(shown(30) !== kept, `a keyboard step across ${label} rebuilds unchanged rows`);
    assert.equal(shown(stepFocus).dataset.highlighted, "true");
  }
  stepPanel.dispose();
}
livePanel.render(liveTask);
const liveElement = findByDataset(livePanel.element, "nodeId", liveRow.node_id);
let liveIntent = findByClass(liveElement, "nami-plan-row__intent");
assert.equal(liveIntent.dataset.lifecycle, "executing",
  "unsettled operation composes through the real row validator");
assert.equal(findByClass(liveIntent, "nami-progress").ariaValueNow, "10");
liveElement.focus();
liveTask.snapshot.progressPresentation = { ...liveTask.snapshot.progressPresentation, itemPercent: 80 };
liveTask.snapshot.executionPresentation = liveTask.snapshot.progressPresentation;
livePanel.render(liveTask);
liveIntent = findByClass(liveElement, "nami-plan-row__intent");
assert.equal(findByClass(liveIntent, "nami-progress").ariaValueNow, "80",
  "same-window progress updates the visible active row");
assert.ok(findByDataset(livePanel.element, "nodeId", liveRow.node_id) === liveElement,
  "progress keeps row identity");
assert.ok(document.activeElement === liveElement, "progress keeps row focus");
liveRow.execution = {
  operation: executionRow.execution.operation,
  automatic_verification: null, evidence: null,
};
liveTask.snapshot.progressPresentation = {
  phase: "verify", activeItem: { item_id: operationId, item_type: "operation" },
  itemPercent: 40,
};
liveTask.snapshot.executionPresentation = liveTask.snapshot.progressPresentation;
livePanel.render(liveTask);
liveIntent = findByClass(liveElement, "nami-plan-row__intent");
assert.equal(liveIntent.dataset.lifecycle, "completed", "copy outcome survives verification");
assert.ok(findText(liveIntent, "Completed"));
assertSameNode(findByClass(liveIntent, "nami-plan-row__verification"), null,
  "Plan retains execution results instead of painting live verification");
const liveFilters = findByClass(livePanel.element, "nami-plan-review__filters");
const liveFilterTrigger = findAction(liveFilters, "filter-menu");
withControl(liveTask, "running");
livePanel.render(liveTask);
const subjectCancel = findAction(livePanel.element, "cancel");
subjectCancel.dispatch("click");
assert.equal(subjectCancel.ariaPressed, "true");
liveTask.review.workPane = "verify";
liveTask.snapshot.linkedVerificationStarted = true;
liveTask.snapshot.sessionKind = "sync-execution";
liveTask.snapshot.sessionReleased = false;
livePanel.render(taskWith(liveTask, { executionPresentation: {phase:"verify", activeItem:null, itemPercent:null}}));
assert.equal(findByClass(liveElement, "nami-file-state-label").textContent, "Pending",
  "Verify shows the pending label for a completed copy awaiting verification");
livePanel.render(liveTask);
assert.equal(subjectCancel.ariaPressed, "false", "switching from Execution to Verification disarms Cancel");
// Relabelling the primary header cell rewrites its text; its resizer stays in the cell under the new name.
const assertPrimaryResizer = (label) => {
  const cell = walk(livePanel.element).find((item) => item.classList.contains("nami-file-list__header-cell")
    && item.textContent === label);
  assert.ok(cell, `missing ${label} header cell`);
  const resizer = findByClass(cell, "nami-file-list__column-resizer");
  assert.ok(resizer, `the ${label} header cell keeps its resizer`);
  assert.equal(resizer.ariaLabel, `Resize ${label} column`);
};
assertPrimaryResizer("Verification");
subjectCancel.dispatch("click");
assert.equal(subjectCancel.ariaPressed, "true", "Verification requires a fresh first click");
livePanel.render(taskWith(liveTask, { workPane:"plan"}));
assert.equal(subjectCancel.ariaPressed, "false", "switching back to Execution disarms Cancel");
assertPrimaryResizer("Action");
livePanel.render(liveTask);
liveIntent = findByClass(liveElement, "nami-plan-row__intent");
assert.equal(findByClass(livePanel.element, "nami-plan-review__rows").ariaLabel, "Automatic verification");
assert.equal(liveFilters.hidden, false, "linked Verify retains the Filters slot beside Search");
assert.equal(liveFilterTrigger.ariaDisabled, "true");
assert.equal(findAction(livePanel.element, "plan-search").ariaLabel, "Search verification files");
assert.ok(findText(livePanel.element, "Verification detail"), "Verify has verification columns");
assert.equal(findByClass(livePanel.element, "nami-plan-review__path--source").hidden, true);
assert.equal(findAction(livePanel.element, "execute").hidden, true);
assert.equal(findByClass(liveElement, "nami-checkbox").hidden, true,
  "linked Verify exposes no file-selection mutation");
assert.equal(findText(liveIntent, "Completed"), false, "Verify primary state describes verification");
assert.equal(findByClass(liveIntent, "nami-plan-row__verification")
  .querySelector(".nami-progress").ariaValueNow, "40");
assert.ok(findByDataset(livePanel.element, "nodeId", liveRow.node_id) === liveElement,
  "switching to Verify preserves the bounded tree row");
const linkedMessageBefore = liveReview.message;
liveReview.message = null;
livePanel.render(liveTask);
assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, "Verification in progress",
  "the shared lifecycle title names linked verification");
assert.equal(findByClass(livePanel.element, "nami-plan-review__status").textContent.includes("Verification is in progress."), true);
withControl(liveTask, "paused");
liveReview.message = null;
livePanel.render(liveTask);
assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, "Verification paused");
assert.equal(findByClass(livePanel.element, "nami-plan-review__progress").dataset.lifecycle, "paused",
  "a paused run's card bar is paused (progressLifecycle)");
assert.equal(findByClass(livePanel.element, "nami-plan-review__status").textContent.includes("Verification is paused."), true);
liveReview.recovery = {message:cause("outcome_checking")};
livePanel.render(liveTask);
assert.equal(findByClass(livePanel.element, "nami-plan-review__status").textContent.includes("Checking the original outcome…"), true,
  "phase wording preserves authoritative recovery feedback");
liveReview.recovery = null;
const linkedSnapshotBefore = liveTask.snapshot.snapshot;
for (const [phaseStatus, integrity, title] of [
  ["completed", "verified", "Verification completed"], ["completed", "mismatch", "Verification mismatch"],
  ["incomplete", "incomplete", "Verification incomplete"], ["failed", "incomplete", "Verification failed"],
  ["canceled", "incomplete", "Verification canceled"],
]) {
  const canceled = phaseStatus === "canceled";
  liveTask.snapshot.snapshot = {session_id:liveTask.snapshot.sessionId, session_state:canceled ? "canceled" : "completed", phase:null,
    presentation:{value:0, determinate:false, indeterminate:false},
    terminal_result:{...terminalResult, filesystem:"completed", canceled, integrity, error:"verification-error-sentinel",
      phases:[{phase:"execute", status:"completed", items_done:42, items_total:42, error:null},
        {phase:"verify", status:phaseStatus, items_done:1, items_total:3, error:null}]}};
  livePanel.render(liveTask);
  assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, title);
  assert.equal(findByClass(livePanel.element, "nami-plan-review__status-summary").textContent,
    `1 of 3 verification items · ${phaseStatus[0].toUpperCase()}${phaseStatus.slice(1)}`,
    "terminal-before-release Verify uses verification phase counters");
  const linkedAdvice = findByClass(livePanel.element, "nami-plan-review__status").textContent;
  assert.equal(linkedAdvice.includes("verification-error-sentinel"), true);
  assert.equal(linkedAdvice.includes("Execution running."), false);
  // The ended run's time line closes linked Verify's facts, as it does the execution's own.
  liveTask.snapshot.snapshot = {...liveTask.snapshot.snapshot,
    started_at:"2026-09-22T02:00:00Z", ended_at:"2026-09-22T02:01:05Z"};
  livePanel.render(liveTask);
  // It never says a run completed beside a verification that did not.
  const ended = ({completed:"Completed", canceled:"Canceled", incomplete:"Incomplete · Ended", failed:"Failed · Ended"})[phaseStatus];
  assert.match(findByClass(livePanel.element, "nami-plan-review__status-summary").textContent,
    new RegExp(`^1 of 3 verification items · ${ended} \\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2} · 1m 5s elapsed$`),
    "linked Verify's terminal facts end with the run's end and elapsed time");
}
liveTask.snapshot.snapshot = {session_id:liveTask.snapshot.sessionId, session_state:"completed", phase:null,
  presentation:{value:0, determinate:false, indeterminate:false},
  terminal_result:{...terminalResult, headline:"degraded", filesystem:"completed", integrity:"verified", error:null,
    recording:"degraded", audit:"degraded",
    recording_issues:[{reason:"final-flush-failed", detail:"history-recording-warning"}],
    phases:[{phase:"execute", status:"completed", items_done:3, items_total:3, error:null},
      {phase:"verify", status:"completed", items_done:3, items_total:3, error:null}]}};
livePanel.render(liveTask);
assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, "Verification completed");
assert.equal(findByClass(livePanel.element, "nami-plan-review__summary").dataset.status, "attention",
  "a verified hash preserves attention for independent recording and audit warnings");
const completedWarningAdvice = findByClass(livePanel.element, "nami-plan-review__status").textContent;
for (const warning of ["Item recording degraded: some item results may not be saved. This does not affect your files.",
  "History recording degraded: some or all of this run may be missing from History. This does not affect your files.",
  "Recording Final flush failed: history-recording-warning",
  "2 producer details omitted", "3 presentation details omitted"]) {
  assert.equal(completedWarningAdvice.includes(warning), true, `Verify discloses ${warning} without a result or phase error`);
}
assert.match(findByClass(livePanel.element, "nami-plan-review__execution-axes").textContent,
  /Item recording: Degraded · Audit: Degraded/, "Details keep the recording and audit axes");
{
  // A recording issue may carry no detail; Details word the reason alone.
  const terminal = liveTask.snapshot.snapshot.terminal_result;
  terminal.recording_issues = [{reason:"final-flush-failed", detail:null}];
  livePanel.render(liveTask);
  const issues = findByClass(livePanel.element, "nami-plan-review__execution-issues").textContent;
  assert.match(issues, /Recording Final flush failed(?! ?:)/);
  assert.doesNotMatch(issues, /null/);
  terminal.recording_issues = [{reason:"final-flush-failed", detail:"history-recording-warning"}];
}
liveTask.snapshot.snapshot.terminal_result.integrity = "mismatch";
livePanel.render(liveTask);
assert.equal(findByClass(livePanel.element, "nami-plan-review__summary").dataset.status, "error",
  "independent warnings do not downgrade a verification mismatch");
liveTask.snapshot.snapshot = linkedSnapshotBefore;
withControl(liveTask, "running");
liveReview.message = linkedMessageBefore;
liveRow.execution.automatic_verification = {result:"verified", reason:null, recording:"ok", detail_omitted_count:0};
liveTask.snapshot.executionPresentation = {phase:"verify", activeItem:null, itemPercent:null};
livePanel.render(liveTask);
assert.equal(findText(findByClass(liveElement, "nami-plan-row__intent"), "Verified"), true,
  "Verify rows replace live progress with the actual verification result");
liveRow.execution.automatic_verification = null;
liveTask.review.workPane = "plan";
liveTask.snapshot.progressPresentation = { phase: "verify", activeItem: null, itemPercent: null };
liveTask.snapshot.executionPresentation = liveTask.snapshot.progressPresentation;
livePanel.render(liveTask);
assert.equal(liveFilterTrigger.ariaDisabled, "false", "returning to Plan restores its filter menu");
{
  const message = liveReview.message;
  liveReview.message = null;
  livePanel.render(taskWith(liveTask, { linkedVerificationStarted: true }));
  assert.ok(findByClass(livePanel.element, "nami-plan-review__status").textContent
    .includes("Select Integrity for its live progress."), "the Sync pane names the Integrity function");
  liveReview.message = message;
  livePanel.render(liveTask);
}
liveIntent = findByClass(liveElement, "nami-plan-row__intent");
assert.equal(liveIntent.dataset.lifecycle, "completed", "retirement keeps copy outcome");
assertSameNode(findByClass(liveIntent, "nami-plan-row__verification"), null);
assert.ok(document.activeElement === liveElement, "retirement keeps row focus");
liveTask.snapshot.linkedVerificationStarted = false;
const priorIntent = liveIntent;
const refreshedWindow = { ...liveReview.window,
  rows: structuredClone(liveReview.window.rows) };
liveReview.window = refreshedWindow;
livePanel.render(liveTask);
assertSameNode(findByClass(liveElement, "nami-plan-row__intent"), priorIntent,
  "an unchanged execution overlay retains the operation cells");
liveReview.window = { ...refreshedWindow, rows: [{...liveRow, execution: null}] };
livePanel.render(liveTask);
assertSameNode(findByDataset(livePanel.element, "nodeId", liveRow.node_id), liveElement);
assert.notEqual(findByClass(liveElement, "nami-plan-row__intent").dataset.lifecycle, "completed");
assert.ok(document.activeElement === liveElement, "a changed execution overlay retains focus");
// An execution tick replaces the window object; a menu on a row that holds survives it.
liveElement.dispatch("contextmenu", {clientX: 10, clientY: 10});
const tickMenu = findByClass(livePanel.element, "nami-row-menu");
assert.equal(tickMenu.hidden, false, "a committed run's row opens its menu");
liveReview.window = { ...liveReview.window, rows: structuredClone(liveReview.window.rows) };
livePanel.render(liveTask);
assert.equal(tickMenu.hidden, false, "an execution tick that holds the row keeps its menu");
tickMenu.dispatch("keydown", {key: "Escape"});
const liveFilterPopup = findByClass(liveFilters, "nami-filter-menu__popup");
liveFilterTrigger.dispatch("click");
assert.equal(liveFilterPopup.hidden, false);
livePanel.render(taskWith(liveTask, { workPane: "verify", linkedVerificationStarted: true }));
assert.equal(liveFilterPopup.hidden, true, "entering linked Verify closes Plan's filter menu");
liveFilterTrigger.dispatch("click");
assert.equal(liveFilterPopup.hidden, true, "linked Verify cannot open Plan's filter menu");
{
  // The page shows linked verification only for a linked run's Integrity; the
  // title strip's selector marks the shown function (task_shell_probe).
  const shownView = (patch) => {
    livePanel.render(taskWith(liveTask, { sessionKind: "sync-execution", ...patch }));
    return livePanel.element.dataset.view;
  };
  assert.equal(shownView({ workPane: "plan", sessionReleased: false }), "plan");
  assert.equal(shownView({ workPane: "verify", sessionReleased: false }), "linked-verify");
  assert.equal(shownView({ workPane: "verify", sessionReleased: true }), "plan",
    "a released run's Integrity is not linked verification");
}
livePanel.render(liveTask);
liveTask.snapshot.snapshot = {
  session_id: liveTask.snapshot.sessionId, session_state: "active", phase: "execute", terminal_result: null,
  presentation: {
    value: 0, determinate: false, indeterminate: true,
    items_done: 0, items_total: 1,
    throughput_bytes_per_second: 18014398509481984, eta_seconds: 12.4,
  },
};
withControl(liveTask, "running");
livePanel.render(liveTask);
const liveFacts = findByClass(livePanel.element, "nami-plan-review__status-summary");
const liveProgressFacts = "Executing · 0 of 1 items · 16.00 PiB/s";
for (const [etaSeconds, remaining] of [
  [0, "0 seconds remaining"], [1, "1 second remaining"], [12.4, "13 seconds remaining"],
  [40, "40 seconds remaining"], [59, "59 seconds remaining"], [60, "1 minute remaining"],
  [61, "1 minute 1 second remaining"], [130, "2 minutes 10 seconds remaining"],
  [179, "2 minutes 59 seconds remaining"], [180, "3 minutes remaining"], [181, "3 minutes remaining"],
  [1920, "32 minutes remaining"], [3599, "59 minutes remaining"], [3600, "1 hour remaining"],
  [3660, "1 hour 1 minute remaining"], [11700, "3 hours 15 minutes remaining"], [null, null],
]) {
  const snapshot = {...liveTask.snapshot.snapshot,
    presentation: {...liveTask.snapshot.snapshot.presentation, eta_seconds: etaSeconds}};
  livePanel.render(taskWith(liveTask, { snapshot}));
  assert.equal(liveFacts.textContent, [liveProgressFacts, remaining].filter(Boolean).join(" · "),
    `phase progress facts with ${etaSeconds} seconds of estimated time remaining`);
}
liveTask.snapshot.linkedVerificationStarted = true;
livePanel.render(liveTask);
assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, "Execution phase finished");
assert.equal(findByClass(livePanel.element, "nami-plan-review__progress").hidden, true,
  "a lossy partial execution sample cannot be presented as final execution progress");
assert.equal(findByClass(livePanel.element, "nami-plan-review__status-summary").textContent,
  "Execution phase finished. Final counts follow verification.");
const beforeFinalSnapshot = liveTask.snapshot.snapshot;
liveTask.snapshot.snapshot = {...beforeFinalSnapshot, session_state:"completed", phase:null,
  terminal_result:{...terminalResult, filesystem:"completed", phases:[{phase:"execute", status:"completed", items_done:2, items_total:2,
    bytes_done:"80", bytes_total:"80", error:null}]}};
livePanel.render(liveTask);
assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, "Execution completed");
assert.equal(findByClass(livePanel.element, "nami-plan-review__status-summary").textContent,
  "2 of 2 execution items · Completed", "Plan uses terminal execute-phase counters");
liveTask.snapshot.snapshot = {...liveTask.snapshot.snapshot,
  started_at:"2026-09-22T02:00:00Z", ended_at:"2026-09-22T02:01:05Z"};
livePanel.render(liveTask);
assert.match(findByClass(livePanel.element, "nami-plan-review__status-summary").textContent,
  /^2 of 2 execution items · Completed \d{4}-\d{2}-\d{2} \d{2}:\d{2} · 1m 5s elapsed$/,
  "the settled Execute view ends with the run's completion and elapsed time, without repeating Completed");
{
  // A run canceled while verifying: its Execute phase completed, the run did not.
  const settled = liveTask.snapshot.snapshot;
  liveTask.snapshot.snapshot = {...settled, session_state:"canceled", terminal_result:{...settled.terminal_result, canceled:true}};
  livePanel.render(liveTask);
  assert.match(findByClass(livePanel.element, "nami-plan-review__status-summary").textContent,
    /^2 of 2 execution items · Completed · Ended \d{4}-\d{2}-\d{2} \d{2}:\d{2} · 1m 5s elapsed$/);
  liveTask.snapshot.snapshot = settled;
}
{
  // M2-B7 O5 (F2): the settled Execute view states the ended run's warnings
  // (endedRunStatement) and does not read completed while it has any.
  const AUDIT = "History recording degraded: some or all of this run may be missing from History. This does not affect your files.";
  const degraded = liveTask.snapshot.snapshot.terminal_result;
  const withAxes = (axes) => {
    liveTask.snapshot.snapshot = {...liveTask.snapshot.snapshot, terminal_result:{...degraded,
      recording:"ok", audit:"ok", recording_degraded_items:0, recording_issues:[], ...axes}};
    livePanel.render(liveTask);
  };
  withAxes({});
  assert.equal(findByClass(livePanel.element, "nami-plan-review__summary").dataset.status, "completed");
  assert.doesNotMatch(findByClass(livePanel.element, "nami-plan-review__status").textContent, /recording degraded/);
  withAxes({audit:"degraded"});
  assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, "Execution completed",
    "the execute phase keeps its headline");
  assert.equal(findByClass(livePanel.element, "nami-plan-review__summary").dataset.status, "attention",
    "a settled Execute view with a warning does not read completed");
  assert.ok(findByClass(livePanel.element, "nami-plan-review__status").textContent.includes(AUDIT),
    "the settled Execute view states the run's History warning");
  // Nor does a canceled run with a warning read plainly canceled, whichever view shows it.
  const cardStatus = () => findByClass(livePanel.element, "nami-plan-review__summary").dataset.status;
  const canceled = {headline:"canceled", filesystem:"canceled", canceled:true, integrity:"not-run",
    phases:[{...degraded.phases[0], status:"canceled"}]};
  for (const settled of [true, false]) {
    liveTask.snapshot.linkedVerificationStarted = settled;
    withAxes(canceled);
    assert.equal(cardStatus(), "canceled", `settled ${settled}`);
    withAxes({...canceled, audit:"degraded"});
    assert.equal(cardStatus(), "attention", `settled ${settled}`);
    assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, "Execution canceled");
  }
}
liveTask.snapshot.snapshot = beforeFinalSnapshot;
liveTask.snapshot.linkedVerificationStarted = false;
livePanel.render(liveTask);
assert.equal(findByClass(livePanel.element, "nami-plan-review__status-summary").textContent.includes("estimate"), false,
  "throughput and ETA omit redundant estimate suffixes");
findAction(livePanel.element, "pause").dispatch("click");
assert.deepEqual(calls.at(-1), ["onControl", liveReview, "pause"],
  "real composed row leaves controls dispatchable");
// Every wire lifecycle through the shared status card (review_status.js):
// title, guidance, controls, toggle and whether unknown progress animates.
// Interrupted keeps the paused wording; a terminal lifecycle on a still-active
// session (its record not yet landed) reads in progress with no controls.
for (const [lifecycle, headline, advisory, shown, toggleAction, animates] of [
  ["pending", "Execution waiting to start", "Execution is waiting to start. It starts automatically. To change its setup, select Cancel execution first.", true, "pause", false],
  ["running", "Execution in progress", "Execution is in progress.", true, "pause", true],
  ["pausing", "Pausing execution", "Pausing at the next safe checkpoint.", true, "pause", true],
  ["paused", "Execution paused", "Execution is paused. Resume when ready. To change its setup, select Cancel execution first.", true, "resume", false],
  ["held", "Execution paused, not started", "Execution was paused before it started. Resume when ready. To change its setup, select Cancel execution first.", true, "resume", false],
  ["interrupted", "Execution paused", "Execution is paused. Resume when ready. To change its setup, select Cancel execution first.", true, "resume", false],
  ["canceling", "Canceling execution", "Canceling at the next safe checkpoint.", true, "pause", true],
  ...["completed", "failed", "canceled", "refused"].map((state) =>
    [state, "Execution finishing", "Execution has stopped. Waiting for its final record.", false, "pause", false]),
]) {
  const value = withControl(taskWith(liveTask, { review: {...liveReview, message: null}}),
    lifecycle === "interrupted" ? "paused" : lifecycle);
  // The bridge admits unknown progress only while running, pausing or canceling.
  value.snapshot.snapshot = {...value.snapshot.snapshot, presentation: {...value.snapshot.snapshot.presentation, indeterminate: animates}};
  if (lifecycle === "interrupted") value.snapshot.snapshot.lifecycle_state = "interrupted";
  if (!shown) Object.assign(value.snapshot.snapshot, {session_progress: null, can_pause: false, can_resume: false, can_stop: false});
  livePanel.render(value);
  assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, headline, lifecycle);
  if (advisory !== null) {
    assert.ok(findByClass(livePanel.element, "nami-plan-review__status").textContent.includes(advisory),
      `${lifecycle}: ${findByClass(livePanel.element, "nami-plan-review__status").textContent}`);
  }
  assert.equal(/Cancel execution/.test(findByClass(livePanel.element, "nami-plan-review__status").textContent),
    ["pending", "paused", "held", "interrupted"].includes(lifecycle), `${lifecycle} names Cancel`);
  const toggle = findByDataset(livePanel.element, "control", "pause-resume");
  assert.equal(toggle.parentElement.hidden, !shown, `${lifecycle} controls`);
  assert.equal(toggle.dataset.action, toggleAction, `${lifecycle} toggle`);
  assert.equal(findByClass(livePanel.element, "nami-plan-review__progress").classList
    .contains("nami-progress--indeterminate"), animates, `${lifecycle} progress`);
}
{
  // A live execution's degraded audit leads the status line in the shared
  // words (task_status.js liveWarnings) and changes no title, tone or control;
  // the reducer drops it at the terminal state, and the result's axes follow.
  const AUDIT = "History recording degraded: some or all of this run may be missing from History. This does not affect your files.";
  const statusOf = () => findByClass(livePanel.element, "nami-plan-review__status").textContent;
  const cardOf = () => [findByClass(livePanel.element, "nami-plan-review__status-title").textContent,
    findByClass(livePanel.element, "nami-plan-review__summary").dataset.status,
    findByDataset(livePanel.element, "control", "pause-resume").dataset.action,
    findByDataset(livePanel.element, "control", "pause-resume").parentElement.hidden];
  for (const lifecycle of ["running", "paused"]) {
    const render = (live) => {
      const value = withControl(taskWith(liveTask, { review: {...liveReview, message: null}}), lifecycle);
      value.snapshot.snapshot = {...value.snapshot.snapshot, live_audit_degraded: live};
      livePanel.render(value);
    };
    render(false);
    const [card, status] = [cardOf(), statusOf()];
    assert.doesNotMatch(status, /History recording degraded/, lifecycle);
    render(true);
    assert.deepEqual(cardOf(), card, `${lifecycle}: the live warning changes no title, tone or control`);
    assert.equal(statusOf(), `${AUDIT} ${status}`, `${lifecycle}: the live warning leads the status line`);
  }
  livePanel.render(withControl(taskWith(liveTask, { review: null, error: null, sessionKind: "sync-execution",
    sessionState: "active", snapshot: { live_audit_degraded: true }}), "running"));
  assert.equal(statusOf(), `${AUDIT} Execution is in progress.`, "also while the review loads");
  // Finishing: the snapshot no longer carries the warning, so none shows.
  const finishing = withControl(taskWith(liveTask, { review: {...liveReview, message: null}}), "completed");
  Object.assign(finishing.snapshot.snapshot, {session_progress: null, can_pause: false, can_resume: false,
    can_stop: false, live_audit_degraded: false});
  livePanel.render(finishing);
  assert.doesNotMatch(statusOf(), /History recording degraded/, "no live warning once the terminal state is seen");
}
// A pending lost control reply keeps Resume refused (review.pending), so the
// paused status names Check outcome, not Resume.
{
  const lostReply = { state: "unavailable", canCheck: true, checking: false,
    message: cause("outcome_unavailable") };
  const value = withControl(taskWith(liveTask, { review: {...liveReview, pending: "pause", recovery: lostReply,
    message: null}}), "paused");
  livePanel.render(value);
  const status = findByClass(livePanel.element, "nami-plan-review__status").textContent;
  const toggle = findByDataset(livePanel.element, "control", "pause-resume");
  assert.deepEqual([toggle.dataset.action, toggle.disabled], ["resume", true]);
  assert.equal(findByDataset(livePanel.element, "control", "check").hidden, false);
  assert.ok(status.includes("Execution is paused.") && !/Resume|Cancel execution/.test(status),
    `a refused Resume or Cancel is not named: ${status}`);
}
// Before a review loads the session still owns its controls. Planning offers
// Cancel alone; its Pause and Resume stay in the rail.
const countedSnapshot = { presentation: { value: 0.3, determinate: true, indeterminate: false, items_done: 3,
  items_total: 10, throughput_bytes_per_second: null, eta_seconds: null } };
for (const [kind, lifecycle, advisory, snapshot, counts] of [
  ["sync-plan", "pending", "Planning is waiting to start. It starts automatically."],
  ["sync-plan", "held", "Planning was paused before it started. Use Resume all to start it."],
  ["sync-plan", "running", "Planning is in progress."],
  ["sync-execution", "pending", "Execution is waiting to start. It starts automatically. To change its setup, select Cancel execution first."],
  ["sync-execution", "paused", "Execution is paused. Resume when ready. To change its setup, select Cancel execution first."],
  ["sync-execution", "running", "Execution is in progress."],
  ["sync-execution", "running", "Execution is in progress.", countedSnapshot, "3 of 10 items."],
  ["sync-plan", "running", "Planning is in progress.", { progress_inconsistent: true },
    "Some progress updates were inconsistent."],
]) {
  livePanel.render(withControl(taskWith(liveTask, { review: null, error: null, sessionKind: kind, sessionState: "active",
    snapshot}), lifecycle), { bulkResumeAvailable: ["held", "paused"].includes(lifecycle) });
  assert.equal(findByClass(livePanel.element, "nami-plan-review__status").textContent, advisory,
    `${kind} ${lifecycle} before its review`);
  const facts = findByClass(livePanel.element, "nami-plan-review__status-summary");
  assert.deepEqual([facts.hidden, facts.textContent], counts ? [false, counts] : [true, ""],
    `${kind} ${lifecycle} facts${counts ? "" : " repeat nothing from the status line"}`);
  const toggle = findByDataset(livePanel.element, "control", "pause-resume");
  const cancel = findAction(livePanel.element, "cancel");
  assert.deepEqual([toggle.parentElement.hidden, toggle.hidden, cancel.disabled], [false, kind !== "sync-execution", false]);
  assert.equal(cancel.ariaLabel, kind === "sync-execution" ? "Cancel execution" : "Cancel planning", "the control has the name the status gives it");
  if (kind === "sync-execution" && lifecycle === "paused") {
    toggle.dispatch("click");
    assert.deepEqual(calls.at(-1), ["onControl", null, "resume"]);
  }
}
{
  const recovery = fakeRecoveryHandle({ canCheck: true, message: cause("outcome_unavailable") });
  const task = taskWith(liveTask, { review: null, sessionKind: "sync-plan", sessionState: "completed",
    error: null, executionExists: false, planSelection: { actionName: "selection", recovery } });
  livePanel.render(task);
  const check = findByDataset(livePanel.element, "control", "check");
  assert.deepEqual([check.hidden, check.disabled], [false, false]);
  check.dispatch("click");
  assert.equal(calls.at(-1)[0], "onCheckPlan");
  assertSameNode(calls.at(-1)[1], task);
}
for (const review of [null, liveReview]) {
  const active = withControl(taskWith(liveTask, { review, error:null, sessionKind:"sync-execution",
    sessionState:"active", workPane:"plan", sessionReleased:false }), "running");
  active.snapshot.snapshot.lifecycle_changes = 1;
  livePanel.render(active);
  const cancel = findAction(livePanel.element, "cancel");
  cancel.dispatch("click");
  assert.equal(cancel.ariaPressed, "true");
  active.snapshot.snapshot.revision = 10;
  livePanel.render(active);
  assert.equal(cancel.ariaPressed, "true", "progress keeps Cancel armed");
  active.snapshot.snapshot.lifecycle_changes = 3;
  livePanel.render(active);
  assert.equal(cancel.ariaPressed, "false", "a Pause and Resume between observations disarm Cancel");
  const lost = withControl(taskWith(liveTask, { review, error:null, sessionKind:"sync-execution", sessionState:"active",
    drainUnavailable:true, recoveryRetry:() => {}}), "running");
  livePanel.render(lost);
  assert.equal(findByClass(livePanel.element, "nami-plan-review__status-title").textContent, "Updates unavailable");
  assert.equal(findByClass(livePanel.element, "nami-plan-review__summary").dataset.status, "error");
  assert.match(findByClass(livePanel.element, "nami-plan-review__status").textContent, /Retry updates/);
  assert.equal(findByDataset(livePanel.element, "control", "pause-resume").disabled, true);
}
{
  // Reload view and Check outcome still work while updates are lost: the lost
  // updates' sentence stands, and a usable one adds its own direction.
  const LOST = "Task updates stopped. Select Retry updates on this task.";
  const DELAYED = "View response delayed. Select Reload view to read its current state.";
  const UNAVAILABLE = "Plan unavailable. Select Reload view to retry.";
  const PENDING = "Original result is still pending. Select Check outcome to observe the original request.";
  const reload = { source: "view", message: cause("view_delayed") };
  const recovery = (checking) => ({ state: "unavailable", canCheck: true, checking, message: cause("outcome_pending") });
  const lost = (fields, review = null) => withControl(taskWith(liveTask, { error: null, sessionKind: "sync-execution",
    sessionState: "active", drainUnavailable: true, recoveryRetry: () => {}, review, ...fields }), "running");
  const loaded = (changes, fields = {}) => lost(fields, { ...liveReview, ...changes });
  const unread = { sessionKind: "sync-plan", executionExists: false, sessionState: "completed", sessionReleased: true };
  const failed = { ...unread, error: cause("plan_unavailable") };
  for (const [name, value, status, control, enabled] of [
    ["read, neither", loaded({}), LOST],
    ["read, Reload", loaded({ reload }), `${LOST} ${DELAYED}`, "reload", true],
    ["read, Reload while it reads", loaded({ reload }, { reviewLoading: true }), LOST, "reload", false],
    ["read, Check", loaded({ recovery: recovery(false) }), `${LOST} ${PENDING}`, "check", true],
    ["read, Check while it checks", loaded({ recovery: recovery(true) }), LOST, "check", false],
    ["read, a Pause to check", loaded({}, { executionControlAttempt: { actionName: "pause", pending: true, accepted: false,
      sessionId: liveTask.snapshot.sessionId, recovery: recovery(false) } }), `${LOST} ${PENDING}`, "check", true],
    ["unread, neither", lost(unread), LOST],
    ["unread, Reload", lost(failed), `${LOST} ${UNAVAILABLE}`, "reload", true],
    ["unread, Reload while it reads", lost({ ...failed, reviewLoading: true }), LOST, "reload", false],
    ["unread, a Reload the unreleased session would defer", lost({ ...failed, sessionReleased: false }), LOST, "reload", true],
    ["unread, Check", lost({ ...unread, planSelection: { actionName: "selection", recovery: recovery(false) } }),
      `${LOST} ${PENDING}`, "check", true],
    ["unread, Check while it checks", lost({ ...unread, planSelection: { actionName: "selection", recovery: recovery(true) } }),
      LOST, "check", false],
  ]) {
    livePanel.render(value);
    assert.equal(findByClass(livePanel.element, "nami-plan-review__status").textContent, status, name);
    assertReviewDirections(livePanel.element);
    for (const each of ["check", "reload"]) {
      const button = findByDataset(livePanel.element, "control", each);
      assert.deepEqual([button.hidden, button.hidden || !button.disabled], [each !== control, each !== control || enabled], `${name}: ${each}`);
    }
  }
  livePanel.render(loaded({ reload }, { close: { state: "sending", recovery: null } }));
  assert.doesNotMatch(findByClass(livePanel.element, "nami-plan-review__status").textContent, /Reload view/,
    "a task that is closing reads nothing");
  // The host refuses a replaced task everything but Close, so its page directs to neither, read or not.
  for (const value of [loaded({ reload }), loaded({ recovery: recovery(false) }), lost(failed),
    lost({ ...unread, planSelection: { actionName: "selection", recovery: recovery(false) } })]) {
    livePanel.render(value, { unclosedNotice: cause("replace_unclosed", { action: "Close" }) });
    assert.deepEqual([findByClass(livePanel.element, "nami-plan-review__status").textContent,
      findByDataset(livePanel.element, "control", "reload").hidden], [LOST, true], "a replaced task names neither control");
  }
}
livePanel.render(liveTask);
assert.doesNotMatch(findByClass(livePanel.element, "nami-plan-review__status").textContent, /paused|Pausing|Canceling/);
livePanel.dispose();

{
  const edgeCalls = [];
  const edgePanel = createPlanReviewPanel({...callbacks,
    onWindow: (...args) => edgeCalls.push(args)});
  const edgeBody = findByClass(edgePanel.element, "nami-plan-review__list");
  edgeBody.clientHeight = (16 * ROW_HEIGHT) + ROW_HEIGHT;
  const edgeWindow = (offset, count = 256) => ({...review.window, offset, total: 1000,
    rows: Array.from({length: count}, (_, index) => ({...row,
      node_id: `node-${(index + 1).toString(16).padStart(32, "0")}`,
      visible_index: offset + index}))});
  const edgeReview = {...review, window: edgeWindow(0), follow: null};
  const edgeTask = taskWith(task, { review: edgeReview});
  edgePanel.render(edgeTask);
  document.defaultView.flushAnimationFrame();
  const scroll = (index) => {
    edgeBody.scrollTop = index * ROW_HEIGHT;
    edgeBody.dispatch("scroll");
    document.defaultView.flushAnimationFrame();
  };
  scroll(175);
  assert.equal(edgeCalls.length, 0);
  scroll(176);
  assert.equal(edgeCalls.at(-1)[1], 144, "Plan prefetch starts with 64 rows ahead");
  const settled = edgeCalls.at(-1)[3];
  scroll(180);
  assert.equal(edgeCalls.length, 1, "covered movement retains the early read");
  edgeReview.window = edgeWindow(144);
  edgeCalls.at(-1)[2](edgeReview.window);
  edgePanel.render(edgeTask);
  settled();
  document.defaultView.flushAnimationFrame();
  assert.equal(edgeCalls.length, 1, "32 trailing rows never trigger reverse prefetch");
  scroll(179);
  assert.equal(edgeCalls.at(-1)[1], 0, "upward placement puts 32 rows behind travel");
  scroll(330);
  assert.equal(edgeCalls.at(-2)[1], null, "reversal retires the old request first");
  assert.equal(edgeCalls.at(-1)[1], 298);
  edgeCalls.at(-1)[3]();
  const failedCount = edgeCalls.length;
  scroll(330);
  assert.equal(edgeCalls.length, failedCount, "settled read cannot loop at rest");
  scroll(331);
  const shortSettled = edgeCalls.at(-1)[3];
  edgeReview.window = edgeWindow(320, 12);
  edgeCalls.at(-1)[2](edgeReview.window);
  edgePanel.render(edgeTask);
  shortSettled();
  document.defaultView.flushAnimationFrame();
  const shortCount = edgeCalls.length;
  scroll(331);
  assert.equal(edgeCalls.length, shortCount, "short reply does not refill at rest");
  edgeReview.window = {...edgeWindow(100), view_revision: 1};
  edgePanel.render(edgeTask);
  document.defaultView.flushAnimationFrame();
  assert.equal(edgeCalls.length, shortCount, "a changed view does not inherit downward edge intent");
  scroll(332);
  assert.equal(edgeCalls.at(-1)[1], 300, "new user travel resumes prefetch in the replacement view");
  edgeCalls.at(-1)[3]();
  edgeReview.window = {...edgeWindow(744, 12), view_revision: 2};
  edgePanel.render(edgeTask);
  scroll(984);
  assert.equal(edgeCalls.at(-1)[1], 952, "short tail page cannot pin requests to total minus 256");
  const tailSettled = edgeCalls.at(-1)[3];
  edgeReview.window = {...edgeWindow(952, 48), view_revision: 2};
  edgeCalls.at(-1)[2](edgeReview.window);
  edgePanel.render(edgeTask);
  tailSettled();
  document.defaultView.flushAnimationFrame();
  const tailCount = edgeCalls.length;
  scroll(984);
  assert.equal(edgeCalls.length, tailCount, "settled tail coverage does not loop");
  scroll(985);
  assert.equal(edgeCalls.length, tailCount, "complete tail does not prefetch beyond the sequence");
  edgePanel.dispose();
}

const resizeCalls = [];
const resizePanel = createPlanReviewPanel({
  ...callbacks, onWindow: (_review, offset) => resizeCalls.push(offset),
});
const resizeBody = findByClass(resizePanel.element, "nami-plan-review__list");
const resizeGrid = findByClass(resizePanel.element, "nami-file-list__grid");
const resizeHeader = findByClass(resizePanel.element, "nami-file-list__header");
// The table observes its viewport from the first render; disposal disconnects it.
const resizeObservers = () => document.defaultView.observers.filter((observer) => observer.observed === resizeBody);
const triggerResize = () => {
  for (const observer of document.defaultView.observers) {
    if (observer.observed === resizeBody) observer.trigger();
  }
};
// A review this panel opens first: the shared record's left viewport is another panel's.
const resizeTask = taskWith(task, { review: { ...review } });
for (const cell of resizeHeader.children) cell.measuredWidth = 0;
resizePanel.render(resizeTask);
document.defaultView.flushAnimationFrame();
assert.equal(resizeGrid.dataset.columnsFrozen, undefined,
  "an unlaid-out table does not retain zero column widths");
const fittedWidths = [32, 320, 128, 112, 100, 112, 256];
resizeHeader.children.forEach((cell, index) => { cell.measuredWidth = fittedWidths[index]; });
triggerResize();
document.defaultView.flushAnimationFrame();
assert.equal(resizeGrid.style.getPropertyValue("--nami-file-column-size"), "100.000px",
  "first visible layout freezes fitted non-filename widths without a gesture");
assert.equal(resizeGrid.style.getPropertyValue("--nami-file-column-notes"), "256.000px");
assert.equal(resizeGrid.style.getPropertyValue("--nami-file-column-name"), "",
  "Filename retains its flexible track");
resizeHeader.children[4].measuredWidth = 180;
resizePanel.render(resizeTask);
assert.equal(resizeGrid.style.getPropertyValue("--nami-file-column-size"), "100.000px",
  "ordinary renders retain the first fitted layout");
resizePanel.dispose();
resizePanel.render(resizeTask);
document.defaultView.flushAnimationFrame();
assert.equal(resizeGrid.style.getPropertyValue("--nami-file-column-size"), "100.000px",
  "a reused panel retains its column widths");
resizeBody.clientHeight = (700) + ROW_HEIGHT;
triggerResize();
document.defaultView.flushAnimationFrame();
assert.deepEqual(resizeCalls, [0], "reused review observes newly visible rows after resize");
assert.equal(resizeObservers().length, 1, "reused review observes its current body once");
const resizeObserver = resizeObservers()[0];
const observedAfterReuse = resizeObserver.observeCount;
resizePanel.render(resizeTask);
assert.equal(resizeObserver.observeCount, observedAfterReuse,
  "re-rendering one active review does not add another observation");
resizeBody.clientHeight = (0) + ROW_HEIGHT;
resizePanel.dispose();
resizePanel.render(resizeTask);
document.defaultView.flushAnimationFrame();
resizeBody.clientHeight = (700) + ROW_HEIGHT;
triggerResize();
document.defaultView.flushAnimationFrame();
assert.deepEqual(resizeCalls, [0, 0], "another reuse responds to the next viewport resize");
triggerResize();
document.defaultView.flushAnimationFrame();
assert.deepEqual(resizeCalls, [0, 0], "one settled resize does not duplicate the window read");
resizePanel.dispose();
const timePanel = createPlanReviewPanel(callbacks);
const timeReview = { ...review,
  summary: { ...summary, highlight_focus_node_id: row.node_id, highlight_revision: 1 },
};
const timeTask = taskWith(task, { review: timeReview });
// A missing or unshowable time reads "—" in its cell; Details omits an absent
// time and reads "Unavailable" for one it cannot show.
for (const [mtime, expected, detail = expected] of [["0", "1970-01-01 00:00"],
  ["9223372019999999999", "2262-04-11 23:46"],
  ["9223372036854775807", "2262-04-11 23:47"], [null, "—", null],
  ["99999999999999999999999", "—", "Unavailable"]]) {
  timeReview.window = { ...review.window, rows: [{ ...row, mtime_ns: mtime }] };
  timePanel.render(timeTask);
  const modifiedCell = findByClass(timePanel.element, "nami-plan-row__modified");
  assert.equal(modifiedCell.textContent, expected);
  assert.equal(modifiedCell.title ?? "", expected === "—" ? "" : expected, "only a real time has a tooltip");
  const timeFacts = findByClass(timePanel.element, "nami-plan-review__detail-body").children;
  const modifiedTerm = timeFacts.findIndex((value) => value.tagName === "DT" && value.textContent === "Modified");
  assert.equal(modifiedTerm === -1 ? null : timeFacts[modifiedTerm + 1].textContent, detail);
}
// Only null or undefined is missing: a zero-byte item shows its size.
timeReview.window = { ...review.window, rows: [{ ...row, size: 0 }] };
timePanel.render(timeTask);
const zeroFacts = findByClass(timePanel.element, "nami-plan-review__detail-body").children;
assert.deepEqual([findByClass(timePanel.element, "nami-file-row__size").textContent,
  zeroFacts[zeroFacts.findIndex((value) => value.tagName === "DT" && value.textContent === "Size") + 1]?.textContent],
["0 B", "0 B"], "a zero size is a value, not a missing one");
timePanel.dispose();
const contextCalls = [];
const contextPanel = createPlanReviewPanel({ ...Object.fromEntries(Object.keys(callbacks)
  .map((name) => [name, (...args) => contextCalls.push([name, ...args])])) });
const contextReview = { ...review, pending: null,
  summary: { ...summary, selection_state: "reviewing", highlight_focus_node_id: null },
  window: { ...review.window, rows: [row, notice] } };
const contextTask = taskWith(task, { review: contextReview, executionAttempt: null, close: null });
contextPanel.render(contextTask);
const contextRow = () => findByDataset(contextPanel.element, "nodeId", row.node_id);
const contextRoot = findByClass(contextPanel.element, "nami-plan-review__rows");
const contextPopup = findByClass(contextPanel.element, "nami-row-menu");
function ownedContext(target, type, fields = {}) {
  let prevented = false, stopped = false;
  target.dispatch(type, {...fields,
    preventDefault() { prevented = true; }, stopPropagation() { stopped = true; }});
  assert.equal(prevented, true, "owned context gestures suppress browser fallback");
  assert.equal(stopped, true, "owned context gestures do not reach another owner");
}
const pointerMenu = () => ownedContext(contextRow(), "contextmenu", {clientX: 1279, clientY: 799});
pointerMenu();
assert.equal(contextCalls.length, 0, "opening a row menu sends no command");
assert.deepEqual(contextPopup.children.map((item) => item.textContent), ["Show details", "Select", "Collapse"]);
assert.equal(contextPopup.style.getPropertyValue("left"), "1172px");
assert.equal(contextPopup.style.getPropertyValue("top"), "760px");
contextPopup.dispatch("keydown", {key: "End"});
assertSameNode(document.activeElement, contextPopup.children[2]);
contextPopup.dispatch("keydown", {key: "ArrowDown"});
assertSameNode(document.activeElement, contextPopup.children[0]);
contextPopup.dispatch("keydown", {key: "Home"});
contextPopup.children[1].dispatch("click");
assert.deepEqual(contextCalls.at(-1), ["onSelect", contextReview, row, true]);
assert.equal(contextPopup.hidden, true);
pointerMenu();
contextPopup.children[0].dispatch("click");
assert.deepEqual(contextCalls.at(-1), ["onHighlight", contextReview, "replace", row.node_id]);
assert.equal(findByClass(contextPanel.element, "nami-plan-review__diagnostics").hidden, false);
contextRoot.dispatch("keydown", {key: "F10", shiftKey: true, target: contextRoot});
assert.equal(contextPopup.hidden, false, "Shift+F10 on the tree root opens the active row's menu");
contextPopup.dispatch("keydown", {key: "Escape"});
assert.equal(contextPopup.hidden, true);
assertSameNode(document.activeElement, contextRoot, "Escape returns focus to the tree root");
contextRoot.dispatch("keydown", {key: "ContextMenu", target: contextRoot});
assert.equal(contextPopup.hidden, false, "the Menu key on the tree root opens the active row's menu");
let trappedTab = false;
contextPopup.dispatch("keydown", {key: "Tab", preventDefault() { trappedTab = true; }});
assert.equal(trappedTab, false, "Tab closes the menu without trapping navigation");
assert.equal(contextPopup.hidden, true);
pointerMenu();
const staleSelect = contextPopup.children[1];
contextTask.attempts.close = {state:"sending"};
contextPanel.render(contextTask);
const beforeStale = contextCalls.length;
pointerMenu();
ownedContext(contextRoot, "keydown", {key: "ContextMenu", target: contextRoot});
assert.equal(contextPopup.hidden, true);
staleSelect.dispatch("click");
assert.equal(contextCalls.length, beforeStale, "retired menu buttons cannot dispatch");
assert.equal(contextPopup.hidden, true);
contextTask.attempts.close = null;
const contextExecutionSessionId = contextTask.snapshot.executionSessionId;
contextPanel.render(contextTask);
pointerMenu();
const acceptedSelect = contextPopup.children[1];
assert.equal(acceptedSelect.dataset.action, "row-selection");
taskAssign(contextTask, {executionSessionId: "e".repeat(32)});
const beforeAccepted = contextCalls.length;
acceptedSelect.dispatch("click");
assert.equal(contextCalls.length, beforeAccepted, "a menu opened before an accepted execution cannot select");
contextPopup.dispatch("keydown", {key: "Escape"});
contextPanel.render(contextTask);
pointerMenu();
assert.equal(contextPopup.children.some((item) => item.dataset.action === "row-selection"), false,
  "an accepted execution's rows offer no selection, whatever summary is shown");
contextPopup.dispatch("keydown", {key: "Escape"});
taskAssign(contextTask, {executionSessionId: contextExecutionSessionId});
// An Execute attempt opened after the menu also retires its Select.
contextPanel.render(contextTask);
pointerMenu();
const attemptSelect = contextPopup.children[1];
assert.equal(attemptSelect.dataset.action, "row-selection");
contextTask.attempts.executionAttempt = { state: "uncertain",
  recovery: { state: "fixed-unknown", canCheck: false, checking: false, message: null } };
const beforeAttempt = contextCalls.length;
attemptSelect.dispatch("click");
assert.equal(contextCalls.length, beforeAttempt, "a menu opened before an Execute attempt cannot select");
contextPopup.dispatch("keydown", {key: "Escape"});
contextTask.attempts.executionAttempt = null;
contextReview.summary.selection_state = "committed";
contextPanel.render(contextTask);
pointerMenu();
assert.equal(contextPopup.children.some((item) => item.dataset.action === "row-selection"), false);
contextPopup.dispatch("keydown", {key: "Escape"});
const noticeElement = findByDataset(contextPanel.element, "nodeId", notice.node_id);
noticeElement.dispatch("contextmenu", {clientX: 200, clientY: 200});
assert.deepEqual(contextPopup.children.map((item) => item.textContent), ["Show details"]);
contextPopup.children[0].dispatch("click");
assert.deepEqual(contextCalls.at(-1), ["onHighlight", contextReview, "replace", notice.node_id]);
{
  // A scroll that is not the user's, such as Follow's, keeps an open row menu
  // open on its anchor, a pointer-opened one at its offset; a wheel outside
  // the menu is the user's scroll and closes it, returning focus to the list.
  const anchor = contextRow();
  let anchorTop = 200;
  anchor.getBoundingClientRect = () => ({left: 16, right: 116, width: 100, height: 32, top: anchorTop, bottom: anchorTop + 32});
  ownedContext(anchor, "contextmenu", {clientX: 50, clientY: 210});
  const item = document.activeElement;
  assertSameNode(item, contextPopup.children[0]);
  const placedTop = Number.parseFloat(contextPopup.style.getPropertyValue("top"));
  assert.equal(placedTop, 210);
  anchorTop -= 24;
  document.dispatch("scroll", {target: contextRoot});
  assert.equal(contextPopup.hidden, false, "a scroll without user input keeps the row menu open");
  assertSameNode(document.activeElement, item, "the open menu keeps focus on its item");
  assert.equal(Number.parseFloat(contextPopup.style.getPropertyValue("top")), placedTop - 24,
    "the menu moves with its anchor");
  assert.equal(contextPopup.style.getPropertyValue("left"), "50px");
  document.dispatch("wheel", {target: contextRoot});
  assert.equal(contextPopup.hidden, true, "a wheel outside the menu closes it");
  assertSameNode(document.activeElement, contextRoot, "a wheel that closes a focused menu returns focus to the list");
  // A menu whose anchor the page removed or replaced closes on the next scroll
  // or render instead of floating, returning the focus it held to the list.
  for (const closing of ["scroll", "render"]) {
    ownedContext(anchor, "contextmenu", {clientX: 50, clientY: 210});
    assert.equal(contextPopup.hidden, false);
    anchor.isConnected = false;
    if (closing === "scroll") document.dispatch("scroll", {target: contextRoot});
    else contextPanel.render(contextTask);
    delete anchor.isConnected;
    assert.equal(contextPopup.hidden, true, `a ${closing} after the menu's row left the page closes the menu`);
    assertSameNode(document.activeElement, contextRoot, `a ${closing} that closes an unanchored menu returns focus`);
  }
  delete anchor.getBoundingClientRect;
}
for (const dismissal of ["pointerdown", "visibilitychange", "blur", "resize", "focusout"]) {
  pointerMenu();
  const focus = document.activeElement;
  if (dismissal === "focusout") contextPopup.dispatch(dismissal, {relatedTarget: null});
  else if (["blur", "resize"].includes(dismissal)) document.defaultView.dispatch(dismissal);
  else {
    document.hidden = dismissal === "visibilitychange";
    document.dispatch(dismissal, {target: contextPanel.element});
    document.hidden = false;
  }
  assert.equal(contextPopup.hidden, true, `${dismissal} dismisses the context menu`);
  assertSameNode(document.activeElement, focus, "external dismissal does not steal focus");
}
pointerMenu();
const retiredContextRow = contextRow();
const heldContextWindow = contextReview.window;
contextReview.window = { ...heldContextWindow, rows: [{ ...row, selection: row.selection === "selected" ? "unselected" : "selected" }, notice] };
contextPanel.render(contextTask);
assert.equal(contextPopup.hidden, true, "a row whose selection changed retires the menu");
assertSameNode(document.activeElement, contextRoot, "a menu closed by reconcile while focused returns focus to the list");
contextReview.window = heldContextWindow;
contextPanel.render(contextTask);
pointerMenu();
contextReview.window = { ...heldContextWindow, rows: [notice] };
contextPanel.render(contextTask);
assert.equal(contextPopup.hidden, true, "a window without the row retires the menu");
contextReview.window = { ...heldContextWindow, rows: structuredClone(heldContextWindow.rows) };
contextPanel.render(contextTask);
const beforeRetired = contextCalls.length;
ownedContext(retiredContextRow, "contextmenu", {clientX: 200, clientY: 200});
assert.equal(contextPopup.hidden, true);
assert.equal(contextCalls.length, beforeRetired);
contextReview.window = heldContextWindow;
contextPanel.render(contextTask);
pointerMenu();
const menuFocus = document.activeElement;
const menuPosition = [contextPopup.style.getPropertyValue("left"), contextPopup.style.getPropertyValue("top")];
ownedContext(contextPopup, "contextmenu", {clientX: 0, clientY: 0});
assertSameNode(document.activeElement, menuFocus);
assert.deepEqual([contextPopup.style.getPropertyValue("left"), contextPopup.style.getPropertyValue("top")], menuPosition);
assert.equal(contextCalls.length, beforeRetired);
assert.equal(contextPopup.hidden, false);
contextPanel.dispose();
assert.equal(contextPopup.hidden, true, "dispose closes an open row menu");
const { createRowMenu } = await import(rowMenuUrl);
const emptyOwner = document.createElement("div");
const emptyMenu = createRowMenu(emptyOwner);
for (const [actions, isCurrent] of [[[], () => true],
    [[{id: "never", label: "Never", run() { throw new Error("stale action ran"); }}], () => false]]) {
  for (const type of ["contextmenu", "keydown"]) {
    let prevented = false, stopped = false;
    emptyMenu.open({type, preventDefault() { prevented = true; }, stopPropagation() { stopped = true; }},
      emptyOwner, emptyOwner, actions, isCurrent);
    assert.equal(prevented, true);
    assert.equal(stopped, true);
    assert.equal(findByClass(emptyOwner, "nami-row-menu").hidden, true);
  }
}
emptyMenu.dispose();

// Exercise real input capture, viewport admission and app adoption together.
const shellNodes = new Map();
document.querySelector = (key) => {
  if (!shellNodes.has(key)) shellNodes.set(key, document.createElement("div"));
  return shellNodes.get(key);
};
document.body = document.createElement("body");
globalThis.window = { ...document.defaultView, chrome: { webview: {} } };
const scrollSummary = {...summary, highlight_revision: 0,
  highlight_focus_node_id: null, highlight_focus_visible_index: null,
  execution: review.window.execution};
const scrollWindow = (offset) => ({...review.window, disposition: "current",
  view_revision: 0, highlight_revision: 0, offset, total: 1000,
  rows: Array.from({length: 256}, (_, index) => ({...row,
    node_id: `node-${(offset + index).toString(16).padStart(32, "0")}`,
    visible_index: offset + index, is_container: false, row_kind: "operation", expanded: null,
  })),
});
let scrollReply = null;
let highlightReply = null;
const scrollReads = [];
const inputHighlights = [];
const inputSelections = [];
const inputViews = [];
// Unset, an anchor read fails, as it did before this harness answered it.
let planAnchorReply = () => Promise.reject(new Error("unused bridge command"));
let acceptSetup, acceptStart, delayStart, loadingStarts = 0;
const rereadId = `task-${"a".repeat(32)}`;
const executionId = "c".repeat(32);
globalThis.planScrollHarness = {
  planAgain: async () => ({task_id: "task-" + "d".repeat(32), request_id: "d".repeat(32), session_id: "e".repeat(32)}),
  prepareSetup: () => new Promise((resolve) => { acceptSetup = resolve; }),
  admitLocation: async (purpose) => ({purpose, choice_id: purpose, display: purpose, continuation_id: null}),
  startPlan: (...args) => { delayStart = args.at(-1); loadingStarts += 1; return new Promise((resolve) => { acceptStart = resolve; }); },
  openPlanView: () => Promise.resolve(scrollSummary),
  getPlanWindow: (...args) => {
    scrollReads.push(args);
    return scrollReply?.promise ?? Promise.resolve(scrollWindow(0));
  },
  mutatePlanHighlight: (...args) => {
    inputHighlights.push(args);
    return highlightReply.promise;
  },
  mutatePlanSelection: (...args) => {
    inputSelections.push(args);
    return Promise.resolve(scrollTask.review.review.summary);
  },
  updatePlanView: (...args) => {
    inputViews.push(args);
    return Promise.resolve(scrollTask.review.review.summary);
  },
  getPlanAnchor: (...args) => planAnchorReply(...args),
};
const scrollOverrides = {
  ...await reviewProbeAssets(assetRoot, "panel, planCallbacks, readPlan"),
  "bridge.js": viewportBridgeSource("planScrollHarness", [
    {task_id: summary.task_id, session_id: "4".repeat(32), session_state: "completed",
      session_released: true, task_kind: "sync-plan", request_id: summary.request_id,
      plan_request_id: summary.request_id, execution_session_id: null, session_kind: "sync-plan"},
    {task_id: rereadId, session_id: executionId, session_state: "active", session_released: false,
      task_kind: "sync-plan", request_id: executionId, plan_request_id: "b".repeat(32),
      session_kind: "sync-execution", execution_session_id: executionId},
  ]),
  "plan_review.js": `export * from ${JSON.stringify(modules.url("plan_review.js"))};`,
  "setup.js": viewportSetup,
  "inventory_review.js": "export const createInventoryReviewPanel = () => ({ element: document.createElement('div'), dispose() {} });",
  "task_status.js": `export * from ${JSON.stringify(modules.url("task_status.js"))};`,
  "review_status.js": `export * from ${JSON.stringify(modules.url("review_status.js"))};`,
  ...viewportShell,
  "appearance.js": "export const installAppearanceReceiver = () => {};",
  "theme.js": "export const installCombobox = () => ({}); export const installThemeCombobox = () => ({}); export const installThemeSelector = () => ({ refresh() {} });",
  "settings.js": "export const installSetupDefaults = () => ({ open() {} });",
  "about.js": "export const installAboutNotices = () => ({ element: document.createElement('dialog') });",
  "execution_confirmation.js": "export const createExecutionConfirmation = () => ({ element: document.createElement('dialog') });",
};
const scrollModules = await assetModules(assetRoot, scrollOverrides);
const { reviewProbe: scrollApp } = await scrollModules.load("app.js");
// Hold the real start path at setup admission, then at the original start
// receipt. The packaged router and renderer must show the same blank shell.
const probe = globalThis.viewport;
await new Promise((resolve) => setImmediate(resolve));
const loadingTask = probe.task(blank.task_id);
const loadingOptions = loadingTask.attempts.start.form.options;
probe.pages.setup.onEdit("source", "C:\\source");
probe.pages.setup.onEdit("target", "D:\\target");
probe.pages.setup.onStartPlan();
const loadingPane = () => findByClass(scrollApp.panel.element, "nami-plan-review");
assert.equal(findByClass(loadingPane(), "nami-plan-review__status-title").textContent, "Checking folders");
assert.equal(findByClass(loadingPane(), "nami-plan-review__rows").children.length, 0);
assert.equal(findByClass(loadingPane(), "nami-plan-review__table-card").hidden, false);
assert.equal(findByClass(loadingPane(), "nami-plan-review__progress").classList.contains("nami-progress--indeterminate"), true);
assert.equal(findAction(loadingPane(), "execute").disabled, true);
for (let count = 0; count < 20 && typeof acceptSetup !== "function"; count += 1) await Promise.resolve();
assert.equal(typeof acceptSetup, "function", "the loading attempt reaches setup preparation");
acceptSetup(loadingOptions);
for (let index = 0; index < 12; index += 1) await Promise.resolve();
assert.equal(findByClass(loadingPane(), "nami-plan-review__status-title").textContent, "Planning");
assert.equal(findByClass(loadingPane(), "nami-plan-review__rows").children.length, 0);
let loadingChecks = 0;
delayStart({canCheck: true, checking: false, message: cause("outcome_delayed"), check: async () => {
  loadingChecks += 1;
  acceptStart({task_id: loadingTask.id, request_id: summary.request_id, session_id: "9".repeat(32)});
}});
const submitting = loadingTask.attempts.start.form;
// A fixed outcome is a separate rendering case. The live submission remains checkable.
scrollApp.panel.render(taskWith(loadingTask, { form: { ...submitting,
  attempt: { ...submitting.attempt, running: false } } }));
assert.equal(findByClass(loadingPane(), "nami-plan-review__status-title").textContent, "Outcome unknown");
assert.equal(findByClass(loadingPane(), "nami-plan-review__progress").classList.contains("nami-progress--indeterminate"), false);
assert.equal(findAction(loadingPane(), "retry-outcome").disabled, true);
scrollApp.panel.render(loadingTask);
findAction(loadingPane(), "retry-outcome").dispatch("click");
await new Promise((resolve) => setImmediate(resolve));
assert.equal(loadingChecks, 1);
assert.equal(loadingStarts, 1, "Check outcome never resubmits the start");
assert.equal(loadingTask.snapshot.planRequestId, summary.request_id);
assert.ok(loadingTask.review.review, "only the complete review publishes rows");
assert.equal(findByClass(loadingPane(), "nami-plan-review__rows").children.length > 0, true);
const scrollTask = probe.task(summary.task_id);
const settleScroll = async () => { for (let index = 0; index < 20; index += 1) await Promise.resolve(); };
probe.select(scrollTask.id);
await settleScroll();
assert.ok(scrollTask.review.review, "the real app must open the Plan review before input");
const scrollReview = scrollTask.review.review;
{
  const oldSummary = scrollReview.summary;
  const rangeSummary = {...oldSummary, highlight_revision: 7,
    highlight_anchor_node_id: scrollReview.window.rows[1].node_id,
    highlight_focus_node_id: scrollReview.window.rows[3].node_id};
  scrollReview.summary = rangeSummary;
  scrollReview.localNodeId = rangeSummary.highlight_focus_node_id;
  scrollReview.stagedRevision = 7;
  const offRange = scrollReview.window.rows[10];
  const highlightsBefore = inputHighlights.length;
  scrollApp.planCallbacks.onSelect(scrollReview, offRange, false);
  await settleScroll();
  assert.equal(inputHighlights.length, highlightsBefore, "an off-range checkbox does not clear or otherwise mutate highlighting");
  assert.deepEqual(inputSelections.at(-1).slice(0, 5),
    [scrollTask.id, rangeSummary.view_revision, rangeSummary.selection_revision, offRange.node_id, false],
    "the checkbox sends only its membership change with the displayed selection revision");
  assert.equal(scrollReview.summary.highlight_revision, 7);
  assert.equal(scrollReview.summary.highlight_anchor_node_id, rangeSummary.highlight_anchor_node_id);
  assert.equal(scrollReview.summary.highlight_focus_node_id, rangeSummary.highlight_focus_node_id);
  await settleScroll();
  assert.notEqual(scrollReview.planDetail, null,
    "a selection change on a focused row rereads its detail, though a selection is pending");
  scrollReview.summary = oldSummary;
  scrollReview.stagedRevision = scrollReview.localNodeId = null;
}
const scrollPane = findByClass(scrollApp.panel.element, "nami-plan-review");
const scrollViewport = findByClass(scrollPane, "nami-plan-review__list");
scrollViewport.clientHeight = (16 * ROW_HEIGHT) + ROW_HEIGHT;
const inputScroll = (name, index) => {
  const event = {target: scrollViewport};
  document.dispatch(name, event);
  scrollPane.dispatch(name, event);
  scrollViewport.dispatch(name, event);
  scrollViewport.scrollTop = index * ROW_HEIGHT;
  scrollViewport.dispatch("scroll");
  document.defaultView.flushAnimationFrame();
};
{
  // BUG-0391: a fresh list with no highlight, scrolled by a scroll that is not
  // the user's. Focus marks the first fully visible row, 41; Down names row 42
  // and its reply paints there, with no scroll to the top.
  const keys = findByClass(scrollPane, "nami-plan-review__rows");
  const nodeIndex = (nodeId) => Number.parseInt(nodeId.slice(5), 16);
  scrollReview.summary = scrollSummary;
  scrollViewport.scrollTop = 0;
  scrollViewport.dispatch("scroll");
  scrollReview.window = scrollWindow(0);
  scrollApp.panel.render(scrollTask);
  document.defaultView.flushAnimationFrame();
  scrollViewport.scrollTop = 41 * ROW_HEIGHT;
  scrollViewport.dispatch("scroll");
  document.defaultView.flushAnimationFrame();
  await settleScroll();
  // Focus reaches the list without scrolling it, as Tab does.
  keys.focus({preventScroll: true});
  keys.dispatch("focus");
  const marked = keys.children.find((child) => child.id === keys.getAttribute("aria-activedescendant"));
  assert.equal(marked?.dataset.nodeId, scrollWindow(0).rows[41].node_id, "BUG-0391: focus marks the first fully visible row");
  const before = inputHighlights.length;
  keys.dispatch("keydown", {key: "ArrowDown"});
  await settleScroll(); await scrollReview.highlightQueue; await settleScroll();
  document.defaultView.flushAnimationFrame();
  assert.equal(inputHighlights.length, before);
  assert.equal(scrollReview.localNodeId, scrollWindow(0).rows[42].node_id, "BUG-0391: Down marks row 42");
  assert.equal(keys.children.find((child) => child.id === keys.getAttribute("aria-activedescendant"))?.dataset.nodeId,
    scrollWindow(0).rows[42].node_id, "BUG-0391: the active row follows the painted reply");
  assert.equal(scrollViewport.scrollTop, 41 * ROW_HEIGHT, "BUG-0391: no scroll to the top");
  scrollReply = null;
}
for (const name of ["wheel", "pointerdown", "touchstart"]) {
  scrollViewport.scrollTop = 0;
  scrollViewport.dispatch("scroll");
  scrollReview.window = scrollWindow(0);
  scrollApp.panel.render(scrollTask);
  document.defaultView.flushAnimationFrame();
  let resolve;
  scrollReply = {promise: new Promise((accept) => { resolve = accept; })};
  const readsBefore = scrollReads.length;
  for (const index of [176, 180, 184, 188, 192]) inputScroll(name, index);
  assert.equal(scrollReads.length, readsBefore + 1, `${name} retains one physical read`);
  const response = scrollWindow(144);
  resolve(response);
  await settleScroll();
  assert.equal(scrollReview.window, response, `${name} accepts the useful delayed window during input`);
  assert.equal(scrollViewport.scrollTop, 192 * ROW_HEIGHT);
  assert.equal(scrollReview.keyboardRevealWindow, null);
  document.defaultView.flushAnimationFrame();
  assert.equal(scrollReads.length, readsBefore + 1, `${name} does not replace an accepted covering read`);
  scrollReply = null;
  const highlightBefore = inputHighlights.length;
  const keyRow = findByClass(scrollPane, "nami-plan-review__rows");
  findByDataset(keyRow, "nodeId", response.rows[48].node_id).dispatch("click");
  keyRow.dispatch("keydown", {key: "ArrowDown"});
  await settleScroll();
  assert.equal(scrollReview.localNodeId, response.rows.find((value) => value.visible_index === 193).node_id);
  for (let index = 0; index < 10; index += 1) keyRow.dispatch("keydown", {key: "ArrowDown"});
  assert.equal(scrollReview.localNodeId, response.rows.find((value) => value.visible_index === 203).node_id);
  const focusBefore = document.activeElement;
  inputScroll(name, 192);
  assert.equal(scrollReview.highlightNavigation, null, `${name} retires pending keyboard targets immediately`);
  assert.equal(inputHighlights.length, highlightBefore, "held travel is local");
  assert.equal(scrollReads.length, readsBefore + 1, "loaded travel needs no window");
  assertSameNode(document.activeElement, focusBefore, "input interruption prevents stale focus adoption");
}
{
  // M2-B15 B1: after a view change Plan's active row follows its node, as
  // Inventory's does: the app's read anchors the node in the new view
  // (review_commands.js anchorPlanActive). Sorted, the node keeps the active row and its
  // mark, Space toggles that node and Down names its new index plus one.
  // Filtered out, no row is active: Space toggles nothing and Down starts
  // from the first fully visible row.
  const keys = findByClass(scrollPane, "nami-plan-review__rows");
  const nodeAt = (index) => `node-${index.toString(16).padStart(32, "0")}`;
  const nodeIndex = (nodeId) => Number.parseInt(nodeId.slice(5), 16);
  const activeNode = () => keys.children.find((child) => child.id !== ""
    && child.id === keys.getAttribute("aria-activedescendant"))?.dataset.nodeId ?? null;
  const strictHighlight = globalThis.planScrollHarness.mutatePlanHighlight;
  const strictView = globalThis.planScrollHarness.updatePlanView;
  const originalSummary = scrollReview.summary;
  scrollReview.window = scrollWindow(0);
  scrollViewport.scrollTop = 41 * ROW_HEIGHT;
  scrollApp.panel.render(scrollTask);
  findByDataset(keys, "nodeId", nodeAt(42)).dispatch("click");
  const activeId = activeNode();
  assert.equal(activeId, nodeAt(42), "the earlier step left row 42 active");
  assert.equal(scrollReview.activeNodeId, activeId, "the panel reports the active node to the app");
  let view = null;
  const viewWindow = (offset) => {
    const rows = [];
    for (let index = offset; index < Math.min(view.total, offset + 256); index += 1) {
      rows.push({...scrollWindow(0).rows[0], node_id: nodeAt(view.node(index)), visible_index: index, highlighted: false});
    }
    return {...scrollWindow(0), view_revision: view.revision, highlight_revision: scrollReview.summary.highlight_revision,
      offset, total: view.total, rows};
  };
  globalThis.planScrollHarness.updatePlanView = () => Promise.resolve({...scrollReview.summary,
    view_revision: view.revision, visible_row_count: view.total});
  // As the server does (plan_review.py anchor()), a node the view hides
  // resolves to its nearest visible ancestor, when it has one.
  planAnchorReply = (_task, revision, nodeId) => {
    if (view.anchorFails === nodeIndex(nodeId)) return Promise.reject(new Error("anchor unavailable"));
    const index = view.index(nodeIndex(nodeId));
    const ancestor = index === null ? view.ancestor ?? null : null;
    return Promise.resolve({disposition: "current", view_revision: revision,
      node_id: index !== null ? nodeId : ancestor === null ? null : nodeAt(ancestor),
      index: index !== null ? index : ancestor === null ? null : view.index(ancestor)});
  };
  scrollReply = {get promise() { return Promise.resolve(viewWindow(scrollReads.at(-1)[2])); }};
  const sentHighlights = [];
  globalThis.planScrollHarness.mutatePlanHighlight = (...args) => {
    sentHighlights.push(args.slice(3, 5));
    return Promise.reject(new Error("held"));
  };
  // A checkbox click toggles and reports a change, as a native one does, on
  // rows paged in later too.
  const elementPrototype = Object.getPrototypeOf(keys);
  assert.equal(Object.hasOwn(elementPrototype, "click"), false);
  elementPrototype.click = function click() {
    if (this.tagName === "INPUT") { this.checked = !this.checked; this.dispatch("change"); }
  };
  const nativeClicks = () => {};
  const settleAll = async () => {
    for (let index = 0; index < 4; index += 1) {
      await settleScroll(); await scrollReview.highlightQueue.catch(() => {}); document.defaultView.flushAnimationFrame();
    }
  };
  // Sorted: every row moves ten places down.
  view = {revision: originalSummary.view_revision + 1, total: 1000,
    node: (index) => (index + 990) % 1000, index: (node) => (node + 10) % 1000};
  scrollApp.planCallbacks.onViewChange(scrollReview, {sortColumn: "size", sortDirection: "descending"});
  await settleAll();
  assert.equal(scrollReview.summary.view_revision, view.revision);
  assert.equal(activeNode(), activeId, "sorted: the active row follows its node and stays marked");
  // Sorted again: the active node moves to row 900, outside the window, and
  // another node takes its old row 52.
  view = {revision: view.revision + 1, total: 1000,
    node: (index) => index === 900 ? 42 : index === 52 ? 900 : index === 42 ? 52 : index,
    index: (node) => node === 42 ? 900 : node === 900 ? 52 : node === 52 ? 42 : node};
  scrollApp.planCallbacks.onViewChange(scrollReview, {sortColumn: "size", sortDirection: "ascending"});
  await settleAll();
  assert.equal(scrollReview.summary.view_revision, view.revision);
  assert.equal(activeNode(), null, "sorted out of the window: the active node is not marked on another row");
  nativeClicks();
  const selections = inputSelections.length;
  keys.dispatch("keydown", {key: " "});
  await settleAll();
  assert.deepEqual(inputSelections.slice(selections).map((args) => args[3]), [activeId],
    "sorted: Space toggles the active node at its new row, not the row at its old index");
  keys.dispatch("keydown", {key: "ArrowDown"});
  await settleAll();
  assert.equal(scrollReview.localNodeId, nodeAt(view.node(901)),
    "sorted: Down names the row below the node's new index 900");
  scrollReview.message = null;
  keys.dispatch("keydown", {key:"ArrowUp"});
  await settleAll();
  assert.equal(activeNode(), activeId);
  // Filtered: the view leaves out the active node 42 and keeps the others;
  // its anchor resolves to a visible ancestor, row 7, which is not the node.
  view = {revision: view.revision + 1, total: 999, node: (index) => index < 42 ? index : index + 1,
    index: (node) => node === 42 ? null : node < 42 ? node : node - 1, ancestor: 7};
  scrollApp.planCallbacks.onViewChange(scrollReview, {filters: ["copy"]});
  await settleAll();
  assert.equal(scrollReview.summary.view_revision, view.revision);
  assert.equal(activeNode(), null, "filtered out: no row is active");
  assert.equal(walk(keys).some((node) => node.dataset?.active === "true"), false);
  nativeClicks();
  const filteredSelections = inputSelections.length;
  keys.dispatch("keydown", {key: " "});
  await settleAll();
  assert.equal(inputSelections.length, filteredSelections, "filtered out: Space toggles nothing");
  const first = Math.ceil(scrollViewport.scrollTop / ROW_HEIGHT);
  keys.dispatch("keydown", {key: "ArrowDown"});
  await settleAll();
  assert.equal(scrollReview.localNodeId, nodeAt(view.node(first + 1)),
    "filtered out: Down starts from the first fully visible row");
  scrollReview.message = null;
  // Sorted with the anchor read failing: the view change still commits its
  // window, and the active node's place falls to the table's backstop: its
  // old index, now holding another node, is not used, no frame or scroll
  // marks another row (M2-B15 D), and Down starts from the first fully
  // visible row.
  const filtered = view;
  const clickedIndex = first + 2;
  const clicked = filtered.node(clickedIndex);
  findByDataset(keys, "nodeId", nodeAt(clicked)).dispatch("click");
  await settleAll();
  assert.equal(activeNode(), nodeAt(clicked));
  scrollReview.message = null;
  const displaced = filtered.node(100);
  view = {revision: filtered.revision + 1, total: filtered.total, anchorFails: clicked,
    node: (index) => index === 100 ? clicked : index === clickedIndex ? displaced : filtered.node(index),
    index: (node) => node === clicked ? 100 : node === displaced ? clickedIndex : filtered.index(node)};
  scrollApp.planCallbacks.onViewChange(scrollReview, {sortColumn: "size", sortDirection: "descending"});
  await settleAll();
  assert.deepEqual([scrollReview.summary.view_revision, scrollReview.window.view_revision], [view.revision, view.revision],
    "a failing anchor read does not fail the view change");
  assert.equal(activeNode(), null, "anchor failed: neither the old index nor a visible row is marked");
  const unanchoredFirst = Math.ceil(scrollViewport.scrollTop / ROW_HEIGHT);
  keys.dispatch("keydown", {key: "ArrowDown"});
  await settleAll();
  assert.equal(scrollReview.localNodeId, nodeAt(view.node(unanchoredFirst + 1)),
    "anchor failed: Down starts from the first fully visible row");
  assert.deepEqual(sentHighlights, []);
  // Back to the original view for the cases below.
  scrollReview.message = null;
  globalThis.planScrollHarness.mutatePlanHighlight = strictHighlight;
  globalThis.planScrollHarness.updatePlanView = strictView;
  planAnchorReply = () => Promise.reject(new Error("unused bridge command"));
  delete elementPrototype.click;
  scrollReview.summary = originalSummary;
  scrollReview.window = scrollWindow(0);
  scrollReply = null;
  scrollApp.panel.render(scrollTask);
  document.defaultView.flushAnimationFrame();
}
{
  // A manual scroll leaves the active row on the highlight's node. The next
  // Down continues from the active row, even when that row is partly
  // clipped, and its reveal brings the highlight back into view. Shift+Down
  // extends from the anchor to the active row plus one.
  const keys = findByClass(scrollPane, "nami-plan-review__rows");
  const nodeAt = (index) => `node-${index.toString(16).padStart(32, "0")}`;
  const activeNode = () => keys.children.find((child) => child.id !== ""
    && child.id === keys.getAttribute("aria-activedescendant"))?.dataset.nodeId ?? null;
  const highlighted = (focus, revision) => ({...scrollSummary, highlight_revision: revision,
    highlight_anchor_node_id: nodeAt(1), highlight_focus_node_id: nodeAt(focus),
    highlight_focus_visible_index: focus});
  const windowAt = (offset, revision) => ({...scrollWindow(offset), highlight_revision: revision});
  const wheel = (top, offset, revision) => {
    scrollReply = {promise: Promise.resolve(windowAt(offset, revision))};
    const event = {target: scrollViewport};
    document.dispatch("wheel", event);
    scrollViewport.dispatch("wheel", event);
    scrollViewport.scrollTop = top;
    scrollViewport.dispatch("scroll");
    document.defaultView.flushAnimationFrame();
  };
  const step = async (extend) => {
    const before = inputHighlights.length;
    scrollReply = {promise: Promise.resolve(windowAt(0, 2))};
    keys.dispatch("keydown", {key:"ArrowDown", shiftKey:extend});
    await settleScroll();
    if (extend) {
      assert.deepEqual(inputHighlights.at(-1).slice(3, 5), ["replace", nodeAt(5)]);
      accept({...highlighted(5, 3), disposition:"applied"});
      await settleScroll();
      scrollReply = {promise:Promise.resolve(windowAt(0, 5))};
      accept({...highlighted(6, 5), disposition:"applied"});
      await settleScroll();
    }
    scrollReply = null;
    return inputHighlights.slice(before).map(call => call.slice(3,5));
  };
  let accept;
  highlightReply = {get promise() { return new Promise(resolve => { accept = resolve; }); }};
  scrollReview.localNodeId = nodeAt(3);
  scrollReview.summary = highlighted(3, 2);
  scrollReview.window = windowAt(0, 2);
  scrollReview.keyboardRevealWindow = scrollReview.window;
  scrollApp.panel.render(scrollTask);
  document.defaultView.flushAnimationFrame();
  assert.equal(activeNode(), nodeAt(3));
  wheel(3 * ROW_HEIGHT + 7, 0, 2);
  await settleScroll();
  assert.equal(activeNode(), nodeAt(3), "a wheel that partly clips the highlighted row leaves it active");
  assert.deepEqual(await step(false), [],
    "Down from a partly clipped highlighted row moves to the next row without a skip");
  assert.equal(activeNode(), nodeAt(4));
  const box = findByClass(keys.children.find((child) => child.dataset.nodeId === nodeAt(4)), "nami-checkbox");
  box.focus({preventScroll: true});
  wheel(192 * ROW_HEIGHT, 144, 2);
  await settleScroll();
  assert.equal(scrollReview.window.offset, 144);
  assert.equal(keys.contains(box), false);
  assertSameNode(document.activeElement, keys, "a focused checkbox whose row leaves the window returns focus to the list");
  assert.equal(keys.getAttribute("aria-activedescendant"), null,
    "the active row is detached, not moved, while the wheel leaves it outside the rendered window");
  assert.deepEqual(await step(false), [],
    "Down after a manual scroll continues from the active row");
  assert.equal(activeNode(), nodeAt(5));
  assert.equal(scrollViewport.scrollTop, 5 * ROW_HEIGHT, "the highlight's keyboard reveal brings it back into view");
  wheel(192 * ROW_HEIGHT, 144, 2);
  await settleScroll();
  assert.deepEqual(await step(true), [["replace", nodeAt(5)], ["extend", nodeAt(6)]],
    "Shift+Down after a manual scroll extends from the anchor to the active row plus one");
  assert.equal(activeNode(), nodeAt(6));
  assert.equal(scrollReview.highlightNavigation, null);
  // After a manual scroll the context-menu key pages the detached highlighted
  // row back in, reveals it, and anchors the row menu to it once the reveal's
  // scroll event has passed.
  wheel(192 * ROW_HEIGHT, 144, 5);
  await settleScroll();
  assert.equal(keys.getAttribute("aria-activedescendant"), null);
  const readsBefore = scrollReads.length;
  scrollReply = {promise: Promise.resolve(windowAt(0, 5))};
  let menuKeyPrevented = false;
  keys.dispatch("keydown", {key: "ContextMenu", preventDefault() { menuKeyPrevented = true; }});
  await settleScroll();
  scrollReply = null;
  assert.equal(menuKeyPrevented, true, "the context-menu key on a detached row suppresses the browser menu");
  assert.equal(scrollReads.length, readsBefore + 1, "the context-menu key pages in the detached highlighted row");
  assert.equal(activeNode(), nodeAt(6));
  assert.equal(scrollViewport.scrollTop, 6 * ROW_HEIGHT, "the paged-in row is revealed");
  const menuRow = keys.children.find((child) => child.dataset.nodeId === nodeAt(6));
  const anchors = [];
  const rowRect = menuRow.getBoundingClientRect;
  menuRow.getBoundingClientRect = function () {
    anchors.push(scrollViewport.scrollTop);
    return rowRect.call(this);
  };
  const menu = findByClass(scrollPane, "nami-row-menu");
  assert.equal(menu.hidden, true, "the menu waits for the reveal's scroll event");
  document.defaultView.flushAnimationFrame();
  assert.equal(menu.hidden, false, "the context-menu key opens the revealed row's menu");
  assert.deepEqual(anchors, [6 * ROW_HEIGHT], "the menu is anchored to the revealed row");
  menu.dispatch("keydown", {key: "Escape"});
  assert.equal(menu.hidden, true);
  // A paged-in ArrowRight expands its folder once, after the page's commit.
  wheel(192 * ROW_HEIGHT, 144, 5);
  await settleScroll();
  assert.equal(keys.getAttribute("aria-activedescendant"), null);
  const folderWindow = windowAt(0, 5);
  folderWindow.rows = folderWindow.rows.map((value) => value.node_id === nodeAt(6)
    ? {...value, is_container: true, row_kind: "operation-group", expanded: false} : value);
  const viewsBefore = inputViews.length;
  scrollReply = {promise: Promise.resolve(folderWindow)};
  keys.dispatch("keydown", {key: "ArrowRight", preventDefault() {}});
  await settleScroll();
  scrollReply = null;
  assert.deepEqual(inputViews.slice(viewsBefore).map((args) => [args[2].collapseNodeId, args[2].collapsed]),
    [[nodeAt(6), false]], "a paged-in ArrowRight expands the revealed folder once");
  await settleScroll();
  assert.equal(scrollReview.pending, null);
}
{
  // Down from a focused row checkbox is the list's own travel: rapid presses
  // coalesce into one pending highlight target, as they do from the root.
  highlightReply = {promise: new Promise(() => {})};
  const travelRows = findByClass(scrollPane, "nami-plan-review__rows");
  const travelCheckbox = findByClass(travelRows.children.find((child) => child.dataset.nodeId !== undefined),
    "nami-checkbox");
  const highlightBefore = inputHighlights.length;
  for (let index = 0; index < 5; index += 1) {
    const event = {key: "ArrowDown", target: travelCheckbox};
    document.dispatch("keydown", event);
    travelRows.dispatch("keydown", event);
  }
  await settleScroll();
  assert.equal(inputHighlights.length, highlightBefore, "checkbox travel stays local");
  assert.equal(scrollReview.highlightNavigation, null);
}
{
  // M2-B15 F (checkpoint review F1, F2): a reread of the same plan, at a run's
  // end, on Reload view or on recovery, builds a new review that keeps the
  // active row and the scroll position, as reopening does (review_commands.js
  // carriedPresentation, readPlanWindow); Plan again opens fresh. Its own task
  // keeps it apart from the travel held above.
  const keys = findByClass(scrollPane, "nami-plan-review__rows");
  const nodeAt = (index) => `node-${index.toString(16).padStart(32, "0")}`;
  const nodeIndex = (nodeId) => Number.parseInt(nodeId.slice(5), 16);
  const activeNode = () => keys.children.find((child) => child.id !== ""
    && child.id === keys.getAttribute("aria-activedescendant"))?.dataset.nodeId ?? null;
  const strict = {...globalThis.planScrollHarness};
  let publication = "b".repeat(32);
  let view = {revision: 0, total: 1000, node: (index) => index, index: (node) => node};
  // The server's highlight: its revision and focus row.
  let served = {revision: 3, focus: null};
  let paintStale = false;
  let execution = {...scrollSummary.execution, execution_revision: 1, session_id: executionId};
  const focusNode = () => served.focus === null ? null : nodeAt(view.node(served.focus));
  const rereadSummary = () => ({...scrollSummary, task_id: probe.selected, request_id: publication,
    view_revision: view.revision, visible_row_count: view.total, selection_state: execution.session_id ? "committed" : "reviewing", execution,
    highlight_revision: served.revision, highlight_anchor_node_id: focusNode(),
    highlight_focus_node_id: focusNode(), highlight_focus_visible_index: served.focus});
  const rereadWindow = (offset) => {
    const rows = [];
    for (let index = offset; index < Math.min(view.total, offset + 256); index += 1) {
      rows.push({...scrollWindow(0).rows[0], node_id: nodeAt(view.node(index)), visible_index: index,
        highlighted: index === served.focus});
    }
    return {...scrollWindow(0), view_revision: view.revision, execution, offset, total: view.total, rows,
      highlight_revision: paintStale ? served.revision - 1 : served.revision};
  };
  const anchored = [];
  globalThis.planScrollHarness.openPlanView = () => Promise.resolve(rereadSummary());
  scrollReply = {get promise() { return Promise.resolve(rereadWindow(scrollReads.at(-1)[2])); }};
  // As the server does, a hidden node resolves to its nearest visible ancestor.
  planAnchorReply = (_task, revision, nodeId) => {
    anchored.push(nodeId);
    const index = view.index(nodeIndex(nodeId));
    const ancestor = index === null ? view.ancestor ?? null : null;
    return Promise.resolve({disposition: "current", view_revision: revision,
      node_id: index !== null ? nodeId : ancestor === null ? null : nodeAt(ancestor),
      index: index !== null ? index : ancestor === null ? null : view.index(ancestor)});
  };
  const sent = [];
  globalThis.planScrollHarness.mutatePlanHighlight = (...args) => {
    const [, , revision, gesture, nodeId] = args;
    sent.push([gesture, nodeId]);
    served = {revision: revision + 1, focus: view.index(nodeIndex(nodeId))};
    return Promise.resolve({...rereadSummary(), disposition: "applied"});
  };
  const rereadTask = probe.task(rereadId);
  const settleAll = async () => {
    for (let index = 0; index < 6; index += 1) {
      await settleScroll(); await rereadTask.review.review?.highlightQueue.catch(() => {});
      document.defaultView.flushAnimationFrame();
    }
  };
  const wheel = async (row) => {
    const event = {target: scrollViewport};
    document.dispatch("wheel", event);
    scrollViewport.dispatch("wheel", event);
    scrollViewport.scrollTop = row * ROW_HEIGHT;
    scrollViewport.dispatch("scroll");
    await settleAll();
  };
  const down = async (shiftKey = false) => {
    const before = sent.length;
    keys.dispatch("keydown", {key: "ArrowDown", shiftKey});
    await settleAll();
    if (shiftKey) return sent.at(-1);
    assert.equal(sent.length, before);
    return activeNode();
  };
  // Each reread builds a new review; it keeps the active node and position.
  const reread = async (label, read) => {
    const before = rereadTask.review.review;
    await read();
    await settleAll();
    assert.notEqual(rereadTask.review.review, before, `${label}: the reread builds a new review`);
    return rereadTask.review.review;
  };
  globalThis.planScrollHarness.readSetup = async () => ({ snapshot: {
    setup_state: "frozen", task_kind: "sync-plan", options: null, source: null, target: null, plan_again: {},
  } });
  probe.select(rereadId);
  await settleAll();
  assert.ok(rereadTask.review.review, "the running execution's review is read");
  // Row 6 active, Follow off, the list scrolled two rows down.
  rereadTask.review.review.follow.enabled = false;
  findByDataset(keys, "nodeId", nodeAt(6)).dispatch("click");
  await settleAll();
  assert.equal(activeNode(), nodeAt(6));
  await wheel(2);
  assert.equal(activeNode(), nodeAt(6));

  // F1: the run ends (the drain's terminal release); the reread keeps row 6.
  probe.drains.get(rereadId).update({session_id: executionId, session_state: "completed",
    phase: null, terminal_result: null, active_item: null, presentation: {item_percent: null}});
  await reread("run end", async () => { probe.drains.get(rereadId).release(); });
  assert.equal(activeNode(), nodeAt(6), "F1: the run's end keeps the active row");
  assert.equal(scrollViewport.scrollTop, 2 * ROW_HEIGHT, "F1: the run's end keeps the scroll position");
  assert.ok(anchored.includes(nodeAt(6)), "F1: the reread anchors the carried node in its own view");
  assert.deepEqual(await down(), nodeAt(7), "F1: Down after the run's end names row 7");
  assert.equal(activeNode(), nodeAt(7));

  // F2: a step whose paint read is stale offers Reload view; Reload view keeps row 7.
  paintStale = true;
  assert.deepEqual(await down(true), ["extend", nodeAt(8)]);
  paintStale = false;
  assert.equal(rereadTask.review.review.reload?.message?.code, "highlight_unavailable");
  assert.equal(activeNode(), nodeAt(7), "the refused step paints nothing");
  await reread("Reload view", async () => { findAction(scrollPane, "plan-reload").dispatch("click"); });
  assert.equal(activeNode(), nodeAt(7), "F2: Reload view keeps the active row");
  assert.equal(scrollViewport.scrollTop, 2 * ROW_HEIGHT, "F2: Reload view keeps the scroll position");
  assert.deepEqual(await down(), nodeAt(8), "F2: Down after Reload view names the active row plus one");
  assert.equal(activeNode(), nodeAt(8));

  // Recovery: a return to a view left unconfirmed rereads it, keeping row 8.
  rereadTask.review.planViewUnconfirmed = {};
  await reread("recovery", () => scrollApp.readPlan(rereadTask, "return"));
  assert.equal(rereadTask.review.planViewUnconfirmed, null);
  assert.equal(activeNode(), nodeAt(8), "recovery keeps the active row");
  assert.equal(scrollViewport.scrollTop, 2 * ROW_HEIGHT, "recovery keeps the scroll position");
  assert.deepEqual(await down(), nodeAt(9), "Down after recovery names the active row plus one");

  // Detached: the active row 410 lies outside the reread's first window and
  // the viewport; its anchor keeps it, and Down pages in row 411.
  await wheel(400);
  findByDataset(keys, "nodeId", nodeAt(410)).dispatch("click");
  await settleAll();
  assert.equal(activeNode(), nodeAt(410));
  await wheel(2);
  assert.equal(keys.getAttribute("aria-activedescendant"), null, "the active row is detached");
  const detached = await reread("detached", () => scrollApp.readPlan(rereadTask));
  assert.equal(detached.activeNodeId, nodeAt(410), "a detached active row's node is kept");
  assert.equal(detached.window.anchor_visible_index, 410, "the reread's window anchors the carried node");
  assert.equal(keys.getAttribute("aria-activedescendant"), null);
  assert.equal(scrollViewport.scrollTop, 2 * ROW_HEIGHT);
  assert.deepEqual(await down(), nodeAt(411), "Down after a detached reread pages in the active row plus one");
  assert.equal(activeNode(), nodeAt(411));

  // Hidden: a reread whose view leaves out the active node marks no row, and
  // Down starts from the first fully visible row.
  await wheel(405);
  const top = scrollViewport.scrollTop;
  view = {revision: 1, total: 999, node: (index) => index < 411 ? index : index + 1,
    index: (node) => node === 411 ? null : node < 411 ? node : node - 1, ancestor: 2};
  served = {revision: served.revision, focus: null};
  await reread("hidden", () => scrollApp.readPlan(rereadTask));
  assert.equal(activeNode(), null, "hidden: no row is active");
  assert.equal(walk(keys).some((node) => node.dataset?.active === "true"), false);
  assert.equal(scrollViewport.scrollTop, top, "hidden: the scroll position is kept");
  const first = Math.ceil(scrollViewport.scrollTop / ROW_HEIGHT);
  assert.deepEqual(await down(), nodeAt(view.node(first + 1)),
    "hidden: Down starts from the first fully visible row");

  // Plan again: another publication opens fresh, with no carried row or position.
  publication = "d".repeat(32);
  execution = scrollSummary.execution;
  view = {revision: 0, total: 1000, node: (index) => index, index: (node) => node};
  served = {revision: 0, focus: null};
  const anchoredBefore = anchored.length;
  probe.pages.setup.onPlanAgain();
  await settleAll();
  const fresh = probe.task("task-" + publication).review.review;
  assert.deepEqual([fresh.activeNodeId ?? null, fresh.scrollTop], [null, undefined], "Plan again carries nothing");
  assert.equal(anchored.length, anchoredBefore, "Plan again anchors no node");
  assert.equal(activeNode(), null, "Plan again marks no row");
  assert.equal(scrollViewport.scrollTop, 0, "Plan again opens at the top");
  assert.deepEqual(await down(), nodeAt(1), "Plan again: Down starts from the first row");

  Object.assign(globalThis.planScrollHarness, strict);
  planAnchorReply = () => Promise.reject(new Error("unused bridge command"));
  scrollReply = null;
}
if (process.argv[5] === "--sort-fixture") {
  const receipts = JSON.parse(await readFile(process.argv[6], "utf8"));
  const sortReview = { ...receipts[0], pending: null, message: null };
  const sortTask = taskFixture({ review: sortReview, error: null,
    executionExists: false, sessionState: "completed",
    close: null, executionAttempt: null });
  const sortCalls = [];
  const sortPanel = createPlanReviewPanel({ ...callbacks,
    onViewChange: (owner, patch) => sortCalls.push([owner, patch]),
  });
  const states = [
    ["path", "ascending", ["alpha", "mu", "zeta"]],
    ["filename", "ascending", ["alpha", "mu", "zeta"]],
    ["filename", "descending", ["zeta", "mu", "alpha"]],
    ["size", "ascending", ["mu", "zeta", "alpha"]],
    ["size", "descending", ["alpha", "zeta", "mu"]],
    ["path", "ascending", ["alpha", "mu", "zeta"]],
  ];
  assert.equal(receipts.length, states.length);
  sortPanel.render(sortTask);
  for (const [index, [column, direction, order]] of states.entries()) {
    if (index > 0) {
      const clickedColumn = column === "path" ? "size" : column;
      findByDataset(sortPanel.element, "sortColumn", clickedColumn).dispatch("click");
      assert.equal(sortCalls.length, index, "each header click emits one view change");
      assertSameNode(sortCalls.at(-1)[0], sortReview, "sort callback keeps review identity");
      assert.deepEqual(sortCalls.at(-1)[1], { sortColumn: column, sortDirection: direction });
      Object.assign(sortReview, receipts[index]);
      sortPanel.render(sortTask);
    }
    assert.equal(sortReview.summary.view_revision, index);
    assert.equal(sortReview.window.view_revision, index);
    assert.deepEqual(walk(sortPanel.element).filter((element) => element.dataset.nodeId !== undefined)
      .map((element) => element.dataset.nodeId), order, `${column} ${direction} renders server order`);
    for (const name of ["filename", "size", "mtime"]) {
      const header = findByDataset(sortPanel.element, "sortColumn", name);
      const active = name === column;
      // The header has no table roles: the sort button states its own sort.
      assert.equal(header.ariaPressed, String(active));
      assert.equal(header.ariaLabel ?? null, active
        ? `${{filename: "Name", size: "Size", mtime: "Modified"}[name]}, sorted ${direction}` : null);
      assert.equal(findByClass(header, "nami-icon--chevron-up").hidden, !active || direction !== "ascending");
      assert.equal(findByClass(header, "nami-icon--chevron-down").hidden, !active || direction !== "descending");
    }
  }
  sortPanel.dispose();
}
const recallRequests = [];
const recallPanel = createPlanReviewPanel({ ...callbacks,
  onViewChange: (_owner, patch) => recallRequests.push(patch),
});
const recallTask = taskWith(task, { executionExists: false, executionAttempt: null, close: null,
  review: { ...review, pending: null, summary: { ...summary, filters: [], selection_state: "reviewing",
    filter_counts: { ...summary.filter_counts, recall: 1 } },
    window: { ...review.window, offset: 0, total: 1, rows: [{ ...row, recall: true, visible_index: 0 }] } },
});
recallPanel.render(recallTask);
const recallIndicator = findByClass(recallPanel.element, "nami-file-row__availability");
assert.equal(recallIndicator.attributes.get("role"), "img");
assert.equal(recallIndicator.ariaLabel, "Not fully available locally. Access may retrieve content through your provider.");
assert.equal(recallIndicator.title, recallIndicator.ariaLabel);
assert.equal(findByClass(recallIndicator, "nami-icon--cloud").ariaHidden, "true");
findByDataset(recallPanel.element, "action", "filter-menu").dispatch("click");
assert.equal(findByDataset(recallPanel.element, "filter", "recall").children[1].textContent, "Remote files");
findByDataset(recallPanel.element, "filter", "recall").dispatch("click");
assert.deepEqual(recallRequests.at(-1), {filters: new Set(["recall"])});
assert.equal(findByClass(recallPanel.element, "nami-plan-review__cloud-advisory"), null);
assert.ok(!findByClass(recallPanel.element, "nami-plan-review__plan-breakdown").textContent.includes("Not fully"));
recallPanel.render(recallTask);
assert.equal(walk(recallPanel.element).filter((item) => item.classList.contains("nami-file-row__availability")).length, 1);
recallTask.review.review.window = { ...recallTask.review.review.window,
  rows: recallTask.review.review.window.rows.map((item) => ({ ...item, recall: false })) };
recallPanel.render(recallTask);
assert.equal(walk(recallPanel.element).filter((item) => item.classList.contains("nami-file-row__availability")).length, 0);
recallPanel.dispose();

// Return view: panels.js disposes the review page when the user leaves for
// Settings or another task. The review reopens at its left viewport with the
// highlight and the active row unchanged; when that row is gone, with the highlight revealed,
// else at the top. A left viewport past the retained window reads the window
// there through the table's ordinary request.
{
  const workModules = await assetModules(assetRoot, {
    "setup.js": "export const createSetupPanel = () => ({ element: document.createElement('div'), render() {}, suspend() {} });",
    "inventory_review.js": "export const createInventoryReviewPanel = () => ({ element: document.createElement('div'), render() {}, suspend() {}, dispose() {} });",
  });
  const { createWorkPanel } = await workModules.load("panels.js");
  const leftCalls = [];
  const leftCallbacks = Object.fromEntries(Object.keys(callbacks)
    .map((name) => [name, (...args) => leftCalls.push([name, ...args])]));
  const callsNamed = (name) => leftCalls.filter(([called]) => called === name);
  const work = createWorkPanel({}, leftCallbacks, document.createElement("div"), {});
  const view = { canPlanAgain: true };
  const nodeAt = (index) => `node-${index.toString(16).padStart(32, "0")}`;
  const rowsFrom = (offset, count, highlight) => Array.from({ length: count }, (_, index) => ({
    ...row, node_id: nodeAt(offset + index), display: `item ${offset + index}`, visible_index: offset + index,
    highlighted: offset + index === highlight,
  }));
  const highlightAt = (index) => ({ highlight_revision: 1, highlight_anchor_node_id: index === null ? null : nodeAt(index),
    highlight_focus_node_id: index === null ? null : nodeAt(index), highlight_focus_visible_index: index,
    highlighted_count: index === null ? 0 : 1 });
  const leftWindow = (offset, count, total, highlight) => ({ ...review.window, highlight_revision: 1,
    offset, total, rows: rowsFrom(offset, count, highlight) });
  const leftTask = (taskId, window, highlight) => taskFixture({ taskId, taskKind: "sync-plan", error: null,
    executionExists: false, sessionState: "completed", close: null, executionAttempt: null,
    review: { ...review, pending: null, message: null, action: slot("review-action"),
      summary: { ...summary, ...highlightAt(highlight) }, window } });
  const rowAt = (index) => findByDataset(work.element, "nodeId", nodeAt(index));
  document.defaultView.flushAnimationFrame();

  const shortTask = leftTask("left-short", leftWindow(0, 150, 150, 100), 100);
  const shortReview = shortTask.review.review;
  work.render(shortTask, view);
  const leftViewport = findByClass(work.element, "nami-plan-review__list");
  leftViewport.clientHeight = 10 * ROW_HEIGHT;
  leftViewport.scrollTop = 95 * ROW_HEIGHT;
  leftViewport.dispatch("scroll");
  document.defaultView.flushAnimationFrame();
  assert.equal(callsNamed("onWindow").length, 0, "a Plan under one window reads no rows while scrolled");
  // Focus marks the first fully visible row, 95, as the active row; the
  // highlight stays on row 100.
  const leftRows = findByClass(work.element, "nami-plan-review__rows");
  leftRows.focus({ preventScroll: true });
  leftRows.dispatch("focus");
  assert.equal(rowAt(95).dataset.active, "true");
  const assertLeftView = (message) => {
    assert.equal(leftViewport.scrollTop, 95 * ROW_HEIGHT, message);
    assert.equal(rowAt(100).dataset.highlighted, "true", `${message}: the highlight is unchanged`);
    assert.equal(rowAt(95).dataset.active, "true", `${message}: keys continue from the active row`);
    assert.equal(rowAt(100).dataset.active, undefined, `${message}: the highlight does not take the active row`);
    assert.equal(callsNamed("onHighlight").length, 0, `${message}: reopening sends no highlight`);
  };
  work.renderSettings();
  work.render(shortTask, view);
  assertLeftView("returning from Settings reopens the Plan where it was left");
  const otherTask = leftTask("left-other", leftWindow(0, 150, 150, null), null);
  work.render(otherTask, view);
  assert.equal(leftViewport.scrollTop, 0, "another task's Plan opens at its own window");
  work.render(shortTask, view);
  assertLeftView("returning from another task reopens the Plan where it was left");
  document.defaultView.flushAnimationFrame();
  assert.equal(callsNamed("onWindow").length, 0, "a reopened covered viewport reads no rows");

  // A hidden viewport reads 0 (panels.js hides a review page while its task
  // shows the peer page), so leaving from there keeps the last shown position.
  const planPage = work.element.children[0].children[0];
  planPage.hidden = true;
  leftViewport.scrollTop = 0;
  work.renderSettings();
  work.render(shortTask, view);
  assertLeftView("a review left while hidden reopens where it was last shown");

  // Rows gone while away: the highlight is revealed, else the top shows.
  work.renderSettings();
  Object.assign(shortReview, { window: leftWindow(0, 50, 50, 30), summary: { ...summary, ...highlightAt(30) } });
  work.render(shortTask, view);
  const revealedTop = leftViewport.scrollTop;
  assert.ok(revealedTop <= 30 * ROW_HEIGHT && 31 * ROW_HEIGHT <= revealedTop + leftViewport.clientHeight - ROW_HEIGHT,
    "a left viewport whose row is gone reveals the highlight");
  assert.equal(rowAt(30).dataset.highlighted, "true", "the revealed highlight is unchanged");
  work.renderSettings();
  Object.assign(shortReview, { window: leftWindow(0, 10, 10, null), summary: { ...summary, ...highlightAt(null) } });
  work.render(shortTask, view);
  assert.equal(leftViewport.scrollTop, 0, "without a highlight a left viewport whose row is gone shows the top");
  assert.equal(callsNamed("onHighlight").length, 0, "the fallbacks send no highlight");

  // A left viewport past the retained window reads the window there.
  const wideTask = leftTask("left-wide", leftWindow(0, 256, 1000, 100), 100);
  const wideReview = wideTask.review.review;
  work.render(wideTask, view);
  leftViewport.scrollTop = 600 * ROW_HEIGHT;
  leftViewport.dispatch("scroll");
  document.defaultView.flushAnimationFrame();
  assert.equal(callsNamed("onWindow").at(-1)?.[2], 568, "scrolling past the window reads the rows there");
  work.renderSettings();
  assert.equal(wideReview.window.offset, 0, "leaving drops the unanswered read");
  const readsBeforeReturn = callsNamed("onWindow").length;
  work.render(wideTask, view);
  assert.equal(leftViewport.scrollTop, 600 * ROW_HEIGHT, "a left viewport outside the window is restored");
  document.defaultView.flushAnimationFrame();
  const returnRead = callsNamed("onWindow").at(-1);
  assert.equal(callsNamed("onWindow").length, readsBeforeReturn + 1, "the reopened review reads its left viewport once");
  assert.deepEqual([returnRead[1], returnRead[2]], [wideReview, 568], "the read is the review's own, at its left viewport");
  const returnedWindow = leftWindow(568, 256, 1000, 100);
  assert.equal(returnRead[3](returnedWindow), true, "the table admits the window at its left viewport");
  wideReview.window = returnedWindow;
  work.render(wideTask, view);
  returnRead[4]("adopted");
  assert.equal(leftViewport.scrollTop, 600 * ROW_HEIGHT, "the admitted window keeps the left viewport");
  assert.ok(rowAt(600) !== null, "the rows at the left viewport show");
  assert.equal(callsNamed("onHighlight").length, 0, "the read sends no highlight");
  // A reopened Plan keeps its active row (here the clicked highlight) when it
  // lies outside the window read at the left position: row keys act on it.
  {
    const farTask = leftTask("left-far-highlight", leftWindow(0, 256, 1000, 120), 120);
    const farReview = farTask.review.review;
    work.render(farTask, view);
    leftViewport.scrollTop = 115 * ROW_HEIGHT;
    leftViewport.dispatch("scroll");
    document.defaultView.flushAnimationFrame();
    rowAt(120).dispatch("click");
    leftViewport.dispatch("wheel");
    leftViewport.scrollTop = 600 * ROW_HEIGHT;
    leftViewport.dispatch("scroll");
    document.defaultView.flushAnimationFrame();
    const farRead = callsNamed("onWindow").at(-1);
    const farWindow = leftWindow(568, 256, 1000, 120);
    assert.equal(farRead[3](farWindow), true);
    farReview.window = farWindow;
    work.render(farTask, view);
    farRead[4]("adopted");
    document.defaultView.flushAnimationFrame();
    work.renderSettings();
    work.render(farTask, view);
    document.defaultView.flushAnimationFrame();
    const rows = findByClass(work.element, "nami-plan-review__rows");
    assert.deepEqual(walk(work.element).filter((n) => n.dataset?.active === "true").map((n) => n.dataset.nodeId), [],
      "a reopened Plan must not make a visible row active in place of its active row");
    assert.equal(rows.getAttribute("aria-activedescendant"), null);
    rows.dispatch("keydown", { key: "ArrowRight", target: rows });
    assert.equal(leftCalls.at(-1)?.[0], "onWindow");
    assert.equal(leftCalls.at(-1)?.[2], 88, "a row key on a reopened Plan pages its active row back in");
  }  work.render(null);
}
process.stdout.write("ok");
