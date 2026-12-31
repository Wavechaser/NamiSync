import assert from "node:assert/strict";
import { assetModules } from "./asset_modules.mjs";
import { FakeElement, FakeDocument } from "./fake_dom.mjs";
import { fakeRecoveryHandle } from "./fake_recovery_handle.mjs";
globalThis.document = new FakeDocument();
globalThis.HTMLElement = FakeElement;
globalThis.Element = FakeElement;
globalThis.queueMicrotask = (callback) => callback();
// Like HTMLElement.click(): a disabled control dispatches nothing.
FakeElement.prototype.click = function click() { if (!this.disabled) this.dispatch("click"); };
// Like a browser: detaching a node, which every move starts with, blurs focus inside it.
function blurInside(node) {
  const active = node.ownerDocument?.activeElement;
  if (active && node.contains(active)) node.ownerDocument.activeElement = null;
}
const { remove: removeNode, replaceChildren: replaceNodeChildren } = FakeElement.prototype;
FakeElement.prototype.remove = function remove() {
  if (this.parentElement !== null) blurInside(this);
  removeNode.call(this);
};
FakeElement.prototype.replaceChildren = function replaceChildren(...values) {
  for (const child of this.children) blurInside(child);
  replaceNodeChildren.apply(this, values);
};
const modules = await assetModules(process.argv[2], {
  "icons.js": 'export function createIcon(document, name, size) { const icon = document.createElement("svg"); icon.dataset.icon = name; icon.dataset.size = size; return icon; }',
  // The presets card's bridge: each call is recorded and answered by the scenario.
  "bridge.js": `
    export class BridgeTransportError extends Error {}
    export class BridgeCommandError extends Error {}
    const answer = (name, args) => { globalThis.setupPresets.calls.push(name); return globalThis.setupPresets[name](...args); };
    export const readPresets = (...args) => answer("read", args);
    export const probePresets = (...args) => answer("probe", args);
    export const applyPreset = (...args) => answer("apply", args);
    export const saveSyncPreset = (...args) => answer("save", args);
    export const saveInventoryPreset = (...args) => answer("save", args);
    export const recoverPresets = (...args) => answer("recover", args);`,
});
globalThis.setupPresets = { calls: [] };
const flush = async () => { for (let count = 0; count < 20; count += 1) await Promise.resolve(); };
const { createSetupPanel: createRawSetupPanel } = await modules.load("setup.js");
const { createPresetsStore } = await modules.load("preset_commands.js");
const { cause, wording } = await modules.load("causes.js");
// Each fixture model also carries the facts setup_commands.js derives beside the form
// (page batch, recent-pair probes, outcomes), so it renders as its own view.
const createSetupPanel = (...args) => {
  const panel = createRawSetupPanel(...args);
  return { ...panel, render: (model) => panel.render(model, model) };
};
function byClass(root, className) {
  if (root.classList?.contains(className)) return root;
  for (const child of root.children ?? []) {
    const match = byClass(child, className);
    if (match) return match;
  }
  return null;
}
function allByClass(root, className, values = []) {
  if (root.classList?.contains(className)) values.push(root);
  for (const child of root.children ?? []) allByClass(child, className, values);
  return values;
}

function createHarness(extraCallbacks = {}) {
  const events = [];
  const panel = createSetupPanel({
    onEdit: (...value) => events.push(["edit", ...value]),
    onValidate: (...value) => events.push(["validate", ...value]),
    onPick: (...value) => events.push(["pick", ...value]),
    onRecent: (...value) => events.push(["recent", ...value]),
    onRecentPair: (...value) => events.push(["recent-pair", ...value]),
    onRefreshRecents: () => events.push(["refresh-recents"]),
    onMode: (...value) => events.push(["mode", ...value]),
    onOption: (...value) => events.push(["option", ...value]),
    onAddFilter: (...value) => events.push(["add-filter", ...value]),
    onRemoveFilter: (...value) => events.push(["remove-filter", ...value]),
    onMount: (...value) => events.push(["mount", ...value]),
    onPlanAgainMount: (...value) => events.push(["plan-mount", ...value]),
    onStartPlan: () => events.push(["start-plan"]),
    onStartInventory: () => events.push(["start-inventory"]),
    onAddPair: () => events.push(["add-pair"]),
    onRemoveBatchRow: (row) => events.push(["remove-batch", row]),
    onClearBatchResults: () => events.push(["clear-batch"]),
    onStartBatch: () => events.push(["start-batch"]),
    onPlanAgain: () => events.push(["plan-again"]),
    ...extraCallbacks,
  });

  const options = {
    filters: ["  raw\\filter  "], deletion_policy: "trash", trash_on_update: false,
    preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
    propagate_source_casing: false, verify_after_execute: false,
  };
  const model = {
    setup: {
      setup_state: "default",
      task_kind: null,
      recents: {
        sources: [
          { location_id: "7", display: "<recent>", last_used_at: "2026-09-11T00:00:00+00:00" },
          { location_id: "10", display: "second recent", last_used_at: "2026-09-10T00:00:00+00:00" },
        ],
        targets: [],
        pairs: [{
          mapping_id: "9",
          source: { location_id: "7", display: "<pair-source>", last_used_at: "2026-09-11T00:00:00+00:00" },
          target: { location_id: "8", display: "pair-target", last_used_at: "2026-09-11T00:00:00+00:00" },
          last_used_at: "2026-09-11T00:00:00+00:00",
        }],
      },
      plan_again: null,
    },
    recentPairAvailability: { "9": { source: "online", target: "online" } },
    options,
    mode: "sync-plan",
    source: {
      text: "C:\\typed", candidate: null, continuationId: `slot-${"1".repeat(32)}`,
      mountIndex: null, location: { state: "ambiguous", detail: "Choose a mount.", candidates: ["M:\\"] },
    },
    target: { text: "D:\\target", continuationId: null, mountIndex: null, location: null },
    batch: [], batchRunning: false, batchUnknown: false, batchFull: false,
    canCheckBatch: false, originPending: false, editable: true, artifactReady: false,
    attempt: null, actionMessage: null,
    canPlanAgain: false, planAgainMounts: { source: null, target: null },
  };
    panel.render(model);
    const locations = allByClass(panel.element, "nami-setup__location");
    const firstSource = byClass(locations[0], "nami-setup__path");
    const feedback = byClass(panel.element, "nami-setup__action-status");
    const locationFeedback = allByClass(feedback, "nami-setup__location-status");
    const actions = byClass(panel.element, "nami-setup__actions").children.filter((item) => item.tagName === "BUTTON");
    const startPlan = actions[0], addPair = actions[2];
    const startBatch = byClass(panel.element, "nami-setup__batch-actions").children[1];
    const filterControls = byClass(panel.element, "nami-setup__filter-controls");
    return { events, panel, options, model, locations, firstSource, feedback, locationFeedback,
      actions, startPlan, addPair, startBatch, filterControls };
}

function feedbackAndMount(harness) {
  const { locationFeedback, feedback, panel, firstSource, locations } = harness;
  assert.equal(locationFeedback[1].textContent, "");
  assert.equal(locationFeedback[1].hidden, true);
  assert.equal(locationFeedback[0].textContent, "Source: Choose a mount.");
  assert.equal(feedback.parentNode, byClass(panel.element, "nami-setup__actions"));
  assert.equal(firstSource.getAttribute("aria-describedby"), locationFeedback[0].id);
  assert.equal(allByClass(locations[0], "nami-setup__location-status").length, 0,
    "folder feedback belongs to the action row, not below the input");
  const mount = byClass(locations[0], "nami-setup__mount");
  assert.equal(mount.dataset.mountIndex, "0");
  mount.dispatch("click");
}

