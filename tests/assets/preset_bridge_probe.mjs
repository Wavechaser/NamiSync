// Known answers for the preset wrappers and their exact reply validators
// (M2-B13b). argv: bridge.js path, then the catalog's preset work classes as
// JSON ({command: "direct" | "async-small"}), so a wrapper that waits on the
// wrong transport fails here.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";
import { linkedAssetSource } from "./asset_modules.mjs";
import { TestEventTarget } from "./_event_target.mjs";

const bridgePath = process.argv[2];
const work = JSON.parse(process.argv[3]);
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
function post(data) {
  for (const { handler } of [...messages.listeners.get("message")]) handler({ data });
}
globalThis.chrome = { webview: messages };
globalThis.window = { addEventListener() {}, removeEventListener() {}, pywebview: { api: null } };

const requests = [];
const observations = [];
const queued = [];
let failures = 0;
let holdCompletion = false;
let heldCompletion = null;
let wireId = 0;
const hex = () => (++wireId).toString(16).padStart(32, "0");

window.pywebview.api = { async dispatch(raw) {
  if (raw.startsWith("ack:")) return true;
  if (raw.startsWith("observe:")) {
    observations.push(raw);
    return { transport_version: 1, state: "unavailable", generation: 3, request_id: raw.split(":")[1],
      response_token: null, completion_token: null, response: null };
  }
  const request = JSON.parse(raw);
  requests.push(request);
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
  assert.ok(["direct", "async-small"].includes(work[request.command]), request.command);
  if (work[request.command] === "direct") {
    return { transport_version: 1, response_token: hex(), response };
  }
  const completion = { phase: "completion", generation: 3, request_id: request.request_id,
    completion_token: hex() };
  const deliver = () => post({ kind: "namisync.command-completion.v1", ...completion, response });
  if (holdCompletion) heldCompletion = deliver;
  else setImmediate(deliver);
  return { transport_version: 1, response_token: hex(), completion };
} };

const source = linkedAssetSource(await readFile(bridgePath, "utf8"), bridgePath);
const bridge = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
bridge.markBridgeOperational();

async function flush() {
  for (let turn = 0; turn < 50; turn += 1) await new Promise((resolve) => setImmediate(resolve));
}

// One reply per attempt; returns the requests the call made.
async function accepts(call, replies, expected = replies.at(-1)) {
  const before = requests.length;
  queued.push(...replies);
  assert.deepEqual(await call(), expected);
  assert.equal(queued.length, 0);
  return requests.slice(before);
}

async function refuses(call, replies, label, error = { name: "BridgeTransportError" }) {
  const before = requests.length;
  queued.push(...replies);
  await assert.rejects(call(), error, label);
  assert.equal(queued.length, 0, label);
  return requests.slice(before);
}

function refusesArguments(call, label) {
  const before = requests.length;
  assert.throws(call, TypeError, label);
  assert.equal(requests.length, before, `${label}: nothing is sent`);
}

const slot = (digit) => `slot-${digit.repeat(32)}`;
const options = {
  filters: ["*.tmp"], deletion_policy: "trash", trash_on_update: true,
  preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
  propagate_source_casing: false, verify_after_execute: false,
};
// The listed flags of `options`: its keys, preservation flattened, filters only counted.
const flags = {
  deletion_policy: "trash", trash_on_update: true, preserve_created: true, preserve_acl: false,
  propagate_source_casing: false, verify_after_execute: false, filter_count: 1,
};
const sync = { name: "Mirror", kind: "sync", source: "Photos\\2026", target: "", root: null, flags,
  source_serial: "A", target_serial: "B", root_serial: null,
  folders_key: "a".repeat(64) };
const inventory = { name: "Archive 🌊", kind: "inventory", source: null, target: null, root: "Archive",
  source_serial: null, target_serial: null, root_serial: "A",
  flags: null, folders_key: "b".repeat(64) };
const listing = (count) => Array.from({ length: count }, (_, index) => ({ ...sync, name: `Preset ${index}` }));

