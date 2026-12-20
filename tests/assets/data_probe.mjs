// The Data page (M2-B3a) against a bridge whose every call the probe answers:
// the location list and its pages, counts read one location at a time, purge
// and forget from review through one confirmation to what they came to, each
// refusal's next step, the files beside the databases, leaving the page in each
// step, focus and hostile text. argv: the asset root, then a scenario (or --list).
import assert from "node:assert/strict";
import { assetModules } from "./asset_modules.mjs";
import { FakeElement, installFakeDom } from "./fake_dom.mjs";
import { assertSameNode } from "./fake_dom_assertions.mjs";

installFakeDom();
FakeElement.prototype.click = function click() { if (!this.disabled) this.dispatch("click"); };

const calls = [];
globalThis.dataProbe = {
  call(name, args) {
    let resolve, reject;
    const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
    const sent = args.filter((value) => typeof value !== "function");
    calls.push({ name, sent, delay: args.find((value) => typeof value === "function"), resolve, reject });
    return promise;
  },
};
const modules = await assetModules(process.argv[2], {
  "bridge.js": `
    const call = (name) => (...args) => globalThis.dataProbe.call(name, args);
    export const listLocations = call("list");
    export const readLocationCounts = call("counts");
    export const reviewPurge = call("review purge");
    export const commitPurge = call("commit purge");
    export const reviewForget = call("review forget");
    export const commitForget = call("commit forget");
    export const listDatabaseLeftovers = call("files");`,
});
const { createNavigation } = await modules.load("navigation.js");
const { createDataCommands } = await modules.load("data_commands.js");
const { createDataPage, DATA_CONFIRMATIONS, placeParts } = await modules.load("data.js");

const flush = async () => { for (let count = 0; count < 20; count += 1) await Promise.resolve(); };
const walk = (root) => [root, ...root.children.flatMap(walk)];
const byClass = (root, name) => walk(root).find((value) => value.classList.contains(name)) ?? null;
const sent = () => calls.map((call) => [call.name, ...call.sent]);

function take(name) {
  const index = calls.findIndex((item) => item.name === name);
  assert.notEqual(index, -1, `expected ${name}, saw ${JSON.stringify(sent())}`);
  return calls.splice(index, 1)[0];
}
async function answer(name, value) {
  const call = take(name);
  call.resolve(value);
  await flush();
  return call.sent;
}
async function fail(name) {
  take(name).reject(new Error("synthetic transport failure"));
  await flush();
}

const TOKEN = "a".repeat(32);
const located = (id, text = `E:\\Folder ${id}`, patch = {}) => ({
  location_id: String(id), text, volume_label: "Archive", volume_serial: "5E36F328",
  last_recorded_at: "2026-12-01T10:00:00Z", ...patch,
});
const listed = (locations, next = null) => ({ state: "listed", reason: null, page: { locations, next_after: next } });
const fullPage = (first, next) => listed(Array.from({ length: 32 }, (_, index) => located(first + index)), next);
const counted = (patch = {}) => ({ state: "counted", reason: null, counts: {
  rows: 1200, verified: 1000, unverified: 150, modified: 30, mismatched: 20, missing: 4, acknowledged: 7, mappings: 2, ...patch,
} });
const GONE = { state: "gone", reason: null, counts: null };
const purgeReview = (patch = {}) => ({ state: "reviewed", reason: null, review: {
  text: "E:\\Folder 1", rows: 7, correspondence_pairs: 3, paired_warning: null, history_problem: null, token: TOKEN, ...patch,
} });
const forgetReview = (patch = {}) => ({ state: "reviewed", reason: null, review: {
  text: "E:\\Folder 1", rows: 1200, mappings: 2, removed_mappings: 1, correspondence_pairs: 900, run_rows: 5,
  history_problem: null, token: TOKEN, ...patch,
} });
const DIRECTION = "Do exactly this before the next run.";
const done = (rows, history = "recorded") => ({ state: "done", refusal: null, task_ids: [], other_tasks: 0,
  result: { rows, history, history_direction: history === "recorded" ? null : DIRECTION } });
const refused = (refusal, patch = {}) => ({ state: "refused", refusal, task_ids: [], other_tasks: 0, result: null, ...patch });
const database = (role, patch = {}) => ({ role, state: "listed", folder: "C:\\Data", temporary_count: 0, temporaries: [],
  update_backup_count: 0, update_backups: [], ...patch });
