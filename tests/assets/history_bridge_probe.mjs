// Known answers for the History read wrappers and their exact reply
// validators (M2-B6). argv: bridge.js path, then a JSON fixture holding real
// replies the production commands gave over a seeded History, the run tokens
// and the catalog's work classes.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";
import { linkedAssetSource } from "./asset_modules.mjs";
import { TestEventTarget } from "./_event_target.mjs";

const bridgePath = process.argv[2];
const { tokens, replies, work } = JSON.parse(await readFile(process.argv[3], "utf8"));
const { ERROR_MESSAGES } = await import(pathToFileURL(join(dirname(bridgePath), "causes.js")).href);

// Timers fire only when a case fires them.
const timers = new Map();
let nextTimer = 1;
globalThis.setTimeout = (callback, milliseconds) => {
  const token = nextTimer++;
  timers.set(token, { callback, milliseconds });
  return token;
};
globalThis.clearTimeout = (token) => timers.delete(token);

const messages = new TestEventTarget();
globalThis.chrome = { webview: messages };
globalThis.window = { addEventListener() {}, removeEventListener() {}, pywebview: { api: null } };

const requests = [];
const queued = [];
let failures = 0;
let hold = null;
let wireId = 0;
const hex = () => (++wireId).toString(16).padStart(32, "0");

window.pywebview.api = { async dispatch(raw) {
  assert.ok(!raw.startsWith("observe:"), "no History read is observed");
  const request = JSON.parse(raw);
  requests.push(request);
  assert.equal(work[request.command], "direct", request.command);
  if (failures > 0) {
    failures -= 1;
    throw new Error("synthetic delivery loss");
  }
  assert.ok(queued.length > 0, `no reply queued for ${request.command}`);
  const next = queued.shift();
  const response = next?.error === undefined
    ? { schema_version: 1, request_id: request.request_id, ok: true, result: next }
    : { schema_version: 1, request_id: request.request_id, ok: false,
      error: { code: next.error, message: ERROR_MESSAGES[next.error] } };
  if (hold !== null) await hold;
  return { transport_version: 1, response_token: hex(), response };
} };

const source = linkedAssetSource(await readFile(bridgePath, "utf8"), bridgePath);
const bridge = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
bridge.markBridgeOperational();

async function flush() {
  for (let turn = 0; turn < 50; turn += 1) await new Promise((resolve) => setImmediate(resolve));
}

async function accepts(call, reply) {
  const before = requests.length;
  queued.push(reply);
  assert.deepEqual(await call(), reply);
  assert.equal(queued.length, 0);
  return requests.slice(before);
}

async function refuses(call, queue, label, error = { name: "BridgeTransportError" }) {
  const before = requests.length;
  queued.push(...queue);
  await assert.rejects(call(), error, label);
  assert.equal(queued.length, 0, label);
  return requests.slice(before);
}

function refusesArguments(call, label) {
  const before = requests.length;
  assert.throws(call, TypeError, label);
  assert.equal(requests.length, before, `${label}: nothing is sent`);
}

const clone = (value) => structuredClone(value);
const { whole, prefix, open, verify, purge, forget, forget_open: forgetOpen } = tokens;
const unreadable = (field, reason) => ({ state: "unreadable", reason, [field]: null });

// list_history_runs: the real listing, every kind filter, each in-band state.
let sent = await accepts(() => bridge.listHistoryRuns(), replies.list);
assert.deepEqual(sent.map((request) => [request.command, request.payload]),
  [["list_history_runs", { activity_kind: null, since: null, until: null, after: null }]]);
