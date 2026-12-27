import { liveSnapshot, terminalSnapshot } from "./task_fixture.mjs";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname } from "node:path";
import { assetModules } from "./asset_modules.mjs";
import { TestEventTarget } from "./_event_target.mjs";


class TestWindow extends TestEventTarget {
  constructor() {
    super();
    this.pywebview = undefined;
  }


}


function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((accept, refuse) => {
    resolve = accept;
    reject = refuse;
  });
  return { promise, resolve, reject };
}


async function turns(count = 12) {
  for (let index = 0; index < count; index += 1) {
    await Promise.resolve();
  }
}

async function waitUntil(predicate, context) {
  for (let turn = 0; turn < 100; turn += 1) {
    if (predicate()) {
      return;
    }
    await Promise.resolve();
  }
  assert.fail(context);
}


const timers = new Map();
const scheduledDelays = [];
let nextTimer = 1;
globalThis.setTimeout = (callback, milliseconds) => {
  const token = nextTimer;
  nextTimer += 1;
  timers.set(token, callback);
  if (milliseconds !== 30000 && milliseconds !== 5000) {
    scheduledDelays.push(milliseconds);
    queueMicrotask(() => {
      if (timers.delete(token)) {
        callback();
      }
    });
  }
  return token;
};
globalThis.clearTimeout = (token) => timers.delete(token);

let nextId = 1;
Object.defineProperty(globalThis, "crypto", {
  configurable: true,
  value: {
    getRandomValues(bytes) {
      assert.ok(bytes instanceof Uint8Array);
      assert.equal(bytes.length, 16);
      bytes.fill(0);
      bytes[15] = nextId;
      nextId += 1;
      return bytes;
    },
  },
});

const testWindow = new TestWindow();
globalThis.window = testWindow;
const requests = [];
const releaseRequests = [];
const closeRequests = [];
const observedLifecycle = [];
const acknowledgments = new Set();
const retainedLifecycleResponses = new Map();
let releaseFailuresRemaining = 0;
let closeFailuresRemaining = 0;
let releaseObservationUnavailable = false;
let closeObservationUnavailable = false;
const releaseRefusalCodes = [];
let inspectReleaseDispatch = null;
let releaseScanUnread = false;
let releaseCheckUnanswered = false;
let releaseMismatchCleared = null;
let releaseExtra = {};
testWindow.pywebview = {
  api: {
    dispatch(requestJson) {
      if (requestJson.startsWith("ack:")) {
        acknowledgments.add(requestJson.slice(4));
        return Promise.resolve(true);
      }
      if (requestJson.startsWith("observe:")) {
        const [, requestId, command] = requestJson.split(":");
        observedLifecycle.push({ requestId, command });
        const retained = retainedLifecycleResponses.get(requestId);
        const unavailable = command === "release_terminal_session"
          ? releaseObservationUnavailable : closeObservationUnavailable;
        return Promise.resolve({
          transport_version: 1,
          state: retained !== undefined && retained.command === command && !unavailable
            ? "ready" : "unavailable",
          generation: 0,
          request_id: requestId,
          response_token: retained !== undefined && retained.command === command && !unavailable
            ? requestId : null,
          completion_token: null,
          response: retained !== undefined && retained.command === command && !unavailable
            ? retained.response : null,
        });
      }
      const pending = deferred();
      const request = JSON.parse(requestJson);
      const invocation = { request, ...pending };
      if (
        request.command === "release_terminal_session" ||
        request.command === "close_task"
      ) {
        assert.deepEqual(Object.keys(request.payload).sort(), [
          "session_id",
          "task_id",
          ...(request.command === "release_terminal_session" ? ["terminal_revision"] : []),
        ]);
        const isRelease = request.command === "release_terminal_session";
        (isRelease ? releaseRequests : closeRequests).push(invocation);
        queueMicrotask(() => {
          if (isRelease) {
            inspectReleaseDispatch?.(request);
          }
          if (
            (isRelease && releaseFailuresRemaining > 0) ||
            (!isRelease && closeFailuresRemaining > 0)
          ) {
            retainedLifecycleResponses.set(request.request_id, {
              command: request.command,
              response: {
                schema_version: 1,
                request_id: request.request_id,
                ok: true,
                result: {
                  task_id: request.payload.task_id,
                  session_id: request.payload.session_id,
                  ...(isRelease ? { scan_unread: false, check_unanswered: false, mismatch_cleared: null } : { disposition: "closed" }),
                },
              },
            });
            if (isRelease) {
              releaseFailuresRemaining -= 1;
            } else {
              closeFailuresRemaining -= 1;
            }
            pending.reject(new Error("simulated lost lifecycle response"));
            return;
          }
          const refusalCode = isRelease ? releaseRefusalCodes.shift() : undefined;
          if (refusalCode !== undefined) {
            pending.resolve({
              schema_version: 1,
              request_id: request.request_id,
              ok: false,
              error: {
                code: refusalCode,
                message: "NamiSync is busy. Try this action again.",
              },
            });
            return;
          }
          pending.resolve({
            schema_version: 1,
            request_id: request.request_id,
            ok: true,
            result: {
              task_id: request.payload.task_id,
              session_id: request.payload.session_id,
              ...(isRelease ? { scan_unread: releaseScanUnread, check_unanswered: releaseCheckUnanswered,
                mismatch_cleared: releaseMismatchCleared, ...releaseExtra }
                : { disposition: "closed" }),
            },
          });
        });
      } else {
        requests.push(invocation);
      }
      // Native dispatch serializes before pywebview parses a private JS value.
      return pending.promise.then((response) => JSON.parse(JSON.stringify({
        transport_version: 1,
        response_token: request.command === "release_terminal_session"
          || request.command === "close_task" ? request.request_id : null,
        response,
      })));
    },
  },
};

