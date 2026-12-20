// The History page (M2-B6) against a bridge whose every History read the
// probe answers: the run list and its filter, Older and Newer, run detail with
// item pages under one watermark (SH-G-9), each reader state, wording through
// the ended-run statement, location display, hostile text and the bound on what
// the page holds. argv: the asset root, then a scenario (or --list).
import assert from "node:assert/strict";
import { assetModules } from "./asset_modules.mjs";
import { FakeElement, installFakeDom } from "./fake_dom.mjs";
import { assertSameNode } from "./fake_dom_assertions.mjs";

installFakeDom();
FakeElement.prototype.click = function click() { if (!this.disabled) this.dispatch("click"); };
// The shared combobox (theme.js) checks its trigger's type and announces a choice by event.
FakeElement.prototype.dispatchEvent = function dispatchEvent(event) { this.dispatch(event.type); };
globalThis.HTMLButtonElement = FakeElement;
globalThis.Event = class Event { constructor(type) { this.type = type; } };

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
    const call = (name) => (...args) => globalThis.historyProbe.call(name, args);
    export const listHistoryRuns = call("list");
    export const readHistoryRun = call("run");
    export const readHistoryItems = call("items");`,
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
    history_holds: "whole", subject_location: null, unfinished: null, ...patch,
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
    run_token: runToken, through_order: through, next_after_order: after + count, has_more: after + count < through,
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
  const page = createHistoryPage((render) => createHistoryCommands({
    nav, render: (value) => { model = value; render(value); },
    openInSetup(entry, report) {
      const answer = deferred();
      setups.push({ entry, report, ...answer });
      return answer.promise;
    },
  }));
  const root = { value: null };
  const view = {
    nav, moves, setups,
    get model() { return model; },
    async enter() {
      nav.go({ page: "history" });
      root.value = page.element;
      page.enter();
      await flush();
      return root.value;
    },
    get root() { return root.value; },
    list: () => byClass(root.value, "nami-history__list"),
    detail: () => byClass(root.value, "nami-history__detail"),
    rows: (part) => allByClass(part, "nami-data-table__row"),
    button: (text) => walk(root.value).find((value) => value.tagName === "BUTTON" && value.textContent === text),
    status: () => byClass(root.value, "nami-history__status"),
    listMessage: () => view.list().children.find((value) => value.classList.contains("nami-history__message")
      && !value.classList.contains("nami-history__range-message")),
    rangeMessage: () => byClass(view.list(), "nami-history__range-message"),
    summaryMessage: () => byClass(byClass(root.value, "nami-history__summary"), "nami-history__message"),
    itemMessage: () => view.detail().children.find((value) => value.classList.contains("nami-history__message")),
    position: () => byClass(root.value, "nami-history__position").textContent,
    notes: () => byClass(root.value, "nami-history__notes").children.map((value) => value.textContent),
    folders: () => byClass(root.value, "nami-history__folders").children.map((value) => value.textContent),
    outcome: () => byClass(root.value, "nami-history__outcome"),
    // Chooses an Activity option ("" is all activity) through the combobox.
    filter(kind) {
      view.filterTrigger().click();
      assert.equal(view.filterTrigger().ariaExpanded, "true", "the Activity list opens");
      walk(root.value).find((value) => value.dataset.value === (kind === "" ? "all" : kind)
        && value.classList.contains("nami-combobox__option")).click();
      assert.equal(view.filterTrigger().ariaExpanded, "false", "a choice closes the Activity list");
    },
    filterTrigger: () => byClass(root.value, "nami-combobox__trigger"),
    byId: (id) => walk(root.value).find((value) => value.id === id) ?? null,
    // A date part's trigger, as "since-year".
    dateTrigger: (part) => view.byId(`history-${part}-trigger`),
    // Chooses a date part's option ("any", "y2026", "m3", "d8") through its combobox.
    date(part, key) {
      view.dateTrigger(part).click();
      assert.equal(view.dateTrigger(part).ariaExpanded, "true", `the ${part} list opens`);
      view.byId(`history-${part}-option-${key}`).click();
      assert.equal(view.dateTrigger(part).ariaExpanded, "false", `a choice closes the ${part} list`);
    },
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

    // Activity is the shared combobox, with its keyboard model.
    const trigger = view.filterTrigger();
    assert.equal(trigger.getAttribute("role"), "combobox");
    assert.deepEqual(allByClass(view.byId("history-filter-options"), "nami-combobox__option").map((option) => option.textContent),
      ["All activity", "Sync", "Inventory scan", "Baseline", "Verification", "Rebaseline", "Purge", "Forget",
        "Restore"]);
    assert.equal(trigger.textContent, "All activity");
    trigger.dispatch("keydown", { key: "ArrowDown" });
    assert.equal(trigger.ariaExpanded, "true", "ArrowDown opens the list");
    trigger.dispatch("keydown", { key: "ArrowDown" });
    trigger.dispatch("keydown", { key: "Enter" });
    assert.equal(trigger.ariaExpanded, "false");
    assert.equal(trigger.textContent, "Sync");
    assert.deepEqual(sent(), [["list", "sync", null]], "Enter chooses the active option");
    await answer("list", listed([]));
    trigger.dispatch("keydown", { key: "ArrowDown" });
    trigger.dispatch("keydown", { key: "ArrowDown" });
    trigger.dispatch("keydown", { key: "Escape" });
    assert.equal(trigger.ariaExpanded, "false", "Escape closes without choosing");
    assert.deepEqual(sent(), []);
    assert.equal(trigger.textContent, "Sync");
    view.filter("");
    await answer("list", listed([]));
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
    assert.deepEqual(sent(), [["items", run.run_token, 32, 100]], "Refresh returns to the page asked for");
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
    assert.deepEqual(sent(), [["run", run.run_token], ["items", run.run_token, 0, null]],
      "returning reads the open run again from a new traversal");
    await answer("run", found(run));
    await answer("items", items(run.run_token, 0, 3));
    assert.equal(view.model.detail.summary, run);

    // A list read dropped by opening a run is read again by Back.
    view.button("Back to runs").click();
    assert.deepEqual(sent(), [["list", "baseline", null]], "Back reads the list place its dropped read left");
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
    assert.deepEqual(sent(), [["run", live.run_token], ["items", live.run_token, 0, null]]);
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 70));
    assert.equal(view.position(), "Items 1–32 of 70");
    assert.equal(view.rows(view.detail()).length, 32);
    assert.deepEqual(view.rows(view.detail())[0].children.map((value) => value.textContent),
      ["1", "folder\\file-1.txt", "Copy", "Completed", ""]);
    assert.deepEqual(["First", "Previous", "Next", "Last"].map((text) => view.button(text).disabled),
      [true, true, false, false]);
    view.button("Next").click();
    assert.deepEqual(sent(), [["items", live.run_token, 32, 70]], "a later page echoes the watermark");
    await answer("items", items(live.run_token, 32, 70));
    view.button("Next").click();
    assert.deepEqual(sent(), [["items", live.run_token, 64, 70]]);
    await answer("items", items(live.run_token, 64, 70));
    assert.equal(view.position(), "Items 65–70 of 70", "the committed prefix under the watermark");
    assert.deepEqual(["Next", "Last"].map((text) => view.button(text).disabled), [true, true]);
    for (const text of ["Next", "Last"]) view.button(text).click();
    await flush();
    await flush();
    assert.deepEqual(sent(), [], "a terminal page ends the traversal: nothing more until the user asks");
    view.button("Previous").click();
    assert.deepEqual(sent(), [["items", live.run_token, 32, 70]]);
    await answer("items", items(live.run_token, 32, 70));
    view.button("First").click();
    await answer("items", items(live.run_token, 0, 70));
    view.button("Last").click();
    assert.deepEqual(sent(), [["items", live.run_token, 64, 70]], "a page by its place: after = page × size");
    await answer("items", items(live.run_token, 64, 70));
    view.button("Refresh").click();
    assert.deepEqual(sent(), [["run", live.run_token], ["items", live.run_token, 0, null]],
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
    assert.deepEqual(sent(), [["items", live.run_token, 64, 100]],
      "the page last asked for (Last, before the empty traversal) is read once it exists");
    await answer("items", items(live.run_token, 64, 100));
    view.button("Last").click();
    await answer("items", unreadable("page", "busy"));
    assert.equal(view.itemMessage().textContent, UNREADABLE.busy);
    await flush();
    assert.deepEqual(sent(), [], "a busy page is not read again by itself");
    view.button("Refresh").click();
    assert.deepEqual(sent(), [["run", live.run_token], ["items", live.run_token, 0, null]], "a fresh traversal");
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 120));
    assert.equal(view.position(), "", "the first page only finds the watermark");
    assert.deepEqual(sent(), [["items", live.run_token, 96, 120]], "the same page under the new watermark");
    await answer("items", items(live.run_token, 96, 120));
    assert.equal(view.position(), "Items 97–120 of 120");
    view.button("Previous").click();
    await answer("items", unreadable("page", "busy"));
    view.button("Refresh").click();
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 50));
    assert.deepEqual(sent(), [["items", live.run_token, 32, 50]], "clamped to the last page");
    await answer("items", items(live.run_token, 32, 50));
    assert.equal(view.position(), "Items 33–50 of 50");
    view.button("First").click();
    await answer("items", items(live.run_token, 0, 50));
    view.button("Refresh").click();
    await answer("run", found(live));
    await answer("items", items(live.run_token, 0, 50));
    assert.deepEqual(sent(), [], "the first page needs no second read");
    assert.equal(view.position(), "Items 1–32 of 50");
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
      assert.deepEqual(sent(), [["run", token(1)], ["items", token(1), 0, null]], `${reason}: a new traversal`);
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
    for (const kind of ["sync", "inventory", "baseline", "verify", "rebaseline", "purge", "forget", "restore"]) {
      const run = summary({ activity_kind: kind, ...(kind === "sync" ? {} : { source_context: null, target_context: null }) });
      assert.deepEqual(historyRunStatement(run).notes, [], `${kind}: a plain success has no notes`);
    }
    assert.equal(historyRunStatement(unfinished()), null);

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

    // Notes come composed from the statement, each sentence once: a failed run
    // whose error is both its sentence and its advice, and created baselines.
    const error = "OSError: disk gone";
    const failed = (kind) => summary({ activity_kind: kind, headline: "failed", filesystem_status: "failed",
      error, ...(kind === "sync" ? {} : { source_context: null, target_context: null }) });
    const expectedFailed = {
      sync: [error], inventory: [error], baseline: [error], verify: [error], rebaseline: [error],
      purge: [error], forget: [error], restore: [error],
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
    for (const [kind, outcome] of [["forget", "removed"], ["forget", "superseded"], ["purge", "unknown"]]) {
      const text = `The verdict on this ${kind}.`;
      view = await openedRun(unfinished({ activity_kind: kind, subject_kind: "location", subject_id: "4242",
        source_context: "E:\\Photos", target_context: null, item_count: 0, succeeded_count: 0,
        subject_location: maintained, unfinished: { outcome, text } }), 0);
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
    const itemNotice = calls.find(({ name }) => name === "items").args[3];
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

  // Open in Setup (M2-B6 O3): offered in run detail for a sync run with both
  // folders only; it hands those folders as their text and when the run
  // started, nothing else, one attempt at a time, and shows what it reports.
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
    view.setups[0].report(cause("task_create_refused"));
    view.setups[0].resolve(false);
    await flush();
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
    // About 360 of them are the date dropdowns' fixed options (O2b).
    assert.equal(walk(view.root).length < 700, true, `the page's elements stay bounded: ${walk(view.root).length}`);
  },

  // The date filter (O2b): whole local days as UTC bounds, since inclusive and
  // until exclusive; a day the calendar lacks and a reversed range are said in
  // the page and send nothing; a change reads again from the first page.
  async dates() {
    const on = (year, month = null, day = null) => ({ year, month, day });
    const any = on(null);
    const reversed = "Since is after Until. Choose a Since date on or before the Until date.";
    // A zone with daylight saving: spring forward is a 23-hour day, fall back 25.
    process.env.TZ = "America/New_York";
    assert.deepEqual(historyDateRange(on(2026, 3, 8), on(2026, 3, 8)), { problem: null,
      range: { since: "2026-03-08T05:00:00.000Z", until: "2026-03-09T04:00:00.000Z" } });
    assert.deepEqual(historyDateRange(on(2026, 11, 1), on(2026, 11, 1)).range,
      { since: "2026-11-01T04:00:00.000Z", until: "2026-11-02T05:00:00.000Z" });
    // A month and a year cover their days; Any is no bound.
    assert.deepEqual(historyDateRange(on(2026, 3), on(2026)).range,
      { since: "2026-03-01T05:00:00.000Z", until: "2027-01-01T05:00:00.000Z" });
    assert.deepEqual(historyDateRange(any, on(2026, 12)).range, { since: null, until: "2027-01-01T05:00:00.000Z" });
    assert.deepEqual(historyDateRange(any, any), { range: { since: null, until: null }, problem: null });
    assert.equal(historyDateRange(on(2028, 2, 29), any).range.since, "2028-02-29T05:00:00.000Z");
    assert.deepEqual(historyDateRange(on(2026, 2, 29), any),
      { range: null, problem: "There is no 2026-02-29. Choose a day from 01 to 28 for Since." });
    assert.equal(historyDateRange(any, on(2026, 4, 31)).problem,
      "There is no 2026-04-31. Choose a day from 01 to 30 for Until.");
    assert.deepEqual(historyDateRange(on(2026, 3, 9), on(2026, 3, 8)), { range: null, problem: reversed });
    assert.equal(historyDateRange(on(2027), on(2026, 12)).problem, reversed, "an empty range is refused too");
    // Where midnight does not exist (Chile springs forward at 24:00) the day starts at 01:00.
    process.env.TZ = "America/Santiago";
    assert.deepEqual(historyDateRange(on(2026, 9, 6), on(2026, 9, 6)).range,
      { since: "2026-09-06T04:00:00.000Z", until: "2026-09-07T03:00:00.000Z" });
    process.env.TZ = "Asia/Kathmandu";
    assert.equal(historyDateRange(on(2026, 1, 1), any).range.since, "2025-12-31T18:15:00.000Z");

    // The page, in the New York zone.
    process.env.TZ = "America/New_York";
    calls.length = 0;
    const view = historyApp();
    await view.enter();
    await answer("list", fullPage(1, cursor(100)));
    const year = new Date().getFullYear();
    const at = (...parts) => new Date(...parts).toISOString();
    const options = (part) => view.byId(`history-${part}-options`).children.map((option) => option.textContent);
    const parts = ["since-year", "since-month", "since-day", "until-year", "until-month", "until-day"];
    const disabled = () => parts.map((part) => view.dateTrigger(part).disabled);
    const twoDigit = (count) => Array.from({ length: count }, (_, index) => String(index + 1).padStart(2, "0"));
    assert.deepEqual(options("since-year"),
      ["Any", ...Array.from({ length: HISTORY_DATE_YEARS }, (_, index) => String(year - index))]);
    assert.deepEqual(options("until-month"), ["Any", ...twoDigit(12)]);
    assert.deepEqual(options("since-day"), ["Any", ...twoDigit(31)]);
    assert.deepEqual(parts.map((part) => view.dateTrigger(part).textContent), Array(6).fill("Any"));
    assert.deepEqual(disabled(), [false, true, true, false, true, true], "a month waits for a year, a day for a month");
    const yearTrigger = view.dateTrigger("since-year");
    assert.equal(yearTrigger.getAttribute("role"), "combobox");
    assert.equal(yearTrigger.getAttribute("aria-labelledby"),
      "history-since-label history-since-year-label history-since-year-value");
    assert.equal(view.byId("history-since-label").textContent, "Since");
    // Each part is captioned where it shows, and named by its bound and caption.
    assert.deepEqual(parts.map((part) => view.byId(`history-${part}-label`)).map((label) =>
      [label.textContent, label.hidden]), Array(2).fill([["Year", false], ["Month", false], ["Day", false]]).flat());

    // A bound starts again from the first page and clears the shown one.
    view.button("Older").click();
    await answer("list", fullPage(26, cursor(200)));
    view.date("since-year", `y${year}`);
    assert.deepEqual(sent(), [["list", null, null, { since: at(year, 0, 1), until: null }]],
      "a year reads from its first day, from the first page");
    assert.equal(view.rows(view.list()).length, 0, "a new range clears the shown page");
    assert.deepEqual(disabled(), [false, false, true, false, true, true]);
    const superseded = take("list");
    view.date("since-month", "m3");
    superseded.resolve(listed([summary({ run_token: token(90) })]));
    await flush();
    assert.equal(view.rows(view.list()).length, 0, "a superseded range's reply is dropped");
    assert.deepEqual(sent(), [["list", null, null, { since: at(year, 2, 1), until: null }]]);
    await answer("list", listed([]));
    assert.equal(view.listMessage().textContent, "History holds no runs in the chosen dates.");
    view.date("since-day", "d8");
    await answer("list", listed([]));
    view.date("until-year", `y${year}`);
    assert.deepEqual(sent(), [["list", null, null, { since: at(year, 2, 8), until: at(year + 1, 0, 1) }]],
      "until runs through the end of its last day");
    await answer("list", listed([]));
    view.date("until-month", "m3");
    await answer("list", listed([]));
    view.date("until-day", "d8");
    const day = { since: at(year, 2, 8), until: at(year, 2, 9) };
    assert.deepEqual(sent(), [["list", null, null, day]], "one day: its midnight to the next");
    await answer("list", fullPage(1, cursor(100)));
    view.button("Older").click();
    assert.deepEqual(sent(), [["list", null, cursor(100), day]], "Older keeps the range");
    await answer("list", fullPage(26, cursor(200)));
    // Choosing the value already chosen is no change: the place stays, nothing is read.
    for (const [part, key] of [["since-year", `y${year}`], ["since-month", "m3"], ["until-day", "d8"]]) {
      view.date(part, key);
      assert.deepEqual(sent(), [], `${part} chosen again reads nothing`);
      assert.equal(view.rows(view.list()).length, 25, `${part} chosen again keeps the page`);
      assert.deepEqual(["Newest", "Newer"].map((text) => view.button(text).disabled), [false, false],
        `${part} chosen again keeps the way back`);
    }
    view.filter("sync");
    assert.deepEqual(sent(), [["list", "sync", null, day]], "a kind keeps the range, from the first page");
    await answer("list", listed([]));
    assert.equal(view.listMessage().textContent, "History holds no Sync runs in the chosen dates.");

    // A range that stops naming a range while its read is pending: the reply is dropped.
    view.date("until-day", "d9");
    const pending = take("list");
    assert.deepEqual(pending.recorded.filter((value) => typeof value !== "function"), ["sync", null, { since: at(year, 2, 8), until: at(year, 2, 10) }]);
    // Since after Until, and a day the calendar lacks: said in the page; nothing is sent.
    view.date("until-month", "m2");
    pending.resolve(fullPage(1, cursor(100)));
    await flush();
    assert.equal(view.rows(view.list()).length, 0, "the pending read's reply is not shown");
    assert.equal(view.model.list.state, "idle");
    assert.deepEqual(sent(), [], "a reversed range sends nothing");
    assert.equal(view.rangeMessage().textContent, reversed);
    assert.equal(view.rangeMessage().hidden, false);
    assert.equal(view.rangeMessage().getAttribute("role"), "status");
    assert.equal(view.listMessage().hidden, true);
    assert.equal(view.rows(view.list()).length, 0);
    assert.deepEqual(["Newest", "Newer", "Older"].map((text) => view.button(text).disabled), [true, true, true]);
    view.date("until-day", "d30");
    const february = new Date(year, 2, 0).getDate();
    assert.equal(view.rangeMessage().textContent,
      `There is no ${year}-02-30. Choose a day from 01 to ${february} for Until.`);
    view.button("Refresh").click();
    view.filter("");
    await flush();
    assert.deepEqual(sent(), [], "neither Refresh nor a kind reads without a range");
    assert.equal(view.model.list.state, "idle");
    view.date("until-month", "m12");
    const december = { since: at(year, 2, 8), until: at(year, 11, 31) };
    assert.deepEqual(sent(), [["list", null, null, december]], "a range again reads from the first page");
    assert.equal(view.rangeMessage().hidden, true);
    await answer("list", listed([]));

    // A year of Any clears its month and day.
    view.date("until-year", "any");
    assert.deepEqual(disabled(), [false, false, false, false, true, true]);
    assert.deepEqual(["until-month", "until-day"].map((part) => view.dateTrigger(part).textContent), ["Any", "Any"]);
    assert.deepEqual(sent(), [["list", null, null, { since: at(year, 2, 8), until: null }]]);
    await answer("list", listed([]));
    view.date("since-month", "any");
    assert.equal(view.dateTrigger("since-day").textContent, "Any", "a month of Any clears its day");
    assert.deepEqual(disabled(), [false, false, true, false, true, true]);
    await answer("list", listed([]));
    view.date("since-year", "any");
    assert.deepEqual(sent(), [["list", null, null]], "no bound at all");
    await answer("list", listed([]));
    assert.equal(view.listMessage().textContent, "History holds no runs yet.");

    // A list taller than its popup keeps the active option in view (laid out
    // here by hand: 32 px options 36 px apart in a 100 px popup).
    const yearPopup = view.byId("history-since-year-options");
    yearPopup.children.forEach((option, index) => Object.assign(option, { offsetTop: index * 36, offsetHeight: 32 }));
    yearPopup.clientHeight = 100;
    yearTrigger.dispatch("keydown", { key: "ArrowDown" });
    for (let count = 0; count < 5; count += 1) yearTrigger.dispatch("keydown", { key: "ArrowDown" });
    assert.equal(yearPopup.scrollTop, 5 * 36 + 32 - 100, "moving down scrolls the active option into view");
    for (let count = 0; count < 5; count += 1) yearTrigger.dispatch("keydown", { key: "ArrowUp" });
    assert.equal(yearPopup.scrollTop, 0, "moving up scrolls back to it");
    yearTrigger.dispatch("keydown", { key: "Escape" });
    assert.deepEqual(sent(), []);

    // Each part is the shared combobox, with its keyboard model.
    yearTrigger.dispatch("keydown", { key: "ArrowDown" });
    assert.equal(yearTrigger.ariaExpanded, "true");
    yearTrigger.dispatch("keydown", { key: "ArrowDown" });
    yearTrigger.dispatch("keydown", { key: "Enter" });
    assert.equal(yearTrigger.textContent, String(year));
    assert.deepEqual(sent(), [["list", null, null, { since: at(year, 0, 1), until: null }]]);
    await answer("list", listed([summary()]));

    // Run detail hides the filters; Back shows them and the listed page unread.
    const dates = byClass(view.root, "nami-history__dates");
    assert.equal(dates.hidden, false);
    await view.open();
    assert.equal(dates.hidden, true, "a run's detail hides the date filter");
    await answer("run", found(summary()));
    await answer("items", items(token(1), 0, 3));
    view.button("Back to runs").click();
    assert.equal(dates.hidden, false);
    assert.deepEqual(sent(), []);
    // The chosen days stay for a later visit, which reads under them.
    view.nav.go({ page: "task" });
    await view.enter();
    assert.deepEqual(sent(), [["list", null, null, { since: at(year, 0, 1), until: null }]]);
    await answer("list", listed([]));
    assert.equal(yearTrigger.textContent, String(year));
  },
};

const scenario = process.argv[3];
if (scenario === "--list") {
  console.log(JSON.stringify(Object.keys(cases)));
  process.exit(0);
}
assert.ok(Object.hasOwn(cases, scenario), `unknown History scenario: ${scenario}`);
await cases[scenario]();
assert.deepEqual(sent(), [], "every read the scenario caused was answered");
console.log("ok");
