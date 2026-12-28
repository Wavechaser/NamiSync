import * as bridge from "./bridge.js";
import { historyTime } from "./format.js";
import { lease, slot } from "./read_token.js";

// What Open in Setup enters for a run (M2-B6 O3): a sync run's recorded source
// and target, display text re-entered as typed input, and its labeled time;
// null for another kind or a sync run History holds no folder for on either
// side. Nothing else of the run goes to Setup: no id, option or plan.
export function setupEntry(run) {
  if (run?.activity_kind !== "sync" || run.source_context === null || run.target_context === null) return null;
  return Object.freeze({
    source: run.source_context, target: run.target_context,
    when: historyTime(run).description.toLowerCase(),
  });
}

// How far back Newer can go: the cursors of the newer pages left behind by
// Older, at most this many. Beyond it the oldest is dropped, and Newest still
// returns to the first page.
export const NEWER_PAGES = 64;

// The History page's one owner (M2-B6): the activity filter and time range,
// the run page it shows with its place and the way back to newer pages, and
// the selected run's summary, its item page and the traversal's watermark. The
// selected run itself is navigation's (location.run); the days the range was
// chosen as are the page's (history.js). It holds one run page and one item
// page at a time, each replaced by the next reply, never accumulated. Every
// read leases "history-read", renewed by each list read, each new traversal of
// a run, Back and each entry, so a filter or range change, a list place,
// another run, Refresh or a later visit drops an older reply; a reply arriving
// while another page shows
// is dropped too. The view token is not leased: the automatic fallback when the
// selected task is dropped renews it without leaving History. A later item page
// renews nothing: the page controls wait for the page shown, so it never
// overlaps another item read, and the summary read beside it stays current. No
// read repeats by itself and nothing polls: a
// failure ends that read with Refresh, and only the user's action sends
// another. Run detail shows the committed prefix under the watermark its first
// page captured, stops where a page reports no more, and Refresh starts a new
// traversal without one. render(model) receives a frozen model of what to show.
// It also owns the note editor (M2-B11, below) and, for a run entered from a
// task's Previous run, that task as the place Back returns to (origin, below).
// openInSetup(entry, report) creates a new task whose Setup takes a sync run's
// recorded folders as typed text (app.js), reports its delays and refusals and
// answers when it ends. taskOpen(taskId) says whether a task is in the task
// list and showTask(taskId) returns to that task's page.
export function createHistoryCommands({ nav, render, openInSetup, taskOpen, showTask }) {
  if (typeof nav?.go !== "function" || [render, openInSetup, taskOpen, showTask].some((value) => typeof value !== "function")) {
    throw new TypeError("History commands need navigation, a render callback, Open in Setup and the open tasks");
  }
  const reads = slot("history-read");
  let filter = Object.freeze([]);
  // The run list's time range: UTC instants, since inclusive and until
  // exclusive, each null for no bound.
  let range = Object.freeze({ since: null, until: null });
  // after: the cursor of the page shown or asked for (null: the first page);
  // newer: the cursors of the newer pages Older left, nearest last.
  const list = { after: null, newer: [], page: null, state: "idle", reason: null, delayed: false };
  let detail = emptyDetail(null);
  // Open in Setup's attempt: the run it was asked from, whether it still runs
  // (one at a time) and the last cause it reported, shown with that run only.
  let opening = null;
  // The one note editor: the run it belongs to; base, the stored note a save
  // replaces, as a reply gave it (null: none); the draft; its state ("editing",
  // "saving", or how the last save ended) with that save's direction and delay.
  // It shows with its run only and outlives a move away from it; editing
  // another run's note replaces it, but not while a save runs, so the save's
  // result always has its editor.
  let editor = null;
  // The id of the task whose Previous run entered History, for that visit to
  // that run: any other entry ends it, as does the task leaving the list.
  // Refresh and the run's item pages keep it.
  let origin = null;
  function currentOrigin() {
    if (origin !== null && !taskOpen(origin)) origin = null;
    return origin;
  }

  // wanted: the item page the user last asked for, which Refresh returns to.
  function emptyDetail(token, wanted = 0) {
    return {
      token, summary: null, summaryState: token === null ? "idle" : "reading", summaryReason: null, summaryDelayed: false,
      page: null, itemState: token === null ? "idle" : "reading", itemReason: null, itemDelayed: false, index: 0, through: null, removed: null,
      wanted,
    };
  }

  function pageSize() { return bridge.HISTORY_ITEM_PAGE_SIZE; }

  function publish() {
    const run = nav.location.run;
    const listed = list.state === "listed";
    const shown = detail.token === run ? detail : emptyDetail(run);
    const pages = shown.through === null ? null : Math.ceil(shown.through / pageSize());
    const itemsListed = shown.itemState === "listed";
    render(Object.freeze({
      filter,
      range,
      run,
      backToTask: currentOrigin() !== null,
      delayed: run === null ? list.delayed : shown.summaryDelayed || shown.itemDelayed,
      list: Object.freeze({
        state: list.state, reason: list.reason,
        runs: Object.freeze([...(list.page?.runs ?? [])]),
        older: listed && list.page.next_cursor !== null,
        newer: list.newer.length > 0,
        newest: list.after !== null,
      }),
      detail: run === null ? null : Object.freeze({
        summary: shown.summary, summaryState: shown.summaryState, summaryReason: shown.summaryReason,
        itemState: shown.itemState, itemReason: shown.itemReason,
        items: Object.freeze([...(shown.page?.items ?? [])]),
        index: shown.index, pages, through: shown.through, size: pageSize(),
        previous: itemsListed && shown.index > 0,
        next: itemsListed && shown.page.has_more,
        last: itemsListed && pages !== null && shown.index < pages - 1,
        setup: Object.freeze({
          offered: shown.summaryState === "found" && setupEntry(shown.summary) !== null,
          running: opening?.running === true,
          message: opening?.run === run ? opening.message : null,
        }),
        note: noteModel(shown),
      }),
    }));
  }

  // The stored note is the summary's; without one, only what a save that found
  // another note was told. moved: the stored note is neither the one the draft
  // began from nor the draft.
  function noteModel(shown) {
    const own = editor?.run === shown.token ? editor : null;
    const read = shown.summaryState === "found";
    const stored = read ? shown.summary.note : own?.state === "changed" ? own.base : null;
    return Object.freeze({
      stored,
      offered: read && own === null,
      waiting: editor?.state === "saving",
      editing: own === null ? null : Object.freeze({
        text: own.text, state: own.state, direction: own.direction, delayed: own.delayed,
        limit: bridge.HISTORY_NOTE_CHARACTERS, length: [...own.text].length,
        moved: read && stored !== own.base && (stored ?? "") !== own.text,
        savable: savable(shown.token),
      }),
    });
  }

  // Whether this run's draft can be sent now: not while a save runs, nor for a
  // run History does not hold.
  function savable(run) {
    return editor?.run === run && !["saving", "unknown-run"].includes(editor.state);
  }

  // A read's lease: current while "history-read" holds and History shows.
  function held() {
    const live = lease(reads);
    return () => live() && nav.location.page === "history";
  }

  // A new read's lease: it renews "history-read", so older replies drop.
  function renewed() {
    reads.renew();
    return held();
  }

  // A page move keeps the shown page until its reply replaces it; a new filter
  // or place clears it at once (clear).
  async function readList(clear = false) {
    const live = renewed();
    Object.assign(list, { state: "reading", reason: null, delayed: false });
    if (clear) list.page = null;
    publish();
    let reply;
    try {
      reply = await bridge.listHistoryRuns({ activityKind: filter.length > 1 ? filter : filter[0] ?? null, ...range }, list.after, () => {
        if (!live()) return;
        list.delayed = true;
        publish();
      });
    } catch {
      if (!live()) return;
      Object.assign(list, { page: null, state: "failed", delayed: false });
      publish();
      return;
    }
    if (!live()) return;
    Object.assign(list, { page: reply.page, state: reply.state, reason: reply.reason, delayed: false });
    publish();
  }

  async function readSummary(live) {
    const token = detail.token;
    let reply;
    try {
      reply = await bridge.readHistoryRun(token, () => {
        if (!live()) return;
        detail.summaryDelayed = true;
        publish();
      });
    } catch {
      if (!live()) return;
      Object.assign(detail, { summaryState: "failed", summaryDelayed: false });
      publish();
      return;
    }
    if (!live()) return;
    Object.assign(detail, { summary: reply.run, summaryState: reply.state, summaryReason: reply.reason, summaryDelayed: false });
    // A fresh read answers what an unconfirmed save or a missing run left open,
    // and a note that changed since is said instead. The draft keeps its base.
    // A read without the run ends whatever its last save said.
    if (editor?.run === token && editor.state !== "saving") {
      if (reply.state === "unknown-run") Object.assign(editor, { state: "unknown-run", direction: null });
      else if (reply.state === "found"
          && (reply.run.note !== editor.base || ["unconfirmed", "unknown-run"].includes(editor.state))) {
        Object.assign(editor, { state: "editing", direction: null });
      }
    }
    publish();
  }

  // One item page: the first omits the watermark and removed count and captures
  // them; a later page echoes both, so the traversal never reads past the prefix
  // it began with or across a prune or restore.
  // target: the page the user wants; a new traversal toward a later page reads
  // the first page for its watermark, then that page, clamped to the last.
  async function readItems(index, target = index) {
    const live = held();
    const { token, through, removed } = detail;
    Object.assign(detail, { itemState: "reading", itemReason: null, itemDelayed: false, wanted: target });
    publish();
    let reply;
    try {
      reply = await bridge.readHistoryItems(token, index * pageSize(), through, removed, () => {
        if (!live()) return;
        detail.itemDelayed = true;
        publish();
      });
    } catch {
      if (!live()) return;
      Object.assign(detail, { page: null, itemState: "failed", itemDelayed: false });
      publish();
      return;
    }
    if (!live()) return;
    if (reply.state === "listed") {
      const last = Math.ceil(reply.page.through_order / pageSize()) - 1;
      if (index < target && index < last) {
        Object.assign(detail, { through: reply.page.through_order, removed: reply.page.removed_item_count });
        void readItems(Math.min(target, last), target);
        return;
      }
      Object.assign(detail, {
        page: reply.page, index, through: reply.page.through_order, removed: reply.page.removed_item_count,
      });
    } else {
      // Unknown, changed or unreadable: the traversal ends; Refresh starts anew.
      Object.assign(detail, { page: null, through: null, removed: null, index: 0 });
    }
    Object.assign(detail, { itemState: reply.state, itemReason: reply.reason, itemDelayed: false });
    publish();
  }

  // A new traversal of the selected run: its summary and first item page, then
  // the page the user wants (target) when it is a later one.
  function readRun(target = 0) {
    const live = renewed();
    if (opening?.running === false) opening = null;
    detail = emptyDetail(nav.location.run, target);
    publish();
    void readSummary(live);
    void readItems(0, target);
  }

  // Entering the page from another one: the first run page under the kept
  // filter, or the selected run read afresh. from is a task's Previous run.
  function enter(from = null) {
    origin = from;
    Object.assign(list, { after: null, newer: [], page: null, state: "idle", reason: null, delayed: false });
    if (nav.location.run === null) void readList();
    else readRun();
  }

  // Refresh starts a new traversal and returns to the item page last asked for.
  function refresh() {
    if (nav.location.run === null) void readList();
    else readRun(detail.token === nav.location.run ? detail.wanted : 0);
  }

  function setFilter(kinds) {
    if ((kinds.length === filter.length && kinds.every((kind) => filter.includes(kind))) || nav.location.run !== null) return;
    filter = Object.freeze(kinds);
    Object.assign(list, { after: null, newer: [] });
    void readList(true);
  }

  // A changed date filter starts again from the first page.
  function setRange(next) {
    if (nav.location.run !== null || (next.since === range.since && next.until === range.until)) return;
    range = Object.freeze({ since: next.since, until: next.until });
    Object.assign(list, { after: null, newer: [] });
    void readList(true);
  }

  function older() {
    if (nav.location.run !== null || list.state !== "listed" || list.page.next_cursor === null) return;
    list.newer.push(list.after);
    if (list.newer.length > NEWER_PAGES) list.newer.shift();
    list.after = list.page.next_cursor;
    void readList();
  }

  function newer() {
    if (nav.location.run !== null || list.newer.length === 0) return;
    list.after = list.newer.pop();
    void readList();
  }

  function newest() {
    if (nav.location.run !== null || list.after === null) return;
    Object.assign(list, { after: null, newer: [] });
    void readList();
  }

  // Opening a run and going back are moves within History. Back shows the run
  // page it left when that page was listed, and reads its place otherwise.
  function openRun(token) {
    if (nav.location.page !== "history" || token == null) return;
    if (nav.location.run !== null && (detail.token !== nav.location.run || detail.summaryState !== "found"
        || ![detail.summary.earlier_related_run, detail.summary.later_related_run].includes(token))) return;
    nav.go({ page: "history", run: token });
    readRun();
  }

  // Entered from a task still in the list, Back returns to it instead.
  function back() {
    if (nav.location.page !== "history" || nav.location.run === null) return;
    if (currentOrigin() !== null) {
      showTask(origin);
      return;
    }
    nav.go({ page: "history", run: null });
    reads.renew();
    detail = emptyDetail(null);
    if (list.state === "listed") publish();
    else void readList();
  }

  // A task leaving the list can change both Back and the reason Open in Setup failed.
  function tasksChanged() {
    const lapsed = opening?.message?.params.isHeld?.() === false;
    if (lapsed) opening.message = opening.message.params.fallback;
    if (lapsed || (origin !== null && currentOrigin() === null)) publish();
  }

  // Open in Setup for the shown sync run: one attempt at a time, whose reports
  // show with this run until a new read of it. On success the new task's Setup
  // shows and History keeps its place for a return.
  function openRunInSetup() {
    const run = nav.location.run;
    const entry = detail.token === run && detail.summaryState === "found" ? setupEntry(detail.summary) : null;
    if (nav.location.page !== "history" || entry === null || opening?.running) return;
    const attempt = { run, running: true, message: null };
    opening = attempt;
    publish();
    const report = (value) => {
      if (opening !== attempt) return;
      // The route's idle cause ends a delay notice.
      attempt.message = value.code === "host_ready" ? null : value;
      publish();
    };
    void openInSetup(entry, report).finally(() => {
      if (opening !== attempt) return;
      attempt.running = false;
      publish();
    });
  }

  function editNote() {
    if (nav.location.page !== "history" || detail.token !== nav.location.run
        || detail.summaryState !== "found" || editor?.run === detail.token || editor?.state === "saving") return;
    const { note } = detail.summary;
    editor = { run: detail.token, base: note, text: note ?? "", state: "editing", direction: null, delayed: false };
    publish();
  }

  // A changed draft ends what the last save said of the old one.
  function typeNote(text) {
    if (!savable(detail.token) || text === editor.text) return;
    Object.assign(editor, { text, state: "editing", direction: null });
    publish();
  }

  function cancelNote() {
    if (editor === null || editor.run !== nav.location.run || editor.state === "saving") return;
    editor = null;
    publish();
  }

  // The stored note a save's reply gave. With no summary to show it in, the
  // run is read again; a read still running may answer from before the save.
  function adoptNote(run, note) {
    if (detail.token !== run) return;
    if (detail.summaryState === "found") detail.summary = Object.freeze({ ...detail.summary, note });
    else if (nav.location.page === "history") readRun(detail.wanted);
  }

  // One save at a time; the draft waits unchanged for its reply. The stored
  // note a reply gives is its run's, shown whatever editor is open; the rest is
  // for the editor that asked. A note that changed becomes the base, so saving
  // again replaces the note the page then shows.
  async function saveNote() {
    if (!savable(detail.token) || nav.location.run !== detail.token) return;
    const attempt = editor;
    const { run } = attempt;
    Object.assign(attempt, { state: "saving", direction: null, delayed: false });
    publish();
    let sent;
    try {
      sent = bridge.saveHistoryNote(run, attempt.base, attempt.text, () => {
        if (editor !== attempt || attempt.state !== "saving") return;
        attempt.delayed = true;
        publish();
      });
    } catch {
      // Far past the limit: refused before anything is sent.
      attempt.state = "note-invalid";
      publish();
      return;
    }
    const reply = await sent.catch(() => ({ state: "unconfirmed", reason: null, direction: null }));
    const stored = ["saved", "changed"].includes(reply.state);
    // The run may have been read as gone while the save ran.
    const gone = !stored && detail.token === run && detail.summaryState === "unknown-run";
    if (stored) adoptNote(run, reply.note);
    if (editor === attempt) {
      if (reply.state === "saved") editor = null;
      else if (gone) Object.assign(attempt, { state: "unknown-run", direction: null });
      else {
        if (reply.state === "changed") attempt.base = reply.note;
        Object.assign(attempt, { state: reply.reason ?? reply.state, direction: reply.direction });
      }
    }
    publish();
  }

  function itemPage(index) {
    const pages = detail.through === null ? 0 : Math.ceil(detail.through / pageSize());
    if (nav.location.run === null || detail.itemState !== "listed" || !Number.isSafeInteger(index)
        || index < 0 || index >= pages || index === detail.index) return;
    void readItems(index);
  }

  publish();
  return Object.freeze({
    enter, refresh, setFilter, setRange, older, newer, newest, openRun, back, tasksChanged, itemPage, openInSetup: openRunInSetup,
    editNote, typeNote, cancelNote, saveNote,
  });
}