const modulePath = process.argv[2];
assert.ok(modulePath, "bridge module path is required");
const crossBoundaryFixtureArgument = process.argv[3];
const crossBoundaryFixture = crossBoundaryFixtureArgument === undefined
  ? null
  : JSON.parse(
    crossBoundaryFixtureArgument.trimStart().startsWith("{")
      ? crossBoundaryFixtureArgument
      : await readFile(crossBoundaryFixtureArgument, "utf8"),
  );
const graph = await assetModules(dirname(modulePath));
const bridge = await graph.load("bridge.js");
bridge.markBridgeOperational();

const session = (digit) => digit.repeat(32);
const task = (digit) => `task-${digit.repeat(32)}`;
function success(pending, overrides = {}) {
  const {request} = pending;
  const {task_id, session_id, after_revision} = request.payload;
  pending.resolve({ schema_version: 1, request_id: request.request_id, ok: true,
    result: liveSnapshot(session_id, "pending", {
      task_id, revision: (after_revision ?? -1) + 1, ...overrides,
    }),
  });
}

function finish(pending, revision = 7) {
  const {task_id, session_id} = pending.request.payload;
  success(pending, terminalSnapshot(task_id, session_id, revision));
}

function refusal(pending, code, message) {
  pending.resolve({
    schema_version: 1,
    request_id: pending.request.request_id,
    ok: false,
    error: { code, message },
  });
}

async function nextRequest(index) {
  for (let turn = 0; turn < 40 && requests.length <= index; turn += 1) {
    await turns(2);
  }
  assert.ok(requests.length > index, `request ${index} was not armed`);
  const pending = requests[index];
  assert.deepEqual(Object.keys(pending.request).sort(), [
    "command",
    "payload",
    "request_id",
    "schema_version",
  ]);
  assert.equal(pending.request.command, "read_task_snapshot");
  assert.match(pending.request.request_id, /^[0-9a-f]{32}$/);
  assert.deepEqual(Object.keys(pending.request.payload).sort(), ["after_revision", "session_id", "task_id"]);
  return pending;
}

const operationAnchorIndex = requests.length;
const operationAnchorPromise = bridge.getPlanOperationAnchor(
  task("a"), session("b"), 7, "c".repeat(32),
);
await waitUntil(
  () => requests.length > operationAnchorIndex,
  "operation anchor request was not dispatched",
);
const operationAnchorRequest = requests[operationAnchorIndex];
assert.equal(operationAnchorRequest.request.command, "get_plan_anchor");
assert.deepEqual(operationAnchorRequest.request.payload, {
  task_id: task("a"),
  session_id: session("b"),
  expected_revision: 7,
  operation_id: "c".repeat(32),
});
operationAnchorRequest.resolve({
  schema_version: 1,
  request_id: operationAnchorRequest.request.request_id,
  ok: true,
  result: {
    disposition: "current", view_revision: 7,
    node_id: `node-${"d".repeat(32)}`, index: 41,
  },
});
assert.deepEqual(await operationAnchorPromise, {
  disposition: "current", view_revision: 7,
  node_id: `node-${"d".repeat(32)}`, index: 41,
});
requests.splice(operationAnchorIndex, 1);

const inventoryAnchorIndex = requests.length;
const inventoryAnchorPromise = bridge.getInventoryItemAnchor(task("a"), session("b"), 7, "1:2");
await waitUntil(() => requests.length > inventoryAnchorIndex, "inventory anchor dispatch");
const inventoryAnchorRequest = requests[inventoryAnchorIndex];
assert.equal(inventoryAnchorRequest.request.command, "get_inventory_anchor");
assert.deepEqual(inventoryAnchorRequest.request.payload, {
  task_id:task("a"), session_id:session("b"), expected_revision:7, item_id:"1:2",
});
inventoryAnchorRequest.resolve({schema_version:1, request_id:inventoryAnchorRequest.request.request_id, ok:true,
  result:{disposition:"current", view_revision:7, node_id:`node-${"d".repeat(32)}`, index:41}});