const pair = replies.comparison;
await accepts(() => bridge.listHistoryRuns({activityKind:"comparison"}), pair.list);
assert.deepEqual(pair.detail.run.phases.map(phase => phase.status), ["completed", "completed"]);
const readPair = () => bridge.readHistoryRun(pair.detail.run.run_token);
await accepts(readPair, pair.detail);
for (const key of ["source_context", "target_context"]) {
  const bad = clone(pair.detail);
  bad.run[key] = null;
  await refuses(readPair, [bad], "both comparison paths required");
}
// Every run a migrated v0.1.0 History holds, and each one's first item page.
await accepts(() => bridge.listHistoryRuns(), replies.released.list);
for (const [index, run] of replies.released.list.page.runs.entries()) {
  await accepts(() => bridge.readHistoryItems(run.run_token), replies.released.items[index]);
}
// Item-less purge and forget runs: finished, and one forget never finalized.
await accepts(() => bridge.listHistoryRuns(), replies.counted.list);
sent = await accepts(() => bridge.listHistoryRuns({ activityKind: "purge" }), replies.counted.purge_list);
assert.equal(sent[0].payload.activity_kind, "purge");
sent = await accepts(() => bridge.listHistoryRuns({ activityKind: "forget" }), replies.counted.forget_list);
assert.equal(sent[0].payload.activity_kind, "forget");
for (const token of [purge, forget, forgetOpen]) {
  await accepts(() => bridge.readHistoryRun(token), replies.counted.runs[token]);
  await accepts(() => bridge.readHistoryItems(token), replies.counted.items[token]);
}
assert.equal(replies.counted.runs[forgetOpen].run.completion_status, "incomplete");
// Restores of each database, one with no recorded end.
sent = await accepts(() => bridge.listHistoryRuns({ activityKind: "restore" }), replies.restored.list);
assert.equal(sent[0].payload.activity_kind, "restore");
for (const run of replies.restored.list.page.runs) {
  await accepts(() => bridge.readHistoryRun(run.run_token), { state: "found", reason: null, run });
}
await accepts(() => bridge.readHistoryItems(replies.restored.items.page.run_token), replies.restored.items);
// One whose ledger was not known when it was recorded.
await accepts(() => bridge.listHistoryRuns(), replies.restored.beside_none);
for (const run of replies.reset.page.runs) {
  try {
    await accepts(() => bridge.readHistoryRun(run.run_token), { state: "found", reason: null, run });
  } catch (error) {
    // A stack from the embedded bridge includes its entire data URL.
    assert.fail(`Reset ${run.headline} (${run.ledger_membership}) refused: ${error.message}`);
  }
}
sent = await accepts(() => bridge.listHistoryRuns({ activityKind: "reset" }), replies.reset);
assert.equal(sent[0].payload.activity_kind, "reset");
// Location subjects in every state, and under a ledger that could not be read.
await accepts(() => bridge.listHistoryRuns(), replies.pruned);
assert.ok(replies.pruned.page.runs.some((run) => run.activity_kind === "prune"));
assert.ok(replies.pruned.page.runs.some((run) => run.prune_stage === 2 && run.removed_item_count > 0));
await accepts(() => bridge.listHistoryRuns(), replies.located.list);
await accepts(() => bridge.listHistoryRuns(), replies.located.unreadable_ledger);
const located = (key) => clone(replies.located.list.page.runs.find((run) => run.run_token === key.repeat(32)));
const locatedListing = (run) => ({ state: "listed", reason: null, page: { runs: [run], next_cursor: null } });
const withLocation = (key, change) => {
  const run = located(key);
  return locatedListing({ ...run, subject_location: { ...run.subject_location, ...change } });
};
for (const [label, reply] of Object.entries({
  "removed detail without a mark": locatedListing({ ...replies.runs[whole].run, removed_item_count: 1 }),
  "a resolved run of an earlier ledger": withLocation("6", { state: "resolved", text: "E:\\Photos", reason: null }),
  "a resolved run of an unknown ledger": locatedListing({ ...located("7"), ledger_membership: "unknown" }),
  "a resolved location without text": withLocation("7", { text: null }),
  "a resolved location with a reason": withLocation("7", { reason: "no-path" }),
  "another location's id": withLocation("7", { location_id: "12" }),
  "a number for an id": withLocation("7", { location_id: Number(located("7").subject_id) }),
  "text for an unavailable location": withLocation("8", { text: "E:\\Photos" }),
  "an earlier ledger for a current run": withLocation("8", { reason: "earlier-ledger" }),
  "an unreadable ledger for a current run": withLocation("9", { reason: "ledger-unavailable" }),
  "an unreadable row of an earlier ledger": withLocation("6", { reason: "location-unreadable" }),
  "an unknown reason": withLocation("8", { reason: "offline" }),
  "an id for a path subject": withLocation("a", { location_id: "1" }),
  "a path subject looked up": withLocation("a", { reason: "not-in-ledger" }),
  "a recorded place without text": withLocation("a", { text: null }),
  "a recorded place as no-id": withLocation("a", { reason: "no-id" }),
  "a recorded place as unavailable": withLocation("a", { state: "unavailable" }),
  "a recorded place as resolved": withLocation("a", { state: "resolved" }),
  "a recorded place past the path bound": withLocation("a", { text: "p".repeat(32768) }),
  "a recorded place for a ledger id": withLocation("7", { state: "recorded", location_id: null, reason: null }),
  "text for a subject without an id": withLocation("c", { text: "Photos" }),
  "an unknown location state": withLocation("a", { state: "remembered" }),
  "a location subject without a location": locatedListing({ ...located("7"), subject_location: null }),
  "a location for a sync run": locatedListing({ ...clone(replies.runs[whole].run), subject_location: located("7").subject_location }),
  "a location with an unknown key": withLocation("7", { mount: "E:\\" }),
  "a forgotten run of an earlier ledger": withLocation("6", { state: "forgotten", text: null, reason: null }),
  "a forgotten run of an unknown ledger": locatedListing({ ...located("e"), ledger_membership: "unknown" }),
  "a forgotten location with a reason": withLocation("e", { reason: "not-in-ledger" }),
  "a forgotten place past the path bound": withLocation("e", { text: "p".repeat(32768) }),
  "a forgotten path subject": withLocation("a", { state: "forgotten" }),
  "another forgotten location's id": withLocation("e", { location_id: "12" }),
  "a verdict on an inventory run": locatedListing({ ...located("e"), unfinished: { outcome: "unknown", text: "x" } }),
  ...(() => {
    const finished = clone(replies.counted.runs[forget].run);
    const unended = clone(replies.counted.runs[forgetOpen].run);
    const open = (change) => locatedListing({ ...unended, ...change });
    const verdict = (change) => open({ unfinished: { ...unended.unfinished, ...change } });
    const place = (change) => open({ subject_location: { ...unended.subject_location, ...change } });
    return {
      "a verdict on a finished forget": locatedListing({ ...finished, unfinished: unended.unfinished }),
      "an unfinished forget without a verdict": open({ unfinished: null }),
      "an unknown verdict": verdict({ outcome: "forgotten" }),
      "a verdict without a sentence": verdict({ text: "" }),
      "a verdict past its bound": verdict({ text: "x".repeat(1025) }),
      "a verdict with an unknown key": verdict({ at: null }),
      "an inferred outcome on a forget": verdict({ outcome: "removed" }),
      "a restore verdict on a purge": open({ activity_kind: "purge", unfinished: { ...unended.unfinished, outcome: "restored" } }),
      "a forget at a path it did not record": place({ text: "E:\\Music" }),
      "a forget worded from the ledger": place({ state: "forgotten" }),
      "a forget recorded at another id": place({ location_id: "12" }),
      "a run without a verdict field": locatedListing((({ unfinished: _, ...rest }) => rest)(finished)),
    };
  })(),
  ...(() => {
    const [unended, ofLedger, ofHistory] = clone(replies.restored.list.page.runs);
    const changed = (run, change) => locatedListing({ ...run, ...change });
    return {
      "a restore of an unknown database": changed(ofLedger, { subject_id: "presets" }),
      "a restore cut at no time": changed(ofLedger, { subject_id: "ledger@yesterday" }),
      "a restored History with a cut": changed(ofHistory, { subject_id: ofLedger.subject_id.replace("ledger", "history") }),
      "a restore of a location": changed(ofLedger, { subject_kind: "location" }),
      "a restore without its backup": changed(ofLedger, { source_context: null }),
      "a verdict on a finished restore": changed(ofLedger, { unfinished: unended.unfinished }),
      "an unfinished restore without a verdict": changed(unended, { unfinished: null }),
      "an unfinished restore of unknown outcome": changed(unended, { unfinished: { ...unended.unfinished, outcome: "unknown" } }),
      "a restored verdict on a forget": changed(clone(replies.counted.runs[forgetOpen].run), { unfinished: unended.unfinished }),
    };
  })(),
})) {
  sent = await refuses(() => bridge.listHistoryRuns(), [reply], `list refuses ${label}`);
  assert.equal(sent.length, 1, label);
}
sent = await accepts(() => bridge.listHistoryRuns({ activityKind: "verify" }), replies.verify_list);
assert.deepEqual(sent[0].payload, { activity_kind: "verify", since: null, until: null, after: null });
sent = await accepts(() => bridge.listHistoryRuns({ activityKind: ["sync", "verify"] }), replies.verify_list);
assert.deepEqual(sent[0].payload.activity_kind, ["sync", "verify"]);
await refuses(() => bridge.listHistoryRuns({ activityKind: ["sync", "inventory"] }), [replies.verify_list],
  "a multi-kind page refuses a run outside the selection");
