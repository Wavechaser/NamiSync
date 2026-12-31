import * as bridge from "./bridge.js";
import { lease, slot } from "./read_token.js";

// A purge and a forget are the same three steps: a review, one confirmation of
// what it counted, and a commit that carries the review's token.
const STEPS = Object.freeze({
  purge: Object.freeze({ review: bridge.reviewPurge, commit: bridge.commitPurge }),
  forget: Object.freeze({ review: bridge.reviewForget, commit: bridge.commitForget }),
});

const RESTORED = Object.freeze({ state: "restored", guidance: Object.freeze([]), at: null });

// The shared owner of Locations, Database and retention in Settings:
// the page of ledger locations it shows
// with its place and the way back, each shown location's counts, the selected
// location, the files listed beside the databases, what the last check in this
// window found of each database, and the one action in progress (purge, forget,
// check, backup or restore) with what the last one came to.
//
// Reads lease "data-read", renewed by each entry, page move and Refresh, and
// count only while the page shows, so an older reply drops. Counts are read one
// location at a time, the selected one first, because a large location's take
// part of a second. Only the automatic prune status repeats, while it runs.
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
  // Keep the cursor's instance even if a failed page read leaves no rows.
  const list = { query: "", after: null, earlier: [], instance: null, page: null, state: "idle", reason: null, delayed: false };
  // Each shown location's counts, by id.
  let counts = new Map();
  let selected = null;
  let leftovers = { state: "idle", databases: null, delayed: false };
  // A draft keeps invalid text local. Only the saved pair can reach review.
  let saved = null;
  let draft = null;
  let saving = null;
  let daysMessage = "";
  let automatic = null;
  let last = null;
  let stopped = null;
  let shortenedFrom = null;
  let statusRequest = 0;
  let pruneRunning = false;
  // Each database's last check here, by role. A possible restore clears it.
  let checks = Object.freeze({ ledger: null, history: null });
  // The action in progress: {kind, step}, step "review", "confirm" or "commit",
  // with a purge's or forget's {id, text} or a restore's {role, name}; and
  // what the last one came to.
  let action = null;
  // Each page keeps its own result until shown. Working on the other page
  // must not erase an unseen result or put its directions beside the wrong controls.
  const results = { locations: null, database: null, settings: null };

  const shownLocations = () => list.page?.locations ?? [];
  const locationOf = (id) => shownLocations().find((location) => location.location_id === id) ?? null;

  function publish(statusOnly = false) {
    const result = results[nav.location.page];
    if (result && action === null) result.shown = true;
    const listed = list.state === "listed";
    const row = (location) => Object.freeze({ ...location, ...counts.get(location.location_id) });
    const rows = shownLocations().map(row);
    render(Object.freeze({
      list: Object.freeze({
        query: list.query, state: list.state, reason: list.reason, rows: Object.freeze(rows),
        previous: list.earlier.length > 0, next: listed && list.page.next_after !== null,
      }),
      database: nav.location.page === "database",
      settings: nav.location.page === "settings",
      selected: rows.find((location) => location.location_id === selected) ?? null,
      leftovers: Object.freeze({ ...leftovers }),
      checks,
      retention: Object.freeze({
        draft, errors: Object.freeze(dayErrors()), message: daysMessage, saving: saving !== null,
        automatic, last, stopped, shortened: shortenedFrom !== null,
      }),
      delayed: list.delayed,
      action: action === null ? null : Object.freeze({ ...action }),
      outcome: result?.value ?? null,
    }), statusOnly);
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

  function replaced() {
    Object.assign(list, { after: null, earlier: [], instance: null, page: null, state: "replaced", reason: null, delayed: false });
    counts.clear();
    selected = null;
    publish();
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
        const reply = await bridge.readLocationCounts(id, list.instance);
        value = { state: reply.state, reason: reply.reason, counts: reply.counts };
      } catch {
        value = { state: "failed" };
      }
      if (!live()) return;
      if (value.state === "replaced") {
        replaced();
        break;
      }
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
      reply = await bridge.listLocations(list.after, list.after === null ? null : list.instance, () => {
        if (!live()) return;
        list.delayed = true;
        publish();
      }, list.query);
    } catch (error) {
      reply = { state: error instanceof RangeError ? "invalid-query" : "failed", reason: null, page: null };
    }
    if (!live()) return;
    if (reply.state === "replaced") return replaced();
    // The page's last location was forgotten: show the page before it.
    if (reply.state === "listed" && reply.page.locations.length === 0 && list.earlier.length > 0) {
      list.after = list.earlier.pop();
      await readList(live);
      return;
    }
    if (reply.page) {
      if (list.instance !== reply.page.ledger_instance) selected = null;
      list.instance = reply.page.ledger_instance;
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

  function dayErrors() {
    const errors = {};
    if (!draft) return errors;
    for (const [key, text] of Object.entries(draft)) {
      if (!/^\d+$/.test(text) || Number(text) < 1 || Number(text) > bridge.MAX_KEEP_DAYS) {
        errors[key] = "Enter a whole number from 1 to 18,250.";
      }
    }
    if (!Object.keys(errors).length && Number(draft.changes_days) < Number(draft.all_details_days)) {
      errors.changes_days = "Keep changes at least as long as all details.";
    }
    return errors;
  }

  function rememberDays(days) {
    saved = days;
    if (shortenedFrom && days.all_details_days >= shortenedFrom.all_details_days
        && days.changes_days >= shortenedFrom.changes_days) shortenedFrom = null;
  }

  function showDays(days) {
    rememberDays(days);
    draft = Object.freeze({ all_details_days: String(days.all_details_days), changes_days: String(days.changes_days) });
  }

  async function readStatus() {
    if (nav.location.page !== "settings") return;
    const request = ++statusRequest;
    const current = () => request === statusRequest && nav.location.page === "settings";
    const poll = () => setTimeout(() => { if (current()) void readStatus(); }, 250);
    let status;
    try {
      status = await bridge.readPruneStatus();
    } catch {
      // A missed read says nothing about the setting or a running pass.
    }
    if (!current()) return;
    if (!status || status.state === "refused") {
      if (pruneRunning) poll();
      return;
    }
    automatic = status.auto_prune;
    if (automatic) shortenedFrom = null;
    pruneRunning = status.running;
    if (pruneRunning) poll();
    else {
      last = status.last;
      stopped = automatic ? status.stopped : null;
    }
    publish(true);
  }

  async function readDays(live) {
    if (saving) return;
    const before = draft;
    const current = () => live() && draft === before && !saving && action?.kind !== "prune";
    daysMessage = "";
    try {
      const days = await bridge.readPruneDays();
      if (!current()) return;
      if (days.state === "refused") {
        saved = draft = null;
        daysMessage = days.direction;
      } else showDays(days);
    } catch {
      if (!current()) return;
      daysMessage = "Could not read the saved days. Select Refresh.";
    }
    publish();
  }

  function editDay(key, value) {
    if (!draft || action?.kind === "prune") return;
    draft = Object.freeze({ ...draft, [key]: value });
    daysMessage = "";
    publish();
  }

  // A blur immediately before a click and an Enter before blur share the write.
  async function saveDays() {
    const asked = draft;
    if (!asked || Object.keys(dayErrors()).length) return false;
    // Both fields may have changed while a pair was invalid. Save the one
    // that makes a valid intermediate pair first.
    while (draft === asked) {
      if (saving) {
        if (!await saving) return false;
        continue;
      }
      const all = Number(asked.all_details_days);
      const changes = Number(asked.changes_days);
      if (all === saved.all_details_days && changes === saved.changes_days) return true;
      const key = all !== saved.all_details_days && all <= saved.changes_days ? "all_details_days" : "changes_days";
      saving = writeDay(key, Number(asked[key]));
      publish();
      if (!await saving) return false;
    }
    return false;
  }

  async function writeDay(key, value) {
    const other = key === "changes_days" ? "all_details_days" : "changes_days";
    let reply;
    let lost = false;
    try {
      reply = await bridge.savePruneDays({ [key]: value });
    } catch {
      // The write may have reached disk. Keep the draft even if the read fails.
      lost = true;
      try { reply = await bridge.readPruneDays(); } catch { /* unknown */ }
    }
    saving = null;
    if (!reply || reply.state === "refused") {
      daysMessage = reply ? (lost ? "Save unconfirmed. " : "Not saved. ") + reply.direction
        : "Could not confirm the save or read the saved days. Select Refresh.";
      publish();
      return false;
    }
    const conflict = reply.state === "conflict";
    const previous = saved;
    rememberDays(conflict ? reply.days : reply);
    if (automatic && (saved.all_details_days < previous.all_details_days || saved.changes_days < previous.changes_days)) {
      shortenedFrom = previous;
      automatic = false;
      stopped = null;
    }
    void readStatus();
    const changed = previous[other] !== saved[other];
    if (changed) {
      // Invalidate the press and any waiting click. Keep an independent
      // edit in the other field and show its saved value alongside it.
      const text = Number(draft[other]) === previous[other] ? String(saved[other]) : draft[other];
      draft = Object.freeze({ ...draft, [other]: text });
    }
    const days = n => `${n.toLocaleString("en-US")} day${n === 1 ? "" : "s"}`;
    const inEffect = `${days(saved.all_details_days)} for all details and ${days(saved.changes_days)} for changes are in effect.`;
    daysMessage = conflict ? `Not saved. The limits conflict. ${inEffect}`
      : lost ? (saved[key] === value ? `Save reply lost. ${inEffect}` : `Not saved. ${inEffect}`)
        : changed ? `The other limit changed. ${inEffect}` : "";
    publish();
    return !lost && !conflict;
  }

  async function toggleAutoPrune() {
    if (action || automatic === null || nav.location.page !== "settings") return;
    if (!automatic) return prune(true);
    const attempt = { kind: "prune", step: "disable", delayed: false };
    begin(attempt);
    try {
      const reply = await bridge.savePruneDays({ auto_prune: false });
      if (reply.state === "refused") daysMessage = reply.direction;
      else {
        automatic = false;
        stopped = null;
      }
    } catch {
      daysMessage = "Could not confirm the change. Select Refresh.";
    }
    action = null;
    publish();
    void readStatus();
  }

  async function prune(enable = false) {
    const asked = draft;
    const live = lease(reads);
    const page = nav.location.page;
    if (action || !asked) return;
    // Only Settings can commit an edit. Database reviews the saved limits.
    if (page === "settings") {
      if (!await saveDays()) return;
    } else if (page !== "database" || enable || saving || daysMessage) return;
    if (action || !live() || nav.location.page !== page || draft !== asked) return;
    daysMessage = "";
    return review({ kind: "prune", days: saved, enable });
  }

  // Everything the page shows, read afresh at the place it is at.
  function refresh() {
    const live = renewed();
    const page = nav.location.page;
    if (page === "database" || page === "settings") {
      if (action?.kind !== "prune") void readDays(live);
      if (page === "database") void readLeftovers(live);
      else {
        publish();
        void readStatus();
      }
    }
    else void readList(live);
  }

  // Entering the page from another one: its first page of locations. A review
  // left behind is dropped, and so is an outcome already shown.
  function enter() {
    if (action?.step === "review") action = null;
    const page = nav.location.page;
    if (page === "settings") bridge.onTaskSettled(readStatus);
    if (results[page]?.shown) results[page] = null;
    Object.assign(list, { after: null, earlier: [], page: null, state: "idle", delayed: false });
    refresh();
  }

  function search(query) {
    if (nav.location.page !== "locations" || query === list.query) return;
    selected = null;
    Object.assign(list, { query, after: null, earlier: [], page: null });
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

  function settled(value) {
    results[action.page] = { value: Object.freeze(value), shown: false };
    action = null;
    publish();
  }

  function begin(attempt) {
    attempt.page = nav.location.page;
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
    if (list.state !== "listed" || !counts.has(id)) return;
    settleCounts(id);
    publish();
    const live = lease(reads);
    void countLocations(() => live() && nav.location.page === "locations");
  }

  function start(kind) {
    const location = locationOf(selected);
    if (action !== null || location === null || nav.location.page !== "locations"
        || counts.get(selected).state === "gone") return;
    return review({ kind, id: selected, text: location.text });
  }

  function restore(role, name) {
    const database = leftovers.databases?.find((item) => role === item.role);
    if (action !== null || nav.location.page !== "database"
        || !database?.backups.some((item) => item.name === name)) return;
    return review({ kind: "restore", role, name });
  }

  function remove(role, file) {
    const database = leftovers.databases?.find((item) => role === item.role);
    if (action !== null || nav.location.page !== "database"
        || !file.deletion || !(database?.backups.includes(file) || database?.temporaries.includes(file))) return;
    const attempt = { kind: "delete", step: "confirm", role, token: file.deletion, temporary: !!file.kind, delayed: false };
    begin(attempt);
    ask(attempt, { ...file, role });
  }

  async function review(target) {
    const { kind, role, name, id, text } = target;
    const attempt = { ...target, step: "review", delayed: false };
    begin(attempt);
    let reply = null;
    try {
      const delayed = () => delay(attempt);
      reply = kind === "restore" ? await bridge.reviewRestore(role, name, delayed)
        : kind === "prune" ? await bridge.reviewPrune(target.days, delayed)
        : await STEPS[kind].review(id, delayed);
    } catch {
      // An unreadable review cannot be confirmed.
    }
    if (action !== attempt) return;
    if (nav.location.page !== attempt.page) {
      action = null;
      return;
    }
    if (reply?.state !== "reviewed") {
      if (kind === "prune") {
        settled({ kind, ...(reply ?? { state: "review-failed" }) });
        return;
      }
      const gone = reply?.state === "gone";
      if (kind === "restore") {
        const reason = { gone: "backup-gone", "maintenance-active": "database-in-use" }[reply?.state] ?? "review-failed";
        settled({ kind, role, state: "refused", reason, guidance: [], kept: null });
        relist();
      } else {
        settled({ ...target, ...(gone ? { state: "refused", refusal: "unknown-location" }
          : { state: "unreadable", reason: reply?.reason ?? null }) });
        if (gone) reread(id, true);
      }
      return;
    }
    const { review } = reply;
    if (target.enable && !review.stage_one.runs && !review.stage_two.runs) {
      return commit(attempt, review.token);
    }
    if (kind === "prune" && !review.stage_one.runs && !review.stage_two.runs && !review.reclaimable_bytes) {
      settled({ kind, state: "nothing" });
      return;
    }
    if (id !== undefined && review.text !== text) {
      settled({ ...target, state: "moved" });
      reread(id, true);
      return;
    }
    if (kind === "purge" && review.rows === 0) {
      settled({ ...target, state: "nothing" });
      reread(id, false);
      return;
    }
    attempt.step = "confirm";
    attempt.delayed = false;
    publish();
    ask(attempt, target.enable ? { ...review, enable: true } : review);
  }

  function ask(attempt, review) {
    const { kind, role } = attempt;
    const dialog = attempt.temporary ? "delete-temporary" : kind === "restore" ? `restore-${role}` : kind;
    confirm(dialog, review, {
      onCancel() {
        if (action !== attempt || attempt.step !== "confirm") return;
        action = null;
        publish();
      },
      onConfirm() {
        if (action === attempt && attempt.step === "confirm") void commit(attempt, review.token);
      },
    });
  }

  function delay(attempt) {
    if (action !== attempt) return;
    attempt.delayed = true;
    publish();
  }

  async function commit(attempt, token) {
    const { kind, id, text, role, name } = attempt;
    attempt.step = "commit";
    publish();
    let reply = null;
    try {
      const delayed = () => delay(attempt);
      reply = kind === "delete" ? await bridge.deleteDatabaseFile(role, attempt.token, delayed)
        : kind === "restore" ? await bridge.restoreDatabase(role, name, delayed)
        : kind === "prune" ? await bridge.commitPrune(token, delayed, attempt.enable ? attempt.days : null)
        : await STEPS[kind].commit(id, token, delayed);
    } catch {
      // A lost reply may follow a commit. Reread without replay.
    }
    if (kind === "delete") {
      settled({ kind, role, temporary: attempt.temporary, state: reply?.state ?? "unconfirmed" });
      relist();
      return;
    }
    if (kind === "prune") {
      if (reply?.state === "done") stopped = null;
      if (attempt.enable) {
        automatic = reply?.enabled === true;
        if (automatic) shortenedFrom = null;
      }
      settled({ kind, enable: attempt.enable, ...(reply ?? { state: "unconfirmed" }) });
      void readStatus();
      if (!reply || reply.stage_one?.runs || reply.stage_two?.runs) afterRestore("history");
      return;
    }
    if (kind === "restore") {
      finishRestore(role, reply);
      return;
    }
    const result = reply === null ? { state: "unconfirmed" }
      : reply.state === "done" ? { state: "done", ...reply.result }
      : { state: "refused", refusal: reply.refusal, ...taskNames(reply) };
    settled({ kind, id, text, ...result });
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
      action = null;
      publish();
    } else settled({ kind: "check", state: reply?.state ?? "unconfirmed" });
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
    relist();
  }

  function finishRestore(role, reply) {
    const replaced = reply === null || reply.state === "done" || reply.reason === "restore-unconfirmed";
    if (role === "history" && replaced && reply !== null) {
      stopped = null;
      if (reply.auto_prune_disabled !== false) automatic = false;
    }
    if (replaced) {
      checks = Object.freeze({ ...checks, [role]: RESTORED });
      if (role === "ledger") {
        Object.assign(list, { after: null, earlier: [], page: null, state: "idle", reason: null });
        counts = new Map();
        selected = null;
      }
    }
    settled({ kind: "restore", role,
      ...(reply === null ? { state: "unconfirmed" } : { ...reply, ...taskNames(reply) }) });
    if (replaced && role === "ledger" && nav.location.page === "locations") refresh();
    else relist();
    if (replaced) afterRestore(role);
    if (replaced && role === "history") void readStatus();
  }

  publish();
  return Object.freeze({
    enter, refresh, search, next, previous, select, editDay, saveDays, prune, toggleAutoPrune,
    purge: () => start("purge"), forget: () => start("forget"), check, backup, restore, remove,
  });
}