function recentPairs(harness) {
  const { panel, model } = harness;
  const pair = byClass(panel.element, "nami-setup__recent-pair");
  const recentPairTable = byClass(panel.element, "nami-setup__recent-pair-table");
  assert.equal(recentPairTable.children[1].children.length, 5, "recent table retains five row slots");
  assert.ok(allByClass(panel.element, "nami-setup__pair-viewport").length === 2);
  assert.deepEqual(
    allByClass(pair, "nami-setup__availability").map((item) => item.dataset.availability),
    ["online", "online"],
  );
  const pairSelect = byClass(pair, "nami-setup__pair-select");
  pairSelect.focus();
  pairSelect.dispatch("click");
  panel.render(model);
  assert.equal(byClass(panel.element, "nami-setup__pair-select"), pairSelect, "recent pair controls retain identity across renders");
  assert.equal(globalThis.document.activeElement, pairSelect, "recent pair focus survives a render");
}

function recentNavigation(harness) {
  const { panel, model, locations, firstSource, events } = harness;
  const recentTrigger = byClass(locations[0], "nami-setup__recent-trigger");
  const recentPopup = byClass(locations[0], "nami-setup__recent-popup");
  assert.deepEqual(allByClass(recentTrigger, "nami-setup__caret").map((item) => item.dataset.icon),
    ["chevron-down", "chevron-up"]);
  recentTrigger.dispatch("keydown", { key: "ArrowDown" });
  assert.equal(recentTrigger.getAttribute("aria-expanded"), "true");
  const control = firstSource.parentElement;
  const overOption = { target: recentPopup.querySelector("[role=option]"), dataTransfer: { files: [{}] } };
  const before = events.length;
  control.dispatch("dragover", { target: firstSource, dataTransfer: {} });
  assert.ok(control.classList.contains("nami-setup__path-control--drop"));
  control.dispatch("dragover", overOption);
  assert.ok(!control.classList.contains("nami-setup__path-control--drop"));
  control.dispatch("drop", overOption);
  assert.equal(events.length, before);
  firstSource.disabled = true;
  control.dispatch("drop", { target: firstSource, dataTransfer: { files: [{}] } });
  assert.equal(events.length, before);
  firstSource.disabled = false;
  recentPopup.dispatch("keydown", { key: "Enter" });
  assert.equal(recentTrigger.getAttribute("aria-expanded"), "false");
  recentTrigger.dispatch("keydown", { key: "ArrowDown" });
  const previousSources = model.setup.recents.sources;
  model.setup.recents.sources = [{ ...previousSources[0], display: "Updated recent" }];
  panel.render(model);
  assert.equal(recentPopup.hidden, true, "same-form recent reload closes the old popup");
  assert.equal(recentTrigger.getAttribute("aria-expanded"), "false");
  assert.equal(globalThis.document.activeElement, recentTrigger, "recent reload restores focus before replacing options");
  recentTrigger.dispatch("keydown", { key: "ArrowDown" });
  model.setup.recents.sources = [];
  panel.render(model);
  assert.equal(recentPopup.hidden, true);
  assert.equal(recentTrigger.disabled, true);
  assert.equal(globalThis.document.activeElement, firstSource, "empty recents restore focus to the editable path");
  model.setup.recents.sources = previousSources;
  panel.render(model);
  recentTrigger.dispatch("click");
  const pointerOptions = recentPopup.querySelectorAll("[role=option]");
  assert.ok(pointerOptions.every((option) => option.getAttribute("data-active") === null),
    "pointer-open recents have no default active treatment");
  recentTrigger.dispatch("keydown", { key: "ArrowUp" });
  assert.equal(globalThis.document.activeElement, pointerOptions[1], "ArrowUp from neutral opens at the last recent");
  assert.equal(pointerOptions[1].getAttribute("data-active"), "");
  pointerOptions[0].dispatch("pointerenter");
  assert.ok(pointerOptions.every((option) => option.getAttribute("data-active") === null),
    "pointer handoff clears keyboard active treatment");
  recentPopup.dispatch("keydown", { key: "Enter" });
  assert.equal(events.at(-1)[2], previousSources[1], "Enter chooses the still-focused option after pointer handoff");
  assert.equal(recentPopup.hidden, true);
  assert.ok(pointerOptions.every((option) => option.getAttribute("data-active") === null),
    "choosing a recent resets active treatment before the next open");
}

function options(harness) {
  const { panel, model, filterControls } = harness;
  const moreOptions = byClass(panel.element, "nami-setup__more-summary");
  const advancedOptions = byClass(panel.element, "nami-setup__advanced-options");
  assert.equal(moreOptions.tagName, "BUTTON");
  assert.equal(moreOptions.getAttribute("aria-controls"), "setup-advanced-options");
  assert.equal(moreOptions.getAttribute("aria-expanded"), "false");
  assert.deepEqual(allByClass(moreOptions, "nami-setup__more-caret").map((item) => item.dataset.icon),
    ["chevron-down", "chevron-up"]);
  assert.equal(advancedOptions.hidden, true);
  moreOptions.dispatch("click");
  assert.equal(moreOptions.getAttribute("aria-expanded"), "true");
  assert.equal(advancedOptions.hidden, false);
  assert.ok(allByClass(advancedOptions, "nami-setup__option").every((label) =>
    label.children.length === 2 && label.children[0].getAttribute("role") === "switch" && label.children[1].tagName === "SPAN"));

  assert.deepEqual(filterControls.children.map((item) => item.tagName), ["INPUT", "BUTTON"]);
  panel.render(model);
  assert.equal(moreOptions.getAttribute("aria-expanded"), "true", "advanced disclosure survives a render");
  assert.equal(advancedOptions.hidden, false);
  const primaryOptions = byClass(panel.element, "nami-setup__primary-options");
  const verifyToggle = byClass(panel.element, "nami-setup__verify-row").children[0];
  const additiveToggle = byClass(panel.element, "nami-setup__additive-row").children[0];
  assert.equal(verifyToggle.getAttribute("role"), "switch");
  assert.equal(additiveToggle.getAttribute("role"), "switch");
  assert.deepEqual(primaryOptions.children.slice(0, 2).map((item) => item.children[1].textContent), ["Verify execution", "Additive sync"]);
  assert.equal(additiveToggle.checked, false);
  additiveToggle.checked = true;
  additiveToggle.dispatch("change");
}

function recentAvailability(harness) {
  const { model, panel } = harness;
  model.recentPairAvailability = { "9": { source: "online", target: "offline" } };
  panel.render(model);
  const offlinePair = byClass(panel.element, "nami-setup__recent-pair");
  assert.equal(offlinePair.getAttribute("aria-disabled"), "false");
  assert.equal(byClass(offlinePair, "nami-setup__pair-select").disabled, false);
  assert.deepEqual(
    allByClass(offlinePair, "nami-setup__availability").map((item) => item.children[1].textContent),
    ["Online", "Offline"],
    "a mixed pair retains both endpoint truths while selection is disabled",
  );
  assert.deepEqual(allByClass(offlinePair, "nami-setup__pair-path-value").map((item) => item.textContent), ["<pair-source>", "pair-target"]);
}

