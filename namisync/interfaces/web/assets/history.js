import { wording } from "./causes.js";
import { createIcon } from "./icons.js";
import { createTree } from "./data_table.js";
import { formatLocalDateTime, historyTime } from "./format.js";
import { renderFilesystemText, renderText, visibleFilesystemText } from "./render.js";
import { NOT_RECORDED, endedRunStatement, executionLabel, sessionSubject } from "./task_status.js";
import { installCombobox } from "./theme.js";

// History's activity kinds, in the filter's order, as the session kinds whose
// ended-run statement words them (task_status.js).
const KIND_SESSIONS = Object.freeze({
  sync: "sync-execution", inventory: "inventory", baseline: "baseline", verify: "verify", rebaseline: "rebaseline",
  purge: "purge", forget: "forget",
});
// The Activity filter's choices: all activity, then each kind.
const ALL = "all";
const FILTER_LABELS = Object.freeze({
  [ALL]: "All activity",
  ...Object.fromEntries(Object.keys(KIND_SESSIONS).map((kind) => [kind, kindLabel(kind)])),
});
const RUN_ROW_HEIGHT = 40;
const ITEM_ROW_HEIGHT = 32;

// The date filter's interim controls (M2-B6 O2b), until a calendar picker
// exists: a year, month and day dropdown for each bound, "any" for none. A
// month is chosen only with a year, a day only with a month. Keys are not bare
// numbers, so each list keeps its order (a key's prefix is dropped when read).
const ANY = "any";
// The years offered: this year and the nine before it, as of the page's first showing.
export const HISTORY_DATE_YEARS = 10;
const twoDigits = (number) => String(number).padStart(2, "0");
const numbered = (prefix, numbers, label = twoDigits) => Object.freeze({
  [ANY]: "Any", ...Object.fromEntries(numbers.map((number) => [`${prefix}${number}`, label(number)])),
});
const counting = (count, first = 1) => Array.from({ length: count }, (_, index) => first + index);
const MONTH_LABELS = numbered("m", counting(12));
const DAY_LABELS = numbered("d", counting(31));
const chosenNumber = (value) => value === ANY ? null : Number(value.slice(1));

// The run list's range for the chosen local days, in the user's time zone:
// since from local midnight of the first day the Since choice covers, until
// the local midnight after the last day the Until choice covers (a year
// covers its days, a month its days), each a UTC instant or null for Any. A
// local day is 23 or 25 hours across a daylight-saving change; the browser's
// own calendar makes those midnights. since and until are {year, month, day},
// each a number or null. Answers {range, problem}: a range to read, or null and
// the sentence saying what to choose instead.
export function historyDateRange(since, until) {
  for (const [name, part] of [["Since", since], ["Until", until]]) {
    if (part.day === null) continue;
    const last = new Date(part.year, part.month, 0).getDate();
    if (part.day > last) {
      return { range: null, problem: `There is no ${part.year}-${twoDigits(part.month)}-${twoDigits(part.day)}. `
        + `Choose a day from 01 to ${last} for ${name}.` };
    }
  }
  const start = since.year === null ? null : new Date(since.year, (since.month ?? 1) - 1, since.day ?? 1);
  const end = until.year === null ? null
    : until.day !== null ? new Date(until.year, until.month - 1, until.day + 1)
      : until.month !== null ? new Date(until.year, until.month, 1) : new Date(until.year + 1, 0, 1);
  if (start !== null && end !== null && start >= end) {
    return { range: null, problem: "Since is after Until. Choose a Since date on or before the Until date." };
  }
  return { range: { since: start?.toISOString() ?? null, until: end?.toISOString() ?? null }, problem: null };
}

// What to do next for each reason History could not be read (BRIDGE.md History values).
const UNREADABLE = Object.freeze({
  busy: "History is in use by another reader, writer or maintenance. Wait a moment, then select Refresh.",
  damaged: "History could not be read because its files look damaged. Keep the files for inspection and run namisync check.",
  "admission-refused": "History needs repair before it can be read. Run namisync check to see whether to migrate, restore or reset it.",
  unavailable: "History's files could not be read. Check access to the NamiSync data folder, then select Refresh.",
});
const READ_FAILED = "History could not be read. Select Refresh to try again.";
const UNKNOWN_RUN = "History does not hold this run now. Go back to the run list, or select Refresh.";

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

const items = (count) => `${count} item${count === 1 ? "" : "s"}`;

