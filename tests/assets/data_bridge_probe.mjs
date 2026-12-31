// Known answers for the Data page's wrappers and their exact reply validators
// (M2-B3a). argv: bridge.js path, then a JSON fixture holding real replies the
// production commands gave over a seeded ledger, the location acted on and the
// catalog's work classes.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { linkedAssetSource } from "./asset_modules.mjs";
import { TestEventTarget } from "./_event_target.mjs";

const bridgePath = process.argv[2];
const { location, replies, work } = JSON.parse(await readFile(process.argv[3], "utf8"));

globalThis.setTimeout = () => 1;
globalThis.clearTimeout = () => {};
globalThis.chrome = { webview: new TestEventTarget() };
globalThis.window = { addEventListener() {}, removeEventListener() {}, pywebview: { api: null } };

const requests = [];
let next;
let failures = 0;
let wireId = 0;
window.pywebview.api = { async dispatch(raw) {
  assert.ok(!raw.startsWith("observe:"), "no Data command is observed");
  const request = JSON.parse(raw);
  requests.push(request);
  assert.equal(work[request.command], "direct", request.command);
  if (failures > 0) {
    failures -= 1;
    throw new Error("synthetic delivery loss");
  }
  return { transport_version: 1, response_token: (++wireId).toString(16).padStart(32, "0"),
    response: { schema_version: 1, request_id: request.request_id, ok: true, result: next } };
} };

const source = linkedAssetSource(await readFile(bridgePath, "utf8"), bridgePath);
const bridge = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
bridge.markBridgeOperational();

// Every real reply is admitted, and its request carries exactly this payload.
async function accepts(call, reply, command, payload) {
  next = reply;
  assert.deepEqual(await call(), reply);
  const { command: sent, payload: carried, ...envelope } = requests.at(-1);
  assert.deepEqual([sent, carried], [command, payload]);
  assert.deepEqual(Object.keys(envelope).sort(), ["request_id", "schema_version"], "no command id, no revision");
}
// Each change to a real reply is refused.
async function refuses(call, reply, changes) {
  for (const [label, change] of Object.entries(changes)) {
    next = structuredClone(reply);
    change(next);
    await assert.rejects(call(), { name: "BridgeTransportError" }, label);
  }
}

const token = replies.purge.review.token;
const otherToken = replies.forget.review.token;
const days = { all_details_days: 20, changes_days: 365 };
const pruneToken = replies.prune.review.token;
await accepts(() => bridge.readPruneDays(), replies.days, "read_prune_days", {});
await accepts(() => bridge.readPruneStatus(), replies.status, "read_prune_status", {});
await refuses(() => bridge.readPruneStatus(), replies.status, {
  count: v => v.last.items = -1, enabled: v => v.auto_prune = 0, date: v => v.last.day = "yesterday",
});
assert.throws(() => bridge.savePruneDays({auto_prune: true}), TypeError);
await accepts(() => bridge.savePruneDays({auto_prune: false}), replies.days, "save_prune_days", {auto_prune: false});
const dayPatch = {all_details_days: 20};
await accepts(() => bridge.savePruneDays(dayPatch), replies.saved, "save_prune_days", dayPatch);
const settingsFailure = {state: "refused", reason: "settings-unavailable", direction: "Correct settings.json."};
await accepts(() => bridge.readPruneDays(), settingsFailure, "read_prune_days", {});
await accepts(() => bridge.savePruneDays(dayPatch), settingsFailure, "save_prune_days", dayPatch);
await refuses(() => bridge.readPruneDays(), settingsFailure, {
  reason: v => v.reason = "changed", long: v => v.direction = "x".repeat(1025), missing: v => v.direction = null,
});
const damagedRun = {state: "refused", reason: "damaged-run", direction: null};
await accepts(() => bridge.reviewPrune(days), damagedRun, "review_prune", days);
await accepts(() => bridge.commitPrune(pruneToken), damagedRun, "commit_prune", {token: pruneToken});
await refuses(() => bridge.reviewPrune(days), damagedRun, {extra: v => v.direction = "wrong"});
const conflict = {state: "conflict", days: replies.days};
await accepts(() => bridge.savePruneDays(dayPatch), conflict, "save_prune_days", dayPatch);
await refuses(() => bridge.savePruneDays(dayPatch), conflict, {invalid: v => v.days.changes_days = 0, extra: v => v.x = 1});
await accepts(() => bridge.reviewPrune(days), replies.prune, "review_prune", days);
await accepts(() => bridge.commitPrune(pruneToken), replies.pruned, "commit_prune", { token: pruneToken });
await accepts(() => bridge.commitPrune(pruneToken, null, days),
  {...replies.pruned, enabled: false, settings_failed: true}, "commit_prune", {token: pruneToken, enable: days});