// Recent pairs is a row-action data table: the page owns the table and header,
// rows are kept by mapping, and a row click selects only through the button.
function recentPairKeys(harness) {
  const { model, panel, events } = harness;
  const table = byClass(panel.element, "nami-setup__recent-pair-table");
  const [head, body] = table.children;
  assert.equal(table.getAttribute("role"), "table");
  assert.equal(head.getAttribute("role"), "rowgroup");
  assert.equal(head.children[0].getAttribute("role"), "row");
  assert.deepEqual(head.children[0].children.map((cell) => [cell.getAttribute("role"), cell.textContent]),
    [["columnheader", "Folders"], ["columnheader", "Availability"]]);
  assert.equal(body.getAttribute("role"), "rowgroup");
  assert.ok(body.classList.contains("nami-data-table--row-action"));
  assert.equal(body.style.getPropertyValue("--row-h"), "56px");
  const rowsOf = () => body.children.filter((row) => row.classList.contains("nami-setup__recent-pair"));
  const fillersOf = () => body.children.filter((row) => row.classList.contains("nami-data-table__row--filler"));
  const assertSlots = (rowCount) => {
    assert.equal(rowsOf().length, rowCount);
    assert.equal(fillersOf().length, 5 - rowCount, "five slots in all");
    assert.ok(body.children.slice(rowCount).every((row) => row.ariaHidden === "true" && row.inert === true));
  };
  assertSlots(1);
  const [pairRow] = rowsOf();
  assert.equal(pairRow.getAttribute("role"), "row");
  assert.ok(pairRow.children.every((cell) => cell.getAttribute("role") === "cell"));
  const select = byClass(pairRow, "nami-setup__pair-select");
  const statusCell = byClass(pairRow, "nami-setup__availability-cell");
  assert.equal(select.dataset.rowAction, "", "the select button is the row's one action");

  pairRow.dispatch("click", { target: statusCell });
  assert.deepEqual(events.at(-1), ["recent-pair", model.setup.recents.pairs[0], model]);
  const before = events.length;

  // An online pair selects once, with the current pair, from anywhere on the row.
  const current = { ...model.setup.recents.pairs[0] };
  model.setup.recents.pairs = [current];
  model.recentPairAvailability = { "9": { source: "online", target: "online" } };
  panel.render(model);
  assert.equal(rowsOf()[0], pairRow, "an update keeps the row");
  pairRow.dispatch("click", { target: statusCell });
  assert.equal(events.length, before + 1);
  assert.equal(events.at(-1)[1], current, "a row click selects the current pair, not the one the row was built with");
  pairRow.dispatch("click", { target: byClass(select, "nami-setup__pair-path") });
  assert.equal(events.length, before + 1, "a click inside the button is not forwarded again");

  // A front insert keeps the shifted row's element and button, unmoved, so
  // focus inside it survives; a removed key drops its row.
  const inserted = {
    mapping_id: "11",
    source: { location_id: "12", display: "new-source", last_used_at: "2026-09-12T00:00:00+00:00" },
    target: { location_id: "13", display: "new-target", last_used_at: "2026-09-12T00:00:00+00:00" },
    last_used_at: "2026-09-12T00:00:00+00:00",
  };
  const moved = [];
  const insertBefore = body.insertBefore;
  body.insertBefore = function (value, reference) { moved.push(value); return insertBefore.call(this, value, reference); };
  select.focus();
  model.setup.recents.pairs = [inserted, current];
  panel.render(model);
  assert.deepEqual(rowsOf().map((row) => row.dataset.mappingId), ["11", "9"]);
  assert.equal(rowsOf()[1], pairRow);
  assert.equal(byClass(pairRow, "nami-setup__pair-select"), select);
  assert.ok(!moved.includes(pairRow), "the shifted row is never moved");
  assert.equal(globalThis.document.activeElement, select, "focus on the shifted row survives the insert");
  assert.equal(byClass(rowsOf()[0], "nami-setup__pair-select").disabled, false, "unknown availability permits selection");
  assertSlots(2);
  // Refresh retains focus and permits both button and row activation.
  const checkingSelect = byClass(rowsOf()[0], "nami-setup__pair-select");
  checkingSelect.focus();
  model.recentPairAvailability = { ...model.recentPairAvailability, "11": { source: "checking", target: "checking" } };
  panel.render(model);
  assert.equal(globalThis.document.activeElement, checkingSelect, "a checking pair's select keeps focus");
  assert.equal(checkingSelect.disabled, false, "a checking pair's select stays focusable");
  assert.equal(checkingSelect.ariaDisabled, "false");
  const beforeChecking = events.length;
  checkingSelect.dispatch("click");
  rowsOf()[0].dispatch("click", { target: statusCell });
  assert.equal(events.length, beforeChecking + 2);
  model.recentPairAvailability = { ...model.recentPairAvailability, "11": { source: "offline", target: "checking" } };
  panel.render(model);
  assert.equal(checkingSelect.disabled, false);
  model.closePending = true;
  panel.render(model);
  assert.equal(checkingSelect.disabled, true, "Close still blocks selection");
  model.closePending = false;
  body.insertBefore = insertBefore;
  const insertedRow = rowsOf()[0];
  model.setup.recents.pairs = [current];
  panel.render(model);
  assert.equal(insertedRow.parentElement, null, "a removed pair drops its row");
  assert.deepEqual(rowsOf(), [pairRow]);
  assertSlots(1);
}

function admissionControls(harness) {
  const { panel, model, startBatch, startPlan, firstSource, addPair, actions } = harness;
  assert.equal(startBatch.textContent, "Create batch");
  assert.equal(startPlan.disabled, true, "an ambiguous row requires an explicit mount choice");
  model.source.location = null;
  model.source.candidate = { kind: "literal_path", path: "C:\\typed", selected_mount: null };
  panel.render(model);
  assert.equal(startPlan.disabled, false, "nonempty unadmitted rows stay startable for admission on Start");
  model.source.location = { state: "missing", choice_id: null, detail: "[WinError 2] Missing.", candidates: [] };
  panel.render(model);
  assert.equal(startPlan.disabled, false, "a missing row stays startable for a fresh retry");
  model.source.pending = true;
  panel.render(model);
  assert.equal(firstSource.disabled, false, "a delayed folder choice permits deliberate editing");
  assert.equal(startPlan.disabled, true);
  assert.equal(addPair.disabled, true);
  model.source.admissionPromise = Promise.resolve(null);
  panel.render(model);
  assert.equal(startPlan.disabled, false, "blur admission cannot disable Create during a pointer gesture");
  assert.equal(addPair.disabled, false, "blur admission cannot disable Add pair during a pointer gesture");
  model.mode = "inventory";
  panel.render(model);
  assert.equal(actions[1].disabled, false, "inventory activation waits for blur admission too");
  model.mode = "sync-plan";
  model.source.admissionPromise = null;
  panel.render(model);
  assert.equal(allByClass(panel.element, "nami-button--secondary").some(
    (button) => button.textContent === "Retry folder outcome" && !button.hidden), false,
  "CURRENT folder admission exposes no ineffective outcome retry");
  model.source.pending = false;
}