assert.equal((await inventoryAnchorPromise).index, 41);
requests.splice(inventoryAnchorIndex, 1);
await assert.rejects(bridge.getInventoryItemAnchor(task("a"), session("b"), 7, "x".repeat(1025)), TypeError);
await assert.rejects(bridge.getInventoryItemAnchor(task("a"), session("b"), 7, "é".repeat(512) + "x"), TypeError);

// Never advance on an invalid snapshot or paint the same revision twice.
const snapshotSession = "13".repeat(16);
const snapshotTask = `task-${"24".repeat(16)}`;
const acceptedSnapshots = [];
const refusedSnapshots = [];
const stopSnapshots = bridge.startTaskDrain(snapshotTask, snapshotSession,
  snapshot => acceptedSnapshots.push(snapshot), error => refusedSnapshots.push(error));
const activeItem = {item_id:"35".repeat(16), item_type:"operation"};
const activePresentation = {
  item_percent: 50,
  items_done: 1, items_total: 3,
  throughput_bytes_per_second: 100, eta_seconds: 12,
  value: 12.5, determinate: true, indeterminate: false,
};
const activeFacts = {
  phase: "execute", active_item: activeItem,
  last_settled_operation_id: "47".repeat(16),
  last_settled_integrity_item_id: "location:row",
  presentation: activePresentation,
};
const snapshot0 = await nextRequest(requests.length);
assert.equal(snapshot0.request.payload.after_revision, null);
success(snapshot0, activeFacts);
const snapshot1 = await nextRequest(requests.length);
assert.equal(snapshot1.request.payload.after_revision, 0);
assert.equal(acceptedSnapshots.length, 1);
assert.deepEqual(acceptedSnapshots[0].active_item, activeItem);
assert.ok(Object.isFrozen(acceptedSnapshots[0].active_item));
success(snapshot1, {...activeFacts, revision:0});
let pendingSnapshot = await nextRequest(requests.length);
assert.equal(acceptedSnapshots.length, 1);
success(pendingSnapshot, {...activeFacts, revision:3});
pendingSnapshot = await nextRequest(requests.length);
assert.equal(acceptedSnapshots.at(-1).revision, 3, "a read may skip revisions");
// A finishing session: its terminal lifecycle precedes its record.
const finishing = { lifecycle_state: "completed", session_progress: null, can_stop: false };
const invalidSnapshots = [
  ["retired wire v7", {wire_version:7}],
  ["retired wire v6", {wire_version:6}],
  ["retired wire v5", {wire_version:5}],
  ["missing live audit", { live_audit_degraded: undefined }],
  ["non-Boolean live audit", { live_audit_degraded: 1 }],
  ["live audit after the terminal state", { ...finishing, live_audit_degraded: true }],
  ["missing external wait", { external_wait: undefined }],
  ["pause notice outside pause", { resume_notice: "Reconnect the drive." }],
  ["empty pause notice", { lifecycle_state: "paused", can_resume: true, resume_notice: "" }],
  ["oversize pause notice", { lifecycle_state: "paused", can_resume: true, resume_notice: "a".repeat(513) }],
  ["non-Boolean external wait", { external_wait: 1 }],
  ["external wait after a hold", { lifecycle_state: "paused", can_resume: true, external_wait: true }],
  ["external wait during work", { lifecycle_state: "running", external_wait: true }],
  ["external wait after the terminal state", { ...finishing, external_wait: true }],
  ["events", {updates:[]}],
  ["wrong Verify fact", {verify_entered:1}],
  ["missing lifecycle count", {lifecycle_changes:undefined}],
  ["invalid loss", {loss_count:-1}],
  ["null terminal result", {session_state:"completed", lifecycle_state:"completed",
    session_progress:null, can_stop:false, ended_at:"2026-08-12T00:00:00+00:00", phase:null, active_item:null}],
  ["premature result", {terminal_result:terminalSnapshot(snapshotTask, snapshotSession, 3).terminal_result}],
  ["foreign task", { task_id: task("f") }],
  ["foreign session", { session_id: session("f") }],
  ["retired wire version", { wire_version: 2 }],
  ["retired version 3", { wire_version: 3 }],
  ["retired version 4", { wire_version: 4 }],
  ["retired control state", { control_state: "running" }],
  ["missing lifecycle", { lifecycle_state: undefined }],
  ["unknown lifecycle", { lifecycle_state: "stopped" }],
  ["missing capability", { can_stop: undefined }],
  ["unknown progress", { session_progress: "unknown" }],
  ["non-Boolean capability", { can_resume: 1 }],
  ["capability without progress", { session_progress: null }],
  ["terminal lifecycle with progress", { lifecycle_state: "completed" }],
  ["pause without continuation", { lifecycle_state: "running", can_pause: true }],
  ["pause while pending", { session_progress: "continuation", can_pause: true }],
  ["pause beside resume", {
    lifecycle_state: "running", session_progress: "continuation", can_pause: true, can_resume: true,
  }],
  ["resume while pending", { can_resume: true }],
  ["paused without resume", { lifecycle_state: "paused" }],
  ["resume without stop", { lifecycle_state: "paused", can_resume: true, can_stop: false }],
  ["stop while canceling", { lifecycle_state: "canceling" }],
  ["Boolean revision", { revision: true }],
  ["stale revision", { revision: 0 }],
  ["invalid active identity", {
    ...activeFacts, active_item: { ...activeItem, item_id: 42 },
  }],
  ["invalid settled identity", { last_settled_operation_id: 42 }],
  ["empty settled identity", { last_settled_operation_id: "" }],
  ["invalid settled integrity identity", { last_settled_integrity_item_id: 42 }],
  ["empty settled integrity identity", { last_settled_integrity_item_id: "" }],
  ["missing settled integrity identity", { last_settled_integrity_item_id: undefined }],
  ["unsafe display count", {
    ...activeFacts, presentation: { ...activePresentation,
      items_done: Number.MAX_SAFE_INTEGER + 1 },
  }],
];
for (const [label, invalid] of invalidSnapshots) {
  const revision = acceptedSnapshots.at(-1).revision;
  const count = acceptedSnapshots.length;
  success(pendingSnapshot, { ...activeFacts, ...invalid });
  const retry = await nextRequest(requests.length);
  assert.equal(retry.request.payload.after_revision, revision, label);
  assert.equal(acceptedSnapshots.length, count, label);
  success(retry, activeFacts);
  pendingSnapshot = await nextRequest(requests.length);
  assert.equal(acceptedSnapshots.at(-1).revision, revision + 1);
}
assert.equal(refusedSnapshots.length, 0);
// The live audit warning is admitted while the session is live, and the same
// finishing facts without it are admitted, so the refusal above is the rule's.
for (const facts of [{ external_wait: true }, { live_audit_degraded: true },
    { lifecycle_state: "paused", can_resume: true, resume_notice: "Reconnect the drive." }, finishing]) {
  const revision = acceptedSnapshots.at(-1).revision;
  success(pendingSnapshot, { ...activeFacts, ...facts });
  pendingSnapshot = await nextRequest(requests.length);
  assert.equal(acceptedSnapshots.at(-1).revision, revision + 1);
  assert.equal(acceptedSnapshots.at(-1).live_audit_degraded, facts.live_audit_degraded ?? false);
  assert.equal(acceptedSnapshots.at(-1).external_wait, facts.external_wait ?? false);
  assert.equal(acceptedSnapshots.at(-1).resume_notice, facts.resume_notice);
}
const final = terminalSnapshot(snapshotTask, snapshotSession, acceptedSnapshots.at(-1).revision + 1);
success(pendingSnapshot, {...final, last_settled_operation_id:activeFacts.last_settled_operation_id,
  last_settled_integrity_item_id:activeFacts.last_settled_integrity_item_id});
