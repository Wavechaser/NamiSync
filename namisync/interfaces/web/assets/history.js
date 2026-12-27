import { createCalendar } from "./calendar.js";
import { CHECKED_AT_START, DAMAGED_RECORDS, wording } from "./causes.js";
import { createTree } from "./data_table.js";
import { createFilterMenu } from "./filter_menu.js";
import { formatLocalDateTime, historyTime } from "./format.js";
import { button, cell, createPaging, element, iconButton, pageTable } from "./page_parts.js";
import { renderFilesystemText, renderText, updateText, visibleFilesystemText } from "./render.js";
import { NOT_RECORDED, comparisonRecording, endedRunStatement, executionLabel, sessionSubject } from "./task_status.js";

// History's activity kinds, in the filter's order, as the session kinds whose
// ended-run statement words them (task_status.js).
const KIND_SESSIONS = Object.freeze({
  sync: "sync-execution", comparison: "comparison", adoption: "adoption",
  inventory: "inventory", baseline: "baseline", verify: "verify", rebaseline: "rebaseline",
  purge: "purge", forget: "forget", restore: "restore", reset: "reset", prune: "prune",
});
const ACTIVITIES = Object.keys(KIND_SESSIONS).map((kind) => [kind, kindLabel(kind)]);
const RUN_ROW_HEIGHT = 40;
const ITEM_ROW_HEIGHT = 32;

export const HISTORY_DATE_YEARS = 10;

// The calendar supplies ordered civil dates. Build both local midnights
// independently so a daylight-saving transition can shorten or extend a day.
export function historyDateRange(from, through) {
  function midnight(day, offset) {
    if (day === null) return null;
    const [year, month, number] = day.split("-").map(Number);
    return new Date(year, month - 1, number + offset).toISOString();
  }
  return { since: midnight(from, 0), until: midnight(through, 1) };
}

// What to do next for each reason History could not be read (BRIDGE.md History values).
const UNREADABLE = Object.freeze({
  busy: "History is in use by another reader, writer or maintenance. Wait a moment, then select Refresh.",
  damaged: `History could not be read. ${DAMAGED_RECORDS}`,
  "admission-refused": `History needs attention before it can be read. ${CHECKED_AT_START}`,
  unavailable: "History's files could not be read. Check access to the NamiSync data folder, then select Refresh.",
});
const READ_FAILED = "History could not be read. Select Refresh to try again.";
const unknownRun = (back) => `History does not hold this run now. Go back to ${back}, or select Refresh.`;

// What the note editor says of its last save, by its state (history_commands.js).
const NOTE_STATUS = Object.freeze({
  editing: ({ moved }) => moved ? "The saved note changed since you started editing." : "",
  saving: ({ delayed }) => delayed ? "Saving the note is taking longer. Waiting for confirmation…" : "Saving…",
  changed: (_, stored) => stored === null
    ? "Not saved: the saved note was removed since you started editing. Save again to keep yours."
    : "Not saved: the saved note changed since you started editing. Save again to replace it.",
  "unknown-run": () => "Not saved: History does not hold this run now. Copy your text to keep it, or select Refresh.",
  "note-invalid": ({ limit }) => `Not saved: a note is one line of up to ${limit} characters, without tabs or other control characters.`,
  "history-in-use": ({ direction }) => `Not saved: other work is using History. ${direction}`,
  "history-unavailable": ({ direction }) => `Not saved: History is unavailable. ${direction}`,
  unconfirmed: () => "Could not confirm the note was saved. You can save it again.",
});

// What the draft has left of the limit, both in the store's characters.
function noteCountText({ text, length, limit }, stored) {
  if (text === "" && stored !== null) return "Save it empty to remove the note.";
  const count = (value) => `${value.toLocaleString("en-US")} character${value === 1 ? "" : "s"}`;
  return length > limit ? `${count(length - limit)} over the limit` : `${count(limit - length)} left`;
}

export function kindLabel(kind) {
  return kind === "sync" ? "Sync" : sessionSubject(KIND_SESSIONS[kind]) ?? executionLabel(kind);
}