function batchControls(harness) {
  const { model, panel, options, startPlan, startBatch, addPair, events } = harness;
  const queuedBatchRow = {
    source: { text: "C:\\batch-source" }, target: { text: "D:\\batch-target" },
    state: "queued", options: structuredClone(options), message: cause("batch_ready"),
  };
  model.batch = [queuedBatchRow];
  model.batchRunning = true;
  panel.render(model);
  const renderedBatch = byClass(panel.element, "nami-setup__batch-row");
  const batchTable = byClass(panel.element, "nami-setup__batch-table");
  assert.deepEqual(batchTable.children[0].children[0].children.map((item) => item.children[0]?.textContent ?? item.ariaLabel),
    ["Folders", "Settings", "Status", "Actions"]);
  assert.equal(batchTable.children[1].children.length, 5, "batch table retains five row slots");
  // The batch is a flat data table: the page owns the table and its header,
  // the shared table owns rows, cells and inert fillers, and a row click
  // forwards nothing, so the remove button stays the row's only control.
  const [batchHead, batchBody] = batchTable.children;
  assert.equal(batchTable.getAttribute("role"), "table");
  assert.equal(batchTable.ariaLabel, "Pair creation results");
  assert.equal(batchHead.getAttribute("role"), "rowgroup");
  assert.equal(batchHead.children[0].getAttribute("role"), "row");
  assert.ok(batchHead.children[0].children.every((cell) => cell.getAttribute("role") === "columnheader"));
  assert.equal(batchBody.getAttribute("role"), "rowgroup");
  assert.ok(batchBody.classList.contains("nami-data-table"));
  assert.ok(!batchBody.classList.contains("nami-data-table--row-action"));
  assert.equal(batchBody.style.getPropertyValue("--row-h"), "56px");
  assert.equal(batchBody.children[0], renderedBatch);
  assert.equal(renderedBatch.getAttribute("role"), "row");
  assert.deepEqual(renderedBatch.children.map((cell) => cell.getAttribute("role")), ["cell", "cell", "cell", "cell"]);
  assert.ok(batchBody.children.slice(1).every((row) => row.classList.contains("nami-data-table__row--filler") &&
    row.ariaHidden === "true" && row.inert === true), "four inert fillers follow one row");
  const beforeRowClick = events.length;
  renderedBatch.dispatch("click", { target: byClass(renderedBatch, "nami-setup__batch-status") });
  assert.equal(events.length, beforeRowClick, "a batch row click forwards nothing");
  assert.deepEqual(byClass(renderedBatch, "nami-setup__batch-settings").children.map((item) => item.textContent),
    ["Verify: Off", "Deletion: Trash"]);
  assert.deepEqual(allByClass(renderedBatch, "nami-setup__batch-path").map((item) =>
    [item.children[0].textContent, item.children[1].textContent, item.title]), [
    ["Source: ", "C:\\batch-source", "C:\\batch-source"], ["Target: ", "D:\\batch-target", "D:\\batch-target"],
  ]);
  assert.equal(byClass(renderedBatch, "nami-setup__batch-status").textContent, "Ready");
  assert.equal(byClass(renderedBatch, "nami-setup__batch-status").title, "Ready to create.");
  assert.equal(startPlan.hidden, false);
  assert.equal(startPlan.disabled, true, "a queued batch keeps single Create visible but unavailable");
  assert.equal(startBatch.hidden, false);
  assert.equal(byClass(panel.element, "nami-setup__clear-batch").hidden, false);
  assert.equal(byClass(panel.element, "nami-setup__clear-batch").disabled, true,
    "Clear results stays visible but disabled for queued-only rows");
  byClass(renderedBatch, "nami-setup__batch-remove").dispatch("click");
  assert.equal(events.at(-1)[1], queuedBatchRow, "remove carries the rendered batch row");
  panel.render(model);
  assert.notEqual(batchBody.children[0], renderedBatch, "every render rebuilds each batch row");
  assert.equal(batchBody.children.length, 5);
  model.batch = [{ ...queuedBatchRow, state: "created", options: { ...options, deletion_policy: "additive", verify_after_execute: true }, message: cause("batch_created") }];
  panel.render(model);
  const createdRemove = byClass(byClass(panel.element, "nami-setup__batch-row"), "nami-setup__batch-remove");
  assert.ok(createdRemove.hidden && createdRemove.disabled, "a settled row offers no remove");
  assert.deepEqual(byClass(byClass(panel.element, "nami-setup__batch-row"), "nami-setup__batch-settings").children.map((item) => item.textContent),
    ["Verify: On", "Deletion: Additive"], "terminal rows retain their attempted settings");
  assert.equal(startPlan.hidden, false, "single Create stays visible after the batch settles");
  assert.equal(startBatch.hidden, false);
  assert.equal(startBatch.disabled, true, "Create batch stays visible but disabled for settled-only rows");
  assert.equal(byClass(panel.element, "nami-setup__clear-batch").hidden, false);
  assert.equal(byClass(panel.element, "nami-setup__clear-batch").disabled, false);
  byClass(panel.element, "nami-setup__clear-batch").dispatch("click");
  model.batch = Array.from({ length: 6 }, () => queuedBatchRow);
  panel.render(model);
  assert.equal(allByClass(batchBody, "nami-setup__batch-row").length, 6);
  assert.equal(allByClass(batchBody, "nami-data-table__row--filler").length, 0, "rows past five slots leave no filler");
  model.batch = [{ ...queuedBatchRow, state: "submitting", stage: "preparing", message: cause("batch_preparing") }];
  panel.render(model);
  const pendingRemove = byClass(byClass(panel.element, "nami-setup__batch-row"), "nami-setup__batch-remove");
  assert.ok(!pendingRemove.hidden && !pendingRemove.disabled);
  assert.equal(pendingRemove.ariaLabel, "Remove pending folder pair");
  model.batch = [queuedBatchRow];
  panel.render(model);
  assert.equal(startPlan.disabled, true, "active batch disables form start");
  assert.equal(startBatch.disabled, true, "active batch disables reentrant batch start");
  model.batchRunning = false;
  model.batchUnknown = true;
  model.batch = [{ ...queuedBatchRow, state: "unknown", message: cause("batch_creating_task") }];
  panel.render(model);
  assert.equal(startBatch.hidden, false);
  assert.equal(startBatch.disabled, true, "unknown rows cannot start a batch");
  assert.equal(byClass(panel.element, "nami-setup__clear-batch").disabled, true,
    "unknown rows cannot be cleared as terminal results");
  model.batchUnknown = false;
  // A batch Pause all stopped: Create batch and the task type wait for Resume all, nothing else does.
  model.batch = [queuedBatchRow];
  model.batchHalted = model.modeLocked = true;
  panel.render(model);
  assert.equal(startBatch.disabled, true, "a halted batch is not started again by Create batch");
  assert.equal(addPair.disabled, false);
  assert.equal(harness.firstSource.disabled, false);
  const typeOptions = allByClass(panel.modeSelector, "nami-selector-bar__item");
  assert.deepEqual(typeOptions.map((item) => item.ariaDisabled), ["true", "true", "true"]);
  assert.deepEqual(allByClass(panel.modeSelector, "nami-selector-bar__tip").map((item) => item.textContent),
    Array(3).fill("Task type is locked while its batch is paused."));
  model.batchHalted = model.modeLocked = false;
  panel.render(model);
  assert.equal(startBatch.disabled, false);
  assert.deepEqual(typeOptions.map((item) => item.ariaDisabled), [null, null, null]);
  model.canCheckBatch = true;
  model.batchRunning = true;
  model.batch = [{ ...queuedBatchRow, state: "submitting",
    recovery: fakeRecoveryHandle({ canCheck: true, message: cause("outcome_pending") }), message: cause("batch_creating_task") }];
  panel.render(model);
  assert.equal(startBatch.textContent, "Check outcome");
  assert.equal(startBatch.disabled, false, "a submitting row exposes read-only original checks");
  assert.equal(byClass(panel.element, "nami-setup__batch-status").textContent, "Outcome unavailable");
  model.batchUnknown = true;
  model.batch.unshift({ ...queuedBatchRow, state: "unknown" });
  panel.render(model);
  assert.equal(startBatch.disabled, false, "an earlier unknown cannot hide a later original check");
  model.batch.shift();
  model.batchUnknown = false;
  model.mode = "inventory";
  panel.render(model);
  assert.equal(startBatch.hidden, false);
  assert.equal(startBatch.disabled, true, "inventory mode retains but disables the batch check");
  model.mode = "sync-plan";
  model.editable = false;
  panel.render(model);
  assert.equal(startBatch.hidden, false);
  assert.equal(startBatch.disabled, true, "a noneditable form retains but disables the batch check");
  model.editable = true;
  model.batchRunning = false;
  model.batch = [queuedBatchRow];
  model.canCheckBatch = false;
  model.batchFull = true;
  panel.render(model);
  assert.equal(addPair.disabled, true, "the page-wide batch cap disables Add pair");
  model.batchFull = false;
  model.closePending = true;
  panel.render(model);
  assert.equal(startBatch.disabled, true, "pending origin close disables batch start");
  const lockedMode = byClass(panel.modeSelector, "nami-selector-bar__options");
  assert.ok(lockedMode.children.every((item) => item.ariaDisabled === "true"));
  lockedMode.children[1].click();
  model.attempt = { kind: "sync-plan", running: false, retry() {} };
  panel.render(model);
  assert.equal(startPlan.disabled, true, "pending origin close disables exact form retry");
  model.closePending = false;
  model.attempt = { kind: "sync-plan", running: true, retry: null };
  panel.render(model);
  assert.equal(startBatch.disabled, true, "active form attempt disables batch start");
  model.attempt = null;
  model.batch = [];
  panel.render(model);
  harness.queuedBatchRow = queuedBatchRow;
}