await turns();
assert.equal(acceptedSnapshots.at(-1).active_item, null);
assert.equal(acceptedSnapshots.at(-1).last_settled_operation_id, activeFacts.last_settled_operation_id);
assert.equal(acceptedSnapshots.at(-1).last_settled_integrity_item_id, activeFacts.last_settled_integrity_item_id);
stopSnapshots();

if (crossBoundaryFixture !== null) {
  const {task_id, session_id, snapshots, expected_active_ids} = crossBoundaryFixture;
  const adopted = [];
  const stop = bridge.startTaskDrain(task_id, session_id, snapshot => adopted.push(snapshot), assert.fail);
  for (const snapshot of snapshots) success(await nextRequest(requests.length), snapshot);
  await turns();
  assert.deepEqual(adopted, snapshots);
  assert.deepEqual(adopted.slice(0, expected_active_ids.length).map(s => s.active_item?.item_id), expected_active_ids);
  assert.equal(adopted.at(-1).active_item, null);
  stop();
}

// A failed host observer repairs on the next read without stopping the task.
const conflict = "That desktop task is already observing different work.";
const repairs = [];
const stopRepaired = bridge.startTaskDrain(task("9"), session("9"),
  snapshot => repairs.push(snapshot.loss_count), assert.fail);
success(await nextRequest(requests.length));
for (const delay of [50, 100, 250]) {
  refusal(await nextRequest(requests.length), "observation_conflict", conflict);
  const repair = await nextRequest(requests.length);
  assert.equal(scheduledDelays.at(-1), delay, "repairs that only add loss keep backing off");
  success(repair, {loss_count:repairs.at(-1) + 1, gap_first_missed_seq:2});
}
success(await nextRequest(requests.length), {loss_count:3, gap_first_missed_seq:2});
refusal(await nextRequest(requests.length), "observation_conflict", conflict);
const steady = await nextRequest(requests.length);
assert.equal(scheduledDelays.at(-1), 50, "a read without new loss ends the failure run");
assert.deepEqual(repairs, [0, 1, 2, 3, 3]);
success(steady, {loss_count:3, gap_first_missed_seq:2});
await turns();
stopRepaired();