// read_presets: the listing, read again once after a lost reply.
sync.shell_id = "1".repeat(32);
inventory.shell_id = "2".repeat(32);
let sent = await accepts(() => bridge.readPresets(), [{ state: "ready", presets: [sync, inventory] }]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]), [["read_presets", {}]]);
await accepts(() => bridge.readPresets(), [{ state: "ready", presets: [{ ...sync, flags: {
  deletion_policy: "additive", trash_on_update: false, preserve_created: false, preserve_acl: true,
  propagate_source_casing: true, verify_after_execute: true, filter_count: 0,
} }, { ...sync, name: "Most filters", flags: { ...flags, filter_count: 64 } }] }]);
for (const state of ["damaged", "newer-version"]) {
  await accepts(() => bridge.readPresets(), [{ state, presets: [] }]);
}
// The bounds themselves: 32 presets, 64 characters (128 UTF-16 units), the longest path.
await accepts(() => bridge.readPresets(), [{ state: "ready", presets: [
  ...listing(31),
  { ...inventory, name: "🌊".repeat(64), root: `${"a".repeat(254)}\\`.repeat(129).slice(0, 32767) },
] }]);
failures = 1;
sent = await accepts(() => bridge.readPresets(), [{ state: "ready", presets: [] }]);
assert.equal(sent.length, 2, "a lost read is read once more");
assert.deepEqual(sent[1].payload, sent[0].payload);
failures = 2;
sent = await refuses(() => bridge.readPresets(), [], "a read is retried only once");
assert.equal(sent.length, 2);
sent = await refuses(() => bridge.readPresets(), [{ error: "slot_unavailable" }], "a refused read",
  { name: "BridgeCommandError", code: "slot_unavailable" });
assert.equal(sent.length, 1, "only a lost read is read again, never a refused one");

