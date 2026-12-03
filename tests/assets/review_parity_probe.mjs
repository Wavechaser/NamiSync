// M2-A6a parity gate: render the real Plan and Inventory review panels in one
// fake document from one paired fixture, then compare each shared chrome part
// page to page. Every difference must match exactly one entry of
// review_parity_allowed.json and every entry must match a difference; a part
// selector that finds nothing on a page in every scenario also fails.
//
// Run through tests/interfaces/web/test_review_parity.py;
// run_node_probe owns the temporary module graph and supplies the fixture arguments.
//
// Extraction rules, applied identically to both pages:
// - present: whether the part's selector finds an element. When one side lacks
//   the part, only "present" is compared.
// - role: the role attribute, else the implicit role of button, checkbox,
//   search/text input, heading, or a labelled section (region).
// - label: aria-label, normalized like text. classes: the sorted "nami-" classes outside the page
//   namespaces (nami-inventory-*, nami-integrity-*, nami-plan-row*, and Plan's
//   own nami-plan-review__list, __rows and __scope-checkbox); the rest of
//   nami-plan-review__* and the data table's nami-tree* are today's shared
//   vocabulary.
// - hidden: the part or any ancestor up to the panel is hidden.
// - Only when both sides are visible: disabled (disabled or aria-disabled),
//   state (aria checked/expanded/pressed/sort/live/haspopup and a checkbox's
//   checked/indeterminate), and either children (container parts) or text
//   (leaf parts). children lists the visible declared child parts in document
//   order. A visible page-owned interactive element (link, button, input,
//   select, textarea or an interactive role) becomes its own
//   "page:<role>:<label or text>" token; other visible page text becomes one
//   "page" token per run. text is the visible text (an input's value), with
//   whitespace collapsed and digit runs written as "#" because counts are
//   fixture-derived.
// - Row frame: the subject file's row (evidence.txt on both pages) is the data
//   table's treeitem. Its state adds aria-selected, aria-level, aria-posinset,
//   aria-setsize, data-active and data-highlighted, with digit runs written as
//   "#" because tree positions are fixture-derived. Its children are its frame
//   parts: the cells, and the name cell's disclosure and label. A cell's
//   content is page content, so a cell compares no text or children. The
//   active part is whichever treeitem is marked data-active, compared by the
//   same frame state and without text.
import { readFile } from "node:fs/promises";
import { importAsset, installFakeDom } from "./fake_dom.mjs";
import { taskFixture } from "./task_fixture.mjs";

const [assetRoot, fixturePath, allowedPath] = process.argv.slice(2);
const document = installFakeDom();
const modules = new Map();
const { createPlanReviewPanel } = await importAsset(assetRoot, "plan_review.js", modules);
const { createInventoryReviewPanel } = await importAsset(assetRoot, "inventory_review.js", modules);
const { VIEW_PENDING_MESSAGE, viewUnavailableMessage } = await importAsset(assetRoot, "review_status.js", modules);
const fixture = JSON.parse(await readFile(fixturePath, "utf8"));
const allowed = JSON.parse(await readFile(allowedPath, "utf8"));

// ---- Shared parts: name, Plan selector, Inventory selector, child parts ----
// A selector is a selector string or a function of the panel; a page part's
// content belongs to its page.
const part = (name, plan, inventory = plan, children = [], page = false) => ({ name, plan, inventory, children, page });
const subjectRow = (panel) => walk(panel).find((node) => node.getAttribute("role") === "treeitem"
  && normalize(visibleText(select(node, ".nami-tree-row__label") ?? node)) === "evidence.txt") ?? null;