const cursor = "12@2026-01-02T03:04:05.123456Z";
const full = { state: "listed", reason: null, page: {
  runs: Array.from({ length: 25 }, (_, index) => ({
    ...clone(replies.runs[whole].run), run_token: index.toString(16).padStart(32, "0") })),
  next_cursor: cursor,
} };
sent = await accepts(() => bridge.listHistoryRuns({}, cursor), full);
assert.deepEqual(sent[0].payload, { activity_kind: null, since: null, until: null, after: cursor });
await accepts(() => bridge.listHistoryRuns(), { state: "listed", reason: null,
  page: { runs: [], next_cursor: null } });
await accepts(() => bridge.listHistoryRuns({}, cursor), { state: "cursor-invalid", reason: null, page: null });
for (const reason of ["busy", "damaged", "admission-refused", "unavailable"]) {
  await accepts(() => bridge.listHistoryRuns(), unreadable("page", reason));
}
failures = 1;
sent = await refuses(() => bridge.listHistoryRuns(), [], "a lost list is not read again");
assert.equal(sent.length, 1);

const run = (token) => clone(replies.runs[token].run);
const listing = (runs, nextCursor = null) => ({ state: "listed", reason: null,
  page: { runs, next_cursor: nextCursor } });
const context = {activity_kind:"adoption", subject_kind:"comparison", subject_id:"a-to-b",
  source_context:"C:\\A", target_context:"D:\\B", subject_location:null};
