// The History page (M2-B6) against a bridge whose every History read the
// probe answers: the run list and its filter, Older and Newer, run detail with
// item pages under one watermark (SH-G-9), each reader state, wording through
// the ended-run statement, location display, hostile text and the bound on what
// the page holds. argv: the asset root, then a scenario (or --list).
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { basename } from "node:path";
import { assetModules } from "./asset_modules.mjs";
import { FakeElement, installFakeDom } from "./fake_dom.mjs";
import { assertSameNode } from "./fake_dom_assertions.mjs";

installFakeDom();
FakeElement.prototype.click = function click() { if (!this.disabled) this.dispatch("click"); };


const calls = [];
// Every argument every read sent, answered or not.
const everySent = [];
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};
globalThis.historyProbe = {
  call(name, args) {
    const answer = deferred();
    // A run list read is recorded as its kind and cursor, then its range only
    // when it has a bound: {since, until} as UTC instants.
    let recorded = args;
    if (name === "list") {
      const [filter, after, ...rest] = args;
      assert.deepEqual(Object.keys(filter).sort(), ["activityKind", "since", "until"], "the list filter is exact");
      const { activityKind, since, until } = filter;
      recorded = [activityKind, after, ...(since === null && until === null ? [] : [{ since, until }]), ...rest];
    }
    everySent.push(...recorded);
    calls.push({ name, args, recorded, ...answer });
    return answer.promise;
  },
};
const modules = await assetModules(process.argv[2], {
  "bridge.js": `
    export class BridgeTransportError extends Error {}
    export class BridgeCommandError extends Error { constructor(code, message) { super(message); this.code = code; } }
    export const HISTORY_ITEM_PAGE_SIZE = 32;
    export const HISTORY_NOTE_CHARACTERS = 256;
    const call = (name) => (...args) => globalThis.historyProbe.call(name, args);
    export const listHistoryRuns = call("list");
    export const readHistoryRun = call("run");
    export const readHistoryItems = call("items");
    export const saveHistoryNote = (run, expected, note, onDelayed) => {
      if (note.length > 1024) throw new TypeError("past the ingress bound");
      return call("note")(run, expected, note, onDelayed);
    };`,
});
const { createNavigation } = await modules.load("navigation.js");
const { createHistoryCommands, NEWER_PAGES } = await modules.load("history_commands.js");
const { createHistoryPage, historyRunStatement, historyDateRange, HISTORY_DATE_YEARS } = await modules.load("history.js");
const { resultWarnings } = await modules.load("task_status.js");

const flush = async () => { for (let count = 0; count < 20; count += 1) await Promise.resolve(); };
const walk = (root) => [root, ...root.children.flatMap(walk)];
const byClass = (root, name) => walk(root).find((value) => value.classList.contains(name)) ?? null;
const allByClass = (root, name) => walk(root).filter((value) => value.classList.contains(name));
const sent = () => calls.map(({ name, recorded }) => [name, ...recorded.filter((value) => typeof value !== "function")]);

function take(name) {
  const index = calls.findIndex((item) => item.name === name);
  assert.notEqual(index, -1, `expected a ${name} read, saw ${JSON.stringify(sent())}`);
  return calls.splice(index, 1)[0];
}
async function answer(name, value) {
  const call = take(name);
  call.resolve(value);
  await flush();
  return call;
}

const token = (number) => number.toString(16).padStart(32, "0");
const cursor = (number) => `${number}@2026-12-01T10:00:00Z`;
function summary(patch = {}) {
  return {
    run_token: token(1), session_id: token(1), activity_kind: "sync", subject_kind: null, subject_id: null,
    source_context: "C:\\Source", target_context: "D:\\Target", created_at: "2026-12-01T09:59:00Z",
    started_at: "2026-12-01T10:00:00Z", ended_at: "2026-12-01T10:05:00Z", completion_status: "finalized",
    current_state: "completed", current_phase: null, last_committed_seq: 10, item_count: 3, duplicate_item_count: 0,
    rejected_event_count: 0, last_committed_at: "2026-12-01T10:05:00Z", filesystem_status: "completed",
    recording_status: "ok", audit_status: "ok", disposition: "ran", canceled: false, integrity_status: "not-run",
    headline: "success", bytes_done: "10", bytes_total: "10", recording_degraded_items: 0, recording_issues: [],
    omitted_detail_count: 0, review_refusal: null, succeeded_count: 3, skipped_count: 0, failed_count: 0,
    canceled_count: 0, deferred_count: 0, blocked_count: 0, phases: [], error: null, ledger_membership: "current",
    history_holds: "whole", subject_location: null, unfinished: null, note: null,
    earlier_related_run: null, later_related_run: null, ...patch,
  };
}
const unfinished = (patch = {}) => summary({
  completion_status: "incomplete", ended_at: null, filesystem_status: null, recording_status: null, audit_status: null,
  disposition: null, canceled: null, bytes_done: null, bytes_total: null, recording_degraded_items: null,
  omitted_detail_count: null, headline: "incomplete", history_holds: "unfinished", current_state: "running", ...patch,
});
const located = (location, patch = {}) => summary({
  activity_kind: "inventory", subject_kind: "location", subject_id: location.location_id ?? "volume:path",
  source_context: null, target_context: null, subject_location: location, ...patch,
});
// A restore of a database, worded from the run's own fields.
const restoreRun = (patch = {}) => summary({
  activity_kind: "restore", subject_kind: "database", subject_id: "ledger@2026-11-30T23:15:00.123456+00:00",
  source_context: "E:\\Keep\\ledger.db.backup-1", target_context: "C:\\Data\\ledger.db.backup-2",
  item_count: 0, succeeded_count: 0, ...patch,
});
const listed = (runs, next = null) => ({ state: "listed", reason: null, page: { runs, next_cursor: next } });
const fullPage = (first, next) => listed(Array.from({ length: 25 }, (_, index) =>
  summary({ run_token: token(first + index) })), next);
const found = (run) => ({ state: "found", reason: null, run });
function items(runToken, after, through, path = (order) => `folder\\file-${order}.txt`) {
  const count = Math.min(32, through - after);
  return { state: "listed", reason: null, page: {
    run_token: runToken, through_order: through, removed_item_count: 7,
    next_after_order: after + count, has_more: after + count < through,
    items: Array.from({ length: count }, (_, index) => ({
      item_order: after + index + 1, event_seq: after + index + 1, item: {
        item_type: "operation", phase: "execute", item_id: token(after + index + 1), kind: "copy",
        path: path(after + index + 1), result: "succeeded", reason: null, detail: null, recording: "ok",
        recording_reason: null, recording_detail: null, detail_omitted_count: 0,
      },
    })),
  } };
}
const unreadable = (field, reason) => ({ state: "unreadable", reason, [field]: null });

// A History page as app.js composes it: navigation, the owner and the view.
function historyApp() {
  const moves = [];
  const nav = createNavigation((from, to) => moves.push([from.page, from.run, to.page, to.run]));
  let model = null;
  // Each Open in Setup the page asks for: its entry, its report and its answer.
  const setups = [];
  // The task list, and each task Back to task returned to.
  const open = new Set(["task-new", "task-other"]);
  const returns = [];
  const page = createHistoryPage((render) => createHistoryCommands({
    nav, render: (value) => { model = value; render(value); },
    openInSetup(entry, report) {
      const answer = deferred();
      setups.push({ entry, report, ...answer });
      return answer.promise;
    },
    taskOpen: (taskId) => open.has(taskId),
    showTask(taskId) {
      returns.push(taskId);
      nav.go({ page: "task", taskId });
    },
  }));
  const root = { value: null };
  const view = {
    nav, moves, setups, tasks: open, returns, tasksChanged: () => page.tasksChanged(),
    get model() { return model; },
    async enter() {
      nav.go({ page: "history" });
      root.value = page.element;
      page.enter();
      await flush();
      return root.value;
    },
    async enterRun(run, origin = "task-new") {
      nav.go({ page: "history", run });
      root.value = page.element;
      page.enterRun(origin);
    },
    get root() { return root.value; },
    list: () => byClass(root.value, "nami-history__list"),
    detail: () => byClass(root.value, "nami-history__detail"),
    rows: (part) => allByClass(part, "nami-data-table__row"),
    button: (text) => walk(root.value).find((value) => value.tagName === "BUTTON" && (value.textContent === text || (value.classList.contains("nami-icon-button") && value.ariaLabel === text))),
    status: () => byClass(root.value, "nami-history__status"),
    listMessage: () => byClass(view.list(), "nami-history__message"),
    summaryMessage: () => byClass(byClass(root.value, "nami-history__summary"), "nami-history__message"),
    itemMessage: () => view.detail().children.find((value) => value.classList.contains("nami-history__message")),
    position: () => byClass(root.value, "nami-history__position").textContent,
    notes: () => byClass(root.value, "nami-history__notes").children.map((value) => value.textContent),
    folders: () => byClass(root.value, "nami-history__folders").children.map((value) => value.textContent),
    outcome: () => byClass(root.value, "nami-history__outcome"),
    filter(kind) {
      if (view.filterTrigger().ariaExpanded !== "true") view.filterTrigger().click();
      walk(root.value).find((value) => value.dataset.filter === (kind || "all")).click();
      assert.equal(view.filterTrigger().ariaExpanded, "true", "the menu stays open for more choices");
    },
    filterTrigger: () => byClass(root.value, "nami-filter-menu__trigger"),
    byId: (id) => walk(root.value).find((value) => value.id === id) ?? null,
    holds: () => byClass(root.value, "nami-history__holds"),
    async open(index = 0) {
      view.rows(view.list())[index].dispatch("click");
      await flush();
    },
  };
  return view;
}

// Opens the given run from a one-run list and answers its summary and first page.
async function openedRun(run, through = 3) {
  const view = historyApp();
  await view.enter();
  await answer("list", listed([run]));
  await view.open();
  await answer("run", found(run));
  await answer("items", items(run.run_token, 0, through));
  return view;
}

// The note editor of the shown run, as the user meets it.
function noteEditor(view) {
  const part = (name) => byClass(view.root, `nami-history__note-${name}`);
  const shown = (node) => node.checkVisibility() ? node.textContent : null;
  return {
    get input() { return part("input"); },
    get open() { return part("editor").checkVisibility(); },
    get text() { return shown(part("text")); },
    get count() { return shown(part("count")); },
    get status() { return shown(part("status")); },
    get save() { return view.button("Save note"); },
    get cancel() { return part("editor").children[2]; },
    // The button that opens the editor, by its words, or null when not offered.
    get offer() {
      const value = part("text").parentElement.children[1];
      return value.checkVisibility() ? value : null;
    },
    type(value) {
      part("input").value = value;
      part("input").dispatch("input");
    },
    key(key, more = {}) { part("input").dispatch("keydown", { key, ...more }); },
  };
}
const INVALID = "Not saved: a note is one line of up to 256 characters, without tabs or other control characters.";
const saved = (note) => ({ state: "saved", note, reason: null, direction: null });
const changed = (note) => ({ state: "changed", note, reason: null, direction: null });
const refused = (reason, direction = null) => ({ state: "refused", note: null, reason, direction });
const unknownRun = { state: "unknown-run", note: null, reason: null, direction: null };
// Refresh of the open run, answered with this summary.
async function reread(view, run) {
  view.button("Refresh").click();
  await answer("run", run === null ? { state: "unknown-run", reason: null, run: null } : found(run));
  await answer("items", run === null ? { state: "unknown-run", reason: null, page: null } : items(token(1), 0, 3));
}

