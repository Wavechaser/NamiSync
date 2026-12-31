import { CHECKED_AT_START, DAMAGED_RECORDS } from "./causes.js";
import { createTree } from "./data_table.js";
import { formatByteCount, formatLocalDateTime } from "./format.js";
import { button, cell, createPaging, element, iconButton, pageTable } from "./page_parts.js";
import { hidesCharacters, renderFilesystemText, renderText, updateText, visibleFilesystemText, volumeLabel, volumeText } from "./render.js";
import { createSearchBox } from "./review_toolbar.js";

const ROW_HEIGHT = 40;
const numeral = (count) => count.toLocaleString("en-US");
const counted = (count, word, plural = `${word}s`) => `${numeral(count)} ${count === 1 ? word : plural}`;

const NAMES = Object.freeze({ ledger: "the ledger", history: "History" });
const TITLES = Object.freeze({ ledger: "Ledger", history: "History" });
const capital = (text) => `${text[0].toUpperCase()}${text.slice(1)}`;
// The newest backups of each database that Back up keeps (db/maintenance.py's BACKUP_KEEP).
export const BACKUPS_KEPT = 3;
const restoring = (role, lost) => Object.freeze({
  id: `restore-${role}-confirmation`, heading: "Confirm Restore", confirm: "Confirm Restore",
  consequence: `Replaces ${NAMES[role]} with this backup. ${lost}`,
  count: (value, detail) => detail,
});

// The counted confirmation of each action (execution_confirmation.js); the
// location or backup, the counts and the warnings come with its review.
export const DATA_CONFIRMATIONS = Object.freeze({
  "delete-temporary": Object.freeze({
    id: "delete-temporary-confirmation", heading: "Delete temporary file?", confirm: "Delete file",
    consequence: "This permanently deletes the file left by an interrupted operation.",
    count: (value, detail) => detail,
  }),
  delete: Object.freeze({
    id: "delete-confirmation", heading: "Delete backup?", confirm: "Delete backup",
    consequence: "This permanently deletes this recovery copy. The current database stays unchanged.",
    count: (value, detail) => detail,
  }),
  prune: Object.freeze({
    id: "prune-confirmation", heading: "Confirm Prune", confirm: "Confirm Prune", least: 0,
    consequence: "Every run keeps its outcome and counts. Your files are not touched.",
    count: (value, detail) => detail,
  }),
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
  "restore-ledger": restoring("ledger", "Anything not in this backup is lost: locations, inventory rows, "
    + "integrity results and sync pairings. Your files are not touched."),
  "restore-history": restoring("history", "Every run not in this backup is lost. Your files are not touched."),
});
const RESTORE_NOTES = Object.freeze({
  "restore-ledger": Object.freeze([
    "The current ledger is kept as a backup. History is not replaced.",
    "Close every open plan, sync, Inventory view and integrity result first.",
    "Folders chosen from Recents have to be chosen again.",
  ]),
  "restore-history": Object.freeze(["The current History is kept as a backup. The ledger is not replaced."]),
});

// What the confirmation shows of a review: its own location and counts, and one
// line for each warning. A broken History is a line here, never another dialog.
const pruneCount = ({ items, runs }) => `${counted(items, "file detail")} from ${counted(runs, "run")}`;

export function confirmationRequest(kind, review) {
  if (kind === "prune") {
    const { stage_one: one, stage_two: two, all_details_before: a, changes_before: b } = review;
    if (!one.runs && !two.runs) {
      return { destructiveOperationCount: 0,
        countDetail: `No details to remove. Compact History? ${formatByteCount(review.reclaimable_bytes)} available to reclaim.` };
    }
    return {
      destructiveOperationCount: one.items + two.items,
      countDetail: `Removes ${pruneCount({ items: one.items + two.items, runs: one.runs + two.runs })}.`,
      notes: [
        ...(one.runs ? [`Ended before ${a}: ${counted(one.items, "detail")} without a change.`] : []),
        ...(two.runs ? [`Ended before ${b}: all ${counted(two.items, "remaining detail")}.`] : []),
        "Only a backup can bring them back. None is made now.",
        ...(review.enable ? ["From now on NamiSync prunes without asking."] : []),
      ],
    };
  }
  if (kind === "delete" || kind === "delete-temporary") {
    const date = review.kind ? "" : ` · ${formatLocalDateTime(review.at, true)}`;
    return {
      destructiveOperationCount: 1, subject: review.name,
      countDetail: `${TITLES[review.role]}${date} · ${counted(review.size, "byte")}`,
    };
  }
  const restore = RESTORE_NOTES[kind];
  if (restore !== undefined) {
    return {
      destructiveOperationCount: 1, countDetail: `Backup of ${backupFacts(review)}`,
      notes: review.history_problem === null ? restore
        : [...restore, `History cannot record this restore (${review.history_problem}).`],
    };
  }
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
  damaged: `The ledger could not be read. ${DAMAGED_RECORDS}`,
  "admission-refused": `The ledger needs attention before it can be read. ${CHECKED_AT_START}`,
  unavailable: "The ledger's files could not be read. Check access to the NamiSync data folder, then select Refresh.",
});
const READ_FAILED = "The ledger could not be read. Select Refresh to try again.";
const unreadable = (reason) => UNREADABLE[reason] ?? READ_FAILED;