// An ended run's statement, from History's summary as the terminal result the
// statement reads, for a surface that offers no action on the run; null for a
// run History holds no end for. The page shows its title, line, detail and
// advice and words nothing of its own.
export function historyRunStatement(run) {
  if (run.completion_status !== "finalized") return null;
  const result = {
    headline: run.headline, disposition: run.disposition, filesystem: run.filesystem_status,
    integrity: run.integrity_status, recording: run.recording_status, audit: run.audit_status,
    canceled: run.canceled, error: run.error, phases: run.phases,
  };
  return endedRunStatement(result, KIND_SESSIONS[run.activity_kind], run.filesystem_status, run.ended_at,
    { actions: false });
}

const items = (count) => `${count.toLocaleString("en-US")} item${count === 1 ? "" : "s"}`;

// What History holds of a run, beside its statement: nothing more for a whole
// run; a prefix is never shown as the whole run; an unfinished run is never
// called interrupted, abandoned or resumable (HISTORY.md Incomplete Runs).
export function historyHoldsText(run) {
  if (run.prune_stage !== null && run.removed_item_count > 0) {
    const prefix = run.history_holds === "prefix" ? `History recorded only part of this run (${items(run.item_count)}). ` : "";
    const when = formatLocalDateTime(run.pruned_at);
    const removed = items(run.removed_item_count);
    return prefix + (run.held_item_count === 0
      ? `All recorded details pruned (${removed}). Latest removal on ${when}.`
      : `History pruned ${removed} with no recorded change on ${when}.`);
  }
  if (run.history_holds === "prefix") {
    return `History holds only part of this run: ${items(run.item_count)} recorded, not the whole run.`;
  }
  if (run.history_holds !== "unfinished") return null;
  // Maintenance uses the workflow's own sentence.
  if (run.unfinished !== null) return run.unfinished.text;
  return `History has no recorded end for this run. It holds ${items(run.item_count)}.`;
}

const NO_END = "No recorded end";

// Where a non-sync run's location was, as display text only. It is never sent
// to a command: the page only shows it.
export function locationText(run) {
  const location = run.subject_location;
  if (location === null) return null;
  if (location.state === "resolved" || location.state === "recorded") return location.text;
  if (location.state === "forgotten") {
    return location.text === null ? `Forgotten (ID ${location.location_id})` : `Forgotten (was ${location.text})`;
  }
  return location.location_id === null ? "Location unavailable" : `Location unavailable (ID ${location.location_id})`;
}

// What a shown location is: where a ledger location was last mounted, or the
// place the run recorded, as a purge and a forget do (never where a folder is now).
const LOCATION_LABELS = { resolved: "Last mounted at", recorded: "Recorded at" };
const locationLabel = (run) => LOCATION_LABELS[run.subject_location?.state] ?? null;

// What a restore run records: its database, the backup file it came from, when
// that was cut where the backup says so, and the kept file of the one replaced.
function restoredParts(run) {
  const [role, cutAt = null] = run.subject_id.split("@");
  return { database: role === "ledger" ? "Ledger" : "History", backup: run.source_context, cutAt, kept: run.target_context };
}

function runFolders(run) {
  if (run.activity_kind === "comparison") return [["A", run.source_context], ["B", run.target_context]];
  if (run.activity_kind === "adoption") {
    const forward = run.subject_id === "a-to-b";
    return [[forward ? "From A" : "From B", run.source_context], [forward ? "To B" : "To A", run.target_context]];
  }
  if (run.activity_kind === "reset") {
    return [["Reset", restoredParts(run).database], ["Kept at", run.source_context]];
  }
  if (run.activity_kind === "sync") {
    return [["Source", run.source_context ?? "-"], ["Target", run.target_context ?? "-"]];
  }
  if (run.activity_kind === "restore") {
    const { database, backup, cutAt, kept } = restoredParts(run);
    return [
      ["Restored", database], ["Backup", backup],
      ...(cutAt === null ? [] : [["Backup cut", formatLocalDateTime(cutAt)]]),
      ...(kept === null ? [] : [["Replaced database was kept at", kept]]),
    ];
  }
  return [[locationLabel(run) ?? "Location", locationText(run) ?? "-"]];
}