const refusals = [];
let recovered = 0;
const stopSuspended = bridge.startTaskDrain(task("8"), session("8"), () => {},
  (error, retry) => refusals.push({error, retry}), null, null, () => recovered++);
const interrupted = await nextRequest(requests.length);
success(interrupted);
for (let failure = 0; failure < 7; failure += 1) {
  assert.equal(refusals.length, 0);
  refusal(await nextRequest(requests.length), "observation_conflict", conflict);
}
await turns();
assert.equal(refusals.length, 1);
for (const control of [bridge.controlExecution, bridge.controlIntegrity]) {
  assert.throws(() => control(task("8"), session("8"), "cancel"), TypeError);
}
refusals[0].retry();
for (const control of [bridge.controlExecution, bridge.controlIntegrity]) {
  assert.throws(() => control(task("8"), session("8"), "cancel"), TypeError);
}
const recovery = await nextRequest(requests.length);
assert.equal(recovery.request.payload.after_revision, null, "manual retry requests current state immediately");
success(recovery, {revision:0});
await turns();
assert.equal(recovered, 1);
stopSuspended();

// Stop needs no live drain: the host answers one that comes too late.
for (const [late, receipt] of [[false, {code:"accepted", before:"running", after:"canceling", detail:"cancellation requested", accepted:true}],
  [true, {code:"not-found", before:null, after:null, detail:"This task has already finished.", accepted:false}]]) {
  const stop = bridge.cancelTaskSession(task("8"), session("8"));
  await turns();
  const sent = requests.at(-1);
  assert.deepEqual([sent.request.command, sent.request.payload],
    ["cancel_task_session", {task_id:task("8"), session_id:session("8")}]);
  sent.resolve({schema_version:1, request_id:sent.request.request_id, ok:true, result:{session_id:session("8"), ...receipt}});
  assert.equal((await stop).accepted, !late);
}
assert.throws(() => bridge.cancelTaskSession(task("8"), "8"), TypeError);
assert.throws(() => bridge.cancelTaskSession("8", session("8")), TypeError);

// Close retires a pending read. Neither rendering nor release can escape.
const retired = [];
const beforeClose = releaseRequests.length;
bridge.startTaskDrain(task("0"), session("0"), snapshot => retired.push(snapshot), assert.fail);
const late = await nextRequest(requests.length);
await bridge.closeTask(task("0"), session("0"));
finish(late);
await turns();
assert.equal(retired.length, 0);
assert.equal(releaseRequests.length, beforeClose);

// A release passes on whether the task has a scan that left something unread, whether its checks
// left a file unanswered, whether a Verify cleared its execution's mismatch, and nothing else.
for (const [digit, scanUnread, checkUnanswered, mismatchCleared, told, extra] of [
  ["1", true, false, null, true], ["2", false, true, true, true], ["3", undefined, false, null, false],
  ["4", null, false, null, false], ["5", false, false, null, false, { extra: 1 }],
  ["6", false, undefined, null, false], ["7", false, null, null, false], ["8", false, false, false, true],
  ["9", false, false, undefined, false], ["a", false, false, 0, false],
]) {
  releaseScanUnread = scanUnread;
  releaseCheckUnanswered = checkUnanswered;
  releaseMismatchCleared = mismatchCleared;
  releaseExtra = extra ?? {};
  const id = `task-${digit.repeat(31)}e`, sessionId = `${digit.repeat(31)}e`;
  let released = null;
  const refused = [];
  bridge.startTaskDrain(id, sessionId, () => {}, (error) => refused.push(error), null,
    (...facts) => { released = facts; });
  finish(await nextRequest(requests.length));
  await waitUntil(() => released !== null || refused.length > 0);
  if (told) assert.deepEqual(released, [id, sessionId, scanUnread, checkUnanswered, mismatchCleared]);
  else assert.equal(released, null, "a release without a fact, or with more, is refused");
}
releaseScanUnread = releaseCheckUnanswered = false;
releaseMismatchCleared = null;
releaseExtra = {};

// A failed live callback does not advance the last adopted revision.
const callbackRefusals = [];
const callbackRetries = [];
let callbackAttempts = 0;
const stopSix = bridge.startTaskDrain(
  task("f"),
  session("6"),
  () => {
    callbackAttempts += 1;
    if (callbackAttempts === 1) throw new Error("private consumer detail");
  },
  (error, retry) => {
    callbackRefusals.push(error);
    callbackRetries.push(retry);
  },
);
assert.throws(
  () => bridge.startTaskDrain(task("f"), session("6"), () => {}, () => {}),
  TypeError,
);
const six0 = await nextRequest(requests.length);
success(six0);
await turns();
assert.equal(callbackRefusals.length, 1);
assert.equal(callbackRefusals[0].name, "BridgeTransportError");
assert.ok(!callbackRefusals[0].message.includes("private"));
assert.equal(typeof callbackRetries[0], "function");
callbackRetries[0]();
const retryLive = await nextRequest(requests.length);
assert.equal(retryLive.request.payload.after_revision, null);
success(retryLive, {revision:4});
await turns();
assert.equal(callbackAttempts, 2, "failed presentation is retried on the latest state");
stopSix();

