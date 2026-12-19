import { createTree } from "./data_table.js";
import { formatByteCount, formatLocalDateTime } from "./format.js";
import { button, cell, createPaging, element, pageTable } from "./page_parts.js";
import { renderFilesystemText, renderText, updateText, visibleFilesystemText } from "./render.js";

const ROW_HEIGHT = 40;
const numeral = (count) => count.toLocaleString("en-US");
const counted = (count, word, plural = `${word}s`) => `${numeral(count)} ${count === 1 ? word : plural}`;

// The counted confirmation of each action (execution_confirmation.js); the
// location, the counts and the warnings come with its review.
export const DATA_CONFIRMATIONS = Object.freeze({
  purge: Object.freeze({
    id: "purge-confirmation", heading: "Confirm Purge", confirm: "Confirm Purge",
    consequence: "Purge permanently removes from the ledger the rows Inventory shows as acknowledged missing in this "
      + "location, and their sync file pairs. The location, its other rows and its sync pairings stay. No file is touched.",
    count: (value, detail) => `${counted(value, "acknowledged-missing row")} · ${detail}`,
  }),
  forget: Object.freeze({
    id: "forget-confirmation", heading: "Confirm Forget", confirm: "Confirm Forget", least: 0,
    consequence: "Forget permanently removes this location from the ledger: its inventory rows, the sync pairings that "
      + "use it, and their file pairs. No file is touched. A later scan of the folder starts its record again.",
    count: (value, detail) => `${counted(value, "inventory row")} · ${detail}`,
  }),
});

// What the confirmation shows of a review: its own location and counts, and one
// line for each warning. A broken History is a line here, never another dialog.
export function confirmationRequest(kind, review) {
  const pairs = counted(review.correspondence_pairs, "file pair");
  const removed = review.removed_mappings > 0 ? `${counted(review.removed_mappings, "removed pairing")} · ` : "";
  const notes = kind === "purge" ? [review.paired_warning] : [review.run_rows === 0 ? null
    : `${counted(review.run_rows, "recorded run")} ${review.run_rows === 1 ? "keeps its" : "keep their"} other side, `
      + "with this location cleared."];
  if (review.history_problem !== null) {
    notes.push(`History cannot record this ${kind} now (${review.history_problem}). `
      + `It still proceeds if you confirm, and History will not list it.`);
  }
  return {
    destructiveOperationCount: review.rows,
    countDetail: kind === "purge" ? pairs : `${counted(review.mappings, "sync pairing")} · ${removed}${pairs}`,
    subject: review.text,
    notes: notes.filter((note) => note !== null),
  };
}

// Why the ledger could not be read, and what to do next (BRIDGE.md Data page values).
const UNREADABLE = Object.freeze({
  busy: "The ledger is in use by another writer or maintenance. Wait a moment, then select Refresh.",
  damaged: "The ledger could not be read because its files look damaged. Keep the files for inspection and run namisync check.",
  "admission-refused": "The ledger needs repair before it can be read. Run namisync check to see whether to migrate, restore or reset it.",
  unavailable: "The ledger's files could not be read. Check access to the NamiSync data folder, then select Refresh.",
});
const READ_FAILED = "The ledger could not be read. Select Refresh to try again.";
const unreadable = (reason) => UNREADABLE[reason] ?? READ_FAILED;

const VERBS = Object.freeze({
  purge: Object.freeze({ name: "Purge", running: "Purging", done: "Purged" }),
  forget: Object.freeze({ name: "Forget", running: "Forgetting", done: "Forgot" }),
});

// The one line about the purge or forget in progress.
export function actionText(action) {
  const { name, running } = VERBS[action.kind];
  if (action.step === "confirm") return `Confirm ${name} in the dialog.`;
  const review = action.step === "review";
  const text = `${review ? "Reviewing" : running} ${action.text}…`;
  if (!action.delayed) return text;
  return `${text} ${review ? "Still counting" : "Still working"}; a large location can take several seconds.`;
}

