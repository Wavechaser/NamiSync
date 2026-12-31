// The Data page (M2-B3a) against a bridge whose every call the probe answers:
// the location list and its pages, counts read one location at a time, purge
// and forget from review through one confirmation to what they came to, each
// refusal's next step, the two databases with their check, backup and restore
// (M2-B3b), leaving the page in each step, focus and hostile text. argv: the asset root, then a scenario (or --list).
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
    export const listLocations = (after, instance, delay, query) =>
      call("list")(after, ...(instance !== null ? [instance] : []), delay, ...(query ? [query] : []));
    export const readLocationCounts = call("counts");
    export const MAX_KEEP_DAYS = 18250;
    export const readPruneDays = async () => globalThis.dataProbe.days ?? { all_details_days: 30, changes_days: 365 };
    export const readPruneStatus = async () => globalThis.dataProbe.status ?? {auto_prune: false};
    export const onTaskSettled = callback => { globalThis.dataProbe.settled = callback; };
    export const savePruneDays = call("save");
    export const reviewPrune = call("review prune");
    export const commitPrune = (token, delay, enable) => call("commit prune")(token, delay, ...(enable ? [enable] : []));
    export const reviewPurge = call("review purge");
    export const commitPurge = call("commit purge");
    export const reviewForget = call("review forget");
    export const commitForget = call("commit forget");
    export const listDatabaseLeftovers = call("files");
    export const checkDatabases = call("check");
    export const backUpDatabases = call("backup");
    export const reviewRestore = call("review restore");
    export const deleteDatabaseFile = call("delete");
    export const restoreDatabase = call("restore");`,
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
const INSTANCE = "b".repeat(32);
const listed = (locations, next = null, ledger_instance = INSTANCE) =>
  ({ state: "listed", reason: null, page: { locations, next_after: next, ledger_instance } });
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
const database = (role, patch = {}) => ({ role, state: "listed", folder: "C:\\Data", name: `${role}.db`,
  current: patch.state ? null : { size: "4096", mtime_ns: "1767225600000000000", wal_size: "2048" },
  temporary_count: 0, temporaries: [], backup_count: patch.backups?.length ?? 0, backups: [], ...patch });
const backupOf = (role, day, patch = {}) => ({ name: `${role}.db.backup-202612${day}T010203456789Z`, version: null,
  at: `2026-12-${day}T01:02:03.456789Z`, size: 4096, ...patch });
const BACKUPS = { databases: [
  database("ledger", { backups: [backupOf("ledger", "19"), backupOf("ledger", "18", { deletion: "a".repeat(32) })] }),
  database("history", { backups: [backupOf("history", "19")] }),
] };
const OLDEST = BACKUPS.databases[0].backups[1];
const line = (text) => ({ command: false, text });
const command = (text) => ({ command: true, text });
const CHECKED = (ledger = "ok", history = "ok", guidance = [line("Do this."), command("& 'C:\\N\\namisync.exe' check")]) => ({
  state: "checked", databases: [["ledger", ledger], ["history", history]].map(([role, state]) => (
    { role, state, guidance: state === "ok" ? [] : guidance })) });
const restoreReview = (backup = OLDEST, patch = {}) => ({ state: "reviewed", review: { ...backup, history_problem: null, ...patch } });
const RECORDED = { state: "recorded", problem: null, direction: null };
const restoredReply = (patch = {}) => ({ state: "done", reason: null, guidance: [], task_ids: [], other_tasks: 0,
  kept: "ledger.db.backup-20261220T010203456789Z", history: RECORDED, ...patch });
const restoreRefused = (reason, patch = {}) => restoredReply({ state: "refused", reason, kept: null, history: null, ...patch });
const NO_FILES = { databases: [database("ledger"), database("history")] };
const TASKS = { ["task-" + "1".repeat(32)]: "Photos", ["task-" + "2".repeat(32)]: "Music",
  ["task-" + "3".repeat(32)]: "Video", ["task-" + "4".repeat(32)]: "Books" };

// A Data page as app.js composes it: navigation, the owner, the view and the
// two dialogs, each recording what it was asked to show.
function dataApp() {
  const nav = createNavigation(() => {});
  let model = null;
  const dialogs = [];
  const restored = [];
  const confirmations = Object.fromEntries(Object.entries(DATA_CONFIRMATIONS).map(([kind, presentation]) => [kind, {
    show(request) {
      assert.ok(request.destructiveOperationCount >= (presentation.least ?? 1), "the dialog admits the count");
      dialogs.push({ kind, ...request, count: presentation.count(request.destructiveOperationCount, request.countDetail) });
    },
  }]));
  const page = createDataPage((render, confirm) => createDataCommands({
    nav, confirm, taskName: (id) => TASKS[id] ?? null, afterRestore: (role) => restored.push(role),
    render: (value, statusOnly) => { model = value; render(value, statusOnly); },
  }), confirmations);
  let root = null;
  const settings = document.createElement("section");
  const view = {
    nav, dialogs, restored,
    get model() { return model; },
    get root() { return root; },
    async enter(destination = "locations") {
      nav.go({ page: destination });
      root = destination === "settings" ? settings : page.element;
      page.enter(destination === "settings" ? {querySelector: () => settings} : null);
      await flush();
    },
    leave: () => nav.go({ page: "task" }),
    rows: () => walk(root).filter((value) => value.classList.contains("nami-data-table__row")),
    cells: (index = 0) => view.rows()[index].children.map((value) => value.textContent),
    select(index = 0) { view.rows()[index].dispatch("click"); },
    button: (text) => walk(root).find((value) => value.tagName === "BUTTON" && (value.textContent === text || value.ariaLabel === text)),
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
    looking: () => {
      const message = byClass(root, "nami-data__files-message");
      return message.hidden ? null : message.textContent;
    },
    // One database's parts: what a check found, then each line, the backups as a
    // list of rows, and the closed file details as {details: [...]}.
    database: (role = "ledger") => {
      const [head, ...rest] = byClass(root, "nami-data__file-groups").children[role === "ledger" ? 0 : 1].children[0].children;
      const words = (value) => value.tagName === "UL"
        ? value.children.map((item) => item.children[0]?.children.map((part) => part.textContent).join(" · ")
          || item.children[0]?.textContent || item.textContent)
        : value.tagName === "DETAILS" ? { details: value.children.map(words) } : value.textContent;
      const finding = byClass(head, "nami-data__finding");
      const parts = head.children.slice(head.children.indexOf(finding));
      const details = parts.at(-1).tagName === "DETAILS" ? [parts.pop()] : [];
      return [...parts, ...rest, ...details].map(words);
    },
    details: (role = "ledger") => walk(byClass(root, "nami-data__file-groups").children[role === "ledger" ? 0 : 1])
      .find(({ tagName }) => tagName === "DETAILS"),
    restores: () => walk(root).filter((value) => value.tagName === "BUTTON" && byClass(value, "nami-icon--history")),
    remove: () => walk(root).find((value) => value.tagName === "BUTTON" && byClass(value, "nami-icon--delete")),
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

  assert.deepEqual(sent(), []);
  view.select(0);
  await flush();
  return view;
}

// A page whose databases have the backups above, with nothing left to answer.
async function backupsPage() {
  const view = await onePage();
  await view.enter("database");
  await answer("files", BACKUPS);
  return view;
}

async function settingsPage() {
  calls.length = 0;
  const view = dataApp();
  await view.enter("settings");
  assert.deepEqual(sent(), [], "Settings lists neither backups nor locations");
  return view;
}

// Reviews, confirms and answers a restore of the ledger's older backup.
async function restoreOldest(view, reply) {
  view.restores()[1].click();
  assert.deepEqual(await answer("review restore", restoreReview()), ["ledger", OLDEST.name]);
  view.dialogs.at(-1).onConfirm();
  await flush();
  if (reply === null) await fail("restore");
  else assert.deepEqual(await answer("restore", reply), ["ledger", OLDEST.name], "a restore names a role and a listed file");
  return view.dialogs.at(-1);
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

async function failedSave(early) {
  const view = await settingsPage();
  const [, changes] = walk(byClass(view.root, "nami-data__retention")).filter(e => e.tagName === "INPUT");
  changes.value = "3650";
  changes.dispatch("input");
  const prune = view.button("Prune…");
  prune.dispatch("pointerdown");
  changes.dispatch("blur");
  if (early) await fail("save");
  prune.dispatch("click", {detail: 1});
  await flush();
  assert.equal(sent()[0]?.[0], "save", "never review old days after a failed save");
  await fail("save");
  assert.equal(changes.value, "3650", "keep the draft");
  assert.match(view.root.textContent, /not saved.*365.*in effect/i);
  assert.deepEqual(sent(), []);
}

const cases = {
  // The list and its pages by the reader's own cursor, then counts: one read at
  // a time, none for a page already left.
  async list() {
    calls.length = 0;
    const view = dataApp();
    await view.enter();
    assert.deepEqual(sent(), [["list", null]], "entry reads only the first page, no counts");
    assert.equal(view.message(), null);

    await answer("list", fullPage(1, "32"));
    assert.equal(view.rows().length, 32);
    assert.deepEqual(sent(), [["counts", "1", INSTANCE]], "one location is counted at a time");
    assert.deepEqual(view.cells(), ["E:\\Folder 1", "Archive 5E36F328", "2026-12-01 10:00", "…", "…", "…"]);
    assert.equal(view.place(), "No location selected");
    assert.deepEqual(view.offered(), [false, false]);
    const first = view.rows()[0];
    const second = byClass(view.rows()[1], "nami-history__open");
    first.dispatch("keydown", { target: byClass(first, "nami-history__open"), key: "ArrowDown" });
    assertSameNode(document.activeElement, second);
    const untouched = view.rows()[31].children[3];
    const title = untouched.title;
    let writes = 0;
    Object.defineProperty(untouched, "title", { get: () => title, set: () => { writes += 1; } });
    await answer("counts", counted());
    assertSameNode(document.activeElement, second, "count updates keep keyboard focus");
    assert.equal(second.tabIndex, 0);
    assert.deepEqual(view.cells().slice(3), ["1,200", "4", "7"]);
    assert.deepEqual(sent(), [["counts", "2", INSTANCE]]);
    // The selected location is counted before the ones above it.
    view.select(20);
    const chosen = byClass(view.rows()[20], "nami-history__open");
    assert.equal(chosen.ariaPressed, "true");
    assert.equal(view.place(), "E:\\Folder 21");
    assert.equal(view.counts().Rows, "…");
    await answer("counts", counted());
    assert.deepEqual(sent(), [["counts", "21", INSTANCE]]);
    await answer("counts", counted({ mappings: 0 }));
    assert.equal(writes, 0, "other counts and selection leave the waiting row untouched");
    assert.equal(chosen.ariaPressed, "true");
    assertSameNode(document.activeElement, second);
    assert.deepEqual(view.counts(), { Rows: "1,200", Verified: "1,000", Unverified: "150", Modified: "30", Mismatch: "20",
      Missing: "4", Acknowledged: "7", "Sync pairings": "0" });
    assert.equal(view.facts(), "Volume Archive 5E36F328 · Last recorded 2026-12-01 10:00");
    assert.equal(byClass(view.rows()[0], "nami-volume-badge").textContent, "5E36F328");
    assert.equal(byClass(byClass(view.root, "nami-data__facts"), "nami-volume-badge").textContent, "5E36F328");
    assert.deepEqual(view.offered(), [true, true]);
    const left = take("counts");
    assert.deepEqual([view.button("Previous").disabled, view.button("Next").disabled], [true, false]);
    view.button("Next").click();
    view.button("Next").click();
    assert.deepEqual(sent(), [["list", "32", INSTANCE]], "one page at a time, by the reader's cursor");
    left.resolve(counted());
    await flush();
    assert.deepEqual(sent(), [["list", "32", INSTANCE]], "a page left is counted no further");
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

  async search() {
    let timer;
    globalThis.setTimeout = (callback, delay) => { timer = { callback, delay }; return timer; };
    globalThis.clearTimeout = (value) => { if (timer === value) timer = null; };
    calls.length = 0;
    const view = dataApp();
    await view.enter();
    await answer("list", fullPage(1, "32"));
    const count = take("counts");
    view.button("Next").click();
    const old = take("list");
    const search = byClass(view.root, "nami-plan-review__search");
    const [field, clear] = search.children;
    field.value = "vol:Archive";
    field.dispatch("input");
    assert.deepEqual(sent(), [], "typing is debounced");
    field.dispatch("keydown", { key: "Enter" });
    assert.deepEqual(sent(), [["list", null, "vol:Archive"]]);
    old.resolve(listed([located(40)]));
    count.resolve(counted());
    await flush();
    assert.equal(view.rows().length, 0);
    await answer("list", fullPage(41, "72"));
    view.select();
    const late = take("counts");
    view.button("Next").click();
    assert.deepEqual(sent(), [["list", "72", INSTANCE, "vol:Archive"]]);
    const next = take("list");
    field.value = "path:Other";
    field.dispatch("input");
    assert.equal(timer.delay, 150);
    timer.callback();
    assert.deepEqual(sent(), [["list", null, "path:Other"]]);
    assert.deepEqual(view.offered(), [false, false]);
    assert.equal(view.place(), "No location selected");
    await answer("list", listed([]));
    next.resolve(listed([located(73)]));
    late.resolve(counted());
    await flush();
    assert.equal(view.message(), "No locations match your search.");
    field.value = "é".repeat(32769);
    field.dispatch("input");
    timer.callback();
    take("list").reject(new RangeError());
    await flush();
    assert.equal(view.message(), "Shorten or edit the search text and try again.");
    clear.click();
    assertSameNode(document.activeElement, field);
    assert.deepEqual(sent(), [["list", null]]);
    await view.enter("database");
    assert.equal(search.hidden, true);
  },

  // Refresh, a page move and leaving each drop an older reply.
  async stale() {
    calls.length = 0;
    const view = dataApp();
    await view.enter();
    const first = take("list");
    view.button("Refresh").click();
    first.resolve(listed([located(9)]));
    await flush();
    assert.equal(view.rows().length, 0, "a superseded location list reply is dropped");
    await view.enter("database");
    const files = take("files");
    view.button("Refresh").click();
    files.resolve({ databases: [database("ledger", { state: "unavailable" }), database("history")] });
    await flush();
    assert.deepEqual([view.looking(), view.database()], ["Looking for backups…", ["Not checked"]],
      "a superseded file listing is dropped");
    await view.enter();
    take("list").resolve(listed([]));
    await answer("files", NO_FILES);
    await answer("list", listed([located(1), located(2)], "2"));
    const counts = take("counts");
    view.button("Next").click();
    assert.deepEqual(sent(), [["list", "2", INSTANCE]]);
    await answer("list", listed([located(3)]));
    counts.resolve(counted());
    await flush();
    assert.equal(view.model.list.rows[0].state, "reading");

    view.leave();
    await answer("counts", counted());
    assert.equal(view.model.list.rows[0].state, "reading", "a reply for a page left is dropped");
    await view.enter();
    assert.deepEqual(sent(), [["list", null]], "returning reads the first page afresh");
  },

  async replaced() {
    const fresh = "c".repeat(32);
    const replaced = { state: "replaced", reason: null };
    for (const step of ["list", "counts"]) {
      calls.length = 0;
      const view = dataApp();
      await view.enter();
      await answer("list", fullPage(1, "32"));
      view.select();
      const late = take("counts");
      view.button("Next").click();
      if (step === "list") {
        await fail("list");
        view.button("Refresh").click();
        assert.deepEqual(await answer("list", { ...replaced, page: null }), ["32", INSTANCE]);
      } else {
        await answer("list", listed([located(33), located(34)]));
        view.select();
        assert.deepEqual(await answer("counts", { ...replaced, counts: null }), ["33", INSTANCE]);
      }
      assert.match(view.message(), /ledger was replaced.*Refresh/);
      assert.deepEqual([view.rows(), view.model.selected, view.model.list.previous, view.model.list.next], [[], null, false, false]);
      assert.deepEqual(sent(), [], "a mismatch stops reading the old list");
      view.button("Refresh").click();
      assert.deepEqual(await answer("list", listed([located(1, "Restored")], null, fresh)), [null]);
      assert.deepEqual(await answer("counts", counted()), ["1", fresh]);
      late.resolve({ ...replaced, counts: null });
      await flush();
      assert.equal(view.cells()[0], "Restored", "a stale mismatch cannot clear a fresh list");
      assert.equal(view.model.selected, null);
    }
    const view = await onePage();
    view.button("Refresh").click();
    await answer("list", listed([located(1, "Other")], null, fresh));
    assert.equal(view.model.selected, null, "a fresh list cannot inherit a selection by a reused id");
    await answer("counts", counted());

    // Refresh while counts are pending. The same row key and count state
    // can belong to a different ledger with a new shell target.
    view.button("Refresh").click();
    await answer("list", listed([located(1), located(2, "Other", { shell_id: TOKEN }),
      located(3, "Same", { shell_id: "e".repeat(32) })], null, fresh));
    const stale = take("counts");
    const row = view.rows()[1];
    const button = byClass(row, "nami-history__open");
    button.focus();
    assert.equal(row.dataset.shellId, TOKEN);
    view.button("Refresh").click();
    const shell = "d".repeat(32);
    await answer("list", listed([located(1), located(2, "Restored", { shell_id: shell, volume_label: "Photos" }),
      located(3, "Same", { shell_id: "f".repeat(32) })]));
    stale.resolve(counted());
    await flush();
    assertSameNode(view.rows()[1], row);
    assertSameNode(document.activeElement, button);
    assert.equal(row.dataset.shellId, shell);
    assert.equal(view.rows()[2].dataset.shellId, "f".repeat(32), "only the shell target changed");
    assert.equal(button.ariaLabel, "Restored, volume Photos 5E36F328");
    assert.deepEqual(view.cells(1).slice(3), ["…", "…", "…"]);
    await answer("counts", counted());
    await fail("counts");
    assert.deepEqual(view.cells(1).slice(3), ["-", "-", "-"]);
    assert.equal(row.dataset.shellId, shell);
    await answer("counts", counted());
  },

  // Each way the ledger may not answer, and a location that is gone.
  async states() {
    calls.length = 0;
    const view = dataApp();
    await view.enter();

    const list = take("list");
    list.delay();
    assert.equal(view.message(), "Still reading the ledger…");
    list.resolve({ state: "unreadable", reason: "busy", page: null });
    await flush();
    assert.equal(view.message(), "The ledger is in use by another writer or maintenance. Wait a moment, then select Refresh.");
    for (const [reason, words] of [["damaged", "The ledger could not be read. Its records look damaged. Keep its files: on the Database page, select Check databases, then restore a backup made before the damage."], ["admission-refused", "needs attention before it can be read. Close NamiSync and start it again the same way"],
      ["unavailable", "Check access to the NamiSync data folder"]]) {
      view.button("Refresh").click();

      await answer("list", { state: "unreadable", reason, page: null });
      assert.ok(view.message().includes(words), view.message());
    }
    view.button("Refresh").click();

    await fail("list");
    assert.equal(view.message(), "The ledger could not be read. Select Refresh to try again.");
    view.button("Refresh").click();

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
    dialog.onConfirm();
    dialog.onCancel();
    assert.deepEqual(sent(), [["commit purge", "1", TOKEN]], "the commit is of the reviewed location, not the selected one");
    assert.deepEqual(view.notice(), ["running", "Purging E:\\Folder 1…"]);
    calls[0].delay();
    assert.ok(view.notice()[1].endsWith("Still working; a large location can take several seconds."));
    await answer("commit purge", done(7));
    assert.deepEqual(view.notice(), ["done", "Purged 7 rows from E:\\Folder 1. History recorded the run."]);
    assert.deepEqual(sent(), [["counts", "1", INSTANCE]], "the purged location is counted again");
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
    assert.deepEqual(sent(), [["counts", "2", INSTANCE]]);
  },

  async forget() {
    const view = await onePage();
    const dialog = await run(view, "forget", forgetReview(), done(1200));
    assert.equal(dialog.count, "1,200 inventory rows · 2 sync pairings · 1 removed pairing · 900 file pairs");
    assert.deepEqual(dialog.notes, ["5 recorded runs keep their other side, with this location cleared."]);
    assert.deepEqual(view.notice(), ["done", "Forgot E:\\Folder 1 (1,200 rows). History recorded the run."]);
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

    for (const [history, words] of [["partial", "History recorded only part of the run"], ["not-recorded", "History did not record it"]]) {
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
    assert.equal(view.notice()[1], "Purged 7 rows from E:\\Folder 1. History recorded the run.");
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

      const before = take("counts");
      await run(view, "purge", purgeReview(), reply);
      assert.deepEqual(sent(), [], "one count at a time");
      before.resolve(counted());
      await flush();
      assert.deepEqual(sent(), [["counts", "1", INSTANCE]], "the location is counted again");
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

    await answer("list", listed([located(1)]));
    view.select(0);
    const before = take("counts");
    await answer("commit purge", done(7));
    before.resolve(counted());
    await flush();
    assert.deepEqual([sent(), view.counts().Acknowledged], [[["counts", "1", INSTANCE]], "…"]);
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
    assert.equal(select.ariaLabel, `${base}2024\\Photos, volume Archive 5E36F328`);
    const samePath = await onePage([located(1, base), located(2, base, { volume_serial: "ABCDEF00" })]);
    assert.equal(samePath.cells(1)[1], "Archive ABCDEF00");
    assert.equal(samePath.rows()[1].children[1].title, "Archive ABCDEF00");
    const card = byClass(samePath.root, "nami-data__location");
    const path = byClass(card, "nami-data__place");
    card.scrollTop = path.scrollTop = 80;
    samePath.select(1);
    assert.deepEqual([card.scrollTop, path.scrollTop], [0, 0]);
    for (const text of [`${base}2024\\Photos`, "E:\\", "E:\\Photos", "E:\\A\\B", "\\\\server\\share\\x", "Users\\me on volume 5E36F328",
      "the root of volume 5E36F328", "Gone (was E:\\A\\B)", "\\", ""]) {
      assert.equal(placeParts(text).join(""), text, "nothing of the path is lost or added");
    }
    assert.deepEqual(placeParts("E:\\Photos"), ["", "E:", "\\Photos"]);
  },

  // Each database with its backups, newest first and none called the best, and
  // the files an interrupted operation left.
  async typing() {
    const view = await backupsPage();
    view.button("Check databases").click();
    await view.enter("settings");
    const field = walk(byClass(view.root, "nami-data__retention")).find(e => e.tagName === "INPUT");
    // The fake DOM doesn't fire blur on removal. Catch the removal itself,
    // including moves followed by focus restoration in the same repaint.
    let detached = false;
    for (const method of ["remove", "replaceChildren"]) {
      const original = FakeElement.prototype[method];
      FakeElement.prototype[method] = function (...args) {
        if (view.root.contains(field) && this.contains(field)) detached = true;
        return original.apply(this, args);
      };
    }
    field.focus();
    field.value = "3";
    field.dispatch("input");
    await answer("check", CHECKED());
    assert.equal(detached, false, "the field must stay attached");
    assertSameNode(document.activeElement, field);
    field.dispatch("blur"); // the window lost focus
    assert.deepEqual(sent(), [], "window blur does not commit");
    assert.equal(field.value, "3");
  },
  async early_failure() { await failedSave(true); },
  async late_failure() { await failedSave(false); },
  async other_window() {
    const view = await settingsPage();
    const [all, changes] = walk(byClass(view.root, "nami-data__retention")).filter(e => e.tagName === "INPUT");
    all.value = "20";
    all.dispatch("input");
    const prune = view.button("Prune…");
    prune.dispatch("pointerdown");
    all.dispatch("blur");
    assert.deepEqual(sent(), [["save", {all_details_days: 20}]]);
    await answer("save", {all_details_days: 20, changes_days: 100});
    prune.dispatch("click", {detail: 1});
    await flush();
    assert.equal(changes.value, "100");
    assert.deepEqual(sent(), [], "show the changed pair before another click");
    changes.value = "40";
    changes.dispatch("input");
    changes.dispatch("blur");
    prune.click();
    assert.deepEqual(sent(), [["save", {changes_days: 40}]]);
    await answer("save", {all_details_days: 25, changes_days: 40});
    assert.equal(all.value, "25");
    assert.deepEqual(sent(), [], "a sibling change after the click stops the review too");
    all.value = "35";
    all.dispatch("input");
    all.dispatch("blur");
    await answer("save", {state: "conflict", days: {all_details_days: 25, changes_days: 30}});
    assert.equal(all.value, "35");
    assert.equal(changes.value, "30");
    assert.match(view.root.textContent, /Not saved.*conflict.*25.*30.*in effect/);
    assert.equal(prune.disabled, true);
    // Correcting the pair leaves two edits. Enter and blur must share both writes.
    changes.value = "50";
    changes.dispatch("input");
    changes.dispatch("keydown", {key: "Enter"});
    changes.dispatch("blur");
    prune.click();
    assert.deepEqual(sent(), [["save", {changes_days: 50}]]);
    await answer("save", {all_details_days: 25, changes_days: 50});
    assert.deepEqual(sent(), [["save", {all_details_days: 35}]]);
    await answer("save", {all_details_days: 35, changes_days: 50});
    assert.deepEqual(sent(), [["review prune", {all_details_days: 35, changes_days: 50}]]);
    await answer("review prune", {state: "refused", reason: "settings-unavailable", direction: DIRECTION});
    assert.equal(view.notice()[1], DIRECTION);
    all.value = "200";
    all.dispatch("input");
    changes.value = "300";
    changes.dispatch("input");
    prune.click();
    assert.deepEqual(sent(), [["save", {changes_days: 300}]]);
    await answer("save", {all_details_days: 100, changes_days: 300});
    assert.deepEqual(sent(), [], "stop even if the sibling also has an unsaved edit");
    assert.equal(all.value, "200");
    assert.match(view.root.textContent, /other limit changed.*100 days.*in effect/);
  },
  async automatic() {
    const view = await settingsPage();
    const toggle = walk(view.root).find(e => e.dataset.action === "auto-prune");
    const field = walk(view.root).find(e => e.name === "all_details_days");
    const days = {all_details_days: 30, changes_days: 365};
    const empty = {items: 0, runs: 0};
    const review = {stage_one: {items: 2, runs: 1}, stage_two: empty, token: TOKEN, reclaimable_bytes: 500};
    toggle.click();
    await flush();
    await answer("review prune", {state: "reviewed", review});
    const dialog = view.dialogs.pop();
    assert.equal(dialog.notes.at(-1), "From now on NamiSync prunes without asking.");
    dialog.onCancel();
    assert.equal(toggle.checked, false);
    assert.deepEqual(sent(), []);
    for (const reply of [{settings_failed: true}, {enabled: false}, {state: "refused", reason: "history-in-use"}]) {
      toggle.click();
      await flush();
      assert.doesNotMatch(view.root.textContent, /Check the saved days/);
      await answer("review prune", {state: "reviewed", review});
      view.dialogs.pop().onConfirm();
      await flush();
      if (reply.settings_failed) {
        await view.enter("database");
        await answer("files", BACKUPS);
        assert.equal(view.button("Prune…").ariaDisabled, "true");
      }
      await answer("commit prune", {...review, state: "done", history: "recorded", enabled: false, ...reply});
      assert.equal(toggle.checked, false);
      if (reply.settings_failed) {
        assert.equal(view.notice(), null);
        assert.equal(view.button("Prune…").disabled, false);
        await view.enter("settings");
        assert.equal(view.notice()[0], "attention");
        assert.match(view.root.textContent, /could not be turned on.*settings.json/);
        assert.match(view.root.textContent, /Removed 2 file details/);
      }
      assert.equal(view.root.textContent.includes("Check the saved days"), reply.enabled === false);
    }
    toggle.click();
    await flush();
    await answer("review prune", {state: "reviewed", review: {...review, stage_one: empty}});
    assert.equal(view.dialogs.length, 0);
    assert.deepEqual(sent(), [["commit prune", TOKEN, days]]);
    dataProbe.status = {auto_prune: true};
    await answer("commit prune", {state: "done", enabled: true, stage_one: empty, stage_two: empty});
    assert.equal(toggle.checked, true);
    field.focus();
    field.value = "20";
    field.dispatch("input");
    // A keystroke already in the control but not yet delivered to the model.
    field.value = "201";
    const timers = [];
    globalThis.setTimeout = callback => timers.push(callback);
    dataProbe.status = {auto_prune: true, running: true};
    await dataProbe.settled();
    assert.equal(timers.length, 1, "poll a running pass");
    dataProbe.status = Promise.reject(new Error("status unavailable"));
    timers.shift()();
    await flush();
    assert.ok(toggle.checked && !toggle.disabled);
    assert.equal(timers.length, 1, "a failed poll must retry");
    dataProbe.status = {state: "refused", reason: "settings-unavailable"};
    await dataProbe.settled();
    timers.shift()(); // Superseded by the settlement read.
    await flush();
    assert.equal(timers.length, 1, "a failed settlement read must replace the poll");
    dataProbe.status = {auto_prune: true, last: {day: "2026-12-22", items: 7},
      stopped: {state: "refused", reason: "damaged-run"}};
    timers.shift()();
    await flush();
    assert.equal(timers.length, 0);
    assertSameNode(document.activeElement, field);
    assert.equal(field.value, "201", "status must not repaint the fields");
    field.value = "20";
    assert.match(view.root.textContent, /Last pruned 2026-12-22.*7 details removed/);
    assert.match(view.root.textContent, /Automatic pruning stopped. A recorded run is damaged/);
    field.dispatch("keydown", { key: "Enter" });
    dataProbe.status = {auto_prune: false};
    await answer("save", {...days, all_details_days: 20});
    assert.equal(toggle.checked, false);
    assert.match(view.root.textContent, /Turn it on again to confirm the shorter period/);
    field.value = "30";
    field.dispatch("input");
    field.dispatch("keydown", { key: "Enter" });
    await answer("save", days);
    assert.doesNotMatch(view.root.textContent, /confirm the shorter period/);
    await view.enter("settings");
    assert.doesNotMatch(view.root.textContent, /confirm the shorter period/);
    dataProbe.status = {auto_prune: true};
    await dataProbe.settled();
    dataProbe.status = {state: "refused", reason: "settings-unavailable"};
    await dataProbe.settled();
    assert.ok(toggle.checked && !toggle.disabled);
    toggle.click();
    assert.deepEqual(sent(), [["save", {auto_prune: false}]]);
    await answer("save", days);
    assert.equal(toggle.checked, false);
  },
  async prune() {
    dataProbe.days = {state: "refused", direction: DIRECTION};
    const view = await backupsPage();
    assert.ok(view.button("Prune…").disabled);
    assert.equal(view.looking(), "Prune is unavailable. " + DIRECTION);
    dataProbe.days = null;
    view.button("Refresh").click();
    await answer("files", BACKUPS);
    assert.equal(view.looking(), null);
    const check = view.button("Check databases");
    assert.ok(!byClass(view.root, "nami-data__retention"));
    const buttons = () => walk(view.root).filter(e => e.dataset.action === "prune");
    assert.equal(buttons().length, 1);
    buttons()[0].click();
    assert.deepEqual(sent(), [["review prune", {all_details_days: 30, changes_days: 365}]]);
    await view.enter("settings");
    await answer("review prune", {state: "reviewed", review: {token: TOKEN}});
    assert.deepEqual(view.dialogs, [], "leaving Database drops its pending review");
    assert.equal(buttons().length, 1);
    const fields = walk(byClass(view.root, "nami-data__retention")).filter(e => e.tagName === "INPUT" && e.name);
    const [all, changes] = fields;
    const prune = view.button("Prune…");
    assert.deepEqual(fields.map(field => field.value), ["30", "365"]);
    assert.match(changes.title, /copies.*missing/);
    const edit = (field, value) => {
      field.value = value;
      field.dispatch("input");
    };
    for (const bad of ["", "0", "-1", "3.5", "2e2", "18251", " 4"]) {
      edit(all, bad);
      all.dispatch("blur");
      assert.equal(all.value, bad);
      assert.equal(prune.disabled, true);
      assert.match(prune.title, /whole number/);
    }
    edit(all, "366");
    all.dispatch("keydown", { key: "Enter" });
    assert.match(prune.title, /as long/);
    assert.deepEqual(sent(), []);
    edit(all, "20");
    all.dispatch("keydown", { key: "Enter" });
    assert.equal(sent()[0]?.[0], "save", "Enter commits");
    all.dispatch("blur");
    prune.click();
    const days = {all_details_days: 20, changes_days: 365};
    assert.deepEqual(sent(), [["save", {all_details_days: 20}]]);
    await answer("save", days);
    assert.deepEqual(sent(), [["review prune", days]]);
    calls[0].delay();
    assert.match(view.notice()[1], /Still working/);
    const stage = (items) => ({items, runs: items ? 1 : 0});
    const review = {stage_one: stage(2), stage_two: stage(1), reclaimable_bytes: 0, token: TOKEN,
      all_details_before: "2026-12-01", changes_before: "2025-12-21"};
    await answer("review prune", {state: "reviewed", review});
    const dialog = view.dialogs.pop();
    assert.equal(dialog.count, "Removes 3 file details from 2 runs.");
    assert.deepEqual(dialog.notes, [
      "Ended before 2026-12-01: 2 details without a change.",
      "Ended before 2025-12-21: all 1 remaining detail.",
      "Only a backup can bring them back. None is made now.",
    ]);
    assert.match(DATA_CONFIRMATIONS.prune.consequence, /outcome and counts.*files are not touched/);
    dialog.onConfirm();
    dialog.onConfirm();
    assert.deepEqual(sent(), [["commit prune", TOKEN]]);
    assert.equal(check.disabled, true);
    const result = {state: "done", stage_one: stage(2), stage_two: stage(1), compacted: true, history: "recorded"};
    await answer("commit prune", result);
    assert.match(view.notice()[1], /Removed 3 file details from 2 runs.*recorded the run/);
    assert.deepEqual(view.restored, ["history"]);
    const ask = async (patch = {}) => {
      prune.click();
      await flush();
      await answer("review prune", {state: "reviewed", review: {...review, ...patch}});
      return view.dialogs.pop();
    };
    const empty = {stage_one: stage(0), stage_two: stage(0)};
    assert.equal(await ask(empty), undefined);
    assert.match(view.notice()[1], /Nothing to prune or compact/);
    const single = await ask({...empty, stage_two: stage(104573), changes_before: review.all_details_before});
    assert.equal(single.count, "Removes 104,573 file details from 1 run.");
    assert.deepEqual(single.notes, [
      "Ended before 2026-12-01: all 104,573 remaining details.",
      "Only a backup can bring them back. None is made now.",
    ]);
    single.onCancel();
    const compact = await ask({...empty, reclaimable_bytes: 4096});
    assert.ok(compact, "ask before compaction alone");
    assert.match(compact.count, /Compact History.*4.00 KiB/);
    compact.onCancel();
    for (const [patch, message] of [
      [{state:"stopped", compacted:false}, /stopped.*removals stand.*Select Prune/],
      [{state:"stopped", compacted:true, history:null}, /Recording the prune run could not be confirmed/],
      [{compact_failed:true, compacted:false}, /removals stand.*could not be compacted/],
      [{history:"partial", direction:DIRECTION}, /only part.*Do exactly/],
      [{history:"not-recorded", direction:DIRECTION}, /did not record.*Do exactly/],
      [{state:"refused", reason:"changed"}, /changed.*review again/],
      [{state:"refused", reason:"history-in-use"}, /running tasks/],
      [{state:"refused", reason:"damaged-run"}, /recorded run is damaged.*Only restoring a History backup/],
      [{state:"refused", reason:"settings-unavailable", direction:DIRECTION}, /^Do exactly/],
      [{state:"refused", reason:"history-unavailable", direction:DIRECTION}, /Do exactly/],
    ]) {
      (await ask()).onConfirm();
      await answer("commit prune", patch.state === "refused" ? patch : {...result, ...patch});
      assert.match(view.notice()[1], message);
      if (patch.compact_failed || patch.compacted) assert.doesNotMatch(view.notice()[1], /Select Prune/);
    }
    edit(changes, "400");
    changes.dispatch("blur");
    assert.equal(sent()[0]?.[0], "save", "blur commits");
    prune.click();
    await fail("save");
    assert.deepEqual(fields.map(field => field.value), ["30", "400"]);
    assert.match(view.root.textContent, /Not saved/);
    edit(changes, "365");
    assert.deepEqual(sent(), []);
    (await ask()).onConfirm();
    view.nav.go({page:"history"});
    await fail("commit prune");
    assert.equal(view.restored.length, 7);
    assert.deepEqual(sent(), [], "lost reply never repeats the commit");
    await view.enter("settings");
    assert.match(view.notice()[1], /could not be confirmed/);
    await view.enter("database");
    const archive = backupOf("history", "19", {archive: true, name: "history.db.archive-20261219T010203456789Z"});
    await answer("files", {databases:[database("ledger"), database("history", {backups:[archive]})]});
    assert.equal(view.notice(), null);
    assert.match(view.root.textContent, /Archive/);
    assert.equal(view.remove(), undefined);
    view.restores()[0].click();
    assert.deepEqual(await answer("review restore", restoreReview(archive)), ["history", archive.name]);
    assert.match(view.dialogs.pop().count, /Archive/);
  },

  async files() {
    const view = await onePage();
    await view.enter("database");
    await answer("files", NO_FILES);
    assert.equal(view.looking(), null);
    const bare = (role) => ["Not checked", "No backups", { details: ["File details", `${role}.db in C:\\Data`] }];
    assert.deepEqual([view.database("ledger"), view.database("history")], [bare("ledger"), bare("history")]);
    const cards = () => byClass(view.root, "nami-data__file-groups").children.map(group => {
      const head = group.children[0].children[0];
      assert.ok(head.classList.contains("nami-card"));
      assert.equal(head.children.at(-1).tagName, "DETAILS");
      return head.children.slice(0, -1).map(item => item.textContent);
    });
    assert.deepEqual(cards(), ["Ledger", "History"].map(title => [title, "Main modified 2026-01-01 00:00:00",
      "6.00 KiB total · Main 4.00 KiB · WAL 2.00 KiB", "Not checked"]));
    assert.equal(view.button("Back up databases").title,
      "Keeps the newest 3 backups of each and removes older ones, except archives and backups kept by updates");
    view.button("Refresh").click();
    const files = take("files");
    files.delay();
    assert.equal(view.looking(), "Still looking for backups…");
    assert.deepEqual(view.database(), bare("ledger"), "the last listing stays until the next one");
    files.resolve({ databases: [
      database("ledger", {
        current: {size: "0", mtime_ns: null, wal_size: "missing"},
        temporary_count: 2, temporaries: [{ name: "ledger.db.migration-0123456789abcdef.tmp", kind: "migration", size: 2048 },
          { name: "ledger.db.backup-0123456789abcdef.tmp", kind: "backup", size: 0 }],
        backup_count: 300, backups: [backupOf("ledger", "19"),
          backupOf("ledger", "18", { name: "ledger.db.backup-v5-20261218T010203456789Z", version: 5 })],
      }),
      database("history", { state: "maintenance-active", folder: "D:\\History" }),
    ] });
    await flush();
    assert.deepEqual(cards(), [["Ledger", "Modified time unavailable", "0 B total · Main 0 B · No WAL", "Not checked"],
      ["History", "Not checked"]]);
    const [first, second, more] = byClass(view.root, "nami-data__backups").children;
    for (const item of [first, second]) {
      assert.ok(item.classList.contains("nami-card") && item.tagName === "LI");
      assert.ok(!(item.tabIndex >= 0));
    }
    assert.ok(!more.classList.contains("nami-card"));
    assert.deepEqual(view.database().slice(1), [
      ["2026-12-19 01:02:03 · 4.00 KiB", "2026-12-18 01:02:03 · 4.00 KiB · Before update", "298 more not shown"],
      { details: ["File details · 2 leftover files, safe to delete", "ledger.db in C:\\Data",
        "Left by interrupted operations and never used:",
        ["ledger.db.migration-0123456789abcdef.tmp (2.00 KiB)", "ledger.db.backup-0123456789abcdef.tmp (0 B)"]] }]);
    assert.deepEqual(view.restores().map((value) => [value.ariaLabel, value.title.split("\n")[1]]), [
      ["Restore the ledger from the backup of 2026-12-19 01:02:03", "ledger.db.backup-20261219T010203456789Z"],
      ["Restore the ledger from the backup of 2026-12-18 01:02:03", "ledger.db.backup-v5-20261218T010203456789Z"]]);
    assert.equal(view.database("history")[1], "Other NamiSync work is using its files. Select Refresh when it ends.");
    // Opened details stay open, and focused, when the listing is read again.
    assert.ok(!view.details().open, "the file details start closed");
    view.details().open = true;
    view.details().children[0].focus();
    view.button("Refresh").click();
    await answer("files", { databases: [database("ledger", { temporary_count: 1,
      temporaries: [{ name: "ledger.db.create-0123456789abcdef.tmp", kind: "create", size: 1 }] }),
    database("history", { state: "unavailable", folder: "D:\\History" })] });
    assert.deepEqual([view.details().open, view.details("history").open], [true, false]);
    assertSameNode(document.activeElement, view.details().children[0]);
    assert.equal(view.details().children[0].textContent, "File details · 1 leftover file, safe to delete");
    assert.equal(view.database("history")[1], "Its files could not be listed. Check access to D:\\History, then select Refresh.");
    view.button("Refresh").click();
    await answer("files", { databases: [
      database("ledger", { current: {size: "missing", mtime_ns: null, wal_size: "0"} }),
      database("history", { current: {size: "27", mtime_ns: "0", wal_size: "unavailable"} }),
    ] });
    assert.deepEqual(cards(), [["Ledger", "Main file missing · WAL 0 B", "Not checked"],
      ["History", "Main modified 1970-01-01 00:00:00", "Main 27 B · WAL unavailable", "Not checked"]]);
    view.button("Refresh").click();
    await fail("files");
    assert.equal(view.looking(), "The backups could not be listed. Select Refresh to try again.");
    assert.deepEqual(view.database(), ["Not checked"]);
    assert.ok(!/\b(best|latest|good|recommended)\b/i.test(byClass(view.root, "nami-data__files").textContent));
  },

  // A check says what it found of each database and when, and what to do; its
  // finding outlives the visit, and nothing is said of health before one.
  async check() {
    const view = await backupsPage();
    view.button("Check databases").focus();
    view.button("Check databases").click();
    assert.deepEqual(sent(), [["check"]]);
    const holds = "no inventory, sync or integrity check can start meanwhile.";
    assert.deepEqual(view.notice(), ["running", `Checking both databases; ${holds}`]);
    calls[0].delay();
    assert.ok(view.notice()[1].endsWith("Still working; large databases can take a minute or more."));
    // One action at a time, and the page stays usable for reading.
    assert.deepEqual([...["Back up databases", "Purge…", "Forget…"].map((text) => view.button(text)), ...view.restores()]
      .map((value) => value.disabled), [true, true, true, true, true, true]);
    assert.deepEqual([view.button("Refresh").disabled, view.button("Check databases").ariaDisabled], [false, "true"]);
    await answer("check", CHECKED());
    assert.equal(view.notice(), null);
    assert.match(view.database()[0], /^Passed check · \d{4}-\d\d-\d\d \d\d:\d\d$/);
    assertSameNode(document.activeElement, view.button("Check databases"));
    assert.deepEqual(sent(), [], "a check changes nothing, so nothing is read again");
    view.button("Check databases").click();
    await answer("check", CHECKED("damaged"));
    assert.equal(view.notice(), null);
    assert.deepEqual([view.database()[0].replace(/\d{4}-.{11}/, "TIME"), ...view.database().slice(1, 3)],
      ["The records look damaged · TIME", "Do this.", "& 'C:\\N\\namisync.exe' check"]);
    view.button("Check databases").click();
    await answer("check", CHECKED("missing", "older", [line("Do this.")]));
    assert.equal(view.notice(), null);
    for (const [state, words] of Object.entries({
      "foreign-key-violations": "Some records refer to records that are not there",
      missing: "The file is missing", older: "An earlier version of NamiSync wrote it",
      newer: "A newer version of NamiSync wrote it, and this one cannot use it",
      "wrong-role": "The file holds another NamiSync database", unsupported: "This version of NamiSync cannot use it",
      "is-backup": "The file is a copy of a backup, which cannot be used as the ledger",
      unavailable: "The file could not be read",
    })) {
      view.button("Check databases").click();
      await answer("check", CHECKED("ok", state));
      assert.ok(view.database("history")[0].startsWith(`${words} · 2`), view.database("history")[0]);
    }
    const found = view.database("history")[0];
    view.button("Check databases").click();
    await answer("check", { state: "in-use", databases: [] });
    assert.deepEqual(view.notice(), ["refused", "Not checked. The databases are in use by other NamiSync work: an unfinished "
      + "task, or another window or command. Let it finish or cancel it, then check again."]);
    view.button("Check databases").click();
    await fail("check");
    assert.deepEqual(view.notice(), ["refused",
      "The check could not be confirmed. Select Check databases again."]);
    assert.equal(view.database("history")[0], found, "an unanswered check replaces no finding");
    view.leave();
    await view.enter("database");
    assert.equal(view.notice(), null);
    assert.equal(view.database("history")[0], found, "a finding is shown again on return, with its own time");
  },

  // What a backup came to, whole, partly or unknown; the listing is read again.
  async backup() {
    const view = await backupsPage();
    const run = async (reply) => {
      view.button("Back up databases").click();
      assert.ok(view.notice()[1].startsWith("Backing up both databases;"));
      if (reply === null) await fail("backup");
      else await answer("backup", reply);
      assert.deepEqual(sent(), [["files"]], "the backups are read again");
      await answer("files", BACKUPS);
      return view.notice();
    };
    const done = { state: "done", reason: null, guidance: [], backed_up: ["ledger", "history"], removed: 0, not_removed: [],
      unlisted: [] };
    assert.deepEqual(await run(done), ["done", "Backed up both databases."]);
    assert.deepEqual(await run({ ...done, removed: 1 }), ["done", "Backed up both databases. 1 older backup removed."]);
    assert.deepEqual(await run({ ...done, removed: 2, not_removed: ["old"] }), ["attention",
      "Backed up both databases. 2 older backups removed. 1 older backup could not be removed: old. Delete it yourself if you "
        + "no longer need it."]);
    assert.ok((await run({ ...done, not_removed: ["a", "b"] }))[1].endsWith("2 older backups could not be removed: a, b. "
      + "Delete them yourself if you no longer need them."));
    // A folder it could not look through holds nothing known to remove.
    assert.deepEqual(await run({ ...done, unlisted: ["history"] }), ["attention",
      "Backed up both databases. Could not look for older backups of History. Check access to its folder."]);
    assert.ok((await run({ ...done, unlisted: ["ledger", "history"] }))[1].endsWith(
      "Could not look for older backups of the ledger and History. Check access to their folders."));
    const refused = { ...done, state: "refused", reason: "backup-failed", guidance: [line("Free some space.")] };
    assert.deepEqual(await run({ ...refused, backed_up: ["ledger"] }),
      ["attention", "The ledger was backed up, but History was not.Free some space."]);
    assert.deepEqual(await run({ ...refused, backed_up: [] }), ["refused", "Not backed up.Free some space."]);
    assert.equal((await run(refused))[1],
      "Both databases were backed up, but removing older backups did not finish.Free some space.");
    assert.equal((await run({ ...refused, reason: "fresh", guidance: [], backed_up: [] }))[1],
      "Not backed up.Select Check databases to see what they need.");
    assert.ok((await run({ ...refused, reason: "database-in-use", backed_up: [] }))[1].startsWith(
      "Not backed up. The databases are in use by other NamiSync work"));
    assert.deepEqual(await run(null), ["refused",
      "The backup could not be confirmed. Any backup it made is listed below."]);
  },

  // One listed backup, looked up again, one confirmation with every warning in
  // it, then the restore; everything read from the old ledger is read again.
  async restore() {
    const view = await backupsPage();
    view.button("Check databases").click();
    await answer("check", CHECKED());
    const button = view.restores()[1];
    button.focus();
    button.click();
    assert.deepEqual(sent(), [["review restore", "ledger", OLDEST.name]]);
    assert.deepEqual(view.notice(), ["running", "Looking up the backup…"]);
    assert.equal(button.ariaDisabled, "true");
    button.click();
    assert.equal(calls.length, 1);
    await answer("review restore", restoreReview(OLDEST, { history_problem: "History does not exist" }));
    const [dialog] = view.dialogs;
    assert.deepEqual([dialog.kind, dialog.subject, dialog.count],
      ["restore-ledger", undefined, "Backup of 2026-12-18 01:02:03 · 4.00 KiB"]);
    assert.equal(DATA_CONFIRMATIONS["restore-ledger"].consequence, "Replaces the ledger with this backup. Anything not "
      + "in this backup is lost: locations, inventory rows, integrity results and sync pairings. Your files are not touched.");
    assert.deepEqual(dialog.notes, [
      "The current ledger is kept as a backup. History is not replaced.",
      "Close every open plan, sync, Inventory view and integrity result first.",
      "Folders chosen from Recents have to be chosen again.",
      "History cannot record this restore (History does not exist)."]);
    assert.deepEqual([view.dialogs.length, sent()], [1, []], "one dialog, and nothing restored before it is confirmed");
    assert.equal(view.notice()[1], "Confirm Restore in the dialog.");
    assertSameNode(dialog.returnFocus(), button);
    dialog.onCancel();
    dialog.onConfirm();
    assert.deepEqual([view.notice(), sent(), view.restored], [null, [], []]);
    button.click();
    await answer("review restore", restoreReview());
    view.dialogs[1].onConfirm();
    assert.deepEqual(view.notice(), ["running",
      "Restoring the ledger; no task can start meanwhile."]);
    await answer("restore", restoredReply());
    assert.deepEqual(view.notice(), ["done", "Ledger restored. The previous one is kept as ledger.db.backup-20261220T010203456789Z."]);
    assert.deepEqual(view.restored, ["ledger"]);
    assert.deepEqual(sent(), [["files"]], "only the backups are read again");
    assert.equal(view.rows().length, 0, "no row of the replaced ledger stays");
    assert.equal(view.database()[0], "Not checked since restore", "a finding about the replaced ledger is dropped");
    assert.match(view.database("history")[0], /^Passed check/);
    const kept = backupOf("ledger", "20");
    await answer("files", { databases: [database("ledger", { backups: [kept, ...BACKUPS.databases[0].backups] }),
      BACKUPS.databases[1]] });
    assertSameNode(document.activeElement, view.restores()[2], "focus stays with the backup that was restored");


    // History's own: no task stops it, and the ledger's pages stay as read.
    view.restores()[3].click();
    const [own] = BACKUPS.databases[1].backups;
    assert.deepEqual(await answer("review restore", restoreReview(own)), ["history", own.name]);
    assert.equal(view.dialogs[2].kind, "restore-history");
    assert.equal(DATA_CONFIRMATIONS["restore-history"].consequence,
      "Replaces History with this backup. Every run not in this backup is lost. Your files are not touched.");
    assert.deepEqual(view.dialogs[2].notes, ["The current History is kept as a backup. The ledger is not replaced."]);
    view.dialogs[2].onConfirm();
    assert.equal(view.notice()[1], "Restoring History; no inventory, sync or integrity check can start meanwhile.");
    assert.deepEqual(await answer("restore", restoredReply({ auto_prune_disabled: true, kept: "history.db.backup-20261220T010203456789Z" })),
      ["history", own.name]);
    assert.equal(view.notice()[1], "History restored. Automatic pruning is now off. The previous one is kept as history.db.backup-20261220T010203456789Z.");
    assert.equal(view.database("history")[0], "Not checked since restore");
    assert.deepEqual([view.restored, sent()], [["ledger", "history"], [["files"]]]);
  },

  async deletion() {
    for (const state of ["done", "gone", "database-in-use", "unavailable", null]) {
      const view = await backupsPage();
      const remove = view.remove();
      assert.equal(remove.textContent, "");
      assert.ok(remove.title.startsWith("Delete backup"));
      remove.click();
      const asked = view.dialogs[0];
      assert.equal(asked.subject, OLDEST.name);
      assert.equal(asked.count, "Ledger · 2026-12-18 01:02:03 · 4,096 bytes");
      asked.onCancel();
      asked.onConfirm();
      assert.deepEqual(sent(), []);
      remove.click();
      view.dialogs[1].onConfirm();
      view.dialogs[1].onConfirm();
      if (state === null) await fail("delete");
      else assert.deepEqual(await answer("delete", { state }), ["ledger", OLDEST.deletion]);
      assert.equal(view.notice()[0], state === "done" ? "done" : "refused");
      if (state === null) assert.match(view.notice()[1], /could not be confirmed/);
      assert.deepEqual(sent(), [["files"]]);
    }
  },

  // Every other way a restore ends, in plain words with what to do next.
  async restore_outcomes() {
    const [one, two, three, four] = Object.keys(TASKS);
    const lead = "Ledger not restored.";
    const inUse = "The databases are in use by other NamiSync work";
    const saved = restoreRefused("saved-work", { guidance: [line("Finish or close the saved task.")] });
    const shown = [
      [saved, `${lead} Nothing was changed.Finish or close the saved task.`],
      [restoreRefused("tasks", { task_ids: [one, two, three, four], other_tasks: 2,
        guidance: [line("Close the tasks and finish the two scans.")] }),
        `${lead} “Photos”, “Music”, “Video” and 1 more.Close the tasks and finish the two scans.`],
      [restoreRefused("tasks", { other_tasks: 1, guidance: [line("Finish the scan.")] }), `${lead}Finish the scan.`],
      [restoreRefused("database-in-use"), `${lead} ${inUse}: an unfinished task, or another window or command. Let it finish `
        + "or cancel it, then restore again."],
      [restoreRefused("backup-damaged", { guidance: [line("This copy failed verification.")] }),
        `${lead} Nothing was changed.This copy failed verification.`],
      [restoreRefused("restore-failed", { guidance: [line("Check its folder.")] }), `${lead} Nothing was changed.Check its folder.`],
      [restoreRefused("restore-failed", { kept: "kept.db", guidance: [line("Check its folder.")] }),
        `${lead} The ledger as it was is kept as kept.db.Check its folder.`],
    ];
    for (const [reply, text] of shown) {
      const view = await backupsPage();
      await restoreOldest(view, reply);
      assert.deepEqual(view.notice(), ["refused", text]);
      assert.deepEqual([sent(), view.restored], [[["files"]], []], "a refused restore changed nothing to drop");
      assert.ok(!view.restores()[1].disabled, "it can be tried again");
    }

    // A database that did not pass its check: the command is its own line.
    const held = await backupsPage();
    const text = "& 'C:\\N\\namisync.exe' restore ledger 'C:\\Data\\x' --database 'C:\\Data\\ledger.db'";
    await restoreOldest(held, restoreRefused("target-held-open", { guidance: [command(text)] }));
    const notice = byClass(held.root, "nami-data__notice");
    assert.equal(notice.children[0].textContent, `${lead} It did not pass its check, so its files have to be moved aside first. `
      + "Close every NamiSync window and command, then run this in PowerShell:");
    assert.deepEqual([notice.children.length, notice.children[1].tagName, notice.children[1].textContent], [2, "CODE", text]);
    assert.equal(notice.dataset.command, "true");

    // Unknown: what was read from the old ledger may no longer hold.
    for (const reply of [null, restoreRefused("restore-unconfirmed", { kept: "kept.db", guidance: [line("Keep every file.")] })]) {
      const view = await backupsPage();
      view.button("Check databases").click();
      await answer("check", CHECKED());
      await restoreOldest(view, reply);
      assert.deepEqual(view.notice(), ["refused", reply === null ? "The restore of the ledger could not be confirmed and may have "
        + "completed. Select Check databases to see what state both are in."
        : "The restore of the ledger could not be confirmed. The ledger as it was is kept as kept.db.Keep every file."]);
      assert.deepEqual([view.database()[0], view.database("history")[0].slice(0, 12), view.rows().length],
        ["Not checked since restore", "Passed check", 0], "nothing read from the old ledger is shown as the new one's");
      assert.ok(!/not restored|nothing was changed/i.test(view.notice()[1]));
      assert.deepEqual([sent(), view.restored], [[["files"]], ["ledger"]]);
    }

    dataProbe.status = {auto_prune: true};
    const history = await settingsPage();
    const toggle = walk(history.root).find(e => e.dataset.action === "auto-prune");
    assert.ok(toggle.checked);
    await history.enter("database");
    await answer("files", BACKUPS);
    history.button("Check databases").click();
    await answer("check", CHECKED());
    history.restores().at(-1).click();
    await answer("review restore", restoreReview(BACKUPS.databases[1].backups[0]));
    history.dialogs.at(-1).onConfirm();
    await answer("restore", saved);
    assert.deepEqual(history.notice(), ["refused", "History not restored. Nothing was changed.Finish or close the saved task."]);
    assert.deepEqual([sent(), history.restored, toggle.checked], [[["files"]], [], true]);
    assert.match(history.database("history")[0], /^Passed check/);
    await answer("files", BACKUPS);
    history.restores().at(-1).click();
    await answer("review restore", restoreReview(BACKUPS.databases[1].backups[0]));
    history.dialogs.at(-1).onConfirm();
    dataProbe.status = {state: "refused", reason: "settings-unavailable"};
    await answer("restore", restoreRefused("restore-unconfirmed", {auto_prune_disabled: true}));
    assert.equal(toggle.checked, false);
    assert.match(history.notice()[1], /could not be confirmed\. Automatic pruning is now off\./);

    // There was no database to keep: nothing is said to be a backup now.
    const none = await backupsPage();
    await restoreOldest(none, restoredReply({ kept: null }));
    assert.deepEqual(none.notice(), ["done", "Ledger restored."]);

    // It stands, and something needs a look.
    for (const [state, words] of [["not-recorded", "History did not record it"], ["partial", "History recorded only part of the run"]]) {
      const view = await backupsPage();
      await restoreOldest(view, restoredReply({ history: { state, problem: "its file is read-only", direction: DIRECTION } }));
      assert.equal(view.notice()[0], "attention");
      assert.ok(view.notice()[1].endsWith(`ledger.db.backup-20261220T010203456789Z. ${words} (its file is read-only). ${DIRECTION}`), view.notice()[1]);
    }
    const beside = await backupsPage();
    await restoreOldest(beside, restoredReply({ reason: "history-contract", guidance: [line("Look at History.")] }));
    assert.deepEqual([beside.notice()[0], beside.notice()[1].endsWith("The databases still need attention.Look at History.")],
      ["attention", true]);

    // The backup looked up for the confirmation.
    for (const [reply, words] of [[{ state: "gone", review: null }, "That backup is gone"],
      [{ state: "maintenance-active", review: null }, inUse], [{ state: "unavailable", review: null }, "could not be looked up"],
      [null, "could not be looked up"]]) {
      const view = await backupsPage();
      view.restores()[1].click();
      if (reply === null) await fail("review restore");
      else await answer("review restore", reply);
      assert.ok(view.notice()[1].startsWith(lead) && view.notice()[1].includes(words), view.notice()[1]);
      assert.deepEqual([view.dialogs.length, sent()], [0, [["files"]]]);
    }
  },

  // Left while a restore runs: it runs on, and returning shows it, then its
  // result; a lookup left behind asks nothing.
  async restore_leave() {
    const view = await backupsPage();
    view.restores()[1].click();
    await view.enter();
    await answer("list", listed([]));
    await answer("review restore", restoreReview());
    assert.deepEqual([view.dialogs.length, sent()], [0, []]);
    const entered = async () => {
      await view.enter("database");
      await answer("files", BACKUPS);
    };
    await entered();
    assert.equal(view.notice(), null);
    view.restores()[1].click();
    await answer("review restore", restoreReview());
    view.dialogs[0].onConfirm();
    view.leave();
    await entered();
    assert.ok(view.notice()[1].startsWith("Restoring the ledger;"));
    view.leave();
    await answer("restore", restoredReply());
    assert.deepEqual([sent(), view.restored], [[], ["ledger"]], "a page left reads nothing, and the window still hears of it");
    await entered();
    assert.ok(view.notice()[1].startsWith("Ledger restored."));
    view.restores()[1].click();
    await answer("review restore", restoreReview());
    view.dialogs.at(-1).onConfirm();
    await view.enter();
    await answer("list", listed([located(1)]));
    await answer("counts", counted());
    view.select();
    assert.ok(view.notice()[1].startsWith("Restoring the ledger;"));
    assert.deepEqual(view.offered(), [false, false]);
    view.button("Refresh").click();
    const stale = take("list");
    await answer("restore", restoredReply());
    assert.deepEqual(sent(), [["list", null]]);
    stale.resolve(listed([located(9)]));
    await answer("list", listed([located(5)]));
    await answer("counts", counted());
    assert.equal(view.cells()[0], "E:\\Folder 5");
    assert.equal(view.notice(), null);
    view.select();
    view.button("Purge…").click();
    await answer("review purge", purgeReview({ text: "E:\\Folder 5" }));
    view.dialogs.at(-1).onConfirm();
    await entered();
    assert.equal(view.button("Check databases").disabled, true);
    await answer("commit purge", done(7));
    assert.ok(view.notice()[1].startsWith("Ledger restored."));
    view.restores().at(-1).click();
    await answer("review restore", restoreReview(BACKUPS.databases[1].backups[0]));
    assert.equal(view.dialogs.at(-1).kind, "restore-history");
    view.dialogs.at(-1).onConfirm();
    await answer("restore", restoredReply({ auto_prune_disabled: false, kept: "history.db.backup-20261220T010203456789Z" }));
    assert.ok(view.notice()[1].startsWith("History restored. Automatic pruning may still be on."));
    await view.enter();
    assert.equal(view.notice()[1], "Purged 7 rows from E:\\Folder 5. History recorded the run.");
  },

  // A command keeps its exact text, whatever its paths hold; what does not show
  // is named beside it.
  async commands() {
    const view = await backupsPage();
    const text = "& 'C:\\N\\namisync.exe' check --database 'C:\\\u202eatad\\<b>\\ledger.db'";
    view.button("Check databases").click();
    await answer("check", CHECKED("damaged", "ok", [command(text), command("namisync check")]));
    const shown = walk(view.root).filter((value) => value.tagName === "CODE");
    assert.deepEqual(shown.map((value) => value.textContent), [text, "namisync check"]);
    assert.ok(shown.every((value) => value.tabIndex === 0));
    const lines = view.database().flat();
    assert.equal(lines[lines.indexOf(text) + 1], "Copy this command rather than type it: it holds characters that do not "
      + `show. With each one named, it is ${text.replace("\u202e", "⟦U+202E⟧")}`);
    assert.equal(lines[lines.indexOf("namisync check") + 1], "2026-12-19 01:02:03 · 4.00 KiB");
    let selected = null;
    document.getSelection = () => ({ selectAllChildren(node) { selected = node; } });
    shown[0].dispatch("focus");
    assertSameNode(selected, shown[0], "focus selects the whole command");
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