// Failure while minting an attempt id is surfaced once from the queued arm,
// does not become an unhandled rejection, and retains exact retry authority.
const originalGetRandomValues = globalThis.crypto.getRandomValues;
const mintRefusals = [];
globalThis.crypto.getRandomValues = () => {
  throw new Error("simulated unavailable cryptography");
};
const stopSeven = bridge.startTaskDrain(
  task("7"),
  session("7"),
  assert.fail,
  (error) => mintRefusals.push(error),
);
await turns();
assert.equal(mintRefusals.length, 1);
assert.equal(mintRefusals[0].name, "BridgeTransportError");
assert.equal(
  mintRefusals[0].message,
  "The desktop request id could not be created.",
);
globalThis.crypto.getRandomValues = originalGetRandomValues;
stopSeven();
const stopSevenReplacement = bridge.startTaskDrain(
  task("7"),
  session("7"),
  assert.fail,
  assert.fail,
);
await nextRequest(requests.length);
stopSevenReplacement();

// A listing is not presentation. A lost read retries unchanged; a failed
// terminal renderer retries its exact immutable value before one release.
const presented = [];
const failures = [];
const beforeRelease = releaseRequests.length;
const stopTerminalCallback = bridge.startTaskDrain(task("3"), session("c"),
  snapshot => {
    presented.push(snapshot);
    if (presented.length === 1) throw new Error("private");
  }, error => failures.push(error), {terminal:true, sessionReleased:false});
const lost = await nextRequest(requests.length);
lost.reject(new Error("lost"));
const retry = await nextRequest(requests.length);
assert.deepEqual(retry.request.payload, lost.request.payload);
finish(retry, 9);
await turns();
assert.equal(releaseRequests.length, beforeRelease);
assert.equal(failures[0].name, "TerminalPresentationError");
assert.throws(() => bridge.startTaskDrain(task("3"), session("f"), assert.fail, assert.fail), TypeError,
  "a replacement cannot retire an unpresented terminal snapshot");
assert.ok(!failures[0].message.includes("private"));
assert.ok(Object.isFrozen(presented[0].terminal_result));
failures[0].retry();
failures[0].retry();
await turns(20);
assert.equal(presented.length, 2);
assert.equal(presented[0], presented[1]);
assert.equal(releaseRequests.length, beforeRelease + 1);
assert.equal(releaseRequests.at(-1).request.payload.terminal_revision, 9);
stopTerminalCallback();

// A terminal snapshot is presented before session release begins. Lost lifecycle
// returns are recovered by observing their original results without resubmission.
const acceptedRelease = [];
const releaseRefusals = [];
const confirmedReleases = [];
const releaseCountBefore = releaseRequests.length;
const closeCountBeforeRelease = closeRequests.length;
const releaseObserveBefore = observedLifecycle.length;
releaseFailuresRemaining = 1;
inspectReleaseDispatch = (request) => {
  assert.equal(acceptedRelease.at(-1)?.revision, 7);
  assert.equal(request.payload.task_id, task("1"));
  assert.equal(request.payload.session_id, session("a"));
};
const releaseDrainIndex = requests.length;
const stopRelease = bridge.startTaskDrain(
  task("1"),
  session("a"),
  snapshot => acceptedRelease.push(snapshot),
  (error) => releaseRefusals.push(error),
  null,
  (taskId, sessionId) => confirmedReleases.push({ taskId, sessionId }),
);
const release0 = await nextRequest(releaseDrainIndex);
finish(release0);
await turns(30);
inspectReleaseDispatch = null;
assert.equal(releaseRequests.length, releaseCountBefore + 1);
assert.deepEqual(
  releaseRequests.slice(releaseCountBefore).map((item) => item.request.payload),
  [{ task_id: task("1"), session_id: session("a"), terminal_revision: 7 }],
);
const releaseChecks = observedLifecycle.slice(releaseObserveBefore);
assert.ok(releaseChecks.length >= 1 && releaseChecks.length <= 3);
assert.ok(releaseChecks.every((item) => item.command === "release_terminal_session"));
assert.equal(releaseRefusals.length, 0);
assert.deepEqual(confirmedReleases, [
  { taskId: task("1"), sessionId: session("a") },
]);
assert.equal(closeRequests.length, closeCountBeforeRelease);
const closeObserveBefore = observedLifecycle.length;
closeFailuresRemaining = 1;
const closedReleaseTask = await bridge.closeTask(task("1"), session("a"));
assert.deepEqual(closedReleaseTask, {
  task_id: task("1"),
  session_id: session("a"),
  disposition: "closed",
});
assert.equal(closeRequests.length, closeCountBeforeRelease + 1);
const closeChecks = observedLifecycle.slice(closeObserveBefore);
assert.ok(closeChecks.length >= 1 && closeChecks.length <= 3);
assert.ok(closeChecks.every((item) => item.command === "close_task"));
assert.deepEqual(
  closeRequests.slice(closeCountBeforeRelease).map((item) => item.request.payload),
  [{ task_id: task("1"), session_id: session("a") }],
);
assert.equal(confirmedReleases.length, 1, "close cannot repeat release publication");
const stopReleaseReplacement = bridge.startTaskDrain(
  task("1"),
  session("a"),
  assert.fail,
  assert.fail,
);
await nextRequest(requests.length);
stopReleaseReplacement();
assert.throws(
  () => bridge.startTaskDrain(
    task("3"),
    session("d"),
    () => {},
    () => {},
    null,
    {},
  ),
  TypeError,
);