// What an ended purge or forget came to, and what to do next. tone: "done",
// "attention" (it stands, and something needs a look) or "refused" (nothing
// was deleted, or that is not known).
export function outcomeStatement(outcome) {
  const { kind, text } = outcome;
  const { name, done } = VERBS[kind];
  const refused = (sentence) => ({ tone: "refused", text: `${name} did not run on ${text}. ${sentence} Nothing was deleted.` });
  if (outcome.state === "done") {
    const subject = kind === "purge" ? `${done} ${counted(outcome.rows, "row")} from ${text}`
      : `${done} ${text} (${counted(outcome.rows, "row")})`;
    if (outcome.history === "recorded") return { tone: "done", text: `${subject}. History lists the run.` };
    return { tone: "attention", text: `${subject}; ${outcome.history === "partial"
      ? "the History record is partial" : "History did not record it"}. The ${kind} stands. ${outcome.history_direction}` };
  }
  if (outcome.state === "nothing") {
    return { tone: "done", text: `Nothing to purge in ${text}: Inventory shows no acknowledged-missing row there.` };
  }
  if (outcome.state === "unconfirmed") {
    return { tone: "refused", text: `${name} of ${text} could not be confirmed. It deletes everything it counted or `
      + "nothing, and the locations below are read again to show which." };
  }
  if (outcome.state === "moved") {
    return refused("The ledger now names another place for it, so the locations are read again. "
      + `Check the location, then ${kind} again.`);
  }
  if (outcome.state === "unreadable") return refused(unreadable(outcome.reason));
  if (outcome.refusal === "changed") {
    return refused(`Its records changed after the review. Select ${name} again to review what it holds now.`);
  }
  if (outcome.refusal === "ledger-in-use") {
    return refused("Other NamiSync work is using the ledger, in this or another window or command: a sync, inventory or "
      + "integrity check that is queued, running or paused, or a purge, forget, check, backup or restore. "
      + `Let it finish, or cancel it, then ${kind} again.`);
  }
  if (outcome.refusal === "tasks") return refused(tasksSentence(outcome, kind));
  return refused("The ledger no longer holds this location, so the locations are read again.");
}

const NAMED_TASKS = 3;
function tasksSentence({ tasks, otherTasks }, kind) {
  const sentences = [];
  if (tasks.length > 0) {
    const named = tasks.slice(0, NAMED_TASKS).map((task) => `“${task}”`).join(", ");
    const more = tasks.length > NAMED_TASKS ? ` and ${tasks.length - NAMED_TASKS} more` : "";
    sentences.push(`${counted(tasks.length, "open task uses it", "open tasks use it")}: ${named}${more}. `
      + `Close ${tasks.length === 1 ? "it" : "them"}, then ${kind} again.`);
  }
  if (otherTasks > 0) {
    sentences.push(`${counted(otherTasks, "other plan or scan", "other plans or scans")} in this window may use it. `
      + "Let the work finish, close or discard it.");
  }
  return sentences.join(" ");
}

// The files beside each database, as sentences with the files they list. A
// temporary is one no running NamiSync operation can still be writing
// (DATABASE.md); an update backup is information only.
export function leftoverGroups(databases) {
  const groups = [];
  for (const { role, state, folder, ...files } of databases) {
    const name = role === "ledger" ? "Ledger" : "History";
    if (state === "maintenance-active") {
      groups.push({ text: `${name}: another NamiSync operation is working on this database, so its files were not listed. `
        + "Select Refresh when it ends.", files: [] });
    } else if (state === "unavailable") {
      groups.push({ text: `${name}: the files could not be listed. Check access to ${folder}, then select Refresh.`, files: [] });
    }
    if (files.temporary_count > 0) {
      const one = files.temporary_count === 1;
      groups.push({
        text: `${name}: ${one ? "1 file left by an interrupted NamiSync operation"
          : `${numeral(files.temporary_count)} files left by interrupted NamiSync operations`} and never used, in ${folder}. `
          + `Delete ${one ? "it" : "them"} to reclaim the space; nothing will use ${one ? "it" : "them"}.`,
        files: listedFiles(files.temporaries, files.temporary_count,
          (file) => `${file.name} (${formatByteCount(file.size)})`),
      });
    }
    if (files.update_backup_count > 0) {
      groups.push({
        text: `${name}: kept from updates, never removed automatically, in ${folder}.`,
        files: listedFiles(files.update_backups, files.update_backup_count,
          (file) => `${file.name} (version ${file.version}, ${formatLocalDateTime(file.at)}, ${formatByteCount(file.size)})`),
      });
    }
  }
  return groups;
}