const inRow = (selector) => (panel) => {
  const row = subjectRow(panel);
  return row === null ? null : select(row, selector);
};
const cell = (name, plan, inventory = plan) => part(name, inRow(plan), inRow(inventory), [], true);
const PARTS = [
  part("page-header", ".nami-plan-review__plan", undefined, ["view-switcher"]),
  part("view-switcher", ".nami-plan-review__view-switcher", undefined, ["view-option.plan", "view-option.verify"]),
  part("view-option.plan", "[data-action=pane-plan]"),
  part("view-option.verify", "[data-action=pane-verify]"),
  part("status-card", ".nami-plan-review__summary", undefined, ["status-header", "status-meta", "progress"]),
  part("status-header", ".nami-plan-review__summary > .nami-plan-review__actions", undefined,
    ["status-title", "control-cluster"]),
  part("status-title", ".nami-plan-review__status-title"),
  part("control-cluster", ".nami-plan-review__action-buttons", undefined,
    ["control.pause", "control.resume", "control.cancel", "control.check", "control.reload"]),
  part("control.pause", "[data-control=pause-resume][data-action=pause]",
    "[data-control=pause-resume][data-action=inventory-pause]"),
  part("control.resume", "[data-control=pause-resume][data-action=resume]",
    "[data-control=pause-resume][data-action=inventory-resume]"),
  part("control.cancel", "[data-control=cancel]"),
  part("control.check", "[data-control=check]"),
  part("control.reload", "[data-control=reload]"),
  part("status-meta", ".nami-plan-review__status-meta", undefined, ["status-facts", "status-line", "details-toggle"]),
  part("status-facts", ".nami-plan-review__status-summary"),
  part("status-line", ".nami-plan-review__status"),
  part("details-toggle", ".nami-plan-review__details-toggle"),
  part("progress", ".nami-plan-review__progress"),
  part("table-card", ".nami-plan-review__table-card", undefined, ["toolbar", "table", "empty-state", "go-to-current"]),
  part("toolbar", ".nami-plan-review__toolbar", undefined, ["filters", "search"]),
  part("filters", ".nami-plan-review__filters", undefined, ["filter-trigger"]),
  part("filter-trigger", ".nami-filter-menu__trigger"),
  part("search", ".nami-plan-review__search", undefined, ["search-field", "search-clear", "search-submit"]),
  part("search-field", ".nami-plan-review__search > input"),
  part("search-clear", ".nami-plan-review__search-clear"),
  part("search-submit", ".nami-plan-review__search-submit"),
  part("table", ".nami-file-list", undefined, ["table-header", "table-body"]),
  part("table-header", ".nami-table__header", undefined, ["header.select", "header.filename", "header.size", "header.mtime"]),
  part("header.select", ".nami-table__header > .nami-file-list__header-cell:first-child", undefined, ["select-all"]),
  part("select-all", ".nami-table__header input.nami-checkbox"),
  ...["filename", "size", "mtime"].flatMap((column) => [
    part(`header.${column}`, `.nami-file-list__header-cell:has([data-sort-column=${column}])`, undefined, [`sort.${column}`]),
    part(`sort.${column}`, `[data-sort-column=${column}]`),
  ]),
  part("table-body", ".nami-table__body", undefined, ["empty-state"]),
  part("row", subjectRow, undefined, ["row.selection", "row.name", "row.state", "row.checksum", "row.size",
    "row.modified", "row.notes"]),
  part("active", (panel) => walk(panel).find((node) => node.getAttribute("role") === "treeitem"
    && node.dataset.active === "true") ?? null),
  cell("row.selection", ".nami-file-row__selection"),
  part("row.name", inRow(".nami-file-row__name"), undefined, ["row.disclosure", "row.label"]),
  cell("row.disclosure", ".nami-tree-row__disclosure"),
  cell("row.label", ".nami-tree-row__label"),
  cell("row.state", ".nami-plan-row__intent", ".nami-inventory-row__state"),
  cell("row.checksum", ".nami-plan-row__checksum", ".nami-inventory-row__checksum"),
  cell("row.size", ".nami-file-row__size"),
  cell("row.modified", ".nami-plan-row__modified"),
  cell("row.notes", ".nami-file-row__notes"),
  part("empty-state", ".nami-plan-review__rows > p.nami-shell__guidance", ".nami-inventory-review__rows > p.nami-shell__guidance"),
  part("go-to-current", ".nami-plan-review__floating-controls", undefined, ["go-current", "follow-toggle"]),
  part("go-current", "[data-action=go-current-operation]", "[data-action=go-current-item]"),
  part("follow-toggle", "[data-action=toggle-operation-follow]", "[data-action=toggle-item-follow]"),
  part("details-panel", ".nami-plan-review__diagnostics", undefined, ["task-details", "item-details"]),
  part("task-details", ".nami-plan-review__global-diagnostics", undefined, ["task-details.title"]),
  part("task-details.title", ".nami-plan-review__global-diagnostics > h2"),
  part("item-details", ".nami-plan-review__detail", undefined,
    ["item-details.title", "item-details.status", "item-details.facts"]),
  part("item-details.title", ".nami-plan-review__detail-header > h2"),
  part("item-details.status", ".nami-plan-review__detail-status"),
  part("item-details.facts", ".nami-plan-review__detail-body"),
];
const PART_NAMES = new Set(PARTS.map((value) => value.name));
const FIELDS = new Set(["present", "role", "label", "classes", "hidden", "disabled", "state", "children", "text"]);