assert.throws(
  () => bridge.startTaskDrain(task("3"), session("d"), () => {}, () => {},
    null, null, null, {}),
  TypeError,
);

// Native admission saturation backs off the read-only drain, and a terminal
// release alike: nothing happened, so it is sent again without a report. A host
// that stays busy (release_queue_probe.mjs) ends in an explicit retry.
const saturationRefusals = [];
const saturationDelayIndex = scheduledDelays.length;
const saturationRequestIndex = requests.length;
const releaseCountBeforeSaturation = releaseRequests.length;
releaseRefusalCodes.push("bridge_busy");
const stopSaturation = bridge.startTaskDrain(
  task("6"),
  session("6"),
  () => {},
  (error) => saturationRefusals.push(error),
);
const saturation0 = await nextRequest(saturationRequestIndex);
refusal(
  saturation0,
  "bridge_busy",
  "NamiSync is busy. Try this action again.",
);
const saturation1 = await nextRequest(saturationRequestIndex + 1);
assert.equal(saturation1.request.payload.after_revision, null);
finish(saturation1);
await turns(30);
assert.equal(scheduledDelays.slice(saturationDelayIndex).filter((wait) => wait === 50).length, 2);
assert.equal(saturationRefusals.length, 0);
assert.equal(releaseRequests.length, releaseCountBeforeSaturation + 2);
stopSaturation();

// A task list can confirm release before its lost reply is recoverable.
// A new admitted session must replace the old reader without replaying release.
{
  const {createTaskCommands} = await graph.load("task_commands.js");
  const tasks = new Map();
  const id = task("9");
  const noop = () => {};
  const app = createTaskCommands({
    tasks, nav:{location:{taskId:id}}, currentTask:() => tasks.get(id), renderTasks:noop,
    session:{observeSessionCommands:noop, settleUnlistedExecution:noop},
    setup:{loadTaskSetup:noop, settleReplacements:noop, retireReplacement:noop, replacedBy:() => null},
    resetReviewSession:noop, adoptReviewSession:noop, readAdoptedReview:noop,
    observeReviewUpdate:() => "rail", resumeReviewReads:noop, refreshAfterRelease:noop,
  });
  const releases = releaseRequests.length;
  releaseFailuresRemaining = 1;
  releaseObservationUnavailable = true;
  const plan = {task_id:id, request_id:session("b"), session_id:session("9")};
  const owner = app.adoptTaskStart(plan, "sync-plan");
  finish(await nextRequest(requests.length));
  await waitUntil(() => owner.attempts.drain.releaseRecovery?.state === "unavailable");
  const releaseId = releaseRequests.at(-1).request.request_id;
  assert.equal(acknowledgments.has(releaseId), false);
  assert.throws(() => bridge.startTaskDrain(id, plan.session_id, assert.fail, assert.fail), TypeError);
  const listIndex = requests.length;
  const listing = app.refreshTasks();
  await waitUntil(() => requests.length > listIndex);
  const list = requests[listIndex];
  assert.equal(list.request.command, "list_tasks");
  releaseObservationUnavailable = false;
  list.resolve({schema_version:1, request_id:list.request.request_id, ok:true, result:{tasks:[{
    ...plan, plan_request_id:plan.request_id, task_kind:"sync-plan", session_kind:"sync-plan",
    execution_session_id:null, predecessor:null, session_state:"completed", session_released:true, scan_unread:false,
    check_unanswered:false, mismatch_cleared:null, prior_session_id:null, restore_state:null, folder_labels:[],
  }]}});
  await listing;
  assert.equal(owner.snapshot.sessionReleased, true);
  const next = {task_id:id, request_id:session("a"), session_id:session("a")};
  app.adoptTaskStart(next, "sync-execution");
  const read = await nextRequest(requests.length);
  assert.equal(read.request.payload.session_id, next.session_id);
  assert.ok(acknowledgments.has(releaseId), "list confirmation recovers the original release receipt");
  success(read);
  await turns(30);
  assert.equal(owner.snapshot.snapshot.session_id, next.session_id);
  assert.equal(owner.snapshot.sessionReleased, false);
  assert.equal(releaseRequests.length, releases + 1);
  owner.attempts.drain.stopDrain();
}