const invalidReads = {
  "a short folders key": { state: "ready", presets: [{ ...sync, folders_key: "a".repeat(63) }] },
  "missing serial": { state: "ready", presets: [{ ...sync, source_serial: null }] },
  "long serial": { state: "ready", presets: [{ ...inventory, root_serial: "x".repeat(261) }] },
  "absent role serial": { state: "ready", presets: [{ ...sync, root_serial: "A" }] },
  "a missing folders key": { state: "ready", presets: [(({ folders_key: _, ...rest }) => rest)(sync)] },
  "presets under a damaged file": { state: "damaged", presets: [sync] },
  "presets under a newer file": { state: "newer-version", presets: [inventory] },
  "33 presets": { state: "ready", presets: listing(33) },
  "an unknown state": { state: "empty", presets: [] },
  "an unknown key": { state: "ready", presets: [], revision: 1 },
  "a missing key": { state: "ready" },
  "presets not a list": { state: "ready", presets: { length: 0 } },
  "a sync preset with a root": { state: "ready", presets: [{ ...sync, root: "Archive" }] },
  "a sync preset without a target": { state: "ready", presets: [{ ...sync, target: null }] },
  "an inventory preset with a source": { state: "ready", presets: [{ ...inventory, source: "" }] },
  "an inventory preset without a root": { state: "ready", presets: [{ ...inventory, root: null }] },
  "an unknown kind": { state: "ready", presets: [{ ...sync, kind: "mirror" }] },
  "a summary's unknown key": { state: "ready", presets: [{ ...sync, options }] },
  "a summary without flags": { state: "ready", presets: [(({ flags: _, ...rest }) => rest)(sync)] },
  "a sync preset without flags": { state: "ready", presets: [{ ...sync, flags: null }] },
  "an inventory preset with flags": { state: "ready", presets: [{ ...inventory, flags }] },
  "flags with filters": { state: "ready", presets: [{ ...sync, flags: { ...flags, filters: [] } }] },
  "flags as Setup options": { state: "ready", presets: [{ ...sync, flags: options }] },
  "flags with ADS": { state: "ready", presets: [{ ...sync, flags: { ...flags, preserve_ads: false } }] },
  "flags missing a switch": { state: "ready", presets: [{ ...sync,
    flags: (({ preserve_acl: _, ...rest }) => rest)(flags) }] },
  "a mirror deletion policy": { state: "ready", presets: [{ ...sync,
    flags: { ...flags, deletion_policy: "mirror" } }] },
  "a switch that is not a boolean": { state: "ready", presets: [{ ...sync,
    flags: { ...flags, verify_after_execute: 1 } }] },
  "flags without a filter count": { state: "ready", presets: [{ ...sync,
    flags: (({ filter_count: _, ...rest }) => rest)(flags) }] },
  "65 filters": { state: "ready", presets: [{ ...sync, flags: { ...flags, filter_count: 65 } }] },
  "a negative filter count": { state: "ready", presets: [{ ...sync, flags: { ...flags, filter_count: -1 } }] },
  "a fractional filter count": { state: "ready", presets: [{ ...sync, flags: { ...flags, filter_count: 1.5 } }] },
  "a filter count as text": { state: "ready", presets: [{ ...sync, flags: { ...flags, filter_count: "1" } }] },
  "a name listed twice": { state: "ready", presets: [sync, { ...inventory, name: sync.name }] },
  "an empty name": { state: "ready", presets: [{ ...sync, name: "" }] },
  "a 65-character name": { state: "ready", presets: [{ ...sync, name: "n".repeat(65) }] },
  "a control character": { state: "ready", presets: [{ ...sync, name: "a\u0007b" }] },
  "a lone surrogate": { state: "ready", presets: [{ ...sync, name: "\ud800" }] },
  "a name that is not text": { state: "ready", presets: [{ ...sync, name: 7 }] },
  "a drive": { state: "ready", presets: [{ ...sync, source: "C:\\Photos" }] },
  "a forward slash": { state: "ready", presets: [{ ...sync, source: "Photos/2026" }] },
  "a leading separator": { state: "ready", presets: [{ ...sync, source: "\\Photos" }] },
  "an empty component": { state: "ready", presets: [{ ...sync, source: "Photos\\\\2026" }] },
  "a parent component": { state: "ready", presets: [{ ...sync, source: "..\\Photos" }] },
  "a path control character": { state: "ready", presets: [{ ...sync, target: "a\tb" }] },
  "a path past 32767 units": { state: "ready", presets: [{ ...inventory, root: "a".repeat(32768) }] },
};
for (const [label, reply] of Object.entries(invalidReads)) {
  sent = await refuses(() => bridge.readPresets(), [reply, reply], `read refuses ${label}`);
  assert.equal(sent.length, 2, label);
}