// ---- Selector engine: compound selectors with descendant and child combinators ----
const walk = (root) => [root, ...root.children.flatMap(walk)];
function parseSelector(text) {
  const steps = [];
  let depth = 0;
  let token = "";
  let combinator = null;
  for (const character of text.trim()) {
    if (character === "(") depth += 1;
    if (character === ")") depth -= 1;
    if (depth === 0 && (character === " " || character === ">")) {
      if (token !== "") { steps.push({ combinator, test: compound(token) }); token = ""; combinator = " "; }
      if (character === ">") combinator = ">";
      continue;
    }
    token += character;
  }
  steps.push({ combinator, test: compound(token) });
  return steps;
}
function compound(token) {
  const tests = [];
  const pattern = /([a-z][a-z0-9]*)|\.([\w-]+)|\[([\w-]+)(?:=([^\]]*))?\]|(:first-child)|:has\((.+)\)$/y;
  for (let match; pattern.lastIndex < token.length;) {
    match = pattern.exec(token);
    if (match === null) throw new Error(`unsupported selector: ${token}`);
    const [, tag, className, attribute, value, firstChild, has] = match;
    if (tag) tests.push((node) => node.tagName === tag.toUpperCase());
    else if (className) tests.push((node) => node.classList.contains(className));
    else if (attribute) {
      tests.push((node) => {
        const actual = attribute.startsWith("data-")
          ? node.dataset[attribute.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())]
          : node.getAttribute(attribute) ?? node[attribute];
        return value === undefined ? actual !== undefined && actual !== null : actual === value;
      });
    } else if (firstChild) tests.push((node) => node.parentElement?.children[0] === node);
    else tests.push((node) => node.children.some((child) => select(child, has) !== null));
  }
  return (node) => tests.every((test) => test(node));
}
function select(root, selector) {
  const order = walk(root);
  let nodes = null;
  for (const { combinator, test } of parseSelector(selector)) {
    const pool = nodes === null ? order
      : combinator === ">" ? nodes.flatMap((node) => node.children) : nodes.flatMap((node) => walk(node).slice(1));
    nodes = [...new Set(pool.filter(test))];
  }
  return order.find((node) => nodes.includes(node)) ?? null;
}

// ---- Extraction ----
const normalize = (value) => value.replace(/\s+/g, " ").trim().replace(/\d+/g, "#");
const visibleText = (node) => node.hidden ? ""
  : node.tagName === "INPUT" ? node.value : [node._text, ...node.children.map(visibleText)].join(" ");
function hiddenWithin(node, panel) {
  for (let value = node; value !== null; value = value.parentElement) {
    if (value.hidden) return true;
    if (value === panel) break;
  }
  return false;
}
function role(node) {
  const explicit = node.getAttribute("role");
  if (explicit !== null) return explicit;
  if (node.tagName === "BUTTON") return "button";
  if (node.tagName === "INPUT") return ({ checkbox: "checkbox", search: "searchbox", text: "textbox" })[node.type] ?? null;
  if (/^H[1-6]$/.test(node.tagName)) return "heading";
  if (node.tagName === "SECTION" && typeof node.ariaLabel === "string" && node.ariaLabel !== "") return "region";
  return null;
}
const label = (node) => {
  const value = typeof node.ariaLabel === "string" && node.ariaLabel !== "" ? node.ariaLabel : node.getAttribute("aria-label");
  return value === null ? null : normalize(value);
};
const PAGE_CLASS = /^nami-(inventory-|integrity-|plan-row|plan-review__(list|rows|scope-checkbox)$)/;
const sharedClasses = (node) => node.className.split(/\s+/)
  .filter((value) => value.startsWith("nami-") && !PAGE_CLASS.test(value)).sort().join(" ");
const STATE = ["checked", "expanded", "pressed", "sort", "live", "haspopup"];
const aria = (node, name) => {
  const property = node[`aria${name[0].toUpperCase()}${name.slice(1).replace("popup", "Popup")}`];
  return property !== undefined && property !== null ? String(property) : node.getAttribute(`aria-${name}`);
};
function state(node) {
  const values = STATE.filter((name) => aria(node, name) !== null).map((name) => `aria-${name}=${aria(node, name)}`);
  if (node.tagName === "INPUT" && node.type === "checkbox") values.push(`checked=${node.checked}`, `indeterminate=${node.indeterminate}`);
  return values.join("; ");
}
const FRAME_PARTS = new Set(["row", "active"]);
const FRAME_ARIA = [["selected", "ariaSelected"], ["level", "ariaLevel"], ["posinset", "ariaPosInSet"],
  ["setsize", "ariaSetSize"]];