const phase = {...replies.counted.runs[forget].run.phases[0], phase:"adoption", items_done:4, items_total:7};
const adoption = {...replies.counted.runs[forget].run, ...context, phases:[phase]};
const pending = {...replies.counted.runs[forgetOpen].run, ...context, subject_id:"b-to-a",
  unfinished:{outcome:"unknown", text:"Adoption outcome unknown."}};
sent = await accepts(() => bridge.listHistoryRuns({activityKind:"adoption"}), listing([pending, adoption]));
assert.equal(sent[0].payload.activity_kind, "adoption");
await accepts(() => bridge.readHistoryRun(adoption.run_token), {...replies.counted.runs[forget], run:adoption});
await accepts(() => bridge.listHistoryRuns(), listing([{...adoption, filesystem_status:"failed", headline:"failed",
  phases:[{...phase, status:"failed", items_done:0}]}]));
const invalidLists = {
  "an adoption with no direction": listing([{...adoption, subject_id:"unknown"}]),
  "an adoption without a donor": listing([{...adoption, source_context:null}]),
  "an adoption without a recipient": listing([{...adoption, target_context:null}]),
  "an adoption with no count": listing([{...adoption, phases:[]}]),
  "an adoption with no reviewed count": listing([{...adoption, phases:[{...phase, items_total:null}]}]),
  "a failed adoption claiming writes": listing([{...adoption, filesystem_status:"failed",
    phases:[{...phase, status:"failed"}]}]),
  "an unfinished adoption with counts": listing([{...pending, phases:[phase]}]),
  "an unfinished adoption without a verdict": listing([{...pending, unfinished:null}]),
  "a cursor after a partial page": listing([run(whole)], cursor),
  "26 runs": { ...full, page: { ...full.page, runs: [...full.page.runs, run(prefix)] } },
  "a run listed twice": listing([run(whole), run(whole)]),
  "a malformed cursor": { ...full, page: { ...full.page, next_cursor: "12@2026-01-02" } },
  "an unknown state": { state: "empty", reason: null, page: null },
  "a listing with a reason": { ...replies.list, reason: "damaged" },
  "an unreadable listing with a page": { ...replies.list, state: "unreadable", reason: "damaged" },
  "an unreadable listing without a reason": unreadable("page", null),
  "an unknown reason": unreadable("page", "locked"),
  "free diagnostic text": unreadable("page", "database disk image is malformed"),
  "a refusal with a page": { ...replies.list, state: "cursor-invalid" },
  "an unknown key": { ...replies.list, detail: null },
  "a missing key": { state: "listed", reason: null },
  "a run with an unknown key": listing([{ ...run(whole), location: null }]),
  "a run without history_holds": listing([(({ history_holds: _, ...rest }) => rest)(run(whole))]),
  "a whole run with a degraded audit": listing([{ ...run(prefix), history_holds: "whole" }]),
  "a prefix of a healthy run": listing([{ ...run(whole), history_holds: "prefix" }]),
  "an unfinished finalized run": listing([{ ...run(whole), history_holds: "unfinished" }]),
  "an interrupted unfinished run": listing([{ ...run(open), history_holds: "interrupted" }]),
  "an unfinished run held whole": listing([{ ...run(open), history_holds: "whole" }]),
  "an unfinished run with an end": listing([{ ...run(open), ended_at: run(whole).ended_at }]),
  "an unfinished run with a headline": listing([{ ...run(open), headline: "completed" }]),
  "a finalized run without an end": listing([{ ...run(whole), ended_at: null }]),
  "an unknown activity kind": listing([{ ...run(whole), activity_kind: "plan" }]),
  "an uppercase run token": listing([{ ...run(whole), run_token: "A".repeat(32) }]),
  "a sync run whose ledger was not recorded": listing([{ ...run(whole), ledger_membership: "unrecorded" }]),
  "a run without a note field": listing([(({ note: _, ...rest }) => rest)(run(whole))]),
  "relationships in a list": listing([{ ...run(whole), earlier_related_run: prefix }]),
  "an empty note": listing([{ ...run(whole), note: "" }]),
  "a note past its bound": listing([{ ...run(whole), note: "x".repeat(257) }]),
  "a note past its bound in astral characters": listing([{ ...run(whole), note: `${run(whole).note}x` }]),
  "a note of two lines": listing([{ ...run(whole), note: "a\nb" }]),
  "a note with a NUL": listing([{ ...run(whole), note: "a\0b" }]),
  "a note that is not valid Unicode": listing([{ ...run(whole), note: "\ud800" }]),
  "a note that is not text": listing([{ ...run(whole), note: 7 }]),
  "an unknown membership": listing([{ ...run(whole), ledger_membership: "maybe" }]),
  "a count as text": listing([{ ...run(whole), item_count: "3" }]),
  "a local time": listing([{ ...run(whole), created_at: "2026-01-02T03:04:05.123456" }]),
  "four phases": listing([{ ...run(whole), phases: Array(4).fill({ phase: "execute",
    status: "completed", items_done: 0, items_total: null, bytes_done: "0", bytes_total: null,
    error: null }) }]),
};
for (const [label, reply] of Object.entries(invalidLists)) {
  sent = await refuses(() => bridge.listHistoryRuns(), [reply], `list refuses ${label}`);
  assert.equal(sent.length, 1, label);
}
await refuses(() => bridge.listHistoryRuns({ activityKind: "verify" }), [replies.list], "list refuses a run of another kind");