// probe_presets: availability without a slot, never retried.
const availability = [
  { name: "Mirror", folders_key: sync.folders_key, source_state: "resolved", target_state: "offline", root_state: null,
    source_label: "Photos", target_label: null, root_label: null },
  { name: "Archive", folders_key: inventory.folders_key, source_state: null, target_state: null, root_state: "ambiguous",
    source_label: null, target_label: null, root_label: null },
];
sent = await accepts(() => bridge.probePresets(), [{ state: "ready", presets: availability }]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]), [["probe_presets", {}]]);
await accepts(() => bridge.probePresets(), [{ state: "damaged", presets: [] }]);
await accepts(() => bridge.probePresets(), [{ state: "ready", presets: [
  { ...availability[0], source_state: "missing", target_state: "unavailable", target_label: "Disk" },
] }]);
failures = 1;
sent = await refuses(() => bridge.probePresets(), [], "a lost probe is not retried");
assert.equal(sent.length, 1);
const invalidProbes = {
  "uppercase hex": { state: "ready", presets: [{ ...availability[0], folders_key: "A".repeat(64) }] },
  "offline label": { state: "ready", presets: [{ ...availability[0], target_label: "Disk" }] },
  "long label": { state: "ready", presets: [{ ...availability[0], source_label: "🌊".repeat(33) }] },
  "a non-string key": { state: "ready", presets: [{ ...availability[1], folders_key: [inventory.folders_key] }] },
  "presets under a damaged file": { state: "damaged", presets: availability },
  "33 presets": { state: "ready", presets: Array.from({ length: 33 },
    (_, index) => ({ ...availability[1], name: `Preset ${index}` })) },
  "a root beside a source": { state: "ready", presets: [{ ...availability[0], root_state: "resolved" }] },
  "a source without a target": { state: "ready", presets: [{ ...availability[0], target_state: null }] },
  "no location": { state: "ready", presets: [{ ...availability[1], root_state: null }] },
  "an unknown root state": { state: "ready", presets: [{ ...availability[1], root_state: "online" }] },
  "an unknown source state": { state: "ready", presets: [{ ...availability[0], source_state: "online" }] },
  "an unknown target state": { state: "ready", presets: [{ ...availability[0], target_state: 1 }] },
  "a slot": { state: "ready", presets: [{ ...availability[1], choice_id: slot("1") }] },
  "a missing key": { state: "ready", presets: [{ name: "Archive", root_state: "resolved" }] },
  "a name listed twice": { state: "ready", presets: [availability[0], { ...availability[1], name: "Mirror" }] },
  "an unknown key": { state: "ready", presets: [], detail: null },
};
for (const [label, reply] of Object.entries(invalidProbes)) {
  sent = await refuses(() => bridge.probePresets(), [reply], `probe refuses ${label}`);
  assert.equal(sent.length, 1, label);
}

// apply_preset: fresh choices, a slot only when resolved, and never a continuation.
delete sync.shell_id;
delete inventory.shell_id;
const resolved = (purpose, digit) => ({ purpose, state: "resolved", choice_id: slot(digit),
  continuation_id: null, display: `E:\\${purpose}`, location_id: "4", candidates: ["E:\\"], detail: null });
const changed = { purpose: "target", state: "changed", choice_id: null, continuation_id: null,
  display: null, location_id: null, candidates: [], detail: "the volume changed" };
const ambiguous = { purpose: "inventory", state: "ambiguous", choice_id: null, continuation_id: null,
  display: null, location_id: null, candidates: ["E:\\", "F:\\"], detail: null };
const appliedSync = { disposition: "applied", reason: null, preset: sync,
  source: resolved("source", "1"), target: changed, root: null, options };
const appliedInventory = { disposition: "applied", reason: null, preset: inventory,
  source: null, target: null, root: ambiguous, options: null };
const refusedApply = { disposition: "refused", reason: "not-found", preset: null,
  source: null, target: null, root: null, options: null };
sent = await accepts(() => bridge.applyPreset("MIRROR"), [appliedSync]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]),
  [["apply_preset", { name: "MIRROR" }]]);
await accepts(() => bridge.applyPreset("Archive 🌊"), [appliedInventory]);
await accepts(() => bridge.applyPreset("🌊".repeat(128)), [refusedApply]);
for (const reason of ["damaged", "newer-version", "placement"]) {
  await accepts(() => bridge.applyPreset("Mirror"), [{ ...refusedApply, reason }]);
}
const invalidApplications = {
  "a continuation": { ...appliedInventory, root: { ...ambiguous, continuation_id: slot("2") } },
  "a resolved choice without a slot": { ...appliedSync, source: { ...resolved("source", "1"), choice_id: null } },
  "a slot on an unresolved choice": { ...appliedSync, target: { ...changed, choice_id: slot("3") } },
  "a refusal without a reason": { ...refusedApply, reason: null },
  "an unknown reason": { ...refusedApply, reason: "busy" },
  "an application with a reason": { ...appliedSync, reason: "not-found" },
  "a refusal with a preset": { ...refusedApply, preset: sync },
  "a refusal with options": { ...refusedApply, options },
  "a sync preset with a root": { ...appliedSync, root: resolved("inventory", "5") },
  "a sync preset without options": { ...appliedSync, options: null },
  "a sync preset without a target": { ...appliedSync, target: null },
  "an inventory preset with options": { ...appliedInventory, options },
  "an inventory preset with a source": { ...appliedInventory, source: resolved("source", "1") },
  "a choice for another purpose": { ...appliedSync, source: resolved("target", "1") },
  "a mismatched summary": { ...appliedSync, preset: { ...sync, root: "" } },
  "an applied summary without flags": { ...appliedSync, preset: { ...sync, flags: null } },
  "options with ADS": { ...appliedSync, options: { ...options,
    preservation: { ...options.preservation, preserve_ads: true } } },
  "an unknown disposition": { ...appliedSync, disposition: "ready" },
  "an unknown key": { ...refusedApply, task_id: null },
};
for (const [label, reply] of Object.entries(invalidApplications)) {
  sent = await refuses(() => bridge.applyPreset("Mirror"), [reply], `apply refuses ${label}`);
  assert.equal(sent.length, 1, `${label}: apply is not retried`);
}