// The run list's Folders cell: a sync run's source → target; a restored
// database and its backup file's name; a shown location says what it is.
function placeText(run) {
  if (["comparison", "adoption"].includes(run.activity_kind)) {
    return runFolders(run).map(([label, path]) => `${label}: ${path}`).join(" · ");
  }
  if (run.activity_kind === "prune") return "History";
  if (run.activity_kind === "reset") {
    return `${restoredParts(run).database} reset, kept at ${run.source_context.split(/[\\/]/).at(-1)}`;
  }
  if (run.activity_kind === "sync") return runFolders(run).map(([, value]) => value).join(" → ");
  if (run.activity_kind === "restore") {
    const { database, backup } = restoredParts(run);
    return `${database} restored from ${backup.split(/[\\/]/).at(-1)}`;
  }
  const text = locationText(run) ?? "-";
  const label = locationLabel(run);
  return label === null ? text : `${label} ${text}`;
}

// Purge and forget record no items: their count is their one phase's.
const ROW_COUNTS = Object.freeze({ purge: "Purged", forget: "Forgot" });

function countsText(run) {
  if (run.activity_kind === "comparison") return comparisonRecording(run.completion_status === "finalized" ? run : null);
  if (run.activity_kind === "adoption") {
    if (run.completion_status !== "finalized") return "Count unknown";
    const [phase] = run.phases;
    return `${phase.items_done.toLocaleString("en-US")} of ${phase.items_total.toLocaleString("en-US")} adopted`;
  }
  if (run.activity_kind === "prune") {
    if (!run.phases.length) return "Count unavailable";
    const removed = run.phases.reduce((total, phase) => total + phase.items_done, 0);
    return `${removed.toLocaleString("en-US")} detail${removed === 1 ? "" : "s"} removed`;
  }
  if (["restore", "reset"].includes(run.activity_kind)) return "1 database";
  const verb = ROW_COUNTS[run.activity_kind];
  const phase = run.phases.find((value) => value.phase === run.activity_kind);
  if (verb !== undefined && phase !== undefined) {
    return `${verb} ${phase.items_done} row${phase.items_done === 1 ? "" : "s"}`;
  }
  const counts = [
    [run.succeeded_count, "completed"], [run.skipped_count, "skipped"], [run.failed_count, "failed"],
    [run.canceled_count, "canceled"], [run.deferred_count, "deferred"], [run.blocked_count, "blocked"],
  ].filter(([count]) => count > 0).map(([count, word]) => `${count} ${word}`);
  return [items(run.item_count), ...counts].join(" · ");
}