function listedFiles(files, count, text) {
  return [...files.map(text), ...(count > files.length ? [`${numeral(count - files.length)} more not shown`] : [])];
}

const volumeText = (location) => location.volume_label
  ? `${location.volume_label} (${location.volume_serial})` : location.volume_serial;
// A location the ledger no longer holds is shown as gone, never as a place.
const placeText = (location) => location.state === "gone" ? `Gone (was ${location.text})` : location.text;

// A location's text in three parts, joined unchanged: what leads to its last
// two folders, the parent and the folder itself. A narrow column shortens them
// in that order, since folders under one parent differ only at the end.
export function placeParts(text) {
  const names = text.split("\\");
  const last = () => names.length > 1 ? `\\${names.pop()}` : names.pop() ?? "";
  const leaf = last();
  const parent = last();
  return [names.join("\\"), parent, leaf];
}

function countText(location, field) {
  if (location.counts !== null) return numeral(location.counts[field]);
  return location.state === "waiting" || location.state === "reading" ? "…" : "-";
}

const COUNTS = Object.freeze([
  ["rows", "Rows"], ["verified", "Verified"], ["unverified", "Unverified"], ["modified", "Modified"],
  ["mismatched", "Mismatch"], ["missing", "Missing"], ["acknowledged", "Acknowledged"], ["mappings", "Sync pairings"],
]);