function frameState(node) {
  const value = (name, property) => node[property] ?? node.getAttribute(`aria-${name}`);
  return normalize([state(node),
    ...FRAME_ARIA.filter(([name, property]) => value(name, property) !== null)
      .map(([name, property]) => `aria-${name}=${value(name, property)}`),
    ...["active", "highlighted"].filter((name) => node.dataset[name] !== undefined)
      .map((name) => `data-${name}=${node.dataset[name]}`)].filter((text) => text !== "").join("; "));
}
const INTERACTIVE_TAGS = new Set(["A", "BUTTON", "INPUT", "SELECT", "TEXTAREA"]);
const INTERACTIVE_ROLES = new Set(["button", "link", "checkbox", "radio", "switch", "tab", "menuitem", "combobox"]);
const interactive = (node) => INTERACTIVE_TAGS.has(node.tagName) || INTERACTIVE_ROLES.has(node.getAttribute("role"));
function children(node, childElements) {
  const tokens = [];
  const visit = (parent) => {
    for (const child of parent.children) {
      if (child.hidden) continue;
      const name = childElements.get(child);
      if (name !== undefined) tokens.push(name);
      else if (interactive(child)) tokens.push(`page:${role(child)}:${label(child) ?? normalize(visibleText(child))}`);
      else {
        if (normalize(child._text) !== "" && tokens.at(-1) !== "page") tokens.push("page");
        visit(child);
      }
    }
  };
  visit(node);
  return tokens.join(", ");
}
function extract(panel, side) {
  const elements = new Map(PARTS.map((value) => [value.name,
    typeof value[side] === "function" ? value[side](panel) : select(panel, value[side])]));
  return new Map(PARTS.map((value) => {
    const node = elements.get(value.name);
    if (node === null) return [value.name, { present: false }];
    const record = { present: true, role: role(node), label: label(node), classes: sharedClasses(node),
      hidden: hiddenWithin(node, panel) };
    if (!record.hidden) {
      record.disabled = node.disabled === true || node.ariaDisabled === "true";
      record.state = FRAME_PARTS.has(value.name) ? frameState(node) : state(node);
      if (value.page) {
        // A cell's content is its page's.
      } else if (value.children.length > 0) {
        record.children = children(node, new Map(value.children
          .filter((name) => elements.get(name) !== null).map((name) => [elements.get(name), name])));
      } else if (!FRAME_PARTS.has(value.name)) record.text = normalize(visibleText(node));
    }
    return [value.name, record];
  }));
}

// ---- Paired fixture: each scenario is one semantic state on both pages ----
const clone = (value) => structuredClone(value);
const PLAN_SESSION = "e".repeat(32);
const INVENTORY_SESSION = "f".repeat(32);
// The shared Inventory specimen exercises incomplete scans and size overflow;
// pair it with the Plan specimen as a complete scan whose files are all selected.
const inventoryViews = Object.fromEntries(Object.entries(fixture.inventory.views).map(([name, view]) => {
  const value = clone(view);
  Object.assign(value.summary, { scan_complete: true, rollup: { ...value.summary.rollup, size: "4096", size_overflow: false } });
  if (value.window.rows.length > 0) {
    Object.assign(value.summary, { selection: "all", selected_file_count: value.summary.selectable_file_count,
      scope_selected_file_count: value.summary.scope_selectable_file_count });
  }
  for (const row of value.window.rows) {
    if (row.selectable) row.selection = "selected";
    if (row.row_kind === "subject") Object.assign(row, { size: "4096", mtime_ns: "1000000000",
      rollup: { ...row.rollup, size: "4096" } });
  }
  return [name, value];
}));
const inventoryRequest = inventoryViews.default.summary.request_id;
const subject = (view) => view.window.rows.find((row) => row.display === "evidence.txt");
const noExecution = (sessionId = null) => ({ execution_revision: 0, session_id: sessionId, result: null,
  failed_operation_count: null, disk_capacity_failure_count: null, has_successful_copied_files: null,
  gap: null, trash_location: null });