const READ_FAILED = "History could not be read. Select Refresh to try again.";
const UNREADABLE = {
  busy: "History is in use by another reader, writer or maintenance. Wait a moment, then select Refresh.",
  damaged: "History could not be read. Its records look damaged. Keep its files: on the Database page, select Check databases, then restore a backup made before the damage.",
  "admission-refused": "History needs attention before it can be read. Close NamiSync and start it again the same way: it checks its databases as it starts and, if it cannot use one, says what to do.",
  unavailable: "History's files could not be read. Check access to the NamiSync data folder, then select Refresh.",
};

const cases = {
  // The run list: what each row says, the filter, and Older and Newer by the
  // reader's own cursor, with the page size never sent by the browser.
  async list() {
    calls.length = 0;
    const view = historyApp();
    await view.enter();
    assert.deepEqual(sent(), [["list", null, null]], "entry reads the first run page under no filter");
    await answer("list", fullPage(1, cursor(100)));
    const rows = view.rows(view.list());
    assert.equal(rows.length, 25);
    assert.deepEqual(rows[0].children.map((value) => value.textContent),
      ["2026-12-01 10:00", "Sync", "Execution completed", "C:\\Source → D:\\Target", "3 items · 3 completed"]);
    assert.equal(byClass(rows[0], "nami-history__open").ariaLabel,
      "Open Sync run started 2026-12-01 10:00: Execution completed. C:\\Source → D:\\Target");
    assert.deepEqual(["Newest", "Newer", "Older"].map((text) => view.button(text).disabled), [true, true, false]);
    view.button("Older").click();
    assert.deepEqual(sent(), [["list", null, cursor(100)]], "Older sends the reader's cursor");
    assert.equal(view.rows(view.list()).length, 25, "the shown page stays until its reply replaces it");
    assert.equal(view.button("Older").ariaDisabled, "true", "the shown page's cursor is not offered while another is read");
    view.button("Older").click();
    assert.deepEqual(sent(), [["list", null, cursor(100)]], "an aria-disabled Older sends nothing more");
    await answer("list", fullPage(26, cursor(200)));
    assert.deepEqual(["Newest", "Newer", "Older"].map((text) => view.button(text).disabled), [false, false, false]);
    view.button("Older").click();
    await answer("list", fullPage(51, cursor(300)));
    // A second activation of Newer while its read runs moves nothing: one page back.
    view.button("Newer").click();
    view.button("Newer").click();
    assert.deepEqual(sent(), [["list", null, cursor(100)]], "Newer twice while reading reads one page back");
    await answer("list", fullPage(26, cursor(200)));
    assert.equal(view.button("Newer").disabled, false, "one newer page is still remembered");
    view.button("Newer").click();
    assert.deepEqual(sent(), [["list", null, null]], "Newer returns to the page Older left");
    await answer("list", fullPage(1, cursor(100)));
    assert.deepEqual(["Newest", "Newer"].map((text) => view.button(text).disabled), [true, true]);

    // A filter starts from its first page and shows no rows of another filter.
    view.filter("verify");
    assert.deepEqual(sent(), [["list", "verify", null]]);
    assert.equal(view.rows(view.list()).length, 0, "a new filter clears the shown page");
    await answer("list", listed([]));
    assert.equal(view.listMessage().textContent, "History holds no Verification runs.");
    assert.equal(view.listMessage().hidden, false);
    assert.equal(view.list().hidden, false);
    view.filter("");
    await answer("list", listed([]));
    assert.equal(view.listMessage().textContent, "History holds no runs yet.", "an absent History lists no runs");
    assert.deepEqual(sent(), []);

    const trigger = view.filterTrigger();
    const menu = byClass(trigger.parentElement, "nami-filter-menu__popup");
    assert.deepEqual(menu.children.map((option) => option.ariaLabel),
      ["All", "Sync", "Comparison", "Checksum adoption", "Inventory scan", "Baseline", "Verification", "Rebaseline", "Purge", "Forget", "Restore", "Reset", "Prune"]);
    menu.dispatch("keydown", { key: "Escape" });
    assert.equal(trigger.ariaExpanded, "false");
    trigger.dispatch("keydown", { key: "ArrowDown" });
    menu.dispatch("keydown", { key: "ArrowDown" });
    assertSameNode(document.activeElement, menu.children[1]);
    menu.children[1].click();
    await answer("list", listed([]));
    view.filter("inventory");
    assert.deepEqual(sent(), [["list", ["sync", "inventory"], null]]);
    assert.equal(menu.children[1].ariaChecked, "true");
    assert.equal(menu.children[4].ariaChecked, "true");
    await answer("list", fullPage(1, cursor(100)));
    view.button("Older").click();
    assert.deepEqual(sent(), [["list", ["sync", "inventory"], cursor(100)]]);
    await answer("list", listed([]));
    assert.equal(view.listMessage().textContent, "History holds no runs matching the selected activities.");
    view.filter("");
    await answer("list", listed([]));
    view.filter("comparison");
    assert.deepEqual(sent(), [["list", "comparison", null]]);
    await answer("list", listed([]));
    view.filter("adoption");
    assert.deepEqual(sent(), [["list", ["comparison", "adoption"], null]]);
    await answer("list", listed([]));
    view.filter("");
    // The list never draws a run's note.
    await answer("list", listed([summary({ note: "a private note" })]));
    assert.equal(view.rows(view.list()).length, 1);
    assert.ok(walk(view.list()).every((node) => ![node.textContent, node.title, node.ariaLabel]
      .some((text) => String(text ?? "").includes("private"))));
  },

  // A filter change, Refresh, Back and leaving the page each drop an older
  // reply; a task fallback does not (the history-read token's witness).
  async stale() {
    calls.length = 0;
    const view = historyApp();
    await view.enter();
    // The automatic fallback when the selected task is dropped renews the view
    // token without leaving History: History's own read stays current.
    view.nav.go({ taskId: "fallback", automatic: true });
    await answer("list", listed([summary()]));
    assert.equal(view.rows(view.list()).length, 1, "a task fallback does not strand History's read");
    view.filter("sync");
    const first = take("list");
    view.filter("baseline");
    first.resolve(listed([summary({ run_token: token(9) })]));
    await flush();
    assert.equal(view.rows(view.list()).length, 0, "a superseded run list reply is dropped");
    await answer("list", listed([summary({ activity_kind: "baseline", run_token: token(2) })]));
    assert.equal(view.rows(view.list()).length, 1);
    await view.open();
    const run = summary({ activity_kind: "baseline", run_token: token(2) });
    await answer("run", found(run));
    await answer("items", items(run.run_token, 0, 100));
    // The page controls wait for the page shown; Refresh drops a page read.
    view.button("Next").click();
    const next = take("items");
    assert.deepEqual(["First", "Previous", "Next", "Last"].map((text) => view.button(text).disabled),
      [true, true, false, true], "no second item read while one is shown as reading");
    assert.equal(view.button("Next").ariaDisabled, "true", "the invoked button waits aria-disabled");
    view.button("Next").click();
    assert.deepEqual(sent(), [], "an aria-disabled paging button sends nothing");
    view.button("Refresh").click();
    next.resolve(items(run.run_token, 32, 100));
    await flush();
    assert.equal(view.model.detail.itemState, "reading", "a superseded item page reply is dropped");
    await answer("run", found(run));
    await answer("items", items(run.run_token, 0, 100));
    assert.deepEqual(sent(), [["items", run.run_token, 32, 100, 7]], "Refresh returns to the page asked for");
    await answer("items", items(run.run_token, 32, 100));
    assert.equal(view.position(), "Items 33–64 of 100");
    view.button("Last").click();
    await answer("items", items(run.run_token, 96, 100));
    assert.equal(view.position(), "Items 97–100 of 100");

    // Back drops the open run's pending page; the listed run page shows at once.
    view.button("First").click();
    const left = take("items");
    view.button("Back to runs").click();
    left.resolve(items(run.run_token, 0, 100));
    await flush();
    assert.deepEqual(sent(), [], "Back shows the listed run page without reading it");
    assert.equal(view.detail().hidden, true);
    assert.equal(view.rows(view.list()).length, 1);
    assert.equal(view.model.detail, null);

    // Leaving the page drops its replies; returning reads afresh.
    await view.open();
    const pendingRun = take("run");
    const pendingItems = take("items");
    view.nav.go({ page: "task" });
    pendingRun.resolve(found(run));
    pendingItems.resolve(items(run.run_token, 0, 100));
    await flush();
    assert.equal(view.model.detail.summary, null, "a reply for a page left is dropped");
    await view.enter();
    assert.deepEqual(sent(), [["run", run.run_token], ["items", run.run_token, 0, null, null]],
      "returning reads the open run again from a new traversal");
    await answer("run", found(run));
    await answer("items", items(run.run_token, 0, 3));
    assert.equal(view.model.detail.summary, run);

    // A list read dropped by opening a run is read again by Back.
    view.button("Back to runs").click();
    assert.deepEqual(sent(), [["list", ["sync", "baseline"], null]], "Back reads the list place its dropped read left");
    await answer("list", listed([run]));
    assert.equal(view.rows(view.list()).length, 1);
  },

  // SH-G-9 over item pages: the first page captures the watermark, later pages
  // echo it, the traversal stops where a page reports no more and nothing more
  // is sent until the user asks; Refresh starts a new traversal without one.
  async detail() {
    calls.length = 0;
    const live = unfinished({ item_count: 90, run_token: token(5) });
    const view = historyApp();
    await view.enter();
    await answer("list", listed([live]));
    await view.open();
    assert.deepEqual(view.moves.at(-1), ["history", null, "history", live.run_token], "opening a run is a move");
    assert.deepEqual(sent(), [["run", live.run_token], ["items", live.run_token, 0, null, null]]);
    await answer("run", found(live));
    const firstPage = items(live.run_token, 0, 70);
    const explanation = "Not checked. The inventory entry is no longer available.";
    firstPage.page.items[1].item = { item_type: "integrity", phase: "verify", path: "old.txt",
      result: "error", reason: null, detail: explanation, recording: "ok" };
    await answer("items", firstPage);
    assert.equal(view.rows(view.detail())[1].children[4].textContent, explanation);
    assert.equal(view.position(), "Items 1–32 of 70");
    assert.equal(view.rows(view.detail()).length, 32);
    assert.deepEqual(view.rows(view.detail())[0].children.map((value) => value.textContent),
      ["1", "folder\\file-1.txt", "Copy", "Completed", ""]);
    assert.deepEqual(["First", "Previous", "Next", "Last"].map((text) => view.button(text).disabled),
      [true, true, false, false]);
    view.button("Next").click();
    assert.deepEqual(sent(), [["items", live.run_token, 32, 70, 7]], "a later page echoes the watermark");
    await answer("items", items(live.run_token, 32, 70));
    view.button("Next").click();
    assert.deepEqual(sent(), [["items", live.run_token, 64, 70, 7]]);
    await answer("items", items(live.run_token, 64, 70));
    assert.equal(view.position(), "Items 65–70 of 70", "the committed prefix under the watermark");
    assert.deepEqual(["Next", "Last"].map((text) => view.button(text).disabled), [true, true]);
    for (const text of ["Next", "Last"]) view.button(text).click();
    await flush();
    await flush();
    assert.deepEqual(sent(), [], "a terminal page ends the traversal: nothing more until the user asks");
    view.button("Previous").click();
    assert.deepEqual(sent(), [["items", live.run_token, 32, 70, 7]]);
    await answer("items", items(live.run_token, 32, 70));
    view.button("First").click();
    await answer("items", items(live.run_token, 0, 70));
    view.button("Last").click();
    assert.deepEqual(sent(), [["items", live.run_token, 64, 70, 7]], "a page by its place: after = page × size");
    await answer("items", items(live.run_token, 64, 70));
    view.button("Refresh").click();
    assert.deepEqual(sent(), [["run", live.run_token], ["items", live.run_token, 0, null, null]],
      "Refresh starts a new traversal with no watermark");
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 0));
    assert.equal(view.itemMessage().textContent, "History holds no items for this run.");
    assert.equal(view.rows(view.detail()).length, 0);
    assert.equal(view.position(), "");
    for (const text of ["First", "Previous", "Next", "Last"]) view.button(text).click();
    await flush();
    assert.deepEqual(sent(), [], "an empty terminal first page sends nothing more");

    // A later page that cannot be read ends the traversal; Refresh starts a new
    // one with no watermark and returns to the page asked for under the new
    // watermark, or to the last page when that page no longer exists.
    view.button("Refresh").click();
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 100));
    assert.deepEqual(sent(), [["items", live.run_token, 64, 100, 7]],
      "the page last asked for (Last, before the empty traversal) is read once it exists");
    await answer("items", items(live.run_token, 64, 100));
    view.button("Last").click();
    await answer("items", unreadable("page", "busy"));
    assert.equal(view.itemMessage().textContent, UNREADABLE.busy);
    await flush();
    assert.deepEqual(sent(), [], "a busy page is not read again by itself");
    view.button("Refresh").click();
    assert.deepEqual(sent(), [["run", live.run_token], ["items", live.run_token, 0, null, null]], "a fresh traversal");
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 120));
    assert.equal(view.position(), "", "the first page only finds the watermark");
    assert.deepEqual(sent(), [["items", live.run_token, 96, 120, 7]], "the same page under the new watermark");
    await answer("items", items(live.run_token, 96, 120));
    assert.equal(view.position(), "Items 97–120 of 120");
    view.button("Previous").click();
    await answer("items", unreadable("page", "busy"));
    view.button("Refresh").click();
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 50));
    assert.deepEqual(sent(), [["items", live.run_token, 32, 50, 7]], "clamped to the last page");
    await answer("items", items(live.run_token, 32, 50));
    assert.equal(view.position(), "Items 33–50 of 50");
    view.button("First").click();
    await answer("items", items(live.run_token, 0, 50));
    view.button("Refresh").click();
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 50));
    assert.deepEqual(sent(), [], "the first page needs no second read");
    assert.equal(view.position(), "Items 1–32 of 50");
    // A prune or restore ends the traversal; Refresh adopts the new counts.
    view.button("Next").click();
    await answer("items", { state: "run-changed", reason: null, page: null });
    view.button("Refresh").click();
    await answer("run", found(live));
    const renumbered = items(live.run_token, 0, 49);
    renumbered.page.removed_item_count = 8;
    await answer("items", renumbered);
    assert.deepEqual(sent(), [["items", live.run_token, 32, 49, 8]], "the page asked for, under the new counts");
    await answer("items", items(live.run_token, 32, 49));
  },

  // Every reader state ends its read with words and Refresh, never a retry.
  async states() {
    calls.length = 0;
    const view = historyApp();
    await view.enter();
    for (const [reason, text] of Object.entries(UNREADABLE)) {
      await answer("list", unreadable("page", reason));
      assert.equal(view.listMessage().textContent, text, reason);
      await flush();
      assert.deepEqual(sent(), [], `${reason}: no automatic retry`);
      view.button("Refresh").click();
    }
    take("list").reject(new Error("transport lost"));
    await flush();
    assert.equal(view.listMessage().textContent, READ_FAILED);
    assert.deepEqual(sent(), [], "a failed read is not repeated");
    view.button("Refresh").click();
    await answer("list", fullPage(1, cursor(100)));
    view.button("Older").click();
    await answer("list", { state: "cursor-invalid", reason: null, page: null });
    assert.equal(view.listMessage().textContent,
      "History can no longer find this place in the run list. Select Newest.");
    assert.equal(view.rows(view.list()).length, 0);
    assert.equal(view.button("Newest").disabled, false);
    view.button("Newest").click();
    assert.deepEqual(sent(), [["list", null, null]]);
    await answer("list", listed([summary()]));

    // Run detail: an unknown run, a run that changed under the traversal, and
    // each unreadable reason.
    await view.open();
    await answer("run", { state: "unknown-run", reason: null, run: null });
    await answer("items", { state: "unknown-run", reason: null, page: null });
    const unknown = "History does not hold this run now. Go back to the run list, or select Refresh.";
    assert.equal(view.summaryMessage().textContent, unknown);
    assert.equal(view.itemMessage().hidden, true, "said once, by the summary");
    assert.equal(view.outcome().hidden, true);
    view.button("Refresh").click();
    await answer("run", found(summary()));
    await answer("items", items(token(1), 0, 40));
    view.button("Next").click();
    await answer("items", { state: "run-changed", reason: null, page: null });
    assert.equal(view.itemMessage().textContent,
      "History changed while reading this run. Select Refresh to read it again.");
    assert.equal(view.rows(view.detail()).length, 0, "the traversal ends");
    assert.deepEqual(["First", "Previous", "Next", "Last"].map((text) => view.button(text).disabled),
      [true, true, true, true]);
    await flush();
    assert.deepEqual(sent(), [], "a changed run is not read again by itself");
    for (const [reason, text] of Object.entries(UNREADABLE)) {
      view.button("Refresh").click();
      assert.deepEqual(sent(), [["run", token(1)], ["items", token(1), 0, null, null]], `${reason}: a new traversal`);
      await answer("run", unreadable("run", reason));
      await answer("items", unreadable("page", reason));
      assert.equal(view.summaryMessage().textContent, text, reason);
      assert.equal(view.itemMessage().hidden, true, `${reason}: said once, by the summary`);
    }
    view.button("Refresh").click();
    take("run").reject(new Error("lost"));
    take("items").reject(new Error("lost"));
    await flush();
    assert.equal(view.summaryMessage().textContent, READ_FAILED);
    assert.equal(view.itemMessage().hidden, true, "a failed read is said once, by the summary");
    assert.deepEqual(sent(), []);
  },

  // An ended run is worded by the ended-run statement for every kind; what
  // History holds is said beside it; an unfinished run is never called
  // interrupted; a location is display text only.
  async wording() {
    const kinds = [
      [summary(), "Execution completed"],
      [summary({ activity_kind: "inventory", headline: "success", source_context: null, target_context: null }),
        "Inventory scan completed"],
      [summary({ activity_kind: "baseline", integrity_status: "baselined" }), "Baseline completed"],
      [summary({ activity_kind: "verify", headline: "verification-incomplete", integrity_status: "baselined" }),
        "Baseline created"],
      [summary({ activity_kind: "verify", headline: "mismatch", integrity_status: "mismatch",
        filesystem_status: "completed" }), "Verification needs review"],
      [summary({ activity_kind: "rebaseline", integrity_status: "baselined" }), "Rebaseline completed"],
      [summary({ activity_kind: "rebaseline", headline: "canceled", filesystem_status: "canceled", canceled: true }),
        "Rebaseline canceled"],
      [summary({ started_at: null, disposition: "unrun", headline: "canceled", filesystem_status: "canceled", canceled: true }),
        "Execution canceled"],
      [summary({ activity_kind: "inventory", filesystem_status: "refused", disposition: "unrun", headline: "refused" }),
        "Inventory scan did not start"],
      [summary({ activity_kind: "purge", item_count: 0, source_context: null, target_context: null }), "Purge completed"],
      [summary({ activity_kind: "forget", item_count: 0, source_context: null, target_context: null }), "Forget completed"],
      [restoreRun(), "Restore completed"],
    ];
    for (const [run, title] of kinds) {
      const statement = historyRunStatement(run);
      assert.equal(statement?.title, title, `${run.activity_kind}: ${title}`);
      assert.ok(!statement.notes.includes(`${title}.`), `${title}: no note restates the title`);
    }
    // A plain success of every kind has nothing to say beyond its title.
    for (const kind of ["sync", "comparison", "adoption", "inventory", "baseline", "verify", "rebaseline", "purge", "forget", "restore", "reset", "prune"]) {
      const run = summary({ activity_kind: kind, ...(kind === "sync" ? {} : { source_context: null, target_context: null }) });
      assert.deepEqual(historyRunStatement(run).notes, [], `${kind}: a plain success has no notes`);
    }
    assert.equal(historyRunStatement(unfinished()), null);
    const pair = {activity_kind:"comparison", item_count:0, succeeded_count:0};
    for (const [run, title, recording] of [
      [unfinished(pair), "No recorded end", "Inventory outcome unknown."],
      [summary({...pair, phases:[{phase:"inventory-a", status:"completed"}, {phase:"inventory-b", status:"completed"},
        {phase:"coverage", status:"incomplete"}]}), "Comparison incomplete", "Inventory · A recorded · B recorded."],
      [summary({...pair, filesystem_status:"canceled", headline:"canceled", canceled:true,
        phases:[{phase:"inventory-a", status:"completed"}, {phase:"inventory-b", status:"incomplete"}]}),
      "Comparison incomplete", "Inventory · A recorded · B not recorded."],
      [summary({...pair, filesystem_status:"failed", headline:"failed",
        phases:[{phase:"inventory-a", status:"completed"}, {phase:"inventory-b", status:"failed"}]}),
      "Comparison incomplete", "Inventory · A recorded · B unconfirmed."],
    ]) {
      const detail = await openedRun(run, 0);
      assert.equal(detail.outcome().textContent, title);
      assert.deepEqual(detail.folders(), ["A:C:\\Source", "B:D:\\Target"]);
      assert.ok(detail.detail().textContent.includes(recording));
      assert.equal(detail.button("Open in Setup").hidden, true);
      detail.button("Back to runs").click();
      const cells = detail.rows(detail.list())[0].children;
      assert.equal(cells[3].textContent, "A: C:\\Source · B: D:\\Target");
      assert.equal(cells[4].textContent, recording);
    }

    const adoption = {activity_kind:"adoption", subject_kind:"comparison", subject_id:"b-to-a",
      source_context:"D:\\B\\Photos", target_context:"C:\\A\\PHOTOS", item_count:0, succeeded_count:0};
    const phase = {phase:"adoption", status:"completed", items_done:1080, items_total:1082};
    for (const [run, title, count] of [
      [summary({...adoption, phases:[phase]}), "Checksum adoption completed", "1,080 of 1,082 adopted"],
      [summary({...adoption, filesystem_status:"failed", headline:"failed",
        phases:[{...phase, status:"failed", items_done:0}]}), "Checksum adoption needs review", "0 of 1,082 adopted"],
      [unfinished({...adoption, unfinished:{outcome:"unknown", text:"Adoption outcome unknown."}}),
        "No recorded end", "Count unknown"],
    ]) {
      const detail = await openedRun(run, 0);
      assert.equal(detail.outcome().textContent, title);
      assert.deepEqual(detail.folders(), ["From B:D:\\B\\Photos", "To A:C:\\A\\PHOTOS"]);
      assert.equal(byClass(detail.root, "nami-history__counts").textContent, count);
      if (run.unfinished) assert.equal(detail.holds().textContent, run.unfinished.text);
      assert.equal(detail.button("Open in Setup").hidden, true);
      detail.button("Back to runs").click();
      const cells = detail.rows(detail.list())[0].children;
      assert.equal(cells[3].textContent, "From B: D:\\B\\Photos · To A: C:\\A\\PHOTOS");
      assert.equal(cells[4].textContent, count);
    }
    const forward = await openedRun(summary({...adoption, subject_id:"a-to-b", source_context:"C:\\A",
      target_context:"D:\\B", phases:[phase]}), 0);
    assert.deepEqual(forward.folders(), ["From A:C:\\A", "To B:D:\\B"]);

    // A prefix: the History warning, then what History holds, never the whole run.
    const prefix = summary({ audit_status: "degraded", history_holds: "prefix" });
    let view = await openedRun(prefix);
    const audit = resultWarnings({ audit: "degraded" }).full[0];
    assert.deepEqual(view.notes(), [audit], "the statement's notes, none restating the title");
    assert.equal(view.holds().textContent, "History holds only part of this run: 3 items recorded, not the whole run.");
    assert.equal(view.holds().hidden, false);
    assert.equal(view.outcome().textContent, "Execution completed");
    assert.equal(view.outcome().dataset.status, "degraded");
    view.button("Back to runs").click();
    const outcomeCell = view.rows(view.list())[0].children[2];
    assert.deepEqual([outcomeCell.children[0].textContent, outcomeCell.children[1].textContent],
      ["Execution completed", "History recording degraded."], "the statement's title and line");
    assert.equal(outcomeCell.children[1].hidden, false);

    // An unfinished run: no end, no claim it stopped.
    view = await openedRun(unfinished({ item_count: 2 }));
    assert.equal(view.outcome().textContent, "No recorded end");
    assert.deepEqual(view.notes(), [], "no statement, no notes");
    assert.equal(view.holds().textContent, "History has no recorded end for this run. It holds 2 items.");
    assert.doesNotMatch(view.root.textContent, /interrupt|abandon|resum/i);
    view.button("Back to runs").click();
    assert.equal(view.rows(view.list())[0].children[2].textContent, "No recorded end");
    assert.equal(view.rows(view.list())[0].children[2].children[1].hidden, true, "no line without a statement");

    // A Sync run that never started: the statement's title, its error, and no
    // offer this page does not make.
    view = await openedRun(summary({
      started_at: null, disposition: "unrun", headline: "refused", filesystem_status: "refused",
      item_count: 0, succeeded_count: 0, error: "PreflightError: target is full",
    }), 0);
    assert.equal(view.outcome().textContent, "Execution did not start");
    assert.equal(byClass(view.detail(), "nami-history__times").textContent,
      "Created 2026-12-01 09:59 · Ended 2026-12-01 10:05");
    view.button("Open in Setup").click();
    assert.equal(view.setups[0].entry.when, "created 2026-12-01 09:59");
    view.setups[0].resolve(false);
    assert.deepEqual(view.notes(), ["PreflightError: target is full"]);
    assert.doesNotMatch(view.root.textContent, /Plan again/);
    assert.equal(view.holds().hidden, true, "a whole run says nothing of what History holds");
    view.button("Back to runs").click();
    const unstarted = byClass(view.list(), "nami-history__open");
    assert.equal(unstarted.title, "Created 2026-12-01 09:59");
    assert.match(unstarted.ariaLabel, /run created 2026-12-01 09:59/);

    // One canceled before it started says so, and is not a failure.
    view = await openedRun(summary({
      started_at: null, disposition: "unrun", headline: "canceled", filesystem_status: "canceled", canceled: true,
      item_count: 0, succeeded_count: 0,
    }), 0);
    assert.deepEqual([view.outcome().textContent, view.outcome().dataset.status, view.notes()],
      ["Execution canceled", "canceled", ["Execution canceled before it started."]]);
    // A canceled check notes what it had found, each sentence once.
    for (const [integrity, note] of [["modified", "A checked file had been modified."], ["missing", "A checked file was missing."]]) {
      assert.deepEqual(historyRunStatement(summary({ activity_kind: "verify", headline: "canceled", filesystem_status: "canceled",
        canceled: true, integrity_status: integrity })).notes, [note]);
    }

    // Notes come composed from the statement, each sentence once: a failed run
    // whose error is both its sentence and its advice, and created baselines.
    const error = "OSError: disk gone";
    const failed = (kind) => summary({ activity_kind: kind, headline: "failed", filesystem_status: "failed",
      error, ...(kind === "sync" ? {} : { source_context: null, target_context: null }) });
    const expectedFailed = {
      sync: [error], comparison: ["Comparison failed.", error], adoption: [error], inventory: [error], baseline: [error], verify: [error], rebaseline: [error],
      purge: [error], forget: [error], restore: [error], reset: [error], prune: [error],
    };
    for (const [kind, notes] of Object.entries(expectedFailed)) {
      assert.deepEqual(historyRunStatement(failed(kind)).notes, notes, `${kind} failed`);
    }
    const created = historyRunStatement(summary({ activity_kind: "verify", headline: "verification-incomplete",
      integrity_status: "baselined" })).notes;
    assert.equal(created.length, 1, "created baselines are said once");
    assert.match(created[0], /^Files without prior checksums received new baselines/);
    for (const kind of Object.keys(expectedFailed)) {
      for (const patch of [{ audit_status: "degraded" }, { recording_status: "degraded", headline: "degraded" },
        { audit_status: "degraded", headline: "failed", filesystem_status: "failed", error }]) {
        const notes = historyRunStatement(summary({ activity_kind: kind, ...patch })).notes;
        assert.equal(new Set(notes).size, notes.length, `${kind} ${JSON.stringify(patch)}: each note once`);
        assert.ok(notes.length > 0 && notes.every((note) => !/Plan again/.test(note)), `${kind}: ${notes}`);
        for (const warning of resultWarnings({ audit: patch.audit_status, recording: patch.recording_status }).full) {
          assert.equal(notes.filter((note) => note === warning).length, 1, `${kind}: ${warning}`);
        }
      }
    }
    view = await openedRun(failed("verify"));
    assert.deepEqual(view.notes(), [error], "the page shows the statement's notes as they come");

    // A location: where it was last mounted, or unavailable by id, or without one.
    calls.length = 0;
    const resolved = located({ state: "resolved", location_id: "4242", text: "E:\\Photos", reason: null });
    view = await openedRun(resolved);
    assert.deepEqual(view.folders(), ["Last mounted at:E:\\Photos"]);
    view.button("Back to runs").click();
    const placeCell = view.rows(view.list())[0].children[3];
    assert.equal(placeCell.textContent, "Last mounted at E:\\Photos");
    assert.equal(placeCell.title, "Last mounted at E:\\Photos");
    assert.match(byClass(view.rows(view.list())[0], "nami-history__open").ariaLabel, /\. Last mounted at E:\\Photos$/);
    for (const reason of ["ledger-unavailable", "earlier-ledger", "not-in-ledger", "location-unreadable", "no-path"]) {
      view = await openedRun(located({ state: "unavailable", location_id: "4242", text: null, reason },
        { ledger_membership: { "ledger-unavailable": "unknown", "earlier-ledger": "earlier" }[reason] ?? "current" }));
      assert.deepEqual(view.folders(), ["Location:Location unavailable (ID 4242)"], reason);
    }
    // A location a forget removed (M2-B3a): the path that forget recorded, or its id.
    const forgotten = { state: "forgotten", location_id: "4242", text: "E:\\Photos", reason: null };
    view = await openedRun(located(forgotten));
    assert.deepEqual(view.folders(), ["Location:Forgotten (was E:\\Photos)"]);
    view.button("Back to runs").click();
    assert.equal(view.rows(view.list())[0].children[3].textContent, "Forgotten (was E:\\Photos)");
    view = await openedRun(located({ ...forgotten, text: null }));
    assert.deepEqual(view.folders(), ["Location:Forgotten (ID 4242)"]);
    // Purge and forget count rows in their one phase, not items.
    const maintained = { state: "recorded", location_id: "4242", text: "E:\\Photos", reason: null };
    for (const [kind, count, text] of [["forget", 7, "Forgot 7 rows"], ["purge", 1, "Purged 1 row"]]) {
      view = await openedRun(located(maintained, { activity_kind: kind, item_count: 0, succeeded_count: 0,
        phases: [{ phase: kind, status: "completed", items_done: count, items_total: count, bytes_done: "0",
          bytes_total: "0", error: null }] }), 0);
      assert.equal(byClass(view.root, "nami-history__counts").textContent, text, kind);
      assert.deepEqual(view.folders(), ["Recorded at:E:\\Photos"], kind);
      view.button("Back to runs").click();
      assert.equal(view.rows(view.list())[0].children[4].textContent, text, kind);
    }
    // A purge or forget with no recorded end: the workflow's own sentence, whatever
    // its location shows, and the path the run recorded.
    for (const kind of ["forget", "purge"]) {
      const text = `The verdict on this ${kind}.`;
      view = await openedRun(unfinished({ activity_kind: kind, subject_kind: "location", subject_id: "4242",
        source_context: "E:\\Photos", target_context: null, item_count: 0, succeeded_count: 0,
        subject_location: maintained, unfinished: { outcome: "unknown", text } }), 0);
      assert.equal(view.holds().textContent, text);
      assert.deepEqual(view.folders(), ["Recorded at:E:\\Photos"]);
    }
    // A restore (M2-B3b) names its database and files from its own fields, never a location.
    const cut = ["Restored:Ledger", "Backup:E:\\Keep\\ledger.db.backup-1", "Backup cut:2026-11-30 23:15",
      "Replaced database was kept at:C:\\Data\\ledger.db.backup-2"];
    for (const [patch, folders, place] of [
      [{}, cut, "Ledger restored from ledger.db.backup-1"],
      [{ ledger_membership: "earlier" }, cut, "Ledger restored from ledger.db.backup-1"],
      [{ subject_id: "history", source_context: "E:/Keep/history.db.backup-1", target_context: null },
        ["Restored:History", "Backup:E:/Keep/history.db.backup-1"], "History restored from history.db.backup-1"],
    ]) {
      view = await openedRun(restoreRun(patch), 0);
      assert.equal(view.outcome().textContent, "Restore completed");
      assert.deepEqual(view.folders(), folders);
      assert.equal(byClass(view.root, "nami-history__counts").textContent, "1 database");
      assert.equal(view.holds().hidden, true);
      assert.equal(view.button("Open in Setup")?.hidden ?? true, true, "a restore names no folders to set up");
      view.button("Back to runs").click();
      const cells = view.rows(view.list())[0].children;
      assert.deepEqual([cells[1].textContent, cells[3].textContent, cells[3].title, cells[4].textContent],
        ["Restore", place, place, "1 database"]);
    }
    const had = "The verdict on this restore.";
    view = await openedRun(unfinished({ ...restoreRun(), completion_status: "incomplete", ended_at: null,
      filesystem_status: null, recording_status: null, audit_status: null, disposition: null, canceled: null,
      bytes_done: null, bytes_total: null, recording_degraded_items: null, omitted_detail_count: null,
      headline: "incomplete", history_holds: "unfinished", unfinished: { outcome: "restored", text: had } }), 0);
    assert.equal(view.outcome().textContent, "No recorded end");
    assert.equal(view.holds().textContent, had);
    assert.deepEqual(view.folders(), cut);
    // A run started from a folder path: the place it recorded, never where a
    // folder is now nor a ledger location, whatever the ledger.
    const recorded = "Users\\me\\loc4 on volume 5E36F328";
    view = await openedRun(located({ state: "recorded", location_id: null, text: recorded, reason: null },
      { subject_id: "5E36F328:NTFS:Users\\me\\loc4", ledger_membership: "earlier" }));
    assert.deepEqual(view.folders(), [`Recorded at:${recorded}`]);
    view.button("Back to runs").click();
    const recordedCell = view.rows(view.list())[0].children[3];
    assert.equal(recordedCell.textContent, `Recorded at ${recorded}`);
    assert.equal(recordedCell.title, `Recorded at ${recorded}`);
    assert.match(byClass(view.rows(view.list())[0], "nami-history__open").ariaLabel,
      /\. Recorded at Users\\me\\loc4 on volume 5E36F328$/);
    view = await openedRun(located({ state: "unavailable", location_id: null, text: null, reason: "no-id" }));
    assert.deepEqual(view.folders(), ["Location:Location unavailable"]);
    view.button("Next").click();
    view.button("Refresh").click();
    await flush();
    // The display values are never sent: every read names only a run token and a place.
    assert.ok(everySent.length > 20);
    assert.ok(everySent.every((value) => !["4242", "E:\\Photos", "volume:path", recorded,
      "5E36F328:NTFS:Users\\me\\loc4"].includes(value)), "a location is display only");
    assert.deepEqual(sent().map(([name]) => name), ["run", "items"]);
    calls.length = 0;
  },

  // History's text is inert: layout controls are visible codes, markup is text.
  async hostile() {
    const hostile = "C:\\a\u202Eevil<img src=x onerror=alert(1)>\nnext";
    const run = summary({ source_context: hostile, target_context: "D:\\\u200Bt", error: `Error: ${hostile}`,
      disposition: "unrun", headline: "refused", filesystem_status: "refused" });
    const view = historyApp();
    await view.enter();
    await answer("list", listed([run]));
    const place = view.rows(view.list())[0].children[3].textContent;
    assert.equal(place, "C:\\a⟦U+202E⟧evil<img src=x onerror=alert(1)>⟦U+000A⟧next → D:\\⟦U+200B⟧t");
    await view.open();
    await answer("run", found(run));
    await answer("items", items(run.run_token, 0, 2, () => hostile));
    assert.ok(view.notes()[0].includes("⟦U+202E⟧evil<img"));
    assert.ok(view.folders()[0].includes("⟦U+000A⟧"));
    assert.equal(view.rows(view.detail())[0].children[1].textContent,
      "C:\\a⟦U+202E⟧evil<img src=x onerror=alert(1)>⟦U+000A⟧next");
    assert.ok(walk(view.root).every((value) => value.tagName !== "IMG" && !Object.hasOwn(value, "innerHTML")),
      "no markup is parsed");

    // A recorded place is filesystem text too.
    const recordedText = "a\u202Eevil<img src=x onerror=alert(1)>\\\u200Bnext on volume 5E\u2066";
    const shown = "a⟦U+202E⟧evil<img src=x onerror=alert(1)>\\⟦U+200B⟧next on volume 5E⟦U+2066⟧";
    const recorded = await openedRun(summary({ activity_kind: "verify", subject_kind: "location",
      subject_id: "5E\u2066:NTFS:a\u202Eevil<img src=x onerror=alert(1)>\\\u200Bnext",
      source_context: null, target_context: null,
      subject_location: { state: "recorded", location_id: null, text: recordedText, reason: null } }));
    assert.deepEqual(recorded.folders(), [`Recorded at:${shown}`]);
    recorded.button("Back to runs").click();
    const cell = recorded.rows(recorded.list())[0].children[3];
    assert.equal(cell.textContent, `Recorded at ${shown}`);
    assert.equal(cell.title, `Recorded at ${shown}`);
    assert.ok(byClass(recorded.rows(recorded.list())[0], "nami-history__open").ariaLabel.endsWith(`Recorded at ${shown}`));
    assert.ok(walk(recorded.root).every((value) => value.tagName !== "IMG" && !Object.hasOwn(value, "innerHTML")),
      "no recorded markup is parsed");
  },

  // A read that takes long says so quietly; a dropped read's notice says nothing.
  async delayed() {
    calls.length = 0;
    const view = historyApp();
    await view.enter();
    const [, , notice] = take("list").args;
    notice();
    assert.equal(view.status().textContent, "Still reading History…");
    assert.equal(view.status().hidden, false);
    view.button("Refresh").click();
    assert.equal(view.status().hidden, true, "a new read starts without the notice");
    notice();
    assert.equal(view.status().hidden, true, "a dropped read's notice is not shown");
    await answer("list", listed([summary()]));
    await view.open();
    const itemNotice = calls.find(({ name }) => name === "items").args[4];
    itemNotice();
    assert.equal(view.status().textContent, "Still reading History…");
    await answer("run", found(summary()));
    assert.equal(view.status().hidden, false, "the item page is still delayed");
    await answer("items", items(token(1), 0, 3));
    assert.equal(view.status().hidden, true);
  },

  // A paint that hides or disables the focused control hands focus to a
  // defined target; a paging button keeps focus aria-disabled while its read runs.
  async focus() {
    calls.length = 0;
    const view = historyApp();
    await view.enter();
    const runs = [1, 2, 3].map((number) => summary({ run_token: token(number) }));
    await answer("list", listed(runs, cursor(9)));
    const focused = () => globalThis.document.activeElement;
    const open = (index) => byClass(view.rows(view.list())[index], "nami-history__open");

    // Opening a run hides its row: focus goes to Back.
    open(1).focus();
    open(1).click();
    assertSameNode(focused(), view.button("Back to runs"), "opening a run focuses Back");
    await answer("run", found(runs[1]));
    await answer("items", items(runs[1].run_token, 0, 100));

    // The invoked paging button keeps focus, aria-disabled, while its read runs.
    view.button("Next").focus();
    view.button("Next").click();
    assertSameNode(focused(), view.button("Next"));
    assert.equal(view.button("Next").disabled, false);
    assert.equal(view.button("Next").ariaDisabled, "true");
    await answer("items", items(runs[1].run_token, 32, 100));
    assert.equal(view.button("Next").ariaDisabled, null, "its read over, the button is plain again");
    assertSameNode(focused(), view.button("Next"));

    // At the last page Next and Last are disabled: focus goes to the nearest usable button.
    view.button("Last").focus();
    view.button("Last").click();
    assertSameNode(focused(), view.button("Last"), "Last keeps focus while it reads");
    await answer("items", items(runs[1].run_token, 96, 100));
    assert.equal(view.button("Last").disabled, true);
    assertSameNode(focused(), view.button("Previous"), "a disabled Last hands focus to Previous");

    // A page that cannot be read disables every paging button: focus goes to Refresh.
    view.button("Previous").click();
    await answer("items", unreadable("page", "busy"));
    assertSameNode(focused(), view.button("Refresh"), "a failed page read hands focus to Refresh");

    // Back hides itself: focus goes to the row of the run that was opened.
    view.button("Back to runs").focus();
    view.button("Back to runs").click();
    assertSameNode(focused(), open(1), "Back focuses the opened run's row");

    // Older at the last run page: Older is disabled, so focus goes to Newer.
    view.button("Older").focus();
    view.button("Older").click();
    assertSameNode(focused(), view.button("Older"));
    assert.equal(view.button("Older").ariaDisabled, "true");
    assert.equal(view.button("Newest").disabled, true, "the other paging buttons wait disabled");
    await answer("list", listed([summary({ run_token: token(7) })]));
    assert.equal(view.button("Older").disabled, true);
    assertSameNode(focused(), view.button("Newer"), "a disabled Older hands focus to Newer");

    // Back to a list without the opened run: its first row, else the activity filter.
    await view.open();
    await answer("run", found(summary({ run_token: token(7) })));
    await answer("items", items(token(7), 0, 3));
    view.nav.go({ page: "task" });
    await view.enter();
    await answer("run", found(summary({ run_token: token(7) })));
    await answer("items", items(token(7), 0, 3));
    view.button("Back to runs").focus();
    view.button("Back to runs").click();
    assertSameNode(focused(), view.filterTrigger(), "with no rows yet, Back focuses the filter");
    await answer("list", listed([summary({ run_token: token(7) })]));
    assertSameNode(focused(), view.filterTrigger(), "a later reply does not move focus");
  },

  // Previous run on a task's page (M2-B9b) enters History on one run: it is read
  // and no list, also over a run left open. Back to task takes the focus the
  // link's page left, before any reply, keeps it and returns to that task. A run
  // History does not hold says so and names the way back that is offered.
  async fromTask() {
    calls.length = 0;
    const view = await openedRun(summary());
    view.nav.go({ page: "task", taskId: "task-new" });
    const focused = () => globalThis.document.activeElement;
    globalThis.document.createElement("button").focus();
    view.enterRun(token(9));
    assertSameNode(focused(), view.button("Back to task"), "focus goes to Back while the run is read");
    assert.equal(view.button("Back to runs"), undefined, "one button");
    await flush();
    assert.deepEqual(sent(), [["run", token(9)], ["items", token(9), 0, null, null]]);
    assert.equal(view.rows(view.detail()).length, 0, "the run left open is gone");
    await answer("run", { state: "unknown-run", reason: null, run: null });
    await answer("items", { state: "unknown-run", reason: null, page: null });
    assert.equal(view.summaryMessage().textContent,
      "History does not hold this run now. Go back to the task, or select Refresh.");
    assert.equal(view.itemMessage().hidden, true);
    assert.equal(view.outcome().hidden, true);
    assertSameNode(focused(), view.button("Back to task"), "the replies move no focus");
    view.button("Back to task").click();
    await flush();
    assert.deepEqual(view.returns, ["task-new"]);
    assert.deepEqual(sent(), [], "no run list is read");
    assert.equal(view.nav.location.page, "task");
  },

  async related() {
    calls.length = 0;
    const view = historyApp();
    await view.enterRun(token(2));
    const first = summary({ later_related_run: token(2), activity_kind: "inventory", note: "Scan" });
    const second = summary({ run_token: token(2), earlier_related_run: token(1), note: "Checked" });
    await answer("run", found(second));
    await answer("items", items(token(2), 0, 64));
    view.button("Next").click();
    assert.equal(view.button("Next").ariaDisabled, "true");
    const old = take("items");
    assert.equal(view.button("Later related run").hidden, true);
    view.button("Earlier related run").focus();
    view.button("Earlier related run").click();
    await flush();
    assertSameNode(globalThis.document.activeElement, view.button("Back to task"));
    assert.equal(view.button("Next").disabled, true, "a new run releases the previous pager");
    assert.deepEqual(sent(), [["run", token(1)], ["items", token(1), 0, null, null]]);
    await answer("run", found(first));
    await answer("items", items(token(1), 0, 3));
    old.resolve(items(token(2), 32, 64));
    await flush();
    assert.equal(view.rows(view.detail()).length, 3);
    assert.equal(view.button("Earlier related run").hidden, true);
    assert.equal(view.button("Later related run").hidden, false);
    view.button("Later related run").click();
    await flush();
    assert.deepEqual(sent(), [["run", token(2)], ["items", token(2), 0, null, null]]);
    await answer("run", found(second));
    await answer("items", items(token(2), 0, 5));
    assert.equal(view.rows(view.detail()).length, 5);
    view.button("Back to task").click();
    assert.deepEqual(view.returns, ["task-new"]);
  },

  // Back returns to the task for that one visit only.
  async originEnds() {
    calls.length = 0;
    const view = historyApp();
    const back = () => byClass(view.root, "nami-history__back");
    const read = async (through = 3) => {
      await answer("run", found(summary()));
      await answer("items", items(token(1), 0, through));
    };
    const enterRun = async (through) => {
      view.nav.go({ page: "task", taskId: "task-new" });
      await view.enterRun(token(1));
      assert.equal(back().textContent, "Back to task");
      await read(through);
    };
    const toRuns = async (why, listShown = false) => {
      assert.equal(back().textContent, "Back to runs", why);
      back().click();
      assert.deepEqual(view.returns, [], why);
      assert.deepEqual([view.nav.location.page, view.nav.location.run], ["history", null], why);
      if (!listShown) await answer("list", listed([summary()]));
    };

    // Refresh and the run's item pages keep it.
    await enterRun(40);
    view.button("Next").click();
    await answer("items", items(token(1), 32, 40));
    assert.equal(back().textContent, "Back to task");
    view.button("Refresh").click();
    assert.equal(back().textContent, "Back to task");
    await answer("run", found(summary()));
    await answer("items", items(token(1), 0, 40));
    await answer("items", items(token(1), 32, 40));
    assert.equal(back().textContent, "Back to task");

    // The task leaves the list: another task's going says nothing, its own turns
    // the button under the focus, and what the page says of a missing run.
    view.button("Refresh").click();
    await answer("run", { state: "unknown-run", reason: null, run: null });
    await answer("items", { state: "unknown-run", reason: null, page: null });
    const button = back();
    button.focus();
    view.tasks.delete("task-other");
    view.tasksChanged();
    assert.equal(button.textContent, "Back to task");
    view.tasks.delete("task-new");
    view.tasksChanged();
    assertSameNode(back(), button);
    assertSameNode(globalThis.document.activeElement, button, "the new label keeps the focus");
    assert.equal(view.summaryMessage().textContent,
      "History does not hold this run now. Go back to the run list, or select Refresh.");
    view.tasks.add("task-new");
    view.tasksChanged();
    await toRuns("a task that went does not come back");

    // From the run list the same run goes back to the list.
    await view.open();
    await read();
    await toRuns("opened from the run list", true);

    // Gone before any render said so: the click goes to the runs, not the task.
    await enterRun();
    view.tasks.delete("task-new");
    assert.equal(back().textContent, "Back to task");
    back().click();
    assert.deepEqual([view.returns, view.nav.location.page, view.nav.location.run], [[], "history", null]);
    await answer("list", listed([summary()]));
    view.tasks.add("task-new");

    // Left by the rail and entered by it again, on the run left open.
    await enterRun();
    view.nav.go({ page: "task", taskId: "task-other" });
    await view.enter();
    await read();
    await toRuns("entered from the rail");

    // Enter still held since the link does not press Back.
    await enterRun();
    for (const [event, stopped] of [[{ key: "Enter", repeat: true }, 1], [{ key: "Enter", repeat: false }, 0]]) {
      let prevented = 0;
      back().dispatch("keydown", { ...event, preventDefault() { prevented += 1; } });
      assert.equal(prevented, stopped);
    }
  },

  // Open in Setup (M2-B6 O3): offered in run detail for a sync run with both
  // folders only; it hands those folders as their text and when the run
  // started, nothing else, one attempt at a time, and shows what it reports.
  async unfinishedSync() {
    for (const paths of [{}, { source_context: null }, { target_context: null }, { source_context: null, target_context: null }]) {
      const view = await openedRun(unfinished(paths));
      assert.equal(view.outcome().textContent, "No recorded end");
      assert.doesNotMatch(view.root.textContent, /interrupt|crash|abandon|resum/i);
      assert.equal(view.button("Open in Setup")?.hidden ?? true, Object.keys(paths).length !== 0);
      assert.equal(view.button("Retry")?.hidden ?? true, true);
    }
  },

  async setup() {
    calls.length = 0;
    const { cause } = await modules.load("causes.js");
    const view = historyApp();
    const action = () => view.button("Open in Setup");
    const offered = () => action() !== undefined && action().hidden === false && view.detail().hidden === false;
    const message = () => byClass(view.root, "nami-history__setup-message");
    const hostile = "C:\\a\u202Eevil<img src=x>\nnext";
    const sync = summary({ source_context: hostile });
    await view.enter();
    await answer("list", listed([sync]));
    assert.equal(offered(), false, "the run list offers nothing");
    await view.open();
    assert.equal(offered(), false, "nothing is offered before the summary is read");
    await answer("run", found(sync));
    await answer("items", items(sync.run_token, 0, 3));
    assert.equal(offered(), true, "a sync run with both folders offers Open in Setup");

    // One click hands the folders' text, as recorded, and the start time; a
    // second click while it runs sends nothing, and the button keeps focus.
    action().focus();
    action().click();
    action().click();
    assert.equal(view.setups.length, 1, "a double click asks once");
    assert.deepEqual({ ...view.setups[0].entry }, { source: hostile, target: "D:\\Target", when: "started 2026-12-01 10:00" });
    assert.equal(action().ariaDisabled, "true");
    assertSameNode(globalThis.document.activeElement, action(), "the running button keeps focus");
    // A delay notice shows under the bar until the route says it ended.
    view.setups[0].report(cause("outcome_delayed"));
    assert.equal(message().hidden, false);
    view.setups[0].report(cause("host_ready"));
    assert.equal(message().hidden, true, "the route's idle cause clears the notice");
    // A refusal shows its reason here and the button is usable again.
    let full = true;
    view.setups[0].report(cause("task_capacity_held", { isHeld: () => full, fallback: cause("task_create_refused") }));
    view.setups[0].resolve(false);
    await flush();
    view.tasksChanged();
    assert.match(message().textContent, /task slots are in use/);
    full = false;
    view.tasksChanged();
    assert.equal(message().textContent, "A task could not be created. Close an unused task or wait, then try again.");
    assert.equal(action().ariaDisabled, null);
    action().click();
    assert.equal(view.setups.length, 2, "a refused attempt can be asked again");
    view.setups[1].resolve(true);
    await flush();
    assert.equal(message().hidden, true, "a new attempt starts without the old reason");
    assert.deepEqual(sent(), [], "Open in Setup reads nothing from History");

    // Not offered for another kind (even one carrying folder text), a sync run
    // missing either folder, or a run History no longer holds; an unfinished
    // sync run is offered.
    const cases = [
      [located({ state: "resolved", location_id: "4", text: "E:\\Photos", reason: null },
        { run_token: token(2), source_context: "C:\\Source", target_context: "D:\\Target" }), false],
      [summary({ run_token: token(3), source_context: null }), false],
      [summary({ run_token: token(4), target_context: null }), false],
      [unfinished({ run_token: token(5) }), true],
    ];
    for (const [run, expected] of cases) {
      view.button("Back to runs").click();
      view.button("Refresh").click();
      await answer("list", listed([run]));
      await view.open();
      await answer("run", found(run));
      await answer("items", items(run.run_token, 0, 1));
      assert.equal(offered(), expected, `${run.activity_kind} ${run.source_context} ${run.target_context}`);
      if (expected) {
        action().click();
        assert.equal(view.setups.length, 3);
        view.setups[2].resolve(false);
        await flush();
      }
    }
    view.button("Refresh").click();
    await answer("run", { state: "unknown-run", reason: null, run: null });
    await answer("items", { state: "unknown-run", reason: null, page: null });
    assert.equal(offered(), false, "a run History no longer holds offers nothing");
  },

  // The page holds one run page and one item page whatever the moves: rows are
  // replaced, never accumulated, and Newer remembers at most NEWER_PAGES places.
  async bounded() {
    calls.length = 0;
    const view = historyApp();
    await view.enter();
    await answer("list", fullPage(1, cursor(1)));
    const moves = 3 * NEWER_PAGES;
    for (let index = 1; index <= moves; index += 1) {
      view.button("Older").click();
      await answer("list", fullPage(1 + 25 * index, cursor(index + 1)));
      assert.equal(view.rows(view.list()).length, 25);
      assert.equal(view.model.list.runs.length, 25, "one run page is held");
    }
    let back = 0;
    while (!view.button("Newer").disabled) {
      view.button("Newer").click();
      await answer("list", fullPage(1, cursor(1)));
      back += 1;
    }
    assert.equal(back, NEWER_PAGES, "Newer goes back at most NEWER_PAGES pages");
    assert.equal(view.button("Newest").disabled, false, "Newest still reaches the first page");
    assert.equal(NEWER_PAGES, 64);

    await view.open();
    const run = summary({ run_token: token(1 + 25 * moves) });
    const through = 32 * 50;
    await answer("run", found(run));
    await answer("items", items(run.run_token, 0, through));
    assert.equal(view.rows(view.list()).length, 0, "the hidden run list keeps no rows");
    for (let index = 1; index < 50; index += 1) {
      view.button("Next").click();
      await answer("items", items(run.run_token, 32 * index, through));
      assert.equal(view.rows(view.detail()).length, 32, "one item page of rows");
      assert.equal(view.model.detail.items.length, 32, "one item page is held");
    }
    assert.equal(view.position(), `Items ${through - 31}–${through} of ${through}`);
    assert.equal(walk(view.root).length < 700, true, `the page's elements stay bounded: ${walk(view.root).length}`);
  },

  async pruned() {
    const sentence = "Removed 104,233 details without a change from 12 runs and all 340 remaining details from 3 runs.";
    const prune = await openedRun(summary({
      activity_kind: "prune", subject_kind: "database", subject_id: "history", source_context: sentence,
      target_context: null, item_count: 0, held_item_count: 0, ledger_membership: "unrecorded",
      phases: [{phase: "stage-one", items_done: 104233}, {phase: "stage-two", items_done: 340}],
    }), 0);
    assert.deepEqual(prune.folders(), [sentence]);
    assert.equal(byClass(prune.root, "nami-history__counts").hidden, true);
    prune.button("Back to runs").click();
    assert.deepEqual(prune.rows(prune.list())[0].children.slice(3).map(cell => cell.textContent),
      ["History", "104,573 details removed"]);
    const run = summary({ item_count: 40, held_item_count: 35, removed_item_count: 5, prune_stage: 1,
      pruned_at: "2026-12-19T10:00:00Z", audit_status: "degraded", history_holds: "prefix" });
    const view = await openedRun(run, 35);
    assert.match(view.holds().textContent, /only part.*40 items.*5 items.*no recorded change.*2026-12-19/);
    assert.equal(view.position(), "Items 1–32 of 35");
    view.button("Next").click();
    await answer("items", items(run.run_token, 32, 35));
    assert.equal(view.position(), "Items 33–35 of 35");
    for (const prune_stage of [1, 2]) {
      const empty = await openedRun({...run, held_item_count: 0, removed_item_count: 40, prune_stage}, 0);
      assert.match(empty.holds().textContent, /only part.*All recorded details.*40 items.*2026-12-19/);
      assert.equal(empty.itemMessage().textContent, "Items pruned.");
      assert.match(byClass(empty.root, "nami-history__counts").textContent, /40 items/);
    }
  },

  // One run's note (M2-B11): shown, added, edited and removed in run detail,
  // with the page's answer to every way a save can end.
  async note() {
    calls.length = 0;
    const focused = () => globalThis.document.activeElement;
    let view = await openedRun(summary());
    let note = noteEditor(view);
    assert.deepEqual([note.text, note.offer.textContent, note.open, note.status], [null, "Add note", false, null]);

    // Add one: the field takes focus; Enter sends the draft as typed, with the
    // note it replaces, once however often it is asked.
    note.offer.focus();
    note.offer.click();
    assertSameNode(focused(), note.input, "opening the editor focuses its field");
    assert.deepEqual([note.input.ariaLabel, note.input.value, note.offer, note.count], ["Note", "", null, "256 characters left"]);
    note.type(" before the move ");
    // An input method composing text keeps both keys.
    note.key("Enter", { isComposing: true });
    note.key("Escape", { isComposing: true });
    assert.deepEqual([sent(), note.open], [[], true]);
    note.key("Enter");
    assert.deepEqual(sent(), [["note", token(1), null, " before the move "]]);
    assert.deepEqual([note.status, note.input.readOnly, note.save.ariaDisabled, note.cancel.ariaDisabled],
      ["Saving…", true, "true", "true"]);
    note.key("Enter");
    note.save.click();
    note.cancel.click();
    note.key("Escape");
    assert.equal(sent().length, 1, "one save at a time, and it cannot be canceled");
    assert.deepEqual([note.open, note.input.value], [true, " before the move "], "the draft stays while it is saved");
    assertSameNode(focused(), note.input);
    calls[0].args[3]();
    assert.equal(note.status, "Saving the note is taking longer. Waiting for confirmation…");
    // saved: the returned note is the one shown, and the next one replaced.
    await answer("note", saved("before the move"));
    assert.deepEqual([note.text, note.offer.textContent, note.open, note.status],
      ["Note:before the move", "Edit note", false, null]);
    assertSameNode(focused(), note.offer, "a closed editor hands focus to the button that opens it");
    for (const repeat of [true, false]) {
      let kept = false;
      note.offer.dispatch("keydown", { key: "Enter", repeat, preventDefault() { kept = true; } });
      assert.equal(kept, repeat, "Enter held from the save does not reopen it");
    }
    assert.deepEqual(sent(), [], "a saved note reads nothing again");
    note.offer.click();
    assert.equal(note.input.value, "before the move");

    // Escape and Cancel restore the shown note and send nothing.
    for (const cancel of [() => note.key("Escape"), () => note.cancel.click()]) {
      note.type("other");
      cancel();
      assert.deepEqual([note.open, note.text], [false, "Note:before the move"]);
      note.offer.click();
      assert.equal(note.input.value, "before the move");
    }

    // changed: the draft stays beside the newer note, which a second Save replaces.
    note.type("mine");
    note.save.click();
    await answer("note", changed("theirs"));
    assert.deepEqual([note.input.value, note.text, note.input.readOnly], ["mine", "Saved note:theirs", false]);
    assert.equal(note.status, "Not saved: the saved note changed since you started editing. Save again to replace it.");
    note.type("mine too");
    assert.deepEqual([note.status, note.text], [null, "Saved note:theirs"],
      "a changed draft ends the message, not the note it would replace");
    note.save.click();
    assert.deepEqual(sent(), [["note", token(1), "theirs", "mine too"]]);
    // A removed note is null, and the base of the next save.
    await answer("note", changed(null));
    assert.deepEqual([note.text, note.status],
      [null, "Not saved: the saved note was removed since you started editing. Save again to keep yours."]);
    note.save.click();
    assert.deepEqual(sent(), [["note", token(1), null, "mine too"]]);

    // Refused: the draft stays, with what to do, and Save is offered again.
    const direction = "Nothing needs repair: History can record again once that work ends.";
    for (const [reply, text] of [
      [refused("history-in-use", direction), `Not saved: other work is using History. ${direction}`],
      [refused("history-unavailable", "Free some space."), "Not saved: History is unavailable. Free some space."],
      [refused("note-invalid"), INVALID],
    ]) {
      await answer("note", reply);
      assert.deepEqual([note.status, note.input.value, note.input.readOnly, note.save.ariaDisabled],
        [text, "mine too", false, null]);
      note.save.click();
      assert.equal(note.status, "Saving…", "a new save ends what was said of the last one");
      assert.deepEqual(sent(), [["note", token(1), null, "mine too"]]);
    }
    // A lost reply claims nothing; the same save can be sent again.
    take("note").reject(new Error("lost"));
    await flush();
    assert.deepEqual([note.status, note.input.value],
      ["Could not confirm the note was saved. You can save it again.", "mine too"]);
    note.save.click();
    // unknown-run: the text can be copied, and no save is offered.
    await answer("note", unknownRun);
    assert.equal(note.status, "Not saved: History does not hold this run now. Copy your text to keep it, or select Refresh.");
    assert.deepEqual([note.input.value, note.input.readOnly, note.input.disabled, note.save.hidden, note.cancel.ariaDisabled],
      ["mine too", true, false, true, null]);
    note.key("Enter");
    assert.deepEqual(sent(), []);
    // A read that finds the run again offers it again; one that does not, does not.
    await reread(view, null);
    assert.deepEqual([note.input.value, note.save.hidden], ["mine too", true]);
    await reread(view, summary());
    assert.deepEqual([note.status, note.input.value, note.input.readOnly, note.save.hidden], [null, "mine too", false, false]);

    // The count is the store's, in code points; the field itself cuts nothing,
    // and text over the limit is still the store's to refuse.
    const wave = "\u{1F30A}";
    note.type(wave.repeat(255));
    assert.equal(note.count, "1 character left");
    note.type(wave.repeat(258));
    assert.deepEqual([note.count, note.input.value.length], ["2 characters over the limit", 516]);
    assert.ok(!(note.input.maxLength >= 0) && !note.input.hasAttribute("maxlength"));
    note.save.click();
    await answer("note", refused("note-invalid"));
    // Far past it, nothing is sent and the same rule is said.
    note.type("x".repeat(1025));
    note.save.click();
    assert.deepEqual(sent(), []);
    assert.equal(note.status, INVALID);
    note.type("kept");
    note.save.click();
    await answer("note", saved("kept"));

    // Removal: an emptied draft, with no confirmation.
    note.offer.click();
    note.type("");
    assert.equal(note.count, "Save it empty to remove the note.");
    note.save.click();
    assert.deepEqual(sent(), [["note", token(1), "kept", ""]]);
    await answer("note", saved(null));
    assert.deepEqual([note.text, note.offer.textContent, note.open], [null, "Add note", false]);

    // A stored note shows its hidden characters as codes and is edited, and
    // sent back as the one replaced, exactly as stored.
    const raw = "\ufeffa\u202Eb\u2028<img src=x>\ufeff";
    view = await openedRun(summary({ note: raw }));
    note = noteEditor(view);
    assert.equal(note.text, "Note:⟦U+FEFF⟧a⟦U+202E⟧b⟦U+2028⟧<img src=x>⟦U+FEFF⟧");
    assert.ok(walk(view.root).every((value) => value.tagName !== "IMG" && !Object.hasOwn(value, "innerHTML")));
    note.offer.click();
    assert.equal(note.input.value, raw);
    note.type(`${raw}!`);
    note.save.click();
    assert.deepEqual(sent(), [["note", token(1), raw, `${raw}!`]]);
    await answer("note", saved(`${raw}!`));

    // Every kind of run takes one, ended or not.
    for (const run of [unfinished(), restoreRun(), summary({ activity_kind: "prune", source_context: "Removed." })]) {
      assert.equal(noteEditor(await openedRun({ ...run, note: "kept" })).offer.textContent, "Edit note", run.activity_kind);
    }
  },

  // A draft and its save belong to one run: a refresh keeps both, another run
  // never shows or receives them, and a late reply reaches no other editor.
  async noteRuns() {
    calls.length = 0;
    const [first, second] = [summary({ note: "one" }), summary({ run_token: token(2), note: "two" })];
    const view = historyApp();
    await view.enter();
    await answer("list", listed([first, second]));
    const open = async (run) => {
      await view.open(run.run_token === first.run_token ? 0 : 1);
      await answer("run", found(run));
      await answer("items", items(run.run_token, 0, 3));
    };
    await open(first);
    const note = noteEditor(view);
    note.offer.focus();
    note.offer.click();
    note.type("draft");

    // Typing and every other paint keep the field itself, its focus and its
    // text unwritten, so its caret never moves.
    const field = note.input;
    let writes = 0;
    let value = field.value;
    Object.defineProperty(field, "value", { configurable: true, get: () => value, set(next) { writes += 1; value = next; } });
    value = "drafts";
    field.dispatch("input");
    view.button("Refresh").click();
    assert.deepEqual([note.open, note.input.value, note.offer], [true, "drafts", null], "the draft stays while the run is read again");
    await answer("run", found(first));
    await answer("items", items(token(1), 0, 3));
    assert.equal(writes, 0, "no paint writes the text the field already holds");
    assertSameNode(note.input, field);
    assertSameNode(globalThis.document.activeElement, field);
    delete field.value;
    note.type("drafts");

    // Refresh finds a newer note: it is shown, and the draft keeps the note it
    // began from, so the save is refused, never silently over it.
    await reread(view, { ...first, note: "newer" });
    assert.deepEqual([note.input.value, note.text, note.status],
      ["drafts", "Saved note:newer", "The saved note changed since you started editing."]);
    note.save.click();
    assert.deepEqual(sent(), [["note", token(1), "one", "drafts"]]);
    await answer("note", changed("newer"));
    // An unconfirmed save the next read shows was made is not called a change.
    note.save.click();
    take("note").reject(new Error("lost"));
    await flush();
    await reread(view, { ...first, note: "drafts" });
    assert.deepEqual([note.status, note.text], [null, "Saved note:drafts"]);

    const kept = { ...first, note: "newer" };
    // Back and another run: the draft is not shown there, and waits for its run.
    view.button("Back to runs").click();
    await open(second);
    assert.deepEqual([note.open, note.text, note.status], [false, "Note:two", null]);
    view.button("Back to runs").click();
    await open(kept);
    assert.deepEqual([note.open, note.input.value], [true, "drafts"]);
    // Leaving History keeps it too.
    view.nav.go({ page: "task" });
    await view.enter();
    await answer("run", found(kept));
    await answer("items", items(token(1), 0, 3));
    assert.equal(note.input.value, "drafts");
    view.button("Back to runs").click();
    await answer("list", listed([first, second]));
    await open(kept);

    // A save running at Back ends in its own editor, not on the run then shown.
    note.type("away");
    note.save.click();
    view.button("Back to runs").click();
    await open(second);
    await answer("note", refused("history-in-use", "Wait."));
    assert.deepEqual([note.open, note.text, note.status], [false, "Note:two", null]);
    view.button("Back to runs").click();
    await open(kept);
    assert.deepEqual([note.input.value, note.status], ["away", "Not saved: other work is using History. Wait."],
      "what the save came to is said with its run");
    note.save.click();
    view.button("Back to runs").click();
    await answer("note", saved("away"));
    assert.equal(view.model.detail, null);
    await open(second);
    // While a save runs, no other run's note can be edited: whatever the save
    // comes to lands in its own editor and touches nothing of the run shown.
    view.button("Back to runs").click();
    await open(first);
    note.offer.click();
    for (const reply of [saved("late"), changed("late"), refused("history-in-use", "Late."), unknownRun, null]) {
      if (!note.open) note.offer.click();
      note.type("typed at length");
      note.save.click();
      view.button("Back to runs").click();
      await open(second);
      assert.deepEqual([note.offer.ariaDisabled, note.offer.title], ["true", "Another run's note is still being saved"]);
      note.offer.click();
      assert.deepEqual([note.open, sent().length], [false, 1], "the pending save keeps its editor");
      const late = take("note");
      if (reply === null) late.reject(new Error("lost"));
      else late.resolve(reply);
      await flush();
      assert.deepEqual([note.open, note.text, note.status, note.offer.ariaDisabled, note.offer.title],
        [false, "Note:two", null, null, ""], reply?.state);
      view.button("Back to runs").click();
      await open(reply?.state === "changed" ? { ...first, note: "late" } : first);
      assert.equal(note.open, reply?.state !== "saved", reply?.state);
      if (note.open) assert.equal(note.input.value, "typed at length", "a save that kept nothing keeps the draft");
    }
    // A draft not being saved is replaced by editing another run's note.
    note.type("left");
    view.button("Back to runs").click();
    await open(second);
    note.offer.click();
    assert.equal(note.input.value, "two");
    note.type("mine");
    note.save.click();
    assert.deepEqual(sent(), [["note", token(2), "two", "mine"]]);
    await answer("note", refused("note-invalid"));
    view.button("Back to runs").click();
    await open(first);
    assert.equal(note.open, false, "the old run's draft was replaced");

    // The run read again before its save landed shows the note once it has.
    note.offer.click();
    note.type("landed");
    note.save.click();
    view.button("Back to runs").click();
    await open(second);
    note.offer.click();
    view.button("Back to runs").click();
    await open(first);
    assert.deepEqual([note.text, note.status], ["Saved note:one", "Saving…"]);
    await answer("note", saved("landed"));
    assert.equal(note.text, "Note:landed");
    await reread(view, first);
    // A save that ends while its run is read again reads it once more, so an
    // answer from before the save is never shown after it.
    note.offer.click();
    note.type("saved");
    note.save.click();
    view.button("Refresh").click();
    const [before, page] = [take("run"), take("items")];
    await answer("note", saved("saved"));
    before.resolve(found(first));
    page.resolve(items(token(1), 0, 3));
    await flush();
    assert.equal(note.text, null, "the read from before the save is dropped");
    await answer("run", found({ ...first, note: "saved" }));
    await answer("items", items(token(1), 0, 3));
    assert.deepEqual([note.open, note.text], [false, "Note:saved"]);
    // The run list never draws a note, nor reads for one.
    view.button("Back to runs").click();
    assert.deepEqual(sent(), []);
    assert.ok(walk(view.list()).every((node) => ![node.textContent, node.title, node.ariaLabel]
      .some((text) => /saved|one|two/.test(String(text ?? "")))));
  },

  // A save starts only from a press that began on what the page then showed.
  async noteHeld() {
    calls.length = 0;
    const view = await openedRun(summary({ note: "one" }));
    const note = noteEditor(view);
    const fresh = () => note.save.dispatch("pointerdown");
    // A key's default on a focused button is its click.
    const press = (node, repeat) => {
      let stopped = false;
      node.dispatch("keydown", { key: "Enter", repeat, preventDefault() { stopped = true; } });
      if (!stopped) node.click();
    };
    // Held since Edit note: the field it moved to saves nothing.
    note.offer.focus();
    press(note.offer, false);
    note.key("Enter", { repeat: true });
    note.key("Enter", { repeat: true });
    assert.deepEqual([sent(), note.open], [[], true], "holding Enter on Edit note must not write");

    // Held, or pressed, since before the reply that brought a newer note.
    const theirs = async (start, late) => {
      note.type("mine");
      start();
      assert.equal(sent().length, 1);
      await answer("note", changed("theirs"));
      late();
      assert.deepEqual([sent(), note.text], [[], "Saved note:theirs"], "the newer note is not replaced unseen");
    };
    await theirs(() => note.key("Enter"), () => note.key("Enter", { repeat: true }));
    await theirs(() => press(note.save, false), () => press(note.save, true));
    await theirs(() => { fresh(); note.save.dispatch("click", { detail: 1 }); },
      () => { fresh(); note.save.dispatch("click", { detail: 2 }); });
    note.type("mine");
    note.save.click();
    fresh();
    await answer("note", changed("theirs"));
    note.save.dispatch("click", { detail: 1 });
    assert.deepEqual(sent(), [], "a press begun while saving is not a new save");
    // Space clicks on its release, however long it was held.
    note.save.click();
    assert.equal(sent().length, 1);
    note.save.dispatch("keydown", { key: " " });
    await answer("note", changed("theirs"));
    note.save.dispatch("keydown", { key: " ", repeat: true });
    note.save.click();
    assert.deepEqual(sent(), [], "nor is Space held since then");
    // A fresh one replaces it knowingly.
    fresh();
    note.save.dispatch("click", { detail: 1 });
    assert.deepEqual(sent(), [["note", token(1), "theirs", "mine"]]);
    await answer("note", changed("again"));
    note.key("Enter");
    assert.deepEqual(sent(), [["note", token(1), "again", "mine"]]);
    await answer("note", saved("mine"));
  },

  // What a save said ends when a read finds History without the run.
  async noteGone() {
    calls.length = 0;
    const gone = "Not saved: History does not hold this run now. Copy your text to keep it, or select Refresh.";
    for (const reply of [changed("theirs"), refused("history-in-use", "Wait."), null]) {
      for (const early of [false, true]) {
        const view = await openedRun(summary({ note: "one" }));
        const note = noteEditor(view);
        const end = async () => {
          if (reply === null) take("note").reject(new Error("lost"));
          else take("note").resolve(reply);
          await flush();
        };
        note.offer.click();
        note.type("mine");
        note.save.click();
        if (!early) await end();
        await reread(view, null);
        if (early) {
          await end();
          // A changed note is of a run History holds after all: it is read again.
          if (reply?.state === "changed") {
            await answer("run", { state: "unknown-run", reason: null, run: null });
            await answer("items", { state: "unknown-run", reason: null, page: null });
          }
        }
        assert.deepEqual([note.text, note.status, note.save.hidden, note.input.readOnly, note.input.value],
          [null, gone, true, true, "mine"], `${reply?.state} ${early}`);
      }
    }
  },

  async dates() {
    process.env.TZ = "America/New_York";
    assert.deepEqual(historyDateRange("2026-03-08", "2026-03-08"),
      { since: "2026-03-08T05:00:00.000Z", until: "2026-03-09T04:00:00.000Z" });
    assert.deepEqual(historyDateRange("2026-11-01", "2026-11-01"),
      { since: "2026-11-01T04:00:00.000Z", until: "2026-11-02T05:00:00.000Z" });
    assert.deepEqual(historyDateRange(null, "2026-12-31"), { since: null, until: "2027-01-01T05:00:00.000Z" });
    assert.equal(historyDateRange("2028-02-29", null).since, "2028-02-29T05:00:00.000Z");
    process.env.TZ = "America/Santiago";
    assert.deepEqual(historyDateRange("2026-09-06", "2026-09-06"),
      { since: "2026-09-06T04:00:00.000Z", until: "2026-09-07T03:00:00.000Z" });
    process.env.TZ = "Asia/Kathmandu";
    assert.equal(historyDateRange("2026-01-01", null).since, "2025-12-31T18:15:00.000Z");

    process.env.TZ = "America/New_York";
    const view = historyApp();
    await view.enter();
    await answer("list", fullPage(1, cursor(100)));
    view.button("Older").click();
    await answer("list", fullPage(26, cursor(200)));
    const year = new Date().getFullYear();
    const at = (day) => new Date(year, 2, day).toISOString();
    const dates = byClass(view.root, "nami-calendar");
    const [field, dialog] = dates.children;
    const rows = byClass(dialog, "nami-calendar__rows");
    rows.getAnimations = () => [];
    rows.querySelector = (selector) => { assert.equal(selector, "button:enabled:hover"); return null; };
    dialog.showModal = () => { dialog.open = true; field.focus(); };
    dialog.close = () => { dialog.open = false; };
    const title = byClass(dialog, "nami-calendar__header").children[0];
    const cell = (text) => rows.children.find((item) =>
      item.textContent === String(text) && !item.classList.contains("is-outside"));
    const click = (name) => view.button(name).click();
    const apply = () => { click("Apply"); assert.equal(dialog.open, false); };
    assert.equal(field.textContent, "All dates");
    field.click();
    title.click();
    title.click();
    assert.equal(HISTORY_DATE_YEARS, 10);
    assert.deepEqual(rows.children.filter((item) => !item.disabled).map((item) => Number(item.textContent)),
      Array.from({ length: 10 }, (_, i) => year - 9 + i));
    cell(year).click();
    assert.equal(cell("Dec").disabled, false);
    cell("Mar").click();
    cell(8).click();
    assert.equal(view.button("Apply").disabled, true);
    view.button("Range").dispatch("keydown", { key: "ArrowRight" });
    assert.equal(view.button("From").ariaChecked, "true");
    assert.equal(view.button("Range").tabIndex, -1);
    assertSameNode(document.activeElement, view.button("From"), "arrow selects and focuses the mode");
    assert.equal(view.button("Apply").disabled, false);
    assert.deepEqual(sent(), [], "draft does not read");
    apply();
    assert.deepEqual(sent(), [["list", null, null, { since: at(8), until: null }]]);
    assert.equal(view.rows(view.list()).length, 0);
    const pending = take("list");
    field.click();
    assert.equal(view.button("From").ariaChecked, "true", "applied mode restored");
    click("Until");
    apply();
    pending.resolve(listed([summary()]));
    await flush();
    assert.equal(view.rows(view.list()).length, 0, "a superseded range's reply is dropped");
    assert.deepEqual(sent(), [["list", null, null, { since: null, until: at(9) }]]);
    await answer("list", listed([]));
    assert.equal(view.listMessage().textContent, "History holds no runs in the chosen dates.");
    field.click();
    click("Range");
    cell(8).click();
    apply();
    const day = { since: at(8), until: at(9) };
    assert.deepEqual(sent(), [["list", null, null, day]]);
    await answer("list", fullPage(1, cursor(100)));
    view.button("Older").click();
    assert.deepEqual(sent(), [["list", null, cursor(100), day]]);
    await answer("list", fullPage(26, cursor(200)));
    field.click();
    click("Clear");
    dialog.dispatch("cancel");
    field.click();
    apply();
    assert.deepEqual(sent(), [], "cancel and unchanged Apply keep the page");
    assert.equal(view.rows(view.list()).length, 25);
    assert.equal(view.button("Newer").disabled, false);
    view.filter("sync");
    assert.deepEqual(sent(), [["list", "sync", null, day]]);
    await answer("list", listed([]));
    assert.equal(view.listMessage().textContent, "History holds no Sync runs in the chosen dates.");
    field.click();
    cell(10).click();
    cell(5).click();
    apply();
    const span = { since: at(5), until: at(11) };
    assert.deepEqual(sent(), [["list", "sync", null, span]]);
    await answer("list", listed([summary()]));
    await view.open();
    assert.equal(dates.hidden, true);
    await answer("run", found(summary()));
    await answer("items", items(token(1), 0, 3));
    view.button("Back to runs").click();
    assert.equal(dates.hidden, false);
    assert.deepEqual(sent(), []);
    view.nav.go({ page: "task" });
    await view.enter();
    assert.deepEqual(sent(), [["list", "sync", null, span]]);
    await answer("list", listed([]));
    field.click();
    click("Clear");
    assert.deepEqual(sent(), []);
    apply();
    assert.deepEqual(sent(), [["list", "sync", null]]);
    await answer("list", listed([]));
    assert.equal(field.textContent, "All dates");
  },
};