// The Data page (M2-B3a): the ledger's locations with their counts, purge and
// forget of the selected one, and the files left beside the databases. It
// renders the owner's published model (data_commands.js) and builds its elements
// the first time the page is shown. createCommands(render, confirm) makes that
// owner; confirmations holds each action's dialog (DATA_CONFIRMATIONS).
export function createDataPage(createCommands, confirmations) {
  let model = null;
  let view = null;
  const paging = createPaging();
  const commands = createCommands((next) => {
    model = next;
    if (view !== null) paint();
  }, (kind, review, handlers) => confirmations[kind].show({
    ...confirmationRequest(kind, review),
    // Where focus goes as the dialog ends: the action, or, when its location is
    // gone by then, the next usable control.
    returnFocus: () => usable(view[kind]) ? view[kind] : focusTarget(),
    ...handlers,
  }));

  function build() {
    const root = element("section", "nami-data");
    const header = element("div", "nami-history__header");
    const refresh = button("Refresh", "nami-button nami-data__refresh", "arrow-clockwise");
    refresh.addEventListener("click", () => {
      paging.release();
      commands.refresh();
    });
    header.append(element("h2", "", "Data"), refresh);
    const notice = element("p", "nami-data__notice");
    notice.setAttribute("role", "status");

    const list = element("div", "nami-data__list");
    const message = element("p", "nami-history__message");
    message.setAttribute("role", "status");
    const locations = pageTable("Locations",
      ["Location", "Volume", "Last recorded", "Rows", "Missing", "Acknowledged"], "nami-data__table");
    const rows = createTree(locations.body, {
      mode: "row-action", rowKey: (location) => location.location_id, decorateRow: decorateLocation,
    }, ROW_HEIGHT);
    const pager = element("div", "nami-history__pager");
    const previous = paging.button("Previous", () => commands.previous());
    const next = paging.button("Next", () => commands.next());
    pager.append(previous, next);
    list.append(message, locations.viewport, pager);

    const card = element("section", "nami-card nami-data__location");
    card.ariaLabel = "Selected location";
    const place = element("h3", "nami-data__place");
    const facts = element("p", "nami-data__facts");
    const counts = element("dl", "nami-data__counts");
    const values = new Map();
    for (const [field, label] of COUNTS) {
      const value = element("dd");
      value.dataset.count = field;
      const pair = element("div");
      pair.append(element("dt", "", label), value);
      counts.append(pair);
      values.set(field, value);
    }
    const hint = element("p", "nami-data__hint");
    const actions = element("div", "nami-data__actions");
    const [purge, forget] = ["purge", "forget"].map((kind) => {
      const value = button(`${VERBS[kind].name}…`);
      value.dataset.action = kind;
      value.addEventListener("click", () => {
        if (value.ariaDisabled === "true") return;
        paging.release();
        commands[kind]();
      });
      return value;
    });
    actions.append(hint, purge, forget);
    card.append(place, facts, counts, actions);

    const files = element("section", "nami-data__files");
    files.ariaLabel = "Files beside the databases";
    const filesMessage = element("p", "nami-data__files-message");
    filesMessage.setAttribute("role", "status");
    const groups = element("div", "nami-data__file-groups");
    files.append(element("h3", "", "Files beside the databases"), filesMessage, groups);

    root.append(header, notice, list, card, files);
    view = {
      root, refresh, notice, message, viewport: locations.viewport, body: locations.body, rows, pager, previous, next,
      place, facts, counts, values, hint, purge, forget, filesMessage, groups,
    };
  }

  const parts = new WeakMap();

  function decorateLocation(row, location, kept) {
    if (!kept) {
      const place = cell("nami-data__place-cell");
      const select = button("", "nami-button nami-history__open");
      select.dataset.rowAction = "";
      const text = element("span", "nami-data__path");
      const shown = ["lead", "parent", "leaf"].map((part) => element("span", `nami-data__path-${part}`));
      const tail = element("span", "nami-data__path-tail");
      tail.append(shown[1], shown[2]);
      text.append(shown[0], tail);
      select.append(text);
      place.append(select);
      const cells = [cell(), cell(), ...["rows", "missing", "acknowledged"].map(() => cell("nami-data__number"))];
      row.append(place, ...cells);
      select.addEventListener("click", () => commands.select(parts.get(row).id));
      parts.set(row, { id: location.location_id, select, shown, cells });
    }
    const { select, shown, cells } = parts.get(row);
    const chosen = model.selected?.location_id === location.location_id;
    const place = placeText(location);
    placeParts(place).forEach((part, index) => renderFilesystemText(shown[index], part));
    select.title = visibleFilesystemText(place);
    select.ariaLabel = `${visibleFilesystemText(place)}, volume ${visibleFilesystemText(volumeText(location))}`;
    select.ariaPressed = String(chosen);
    row.dataset.selected = String(chosen);
    const [volume, recorded, rows, missing, acknowledged] = cells;
    renderFilesystemText(volume, location.volume_label || location.volume_serial);
    volume.title = visibleFilesystemText(volumeText(location));
    renderText(recorded, formatLocalDateTime(location.last_recorded_at) ?? "-");
    recorded.title = "When an inventory or a sync last recorded this location";
    renderText(rows, countText(location, "rows"));
    renderText(missing, countText(location, "missing"));
    renderText(acknowledged, countText(location, "acknowledged"));
  }

  const usable = (value) => value !== null && value !== undefined && view.root.contains(value)
    && value.checkVisibility() && !value.disabled;

  // Where focus goes when its control is hidden or disabled: the selected
  // location's row, else the first, else Refresh.
  function focusTarget() {
    const buttons = [...view.body.children].map((row) => parts.get(row)).filter(Boolean);
    const chosen = buttons.find((row) => row.id === model.selected?.location_id) ?? buttons[0];
    return usable(chosen?.select) ? chosen.select : view.refresh;
  }

  let firstShown = null;
  function paint() {
    const focused = document.activeElement;
    const held = focused !== null && focused !== undefined && view.root.contains(focused);
    paintNotice();
    paintList();
    paintLocation();
    paintFiles();
    if (held && !usable(focused)) focusTarget().focus();
  }

  function paintNotice() {
    const statement = model.action !== null ? { tone: "running", text: actionText(model.action) }
      : model.outcome !== null ? outcomeStatement(model.outcome) : null;
    updateText(view.notice, statement?.text ?? "", true);
    view.notice.hidden = statement === null;
    if (statement === null) delete view.notice.dataset.tone;
    else view.notice.dataset.tone = statement.tone;
  }

  function paintList() {
    const { state, reason, rows, previous, next } = model.list;
    const message = state === "unreadable" || state === "failed" ? unreadable(reason)
      : state === "listed" && rows.length === 0
        ? "The ledger holds no locations. An inventory or a sync records the folders it uses."
        : model.delayed ? "Still reading the ledger…" : "";
    updateText(view.message, message);
    view.message.hidden = message === "";
    view.rows.setRows([...rows]);
    view.viewport.hidden = rows.length === 0;
    view.pager.hidden = !previous && !next && state !== "reading";
    paging.paint([view.previous, view.next], state === "reading", [previous, next]);
    const first = rows[0]?.location_id ?? null;
    if (first !== firstShown) view.body.scrollTop = 0;
    firstShown = first;
  }

  function paintLocation() {
    const location = model.selected;
    const v = view;
    const gone = location?.state === "gone";
    renderFilesystemText(v.place, location === null ? "No location selected" : placeText(location));
    v.place.title = location === null ? "" : visibleFilesystemText(placeText(location));
    const failed = location !== null && ["unreadable", "failed"].includes(location.state);
    renderFilesystemText(v.facts, location === null ? "Select a location to see its counts, or to purge or forget it."
      : gone ? "The ledger no longer holds this location. Select Refresh to read the locations again."
        : failed ? unreadable(location.reason)
          : `Volume ${volumeText(location)} · Last recorded ${formatLocalDateTime(location.last_recorded_at) ?? "-"}`);
    v.counts.hidden = location === null || gone || failed;
    for (const [field, value] of v.values) renderText(value, location === null ? "" : countText(location, field));
    // Purge is offered until the counts say there is nothing to purge.
    const empty = location?.counts?.acknowledged === 0;
    const hint = !empty ? "" : `Nothing to purge: no acknowledged missing files here.${location.counts.missing > 0
      ? " Acknowledge missing files in Inventory first." : ""}`;
    updateText(v.hint, hint);
    for (const kind of ["purge", "forget"]) {
      const own = model.action?.kind === kind;
      const offered = location !== null && !gone && !(kind === "purge" && empty);
      v[kind].disabled = model.action === null ? !offered : !own;
      v[kind].ariaDisabled = own ? "true" : null;
    }
  }

  function paintFiles() {
    const { state, databases, delayed } = model.leftovers;
    const groups = state === "listed" ? leftoverGroups(databases) : [];
    const message = state === "failed" ? "The files beside the databases could not be listed. Select Refresh to try again."
      : state === "listed" ? (groups.length === 0 ? "No leftover temporary files or update backups." : "")
        : delayed ? "Still looking…" : "Looking…";
    updateText(view.filesMessage, message);
    view.filesMessage.hidden = message === "";
    // Rebuilt only when the listing changes, so counts arriving keep its scroll place.
    if (shownDatabases === databases) return;
    shownDatabases = databases;
    view.groups.replaceChildren(...groups.flatMap(({ text, files }) => {
      const heading = element("p");
      renderFilesystemText(heading, text);
      if (files.length === 0) return [heading];
      const list = element("ul");
      for (const file of files) {
        const item = element("li");
        renderFilesystemText(item, file);
        list.append(item);
      }
      return [heading, list];
    }));
    view.groups.hidden = groups.length === 0;
  }
  let shownDatabases = undefined;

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