// edit_setup (M2-B9a): the same fresh choices for a started task's own folders,
// each with text to show whether or not it was found; never replayed.
const editedTask = `task-${"4".repeat(32)}`;
const unfound = { ...changed, display: "T:\\started" };
const editedSync = { task_id: editedTask, task_kind: "sync-plan",
  source: resolved("source", "1"), target: unfound, root: null, options };
const editedInventory = { task_id: editedTask, task_kind: "inventory",
  source: null, target: null, root: { ...ambiguous, display: "R:\\started" }, options: null };
sent = await accepts(() => bridge.editSetup(editedTask), [editedSync]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]), [["edit_setup", { task_id: editedTask }]]);
await accepts(() => bridge.editSetup(editedTask), [editedInventory]);
for (const [label, reply] of Object.entries({
  "another task": { ...editedSync, task_id: `task-${"5".repeat(32)}` },
  "a continuation": { ...editedInventory, root: { ...editedInventory.root, continuation_id: slot("2") } },
  "a resolved choice without a slot": { ...editedSync, source: { ...resolved("source", "1"), choice_id: null } },
  "a slot on an unresolved choice": { ...editedSync, target: { ...unfound, choice_id: slot("3") } },
  "an unfound folder without text": { ...editedSync, target: changed },
  "a choice for another purpose": { ...editedSync, source: resolved("target", "1") },
  "a sync draft without options": { ...editedSync, options: null },
  "a sync draft with a root": { ...editedSync, root: resolved("inventory", "5") },
  "an inventory draft with options": { ...editedInventory, options },
  "an inventory draft with a source": { ...editedInventory, source: resolved("source", "1") },
  "an unknown kind": { ...editedSync, task_kind: "verify" },
  "an unknown key": { ...editedSync, recents: null },
})) {
  sent = await refuses(() => bridge.editSetup(editedTask), [reply], `edit refuses ${label}`);
  assert.equal(sent.length, 1, `${label}: the folders are not admitted again`);
}
for (const task of [null, "", "task-1", editedTask.toUpperCase()]) {
  refusesArguments(() => bridge.editSetup(task), "edit needs a task id");
}