await refuses(() => bridge.readPruneDays(), replies.days, {
  extra: v => v.x = 1, order: v => v.changes_days = 1, limit: v => v.changes_days = 18251,
});
await refuses(() => bridge.savePruneDays(dayPatch), replies.saved, { mismatch: v => v.all_details_days = 21 });
await refuses(() => bridge.reviewPrune(days), replies.prune, {
  extra: v => v.review.other = 1, token: v => v.review.token = "wrong",
  date: v => v.review.changes_before = "2026-02-30", count: v => v.review.stage_one.runs = -1,
  bytes: v => v.review.reclaimable_bytes = 2 ** 53,
});
await refuses(() => bridge.commitPrune(pruneToken), replies.pruned, {
  extra: v => v.extra = null, compacted: v => v.compacted = 1, contradictory: v => v.compact_failed = true,
  count: v => v.stage_two.items = -1, history: v => v.history = null, direction: v => v.direction = "unexpected",
});
const archive = "ledger.db.archive-20261219T010203456789Z";
await accepts(() => bridge.reviewRestore("ledger", archive),
  {state: "reviewed", review: {...replies.reviewed.review, archive: true, name: archive}},
  "review_restore", {role: "ledger", backup: archive});
const id = location;
const instance = replies.list.page.ledger_instance;
const old = "a".repeat(32);
await accepts(() => bridge.listLocations(), replies.list, "list_locations", { after: null });
await accepts(() => bridge.listLocations("32", instance), replies.last, "list_locations",
  { after: "32", ledger_instance: instance });
await accepts(() => bridge.listLocations("32", instance, null, "path:%_"), replies.last, "list_locations",
  { after: "32", ledger_instance: instance, query: "path:%_" });
assert.throws(() => bridge.listLocations(null, null, null, "é".repeat(32769)), RangeError);
for (const reply of [replies.counts, replies.gone]) {
  await accepts(() => bridge.readLocationCounts(id, instance), reply, "read_location_counts",
    { location_id: id, ledger_instance: instance });
}
await accepts(() => bridge.readLocationCounts(id, old), replies.oldCounts, "read_location_counts",
  { location_id: id, ledger_instance: old });
await accepts(() => bridge.listLocations("32", old), replies.oldPage, "list_locations",
  { after: "32", ledger_instance: old });
await accepts(() => bridge.reviewPurge(id), replies.purge, "review_purge", { location_id: id });
await accepts(() => bridge.reviewForget(id), replies.forget, "review_forget", { location_id: id });
await accepts(() => bridge.commitPurge(id, token), replies.purged, "commit_purge", { location_id: id, token });
await accepts(() => bridge.commitForget(id, otherToken), replies.refused, "commit_forget",
  { location_id: id, token: otherToken });
for (const history of ["partial", "not-recorded"]) {
  const result = { ...replies.purged.result, history, history_direction: "Do this." };
  await accepts(() => bridge.commitPurge(id, token), { ...replies.purged, result }, "commit_purge",
    { location_id: id, token });
}
await accepts(() => bridge.listDatabaseLeftovers(), replies.files, "list_database_leftovers", {});
const partial = structuredClone(replies.files);
partial.databases[0].current = {size: "missing", mtime_ns: null, wal_size: "unavailable"};
partial.databases[1].current = {size: "0", mtime_ns: "9223372036854775807", wal_size: "missing"};
await accepts(() => bridge.listDatabaseLeftovers(), partial, "list_database_leftovers", {});
for (const reason of ["busy", "damaged", "admission-refused", "unavailable"]) {
  await accepts(() => bridge.readLocationCounts(id, instance), { state: "unreadable", reason, counts: null },
    "read_location_counts", { location_id: id, ledger_instance: instance });
}

// Its databases (M2-B3b).
const { backups } = replies.files.databases[0];
const name = backups[0].name;
const restore = { role: "ledger", backup: name };
await accepts(() => bridge.restoreDatabase("history", name),
  {...replies.restored, auto_prune_disabled: true}, "restore_database", {...restore, role: "history"});