// A time range: the real bounded listing, sent as given; a run outside it is refused.
const range = replies.bounded.range;
sent = await accepts(() => bridge.listHistoryRuns(range), replies.bounded.list);
assert.deepEqual(sent[0].payload, { activity_kind: null, since: range.since, until: range.until, after: null });
assert.ok(replies.bounded.list.page.runs.length > 0);
for (const [label, filter] of Object.entries({
  "a run at until": { until: range.until.replace(".124Z", ".123Z") },
  "a run before since": { since: range.until },
  "a run outside the whole range": { since: "2026-03-08T08:00:00.000Z", until: "2026-03-09T07:00:00.000Z" },
})) {
  sent = await refuses(() => bridge.listHistoryRuns(filter), [replies.bounded.list], `list refuses ${label}`);
  assert.equal(sent.length, 1, label);
}
await accepts(() => bridge.listHistoryRuns({ since: range.since }), replies.bounded.list);
await accepts(() => bridge.listHistoryRuns({ until: range.until }), replies.bounded.list);

// read_history_run: what History holds, by the run-scope rule.
const holds = Object.fromEntries([whole, prefix, open, verify].map((token) => [token,
  replies.runs[token].run.history_holds]));
assert.deepEqual(holds, { [whole]: "whole", [prefix]: "prefix", [open]: "unfinished", [verify]: "whole" });
for (const token of [whole, prefix, open, verify]) {
  sent = await accepts(() => bridge.readHistoryRun(token), replies.runs[token]);
  assert.deepEqual(sent.map((request) => [request.command, request.payload]),
    [["read_history_run", { run_token: token }]]);
}
await accepts(() => bridge.readHistoryRun(whole), { state: "unknown-run", reason: null, run: null });
await accepts(() => bridge.readHistoryRun(whole), unreadable("run", "damaged"));
const linked = (earlier, later) => ({ ...replies.runs[whole],
  run: { ...run(whole), earlier_related_run: earlier, later_related_run: later } });