// Unavailable observation retains the original release and exposes only an
// original-result check as delay status, not a recovery refusal.
const exhaustedReleaseRefusals = [];
const exhaustedReleaseDelays = [];
const exhaustedReleaseStart = releaseRequests.length;
const exhaustedReleaseObserveStart = observedLifecycle.length;
releaseFailuresRemaining = 1;
releaseObservationUnavailable = true;
const exhaustedReleaseDrainStart = requests.length;
const stopExhaustedRelease = bridge.startTaskDrain(
  task("4"),
  session("d"),
  () => {},
  (error) => exhaustedReleaseRefusals.push(error),
  null, null, null,
  (_taskId, _sessionId, status) => exhaustedReleaseDelays.push(status),
);
const exhaustedRelease0 = await nextRequest(exhaustedReleaseDrainStart);
finish(exhaustedRelease0);
await waitUntil(
  () => exhaustedReleaseDelays.at(-1)?.state === "unavailable",
  "exhausted release did not expose its qualified observation state",
);
assert.equal(releaseRequests.length, exhaustedReleaseStart + 1);
assert.equal(observedLifecycle.length - exhaustedReleaseObserveStart, 3);
assert.equal(exhaustedReleaseRefusals.length, 0,
  "healthy pending release cannot enter the refusal channel");
assert.equal(typeof exhaustedReleaseDelays.at(-1).check, "function");
releaseObservationUnavailable = false;
await exhaustedReleaseDelays.at(-1).check();
await turns(20);
assert.equal(releaseRequests.length, exhaustedReleaseStart + 1);
assert.ok(observedLifecycle.length - exhaustedReleaseObserveStart >= 4);
assert.ok(observedLifecycle.length - exhaustedReleaseObserveStart <= 6);
stopExhaustedRelease();
const exhaustedCloseStart = closeRequests.length;
const exhaustedCloseObserveStart = observedLifecycle.length;
closeFailuresRemaining = 1;
closeObservationUnavailable = true;
const closeFeedback = [];
let closeSettled = false;
const uncertainClose = bridge.closeTask(task("4"), session("d"),
  (status) => closeFeedback.push(status));
void uncertainClose.then(() => { closeSettled = true; });
await waitUntil(() => closeFeedback.at(-1)?.state === "unavailable",
  "exhausted close must report qualified observation unavailability");
assert.equal(closeSettled, false,
  "observation exhaustion cannot settle the original Close");
assert.equal(typeof closeFeedback.at(-1).check, "function");
assert.equal(closeRequests.length, exhaustedCloseStart + 1);
assert.equal(observedLifecycle.length - exhaustedCloseObserveStart, 3);
assert.throws(
  () => bridge.startTaskDrain(task("4"), session("d"), assert.fail, assert.fail),
  TypeError,
);
closeObservationUnavailable = false;
await closeFeedback.at(-1).check();
await uncertainClose;
assert.equal(closeRequests.length, exhaustedCloseStart + 1);
assert.ok(observedLifecycle.length - exhaustedCloseObserveStart >= 4);
assert.ok(observedLifecycle.length - exhaustedCloseObserveStart <= 6);
const stopClosedReplacement = bridge.startTaskDrain(
  task("4"),
  session("d"),
  assert.fail,
  assert.fail,
);
await nextRequest(requests.length);
stopClosedReplacement();

// Persistent malformed transport responses consume a finite exponential
// recovery budget. Every retry keeps the exact last accepted revision, then one fixed
// refusal suspends the browser entry instead of spinning in microtasks.
const persistentRefusals = [];
const persistentDelayIndex = scheduledDelays.length;
const persistentRequestIndex = requests.length;
const stopPersistent = bridge.startTaskDrain(
  task("2"),
  session("b"),
  assert.fail,
  (error) => persistentRefusals.push(error),
);
for (let attempt = 0; attempt < 7; attempt += 1) {
  const pending = await nextRequest(persistentRequestIndex + attempt);
  if (attempt > 0) {
    assert.equal(pending.request.payload.after_revision, null);
  }
  pending.resolve(null);
  await turns(12);
}
assert.deepEqual(scheduledDelays.slice(persistentDelayIndex), [
  50,
  100,
  250,
  500,
  1000,
  2000,
]);
assert.equal(persistentRefusals.length, 1);
assert.equal(persistentRefusals[0].name, "BridgeTransportError");
stopPersistent();
const stopPersistentReplacement = bridge.startTaskDrain(
  task("2"),
  session("b"),
  assert.fail,
  assert.fail,
);
await nextRequest(requests.length);
stopPersistentReplacement();

stopSix();
stopSeven();
stopRelease();
stopTerminalCallback();
stopExhaustedRelease();
stopPersistent();
await turns();
assert.equal(testWindow.listenerCount("pywebviewready"), 1);
assert.equal(timers.size, 0);