await accepts(() => bridge.restoreDatabase("history", name),
  {...replies.backupGone, reason: "restore-unconfirmed", auto_prune_disabled: false},
  "restore_database", {...restore, role: "history"});
const deletion = { role: "ledger", token: backups[0].deletion };
for (const state of ["done", "gone", "database-in-use", "unavailable"]) {
  await accepts(() => bridge.deleteDatabaseFile("ledger", deletion.token), { state }, "delete_database_file", deletion);
}
await accepts(() => bridge.checkDatabases(), replies.checked, "check_databases", {});
await accepts(() => bridge.checkDatabases(), replies.unsound, "check_databases", {});
await accepts(() => bridge.checkDatabases(), { state: "in-use", databases: [] }, "check_databases", {});
await accepts(() => bridge.backUpDatabases(), replies.backedUp, "backup_databases", {});
await accepts(() => bridge.backUpDatabases(), replies.notBackedUp, "backup_databases", {});
await accepts(() => bridge.reviewRestore("ledger", name), replies.reviewed, "review_restore", restore);
for (const state of ["gone", "maintenance-active", "unavailable"]) {
  await accepts(() => bridge.reviewRestore("ledger", name), { state, review: null }, "review_restore", restore);
}
for (const reply of [replies.restored, replies.heldOpen, replies.restoreTasks, replies.backupGone]) {
  await accepts(() => bridge.restoreDatabase("ledger", name), reply, "restore_database", restore);
}
for (const role of ["ledger", "history"]) {
  const backup = replies.files.databases.find(db => db.role === role).backups[0].name;
  const reply = replies.savedWork[role];
  assert.deepEqual(reply, {
    state: "refused", reason: "saved-work", task_ids: [], other_tasks: 0, kept: null, history: null,
    guidance: [{ command: false, text: "Saved work uses this database. Finish or close that task in the desktop app first." }],
  });
  const call = () => bridge.restoreDatabase(role, backup);
  await accepts(call, reply, "restore_database", { role, backup });
  await refuses(call, reply, {
    "open tasks without a reference": value => { value.reason = "tasks"; },
    "saved work with a task": value => { value.task_ids = replies.restoreTasks.task_ids; },
    "saved work with an unnamed task": value => { value.other_tasks = 1; },
    "no direction": value => { value.guidance = []; },
    "a command": value => { value.guidance[0].command = true; },
    "a backup was kept": value => { value.kept = backup; },
    "a run was recorded": value => { value.history = replies.restored.history; },
    "a completed restore": value => { Object.assign(value, { state: "done", history: replies.restored.history }); },
    "a pruning change": value => { value.auto_prune_disabled = true; },
  });
}
for (const state of ["partial", "not-recorded"]) {
  await accepts(() => bridge.restoreDatabase("ledger", name),
    { ...replies.restored, history: { state, problem: "History is in use", direction: "Do this." } }, "restore_database", restore);
}
await refuses(() => bridge.checkDatabases(), replies.unsound, {
  "one database": (value) => { value.databases.pop(); },
  "the roles exchanged": (value) => { value.databases.reverse(); },
  "an unknown state": (value) => { value.databases[0].state = "fine"; },
  "a finding without what to do": (value) => { value.databases[0].guidance = []; },
  "a sound database with something to do": (value) => { value.databases[0].state = "ok"; },
  "a line of another form": (value) => { value.databases[0].guidance[0] = "Do this."; },
  "in use with a finding": (value) => { value.state = "in-use"; },
});
await refuses(() => bridge.backUpDatabases(), replies.backedUp, {
  "done without History's": (value) => { value.backed_up.pop(); },
  "done with a reason": (value) => { value.reason = "backup-failed"; },
  "refused without a reason": (value) => { value.state = "refused"; },
  "a removal without a name": (value) => { value.not_removed = [""]; },
  "an unlisted folder of no database": (value) => { value.unlisted = ["settings"]; },
});
await refuses(() => bridge.reviewRestore("ledger", name), replies.reviewed, {
  "another backup": (value) => { value.review.name += "x"; },
  "no time": (value) => { value.review.at = null; },
  "gone with a review": (value) => { value.state = "gone"; },
  "an unknown state": (value) => { Object.assign(value, { state: "lost", review: null }); },
});
await refuses(() => bridge.restoreDatabase("ledger", name), replies.restored, {
  "done without a record": (value) => { value.history = null; },
  "refused with a record": (value) => { Object.assign(value, { state: "refused", reason: "tasks" }); },
  "a recorded run with a problem": (value) => { value.history.problem = "x"; },
  "a missing run without one": (value) => { value.history.state = "not-recorded"; },
  "tasks without one": (value) => { value.reason = "tasks"; },
  "a task with another reason": (value) => { value.task_ids = ["task-" + "1".repeat(32)]; },
  "guidance without a reason": (value) => { value.guidance = [{ command: false, text: "Do this." }]; },
  "a reason of another form": (value) => { value.reason = "C:\\x"; },
});
await refuses(() => bridge.listLocations(), replies.list, {
  "missing instance": (value) => { delete value.page.ledger_instance; },
  "invalid instance": (value) => { value.page.ledger_instance = "A".repeat(32); },
  "replaced with a page": (value) => { value.state = "replaced"; },
  "another field": (value) => { value.page.total = 33; },
  "a location out of order": (value) => { value.page.locations.reverse(); },
  "a repeated location": (value) => { value.page.locations[1] = value.page.locations[0]; },
  "a cursor that is not the last id": (value) => { value.page.next_after = "1"; },
  "more than one page": (value) => { value.page.locations.push({ ...value.page.locations[0], location_id: "99" }); value.page.next_after = null; },
  "no path": (value) => { value.page.locations[0].text = ""; },
  "a numeric id": (value) => { value.page.locations[0].location_id = 1; },
  "an unreadable page that lists": (value) => { value.state = "unreadable"; value.reason = "busy"; },
  "an unknown reason": (value) => { Object.assign(value, { state: "unreadable", reason: "busy!", page: null }); },
});
await refuses(() => bridge.listLocations("33", instance), replies.last, { "a location before the cursor": () => {} });
await refuses(() => bridge.listLocations("32", old), replies.last, { "another ledger's page": () => {} });
await refuses(() => bridge.readLocationCounts(id, instance), replies.counts, {
  "replaced with counts": (value) => { value.state = "replaced"; },
  "states that do not add up": (value) => { value.counts.verified += 1; },
  "more missing than rows": (value) => { value.counts.missing = value.counts.rows; },
  "a negative count": (value) => { value.counts.mappings = -1; },
  "gone with counts": (value) => { value.state = "gone"; },
  "a review's state": (value) => { value.state = "reviewed"; },
});
await refuses(() => bridge.reviewPurge(id), replies.purge, {
  "forget's review": (value) => { value.review = structuredClone(replies.forget.review); },
  "a token of another form": (value) => { value.review.token = value.review.token.toUpperCase() + "A"; },
  "an empty warning": (value) => { value.review.paired_warning = ""; },
  "no place": (value) => { value.review.text = null; },
});
await refuses(() => bridge.reviewForget(id), replies.forget, {
  "purge's review": (value) => { value.review = structuredClone(replies.purge.review); },
  "a missing count": (value) => { delete value.review.run_rows; },
});
await refuses(() => bridge.commitPurge(id, token), replies.purged, {
  "done and refused": (value) => { value.refusal = "changed"; },
  "done without a result": (value) => { value.result = null; },
  "an unknown History state": (value) => { value.result.history = "lost"; },
  "a direction for a recorded run": (value) => { value.result.history_direction = "Do this."; },
  "an unrecorded run without a direction": (value) => { value.result.history = "not-recorded"; },
  "a direction past its bound": (value) => {
    Object.assign(value.result, { history: "partial", history_direction: "x".repeat(1025) }); },
  "done while tasks use it": (value) => { value.other_tasks = 1; },
});
await refuses(() => bridge.commitPurge(id, token), replies.refused, {
  "refused with a result": (value) => { value.result = { rows: 1, history: "recorded", history_direction: null }; },
  "an unknown refusal": (value) => { value.refusal = "no"; },
  "tasks without one": (value) => { value.refusal = "tasks"; },
  "a task with another refusal": (value) => { value.task_ids = ["task-" + "1".repeat(32)]; },
  "a task id of another form": (value) => { Object.assign(value, { refusal: "tasks", task_ids: ["1"] }); },
});
await refuses(() => bridge.listDatabaseLeftovers(), replies.files, {
  "one database": (value) => { value.databases.pop(); },
  "the roles exchanged": (value) => { value.databases.reverse(); },
  "a count its list does not hold": (value) => { value.databases[0].temporary_count = 2; },
  "files listed under maintenance": value => Object.assign(value.databases[0], {state: "maintenance-active", current: null}),
  "no current files when listed": value => value.databases[0].current = null,
  "facts without a listing": value => Object.assign(value.databases[0], {
    state: "unavailable", temporary_count: 0, temporaries: [], backup_count: 0, backups: [],
  }),
  "unknown current fact": value => value.databases[0].current.deletion = token,
  "timestamp without a file": value => value.databases[0].current.size = "missing",
  "unbounded timestamp": value => value.databases[0].current.mtime_ns = "9223372036854775808",
  "numeric current size": value => value.databases[0].current.size = 3,
  "noncanonical WAL size": value => value.databases[0].current.wal_size = "00",
  "an unknown kind": (value) => { value.databases[0].temporaries[0].kind = "copy"; },
  "deletable archive": v => Object.assign(v.databases[0].backups[0], {name: archive, archive: true}),
  "bad deletion token": (value) => { value.databases[0].backups[0].deletion = "bad"; },
  "a backup without a time": (value) => { value.databases[0].backups[0].at = null; },
  "a version that is not a number": (value) => { value.databases[0].backups[0].version = "5"; },
  "no database name": (value) => { value.databases[0].name = ""; },
});