// What History holds of a run, beside its statement: nothing more for a whole
// run; a prefix is never shown as the whole run; an unfinished run is never
// called interrupted, abandoned or resumable (HISTORY.md Incomplete Runs).
export function historyHoldsText(run) {
  if (run.history_holds === "prefix") {
    return `History holds only part of this run: ${items(run.item_count)} recorded, not the whole run.`;
  }
  if (run.history_holds !== "unfinished") return null;
  // A forget with no recorded end, by whether its location is still in the
  // current ledger: forget deletes all of it in one transaction or nothing.
  if (run.activity_kind === "forget") {
    const state = run.subject_location?.state;
    if (state === "forgotten") return "Forgotten; History did not record the end.";
    if (state === "resolved" || ["no-path", "location-unreadable"].includes(run.subject_location?.reason)) {
      return "Forget did not finish; the location is still tracked.";
    }
  }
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
// place a run recorded (never where a folder is now).
const LOCATION_LABELS = { resolved: "Last mounted at", recorded: "Recorded at" };
const locationLabel = (run) => LOCATION_LABELS[run.subject_location?.state] ?? null;

function runFolders(run) {
  if (run.activity_kind === "sync") {
    return [["Source", run.source_context ?? "-"], ["Target", run.target_context ?? "-"]];
  }
  return [[locationLabel(run) ?? "Location", locationText(run) ?? "-"]];
}

// The run list's Folders cell: a sync run's source → target; a shown location
// says what it is.
function placeText(run) {
  if (run.activity_kind === "sync") return runFolders(run).map(([, value]) => value).join(" → ");
  const text = locationText(run) ?? "-";
  const label = locationLabel(run);
  return label === null ? text : `${label} ${text}`;
}

// Purge and forget record no items: their count is their one phase's.
const ROW_COUNTS = Object.freeze({ purge: "Purged", forget: "Forgot" });

function countsText(run) {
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

function element(tag, className = "", text = null) {
  const value = document.createElement(tag);
  if (className) value.className = className;
  if (text !== null) renderText(value, text);
  return value;
}

function button(text, className = "nami-button", icon = null) {
  const value = element("button", className, icon === null ? text : null);
  value.type = "button";
  if (icon !== null) value.append(createIcon(document, icon, "sm"), element("span", "", text));
  return value;
}

// A flat table as Recent pairs' and Presets': the page owns the table and its
// header; the shared data table owns the body's rows.
function historyTable(label, headings, modifier) {
  const viewport = element("div", "nami-table-scroll nami-history__viewport");
  const table = element("div", `nami-table nami-table-layout nami-history__table ${modifier}`);
  table.setAttribute("role", "table");
  table.ariaLabel = label;
  const head = element("div", "nami-table__header nami-history__head");
  head.setAttribute("role", "rowgroup");
  const headerRow = element("div", "nami-history__header-row");
  headerRow.setAttribute("role", "row");
  for (const text of headings) {
    const cell = element("div", "nami-history__heading", text);
    cell.setAttribute("role", "columnheader");
    headerRow.append(cell);
  }
  head.append(headerRow);
  const body = element("div", "nami-table__body");
  table.append(head, body);
  viewport.append(table);
  return { viewport, body };
}

function cell(className = "") {
  return element("div", `nami-history__cell ${className}`.trim());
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
    const root = element("section", "nami-history");
    const header = element("div", "nami-history__header");
    const heading = element("h2", "", "History");
    // Activity: the shared single-choice combobox (theme.js), its popup in
    // this page; "all" is no filter.
    const filterLabel = element("span", "nami-field__label nami-history__filter-label", "Activity");
    filterLabel.id = "history-filter-label";
    const filterRoot = element("div", "nami-combobox nami-history__filter");
    filterRoot.dataset.value = ALL;
    const filterTrigger = element("button", "nami-combobox__trigger");
    filterTrigger.type = "button";
    filterTrigger.id = "history-filter-trigger";
    const filterValue = element("span");
    filterValue.id = "history-filter-value";
    filterTrigger.append(filterValue);
    filterTrigger.setAttribute("role", "combobox");
    filterTrigger.ariaHasPopup = "listbox";
    filterTrigger.setAttribute("aria-controls", "history-filter-options");
    filterTrigger.setAttribute("aria-labelledby", "history-filter-label history-filter-value");
    filterRoot.append(filterTrigger);
    const filterPopup = element("div", "nami-combobox__popup");
    filterPopup.id = "history-filter-options";
    filterPopup.setAttribute("role", "listbox");
    filterPopup.setAttribute("aria-labelledby", "history-filter-label");
    for (const [value, text] of Object.entries(FILTER_LABELS)) {
      const option = element("div", "nami-combobox__option");
      option.id = `history-filter-option-${value}`;
      option.setAttribute("role", "option");
      option.dataset.value = value;
      const mark = element("span", "nami-combobox__selection");
      mark.ariaHidden = "true";
      option.append(mark, element("span", "", text));
      filterPopup.append(option);
    }
    const filter = installCombobox(filterRoot, filterPopup, FILTER_LABELS, "History activity combobox");
    filter.addEventListener("change", () => commands.setFilter(filter.value === ALL ? null : filter.value));
    const refresh = button("Refresh", "nami-button nami-history__refresh", "arrow-clockwise");
    refresh.addEventListener("click", () => {
      invoked = null;
      commands.refresh();
    });
    const filterGroup = element("div", "nami-history__filter-group");
    filterGroup.append(filterLabel, filterRoot);
    // Since and Until, a row of their own under Activity and Refresh.
    const dates = element("div", "nami-history__dates");
    const datePopups = [];
    const currentYear = new Date().getFullYear();
    const yearLabels = numbered("y", counting(HISTORY_DATE_YEARS).map((offset) => currentYear + 1 - offset), String);
    for (const [bound, text] of [["since", "Since"], ["until", "Until"]]) {
      const group = element("div", "nami-history__date");
      group.setAttribute("role", "group");
      const label = element("span", "nami-field__label", text);
      label.id = `history-${bound}-label`;
      group.setAttribute("aria-labelledby", label.id);
      group.append(label);
      dateParts[bound] = {};
      for (const [part, caption, labels] of [
        ["year", "Year", yearLabels], ["month", "Month", MONTH_LABELS], ["day", "Day", DAY_LABELS],
      ]) {
        const control = dateCombobox(`history-${bound}-${part}`, label.id, caption, labels);
        control.combobox.disabled = part !== "year";
        control.combobox.addEventListener("change", () => chooseDate(bound, part));
        dateParts[bound][part] = control.combobox;
        group.append(control.field);
        datePopups.push(control.popup);
      }
      dates.append(group);
    }
    header.append(heading, filterGroup, refresh, dates);
    const status = element("p", "nami-history__status");
    status.setAttribute("role", "status");

    // The run list.
    const listView = element("div", "nami-history__list");
    // Why the chosen days name no range; nothing is read until they do.
    const rangeMessage = element("p", "nami-history__message nami-history__range-message");
    rangeMessage.setAttribute("role", "status");
    const listMessage = element("p", "nami-history__message");
    const runs = historyTable("Runs", ["Time", "Activity", "Outcome", "Folders", "Items"], "nami-history__table--runs");
    const runRows = createTree(runs.body, {
      mode: "row-action", rowKey: (run) => run.run_token, decorateRow: decorateRun,
    }, RUN_ROW_HEIGHT);
    const listPager = element("div", "nami-history__pager");
    const newest = pagerButton("Newest", () => commands.newest());
    const newer = pagerButton("Newer", () => commands.newer());
    const older = pagerButton("Older", () => commands.older());
    listPager.append(newest, newer, older);
    listView.append(rangeMessage, listMessage, runs.viewport, listPager);

    // One run.
    const detailView = element("div", "nami-history__detail");
    const backButton = button("Back to runs", "nami-button nami-history__back", "chevron-left");
    backButton.addEventListener("click", () => {
      invoked = null;
      commands.back();
    });
    const summary = element("section", "nami-card nami-history__summary");
    const summaryHeading = element("h3", "nami-history__summary-heading");
    const summaryTimes = element("p", "nami-history__times");
    const outcome = element("p", "nami-history__outcome");
    const notes = element("ul", "nami-history__notes");
    const holds = element("p", "nami-history__holds");
    const folders = element("div", "nami-history__folders");
    const counts = element("p", "nami-history__counts");
    const summaryMessage = element("p", "nami-history__message");
    summary.append(summaryHeading, summaryTimes, outcome, notes, holds, folders, counts, summaryMessage);
    // Open in Setup (M2-B6 O3), a sync run's only action, beside Back so a long
    // summary never scrolls it away. While it runs it keeps focus aria-disabled,
    // as a paging button does; what it reports shows under the bar.
    const openSetup = button("Open in Setup", "nami-button nami-history__open-setup");
    openSetup.addEventListener("click", () => {
      if (openSetup.ariaDisabled === "true") return;
      commands.openInSetup();
    });
    const detailBar = element("div", "nami-history__detail-bar");
    detailBar.append(backButton, openSetup);
    const setupMessage = element("p", "nami-history__setup-message");
    setupMessage.setAttribute("role", "status");
    const itemHeading = element("h3", "nami-history__items-heading", "Items");
    const itemMessage = element("p", "nami-history__message");
    const itemTable = historyTable("Items", ["#", "Path", "Action", "Result", "Reason"], "nami-history__table--items");
    const itemRows = createTree(itemTable.body, {
      mode: "flat", rowKey: (entry) => entry.item_order, decorateRow: decorateItem,
    }, ITEM_ROW_HEIGHT);
    const itemPager = element("div", "nami-history__pager");
    const first = pagerButton("First", () => commands.itemPage(0));
    const previous = pagerButton("Previous", () => commands.itemPage((model?.detail?.index ?? 0) - 1));
    const position = element("span", "nami-history__position");
    const next = pagerButton("Next", () => commands.itemPage((model?.detail?.index ?? 0) + 1));
    const last = pagerButton("Last", () => commands.itemPage((model?.detail?.pages ?? 0) - 1));
    itemPager.append(first, previous, position, next, last);
    detailView.append(detailBar, setupMessage, summary, itemHeading, itemMessage, itemTable.viewport, itemPager);

    root.append(header, status, listView, detailView, filterPopup, ...datePopups);
    view = {
      root, filter, filterTrigger, filterGroup, dates, rangeMessage, refresh, status, listView, listMessage,
      runViewport: runs.viewport,
      runBody: runs.body, runRows, newest, newer, older, backButton, detailView, summary, summaryHeading,
      summaryTimes, outcome, notes, holds, folders, openSetup, setupMessage, counts, summaryMessage,
      itemMessage, itemViewport: itemTable.viewport,
      itemBody: itemTable.body,
      itemRows, first, previous, position, next, last,
      listPager: [newest, newer, older], itemPager: [first, previous, next, last],
    };
  }

  // One part of a date bound: the shared single-choice combobox under a short
  // caption, named by its bound and part ("Since Year 2026"), its popup in this page.
  function dateCombobox(id, boundLabel, part, labels) {
    const field = element("div", "nami-history__date-field");
    const root = element("div", "nami-combobox nami-history__date-part");
    root.dataset.value = ANY;
    const partLabel = element("span", "nami-history__date-caption", part);
    partLabel.id = `${id}-label`;
    const trigger = element("button", "nami-combobox__trigger");
    trigger.type = "button";
    trigger.id = `${id}-trigger`;
    const value = element("span");
    value.id = `${id}-value`;
    trigger.append(value);
    trigger.setAttribute("role", "combobox");
    trigger.ariaHasPopup = "listbox";
    trigger.setAttribute("aria-controls", `${id}-options`);
    trigger.setAttribute("aria-labelledby", `${boundLabel} ${partLabel.id} ${value.id}`);
    root.append(trigger);
    field.append(partLabel, root);
    const popup = element("div", "nami-combobox__popup");
    popup.id = `${id}-options`;
    popup.setAttribute("role", "listbox");
    popup.setAttribute("aria-labelledby", `${boundLabel} ${partLabel.id}`);
    for (const [key, text] of Object.entries(labels)) {
      const option = element("div", "nami-combobox__option");
      option.id = `${id}-option-${key}`;
      option.setAttribute("role", "option");
      option.dataset.value = key;
      const mark = element("span", "nami-combobox__selection");
      mark.ariaHidden = "true";
      option.append(mark, element("span", "", text));
      popup.append(option);
    }
    return { field, popup, combobox: installCombobox(root, popup, labels, `History ${part} combobox`) };
  }

  // The chosen days, by bound and part, and why they name no range (null when they do).
  const dateParts = {};
  let rangeProblem = null;
  function chooseDate(bound, part) {
    const parts = dateParts[bound];
    if (part === "year" && parts.year.value === ANY) parts.month.value = ANY;
    if (part !== "day" && parts.month.value === ANY) parts.day.value = ANY;
    parts.month.disabled = parts.year.value === ANY;
    parts.day.disabled = parts.month.value === ANY;
    const chosen = (which) => Object.fromEntries(Object.entries(dateParts[which])
      .map(([key, combobox]) => [key, chosenNumber(combobox.value)]));
    const { range, problem } = historyDateRange(chosen("since"), chosen("until"));
    rangeProblem = problem;
    commands.setRange(range);
    // The owner publishes only a changed range; the message may change alone.
    paint();
  }

  // A paging button. The one invoked stays focusable while its read runs, but
  // aria-disabled and ignoring clicks; the others wait disabled (paint).
  let invoked = null;
  function pagerButton(text, action) {
    const value = button(text);
    value.addEventListener("click", () => {
      if (value.ariaDisabled === "true") return;
      invoked = value;
      action();
    });
    return value;
  }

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
        invoked = null;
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
    shown.open.ariaLabel = [`Open ${kindLabel(run.activity_kind)} run ${description.toLowerCase()}: ${title}.`,
      statement?.line, visibleFilesystemText(place)].filter(Boolean).join(" ");
  }

  function decorateItem(row, entry, kept) {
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
    renderText(shown.reason, item.reason === null ? "" : executionLabel(item.reason));
  }

  function readerMessage(state, reason, empty) {
    if (state === "unreadable") return UNREADABLE[reason] ?? READ_FAILED;
    if (state === "failed") return READ_FAILED;
    if (state === "unknown-run") return UNKNOWN_RUN;
    if (state === "run-changed") return "History changed while reading this run. Select Refresh to read it again.";
    if (state === "cursor-invalid") return "History can no longer find this place in the run list. Select Newest.";
    return empty;
  }

  function paintSummary(detail) {
    const run = detail.summary;
    const v = view;
    v.summaryHeading.hidden = run === null;
    v.summaryTimes.hidden = run === null;
    v.outcome.hidden = run === null;
    v.counts.hidden = run === null;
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
    renderText(v.setupMessage, setupText);
    v.setupMessage.hidden = setupText === "";
    if (run === null) return;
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

  function paintItems(detail) {
    const v = view;
    const listed = detail.itemState === "listed";
    const empty = listed && detail.through === 0 ? "History holds no items for this run." : "";
    // The summary already says it when both reads ended the same way.
    const sameAsSummary = detail.itemState === detail.summaryState && detail.itemReason === detail.summaryReason;
    const message = listed || detail.itemState === "reading" ? empty
      : sameAsSummary ? "" : readerMessage(detail.itemState, detail.itemReason, "");
    renderText(v.itemMessage, message);
    v.itemMessage.hidden = message === "";
    v.itemRows.setRows(detail.items);
    v.itemViewport.hidden = detail.items.length === 0;
    shownFrom(v.itemBody, detail.items[0]?.item_order);
    paintPager(v.itemPager, detail.itemState === "reading",
      [detail.previous, detail.previous, detail.next, detail.last]);
    const start = detail.index * detail.size + 1;
    renderText(v.position, detail.items.length === 0 || detail.through === null ? ""
      : `Items ${start}–${start + detail.items.length - 1} of ${detail.through}`);
  }

  // While a read runs, the button that started it stays focusable and
  // aria-disabled, and every other one waits disabled; otherwise each follows
  // the model's availability.
  function paintPager(buttons, reading, available) {
    if (!reading && buttons.includes(invoked)) invoked = null;
    for (const [index, value] of buttons.entries()) {
      const own = reading && value === invoked;
      value.disabled = reading ? !own : !available[index];
      value.ariaDisabled = own ? "true" : null;
    }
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
  // the nearest usable one in its pager, else Refresh.
  function focusTarget(focused, fromRun, toRun) {
    const v = view;
    if (toRun !== null && fromRun === null) return v.backButton;
    if (toRun === null && fromRun !== null) {
      const first = [...v.runBody.children].map((row) => parts.get(row)?.open).find(Boolean) ?? null;
      return [openButton(fromRun), first, v.filterTrigger].find(usable) ?? v.refresh;
    }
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
    v.filter.value = shown.filter ?? ALL;
    renderText(v.status, shown.delayed ? "Still reading History…" : "");
    v.status.hidden = !shown.delayed;
    if (inDetail) {
      v.runRows.setRows([]);
      paintSummary(shown.detail);
      paintItems(shown.detail);
      return;
    }
    v.itemRows.setRows([]);
    const list = shown.list;
    renderText(v.rangeMessage, rangeProblem ?? "");
    v.rangeMessage.hidden = rangeProblem === null;
    const dated = shown.range !== null && (shown.range.since !== null || shown.range.until !== null);
    const runs = shown.filter === null ? "runs" : `${kindLabel(shown.filter)} runs`;
    const empty = list.state !== "listed" || list.runs.length > 0 ? ""
      : dated ? `History holds no ${runs} in the chosen dates.`
        : shown.filter === null ? "History holds no runs yet." : `History holds no ${runs}.`;
    const message = readerMessage(list.state, list.reason, list.state === "reading" ? "" : empty);
    renderText(v.listMessage, message);
    v.listMessage.hidden = message === "";
    v.runRows.setRows(list.runs);
    v.runViewport.hidden = list.runs.length === 0;
    shownFrom(v.runBody, list.runs[0]?.run_token);
    paintPager(v.listPager, list.state === "reading", [list.newest, list.newer, list.older]);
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
    enter: commands.enter,
  });
}