function editAndFreeze(harness) {
  const { model, panel, firstSource, locations, filterControls, feedback, locationFeedback } = harness;
  firstSource.value = "C:\\edited";
  firstSource.dispatch("input");
  const clearSource = byClass(locations[0], "nami-setup__clear");
  assert.equal(clearSource.hidden, false);
  let preventedClearFocus = false;
  clearSource.dispatch("pointerdown", { preventDefault() { preventedClearFocus = true; } });
  assert.equal(preventedClearFocus, true);
  firstSource.dispatch("blur", { relatedTarget: clearSource });
  clearSource.dispatch("blur", { relatedTarget: firstSource });
  firstSource.dispatch("blur", { relatedTarget: clearSource });
  clearSource.dispatch("blur", { relatedTarget: locations[1] });
  clearSource.dispatch("click");
  clearSource.dispatch("blur", { relatedTarget: null });
  assert.equal(firstSource.value, "");
  assert.equal(clearSource.hidden, true);
  assert.equal(globalThis.document.activeElement, firstSource);
  firstSource.value = "C:\\edited";
  firstSource.dispatch("input");
  firstSource.dispatch("keydown", { key: "Enter" });
  const filterInput = filterControls.children[0];
  filterInput.value = "  no-normalize\\  ";
  filterInput.dispatch("keydown", { key: "Enter" });
  const mode = byClass(panel.modeSelector, "nami-selector-bar__options");
  assert.equal(mode.ariaLabel, "Task type");
  assert.equal(feedback.hidden, false, "folder errors keep the shared feedback visible");
  assert.equal(locationFeedback[0].textContent, "Source: Folder not found. Check the path or choose another folder.");
  model.source.location = null;
  panel.render(model);
  assert.equal(feedback.hidden, true, "clearing the last error clears feedback");
  model.actionMessage = cause("task_start_refused");
  panel.render(model);
  assert.equal(feedback.children[0].textContent, wording(model.actionMessage));
  assert.equal(feedback.hidden, false);
  model.actionMessage = null;
  model.target.location = { state: "missing", choice_id: null, detail: "Reconnect target.", candidates: [] };
  mode.dispatch("keydown", { key: "ArrowRight", target: mode.children[0] });
  panel.render({
    ...model, options: null, editable: false, mode: "inventory",
    setup: { ...model.setup, setup_state: "frozen", task_kind: "inventory" },
  });
  assert.equal(byClass(allByClass(panel.element, "nami-setup__location")[0], "nami-setup__path"), firstSource, "renders retain the active source input");
  assert.equal(firstSource.disabled, true);
  assert.equal(panel.modeSelector.hidden, true, "a frozen task has no Setup selector");
  assert.equal(locationFeedback[1].hidden, true, "Inventory does not display the hidden Target's error");
  assert.equal(feedback.children.at(-1).textContent, "This inventory's reviewed root is frozen.");
  assert.equal(allByClass(panel.element, "nami-setup__location")[0].children[0].children[0].textContent, "Root");
  // The view's session state words a frozen task's guidance.
  panel.render({
    ...model, options: null, editable: false, mode: "inventory", sessionState: "active",
    setup: { ...model.setup, setup_state: "frozen", task_kind: "inventory" },
  });
  assert.equal(feedback.children.at(-1).textContent, "Inventory is being created from the selected root.");
  panel.render({
    ...model, options: null, editable: false, mode: "sync-plan", sessionState: "active", artifactReady: false,
    setup: { ...model.setup, setup_state: "frozen", task_kind: "sync-plan" },
  });
  assert.equal(feedback.children.at(-1).textContent, "Planning is in progress. Reviewed folders and options are frozen.");
}

function callbackContract(harness) {
  const { events, model } = harness;
  const { queuedBatchRow } = harness;
  assert.deepEqual(events, [
    ["mount", "source", 0],
    ["recent-pair", model.setup.recents.pairs[0], model],
    ["recent", "source", model.setup.recents.sources[0]],
    ["recent", "source", model.setup.recents.sources[1]],
    ["option", "deletion_policy", "additive"],
    ["remove-batch", queuedBatchRow],
    ["clear-batch"],
    ["edit", "source", "C:\\edited"],
    ["validate", "source"],
    ["edit", "source", ""],
    ["edit", "source", "C:\\edited"],
    ["validate", "source", true],
    ["add-filter", "  no-normalize\\  "],
    ["mode", "inventory"],
  ]);
}

// Presets (M2-B13b): the card mounts only for a host that applies presets, and
// its states never reach Setup's own controls.
const folderKey = name => name.charCodeAt(0).toString(16).padStart(64, "0");
const syncPreset = (name) => ({ name, folders_key:folderKey(name), kind: "sync", source: "src", target: "", root: null,
  source_serial: "A", target_serial: "B", root_serial: null, flags: {
  deletion_policy: "trash", trash_on_update: false, preserve_created: true, preserve_acl: false,
  propagate_source_casing: false, verify_after_execute: false, filter_count: 0 } });
const probed = (name, source_state, target_state) => ({ name, folders_key:folderKey(name), source_state, target_state,
  root_state: null, source_label: null, target_label: null, root_label: null });
const presetRows = (panel) => allByClass(panel.element, "nami-presets__row");
const presetSelect = (row) => byClass(row, "nami-presets__select");

function withPresets(read, probe) {
  Object.assign(globalThis.setupPresets, { read: () => Promise.resolve(read), probe });
  const applied = [];
  const harness = createHarness({ presets: createPresetsStore(), onApplyPreset: (application) => applied.push(application) });
  return { ...harness, applied };
}

async function presetsPlacement(harness) {
  assert.equal(byClass(harness.panel.element, "nami-presets"), null, "no card without onApplyPreset");
  assert.deepEqual(globalThis.setupPresets.calls, [], "no card, no preset reads");
  const names = ["Home", "Away"];
  const { panel, model, applied } = withPresets({ state: "ready", presets: names.map(syncPreset) },
    () => Promise.resolve({ state: "ready", presets: names.map((name) => probed(name, "resolved", "resolved")) }));
  await flush();
  const card = byClass(panel.element, "nami-presets");
  const [setupCard, middle, recentCard, ...rest] = panel.element.children;
  assert.ok(!setupCard.contains(panel.modeSelector) && middle === card
    && recentCard === byClass(panel.element, "nami-setup__recent-pairs") && rest.length === 0,
  "the card sits between Setup and Recent pairs");
  assert.deepEqual(globalThis.setupPresets.calls, ["read", "probe"]);
  assert.equal(card.hidden, false);
  const moreOptions = byClass(panel.element, "nami-setup__more-summary");
  const advancedOptions = byClass(panel.element, "nami-setup__advanced-options");
  assert.equal(advancedOptions.hidden, true);
  const application = { disposition: "applied", reason: null, preset: syncPreset("Away"),
    source: { purpose: "source", state: "resolved" }, target: { purpose: "target", state: "resolved" },
    root: null, options: model.options };
  globalThis.setupPresets.apply = () => Promise.resolve(application);
  presetSelect(presetRows(panel)[1]).dispatch("click");
  await flush();
  assert.deepEqual(applied, [application]);
  assert.equal(moreOptions.getAttribute("aria-expanded"), "true", "an applied preset shows every option");
  assert.equal(advancedOptions.hidden, false);
  model.editable = false;
  panel.render(model);
  assert.equal(card.hidden, true, "a frozen Setup shows no presets");
}