const planReview = (view = fixture.plan.default, patch = {}) => ({
  ...clone(view), pending: null, message: null, recovery: null, reload: null,
  planDetail: null, executionDetail: null, follow: null, ...patch,
  window: { ...clone(view.window), execution: noExecution(),
    rows: view.window.rows.map((row) => ({ ...clone(row), execution: null })) }, // as the bridge delivers rows
});
const inventoryReview = (view = inventoryViews.default, patch = {}) => ({
  ...clone(view), pending: null, message: null, detail: null, queuedSearchQuery: null, scrollTop: 0, ...patch,
});
const planTask = (patch = {}) => taskFixture({
  taskId: "task-plan", label: "Plan", taskKind: "sync-plan", sessionKind: "sync-plan", sessionState: "completed",
  sessionId: "a".repeat(32), sessionReleased: true, review: planReview(), reviewLoading: false, error: null,
  form: { source: { text: "C:\\root" }, target: { text: "D:\\target" }, options: null },
  executionStarted: false, executionAttempt: null, executionControlState: null, closePending: false,
  workPane: "plan", executionSessionId: null, reviewSessionId: null, snapshot: null, ...patch,
});
const inventoryTask = (patch = {}) => taskFixture({
  taskId: "task-inventory", label: "Inventory", taskKind: "inventory", sessionKind: "inventory",
  sessionState: "completed", sessionId: "b".repeat(32), sessionReleased: true, requestId: inventoryRequest,
  inventoryReview: inventoryReview(), inventoryLoading: false, inventoryError: null, inventoryViewUnconfirmed: false,
  inventoryAction: null, closePending: false, form: null, snapshot: null, executionControlState: null, ...patch,
});
// Task snapshot wire v5, shaped as task_snapshot.py emits it: lifecycle_state
// words the session and capabilities follow it. phase and progress come only
// from PhaseChanged and Progress events, so a pending session has phase null
// and no progress, and the terminal record clears both; started_at and
// ended_at arrive only with that record. Live progress here is determinate, so
// indeterminate stays false.
const presentation = (value) => ({ item_percent: null, value, determinate: true, indeterminate: false,
  items_done: 2, items_total: 5, throughput_bytes_per_second: null, eta_seconds: null });
const NO_PROGRESS = { item_percent: null, value: 0, determinate: false, indeterminate: false,
  items_done: null, items_total: null, throughput_bytes_per_second: null, eta_seconds: null };
const snapshotBase = (sessionId) => ({ wire_version: 5,
  task_id: sessionId === PLAN_SESSION ? "task-plan" : "task-inventory", session_id: sessionId, revision: 1,
  active_item: null, last_settled_operation_id: null, last_settled_integrity_item_id: null,
  gap_first_missed_seq: null, progress_inconsistent: false, terminal_result: null, started_at: null, ended_at: null });
const liveSnapshot = (sessionId, phase, lifecycle) => {
  const started = lifecycle !== "pending";
  return { ...snapshotBase(sessionId), session_state: "active", lifecycle_state: lifecycle,
    phase: started ? phase : null, session_progress: started ? "continuation" : "none",
    can_pause: lifecycle === "running", can_resume: lifecycle === "paused", can_stop: lifecycle !== "canceling",
    presentation: started ? presentation(40) : { ...NO_PROGRESS } };
};
const terminalSnapshot = (sessionId, phase) => ({
  ...snapshotBase(sessionId), session_state: "completed", lifecycle_state: "completed", phase: null,
  session_progress: null, can_pause: false, can_resume: false, can_stop: false,
  started_at: "2026-11-28T00:00:00Z", ended_at: "2026-11-28T00:01:00Z", presentation: { ...NO_PROGRESS },
  terminal_result: { headline: "success", disposition: "ran", filesystem: "completed",
    integrity: phase === "verify" ? "verified" : "not-run", recording: "ok", audit: "ok",
    phases: [{ phase, status: "completed", error: null }], error: null, recording_issues: [],
    recording_degraded_items: 0, omitted_detail_count: 0, presentation_omitted_detail_count: 0, review_refusal: null },
});
// app.js stores the live lifecycle as the control state; a terminal snapshot keeps the last live one.
const controlState = (snapshot) => snapshot.session_progress === null ? "running" : snapshot.lifecycle_state;
const FOLLOW = { hasTarget: true, eligible: true, enabled: false, scrollOffset: null };
// An active page activity: Plan's execution, Inventory's Verify (both offer page controls).
function planActivity(snapshot, state) {
  const review = planReview(fixture.plan.default, { follow: state === "completed" ? null : { ...FOLLOW } });
  review.summary.selection_state = "committed";
  review.window.execution = noExecution(PLAN_SESSION);
  return planTask({ review, executionStarted: true, sessionKind: "sync-execution", sessionState: state,
    sessionReleased: state === "completed", sessionId: PLAN_SESSION, executionSessionId: PLAN_SESSION,
    reviewSessionId: PLAN_SESSION, executionControlState: controlState(snapshot), snapshot });
}
function inventoryActivity(snapshot, state) {
  return inventoryTask({ inventoryReview: inventoryReview(inventoryViews.default,
    state === "completed" ? {} : { follow: { ...FOLLOW } }), sessionKind: "verify", sessionState: state,
  sessionReleased: state === "completed", sessionId: INVENTORY_SESSION, executionControlState: controlState(snapshot), snapshot });
}
// A Pause request whose outcome is unavailable while the session runs. The
// recovery shape and message are bridge.js's observed-command recovery; app.js
// stores it on the control attempt and, for Plan, on the review.
const LOST = Object.freeze({ state: "unavailable", checking: false, canCheck: true,
  message: "Outcome unavailable. Select Check outcome to observe the original request, or close and reopen NamiSync to review current state." });