// replace_task (M2-B9b): one submission each, with the draft's choices or none;
// the answer is another task's start, or the one question a loss was not accepted for.
const replacedSession = "a".repeat(32);
const replacementTask = `task-${"6".repeat(32)}`;
const replacement = { task_id: replacementTask, request_id: "7".repeat(32), session_id: "8".repeat(32) };
const asks = { disposition: "confirmation-required", revision: 3, state: "reviewing", session: null, refusal: null };
const drafts = {
  "Retry": null,
  "a Sync draft": { source_id: slot("1"), target_id: slot("2"), options },
  "an Inventory draft": { root_id: slot("3") },
};
const commandIds = new Set();
for (const [label, setup] of Object.entries(drafts)) {
  for (const [accepted, reply] of [[false, replacement], [false, asks], [true, replacement]]) {
    sent = await accepts(() => bridge.replaceTask(editedTask, replacedSession, setup, accepted), [reply]);
    const [{ command, payload: { command_id, ...payload } }] = sent;
    assert.deepEqual([sent.length, command, payload],
      [1, "replace_task", { task_id: editedTask, session_id: replacedSession, setup, accept_loss: accepted }], label);
    assert.match(command_id, /^[0-9a-f]{32}$/);
    commandIds.add(command_id);
  }
}
assert.equal(commandIds.size, 9, "a confirmed start is a new command");
for (const [label, reply, accepted = false] of [
  ["the replaced task itself", { ...replacement, task_id: editedTask }],
  ["a start without its session", { ...replacement, session_id: null }],
  ["an unknown key", { ...replacement, kept: null }],
  ["a question once the loss is accepted", asks, true],
  ["a question with a session", { ...asks, session: replacedSession }],
  ["a question with a refusal", { ...asks, refusal: "task_capacity" }],
  ["a question in another state", { ...asks, state: "executing" }],
  ["another disposition", { ...asks, disposition: "replaced" }],
  ["a question without its revision", { ...asks, revision: null }],
]) {
  sent = await refuses(() => bridge.replaceTask(editedTask, replacedSession, null, accepted), [reply], `replace refuses ${label}`,
    { name: "StartPlanUncertainError" });
  assert.equal(sent.length, 1, `${label}: never sent again`);
}
await refuses(() => bridge.replaceTask(editedTask, replacedSession, null, false), [{ error: "task_capacity" }], "a refusal",
  { code: "task_capacity" });
for (const [task, session, setup, accepted] of [
  [null, replacedSession, null, false], [editedTask, null, null, false], [editedTask, replacedSession, undefined, false],
  [editedTask, replacedSession, null, null], [editedTask, replacedSession, { root_id: "slot-1" }, false],
  [editedTask, replacedSession, { source_id: slot("1"), target_id: slot("2") }, false],
  [editedTask, replacedSession, { source_id: slot("1"), target_id: slot("2"), options, root_id: slot("3") }, false],
]) {
  refusesArguments(() => bridge.replaceTask(task, session, setup, accepted), "replace needs a finished task");
}

for (const name of [7, null, "n".repeat(257), "🌊".repeat(129), "\udc00"]) {
  refusesArguments(() => bridge.applyPreset(name), "apply needs a bounded name");
}

// Changes: one submission each, validated against what was asked.
const change = (disposition, name = null, setAside = null) => ({
  disposition, reason: null, name, set_aside: setAside,
});
const refusal = (reason) => ({ disposition: "refused", reason, name: null, set_aside: null });

sent = await accepts(() => bridge.saveSyncPreset("Mirror", slot("1"), slot("2"), options),
  [change("saved", "Mirror")]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]), [["save_preset", {
  name: "Mirror", kind: "sync", source_id: slot("1"), target_id: slot("2"), options,
}]]);
sent = await accepts(() => bridge.saveInventoryPreset("Archive", slot("3")), [refusal("name-taken")]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]), [["save_preset", {
  name: "Archive", kind: "inventory", root_id: slot("3"),
}]]);
await accepts(() => bridge.saveInventoryPreset("", slot("3")), [refusal("name-invalid")]);
sent = await accepts(() => bridge.renamePreset("mirror", "Daily"), [change("renamed", "Daily")]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]),
  [["rename_preset", { name: "mirror", new_name: "Daily" }]]);
sent = await accepts(() => bridge.deletePreset("daily"), [change("deleted")]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]),
  [["delete_preset", { name: "daily" }]]);
const reorder = () => bridge.reorderPresets("sync", ["One", "Two"], 0, 1);
sent = await accepts(reorder, [change("reordered")]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]),
  [["reorder_presets", { kind: "sync", names: ["One", "Two"], from_index: 0, to_index: 1 }]]);