const NO_FILES = { databases: [database("ledger"), database("history")] };
const TASKS = { ["task-" + "1".repeat(32)]: "Photos", ["task-" + "2".repeat(32)]: "Music",
  ["task-" + "3".repeat(32)]: "Video", ["task-" + "4".repeat(32)]: "Books" };

// A Data page as app.js composes it: navigation, the owner, the view and the
// two dialogs, each recording what it was asked to show.
function dataApp() {
  const nav = createNavigation(() => {});
  let model = null;
  const dialogs = [];
  const confirmations = Object.fromEntries(Object.entries(DATA_CONFIRMATIONS).map(([kind, presentation]) => [kind, {
    show(request) {
      assert.ok(request.destructiveOperationCount >= (presentation.least ?? 1), "the dialog admits the count");
      dialogs.push({ kind, ...request, count: presentation.count(request.destructiveOperationCount, request.countDetail) });
    },
  }]));
  const page = createDataPage((render, confirm) => createDataCommands({
    nav, confirm, taskName: (id) => TASKS[id] ?? null,
    render: (value) => { model = value; render(value); },
  }), confirmations);
  let root = null;
  const view = {
    nav, dialogs,
    get model() { return model; },
    get root() { return root; },
    async enter() {
      nav.go({ page: "data" });
      root = page.element;
      page.enter();
      await flush();
    },
    leave: () => nav.go({ page: "task" }),
    rows: () => walk(root).filter((value) => value.classList.contains("nami-data-table__row")),
    cells: (index = 0) => view.rows()[index].children.map((value) => value.textContent),
    select(index = 0) { view.rows()[index].dispatch("click"); },
    button: (text) => walk(root).find((value) => value.tagName === "BUTTON" && value.textContent === text),
    notice: () => {
      const value = byClass(root, "nami-data__notice");
      return value.hidden ? null : [value.dataset.tone, value.textContent];
    },
    message: () => {
      const value = byClass(byClass(root, "nami-data__list"), "nami-history__message");
      return value.hidden ? null : value.textContent;
    },
    place: () => byClass(root, "nami-data__place").textContent,
    facts: () => byClass(root, "nami-data__facts").textContent,
    hint: () => byClass(root, "nami-data__hint").textContent,
    counts: () => {
      const value = byClass(root, "nami-data__counts");
      return value.hidden ? null : Object.fromEntries(value.children.map((pair) =>
        [pair.children[0].textContent, pair.children[1].textContent]));
    },
    files: () => {
      const message = byClass(root, "nami-data__files-message");
      return [...(message.hidden ? [] : [message.textContent]),
        ...byClass(root, "nami-data__file-groups").children.map((value) => value.tagName === "UL"
          ? value.children.map((item) => item.textContent) : value.textContent)];
    },
    offered: () => ["Purge…", "Forget…"].map((text) => !view.button(text).disabled),
  };
  return view;
}

// One listed, counted and selected location, with nothing left to answer.
async function onePage(locations = [located(1)], counts = counted()) {
  calls.length = 0;
  const view = dataApp();
  await view.enter();
  await answer("list", listed(locations));
  for (let index = 0; index < locations.length; index += 1) await answer("counts", counts);
  await answer("files", NO_FILES);
  assert.deepEqual(sent(), []);
  view.select(0);
  await flush();
  return view;
}

// Reviews, confirms and answers one purge or forget of the selected location.
async function run(view, kind, review, reply) {
  view.button(kind === "purge" ? "Purge…" : "Forget…").click();
  assert.deepEqual(await answer(`review ${kind}`, review), ["1"]);
  const dialog = view.dialogs.at(-1);
  dialog.onConfirm();
  await flush();
  if (reply === null) await fail(`commit ${kind}`);
  else assert.deepEqual(await answer(`commit ${kind}`, reply), ["1", TOKEN], "the commit carries the review's token");
  return dialog;
}