function planRecovery() {
  const task = planActivity(liveSnapshot(PLAN_SESSION, "execute", "running"), "active");
  task.attempts.executionControlAttempt = { sessionId: PLAN_SESSION, actionName: "pause", pending: true,
    refusal: null, recovery: LOST, independent: false, accepted: false,
    controlRevision: 0, controlState: "running" };
  Object.assign(task.review.review, { pending: "pause", recovery: LOST });
  return task;
}
function inventoryRecovery() {
  const task = inventoryActivity(liveSnapshot(INVENTORY_SESSION, "verify", "running"), "active");
  task.attempts.inventoryAction = { kind: "integrity-control", sessionId: INVENTORY_SESSION, actionName: "pause",
    pending: true, accepted: false, refusal: null, recovery: LOST };
  return task;
}
function planDetails() {
  const review = planReview();
  const row = subject(review);
  row.highlighted = true;
  Object.assign(review.summary, { highlight_focus_node_id: row.node_id, highlighted_count: 1 });
  review.planDetail = { nodeId: row.node_id, state: "current", response: { detail: { path_origin: "source",
    path: "folder\\evidence.txt", source_path: null, prior_path: null, move_destination_path: null, notice: null } } };
  return planTask({ review });
}
function inventoryDetails() {
  const review = inventoryReview();
  const row = subject(review);
  row.highlighted = true;
  Object.assign(review.summary, { highlight_focus_node_id: row.node_id, highlighted_count: 1 });
  review.detail = { row, state: "current", response: clone(fixture.inventory.detail) };
  return inventoryTask({ inventoryReview: review });
}
// app.js changePlanView and changeInventoryView set the status module's view
// messages; the reload message names the page's reload control, read from it.
const reloadLabels = new Set();
// app.js derives canPlanAgain beside each task; these Plan tasks can plan
// again unless an execution is still live.
const planView = (task) => ({ canPlanAgain: task.snapshot.sessionKind !== "sync-execution" || task.snapshot.sessionState === "completed" });
function withReloadMessage(create, callbacks, task, review) {
  const panel = create(callbacks, { expanded: false });
  panel.render(task);
  const label = visibleText(select(panel.element, "[data-control=reload]")).replace(/\s+/g, " ").trim();
  reloadLabels.add(label);
  panel.dispose();
  review.reload = { source:"view", message:viewUnavailableMessage(label) };
  return task;
}
const SCENARIOS = [
  ["loading", () => planTask({ review: null, sessionState: "active", sessionReleased: false }),
    () => inventoryTask({ inventoryReview: null, sessionState: "active", sessionReleased: false })],
  ["idle", () => planTask(), () => inventoryTask()],
  ["view-pending", () => planTask({ review: planReview(undefined, { pending: "view", message: VIEW_PENDING_MESSAGE }) }),
    () => inventoryTask({ inventoryReview: inventoryReview(undefined, { pending: "view", message: VIEW_PENDING_MESSAGE }) })],
  ...["pending", "running", "pausing", "paused"].map((lifecycle) => [lifecycle,
    () => planActivity(liveSnapshot(PLAN_SESSION, "execute", lifecycle), "active"),
    () => inventoryActivity(liveSnapshot(INVENTORY_SESSION, "verify", lifecycle), "active")]),
  ["recovery", planRecovery, inventoryRecovery],
  ["terminal", () => planActivity(terminalSnapshot(PLAN_SESSION, "execute"), "completed"),
    () => inventoryActivity(terminalSnapshot(INVENTORY_SESSION, "verify"), "completed")],
  ["reload", () => {
    const task = planTask({ review: planReview(undefined, { reload: {source:"view",message:null} }) });
    return withReloadMessage(createPlanReviewPanel, PLAN_CALLBACKS, task, task.review.review);
  }, () => {
    const task = inventoryTask({ inventoryReview: inventoryReview(undefined, { reload: {source:"view",message:null} }) });
    return withReloadMessage(createInventoryReviewPanel, INVENTORY_CALLBACKS, task, task.review.inventoryReview);
  }],
  ["no-match", () => planTask({ review: planReview(fixture.plan.empty) }),
    () => inventoryTask({ inventoryReview: inventoryReview(inventoryViews.empty) })],
  ["details-empty", () => planTask(), () => inventoryTask(), true],
  ["details-ready", planDetails, inventoryDetails, true],
];
const SCENARIO_NAMES = new Set(SCENARIOS.map(([name]) => name));