await accepts(reorder, [refusal("order-changed")]);
const aside = "presets.json.damaged-20261215T000000Z";
sent = await accepts(() => bridge.recoverPresets(), [change("set-aside", null, aside)]);
assert.deepEqual(sent.map((request) => [request.command, request.payload]), [["recover_presets", {}]]);
await accepts(() => bridge.recoverPresets(), [change("set-aside", null, `${aside}-999`)]);
await accepts(() => bridge.recoverPresets(), [refusal("not-damaged")]);
for (const reason of ["damaged", "newer-version", "limit", "not-found", "location-unavailable",
  "locations-overlap", "options-invalid", "placement"]) {
  await accepts(() => bridge.saveInventoryPreset("Archive", slot("3")), [refusal(reason)]);
}

const changes = {
  reorder,
  save: () => bridge.saveSyncPreset("Mirror", slot("1"), slot("2"), options),
  rename: () => bridge.renamePreset("Mirror", "Daily"),
  delete: () => bridge.deletePreset("Mirror"),
  recover: () => bridge.recoverPresets(),
};
const invalidChanges = [
  ["reorder", "a name", change("reordered", "One")],
  ["reorder", "another change", change("deleted")],
  ["save", "a refusal without a reason", refusal(null)],
  ["save", "an unknown reason", refusal("busy")],
  ["save", "a refusal naming a preset", { ...refusal("limit"), name: "Mirror" }],
  ["save", "a refusal with a set-aside file", { ...refusal("damaged"), set_aside: aside }],
  ["save", "a save with a reason", { ...change("saved", "Mirror"), reason: "limit" }],
  ["save", "another preset's name", change("saved", "Other")],
  ["save", "no name", change("saved")],
  ["save", "another change", change("renamed", "Mirror")],
  ["save", "a set-aside file", change("saved", "Mirror", aside)],
  ["save", "an unknown key", { ...change("saved", "Mirror"), preset: sync }],
  ["save", "a missing key", { disposition: "saved", reason: null, name: "Mirror" }],
  ["rename", "the old name", change("renamed", "Mirror")],
  ["rename", "another change", change("saved", "Daily")],
  ["delete", "a name", change("deleted", "Mirror")],
  ["delete", "another change", change("set-aside", null, aside)],
  ["recover", "no set-aside file", change("set-aside")],
  ["recover", "a set-aside path", change("set-aside", null, `C:\\NamiSync\\${aside}`)],
  ["recover", "a set-aside file of another name", change("set-aside", null, "presets.json")],
  ["recover", "a set-aside name with a suffix", change("set-aside", null, `${aside}.bak`)],
  ["recover", "a name", change("set-aside", "Mirror", aside)],
];
for (const [command, label, reply] of invalidChanges) {
  sent = await refuses(changes[command], [reply], `${command} refuses ${label}`);
  assert.equal(sent.length, 1, `${command}: ${label} is not resubmitted`);
}

// A change lost in delivery, or refused by the bridge, is never replayed or observed.
for (const call of Object.values(changes)) {
  failures = 1;
  sent = await refuses(call, [], "an uncertain change rejects");
  assert.equal(sent.length, 1, "an uncertain change is not resubmitted");
}
for (const code of ["slot_unavailable", "source_choice_changed", "target_choice_changed", "inventory_choice_changed"]) {
  const save = code === "inventory_choice_changed" ? () => bridge.saveInventoryPreset("Archive", slot("3")) : changes.save;
  sent = await refuses(save, [{ error: code }], "a stale folder choice", { name: "BridgeCommandError", code });
  assert.equal(sent.length, 1);
}
assert.equal(observations.length, 0, "no preset command is observed");