const scenario = process.argv[3];
if (scenario === "--list") {
  console.log(JSON.stringify(Object.keys(cases)));
  process.exit(0);
}
if (scenario === "--reset") {
  const { replies } = JSON.parse(await readFile(process.argv[4], "utf8"));
  const prune = replies.pruned.page.runs.find(run => run.activity_kind === "prune");
  const page = await openedRun(prune, 0);
  assert.match(prune.source_context, /^Removed all 7 remaining details from /);
  assert.deepEqual(page.folders(), [prune.source_context]);
  assert.equal(byClass(page.root, "nami-history__counts").hidden, true);
  assert.equal(page.button("Open in Setup").hidden, true);
  page.button("Back to runs").click();
  assert.deepEqual(page.rows(page.list())[0].children.slice(3).map(cell => cell.textContent),
    ["History", "7 details removed"]);
  for (const run of replies.reset.page.runs) {
    const view = await openedRun(run, 0);
    const role = run.subject_id === "history" ? "History" : "Ledger";
    assert.equal(view.outcome().textContent, run.unfinished ? "No recorded end" : "Reset completed");
    if (run.unfinished) assert.equal(view.holds().textContent, run.unfinished.text);
    assert.deepEqual(view.folders(), [`Reset:${role}`, `Kept at:${run.source_context}`]);
    view.button("Back to runs").click();
    const cells = view.rows(view.list())[0].children;
    assert.deepEqual([cells[1].textContent, cells[3].textContent, cells[4].textContent],
      ["Reset", `${role} reset, kept at ${basename(run.source_context)}`, "1 database"]);
  }
} else {
  assert.ok(Object.hasOwn(cases, scenario), `unknown History scenario: ${scenario}`);
  await cases[scenario]();
}
assert.deepEqual(sent(), [], "every read the scenario caused was answered");
console.log("ok");