async function presetsAvailability() {
  const names = ["Both", "Offline"];
  let probe;
  const { panel, model } = withPresets({ state: "ready", presets: names.map(syncPreset) },
    () => new Promise((resolve) => { probe = resolve; }));
  await flush();
  const [both, offline] = presetRows(panel);
  assert.equal(presetSelect(both).disabled, false, "a checking row stays focusable");
  assert.notEqual(presetSelect(both).ariaDisabled, "true");
  presetSelect(both).focus();
  probe({ state: "ready", presets: [probed("Both", "resolved", "resolved"), probed("Offline", "resolved", "offline")] });
  await flush();
  assert.equal(globalThis.document.activeElement, presetSelect(both), "settling keeps the focused row");
  assert.equal(presetSelect(both).disabled, false);
  assert.notEqual(presetSelect(both).ariaDisabled, "true");
  assert.equal(presetSelect(offline).disabled, false, "an Offline row can be tried");
  assert.equal(offline.getAttribute("aria-disabled"), "false");
  assert.equal(offline.title, "Target: Its volume is not connected.");
  globalThis.setupPresets.apply = async () => ({disposition:"refused", reason:"not-found"});
  offline.dispatch("click", { target: byClass(offline, "nami-presets__folders") });
  presetSelect(offline).click();
  await flush();
  assert.equal(globalThis.setupPresets.calls.filter(call => call === "apply").length, 1);
  // A refresh puts the focused row back to checking without dropping focus.
  globalThis.setupPresets.probe = () => new Promise(() => {});
  byClass(panel.element, "nami-presets__refresh").dispatch("click");
  await flush();
  assert.equal(globalThis.document.activeElement, presetSelect(both));
  assert.equal(presetSelect(both).disabled, false);
  assert.notEqual(presetSelect(both).ariaDisabled, "true");
  // While a close (or a Create attempt or batch) is pending, Setup's controls
  // take no input, and neither does the card.
  model.closePending = true;
  panel.render(model);
  assert.equal(byClass(panel.element, "nami-presets__save-as").disabled, true, "a pending close leaves the card inert");
  assert.equal(byClass(panel.element, "nami-presets__refresh").disabled, true);
  assert.equal(presetSelect(both).disabled, true);
  model.closePending = false;
  model.source.location = null;
  panel.render(model);
}

async function presetsDamaged() {
  const { panel, model, startPlan, events } = withPresets({ state: "damaged", presets: [] },
    () => assert.fail("a damaged file is not probed"));
  model.source.location = null;
  model.source.candidate = { kind: "literal_path", path: "C:\\typed", selected_mount: null };
  panel.render(model);
  await flush();
  const card = byClass(panel.element, "nami-presets");
  assert.match(byClass(card, "nami-presets__state").textContent, /^Saved presets could not be read\. Recent pairs and Create still work\./);
  assert.equal(byClass(card, "nami-presets__recover").hidden, false);
  assert.equal(startPlan.disabled, false, "Create stays enabled under a damaged presets file");
  const pair = byClass(panel.element, "nami-setup__recent-pair");
  assert.equal(byClass(pair, "nami-setup__pair-select").disabled, false, "Recent pairs stay selectable");
  pair.dispatch("click", { target: byClass(pair, "nami-setup__availability-cell") });
  assert.deepEqual(events.at(-1), ["recent-pair", model.setup.recents.pairs[0], model]);
  startPlan.click();
  assert.deepEqual(events.at(-1), ["start-plan"]);
}

// A Setup opened from History (M2-B6 O3): its note shows while the form is at
// the note's revision, and its first showing takes focus only when none is held.
function historyOrigin(harness) {
  const { panel, model, firstSource } = harness;
  const heading = panel.element.children[0].children[0];
  const feedback = byClass(panel.element, "nami-setup__action-status");
  const note = "Folders from the Sync run created 2026-12-01 10:00. Settings are the current defaults, not that run's.";
  model.source.location = null;
  model.revision = 1;
  model.origin = { message: cause("setup_from_history", { when: "created 2026-12-01 10:00" }), revision: 1 };
  globalThis.document.activeElement = null;
  panel.render(model);
  assert.equal(feedback.hidden, false);
  assert.equal(feedback.children.at(-1).textContent, note);
  assert.equal(feedback.children.at(-1).hidden, false);
  assert.equal(globalThis.document.activeElement, heading, "dropped focus goes to the Setup heading");
  firstSource.focus();
  globalThis.document.activeElement = null;
  panel.render(model);
  assert.equal(globalThis.document.activeElement, null, "only the first showing takes focus");
  model.revision = 2;
  panel.render(model);
  assert.equal(feedback.children.at(-1).hidden, true, "a changed form ends the note");
  firstSource.focus();
  model.origin = { ...model.origin, revision: 2 };
  panel.render(model);
  assert.equal(feedback.children.at(-1).textContent, note);
  assert.equal(globalThis.document.activeElement, firstSource, "focus held in the page stays");
}