// A slow change reports its delay, then settles on its own completion.
holdCompletion = true;
const delays = [];
queued.push(change("saved", "Slow"));
const firstTimer = nextTimer;
const slow = bridge.saveInventoryPreset("Slow", slot("3"), (status) => delays.push(status));
await flush();
assert.equal(typeof heldCompletion, "function");
// All three production receivers share one WebView2 message channel.
const assets = pathToFileURL(bridgePath);
const { installReadinessReceiver } = await import(new URL("./readiness.js", assets));
const { installAppearanceReceiver } = await import(new URL("./appearance.js", assets));
globalThis.HTMLElement = class {
  dataset = {};
  style = { setProperty() {} };
};
const root = new HTMLElement();
const readiness = installReadinessReceiver(messages);
const applied = [];
const appearance = installAppearanceReceiver(messages, root, revision => applied.push(revision));
let settled = false;
slow.then(() => { settled = true; });
const challenge = "a".repeat(32);
post({ kind: "namisync.readiness.v1", challenge });
assert.equal(appearance.revision(), 0);
const palette = {
  kind: "namisync.appearance.v4", revision: 2, theme: "dark", material: "mica",
  highContrast: false, advancedColor: false, accentFill: "#123456",
  accentFillHover: "#123456E6", accentFillPressed: "#123456CC",
  accentFillForeground: "#FFFFFF", accentTextFill: "#003E92",
  storageDepth: Array(4).fill(["#123456", "#FFFFFF"]),
};
post(palette);
post({ ...palette, revision: 1, theme: "light" });
await flush();
assert.equal(settled, false);
assert.equal(readiness.revision(), 1);
assert.equal(await readiness.whenReceivedAfter(0), challenge);
assert.deepEqual(applied, [2]);
assert.equal(root.dataset.theme, "dark");
const pending = [...timers].filter(([token, timer]) => token >= firstTimer && timer.milliseconds === 5000);
assert.equal(pending.length, 1, "one feedback timer waits on the change");
const [[feedbackTimer, feedback]] = pending;
timers.delete(feedbackTimer);
feedback.callback();
assert.deepEqual(delays, [{ state: "pending", check: null }]);
heldCompletion();
holdCompletion = false;
assert.deepEqual(await slow, change("saved", "Slow"));
assert.equal(readiness.revision(), 1);
assert.deepEqual(applied, [2]);
readiness.close();
appearance.close();

// Payloads are built only from valid arguments.
for (const [label, call] of Object.entries({
  "a name that is not text": () => bridge.saveInventoryPreset(7, slot("3")),
  "a name past 256 units": () => bridge.saveInventoryPreset("n".repeat(257), slot("3")),
  "a lone surrogate": () => bridge.saveInventoryPreset("\ud800", slot("3")),
  "a forged root": () => bridge.saveInventoryPreset("Archive", "slot-1"),
  "a continuation-shaped root": () => bridge.saveInventoryPreset("Archive", { continuation_id: slot("3") }),
  "a missing target": () => bridge.saveSyncPreset("Mirror", slot("1"), null, options),
  "missing options": () => bridge.saveSyncPreset("Mirror", slot("1"), slot("2")),
  "options with ADS": () => bridge.saveSyncPreset("Mirror", slot("1"), slot("2"),
    { ...options, preservation: { ...options.preservation, preserve_ads: true } }),
  "options with an unknown key": () => bridge.saveSyncPreset("Mirror", slot("1"), slot("2"),
    { ...options, mode: "mirror" }),
  "a new name past 256 units": () => bridge.renamePreset("Mirror", "n".repeat(257)),
  "no new name": () => bridge.renamePreset("Mirror"),
  "a delete without a name": () => bridge.deletePreset(),
  "unknown kind": () => bridge.reorderPresets("other", ["A", "B"], 0, 1),
  "a missing name": () => bridge.reorderPresets("sync", [, "B"], 0, 1),
  "an oversized name": () => bridge.reorderPresets("sync", ["A", "B".repeat(257)], 0, 1),
  "too many names": () => bridge.reorderPresets("sync", Array(33).fill("A"), 0, 1),
  "a negative index": () => bridge.reorderPresets("sync", ["A", "B"], -1, 1),
  "a missing destination": () => bridge.reorderPresets("sync", ["A", "B"], 0, 2),
  "a stationary move": () => bridge.reorderPresets("sync", ["A", "B"], 0, 0),
})) refusesArguments(call, label);
await accepts(() => bridge.renamePreset("🌊".repeat(128), "n".repeat(256)), [refusal("name-invalid")]);

assert.equal(queued.length, 0);
console.log("ok");