const VERBS = Object.freeze({
  purge: Object.freeze({ name: "Purge", running: "Purging", done: "Purged" }),
  forget: Object.freeze({ name: "Forget", running: "Forgetting", done: "Forgot" }),
});

// What waits while a check, backup or restore holds the databases: a plan needs
// neither, except while the ledger itself is replaced.
const HOLDS = "no inventory, sync or integrity check can start meanwhile.";
const DATABASE_RUNNING = Object.freeze({
  check: () => `Checking both databases; ${HOLDS}`,
  backup: () => `Backing up both databases; ${HOLDS}`,
  restore: (role) => `Restoring ${NAMES[role]}; ${role === "ledger" ? "no task can start meanwhile." : HOLDS}`,
});

// The one line about the action in progress.
export function actionText(action) {
  if (action.kind === "prune") {
    if (action.step === "disable") return "Turning off automatic pruning…";
    if (action.step === "confirm") return "Confirm Prune in the dialog.";
    const text = action.step === "review" ? "Reviewing History…" : "Pruning History…";
    return action.delayed ? text + " Still working. Large databases can take a minute or more." : text;
  }
  if (action.kind === "delete") return action.step === "confirm" ? "Confirm deletion in the dialog." : "Deleting file…";
  const databases = DATABASE_RUNNING[action.kind];
  if (action.step === "commit" && databases !== undefined) {
    const text = databases(action.role);
    return action.delayed ? `${text} Still working; large databases can take a minute or more.` : text;
  }
  if (action.kind === "restore") {
    return action.step === "confirm" ? "Confirm Restore in the dialog." : "Looking up the backup…";
  }
  const { name, running } = VERBS[action.kind];
  if (action.step === "confirm") return `Confirm ${name} in the dialog.`;
  const review = action.step === "review";
  const text = `${review ? "Reviewing" : running} ${action.text}…`;
  if (!action.delayed) return text;
  return `${text} ${review ? "Still counting" : "Still working"}; a large location can take several seconds.`;
}

function recordingWarning(state, direction, problem, kind) {
  const message = state === "partial" ? "History recorded only part of the run" : "History did not record it";
  const detail = problem ? ` (${problem}).` : `. The ${kind} stands.`;
  return `${message}${detail} ${direction}`;
}