// An Edit setup draft (M2-B9a, B9b): editable as Setup is; its one start replaces the task.
function draftPanel() {
  let closed = 0;
  const sent = [];
  const harness = createHarness({ onCloseDraft: () => { closed += 1; }, onCancelCheck: () => { sent.push("cancel"); },
    onStartPlan: (invoker) => { sent.push(invoker); }, onStartInventory: (invoker) => { sent.push(invoker); } });
  const { panel, model, feedback, firstSource } = harness;
  const [heading] = panel.element.children[0].children;
  const actions = Object.fromEntries(harness.actions.map((item) => [item.textContent, item]));
  assert.deepEqual(Object.keys(actions), ["Create plan", "Create inventory", "Add pair", "Plan again", "Edit setup", "Cancel", "Back to task"]);
  const shown = () => Object.keys(actions).filter((name) => !actions[name].hidden);
  assert.deepEqual([heading.textContent, shown()], ["Setup", ["Create plan", "Add pair"]]);
  const frozen = { ...model.setup, setup_state: "frozen", task_kind: "sync-plan" };
  const draft = { ...model, setup: frozen, draft: true, editable: false };
  const note = "Starting replaces this task with a new one. Going back discards the changes here; the task stays as it is.";
  panel.render(draft);
  assert.deepEqual([heading.textContent, shown()], ["Edit setup", ["Back to task"]]);
  assert.equal(globalThis.document.activeElement, heading, "opening the draft moves focus to its heading");
  assert.equal(firstSource.disabled, true);
  assert.equal(feedback.children.at(-1).textContent, note);
  firstSource.focus();
  panel.render({ ...draft, editable: true });
  assert.equal(globalThis.document.activeElement, firstSource, "a later render leaves focus");
  assert.equal(firstSource.disabled, false);
  assert.deepEqual(shown(), ["Create plan", "Back to task"], "an editable draft has its one start, no Add pair");
  // Checking folders, before anything is sent: the start keeps the focus, and Cancel is offered.
  const start = actions["Create plan"];
  assert.equal(start.disabled, true, "no folder yet");
  const folder = (text) => ({ ...model.source, text, pending: false, admissionPromise: null, location: null });
  const ready = { ...draft, editable: true, batchRunning: false, batchPending: false, closePending: false,
    source: folder("C:\\source"), target: folder("D:\\target") };
  // The host has not released the task yet: it would refuse, so Create waits.
  panel.render({ ...ready, startWaits: true });
  assert.deepEqual([start.disabled, feedback.children.at(-1).textContent], [true, note]);
  panel.render(ready);
  assert.equal(start.disabled, false);
  start.focus();
  const attempt = { kind: "replace", running: true, dispatched: false, recovery: null };
  const running = (more, view = {}) => panel.render({ ...ready, attempt: { ...attempt, ...more }, ...view });
  running({}, { startNotice: cause("batch_checking") });
  assert.deepEqual([shown(), start.disabled, start.ariaDisabled], [["Create plan", "Cancel", "Back to task"], false, "true"]);
  assert.ok(globalThis.document.activeElement === start);
  assert.equal(feedback.children[0].textContent, wording(cause("batch_checking")));
  assert.equal(firstSource.disabled, true, "a draft under way takes no edit");
  start.dispatch("click");
  assert.deepEqual(sent, []);
  actions.Cancel.dispatch("click");
  assert.deepEqual([sent, globalThis.document.activeElement === start], [["cancel"], true], "Cancel leaves the focus on the start");
  sent.length = 0;
  // Sent: nothing to cancel, and a late reply offers Check outcome.
  running({ dispatched: true });
  assert.deepEqual(shown(), ["Create plan", "Back to task"]);
  running({ dispatched: true, recovery: { canCheck: true, checking: false } });
  assert.deepEqual([start.textContent, start.disabled, start.ariaDisabled], ["Check outcome", false, null]);
  start.dispatch("click");
  assert.ok(sent.length === 1 && sent[0] === start);
  running({ dispatched: true, recovery: { canCheck: true, checking: true } });
  assert.equal(start.ariaDisabled, "true");
  panel.render(ready);
  assert.deepEqual([start.textContent, start.ariaDisabled, start.disabled], ["Create plan", null, false]);
  assert.equal(harness.startBatch.disabled, true);
  assert.equal(panel.modeSelector.hidden, true, "a draft keeps its task type");
  const scan = { ...ready, mode: "inventory", setup: { ...frozen, task_kind: "inventory" } };
  for (const startWaits of [true, false]) {
    panel.render({ ...scan, startWaits });
    assert.equal(actions["Create inventory"].disabled, startWaits);
  }
  assert.deepEqual(shown(), ["Create inventory", "Back to task"], "a scan's draft has its own");
  actions["Back to task"].dispatch("click");
  assert.equal(closed, 1);
  panel.render(model);
  assert.deepEqual([heading.textContent, shown()], ["Setup", ["Create plan", "Add pair"]]);
  assert.equal(feedback.children.at(-1).hidden, true, "the draft's note goes with it");
}

// A saved folder on a volume mounted twice (M2-B9a, presets) comes with no choice of mount.
function ambiguousFolder({ panel, model, locationFeedback }) {
  const location = { purpose: "source", state: "ambiguous", choice_id: null, continuation_id: null, display: "E:\\Photos",
    location_id: null, candidates: ["E:\\", "F:\\"], detail: "choose one mounted clone before submission" };
  const shown = (source) => {
    panel.render({ ...model, source: { text: "E:\\Photos", candidate: null, continuationId: null, mountIndex: null, location, ...source } });
    return [locationFeedback[0].textContent, allByClass(panel.element, "nami-setup__mount").map((item) => item.textContent)];
  };
  assert.deepEqual(shown({}),
    ["Source: This volume is mounted more than once. Browse for the folder to choose one.", []]);
  // Browsed or typed, the folder has its choice of mounts and asks for it.
  const offered = ["Source: choose one mounted clone before submission", ["E:\\", "F:\\"]];
  assert.deepEqual(shown({ continuationId: `slot-${"1".repeat(32)}` }), offered);
  assert.deepEqual(shown({ candidate: { kind: "literal_path", path: "E:\\Photos", selected_mount: null } }), offered);
}