// ---- Render, extract and diff ----
const noop = () => {};
const PLAN_CALLBACKS = Object.fromEntries(["onViewChange", "onWindow", "onSelect", "onScopeSelect", "onExecute",
  "onControl", "onPlanAgain", "onHighlight", "onHighlightedSelect", "onExecutionDetail", "onFollowOverride",
  "onNavigateCurrent", "onRevealMove", "onNavigationInterrupt", "onPaneChange"].map((name) => [name, noop]));
// The task function view model copied from app.js taskFunctionOptions and
// verifyPaneAvailable; task_shell_probe tests the real one.
function taskFunctions(task, shown) {
  const sync = shown === "plan" || task.snapshot.taskKind === "sync-plan";
  const integrity = shown === "verify" || !sync || (task.snapshot.taskKind === "sync-plan" && task.snapshot.executionStarted
    && task.snapshot.executionSessionId !== null
    && (task.snapshot.sessionKind !== "sync-execution" || task.snapshot.sessionReleased || task.review.linkedVerificationStarted));
  const unreleasedRun = task.snapshot.sessionKind === "sync-execution" && !task.snapshot.sessionReleased;
  return [
    { id: "plan", label: "Sync", available: sync, current: shown === "plan",
      reason: sync ? null : "This task has no sync plan" },
    { id: "verify", label: "Integrity", available: integrity, current: shown === "verify",
      reason: integrity ? null : !unreleasedRun ? "This plan has not run yet"
        : task.snapshot.sessionState === "active" ? "This plan is still running" : "Available once this run is released" },
  ];
}
PLAN_CALLBACKS.taskFunctions = taskFunctions;
const INVENTORY_CALLBACKS = { ...Object.fromEntries(["onViewChange", "onDetail", "onReload", "onRefresh",
  "onVisibility", "onSelect", "onStart", "onControl", "onCheckOutcome"].map((name) => [name, noop])),
  onWindow: async () => null, taskFunctions };
const differences = [];
const found = new Set(); // "plan:part" and "inventory:part" seen in some scenario
for (const [scenario, plan, inventory, expanded = false] of SCENARIOS) {
  const detailsState = { expanded };
  const panels = [createPlanReviewPanel(PLAN_CALLBACKS, detailsState),
    createInventoryReviewPanel(INVENTORY_CALLBACKS, detailsState)];
  document.body.replaceChildren(...panels.map((panel) => panel.element));
  const planned = plan();
  panels[0].render(planned, planView(planned));
  panels[1].render(inventory());
  const [planParts, inventoryParts] = [extract(panels[0].element, "plan"), extract(panels[1].element, "inventory")];
  for (const { name } of PARTS) {
    const [left, right] = [planParts.get(name), inventoryParts.get(name)];
    if (left.present) found.add(`plan:${name}`);
    if (right.present) found.add(`inventory:${name}`);
    const fields = left.present !== right.present ? ["present"]
      : !left.present ? [] : [...FIELDS].filter((field) => field !== "present" && (field in left || field in right));
    for (const field of fields) {
      const [planValue, inventoryValue] = [left[field] ?? null, right[field] ?? null];
      if (!(field in left && field in right) && ["disabled", "state", "children", "text"].includes(field)) continue;
      if (planValue !== inventoryValue) differences.push({ part: name, field, scenario, plan: planValue, inventory: inventoryValue });
    }
  }
  for (const panel of panels) panel.dispose();
}