await accepts(() => bridge.readHistoryRun(whole), linked(open, prefix));
for (const [label, reply] of Object.entries({
  "link to itself": linked(whole, null),
  "invalid link": linked(null, "unknown"),
  "same run in both directions": linked(prefix, prefix),
  "another run": replies.runs[prefix],
  "an unknown run with a summary": { ...replies.runs[whole], state: "unknown-run" },
  "a found run without one": { state: "found", reason: null, run: null },
  "a changed run": { state: "run-changed", reason: null, run: null },
  "a listing": replies.list,
})) {
  sent = await refuses(() => bridge.readHistoryRun(whole), [reply], `summary refuses ${label}`);
  assert.equal(sent.length, 1, label);
}

// A slow list or summary has no deadline; it reports its delay and settles.
for (const [call, reply] of [
  [(onDelayed) => bridge.listHistoryRuns({}, null, onDelayed), replies.list],
  [(onDelayed) => bridge.readHistoryRun(whole, onDelayed), replies.runs[whole]],
  // A page can wait behind a list or summary on the one History reader.
  [(onDelayed) => bridge.readHistoryItems(whole, 0, null, null, onDelayed), replies.items[whole]],
  // A save can wait behind another program's lock.
  [(onDelayed) => bridge.saveHistoryNote(whole, null, "x", onDelayed), replies.notes.saved],
]) {
  let release;
  hold = new Promise((resolve) => { release = resolve; });
  const delays = [];
  const firstTimer = nextTimer;
  queued.push(reply);
  const pending = call((status) => delays.push(status));
  await flush();
  const waiting = [...timers].filter(([token]) => token >= firstTimer);
  assert.deepEqual(waiting.map(([, timer]) => timer.milliseconds), [5000],
    "one feedback timer and no deadline");
  const [[token, feedback]] = waiting;
  timers.delete(token);
  feedback.callback();
  assert.deepEqual(delays, [{ state: "pending", check: null }]);
  hold = null;
  release();
  assert.deepEqual(await pending, reply);
}

// read_history_items: one traversal inside the watermark its first page captured.
sent = await accepts(() => bridge.readHistoryItems(whole), replies.items[whole]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]),
  [["read_history_items", { run_token: whole, after_order: 0, through_order: null, removed_item_count: null }]]);
await accepts(() => bridge.readHistoryItems(verify), replies.items[verify]);
await accepts(() => bridge.readHistoryItems(open), replies.items[open]);
const firstPage = replies.items[whole].page;
const entry = (order) => ({ ...clone(firstPage.items[0]), item_order: order });
const page = (after, through, count, hasMore = after + count < through) => ({
  state: "listed", reason: null, page: { run_token: whole, through_order: through, removed_item_count: 5,
    next_after_order: after + count, has_more: hasMore,
    items: Array.from({ length: count }, (_, index) => entry(after + index + 1)) },
});
sent = await accepts(() => bridge.readHistoryItems(whole, 32, 100, 5), page(32, 100, 32));
assert.deepEqual(sent[0].payload,
  { run_token: whole, after_order: 32, through_order: 100, removed_item_count: 5 });
await accepts(() => bridge.readHistoryItems(whole, 96, 100, 5), page(96, 100, 4));
await accepts(() => bridge.readHistoryItems(whole, 100, 100, 5), page(100, 100, 0));
await accepts(() => bridge.readHistoryItems(whole), { state: "unknown-run", reason: null, page: null });
await accepts(() => bridge.readHistoryItems(whole, 32, 100, 5), { state: "run-changed", reason: null, page: null });
await accepts(() => bridge.readHistoryItems(whole, 32, 100, 5), unreadable("page", "unavailable"));
failures = 1;
sent = await refuses(() => bridge.readHistoryItems(whole, 32, 100, 5), [], "a lost page is not read again");
assert.equal(sent.length, 1);

