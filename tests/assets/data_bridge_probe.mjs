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
const id = location;
await accepts(() => bridge.listLocations(), replies.list, "list_locations", { after: null });
await accepts(() => bridge.listLocations("32"), replies.last, "list_locations", { after: "32" });
await accepts(() => bridge.readLocationCounts(id), replies.counts, "read_location_counts", { location_id: id });
await accepts(() => bridge.readLocationCounts(id), replies.gone, "read_location_counts", { location_id: id });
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
for (const reason of ["busy", "damaged", "admission-refused", "unavailable"]) {
  await accepts(() => bridge.readLocationCounts(id), { state: "unreadable", reason, counts: null },
    "read_location_counts", { location_id: id });
}

await refuses(() => bridge.listLocations(), replies.list, {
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
await refuses(() => bridge.listLocations("33"), replies.last, { "a location before the cursor": () => {} });
await refuses(() => bridge.readLocationCounts(id), replies.counts, {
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
  "files listed under maintenance": (value) => { value.databases[0].state = "maintenance-active"; },
  "an unknown kind": (value) => { value.databases[0].temporaries[0].kind = "copy"; },
  "a backup without a time": (value) => { value.databases[0].update_backups[0].at = null; },
});

// A wrong argument sends nothing.
const before = requests.length;
for (const bad of [null, undefined, 1, "", "0", "01", "-1", "1 ", "9".repeat(20), "E:\\Photos"]) {
  for (const call of [bridge.readLocationCounts, bridge.reviewPurge, bridge.reviewForget]) {
    assert.throws(() => call(bad), TypeError);
  }
  assert.throws(() => bridge.commitPurge(bad, token), TypeError);
  if (bad !== null && bad !== undefined) assert.throws(() => bridge.listLocations(bad), TypeError);
}
for (const bad of [null, "", "a".repeat(31), "A".repeat(32), 1]) {
  for (const call of [bridge.commitPurge, bridge.commitForget]) assert.throws(() => call(id, bad), TypeError);
}
assert.equal(requests.length, before);

// A commit whose reply is lost is never sent again: its outcome is unknown.
for (const call of [() => bridge.commitPurge(id, token), () => bridge.commitForget(id, token),
  () => bridge.reviewPurge(id), () => bridge.listLocations()]) {
  const sent = requests.length;
  failures = 1;
  next = replies.purged;
  await assert.rejects(call());
  for (let turn = 0; turn < 50; turn += 1) await new Promise((resolve) => setImmediate(resolve));
  assert.equal(requests.length, sent + 1, "one request, no retry");
  failures = 0;
}

process.stdout.write("ok\n");