// A wrong argument sends nothing.
const before = requests.length;
for (const bad of [days, {all_details_days: 0}, {changes_days: 18251}, {changes_days: 1.5}, {other: 1}]) {
  assert.throws(() => bridge.savePruneDays(bad), TypeError);
}
for (const call of [bridge.savePruneDays, bridge.reviewPrune]) {
  for (const bad of [{...days, x: 0}, {...days, all_details_days: 1.5}, {...days, changes_days: 19}, {}]) {
    assert.throws(() => call(bad), TypeError);
  }
}
assert.throws(() => bridge.commitPrune("short"), TypeError);
assert.throws(() => bridge.restoreDatabase("ledger", "../" + archive), TypeError);
for (const bad of [null, undefined, 1, "", "0", "01", "-1", "1 ", "9".repeat(20), "E:\\Photos"]) {
  assert.throws(() => bridge.readLocationCounts(bad, instance), TypeError);
  for (const call of [bridge.reviewPurge, bridge.reviewForget]) {
    assert.throws(() => call(bad), TypeError);
  }
  assert.throws(() => bridge.commitPurge(bad, token), TypeError);
  assert.throws(() => bridge.listLocations(bad, instance), TypeError);
}
assert.throws(() => bridge.listLocations(id), TypeError);
assert.throws(() => bridge.readLocationCounts(id), TypeError);
for (const bad of [null, "", "a".repeat(31), "A".repeat(32), 1]) {
  assert.throws(() => bridge.listLocations(id, bad), TypeError);
  assert.throws(() => bridge.readLocationCounts(id, bad), TypeError);
  assert.throws(() => bridge.deleteDatabaseFile("ledger", bad), TypeError);
  for (const call of [bridge.commitPurge, bridge.commitForget]) assert.throws(() => call(id, bad), TypeError);
}
for (const call of [bridge.reviewRestore, bridge.restoreDatabase]) {
  for (const role of [null, undefined, "", "Ledger", "both"]) assert.throws(() => call(role, name), TypeError);
  for (const bad of [null, undefined, "", 1, "x".repeat(256)]) assert.throws(() => call("ledger", bad), TypeError);
}
assert.equal(requests.length, before);

// A commit whose reply is lost is never sent again: its outcome is unknown.
for (const call of [() => bridge.commitPrune(token), () => bridge.commitPurge(id, token), () => bridge.commitForget(id, token),
  () => bridge.reviewPurge(id), () => bridge.listLocations(), () => bridge.restoreDatabase("ledger", name),
  () => bridge.deleteDatabaseFile("ledger", deletion.token),
  () => bridge.backUpDatabases(), () => bridge.checkDatabases()]) {
  const sent = requests.length;
  failures = 1;
  next = replies.purged;
  await assert.rejects(call());
  for (let turn = 0; turn < 50; turn += 1) await new Promise((resolve) => setImmediate(resolve));
  assert.equal(requests.length, sent + 1, "one request, no retry");
  failures = 0;
}

process.stdout.write("ok\n");