const invalidPages = [
  ["a changed run on a first page", [whole], { state: "run-changed", reason: null, page: null }],
  ["an unknown run mid-traversal", [whole, 32, 100, 5], { state: "unknown-run", reason: null, page: null }],
  ["another watermark", [whole, 32, 100, 5], page(32, 99, 32)],
  ["another removed count", [whole, 32, 100, 4], page(32, 100, 32)],
  ["no removed count", [whole], (() => {
    const reply = clone(replies.items[whole]);
    delete reply.page.removed_item_count;
    return reply;
  })()],
  ["another run's page", [prefix], replies.items[whole]],
  ["a skipped item", [whole, 32, 100, 5], (() => {
    const reply = page(32, 100, 32);
    reply.page.items[3].item_order = 37;
    return reply;
  })()],
  ["a page past its watermark", [whole, 96, 100, 5], page(96, 100, 5, false)],
  ["more after a partial page", [whole, 32, 100, 5], page(32, 100, 4, true)],
  ["nothing more before the watermark", [whole, 32, 100, 5], page(32, 100, 32, false)],
  ["33 items", [whole, 32, 400, 5], page(32, 400, 33)],
  ["a wrong next place", [whole, 32, 100, 5], (() => {
    const reply = page(32, 100, 32);
    reply.page.next_after_order = 63;
    return reply;
  })()],
  ["an item of no known type", [whole], (() => {
    const reply = clone(replies.items[whole]);
    reply.page.items[0].item.item_type = "event";
    return reply;
  })()],
  ["an integrity item of a sync phase", [verify], (() => {
    const reply = clone(replies.items[verify]);
    reply.page.items[0].item.phase = "execute";
    return reply;
  })()],
  ["an unknown key", [whole], { ...replies.items[whole], detail: null }],
];
for (const [label, args, reply] of invalidPages) {
  sent = await refuses(() => bridge.readHistoryItems(...args), [reply], `items refuse ${label}`);
  assert.equal(sent.length, 1, `${label}: an invalid page is not read again`);
}

// save_history_note: every real answer, its text sent as it is, and nothing else.
for (const [label, reply] of Object.entries(replies.notes)) {
  sent = await accepts(() => bridge.saveHistoryNote(whole, null, " mine\n"), reply);
  assert.deepEqual(sent.map((request) => [request.command, request.payload]),
    [["save_history_note", { run_token: whole, expected_note: null, note: " mine\n" }]], label);
}
sent = await accepts(() => bridge.saveHistoryNote(whole, "\ufeffone\ufeff", null), replies.notes.saved);
assert.deepEqual(sent[0].payload, { run_token: whole, expected_note: "\ufeffone\ufeff", note: null });
await accepts(() => bridge.saveHistoryNote(whole, null, "x".repeat(1024)), replies.notes["note-invalid"]);
failures = 1;
sent = await refuses(() => bridge.saveHistoryNote(whole, null, "x"), [], "a lost save is not sent again");
assert.equal(sent.length, 1);
const noteReply = (patch) => ({ state: "saved", note: "x", reason: null, direction: null, ...patch });
const noteRefusal = (patch) => noteReply({ state: "refused", note: null, reason: "history-in-use", direction: "Wait.", ...patch });
await accepts(() => bridge.saveHistoryNote(whole, null, "x"), noteRefusal({}));
for (const [label, reply] of Object.entries({
  "an unknown state": noteReply({ state: "queued" }),
  "no note field": { state: "saved", reason: null, direction: null },
  "an unknown key": noteReply({ detail: null }),
  "an empty note": noteReply({ note: "" }),
  "a note past its bound": noteReply({ note: "x".repeat(257) }),
  "a changed note of two lines": noteReply({ state: "changed", note: "a\nb" }),
  "a saved note with a reason": noteReply({ reason: "note-invalid" }),
  "a changed note with a direction": noteReply({ state: "changed", direction: "Wait." }),
  "an unknown run with a note": noteReply({ state: "unknown-run" }),
  "an unknown run with a reason": noteReply({ state: "unknown-run", note: null, reason: "history-in-use" }),
  "an unknown reason": noteRefusal({ reason: "busy" }),
  "a refusal without a reason": noteRefusal({ reason: null }),
  "a refusal with a note": noteRefusal({ note: "x" }),
  "a held History without a direction": noteRefusal({ direction: null }),
  "an unusable History without a direction": noteRefusal({ reason: "history-unavailable", direction: null }),
  "a direction past its bound": noteRefusal({ direction: "x".repeat(1025) }),
  "an invalid note with a direction": noteRefusal({ reason: "note-invalid" }),
})) {
  sent = await refuses(() => bridge.saveHistoryNote(whole, null, "x"), [reply], `a note's save refuses ${label}`);
  assert.equal(sent.length, 1, label);
}

