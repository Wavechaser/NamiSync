import * as bridge from "./bridge.js";
import { lease, slot } from "./read_token.js";

// A purge and a forget are the same three steps: a review, one confirmation of
// what it counted, and a commit that carries the review's token.
const STEPS = Object.freeze({
  purge: Object.freeze({ review: bridge.reviewPurge, commit: bridge.commitPurge }),
  forget: Object.freeze({ review: bridge.reviewForget, commit: bridge.commitForget }),
});

const RESTORED = Object.freeze({ state: "restored", guidance: Object.freeze([]), at: null });

// The shared owner of Locations and Database (M2-B3a): the page of ledger locations it shows
// with its place and the way back, each shown location's counts, the selected
// location, the files listed beside the databases, what the last check in this
// window found of each database, and the one action in progress (purge, forget,
// check, backup or restore) with what the last one came to.
//
// Reads lease "data-read", renewed by each entry, page move and Refresh, and
// count only while the page shows, so an older reply drops. Counts are read one
// location at a time, the selected one first, because a large location's take
// part of a second. Nothing polls and no read repeats by itself.
//
// A purge or forget acts on exactly what its review returned: the confirmation
// names the review's own location and the commit sends that review's id and
// token, which the ledger checks inside its transaction. A review naming
// another place than the row it was asked from (the ledger changed under the
// list) is never confirmed; the list is read again instead. Leaving the page
// drops a review; a commit runs on, and its result shows on return.
//
// A check, a backup and a restore (M2-B3b) are no task and poll nothing: the
// reply says what each came to, and a lost one is never sent again. A restore
// looks its backup up again for the confirmation, and the service does once
// more as it runs. A check's finding is kept for the window's life, with its
// time, until a restore replaces that database, or may have; the page then
// says that it has not been checked since.
// afterRestore(role) tells the rest of the window then.
//
// confirm(kind, review, {onConfirm, onCancel}) shows the confirmation;
// taskName(id) names an open task, or answers null. render(model) receives a
// frozen model of what to show.
export function createDataCommands({ nav, render, confirm, taskName, afterRestore }) {
  if (![render, confirm, taskName, afterRestore, nav?.go].every((value) => typeof value === "function")) {
    throw new TypeError("Data commands need navigation, a render callback, a confirmation, task names and afterRestore");
  }
  const reads = slot("data-read");
  // after: the cursor of the page shown or asked for (null: the first page);
  // earlier: the cursors of the pages Next left, nearest last.
  const list = { after: null, earlier: [], page: null, state: "idle", reason: null, delayed: false };
  // Each shown location's counts, by id.
  let counts = new Map();
  let selected = null;
  let leftovers = { state: "idle", databases: null, delayed: false };
  // Each database's last check here, by role: {state, guidance, at}; state
  // "restored" when a restore replaced it since, or may have.
  let checks = Object.freeze({ ledger: null, history: null });
  // The action in progress: {kind, step}, step "review", "confirm" or "commit",
  // with a purge's or forget's {id, text} or a restore's {role, name}; and
  // what the last one came to.
  let action = null;
  // Each page keeps its own result until shown. Working on the other page
  // must not erase an unseen result or put its directions beside the wrong controls.
  const results = { locations: null, database: null };

  const shownLocations = () => list.page?.locations ?? [];
  const locationOf = (id) => shownLocations().find((location) => location.location_id === id) ?? null;

  function publish() {
    const result = results[nav.location.page];
    if (result && action === null) result.shown = true;
    const listed = list.state === "listed";
    const row = (location) => Object.freeze({ ...location, ...counts.get(location.location_id) });
    const rows = shownLocations().map(row);
    render(Object.freeze({
      list: Object.freeze({
        state: list.state, reason: list.reason, rows: Object.freeze(rows),
        previous: list.earlier.length > 0, next: listed && list.page.next_after !== null,
      }),
      database: nav.location.page === "database",
      selected: rows.find((location) => location.location_id === selected) ?? null,
      leftovers: Object.freeze({ ...leftovers }),
      checks,
      delayed: list.delayed,
      action: action === null ? null : Object.freeze({ ...action }),
      outcome: result?.value ?? null,
    }));
  }

  function renewed() {
    reads.renew();
    const live = lease(reads);
    const page = nav.location.page;
    return () => live() && nav.location.page === page;
  }

  function settleCounts(id, value) {
    counts.set(id, { state: "waiting", reason: null, counts: null, ...value });
  }

  // Counts every waiting location of the shown page, one at a time.
  let counting = null;
  async function countLocations(live) {
    if (counting !== null && counting()) return;
    counting = live;
    while (live()) {
      const waiting = shownLocations().map((location) => location.location_id)
        .filter((id) => counts.get(id).state === "waiting");
      const id = waiting.includes(selected) ? selected : waiting[0];
      if (id === undefined) break;
      settleCounts(id, { state: "reading" });
      const asked = counts.get(id);
      publish();
      let value;
      try {
        const reply = await bridge.readLocationCounts(id);
        value = { state: reply.state, reason: reply.reason, counts: reply.counts };
      } catch {
        value = { state: "failed" };
      }
      if (!live()) return;
      // Set waiting again while this read ran (a purge or forget ended): the
      // reply may hold what was there before, so count it once more.
      if (counts.get(id) !== asked) continue;
      settleCounts(id, value);
      publish();
    }
    if (counting === live) counting = null;
  }

  // A page move keeps the shown page until its reply replaces it.
  async function readList(live) {
    Object.assign(list, { state: "reading", reason: null, delayed: false });
    publish();
    let reply;
    try {
      reply = await bridge.listLocations(list.after, () => {
        if (!live()) return;
        list.delayed = true;
        publish();
      });
    } catch {
      reply = { state: "failed", reason: null, page: null };
    }
    if (!live()) return;
    // The page's last location was forgotten: show the page before it.
    if (reply.state === "listed" && reply.page.locations.length === 0 && list.earlier.length > 0) {
      list.after = list.earlier.pop();
      await readList(live);
      return;
    }
    Object.assign(list, { page: reply.page, state: reply.state, reason: reply.reason, delayed: false });
    counts = new Map();
    for (const location of shownLocations()) settleCounts(location.location_id);
    if (locationOf(selected) === null) selected = null;
    publish();
    await countLocations(live);
  }

  // The last listing stays shown until the next one replaces it.
  async function readLeftovers(live) {
    const asked = { state: "reading", databases: leftovers.databases, delayed: false };
    leftovers = asked;
    publish();
    let next;
    try {
      const reply = await bridge.listDatabaseLeftovers(() => {
        if (!live() || leftovers !== asked) return;
        asked.delayed = true;
        publish();
      });
      next = { state: "listed", databases: reply.databases, delayed: false };
    } catch {
      next = { state: "failed", databases: null, delayed: false };
    }
    if (!live() || leftovers !== asked) return;
    leftovers = next;
    publish();
  }

  // Everything the page shows, read afresh at the place it is at.
  function refresh() {
    const live = renewed();
    if (nav.location.page === "database") void readLeftovers(live);
    else void readList(live);
  }

  // Entering the page from another one: its first page of locations. A review
  // left behind is dropped, and so is an outcome already shown.
  function enter() {
    if (action?.step === "review") action = null;
    const page = nav.location.page;
    if (results[page]?.shown) results[page] = null;
    Object.assign(list, { after: null, earlier: [], page: null, state: "idle", delayed: false });
    refresh();
  }

  function next() {
    if (list.state !== "listed" || list.page.next_after === null) return;
    list.earlier.push(list.after);
    list.after = list.page.next_after;
    refresh();
  }

  function previous() {
    if (list.state === "reading" || list.earlier.length === 0) return;
    list.after = list.earlier.pop();
    refresh();
  }

  function select(id) {
    if (locationOf(id) === null || selected === id) return;
    selected = id;
    publish();
  }

  function settle(kind, id, text, value) {
    settled({ kind, id, text, ...value });
  }

  function settled(value) {
    action = null;
    const page = STEPS[value.kind] ? "locations" : "database";
    results[page] = { value: Object.freeze(value), shown: false };
  }

  function begin(attempt) {
    action = attempt;
    results[nav.location.page] = null;
    publish();
  }

  const taskNames = (reply) => ({
    otherTasks: reply.other_tasks,
    tasks: Object.freeze(reply.task_ids.map((task) => taskName(task) ?? "a task")),
  });

  // Shows what an ended purge or forget left: the location counted again, or
  // the list read again when it may hold the location no more.
  function reread(id, relist) {
    if (nav.location.page !== "locations") return;
    if (relist) {
      refresh();
      return;
    }
    if (!counts.has(id)) return;
    settleCounts(id);
    publish();
    const live = lease(reads);
    void countLocations(() => live() && nav.location.page === "locations");
  }

  // One purge or forget at a time, for the selected location.
  async function start(kind) {
    const location = locationOf(selected);
    if (action !== null || location === null || nav.location.page !== "locations"
        || counts.get(selected).state === "gone") return;
    const { location_id: id, text } = location;
    const attempt = { kind, id, text, step: "review", delayed: false };
    begin(attempt);
    let reply = null;
    try {
      reply = await STEPS[kind].review(id, () => delay(attempt));
    } catch {
      // Worded below as a review that could not be read.
    }
    // The page was left while the review ran, even if it shows again: nothing
    // to confirm, or to say.
    if (action !== attempt) return;
    if (nav.location.page !== "locations") {
      action = null;
      return;
    }
    if (reply?.state !== "reviewed") {
      const gone = reply?.state === "gone";
      settle(kind, id, text, gone ? { state: "refused", refusal: "unknown-location" }
        : { state: "unreadable", reason: reply?.reason ?? null });
      publish();
      if (gone) reread(id, true);
      return;
    }
    const { review } = reply;
    if (review.text !== text) {
      settle(kind, id, text, { state: "moved" });
      publish();
      reread(id, true);
      return;
    }
    if (kind === "purge" && review.rows === 0) {
      settle(kind, id, text, { state: "nothing" });
      publish();
      reread(id, false);
      return;
    }
    attempt.step = "confirm";
    attempt.delayed = false;
    publish();
    confirm(kind, review, {
      onCancel() {
        action = null;
        publish();
      },
      onConfirm() { void commit(attempt, review.token); },
    });
  }

  function delay(attempt) {
    if (action !== attempt) return;
    attempt.delayed = true;
    publish();
  }

  async function commit(attempt, token) {
    const { kind, id, text } = attempt;
    attempt.step = "commit";
    publish();
    let reply = null;
    try {
      reply = await STEPS[kind].commit(id, token, () => delay(attempt));
    } catch {
      // Whether the delete committed is unknown, so the page looks again.
    }
    if (reply === null) settle(kind, id, text, { state: "unconfirmed" });
    else if (reply.state === "done") settle(kind, id, text, { state: "done", ...reply.result });
    else {
      settle(kind, id, text, { state: "refused", refusal: reply.refusal, ...taskNames(reply) });
    }
    publish();
    reread(id, kind === "forget" || reply === null || reply.refusal === "unknown-location");
  }

  // The backups and temporaries as an ended check, backup or restore left them.
  function relist() {
    if (nav.location.page !== "database") return;
    const live = lease(reads);
    void readLeftovers(() => live() && nav.location.page === "database");
  }

  async function check() {
    if (action !== null || nav.location.page !== "database") return;
    const attempt = { kind: "check", step: "commit", delayed: false };
    begin(attempt);
    let reply = null;
    try {
      reply = await bridge.checkDatabases(() => delay(attempt));
    } catch {
      // Nothing changed, but what it found is unknown.
    }
    if (reply?.state === "checked") {
      const at = new Date().toISOString();
      checks = Object.freeze(Object.fromEntries(
        reply.databases.map(({ role, ...found }) => [role, Object.freeze({ ...found, at })])));
    }
    settled({
      kind: "check", state: reply?.state ?? "unconfirmed",
      unsound: Object.freeze((reply?.databases ?? []).filter(({ state }) => state !== "ok").map(({ role }) => role)),
    });
    publish();
  }

  async function backup() {
    if (action !== null || nav.location.page !== "database") return;
    const attempt = { kind: "backup", step: "commit", delayed: false };
    begin(attempt);
    let reply = null;
    try {
      reply = await bridge.backUpDatabases(() => delay(attempt));
    } catch {
      // A backup may have been made, so the listing is read again either way.
    }
    settled({ kind: "backup", ...(reply ?? { state: "unconfirmed" }) });
    publish();
    relist();
  }

  // One listed backup, by its role and name; both are resolved again.
  async function restore(role, name) {
    const listed = leftovers.databases?.find((database) => role === database.role)
      ?.backups.find((item) => item.name === name);
    if (action !== null || listed === undefined || nav.location.page !== "database") return;
    const attempt = { kind: "restore", role, name, step: "review", delayed: false };
    begin(attempt);
    let reply = null;
    try {
      reply = await bridge.reviewRestore(role, name, () => delay(attempt));
    } catch {
      // Worded as a backup that could not be looked up.
    }
    if (action !== attempt) return;
    if (nav.location.page !== "database") {
      action = null;
      return;
    }
    if (reply?.state !== "reviewed") {
      const reason = { gone: "backup-gone", "maintenance-active": "database-in-use" }[reply?.state] ?? "review-failed";
      settled({ kind: "restore", role, state: "refused", reason, guidance: [], kept: null });
      publish();
      relist();
      return;
    }
    attempt.step = "confirm";
    attempt.delayed = false;
    publish();
    confirm(`restore-${role}`, reply.review, {
      onCancel() {
        action = null;
        publish();
      },
      onConfirm() { void commitRestore(attempt); },
    });
  }

  async function commitRestore(attempt) {
    const { role, name } = attempt;
    attempt.step = "commit";
    publish();
    let reply = null;
    try {
      reply = await bridge.restoreDatabase(role, name, () => delay(attempt));
    } catch {
      // Whether the database was replaced is unknown.
    }
    settled({
      kind: "restore", role,
      ...(reply === null ? { state: "unconfirmed" } : { ...reply, ...taskNames(reply) }),
    });
    if (reply !== null && reply.state !== "done" && reply.reason !== "restore-unconfirmed") {
      publish();
      relist();
      return;
    }
    // Replaced, or it may be: nothing read from the old one is shown as the new one's.
    checks = Object.freeze({ ...checks, [role]: RESTORED });
    if (role === "ledger") {
      Object.assign(list, { after: null, earlier: [], page: null, state: "idle", reason: null });
      counts = new Map();
      selected = null;
    }
    publish();
    if (role === "ledger" && nav.location.page === "locations") refresh();
    else relist();
    afterRestore(role);
  }

  publish();
  return Object.freeze({
    enter, refresh, next, previous, select,
    purge: () => start("purge"), forget: () => start("forget"), check, backup, restore,
  });
}