const cases = {
  // The list and its pages by the reader's own cursor, then counts: one read at
  // a time, none for a page already left.
  async list() {
    calls.length = 0;
    const view = dataApp();
    await view.enter();
    assert.deepEqual(sent(), [["list", null], ["files"]], "entry reads the first page and the files, no counts");
    assert.equal(view.message(), null);
    await answer("files", NO_FILES);
    await answer("list", fullPage(1, "32"));
    assert.equal(view.rows().length, 32);
    assert.deepEqual(sent(), [["counts", "1"]], "one location is counted at a time");
    assert.deepEqual(view.cells(), ["E:\\Folder 1", "Archive", "2026-12-01 10:00", "…", "…", "…"]);
    assert.equal(view.place(), "No location selected");
    assert.deepEqual(view.offered(), [false, false]);
    await answer("counts", counted());
    assert.deepEqual(view.cells().slice(3), ["1,200", "4", "7"]);
    assert.deepEqual(sent(), [["counts", "2"]]);
    // The selected location is counted before the ones above it.
    view.select(20);
    assert.equal(view.place(), "E:\\Folder 21");
    assert.equal(view.counts().Rows, "…");
    await answer("counts", counted());
    assert.deepEqual(sent(), [["counts", "21"]]);
    await answer("counts", counted({ mappings: 0 }));
    assert.deepEqual(view.counts(), { Rows: "1,200", Verified: "1,000", Unverified: "150", Modified: "30", Mismatch: "20",
      Missing: "4", Acknowledged: "7", "Sync pairings": "0" });
    assert.equal(view.facts(), "Volume Archive (5E36F328) · Last recorded 2026-12-01 10:00");
    assert.deepEqual(view.offered(), [true, true]);
    const left = take("counts");
    assert.deepEqual([view.button("Previous").disabled, view.button("Next").disabled], [true, false]);
    view.button("Next").click();
    view.button("Next").click();
    assert.deepEqual(sent(), [["list", "32"]], "one page at a time, by the reader's cursor");
    left.resolve(counted());
    await flush();
    assert.deepEqual(sent(), [["list", "32"]], "a page left is counted no further");
    await answer("list", listed([located(33, "F:\\Last", { volume_label: null })]));
    assert.deepEqual(view.cells(), ["F:\\Last", "5E36F328", "2026-12-01 10:00", "…", "…", "…"]);
    assert.equal(view.place(), "No location selected", "a selection never moves to another location");
    assert.equal(view.button("Next").disabled, true);
    await answer("counts", counted());
    view.button("Previous").click();
    assert.deepEqual(sent(), [["list", null]]);
    await answer("list", listed([]));
    assert.equal(view.message(), "The ledger holds no locations. An inventory or a sync records the folders it uses.");
    assert.deepEqual(sent(), [], "nothing polls");
  },

  // Refresh, a page move and leaving each drop an older reply.
  async stale() {
    calls.length = 0;
    const view = dataApp();
    await view.enter();
    const first = take("list");
    const files = take("files");
    view.button("Refresh").click();
    first.resolve(listed([located(9)]));
    files.resolve({ databases: [database("ledger", { state: "unavailable" }), database("history")] });
    await flush();
    assert.equal(view.rows().length, 0, "a superseded location list reply is dropped");
    assert.deepEqual(view.files(), ["Looking…"], "a superseded file listing is dropped");
    await answer("list", listed([located(1), located(2)], "2"));
    const counts = take("counts");
    // The files still being read belong to the page, so a page move reads them again.
    view.button("Next").click();
    assert.deepEqual(sent().map(([name]) => name), ["files", "list", "files"]);
    take("files").resolve(NO_FILES);
    await answer("list", listed([located(3)]));
    counts.resolve(counted());
    await flush();
    assert.equal(view.model.list.rows[0].state, "reading");
    await answer("files", NO_FILES);
    view.leave();
    await answer("counts", counted());
    assert.equal(view.model.list.rows[0].state, "reading", "a reply for a page left is dropped");
    await view.enter();
    assert.deepEqual(sent(), [["list", null], ["files"]], "returning reads the first page afresh");
  },

  // Each way the ledger may not answer, and a location that is gone.
  async states() {
    calls.length = 0;
    const view = dataApp();
    await view.enter();
    await answer("files", NO_FILES);
    const list = take("list");
    list.delay();
    assert.equal(view.message(), "Still reading the ledger…");
    list.resolve({ state: "unreadable", reason: "busy", page: null });
    await flush();
    assert.equal(view.message(), "The ledger is in use by another writer or maintenance. Wait a moment, then select Refresh.");
    for (const [reason, words] of [["damaged", "The ledger could not be read. Its records look damaged. Keep its files: restoring a backup made before the damage can bring it back."], ["admission-refused", "needs attention before it can be read. Close NamiSync and start it again the same way"],
      ["unavailable", "Check access to the NamiSync data folder"]]) {
      view.button("Refresh").click();
      await answer("files", NO_FILES);
      await answer("list", { state: "unreadable", reason, page: null });
      assert.ok(view.message().includes(words), view.message());
    }
    view.button("Refresh").click();
    await answer("files", NO_FILES);
    await fail("list");
    assert.equal(view.message(), "The ledger could not be read. Select Refresh to try again.");
    view.button("Refresh").click();
    await answer("files", NO_FILES);
    await answer("list", listed([located(1), located(2), located(3), located(4)]));
    assert.equal(view.message(), null);
    view.select(0);
    await answer("counts", GONE);
    // A gone location is never shown as a place, and nothing acts on it.
    assert.equal(view.cells()[0], "Gone (was E:\\Folder 1)");
    assert.deepEqual(view.cells().slice(3), ["-", "-", "-"]);
    assert.equal(view.place(), "Gone (was E:\\Folder 1)");
    assert.equal(view.facts(), "The ledger no longer holds this location. Select Refresh to read the locations again.");
    assert.equal(view.counts(), null);
    assert.deepEqual(view.offered(), [false, false]);
    view.select(1);
    await answer("counts", { state: "unreadable", reason: "busy", counts: null });
    assert.ok(view.facts().startsWith("The ledger is in use"), view.facts());
    assert.deepEqual(view.offered(), [true, true], "a location not counted can still be reviewed");
    // One failed count stops no other.
    await fail("counts");
    await answer("counts", counted({ acknowledged: 0 }));
    view.select(3);
    assert.deepEqual(view.offered(), [false, true], "nothing acknowledged leaves nothing to purge");
    assert.equal(view.hint(), "Nothing to purge: no acknowledged missing files here. Acknowledge missing files in Inventory first.");
    assert.deepEqual(sent(), []);
  },

  // Review, one counted confirmation with every warning inside it, commit with
  // the review's token, then what it came to.
  async purge() {
    const view = await onePage([located(1), located(2)]);
    view.button("Purge…").click();
    assert.deepEqual(sent(), [["review purge", "1"]]);
    assert.deepEqual(view.notice(), ["running", "Reviewing E:\\Folder 1…"]);
    calls[0].delay();
    assert.deepEqual(view.notice(), ["running",
      "Reviewing E:\\Folder 1… Still counting; a large location can take several seconds."]);
    assert.equal(view.button("Purge…").ariaDisabled, "true");
    assert.deepEqual(view.offered(), [true, false], "one purge or forget at a time");
    view.button("Purge…").click();
    assert.equal(calls.length, 1, "the running action starts nothing more");
    // Another location can be looked at; the action stays on the reviewed one.
    view.select(1);
    await answer("review purge", purgeReview({ paired_warning: "3 rows have a pair.", history_problem: "its files look damaged" }));
    assert.equal(view.dialogs.length, 1);
    const [dialog] = view.dialogs;
    assert.equal(dialog.kind, "purge");
    assert.equal(dialog.subject, "E:\\Folder 1", "the dialog names the reviewed location");
    assert.equal(dialog.count, "7 acknowledged-missing rows · 3 file pairs");
    assert.deepEqual(dialog.notes, ["3 rows have a pair.",
      "History cannot record this purge now (its files look damaged). It still proceeds if you confirm, and History will not list it."]);
    assert.deepEqual(sent(), [], "nothing is committed before the confirmation");
    dialog.onConfirm();
    assert.deepEqual(sent(), [["commit purge", "1", TOKEN]], "the commit is of the reviewed location, not the selected one");
    assert.deepEqual(view.notice(), ["running", "Purging E:\\Folder 1…"]);
    calls[0].delay();
    assert.ok(view.notice()[1].endsWith("Still working; a large location can take several seconds."));
    await answer("commit purge", done(7));
    assert.deepEqual(view.notice(), ["done", "Purged 7 rows from E:\\Folder 1. History lists the run."]);
    assert.deepEqual(sent(), [["counts", "1"]], "the purged location is counted again");
    await answer("counts", counted({ rows: 1193, unverified: 143, acknowledged: 0 }));
    assert.deepEqual(view.cells().slice(3), ["1,193", "4", "0"]);

    // Cancel deletes nothing and leaves the action where it was.
    view.select(1);
    view.button("Purge…").click();
    await answer("review purge", purgeReview({ text: "E:\\Folder 2", rows: 1, correspondence_pairs: 1 }));
    assert.equal(view.dialogs[1].count, "1 acknowledged-missing row · 1 file pair");
    assert.deepEqual(view.dialogs[1].notes, []);
    assert.equal(view.notice()[1], "Confirm Purge in the dialog.");
    view.dialogs[1].onCancel();
    assert.equal(view.notice(), null);
    assert.deepEqual(sent(), []);
    assert.deepEqual(view.offered(), [true, true]);

    // Nothing left to purge since the counts asks nothing.
    view.button("Purge…").click();
    await answer("review purge", purgeReview({ text: "E:\\Folder 2", rows: 0, correspondence_pairs: 0 }));
    assert.equal(view.dialogs.length, 2);
    assert.deepEqual(view.notice(), ["done",
      "Nothing to purge in E:\\Folder 2: Inventory shows no acknowledged-missing row there."]);
    assert.deepEqual(sent(), [["counts", "2"]]);
  },

  async forget() {
    const view = await onePage();
    const dialog = await run(view, "forget", forgetReview(), done(1200));
    assert.equal(dialog.count, "1,200 inventory rows · 2 sync pairings · 1 removed pairing · 900 file pairs");
    assert.deepEqual(dialog.notes, ["5 recorded runs keep their other side, with this location cleared."]);
    assert.deepEqual(view.notice(), ["done", "Forgot E:\\Folder 1 (1,200 rows). History lists the run."]);
    assert.deepEqual(sent(), [["list", null]], "the list is read again without it");
    await answer("list", listed([]));
    assert.equal(view.rows().length, 0);
    assert.equal(view.place(), "No location selected");
    assert.ok(view.notice()[1].startsWith("Forgot"), "the result stays until the next action or visit");

    // A location with no rows can be forgotten too.
    const empty = await onePage([located(1)], counted({ rows: 0, verified: 0, unverified: 0, modified: 0, mismatched: 0,
      missing: 0, acknowledged: 0, mappings: 0 }));
    const bare = await run(empty, "forget", forgetReview({ rows: 0, mappings: 0, removed_mappings: 0,
      correspondence_pairs: 0, run_rows: 0 }), done(0));
    assert.equal(bare.count, "0 inventory rows · 0 sync pairings · 0 file pairs");
    assert.deepEqual(bare.notes, []);

    // Forgetting a later page's only location shows the page before it.
    calls.length = 0;
    const paged = dataApp();
    await paged.enter();
    await answer("files", NO_FILES);
    await answer("list", listed([located(8)], "8"));
    await answer("counts", counted());
    paged.button("Next").click();
    await answer("list", listed([located(1)]));
    await answer("counts", counted());
    paged.select(0);
    await run(paged, "forget", forgetReview(), done(1200));
    await answer("list", listed([]));
    assert.deepEqual(sent(), [["list", null]]);
    await answer("list", listed([located(8)]));
    assert.equal(paged.cells()[0], "E:\\Folder 8");
  },

  // Every refusal says what to do next and that nothing was deleted; a result
  // that stands without its History record says both.
  async outcomes() {
    const [one, two, three, four] = Object.keys(TASKS);
    const expected = [
      ["purge", refused("changed"), "Its records changed after the review. Select Purge again to review what it holds now."],
      ["forget", refused("ledger-in-use"), "Other NamiSync work is using the ledger, in this or another window or command: a "
        + "sync, inventory or integrity check that is queued, running or paused, or a purge, forget, check, backup or "
        + "restore. Let it finish, or cancel it, then forget again."],
      ["forget", refused("tasks", { task_ids: [one] }), "1 open task uses it: “Photos”. Close it, then forget again."],
      ["purge", refused("tasks", { task_ids: [one, two, three, four], other_tasks: 2 }),
        "4 open tasks use it: “Photos”, “Music”, “Video” and 1 more. Close them, then purge again. "
        + "2 other plans or scans in this window may use it. Let the work finish, close or discard it."],
      ["forget", refused("tasks", { task_ids: ["task-" + "9".repeat(32)] }),
        "1 open task uses it: “a task”. Close it, then forget again."],
    ];
    for (const [kind, reply, sentence] of expected) {
      const view = await onePage();
      await run(view, kind, kind === "purge" ? purgeReview() : forgetReview(), reply);
      const name = kind === "purge" ? "Purge" : "Forget";
      assert.deepEqual(view.notice(), ["refused", `${name} did not run on E:\\Folder 1. ${sentence} Nothing was deleted.`]);
      assert.deepEqual(view.offered(), [true, true], "the action can be tried again");
    }
    const gone = await onePage();
    await run(gone, "purge", purgeReview(), refused("unknown-location"));
    assert.ok(gone.notice()[1].includes("no longer holds this location"));
    assert.deepEqual(sent(), [["list", null]]);

    for (const [history, words] of [["partial", "the History record is partial"], ["not-recorded", "History did not record it"]]) {
      const view = await onePage();
      await run(view, "purge", purgeReview(), done(7, history));
      assert.deepEqual(view.notice(), ["attention", `Purged 7 rows from E:\\Folder 1; ${words}. The purge stands. `
        + DIRECTION]);
    }
    // An unanswered commit may have deleted everything it counted: look again.
    const lost = await onePage();
    await run(lost, "purge", purgeReview(), null);
    assert.equal(lost.notice()[0], "refused");
    assert.ok(lost.notice()[1].startsWith("Purge of E:\\Folder 1 could not be confirmed."));
    assert.ok(!lost.notice()[1].includes("Nothing was deleted"));
    assert.deepEqual(sent(), [["list", null]]);

    // A review that cannot be read, or that names another place, asks nothing.
    const busy = await onePage();
    busy.button("Forget…").click();
    await answer("review forget", { state: "unreadable", reason: "busy", review: null });
    assert.ok(busy.notice()[1].includes("The ledger is in use by another writer or maintenance."));
    busy.button("Forget…").click();
    await fail("review forget");
    assert.ok(busy.notice()[1].includes("could not be read. Select Refresh to try again."));
    busy.button("Forget…").click();
    await answer("review forget", { state: "gone", reason: null, review: null });
    assert.ok(busy.notice()[1].includes("no longer holds this location"));
    assert.deepEqual([busy.dialogs.length, sent()], [0, [["list", null]]]);
    const moved = await onePage();
    moved.button("Forget…").click();
    await answer("review forget", forgetReview({ text: "F:\\Another ledger's folder" }));
    assert.equal(moved.dialogs.length, 0, "a review of another place is never confirmed");
    assert.ok(moved.notice()[1].includes("The ledger now names another place for it"));
    assert.deepEqual(sent(), [["list", null]]);
  },

  // Leaving drops a review; a commit runs on and its result waits for return.
  async leave() {
    const view = await onePage();
    const entered = async () => {
      await view.enter();
      await answer("files", NO_FILES);
      await answer("list", listed([located(1)]));
      await answer("counts", counted());
      view.select(0);
    };
    view.button("Purge…").click();
    view.leave();
    await answer("review purge", purgeReview());
    assert.equal(view.dialogs.length, 0, "a review of a page left asks nothing");
    await entered();
    assert.equal(view.notice(), null);
    // Left and shown again while the review runs: still dropped.
    view.button("Purge…").click();
    const review = take("review purge");
    view.leave();
    await entered();
    review.resolve(purgeReview());
    await flush();
    assert.deepEqual([view.dialogs.length, view.notice()], [0, null]);
    view.button("Purge…").click();
    await answer("review purge", purgeReview());
    view.dialogs[0].onConfirm();
    view.leave();
    await answer("commit purge", done(7));
    assert.deepEqual(sent(), [], "a page left reads nothing");
    await entered();
    assert.equal(view.notice()[1], "Purged 7 rows from E:\\Folder 1. History lists the run.");
    // Still running on return: the page shows it, then its result.
    view.button("Forget…").click();
    await answer("review forget", forgetReview());
    view.dialogs[1].onConfirm();
    view.leave();
    await view.enter();
    assert.deepEqual(view.notice(), ["running", "Forgetting E:\\Folder 1…"]);
    await answer("commit forget", done(1200));
    assert.ok(view.notice()[1].startsWith("Forgot"));
    view.leave();
    await view.enter();
    assert.equal(view.notice(), null, "a result seen is not shown on the next visit");
  },

  // A count asked for before a purge or forget ended may hold what was there
  // before it: whatever it ended with, the location is counted once more.
  async recount() {
    const fresh = counted({ rows: 1193, unverified: 143, acknowledged: 0 });
    for (const reply of [done(7), refused("changed"), refused("tasks", { other_tasks: 1 }), refused("ledger-in-use")]) {
      const view = await onePage();
      view.button("Refresh").click();
      await answer("list", listed([located(1)]));
      await answer("files", NO_FILES);
      const before = take("counts");
      await run(view, "purge", purgeReview(), reply);
      assert.deepEqual(sent(), [], "one count at a time");
      before.resolve(counted());
      await flush();
      assert.deepEqual(sent(), [["counts", "1"]], "the location is counted again");
      assert.equal(view.counts().Acknowledged, "…", "the older count never shows");
      await answer("counts", fresh);
      assert.deepEqual([view.counts().Rows, view.counts().Acknowledged], ["1,193", "0"]);
      assert.deepEqual(view.offered(), [false, true]);
      assert.deepEqual(sent(), []);
    }
  },

  // Left while the commit runs: the count read on return is as old.
  async recount_on_return() {
    const view = await onePage();
    view.button("Purge…").click();
    await answer("review purge", purgeReview());
    view.dialogs[0].onConfirm();
    view.leave();
    await view.enter();
    await answer("files", NO_FILES);
    await answer("list", listed([located(1)]));
    view.select(0);
    const before = take("counts");
    await answer("commit purge", done(7));
    before.resolve(counted());
    await flush();
    assert.deepEqual([sent(), view.counts().Acknowledged], [[["counts", "1"]], "…"]);
    await answer("counts", counted({ rows: 1193, unverified: 143, acknowledged: 0 }));
    assert.equal(view.counts().Acknowledged, "0");
  },

  // Folders under one parent differ only at the end of their path, so that end
  // is its own element, which the narrow column shortens last (app.css).
  async paths() {
    const base = "C:\\Users\\me\\Pictures\\Archive of every year\\";
    const view = await onePage([located(1, `${base}2024\\Photos`), located(2, `${base}2025\\Photos`), located(3, "E:\\")]);
    const shown = (index) => ["lead", "parent", "leaf"].map((part) => byClass(view.rows()[index], `nami-data__path-${part}`).textContent);
    assert.deepEqual(shown(0), [base.slice(0, -1), "\\2024", "\\Photos"]);
    assert.deepEqual(shown(1), [base.slice(0, -1), "\\2025", "\\Photos"]);
    const select = byClass(view.rows()[0], "nami-history__open");
    assert.equal(select.title, `${base}2024\\Photos`, "the tooltip keeps the whole path");
    assert.equal(select.ariaLabel, `${base}2024\\Photos, volume Archive (5E36F328)`);
    for (const text of [`${base}2024\\Photos`, "E:\\", "E:\\Photos", "E:\\A\\B", "\\\\server\\share\\x", "Users\\me on volume 5E36F328",
      "the root of volume 5E36F328", "Gone (was E:\\A\\B)", "\\", ""]) {
      assert.equal(placeParts(text).join(""), text, "nothing of the path is lost or added");
    }
    assert.deepEqual(placeParts("E:\\Photos"), ["", "E:", "\\Photos"]);
  },

  async files() {
    const view = await onePage();
    assert.deepEqual(view.files(), ["No leftover temporary files or update backups."]);
    view.button("Refresh").click();
    const files = take("files");
    files.delay();
    assert.deepEqual(view.files(), ["Still looking…"]);
    files.resolve({ databases: [
      database("ledger", {
        temporary_count: 2, temporaries: [{ name: "ledger.db.migration-0123456789abcdef.tmp", kind: "migration", size: 2048 },
          { name: "ledger.db.backup-0123456789abcdef.tmp", kind: "backup", size: 0 }],
        update_backup_count: 300, update_backups: [{ name: "ledger.db.backup-v5-20261219T010203456789Z", version: 5,
          at: "2026-12-19T01:02:03.456789Z", size: 4096 }],
      }),
      database("history", { state: "maintenance-active", folder: "D:\\History" }),
    ] });
    await flush();
    const [leftText, left, keptText, kept, historyText, ...rest] = view.files();
    assert.equal(leftText, "Ledger: 2 files left by interrupted NamiSync operations and never used, in C:\\Data. "
      + "Delete them to reclaim the space; nothing will use them.");
    assert.deepEqual(left, ["ledger.db.migration-0123456789abcdef.tmp (2.00 KiB)", "ledger.db.backup-0123456789abcdef.tmp (0 B)"]);
    // Update backups are information only.
    assert.equal(keptText, "Ledger: kept from updates, never removed automatically, in C:\\Data.");
    assert.deepEqual(kept, ["ledger.db.backup-v5-20261219T010203456789Z (version 5, 2026-12-19 01:02, 4.00 KiB)", "299 more not shown"]);
    assert.equal(historyText, "History: another NamiSync operation is working on this database, so its files were not "
      + "listed. Select Refresh when it ends.");
    assert.deepEqual(rest, []);
    view.button("Refresh").click();
    await answer("files", { databases: [database("ledger", { temporary_count: 1,
      temporaries: [{ name: "ledger.db.create-0123456789abcdef.tmp", kind: "create", size: 1 }] }), database("history")] });
    assert.equal(view.files()[0], "Ledger: 1 file left by an interrupted NamiSync operation and never used, in C:\\Data. "
      + "Delete it to reclaim the space; nothing will use it.");
    view.button("Refresh").click();
    await answer("files", { databases: [database("ledger"), database("history", { state: "unavailable", folder: "D:\\History" })] });
    assert.deepEqual(view.files(), ["History: the files could not be listed. Check access to D:\\History, then select Refresh."]);
    view.button("Refresh").click();
    await fail("files");
    assert.deepEqual(view.files(), ["The files beside the databases could not be listed. Select Refresh to try again."]);
  },

  // Focus never falls to nothing: after a dialog it returns to the action, or
  // past a location that is gone to the next control.
  async focus() {
    const view = await onePage([located(1), located(2)]);
    const purge = view.button("Purge…");
    purge.focus();
    purge.click();
    await answer("review purge", purgeReview());
    assertSameNode(document.activeElement, purge, "the running action keeps focus");
    assertSameNode(view.dialogs[0].returnFocus(), purge, "cancel returns to the action");
    view.dialogs[0].onConfirm();
    await answer("commit purge", done(7));
    await answer("counts", counted({ acknowledged: 0 }));
    const rowButton = (index) => byClass(view.rows()[index], "nami-history__open");
    assertSameNode(document.activeElement, rowButton(0), "a purge with nothing left offered moves focus to its row");
    const forget = view.button("Forget…");
    forget.focus();
    const dialog = await run(view, "forget", forgetReview(), done(1200));
    await answer("list", listed([located(2)]));
    await answer("counts", counted());
    assertSameNode(document.activeElement, rowButton(0), "focus goes to the first row left");
    assertSameNode(dialog.returnFocus(), rowButton(0));
    view.button("Refresh").focus();
    view.button("Refresh").click();
    await answer("list", listed([]));
    assertSameNode(document.activeElement, view.button("Refresh"));
  },

  async hostile() {
    const name = "E:\\<img src=x onerror=alert(1)>\u202etxt.exe";
    const view = await onePage([located(1, name, { volume_label: "<b>\u202e</b>" })]);
    view.button("Forget…").click();
    await answer("review forget", forgetReview({ text: name }));
    assert.equal(view.dialogs[0].subject, name, "the dialog renders the subject as filesystem text itself");
    assert.ok(!walk(view.root).some((value) => ["IMG", "B"].includes(value.tagName)), "text never becomes markup");
    assert.ok(!view.root.textContent.includes("\u202e"), "a bidirectional control is shown visibly, never applied");
    for (const value of walk(view.root)) {
      for (const label of [value.title, value.ariaLabel]) assert.ok(!(label ?? "").includes("\u202e"), label);
    }
  },
};

if (process.argv[3] === "--list") process.stdout.write(JSON.stringify(Object.keys(cases)));
else {
  assert.ok(Object.hasOwn(cases, process.argv[3]), "unknown scenario");
  await cases[process.argv[3]]();
  process.stdout.write("ok\n");
}