// Payloads are built only from valid arguments.
for (const [label, call] of Object.entries({
  "an unknown kind": () => bridge.listHistoryRuns({ activityKind: "plan" }),
  "repeated kinds": () => bridge.listHistoryRuns({ activityKind: ["sync", "sync"] }),
  "invalid kinds": () => bridge.listHistoryRuns({ activityKind: ["sync", "plan"] }),
  "a kind that is not text": () => bridge.listHistoryRuns({ activityKind: 1 }),
  "a malformed cursor": () => bridge.listHistoryRuns({}, "12@2026"),
  "a zero cursor id": () => bridge.listHistoryRuns({}, "0@2026-01-02T03:04:05Z"),
  "a date without a time": () => bridge.listHistoryRuns({ since: "2026-03-08" }),
  "microseconds": () => bridge.listHistoryRuns({ since: "2026-03-08T08:00:00.000000Z" }),
  "an offset": () => bridge.listHistoryRuns({ until: "2026-03-08T08:00:00.000+00:00" }),
  "a day February lacks": () => bridge.listHistoryRuns({ since: "2026-02-30T00:00:00.000Z" }),
  "24:00": () => bridge.listHistoryRuns({ until: "2026-03-08T24:00:00.000Z" }),
  "month 13": () => bridge.listHistoryRuns({ since: "2026-13-01T00:00:00.000Z" }),
  "day 32": () => bridge.listHistoryRuns({ until: "2026-02-32T00:00:00.000Z" }),
  "a leap second": () => bridge.listHistoryRuns({ since: "2026-12-31T23:59:60.000Z" }),
  "year zero": () => bridge.listHistoryRuns({ since: "0000-01-01T00:00:00.000Z" }),
  "a Date": () => bridge.listHistoryRuns({ since: new Date(0) }),
  "an empty range": () => bridge.listHistoryRuns({ since: "2026-03-08T08:00:00.000Z",
    until: "2026-03-08T08:00:00.000Z" }),
  "a reversed range": () => bridge.listHistoryRuns({ since: "2026-03-09T07:00:00.000Z",
    until: "2026-03-08T08:00:00.000Z" }),
  "a run token of another shape": () => bridge.readHistoryRun("run-1"),
  "an uppercase run token": () => bridge.readHistoryRun("A".repeat(32)),
  "no run token": () => bridge.readHistoryItems(),
  "a later page without a watermark": () => bridge.readHistoryItems(whole, 32),
  "a place past the watermark": () => bridge.readHistoryItems(whole, 101, 100, 5),
  "a negative place": () => bridge.readHistoryItems(whole, -1, 100, 5),
  "a fractional watermark": () => bridge.readHistoryItems(whole, 0, 1.5, 5),
  "an unsafe watermark": () => bridge.readHistoryItems(whole, 0, 2 ** 53, 5),
  "a watermark without its removed count": () => bridge.readHistoryItems(whole, 32, 100),
  "a removed count without its watermark": () => bridge.readHistoryItems(whole, 0, null, 5),
  "a negative removed count": () => bridge.readHistoryItems(whole, 32, 100, -1),
  "a note for no run": () => bridge.saveHistoryNote("run-1", null, "x"),
  "a note that is not text": () => bridge.saveHistoryNote(whole, null, 7),
  "no note argument": () => bridge.saveHistoryNote(whole, null),
  "a note past the ingress bound": () => bridge.saveHistoryNote(whole, null, "x".repeat(1025)),
  "a replaced note past the ingress bound": () => bridge.saveHistoryNote(whole, "x".repeat(1025), "x"),
  "a note that is not valid Unicode": () => bridge.saveHistoryNote(whole, null, "\ud800"),
})) {
  refusesArguments(call, label);
}

assert.equal(queued.length, 0);
console.log("ok");