async function browse() {
  globalThis.getComputedStyle = () => ({ fontSize: "16px" });
  globalThis.window = document.defaultView;
  globalThis.HTMLButtonElement = FakeElement;
  const pending = [];
  const scans = [];
  const { panel, model } = createHarness({
    editBrowse() {},
    scanStorage(path) { scans.push(path); },
    readVolumes(refresh) { return new Promise(resolve => pending.push({ refresh, resolve })); },
  });
  assert.equal(pending.length, 0);
  model.mode = "browse";
  model.browse = { a: "A", b: "B", storage: "S" };
  panel.render(model);
  const second = { ...model, browse: { a: "X", b: "", storage: "" } };
  panel.render(second);
  second.actionMessage = cause("folder_unconfirmed_review");
  panel.render(second);
  assert.ok(!panel.element.textContent.includes(wording(second.actionMessage)), "no Sync folder feedback in Browse");
  assert.deepEqual(pending.map(item => item.refresh), [true, true]);
  const drive = { letter: "C", label: "Photos", state: "ready", free: "4", total: "100", medium: "SSD",
    shell_id: "c".repeat(32) };
  pending[1].resolve([drive, { ...drive, letter: "D", label:"Archive", free: "1073741824", total:"34359738368",
      medium: "network", shell_id: "d".repeat(32) },
    { letter: "E", state: "no-disc", medium:"removable", shell_id: "e".repeat(32) },
    { letter: "F", state: "not-ready", shell_id: "f".repeat(32) }]);
  await flush();
  pending[0].resolve([]);
  await flush();
  const rows = () => allByClass(panel.element, "nami-data-table__row");
  const order = () => rows().map(row => row.children[0].textContent[0]).join("");
  assert.equal(order(), "CDEF", "the previous draft cannot replace the new volume list");
  assert.deepEqual(rows().map(row => byClass(row, "nami-volumes__space").textContent),
    ["4 B free of 100 B", "1.00 GiB free of 32.00 GiB", "No disc", "Not ready"]);
  for (const [index, glyph] of ["hard-drive", "map-drive", "usb-stick"].entries()) {
    assert.equal(rows()[index].querySelector("svg").dataset.icon, glyph);
  }
  const full = byClass(panel.element, "nami-volumes__full");
  assert.deepEqual([full.getAttribute("role"), full.ariaValueNow], ["meter", "96"]);
  const scan = panel.element.querySelectorAll("button").find(button => button.textContent === "Scan");
  assert.equal(scan.disabled, true);
  rows()[0].querySelector("button").click();
  assert.deepEqual(scans, ["C:\\"]);
  assert.ok(rows()[2].querySelector("button").disabled);
  const stops = () => rows().flatMap(row => [row, row.querySelector("button")]).filter(item => item.tabIndex === 0);
  assert.ok(stops().length === 1 && stops()[0] === rows()[0].querySelector("button"));
  assert.equal(rows()[2].tabIndex, -1, "a disabled drive outside the tab order can receive focus");
  rows()[0].dispatch("keydown", {key:"End", target:rows()[0].querySelector("button")});
  assert.equal(document.activeElement, rows()[3]);
  assert.equal(document.activeElement.dataset.shellId, "f".repeat(32));
  assert.ok(stops().length === 1 && stops()[0] === document.activeElement);
  rows()[3].dispatch("keydown", {key:"Home", target:rows()[3]});
  assert.ok(stops().length === 1 && stops()[0] === rows()[0].querySelector("button"));
  second.browse.storage = "C:\\photos";
  panel.render(second);
  assert.equal(scan.disabled, false);
  const sort = byClass(panel.element, "nami-combobox");
  sort.dispatchEvent = event => sort.dispatch(event.type);
  const trigger = sort.querySelector("button");
  assert.equal(trigger.textContent, "Drive letter · A to Z");
  for (const [value, expected] of [["letter-desc","FEDC"], ["letter","CDEF"], ["label","DCEF"],
    ["label-desc","CDEF"], ["percent","DCEF"], ["percent-desc","CDEF"], ["free","CDEF"], ["free-desc","DCEF"]]) {
    trigger.click();
    const option = sort.querySelector(`[data-value="${value}"]`);
    option.click();
    assert.equal(trigger.textContent, option.textContent);
    assert.equal(trigger.ariaExpanded, "false");
    assert.equal(order(), expected, value);
  }
  let nextPoll;
  function poll() {
    const run = nextPoll;
    nextPoll = null;
    run();
  }
  const schedule = globalThis.setTimeout;
  globalThis.setTimeout = (run, delay) => {
    if (delay !== 150 && delay !== 1000) return schedule(run, delay);
    nextPoll = run;
  };
  const refresh = panel.element.querySelectorAll("button").find(button => button.ariaLabel === "Refresh volumes");
  assert.equal(refresh.querySelector("svg").dataset.icon, "arrow-clockwise");
  assert.equal(refresh.textContent, "");
  refresh.click();
  assert.equal(pending[2].refresh, true);
  const reading = { letter: "N", state: "reading", shell_id: "a".repeat(32) };
  const refreshed = { ...drive, free: "7", shell_id: "9".repeat(32) };
  pending[2].resolve([refreshed, reading]);
  await flush();
  const meter = byClass(panel.element, "nami-volumes__full");
  assert.equal(meter.ariaValueNow, "93", "refresh updates the same letter's capacity");
  const ready = rows()[0].querySelector("button");
  ready.focus();
  const bar = byClass(panel.element, "nami-progress--indeterminate");
  assert.ok(bar);
  poll();
  assert.equal(pending[3].refresh, false);
  pending[3].resolve([refreshed, reading]);
  await flush();
  assert.ok(document.activeElement === ready, "another drive polling keeps the focused scan button");
  assert.equal(byClass(panel.element, "nami-volumes__full"), meter, "polls keep unchanged meters");
  document.activeElement.click();
  assert.deepEqual(scans, ["C:\\", "C:\\"]);
  assert.equal(byClass(panel.element, "nami-progress--indeterminate"), bar, "polls keep the animating bar");
  poll();
  const { installPathMenus } = await modules.load("row_menu.js");
  document.defaultView.getComputedStyle = getComputedStyle;
  const anchor = rows()[1], scanDrive = anchor.querySelector("button");
  anchor.isConnected = true;
  anchor.getClientRects = () => [anchor.getBoundingClientRect()];
  anchor.closest = selector => selector.startsWith("[data-shell-id]") ? anchor : null;
  anchor.querySelector = selector => selector === "button:not(:disabled)" && scanDrive.disabled ? null : scanDrive;
  installPathMenus(document, async (_, action) => action === "list" ? ["item"] : "unknown");
  const openMenu = () => document.listeners.get("contextmenu")[0]({
    type:"contextmenu", target:anchor, clientX:80, clientY:150, preventDefault() {}, stopPropagation() {},
  });
  openMenu();
  await flush();
  const menu = document.body.querySelector(".nami-row-menu");
  pending[4].resolve([{ ...reading, state: "late" }]);
  await flush();
  assert.equal(byClass(rows()[0], "nami-volumes__space").textContent, "Not responding");
  assert.ok(!menu.hidden && menu.contains(document.activeElement), "same drive poll keeps Copy available");
  poll();
  globalThis.setTimeout = schedule;
  pending[5].resolve([{ ...drive, letter: "N", shell_id: "b".repeat(32) }]);
  await flush();
  assert.ok(menu.hidden, "a newly identified volume expires the old menu");
  assert.ok(document.activeElement === scanDrive);
  openMenu();
  await flush();
  second.setup.task_kind = "comparison";
  second.browse.b = "Y";
  second.replaced = true;
  panel.render(second);
  const compare = panel.element.querySelectorAll("button").find(button => button.textContent === "Compare");
  assert.equal(compare.disabled, true);
  assert.equal(scan.disabled, true);
  assert.ok(rows()[0].querySelector("button").disabled);
  document.body.querySelector(".nami-row-menu").dispatch("keydown", {key:"Escape", stopPropagation() {}});
  assert.ok(document.activeElement === anchor, "return to the row when Scan becomes disabled");
  second.replaced = false;
  second.browseBlock = cause("browse_cancel_pending");
  panel.render(second);
  assert.ok(compare.disabled && scan.disabled && scanDrive.disabled);
  assert.ok(panel.element.textContent.includes(wording(second.browseBlock)));
  assert.ok(!panel.element.querySelectorAll("button").find(button => button.textContent === "Back to comparison").disabled);
  second.browseBlock = null;
  panel.render(second);
  assert.ok(!compare.disabled && !scan.disabled && !scanDrive.disabled);
  for (const reason of ["replace_kept_audit", "replace_kept_close"]) {
    second.restored = {offered:true, guidance:"Select Compare.", kept:cause(reason)};
    panel.render(second);
    assert.ok(panel.element.textContent.includes(wording(second.restored.kept)));
    assert.ok(panel.element.querySelectorAll("button").find(button => button.textContent === "Back to comparison").hidden);
  }
  second.restored = {offered:false, guidance:"Select Close.", kept:null};
  panel.render(second);
  assert.ok(compare.disabled && scan.disabled);
  trigger.click();
  assert.equal(trigger.ariaExpanded, "true");
  panel.suspend();
  assert.equal(trigger.ariaExpanded, "false");
}

const cases = {
  "browse": browse,
  "draft": draftPanel,
  "ambiguous-folder": ambiguousFolder,
  "feedback-and-mount": feedbackAndMount,
  "recent-pairs": (harness) => { recentPairs(harness); recentAvailability(harness); recentPairKeys(harness); },
  "recent-navigation": recentNavigation,
  "options": options,
  "admission-controls": admissionControls,
  "batch-controls": (harness) => {
    harness.model.source.location = { state: "missing", choice_id: null, detail: "Reconnect this folder.", candidates: [] };
    harness.model.source.candidate = { kind: "literal_path", path: "C:\\typed", selected_mount: null };
    harness.model.source.pending = false;
    harness.model.source.admissionPromise = null;
    harness.panel.render(harness.model);
    batchControls(harness);
  },
  "edit-and-freeze": (harness) => {
    harness.model.source.location = { state: "missing", choice_id: null, detail: "Reconnect this folder.", candidates: [] };
    harness.panel.render(harness.model);
    editAndFreeze(harness);
  },
  "callback-sequence": (harness) => {
    feedbackAndMount(harness); recentPairs(harness); recentNavigation(harness); options(harness);
    recentAvailability(harness); admissionControls(harness); batchControls(harness); editAndFreeze(harness);
    callbackContract(harness);
  },
  "presets-card-placement": presetsPlacement,
  "presets-card-availability": presetsAvailability,
  "presets-card-damaged": presetsDamaged,
  "history-origin": historyOrigin,
};
const scenario = process.argv[3];
if (scenario === "--list") {
  console.log(JSON.stringify(Object.keys(cases)));
  process.exit(0);
}
assert.ok(Object.hasOwn(cases, scenario), `unknown Setup form scenario: ${scenario}`);
await cases[scenario](createHarness());
console.log("ok");