// What an ended action came to, and what to do next. tone: "done", "attention"
// (it stands, and something needs a look) or "refused" (nothing was changed, or
// that is not known). guidance: the service's own lines after it, if any.
export function outcomeStatement(outcome) {
  const { kind, text } = outcome;
  const ofDatabases = DATABASE_OUTCOMES[kind];
  if (ofDatabases !== undefined) return ofDatabases(outcome);
  const { name, done } = VERBS[kind];
  const refused = (sentence) => ({ tone: "refused", text: `${name} did not run on ${text}. ${sentence} Nothing was deleted.` });
  if (outcome.state === "done") {
    const subject = kind === "purge" ? `${done} ${counted(outcome.rows, "row")} from ${text}`
      : `${done} ${text} (${counted(outcome.rows, "row")})`;
    if (outcome.history === "recorded") return { tone: "done", text: `${subject}. History recorded the run.` };
    const warning = recordingWarning(outcome.history, outcome.history_direction, null, kind);
    return { tone: "attention", text: `${subject}; ${warning}` };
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

// What the last check of one database found (DatabaseCheckState).
const FINDINGS = Object.freeze({
  ok: "Passed check",
  "foreign-key-violations": "Some records refer to records that are not there",
  missing: "The file is missing",
  damaged: "The records look damaged",
  older: "An earlier version of NamiSync wrote it",
  newer: "A newer version of NamiSync wrote it, and this one cannot use it",
  "wrong-role": "The file holds another NamiSync database",
  unsupported: "This version of NamiSync cannot use it",
  "is-backup": "The file is a copy of a backup, which cannot be used as the ledger",
  unavailable: "The file could not be read",
});
const findingText = (found) => found === null ? "Not checked" : found.state === "restored" ? "Not checked since restore"
  : `${FINDINGS[found.state]} · ${formatLocalDateTime(found.at)}`;

const databasesInUse = (verb) => "The databases are in use by other NamiSync work: an unfinished task, or another window or "
  + `command. Let it finish or cancel it, then ${verb} again.`;

function checkOutcome({ state }) {
  if (state === "in-use") return { tone: "refused", text: `Not checked. ${databasesInUse("check")}` };
  return { tone: "refused", text: "The check could not be confirmed. Select Check databases again." };
}

function backupOutcome({ state, reason, guidance, backed_up: backedUp, removed, not_removed: notRemoved, unlisted }) {
  if (state === "unconfirmed") {
    return { tone: "refused", text: "The backup could not be confirmed. Any backup it made is listed below." };
  }
  if (state === "done") {
    const sentences = ["Backed up both databases."];
    if (removed > 0) sentences.push(`${counted(removed, "older backup")} removed.`);
    if (notRemoved.length > 0) {
      const one = notRemoved.length === 1;
      sentences.push(`${counted(notRemoved.length, "older backup")} could not be removed: ${notRemoved.join(", ")}. `
        + `Delete ${one ? "it" : "them"} yourself if you no longer need ${one ? "it" : "them"}.`);
    }
    if (unlisted.length > 0) {
      sentences.push(`Could not look for older backups of ${unlisted.map((role) => NAMES[role]).join(" and ")}. `
        + `Check access to ${unlisted.length === 1 ? "its folder" : "their folders"}.`);
    }
    return { tone: notRemoved.length + unlisted.length === 0 ? "done" : "attention", text: sentences.join(" ") };
  }
  const lead = ["Not backed up.", "The ledger was backed up, but History was not.",
    "Both databases were backed up, but removing older backups did not finish."][backedUp.length];
  if (reason === "database-in-use") return { tone: "refused", text: `${lead} ${databasesInUse("back up")}` };
  return { tone: backedUp.length === 0 ? "refused" : "attention", text: lead,
    guidance: guidance.length > 0 ? guidance
      : [{ command: false, text: "Select Check databases to see what they need." }] };
}

function restoreOutcome(outcome) {
  const { role, state, reason, guidance, kept, history } = outcome;
  const title = TITLES[role];
  const keeps = kept === null ? "" : ` ${capital(NAMES[role])} as it was is kept as ${kept}.`;
  if (state === "unconfirmed") {
    return { tone: "refused", text: `The restore of ${NAMES[role]} could not be confirmed and may have completed. Select Check `
      + "databases to see what state both are in." };
  }
  const pruning = outcome.auto_prune_disabled === true ? " Automatic pruning is now off."
    : outcome.auto_prune_disabled === false ? " Automatic pruning may still be on." : "";
  if (state === "done") {
    const sentences = [`${title} restored.${pruning}`];
    if (kept !== null) sentences.push(`The previous one is kept as ${kept}.`);
    if (history.state !== "recorded") {
      sentences.push(recordingWarning(history.state, history.direction, history.problem, "restore"));
    }
    if (reason !== null) sentences.push("The databases still need attention.");
    const ok = reason === null && history.state === "recorded" && outcome.auto_prune_disabled !== false;
    return { tone: ok ? "done" : "attention", text: sentences.join(" "), guidance };
  }
  if (reason === "restore-unconfirmed") {
    return { tone: "refused", text: `The restore of ${NAMES[role]} could not be confirmed.${pruning}${keeps}`, guidance };
  }
  const refused = (sentence) => ({ tone: "refused", text: `${title} not restored.${sentence && ` ${sentence}`}${keeps}` });
  if (reason === "tasks") return { ...refused(taskNames(outcome.tasks)), guidance };
  if (reason === "target-held-open") {
    return { ...refused("It did not pass its check, so its files have to be moved aside first. Close every NamiSync "
      + "window and command, then run this in PowerShell:"), guidance };
  }
  if (guidance.length === 0) {
    if (reason === "database-in-use") return refused(databasesInUse("restore"));
    if (reason === "review-failed") return refused("The backup could not be looked up. Select Refresh, then try again.");
    if (reason === "backup-gone") return refused("That backup is gone. Choose another.");
  }
  return { ...refused(kept === null ? "Nothing was changed." : ""), guidance };
}

function deletionOutcome({ state, role, temporary }) {
  if (state === "done") return { tone: "done", text: temporary
    ? `Deleted one temporary file for ${NAMES[role]}.` : `Deleted one backup of ${NAMES[role]}.` };
  const text = {
    gone: "That file changed or is no longer available for deletion. Review the current list.",
    "database-in-use": `File not deleted. ${databasesInUse("try")}`,
    unavailable: "File not deleted. Check access to the database folder.",
    unconfirmed: "Deletion could not be confirmed. Check the refreshed list before trying again.",
  }[state];
  return { tone: "refused", text };
}

const reviewAgain = "Select Prune to review again.";

function pruneOutcome(value) {
  const { state, reason, direction, history, stage_one: one, stage_two: two } = value;
  if (state === "nothing") return { tone: "done", text: "Nothing to prune or compact." };
  if (state === "unconfirmed") {
    const automatic = value.enable ? " Could not confirm automatic pruning. Select Refresh." : "";
    return { tone: "refused", text: "Prune could not be confirmed. Select Prune again to review what remains." + automatic };
  }
  if (state === "review-failed" || state === "refused") {
    const text = {
      "history-in-use": "Prune needs exclusive access to History. Let running tasks or other NamiSync work finish, then try again.",
      "history-unavailable": `History is unavailable. ${direction}`,
      "settings-unavailable": direction,
      "damaged-run": "A recorded run is damaged. Only restoring a History backup can make pruning possible.",
      changed: "History or the cutoff dates changed. Select Refresh, then Prune to review again.",
      preparation: "Prune could not start. Check databases, then try again.",
    }[reason] ?? "History could not be reviewed. Check databases, then try again.";
    return { tone: "refused", text };
  }
  const lines = [];
  if (state === "stopped") lines.push("Pruning stopped.");
  if (one.runs || two.runs) {
    lines.push(`Removed ${pruneCount({ items: one.items + two.items, runs: one.runs + two.runs })}.`);
    if (state === "stopped" || value.compact_failed) lines.push("Those removals stand.");
    lines.push(history === "recorded" ? "History recorded the run."
      : history === null ? "Recording the prune run could not be confirmed."
        : (history === "partial" ? "History recorded only part of the run. " : "History did not record it. ") + direction);
  } else lines.push("No details were removed.");
  if (value.compacted) lines.push("History was compacted.");
  else if (value.compact_failed) lines.push("History could not be compacted.");
  if (state === "stopped" && !value.compacted) lines.push(reviewAgain);
  const off = value.enable && !value.enabled && (value.settings_failed || state === "done");
  if (off) lines.push(value.settings_failed
    ? "Automatic pruning could not be turned on. NamiSync could not save settings.json."
    : "Automatic pruning is off. Check the saved days and try again.");
  const attention = off || state === "stopped" || value.compact_failed || (history && history !== "recorded");
  return { tone: attention ? "attention" : "done", text: lines.join(" ") };
}

const DATABASE_OUTCOMES = Object.freeze({
  prune: pruneOutcome,
  check: checkOutcome, backup: backupOutcome, restore: restoreOutcome, delete: deletionOutcome,
});

const NAMED_TASKS = 3;
function taskNames(tasks) {
  if (!tasks.length) return "";
  const named = tasks.slice(0, NAMED_TASKS).map((task) => `“${task}”`).join(", ");
  const more = tasks.length > NAMED_TASKS ? ` and ${tasks.length - NAMED_TASKS} more` : "";
  return `${named}${more}.`;
}

function tasksSentence({ tasks, otherTasks }, kind) {
  const sentences = [];
  if (tasks.length > 0) {
    sentences.push(`${counted(tasks.length, "open task uses it", "open tasks use it")}: ${taskNames(tasks)} `
      + `Close ${tasks.length === 1 ? "it" : "them"}, then ${kind} again.`);
  }
  if (otherTasks > 0) {
    sentences.push(`${counted(otherTasks, "other plan or scan", "other plans or scans")} in this window may use it. `
      + "Let the work finish, close or discard it.");
  }
  return sentences.join(" ");
}

// A backup's time and size, and that an update kept it.
const backupWords = ({ archive, at, version, size }) => [
  formatLocalDateTime(at, true), formatByteCount(size), ...(archive ? ["Archive"] : version === null ? [] : ["Before update"]),
];
const backupFacts = (backup) => backupWords(backup).join(" · ");

function currentDatabaseFacts({ size, mtime_ns, wal_size }) {
  const main = size === "missing" ? "Main file missing" : size === "unavailable" ? "Main file unavailable"
    : `Main ${formatByteCount(size)}`;
  const wal = wal_size === "missing" ? "No WAL" : wal_size === "unavailable" ? "WAL unavailable"
    : `WAL ${formatByteCount(wal_size)}`;
  const sizes = [main, wal];
  const lines = [];
  if (size !== "missing" && size !== "unavailable") {
    lines.push(mtime_ns === null ? "Modified time unavailable"
      : `Main modified ${formatLocalDateTime(Number(BigInt(mtime_ns) / 1000000n), true)}`);
    if (wal_size !== "unavailable") {
      const total = BigInt(size) + (wal_size === "missing" ? 0n : BigInt(wal_size));
      sizes.unshift(`${formatByteCount(total)} total`);
    }
  }
  return [...lines, sizes.join(" · ")];
}

const more = (files, count) => count > files.length ? `${numeral(count - files.length)} more not shown` : null;

// What a database's listing says of itself, its backups and its temporaries. A
// temporary is one no running NamiSync operation can still be writing
// (DATABASE.md), so it is safe to delete.
export function databaseTexts({ state, folder, name, backup_count: backups, temporary_count: temporaries }) {
  return {
    place: `${name} in ${folder}`,
    backups: state === "maintenance-active" ? "Other NamiSync work is using its files. Select Refresh when it ends."
      : state === "unavailable" ? `Its files could not be listed. Check access to ${folder}, then select Refresh.`
        : backups === 0 ? "No backups" : null,
    leftovers: temporaries === 0 ? null : `${counted(temporaries, "leftover file")}, safe to delete`,
  };
}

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
// forget of the selected one, and the two databases with what a check found of
// each, their backups and the files left beside them (M2-B3b). It
// renders the owner's published model (data_commands.js) and builds its elements
// the first time the page is shown. createCommands(render, confirm) makes that
// owner; confirmations holds each action's dialog (DATA_CONFIRMATIONS).
export function createDataPage(createCommands, confirmations) {
  let model = null;
  let view = null;
  const paging = createPaging();
  const commands = createCommands((next, statusOnly) => {
    model = next;
    if (view !== null) {
      if (statusOnly) paintPruneStatus();
      else paint();
    }
  }, (kind, review, handlers) => confirmations[kind].show({
    ...confirmationRequest(kind, review),
    // Where focus goes as the dialog ends: the action, or, when its location is
    // gone by then, the next usable control.
    returnFocus: () => {
      if (kind === "prune" && review.enable) return view.automatic;
      if (kind === "prune" && model.settings) return view.settingsPrune;
      if (kind === "prune" || kind === "forget" || kind === "purge") return usable(view[kind]) ? view[kind] : focusTarget();
      const key = kind.startsWith("restore-")
        ? restoreKey(kind.slice("restore-".length), review.name) : review.deletion;
      const origin = view.fileActions.get(key);
      return usable(origin) ? origin : view.check;
    },
    ...handlers,
  }));

  function build() {
    const root = element("section", "nami-card nami-data");
    const header = element("div", "nami-history__header");
    const refresh = iconButton("arrow-clockwise", "Refresh");
    refresh.classList.add("nami-data__refresh");
    refresh.addEventListener("click", () => {
      paging.release();
      commands.refresh();
    });
    const heading = element("h2");
    const search = createSearchBox("locations", "Search locations", (query) => {
      paging.release();
      commands.search(query);
    });
    search.field.title = "Search recorded paths and volumes. Use path:, volume: or vol: to narrow your search.";
    const notice = element("div", "nami-data__notice");
    notice.setAttribute("role", "status");

    const list = element("div", "nami-data__list");
    const message = element("p", "nami-history__message");
    message.setAttribute("role", "status");
    const locations = pageTable("Locations",
      ["Location", "Volume", "Last recorded", "Rows", "Missing", "Acknowledged"], "nami-data__table");
    const rows = createTree(locations.body, {
      mode: "row-action", rowKey: (location) => location.location_id, decorateRow: decorateLocation,
      columns: { ...locations, flexible: 0, minimums: [6, 5.5, 6.75, 3.5, 4, 6.5],
        widths: [null, 5.5, 7.25, 3.5, 4, 6.5] },
    }, ROW_HEIGHT);
    const pager = element("div", "nami-history__pager");
    const previous = paging.button("Previous", "arrow-left", () => commands.previous());
    const next = paging.button("Next", "arrow-right", () => commands.next());
    pager.append(previous, next);
    list.append(message, locations.viewport);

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
    files.ariaLabel = "Databases";
    const filesHeader = element("div", "nami-data__actions");
    const [check, backup] = [["Check databases", "check"], ["Back up databases", "backup"]].map(([text, kind]) => {
      const value = button(text);
      value.dataset.action = kind;
      value.addEventListener("click", () => {
        if (value.ariaDisabled === "true") return;
        paging.release();
        commands[kind]();
      });
      return value;
    });
    backup.title = `Keeps the newest ${BACKUPS_KEPT} backups of each and removes older ones, except archives and backups kept by updates`;
    const settingsHeader = element("div", "nami-history__header");
    const title = element("h2", "", "Database");
    title.id = "database-heading";
    const settingsRefresh = iconButton("arrow-clockwise", "Refresh");
    settingsRefresh.addEventListener("click", () => commands.refresh());
    settingsHeader.append(title, settingsRefresh);
    const settingsNotice = element("div", "nami-data__notice");
    settingsNotice.setAttribute("role", "status");
    const retention = element("div", "nami-data__retention");
    const dayFields = new Map();
    for (const [key, label] of [["all_details_days", "Keep all details for"], ["changes_days", "Keep changes for"]]) {
      const line = element("label");
      const field = element("input", "nami-input");
      field.inputMode = "numeric";
      field.ariaLabel = label + " (days)";
      field.name = key;
      if (key === "changes_days") {
        field.title = "Keeps copies, updates, moves, case changes, deletions, failures, blocked operations, "
          + "mismatches, modified, missing or unsupported files, errors and uncertain results.";
      }
      field.addEventListener("input", () => commands.editDay(key, field.value));
      field.addEventListener("blur", () => {
        if (document.activeElement !== field) void commands.saveDays();
      });
      field.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" || event.isComposing) return;
        event.preventDefault();
        void commands.saveDays();
      });
      const error = element("span", "nami-field__hint");
      error.id = key + "-error";
      field.setAttribute("aria-describedby", error.id);
      line.append(element("span", "", label), field, element("span", "", "days"), error);
      retention.append(line);
      dayFields.set(key, { field, error });
    }
    const prune = button("Prune…");
    prune.dataset.action = "prune";
    prune.addEventListener("click", () => { void commands.prune(); });
    filesHeader.append(prune, check, backup);
    header.append(heading, search.element, filesHeader, refresh);
    const settingsPrune = button("Prune…");
    settingsPrune.dataset.action = "prune";
    // Blur can save and reveal another window's edit between press and release.
    let pressed;
    settingsPrune.addEventListener("pointerdown", () => { pressed = model.retention.draft; });
    settingsPrune.addEventListener("click", (event) => {
      if (!event.detail || pressed === model.retention.draft) void commands.prune();
      pressed = null;
    });
    const dayStatus = element("span", "nami-field__hint");
    dayStatus.setAttribute("role", "status");
    const toggle = element("label", "nami-toggle");
    const automatic = element("input", "nami-toggle__control");
    automatic.type = "checkbox";
    automatic.setAttribute("role", "switch");
    automatic.dataset.action = "auto-prune";
    let pressedAuto;
    toggle.addEventListener("pointerdown", () => {
      pressed = model.retention.draft;
      pressedAuto = model.retention.automatic;
    });
    automatic.addEventListener("click", (event) => {
      automatic.checked = !!model.retention.automatic;
      if (!event.detail || (pressed === model.retention.draft && pressedAuto === model.retention.automatic)) {
        void commands.toggleAutoPrune();
      }
      pressed = null;
    });
    toggle.append(automatic, element("span", "", "Prune automatically"));
    const pruneStatus = element("span", "nami-field__hint");
    pruneStatus.setAttribute("role", "status");
    retention.append(settingsPrune, dayStatus, toggle, pruneStatus);
    const filesMessage = element("p", "nami-data__files-message");
    filesMessage.setAttribute("role", "status");
    const groups = element("div", "nami-data__file-groups");
    const columns = ["ledger", "history"].map((role) => {
      const group = element("div", "nami-data__database");
      const listing = element("div", "nami-data__listing");
      group.append(listing);
      groups.append(group);
      return { role, listing };
    });
    files.append(filesMessage, groups);

    const locationsPane = element("div", "nami-data__locations");
    locationsPane.append(list, card, pager);
    root.append(header, notice, locationsPane, files);
    view = {
      root, heading, search, locationsPane, card, files, refresh, notice, message, viewport: locations.viewport, body: locations.body, rows, pager, previous, next,
      place, facts, counts, values, hint, purge, forget, check, backup, filesMessage, columns, fileActions: new Map(),
      details: new Map(), dayFields, prune, dayStatus, automatic, pruneStatus,
      filesHeader, settingsHeader, retention, settingsPrune, settingsNotice,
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
      const volume = cell("nami-data__volume");
      volume.append(element("span"), element("span", "nami-volume-badge"));
      const cells = [volume, cell(), ...["rows", "missing", "acknowledged"].map(() => cell("nami-data__number"))];
      row.append(place, ...cells);
      select.addEventListener("click", () => commands.select(parts.get(row).id));
      parts.set(row, { id: location.location_id, select, shown, cells });
    }
    const entry = parts.get(row);
    const { select, shown, cells, previous } = entry;
    const chosen = model.selected?.location_id === location.location_id;
    // A count publishes a fresh wrapper for every row. A refresh can reuse
    // the location id with a new shell target, even while counts are waiting.
    if (kept && previous.shell_id === location.shell_id && previous.text === location.text
        && previous.volume_label === location.volume_label && previous.volume_serial === location.volume_serial
        && previous.last_recorded_at === location.last_recorded_at && previous.state === location.state
        && previous.counts === location.counts && row.dataset.selected === String(chosen)) return;
    entry.previous = location;
    row.dataset.shellId = location.shell_id;
    const place = placeText(location);
    placeParts(place).forEach((part, index) => renderFilesystemText(shown[index], part));
    select.title = visibleFilesystemText(place);
    select.ariaLabel = `${visibleFilesystemText(place)}, volume ${visibleFilesystemText(volumeText(location))}`;
    select.ariaPressed = String(chosen);
    row.dataset.selected = String(chosen);
    const [volume, recorded, rows, missing, acknowledged] = cells;
    renderFilesystemText(volume.children[0], volumeLabel(location));
    renderFilesystemText(volume.children[1], location.volume_serial);
    volume.title = visibleFilesystemText(volumeText(location));
    renderText(recorded, formatLocalDateTime(location.last_recorded_at) ?? "-");
    recorded.title = "When an inventory or a sync last recorded this location";
    for (const [cell, field] of [[rows, "rows"], [missing, "missing"], [acknowledged, "acknowledged"]]) {
      cell.title = countText(location, field);
      renderText(cell, cell.title);
    }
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
    if (model.settings) {
      paintNotice(view.settingsNotice);
      paintDatabaseActions();
      return;
    }
    const focused = document.activeElement;
    const held = focused !== null && focused !== undefined && view.root.contains(focused);
    renderText(view.heading, model.database ? "Database" : "Locations");
    view.locationsPane.hidden = model.database;
    view.search.element.hidden = model.database;
    if (!view.search.pending && view.search.field.value !== model.list.query) {
      view.search.field.value = model.list.query;
      view.search.clear.hidden = model.list.query === "";
    }
    view.files.hidden = !model.database;
    view.filesHeader.hidden = !model.database;
    paintNotice(view.notice);
    paintList();
    paintLocation();
    paintFiles();
    if (held && !usable(document.activeElement)) focusTarget().focus();
  }

  function paintNotice(notice) {
    const statement = model.action !== null ? { tone: "running", text: actionText(model.action) }
      : model.outcome !== null ? outcomeStatement(model.outcome) : null;
    const guidance = statement?.guidance ?? [];
    // Rewritten only as it changes, so it is announced once and a command in it
    // stays selected.
    const key = JSON.stringify([model.settings, statement?.text ?? "", guidance]);
    if (key !== shownNotice) {
      shownNotice = key;
      const line = element("p");
      renderFilesystemText(line, statement?.text ?? "");
      notice.replaceChildren(...(statement === null ? [] : [line, ...guidanceLines(guidance)]));
      notice.scrollTop = 0;
    }
    notice.dataset.command = String(guidance.some(({ command }) => command));
    notice.hidden = statement === null;
    if (statement === null) delete notice.dataset.tone;
    else notice.dataset.tone = statement.tone;
  }

  let shownNotice = null;

  // The service's lines as they are. A command is one element of its own, which
  // a click or focus selects whole, and keeps the exact text that has to be
  // copied; when that holds characters that do not show, a line names them.
  function guidanceLines(guidance) {
    return guidance.flatMap(({ command, text }) => {
      if (!command) {
        const line = element("p");
        renderFilesystemText(line, text);
        return [line];
      }
      const value = element("code", "nami-data__command", text);
      value.tabIndex = 0;
      value.addEventListener("focus", () => document.getSelection().selectAllChildren(value));
      if (!hidesCharacters(text)) return [value];
      return [value, element("p", "", "Copy this command rather than type it: it holds characters that do not show. "
        + `With each one named, it is ${visibleFilesystemText(text)}`)];
    });
  }

  function paintList() {
    const { state, reason, rows, previous, next } = model.list;
    const message = state === "invalid-query" ? "Shorten or edit the search text and try again."
      : state === "replaced" ? "The ledger was replaced. Select Refresh to read the locations again."
      : state === "unreadable" || state === "failed" ? unreadable(reason)
      : state === "listed" && rows.length === 0
        ? model.list.query ? "No locations match your search."
          : "The ledger holds no locations. An inventory or a sync records the folders it uses."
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

  let shownLocation = null;
  function paintLocation() {
    const location = model.selected;
    const v = view;
    const gone = location?.state === "gone";
    const title = location === null ? "" : visibleFilesystemText(placeText(location));
    const id = location?.location_id ?? null;
    if (shownLocation !== id || v.place.title !== title) {
      shownLocation = id;
      v.card.scrollTop = v.place.scrollTop = 0;
      v.place.title = title;
    }
    renderText(v.place, location === null ? "No location selected" : title);
    const failed = location !== null && ["unreadable", "failed"].includes(location.state);
    if (location === null || gone || failed) {
      renderFilesystemText(v.facts, location === null ? "Select a location to see its counts, or to purge or forget it."
        : gone ? "The ledger no longer holds this location. Select Refresh to read the locations again."
          : unreadable(location.reason));
    } else {
      v.facts.replaceChildren(
        element("span", "", "Volume " + visibleFilesystemText(volumeLabel(location))),
        element("span", "nami-volume-badge", visibleFilesystemText(location.volume_serial)),
        element("span", "", ` · Last recorded ${formatLocalDateTime(location.last_recorded_at) ?? "-"}`),
      );
    }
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

  const restoreKey = (role, name) => `${role}/${name}`;

  function paintFiles() {
    const { state, databases, delayed } = model.leftovers;
    const listing = state === "failed" ? "The backups could not be listed. Select Refresh to try again."
      : state === "listed" ? "" : delayed ? "Still looking for backups…" : "Looking for backups…";
    const issue = model.retention.message;
    const message = [listing, issue && `Prune is unavailable. ${issue}`].filter(Boolean).join(" ");
    updateText(view.filesMessage, message);
    view.filesMessage.hidden = message === "";
    // Rebuilt only when a listing or a check replaces it, so counts arriving
    // keep its scroll place. Focus on a backup's Restore stays with that backup,
    // and a database's file details stay open and focused.
    if (shownDatabases !== databases || shownChecks !== model.checks) {
      const held = [...view.fileActions].find(([, value]) => value === document.activeElement)?.[0];
      const heldDetails = [...view.details].find(([, value]) => value.summary === document.activeElement)?.[0];
      shownDatabases = databases;
      shownChecks = model.checks;
      view.fileActions.clear();
      for (const { role, listing } of view.columns) {
        paintListing(listing, role, databases?.find((database) => role === database.role) ?? null, model.checks[role]);
      }
      paintDatabaseActions();
      if (held !== undefined) (view.fileActions.get(held) ?? view.check).focus();
      if (heldDetails !== undefined) (view.details.get(heldDetails)?.summary ?? view.check).focus();
      return;
    }
    paintDatabaseActions();
  }
  let shownDatabases = undefined;
  let shownChecks = null;

  function paintPruneStatus() {
    const { automatic, last, stopped, shortened, errors, draft } = model.retention;
    view.automatic.checked = !!automatic;
    view.automatic.disabled = automatic === null || (!automatic && (!draft || !!Object.keys(errors).length))
      || (model.action !== null && model.action.kind !== "prune");
    view.automatic.ariaDisabled = model.action?.kind === "prune" ? "true" : null;
    const lines = [];
    if (shortened) lines.push("Turn it on again to confirm the shorter period.");
    if (stopped) {
      const cause = stopped === "write-failed" ? "History could not save the batch. " + reviewAgain : pruneOutcome(stopped).text;
      lines.push("Automatic pruning stopped. " + cause);
    }
    if (last) lines.push(`Last pruned ${last.day} · ${counted(last.items, "detail")} removed`);
    updateText(view.pruneStatus, lines.join("\n"));
  }

  // One action at a time: the one that runs keeps focus, every other waits.
  function paintDatabaseActions() {
    paintPruneStatus();
    const { action } = model;
    const { draft, errors, message, saving } = model.retention;
    for (const [key, { field, error }] of view.dayFields) {
      const value = draft?.[key] ?? "";
      if (field.value !== value) field.value = value;
      field.disabled = !draft || action?.kind === "prune";
      field.ariaInvalid = String(!!errors[key]);
      updateText(error, errors[key] ?? "");
      error.hidden = !errors[key];
    }
    updateText(view.dayStatus, saving ? "Saving…" : message);
    const blocked = !draft || (action !== null && action.kind !== "prune");
    view.settingsPrune.disabled = blocked || !!Object.keys(errors).length;
    view.settingsPrune.title = Object.values(errors)[0] ?? "";
    view.prune.disabled = blocked || saving || !!message;
    view.prune.title = message || "Prune History using the limits in Settings";
    view.prune.ariaDisabled = view.settingsPrune.ariaDisabled = action?.kind === "prune" ? "true" : null;
    const running = action?.kind === "restore" ? restoreKey(action.role, action.name) : action?.token ?? action?.kind;
    for (const [key, value] of [["check", view.check], ["backup", view.backup], ...view.fileActions]) {
      value.disabled = action !== null && running !== key;
      value.ariaDisabled = running === key ? "true" : null;
    }
  }

  function paintListing(group, role, database, found) {
    const line = (text, className = "") => {
      const value = element("p", className);
      renderFilesystemText(value, text);
      return value;
    };
    const list = (className, files, count, row) => {
      const value = element("ul", className);
      value.append(...files.map(row));
      const rest = more(files, count);
      if (rest !== null) value.append(element("li", "", rest));
      return value;
    };
    const head = element("div", "nami-card nami-data__database-head");
    head.append(element("h3", "", TITLES[role]));
    if (database?.current) head.append(...currentDatabaseFacts(database.current).map(text => line(text, "nami-data__metadata")));
    const finding = line(findingText(found), "nami-data__finding");
    finding.setAttribute("role", "status");
    head.append(finding, ...guidanceLines(found?.guidance ?? []));
    group.replaceChildren(head);
    delete group.dataset.state;
    if (found !== null && found.state !== "restored") group.dataset.state = found.state === "ok" ? "ok" : "attention";
    const open = view.details.get(role)?.details.open === true;
    view.details.delete(role);
    if (database === null) return;
    const texts = databaseTexts(database);
    if (texts.backups !== null) group.append(line(texts.backups));
    else {
      const backups = list("nami-data__backups", database.backups, database.backup_count, (file) => backupRow(role, file));
      backups.ariaLabel = `Backups of ${NAMES[role]}`;
      group.append(backups);
    }
    const details = element("details", "nami-data__details");
    const summary = element("summary", "", ["File details", texts.leftovers].filter((text) => text !== null).join(" · "));
    details.open = open;
    // Opened at the foot of a small list, it would show nothing until scrolled.
    summary.addEventListener("click", () => requestAnimationFrame(() => details.scrollIntoView({ block: "nearest" })));
    details.append(summary, line(texts.place));
    if (texts.leftovers !== null) {
      details.append(line("Left by interrupted operations and never used:"),
        list("", database.temporaries, database.temporary_count, (file) => {
          const item = element("li", "nami-data__temporary");
          const label = element("span");
          renderFilesystemText(label, `${file.name} (${formatByteCount(file.size)})`);
          item.append(label);
          return withDelete(item, role, file);
        }));
    }
    view.details.set(role, { details, summary });
    head.append(details);
  }

  function backupRow(role, file) {
    const item = element("li", "nami-card nami-data__backup");
    const name = visibleFilesystemText(file.name);
    const words = element("span", "nami-data__backup-words");
    words.title = name;
    words.append(...backupWords(file).map((text) => element("span", "", text)));
    const copy = file.archive ? "archive" : "backup";
    const value = iconButton("history", `Restore ${NAMES[role]} from the ${copy} of ${formatLocalDateTime(file.at, true)}`, name);
    value.addEventListener("click", () => {
      if (value.ariaDisabled === "true") return;
      paging.release();
      commands.restore(role, file.name);
    });
    view.fileActions.set(restoreKey(role, file.name), value);
    item.append(words, value);
    return withDelete(item, role, file);
  }

  function withDelete(item, role, file) {
    item.dataset.shellId = file.shell_id;
    if (!file.deletion && file.kind) item.tabIndex = 0;
    if (file.deletion) {
      const name = visibleFilesystemText(file.name);
      const remove = file.kind ? iconButton("delete", `Delete temporary file ${name}`)
        : iconButton("delete", `Delete backup of ${NAMES[role]} from ${formatLocalDateTime(file.at, true)}`, name);
      remove.addEventListener("click", () => {
        if (remove.ariaDisabled === "true") return;
        paging.release();
        commands.remove(role, file);
      });
      view.fileActions.set(file.deletion, remove);
      item.append(remove);
    }
    return item;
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
    enter(settingsView) {
      if (view === null) build();
      if (settingsView && !view.retention.parentNode) {
        settingsView.querySelector("#database-settings").append(view.settingsHeader, view.retention, view.settingsNotice);
      }
      view.search.cancelTimer();
      commands.enter();
    },
  });
}