// ---- Match against the allowlist ----
// scenario is "*" (every scenario) or a list of scenarios; each scenario an
// entry names must produce its difference, or the entry is stale and must be
// narrowed. Drift entries name the outcome that removes them in "owner";
// allowed entries are recorded page options and have no owner.
// A selector that never finds its part on a page has rotted.
const problems = PARTS.flatMap(({ name }) => ["plan", "inventory"]
  .filter((side) => !found.has(`${side}:${name}`)).map((side) => `${side} selector finds nothing: ${name}`));
const KEYS = ["part", "field", "scenario", "plan", "inventory", "kind", "reason"];
const OWNERS = ["M2-A6a", "M2-A6b"];
if (!Array.isArray(allowed)) throw new Error("review_parity_allowed.json must be an array");
const scenariosOf = (entry) => entry.scenario === "*" ? [...SCENARIO_NAMES] : entry.scenario;
for (const [index, entry] of allowed.entries()) {
  const keys = Object.keys(entry).sort().join();
  const expected = [...KEYS, ...(entry.kind === "drift" ? ["owner"] : [])].sort().join();
  if (keys !== expected || !PART_NAMES.has(entry.part) || !FIELDS.has(entry.field)
      || !(entry.scenario === "*" || (Array.isArray(entry.scenario) && entry.scenario.length > 0
        && new Set(entry.scenario).size === entry.scenario.length && entry.scenario.every((name) => SCENARIO_NAMES.has(name))))
      || !["drift", "allowed"].includes(entry.kind) || (entry.kind === "drift" && !OWNERS.includes(entry.owner))
      || typeof entry.reason !== "string" || entry.reason.trim() === "") {
    problems.push(`invalid entry ${index}: ${JSON.stringify(entry)}`);
  }
}
const valid = problems.length === 0;
const matchesEntry = (entry, difference) => entry.part === difference.part && entry.field === difference.field
  && scenariosOf(entry).includes(difference.scenario)
  && entry.plan === difference.plan && entry.inventory === difference.inventory;
const used = new Map(allowed.map((entry) => [entry, new Set()]));
for (const difference of valid ? differences : []) {
  const matching = allowed.filter((entry) => matchesEntry(entry, difference));
  for (const entry of matching) used.get(entry).add(difference.scenario);
  if (matching.length !== 1) {
    problems.push(`${matching.length === 0 ? "unrecorded" : "ambiguous"} difference: ${JSON.stringify(difference)}`);
  }
}
for (const [entry, scenarios] of valid ? used : []) {
  const missing = scenariosOf(entry).filter((name) => !scenarios.has(name));
  if (missing.length > 0) problems.push(`stale entry (no difference in ${missing.join(", ")}): ${JSON.stringify(entry)}`);
}
// app.js names the shared reload control in its view-unavailable messages, and
// causes.js in every other message that sends the user to it ("Select <label> to …").
const appReloadLabels = [...new Set([...((await readFile(`${assetRoot}/app.js`, "utf8"))
  + (await readFile(`${assetRoot}/causes.js`, "utf8")))
  .matchAll(/viewUnavailableMessage\("([^"]+)"\)|Select (?!Retry )([A-Z][a-z]*(?: [a-z]+)*) to /g)]
  .map((match) => match[1] ?? match[2]))].sort();
if (JSON.stringify(appReloadLabels) !== JSON.stringify([...reloadLabels].sort())) {
  problems.push(`app.js reload labels ${JSON.stringify(appReloadLabels)} differ from the pages' ${JSON.stringify([...reloadLabels].sort())}`);
}
const drift = allowed.filter((entry) => entry.kind === "drift");
const owners = OWNERS.map((owner) => `${owner}=${drift.filter((entry) => entry.owner === owner).length}`).join(" ");
if (problems.length === 0) {
  process.stdout.write(`ok drift=${drift.length} (${owners}) allowed=${allowed.length - drift.length}`
    + ` differences=${differences.length} scenarios=${SCENARIO_NAMES.size}\n`);
} else {
  process.stdout.write(`${problems.join("\n")}\n`);
}
process.exitCode = problems.length === 0 ? 0 : 1;