// The History page (M2-B6): a run list with an activity filter, a date filter
// and Older and Newer, and one run's summary with its items a page at a time.
// It owns the days chosen and turns them into a range (historyDateRange). It renders the
// owner's published model (history_commands.js) and builds its elements the
// first time the page is shown. createCommands(render) makes that owner.
export function createHistoryPage(createCommands) {
  let model = null;
  let view = null;
  const commands = createCommands((next) => {
    model = next;
    if (view !== null) paint();
  });

  function build() {
    const root = element("section", "nami-card nami-history");
    const header = element("div", "nami-history__header");
    const heading = element("h2", "", "History");
    const filter = createFilterMenu(ACTIVITIES, (selected) => commands.setFilter([...selected]), "Activity");
    const filterTrigger = filter.element.children[0];
    const refresh = iconButton("arrow-clockwise", "Refresh");
    refresh.classList.add("nami-history__refresh");
    refresh.addEventListener("click", () => {
      paging.release();
      commands.refresh();
    });
    const filterGroup = filter.element;

    const year = new Date().getFullYear();
    const dates = createCalendar({
      openEnded: true,
      min: `${year - HISTORY_DATE_YEARS + 1}-01-01`,
      max: `${year}-12-31`,
      onApply: (from, through) => commands.setRange(historyDateRange(from, through)),
    });
    header.append(heading, filterGroup, dates, refresh);
    const status = element("p", "nami-history__status");
    status.setAttribute("role", "status");

    // The run list.
    const listView = element("div", "nami-history__list");
    const listMessage = element("p", "nami-history__message");
    const runs = pageTable("Runs", ["Time", "Activity", "Outcome", "Folders", "Items"], "nami-history__table--runs");
    const runRows = createTree(runs.body, {
      mode: "row-action", rowKey: (run) => run.run_token, decorateRow: decorateRun,
      columns: { ...runs, flexible: 3, minimums: [8, 6, 8, 10, 4], widths: [10, 8, 12, null, 7] },
    }, RUN_ROW_HEIGHT);
    const listPager = element("div", "nami-history__pager");
    const newest = paging.button("Newest", "arrow-previous", () => commands.newest());
    const newer = paging.button("Newer", "arrow-left", () => commands.newer());
    const older = paging.button("Older", "arrow-right", () => commands.older());
    listPager.append(newest, newer, older);
    listView.append(listMessage, runs.viewport, listPager);

    // One run.
    const detailView = element("div", "nami-history__detail");
    const backButton = button("Back to runs", "nami-button nami-history__back", "chevron-left");
    backButton.addEventListener("click", () => {
      paging.release();
      commands.back();
    });
    // Enter held since the control that opened the run does not press Back.
    backButton.addEventListener("keydown", (event) => { if (event.key === "Enter" && event.repeat) event.preventDefault(); });
    const summary = element("section", "nami-card nami-history__summary");
    const summaryHeading = element("h3", "nami-history__summary-heading");
    const summaryTimes = element("p", "nami-history__times");
    const note = buildNote();
    const outcome = element("p", "nami-history__outcome");
    const notes = element("ul", "nami-history__notes");
    const holds = element("p", "nami-history__holds");
    const folders = element("div", "nami-history__folders");
    const counts = element("p", "nami-history__counts");
    const summaryMessage = element("p", "nami-history__message");
    summary.append(summaryHeading, summaryTimes, note.root, outcome, notes, holds, folders, counts, summaryMessage);
    // Open in Setup (M2-B6 O3), beside Back so a long
    // summary never scrolls it away. While it runs it keeps focus aria-disabled,
    // as a paging button does; what it reports shows under the bar.
    const openSetup = button("Open in Setup", "nami-button nami-history__open-setup");
    openSetup.addEventListener("click", () => {
      if (openSetup.ariaDisabled === "true") return;
      commands.openInSetup();
    });
    const detailBar = element("div", "nami-history__detail-bar");
    const earlier = button("Earlier related run", "nami-button", "arrow-left");
    const later = button("Later related run", "nami-button", "arrow-right");
    earlier.addEventListener("click", () => {
      paging.release();
      commands.openRun(model.detail?.summary?.earlier_related_run);
    });
    later.addEventListener("click", () => {
      paging.release();
      commands.openRun(model.detail?.summary?.later_related_run);
    });
    detailBar.append(backButton, earlier, later, openSetup);
    const setupMessage = element("p", "nami-history__setup-message");
    setupMessage.setAttribute("role", "status");
    const itemHeading = element("h3", "nami-history__items-heading", "Items");
    const itemMessage = element("p", "nami-history__message");
    const itemTable = pageTable("Items", ["#", "Path", "Action", "Result", "Reason"], "nami-history__table--items");
    const itemRows = createTree(itemTable.body, {
      mode: "flat", rowKey: (entry) => entry.item_order, decorateRow: decorateItem,
    }, ITEM_ROW_HEIGHT);
    const itemPager = element("div", "nami-history__pager");
    const first = paging.button("First", "arrow-previous", () => commands.itemPage(0));
    const previous = paging.button("Previous", "arrow-left", () => commands.itemPage((model?.detail?.index ?? 0) - 1));
    const position = element("span", "nami-history__position");
    const next = paging.button("Next", "arrow-right", () => commands.itemPage((model?.detail?.index ?? 0) + 1));
    const last = paging.button("Last", "arrow-next", () => commands.itemPage((model?.detail?.pages ?? 0) - 1));
    itemPager.append(first, previous, position, next, last);
    detailView.append(detailBar, setupMessage, summary, itemHeading, itemMessage, itemTable.viewport, itemPager);

    root.append(header, status, listView, detailView);
    view = {
      root, filter, filterTrigger, filterGroup, dates, refresh, status, listView, listMessage,
      runViewport: runs.viewport,
      runBody: runs.body, runRows, newest, newer, older, backButton, detailView, summary, summaryHeading,
      summaryTimes, note, outcome, notes, holds, folders, earlier, later, openSetup, setupMessage, counts, summaryMessage,
      itemMessage, itemViewport: itemTable.viewport,
      itemBody: itemTable.body,
      itemRows, first, previous, position, next, last,
      listPager: [newest, newer, older], itemPager: [first, previous, next, last],
    };
  }

  // The run's note (M2-B11), under its times: the stored note, one button that
  // opens the editor, and the editor. Built once, so a render never takes the
  // field's focus or caret.
  function buildNote() {
    const root = element("div", "nami-history__note");
    const text = element("p", "nami-history__note-text");
    const caption = element("span");
    const value = element("span", "nami-history__note-value");
    text.append(caption, value);
    const edit = button("");
    edit.addEventListener("click", () => commands.editNote());

    const editor = element("div", "nami-history__note-editor");
    const input = element("input", "nami-input nami-history__note-input");
    input.type = "text";
    input.autocomplete = "off";
    input.placeholder = "Note";
    input.ariaLabel = "Note";
    const save = iconButton("save", "Save note");
    const cancel = iconButton("dismiss", "Cancel");
    for (const control of [save, cancel]) control.classList.add("nami-button--clear");
    input.addEventListener("input", () => commands.typeNote(input.value));
    // A save starts only from a press begun on what the page then shows, or a
    // reply's newer note could be replaced unseen: not from the second click of
    // a double click, nor a press begun while the last save ran.
    let early = false;
    for (const type of ["pointerdown", "keydown"]) {
      save.addEventListener(type, (event) => { if (!event.repeat) early = save.ariaDisabled === "true"; });
    }
    save.addEventListener("click", (event) => {
      if (!early && !(event.detail > 1)) commands.saveNote();
      early = false;
    });
    // Nor does Enter held since before the editor opened, a reply arrived or
    // the editor closed press what focus is then on.
    for (const control of [edit, save]) {
      control.addEventListener("keydown", (event) => { if (event.key === "Enter" && event.repeat) event.preventDefault(); });
    }
    cancel.addEventListener("click", () => commands.cancelNote());
    input.addEventListener("keydown", (event) => {
      // Both keys belong to an input method while it composes text.
      if ((event.key !== "Enter" && event.key !== "Escape") || event.isComposing) return;
      event.preventDefault();
      if (event.key === "Escape") commands.cancelNote();
      else if (!event.repeat) commands.saveNote();
    });
    editor.append(input, save, cancel);
    const count = element("p", "nami-history__note-count");
    const status = element("p", "nami-history__note-status");
    status.setAttribute("role", "status");
    root.append(text, edit, editor, count, status);
    return { root, text, caption, value, edit, editor, input, save, cancel, count, status };
  }

  const paging = createPaging();

  const parts = new WeakMap();

  function decorateRun(row, run, kept) {
    if (!kept) {
      const started = cell("nami-history__started-cell");
      const open = button("", "nami-button nami-history__open");
      open.dataset.rowAction = "";
      const startedText = element("span", "nami-history__started");
      open.append(startedText);
      started.append(open);
      const kind = cell();
      // The statement's title, then its line (the short warnings) when it has one.
      const result = cell("nami-history__outcome-cell");
      const title = element("span", "nami-history__outcome-title");
      const line = element("span", "nami-history__outcome-line");
      result.append(title, line);
      const place = cell("nami-history__place");
      const count = cell();
      row.append(started, kind, result, place, count);
      open.addEventListener("click", () => {
        paging.release();
        commands.openRun(parts.get(row).run.run_token);
      });
      parts.set(row, { open, startedText, kind, result, title, line, place, count, run });
    }
    const shown = parts.get(row);
    shown.run = run;
    const statement = historyRunStatement(run);
    const { time, description } = historyTime(run);
    const title = statement?.title ?? NO_END;
    renderText(shown.startedText, time);
    shown.open.title = description;
    renderText(shown.kind, kindLabel(run.activity_kind));
    renderText(shown.title, title);
    renderText(shown.line, statement?.line ?? "");
    shown.line.hidden = statement?.line == null;
    shown.result.title = [title, statement?.line].filter(Boolean).join(" ");
    shown.result.dataset.status = statement?.state ?? "unfinished";
    const place = placeText(run);
    renderFilesystemText(shown.place, place);
    shown.place.title = visibleFilesystemText(place);
    renderText(shown.count, countsText(run));
    shown.count.title = countsText(run);
    shown.open.ariaLabel = [`Open ${kindLabel(run.activity_kind)} run ${description.toLowerCase()}: ${title}.`,
      statement?.line, visibleFilesystemText(place)].filter(Boolean).join(" ");
  }

  function decorateItem(row, entry, kept) {
    row.dataset.shellId = entry.shell_id;
    row.tabIndex = 0;
    if (!kept) {
      const order = cell("nami-history__order");
      const path = cell("nami-history__path");
      const action = cell();
      const result = cell();
      const reason = cell();
      row.append(order, path, action, result, reason);
      parts.set(row, { order, path, action, result, reason });
    }
    const shown = parts.get(row);
    const item = entry.item;
    renderText(shown.order, String(entry.item_order));
    renderFilesystemText(shown.path, item.path);
    shown.path.title = visibleFilesystemText(item.path);
    renderText(shown.action, executionLabel(item.item_type === "integrity" ? item.phase : item.kind));
    renderText(shown.result, [executionLabel(item.result), item.recording === "degraded" ? NOT_RECORDED : null]
      .filter(Boolean).join(" · "));
    const detail = item.item_type === "integrity" && item.result === "error" ? item.detail : null;
    const reason = item.reason === null ? detail ?? "" : executionLabel(item.reason);
    renderText(shown.reason, reason);
    shown.reason.title = reason;
  }

  function readerMessage(state, reason, empty) {
    if (state === "unreadable") return UNREADABLE[reason] ?? READ_FAILED;
    if (state === "failed") return READ_FAILED;
    if (state === "unknown-run") return unknownRun(model.backToTask ? "the task" : "the run list");
    if (state === "run-changed") return "History changed while reading this run. Select Refresh to read it again.";
    if (state === "cursor-invalid") return "History can no longer find this place in the run list. Select Newest.";
    return empty;
  }

  function paintSummary(detail) {
    const run = detail.summary;
    const v = view;
    v.summaryHeading.hidden = run === null;
    v.summaryTimes.hidden = run === null;
    v.earlier.hidden = run?.earlier_related_run == null;
    v.later.hidden = run?.later_related_run == null;
    v.outcome.hidden = run === null;
    v.counts.hidden = run === null || run.activity_kind === "prune";
    v.notes.replaceChildren();
    v.folders.replaceChildren();
    const message = detail.summaryState === "found" || detail.summaryState === "reading" ? ""
      : readerMessage(detail.summaryState, detail.summaryReason, "");
    renderText(v.summaryMessage, message);
    v.summaryMessage.hidden = message === "";
    const setup = detail.setup;
    v.openSetup.hidden = !setup.offered;
    v.openSetup.ariaDisabled = setup.running ? "true" : null;
    const setupText = setup.offered ? wording(setup.message) ?? "" : "";
    updateText(v.setupMessage, setupText);
    v.setupMessage.hidden = setupText === "";
    if (run === null) {
      v.holds.hidden = true;
      return;
    }
    const statement = historyRunStatement(run);
    renderText(v.summaryHeading, `${kindLabel(run.activity_kind)} run`);
    const { description } = historyTime(run);
    const ended = formatLocalDateTime(run.ended_at);
    renderText(v.summaryTimes, [description, ended && `Ended ${ended}`].filter(Boolean).join(" · "));
    renderText(v.outcome, statement?.title ?? NO_END);
    v.outcome.dataset.status = statement?.state ?? "unfinished";
    // The statement's own notes, then what History holds of the run.
    const sentences = statement?.notes ?? [];
    for (const sentence of sentences) {
      const note = element("li");
      renderFilesystemText(note, sentence);
      v.notes.append(note);
    }
    v.notes.hidden = sentences.length === 0;
    const holds = historyHoldsText(run);
    renderText(v.holds, holds ?? "");
    v.holds.hidden = holds === null;
    if (run.activity_kind === "prune") {
      const sentence = element("p");
      renderFilesystemText(sentence, run.source_context);
      v.folders.append(sentence);
      return;
    }
    for (const [label, value] of runFolders(run)) {
      const line = element("p", "nami-labeled-path nami-history__folder");
      const caption = element("span", "", `${label}:`);
      const path = element("span", "nami-labeled-path__value");
      renderFilesystemText(path, value);
      path.title = visibleFilesystemText(value);
      line.append(caption, path);
      v.folders.append(line);
    }
    renderText(v.counts, countsText(run));
  }

  function paintNote({ stored, offered, waiting, editing }) {
    const n = view.note;
    n.root.hidden = !offered && editing === null;
    n.text.hidden = stored === null;
    renderText(n.caption, editing === null ? "Note:" : "Saved note:");
    renderFilesystemText(n.value, stored ?? "");
    n.edit.hidden = !offered;
    renderText(n.edit, stored === null ? "Add note" : "Edit note");
    n.edit.ariaDisabled = waiting ? "true" : null;
    n.edit.title = waiting ? "Another run's note is still being saved" : "";
    for (const part of [n.editor, n.count]) part.hidden = editing === null;
    const status = editing === null ? "" : NOTE_STATUS[editing.state](editing, stored);
    updateText(n.status, status);
    n.status.hidden = status === "";
    if (editing === null) return;
    // Written only when it differs, so typing keeps its caret.
    if (n.input.value !== editing.text) n.input.value = editing.text;
    n.input.readOnly = !editing.savable;
    // While a save runs its buttons keep focus, aria-disabled; a run History
    // does not hold offers no Save.
    const saving = editing.state === "saving";
    n.save.hidden = !editing.savable && !saving;
    for (const control of [n.save, n.cancel]) control.ariaDisabled = saving ? "true" : null;
    renderText(n.count, noteCountText(editing, stored));
  }

  function paintItems(detail) {
    const v = view;
    const listed = detail.itemState === "listed";
    const run = detail.summary;
    const empty = !listed || detail.through !== 0 || !run ? ""
      : run?.removed_item_count > 0 && run.held_item_count === 0 ? "Items pruned."
        : run?.activity_kind === "prune" ? "" : "History holds no items for this run.";
    // The summary already says it when both reads ended the same way.
    const sameAsSummary = detail.itemState === detail.summaryState && detail.itemReason === detail.summaryReason;
    const message = listed || detail.itemState === "reading" ? empty
      : sameAsSummary ? "" : readerMessage(detail.itemState, detail.itemReason, "");
    renderText(v.itemMessage, message);
    v.itemMessage.hidden = message === "";
    v.itemRows.setRows(detail.items);
    v.itemViewport.hidden = detail.items.length === 0;
    shownFrom(v.itemBody, detail.items[0]?.item_order);
    paging.paint(v.itemPager, detail.itemState === "reading",
      [detail.previous, detail.previous, detail.next, detail.last]);
    const start = detail.index * detail.size + 1;
    renderText(v.position, detail.items.length === 0 || detail.through === null ? ""
      : `Items ${start}–${start + detail.items.length - 1} of ${detail.through}`);
  }

  const usable = (value) => value !== null && value !== undefined && view.root.contains(value)
    && value.checkVisibility() && !value.disabled;

  // The open button of the listed run with this token, if the shown page has it.
  function openButton(token) {
    for (const row of [...view.runBody.children]) {
      const shown = parts.get(row);
      if (shown?.run.run_token === token) return shown.open;
    }
    return null;
  }

  // Where focus goes when a paint hides or disables the focused control:
  // opening a run, to Back; Back, to the opened run's row if the shown page
  // has it, else the first row, else the activity filter; a paging button, to
  // the nearest usable one in its pager, else Refresh; opening or closing the
  // note editor, to its field or the button that opens it.
  function focusTarget(focused, fromRun, toRun) {
    const v = view;
    if (toRun !== null && fromRun !== toRun) return v.backButton;
    if (toRun === null && fromRun !== null) {
      const first = [...v.runBody.children].map((row) => parts.get(row)?.open).find(Boolean) ?? null;
      return [openButton(fromRun), first, v.filterTrigger].find(usable) ?? v.refresh;
    }
    if (v.note.root.contains(focused)) return [v.note.input, v.note.edit].find(usable) ?? v.refresh;
    for (const pager of [v.listPager, v.itemPager]) {
      const at = pager.indexOf(focused);
      if (at < 0) continue;
      const near = pager.map((value, index) => [Math.abs(index - at), index, value])
        .filter(([, , value]) => value !== focused && usable(value)).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      if (near.length > 0) return near[0][2];
    }
    return v.refresh;
  }

  // Each table scrolls inside its own body; a new page starts at its top.
  const firstShown = new WeakMap();
  function shownFrom(body, first) {
    if (firstShown.get(body) === first) return;
    firstShown.set(body, first);
    body.scrollTop = 0;
  }

  let paintedRun = null;
  function paint() {
    const focused = document.activeElement;
    const held = focused !== null && focused !== undefined && view.root.contains(focused);
    const fromRun = paintedRun;
    paintModel();
    paintedRun = model.run;
    if (held && !usable(focused)) focusTarget(focused, fromRun, model.run).focus();
  }

  function paintModel() {
    const v = view;
    const shown = model;
    const inDetail = shown.run !== null;
    v.listView.hidden = inDetail;
    v.detailView.hidden = !inDetail;
    v.filterGroup.hidden = inDetail;
    v.dates.hidden = inDetail;
    v.filter.render(shown.filter, {}, false);
    updateText(v.status, shown.delayed ? "Still reading History…" : "");
    v.status.hidden = !shown.delayed;
    if (inDetail) {
      // One button, so a label that changes under it keeps the focus.
      updateText(v.backButton.children[1], shown.backToTask ? "Back to task" : "Back to runs");
      v.runRows.setRows([]);
      paintSummary(shown.detail);
      paintNote(shown.detail.note);
      paintItems(shown.detail);
      return;
    }
    v.itemRows.setRows([]);
    const list = shown.list;
    const dated = shown.range.since !== null || shown.range.until !== null;
    const runs = shown.filter.length === 1 ? `${kindLabel(shown.filter[0])} runs`
      : shown.filter.length > 1 ? "runs matching the selected activities" : "runs";
    const empty = list.state !== "listed" || list.runs.length > 0 ? ""
      : dated ? `History holds no ${runs} in the chosen dates.`
        : !shown.filter.length ? "History holds no runs yet." : `History holds no ${runs}.`;
    const message = readerMessage(list.state, list.reason, list.state === "reading" ? "" : empty);
    renderText(v.listMessage, message);
    v.listMessage.hidden = message === "";
    v.runRows.setRows(list.runs);
    v.runViewport.hidden = list.runs.length === 0;
    shownFrom(v.runBody, list.runs[0]?.run_token);
    paging.paint(v.listPager, list.state === "reading", [list.newest, list.newer, list.older]);
  }

  return Object.freeze({
    // The page's element, built the first time it is shown.
    get element() {
      if (view === null) {
        build();
        paint();
      }
      return view.root;
    },
    enter: () => commands.enter(),
    tasksChanged: commands.tasksChanged,
    // Entered on a run from a task's Previous run, whose focus left with that
    // page: Back, which returns there, takes it at once, as when a run is
    // opened from the list.
    enterRun(origin) {
      commands.enter(origin);
      view.backButton.focus();
    },
  });
}
