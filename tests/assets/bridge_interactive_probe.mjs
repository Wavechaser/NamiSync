import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { linkedAssetSource } from "./asset_modules.mjs";
import { TestEventTarget } from "./_event_target.mjs";

// Exercise the installed producer's actual return parser, with no native UI.
const nativeWindow = {};
new Function("window", await readFile(process.argv[3], "utf8"))(nativeWindow);
nativeWindow.pywebview._returnValuesCallbacks.dispatch = {};
let returnId = 0;
function nativeReturn(value) {
  const id = String(returnId++);
  return new Promise((resolve, reject) => {
    nativeWindow.pywebview._checkValue("dispatch", resolve, reject, id);
    nativeWindow.pywebview._returnValuesCallbacks.dispatch[id]({
      value: JSON.stringify(value), isError: false,
    });
    assert.equal(Object.keys(nativeWindow.pywebview._returnValuesCallbacks.dispatch).length, 0);
  });
}

class TestWindow extends TestEventTarget {
  constructor() {
    super();
    this.requests = [];
    this.acknowledgments = [];
    this.acknowledgedTokens = new Set();
    this.nativeResponses = new Map();
    this.requestResponses = new Map();
    this.observations = [];
    this.nextResponseToken = 1;
    this.loseNextAcknowledgment = false;
    this.changedNativeDisplay = null;
    this.queuedResults = new Map();
    this.commandFailures = new Map();
    this.releaseInteractive = null;
    this.pywebview = {
      api: {
        dispatch: (requestJson) => this.dispatch(requestJson).then(nativeReturn),
      },
    };
  }

  queueResults(command, ...results) {
    this.queuedResults.set(command, results);
  }

  failCommand(command, count) {
    this.commandFailures.set(command, count);
  }

  dispatch(requestJson) {
    if (requestJson.startsWith("ack:")) {
      this.acknowledgments.push(requestJson);
      const duplicate = this.acknowledgedTokens.has(requestJson);
      this.acknowledgedTokens.add(requestJson);
      const acknowledgedResponse = this.nativeResponses.get(requestJson);
      if (acknowledgedResponse !== undefined) {
        if (this.changedNativeDisplay === null
            && typeof acknowledgedResponse.response.result?.display === "string") {
          acknowledgedResponse.response.result.display = "changed native backing value";
          this.changedNativeDisplay = acknowledgedResponse.response.result.display;
        }
        acknowledgedResponse.response.result = "mutated after browser detachment";
      }
      if (this.loseNextAcknowledgment) {
        this.loseNextAcknowledgment = false;
        return Promise.reject(new Error("synthetic lost acknowledgment"));
      }
      return Promise.resolve(!duplicate);
    }
    if (requestJson.startsWith("observe:")) {
      const match = /^observe:([0-9a-f]{32}):([a-z][a-z0-9]*(?:_[a-z0-9]+)*)$/.exec(requestJson);
      assert.ok(match, "observation keeps bounded original identity");
      this.observations.push(requestJson);
      const retained = this.requestResponses.get(match[1]);
      return Promise.resolve({
        transport_version: 1,
        state: retained === undefined ? "unavailable" : "ready",
        generation: 1,
        request_id: match[1],
        response_token: retained?.response_token ?? null,
        completion_token: null,
        response: retained?.response ?? null,
      });
    }
    const request = JSON.parse(requestJson);
    this.requests.push(request);
    if (request.command === "reject_once") {
      return Promise.reject(new Error("synthetic transport refusal"));
    }
    const queued = this.queuedResults.get(request.command);
    const result = queued !== undefined && queued.length > 0
      ? queued.shift()
      : request.command === "pick_folder" || request.command === "admit_location"
        ? {
        purpose: request.payload.purpose,
        state: "resolved",
        choice_id: `slot-${"2".repeat(32)}`,
        continuation_id: null,
        display: "Selected 🌊",
        location_id: "2",
        candidates: [],
        detail: null,
        }
        : request.payload;
    const responseToken = (this.nextResponseToken++).toString(16).padStart(32, "0");
    const response = request.command === "untrusted_refusal"
      ? {
          schema_version: 1,
          request_id: null,
          ok: false,
          error: {
            code: "bridge_unavailable",
            message:
              "NamiSync is closing or this desktop page is no longer trusted.",
          },
        }
      : {
          schema_version: 1,
          request_id: request.command === "null_success" ? null
            : request.command === "wrong_success" ? "f".repeat(32)
              : request.request_id,
          ok: true,
          result,
        };
    const nativeResponse = {
      transport_version: 1,
      response_token: responseToken,
      response,
    };
    this.nativeResponses.set(`ack:${responseToken}`, nativeResponse);
    this.requestResponses.set(request.request_id, nativeResponse);
    if (request.command === "held_interactive") {
      return new Promise((resolve) => {
        this.releaseInteractive = () => resolve(nativeResponse);
      });
    }
    const remainingFailures = this.commandFailures.get(request.command) ?? 0;
    if (remainingFailures > 0) {
      this.commandFailures.set(request.command, remainingFailures - 1);
      return Promise.reject(new Error("synthetic command transport refusal"));
    }
    return Promise.resolve(nativeResponse);
  }
}

let timerCalls = 0;
const activeTimers = new Map();
globalThis.setTimeout = (callback, milliseconds) => {
  timerCalls += 1;
  const token = timerCalls;
  activeTimers.set(token, callback);
  if (milliseconds === 100 || milliseconds === 250) {
    queueMicrotask(() => {
      if (activeTimers.delete(token)) callback();
    });
  }
  return timerCalls;
};
globalThis.clearTimeout = (token) => activeTimers.delete(token);

const testWindow = new TestWindow();
globalThis.window = testWindow;

const modulePath = process.argv[2];
assert.ok(modulePath, "bridge module path is required");
const source = linkedAssetSource(await readFile(modulePath, "utf8"), modulePath);
const moduleUrl = `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
const bridge = await import(moduleUrl);
bridge.markBridgeOperational();


const invalidCommands = [
  null,
  "",
  "A_command",
  "_private",
  "trailing_",
  "double__word",
  "hyphen-name",
  "a".repeat(65),
];
for (const command of invalidCommands) {
  assert.throws(
    () => bridge.dispatchInteractive(command, {}, () => true),
    /command must be a bounded lowercase snake name/,
  );
}
assert.throws(
  () => bridge.dispatchInteractive("valid_command", {}, null),
  /validateResult must be callable/,
);
assert.equal(testWindow.requests.length, 0, "invalid arguments dispatch nothing");

const unvalidatedPayload = ["payload", "belongs", "to", "the", "command"];
assert.deepEqual(
  await bridge.dispatchInteractive(
    "a".repeat(64),
    unvalidatedPayload,
    (value) => Array.isArray(value),
  ),
  unvalidatedPayload,
);

const selected = await bridge.pickFolder("source");
assert.deepEqual(selected, {
  purpose: "source",
  state: "resolved",
  choice_id: `slot-${"2".repeat(32)}`,
  continuation_id: null,
  display: "Selected 🌊",
  location_id: "2",
  candidates: [],
  detail: null,
});
assert.equal(testWindow.requests.at(-1).command, "pick_folder");
assert.equal(testWindow.changedNativeDisplay, "changed native backing value");
assert.equal(testWindow.acknowledgments.length, 2);

testWindow.loseNextAcknowledgment = true;
const retriedAcknowledgment = await bridge.pickFolder("target");
assert.equal(retriedAcknowledgment.choice_id, `slot-${"2".repeat(32)}`);
assert.equal(testWindow.acknowledgments.length, 4);
assert.equal(
  testWindow.acknowledgments[2],
  testWindow.acknowledgments[3],
  "a lost cleanup response retries the exact token",
);

const continuationId = `slot-${"3".repeat(32)}`;
const continued = await bridge.admitLocation("source", {
  continuation_id: continuationId,
  mount_index: 1,
});
assert.equal(continued.choice_id, `slot-${"2".repeat(32)}`);
assert.deepEqual(testWindow.requests.at(-1).payload, {
  purpose: "source",
  continuation_id: continuationId,
  mount_index: 1,
});
assert.throws(
  () => bridge.admitLocation("source", { continuation_id: continuationId, mount_index: -1 }),
  /candidate or continuation choice/,
);

const beforeStructuredRefusal = testWindow.acknowledgments.length;
await assert.rejects(
  bridge.dispatchInteractive("untrusted_refusal", {}, () => false),
  {
    name: "BridgeCommandError",
    code: "bridge_unavailable",
    message:
      "NamiSync is closing or this desktop page is no longer trusted.",
  },
);
assert.equal(
  testWindow.acknowledgments.length,
  beforeStructuredRefusal + 1,
  "a recognized refusal acknowledges its exact detached response",
);

for (const command of ["null_success", "wrong_success"]) {
  const beforeAck = testWindow.acknowledgments.length;
  await assert.rejects(
    bridge.dispatchInteractive(command, {}, () => true),
    { name: "BridgeTransportError" },
  );
  assert.equal(testWindow.acknowledgments.length, beforeAck + 1,
    "a successful response needs the exact request identity and releases its native token");
}

const beforeRefusal = testWindow.requests.length;
await assert.rejects(
  bridge.dispatchInteractive("reject_once", {}, () => true),
  { name: "BridgeTransportError" },
);
assert.equal(
  testWindow.requests.length,
  beforeRefusal + 1,
  "interactive transport never automatically retries",
);

let heldSettled = false;
const held = bridge.dispatchInteractive("held_interactive", {}, () => true)
  .then(() => { heldSettled = true; });
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
for (const [token, callback] of [...activeTimers]) {
  activeTimers.delete(token);
  callback();
}
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
assert.equal(heldSettled, false, "interactive work has no client deadline");
testWindow.releaseInteractive();
await held;

const setupOptions = {
  filters: [],
  deletion_policy: "trash",
  trash_on_update: true,
  preservation: {
    preserve_ads: false,
    preserve_created: true,
    preserve_acl: false,
  },
  propagate_source_casing: false,
  verify_after_execute: false,
};
testWindow.queueResults("read_setup_defaults", setupOptions);
assert.deepEqual(await bridge.readSetupDefaults(), setupOptions);
testWindow.queueResults("commit_setup_defaults", {...setupOptions, verify_after_execute: true});
assert.equal((await bridge.commitSetupDefaults({verify_after_execute: true})).verify_after_execute, true);
assert.deepEqual(testWindow.requests.at(-1).payload, {patch: {verify_after_execute: true}});
for (const patch of [{}, {preserve_ads: false}, {preservation: {}},
  {verify_after_execute: 1}, {filters: ["x".repeat(1025)]}, {filters: Array(65).fill("x")},
  {filters: ["\ud800"]}, {deletion_policy: "mirror"}, {preserve_acl: null}]) {
  assert.throws(() => bridge.commitSetupDefaults(patch), TypeError);
}
const defaultsRequestCount = testWindow.requests.length;
const defaultsObservationCount = testWindow.observations.length;
testWindow.failCommand("commit_setup_defaults", 1);
testWindow.queueResults("commit_setup_defaults", setupOptions);
await assert.rejects(bridge.commitSetupDefaults({preserve_created: false}), bridge.BridgeTransportError);
assert.equal(testWindow.requests.length, defaultsRequestCount + 1, "uncertain save cannot replay");
assert.equal(testWindow.observations.length, defaultsObservationCount, "save uses current-state reconciliation");
testWindow.queueResults("read_setup_defaults", setupOptions, setupOptions);
testWindow.failCommand("read_setup_defaults", 1);
assert.deepEqual(await bridge.readSetupDefaults(), setupOptions);
assert.equal(testWindow.requests.length, defaultsRequestCount + 3, "current read retries once");
const setupLocation = { display: "C:\\Selected" };
const defaultSetup = {
  setup_state: "default",
  task_kind: null,
  source: null,
  target: null,
  root: null,
  options: setupOptions,
  plan_again: null,
  can_edit: false,
};
const taskId = `task-${"4".repeat(32)}`;
const otherTaskId = `task-${"5".repeat(32)}`;
const sameTaskStart = {
  task_id: taskId,
  request_id: "6".repeat(32),
  session_id: "7".repeat(32),
};
const freshTaskStart = { ...sameTaskStart, task_id: otherTaskId };

testWindow.queueResults("start_plan", sameTaskStart);
assert.deepEqual(
  await bridge.startPlan(
    taskId,
    `slot-${"8".repeat(32)}`,
    `slot-${"9".repeat(32)}`,
    setupOptions,
  ),
  sameTaskStart,
  "plan start remains bound to its existing task shell",
);
testWindow.queueResults("start_inventory", sameTaskStart);
assert.deepEqual(
  await bridge.startInventory(taskId, `slot-${"a".repeat(32)}`),
  sameTaskStart,
  "inventory start remains bound to its existing task shell",
);
testWindow.queueResults("plan_again", freshTaskStart);
assert.deepEqual(
  await bridge.planAgain(taskId),
  freshTaskStart,
  "Plan again accepts only a fresh task identity",
);

for (const [command, start, mismatch] of [
  [
    "start_plan",
    (onDelayed) => bridge.startPlan(
      taskId,
      `slot-${"8".repeat(32)}`,
      `slot-${"9".repeat(32)}`,
      setupOptions,
      onDelayed,
    ),
    freshTaskStart,
  ],
  [
    "start_inventory",
    (onDelayed) => bridge.startInventory(taskId, `slot-${"a".repeat(32)}`, onDelayed),
    freshTaskStart,
  ],
  ["plan_again", (onDelayed) => bridge.planAgain(taskId, null, null, onDelayed), sameTaskStart],
]) {
  const before = testWindow.requests.length;
  const observationBefore = testWindow.observations.length;
  testWindow.queueResults(command, mismatch);
  const feedback = [];
  await assert.rejects(start((handle) => feedback.push(handle)),
    { name: "StartPlanUncertainError" },
    `${command} cannot adopt a wrong task identity`);
  assert.equal(feedback.at(-1).state, "fixed-unknown");
  assert.equal(feedback.at(-1).canCheck, false);
  assert.equal(testWindow.requests.length, before + 1, "wrong identity never replays a mutation");
  assert.equal(testWindow.observations.length, observationBefore,
    "a retained invalid result needs no observation");
}

const typedAmbiguous = {
  purpose: "source",
  state: "ambiguous",
  choice_id: null,
  continuation_id: null,
  display: "C:\\Typed",
  location_id: null,
  candidates: ["C:\\", "D:\\"],
  detail: "Choose a current mount",
};
testWindow.queueResults("admit_location", typedAmbiguous);
assert.deepEqual(
  await bridge.admitLocation("source", {
    kind: "literal_path",
    path: "C:\\Typed",
    selected_mount: null,
  }),
  typedAmbiguous,
  "typed ambiguity needs no picker continuation",
);

// A remembered id crosses only with the ledger it was read from, both ways.
const ledgerInstance = "0123456789abcdef".repeat(2);
const recentSource = {
  shell_id: "a".repeat(32), location_id: "2", ledger_instance: ledgerInstance, display: "C:\\Recent", last_used_at: "2026-09-11T00:00:00+00:00",
};
const recentsRead = (source) => ({
  task_id: null, snapshot: defaultSetup, recents: { sources: [source], targets: [], pairs: [] },
});
testWindow.queueResults("read_setup", recentsRead(recentSource));
assert.deepEqual(await bridge.readSetup(), recentsRead(recentSource));
const remembered = (patch) => ({
  kind: "remembered_location", location_id: "2", ledger_instance: ledgerInstance, selected_mount: null, ...patch,
});
testWindow.queueResults("admit_location", typedAmbiguous);
await bridge.admitLocation("source", remembered());
for (const instance of [undefined, null, "", ledgerInstance.toUpperCase(), ledgerInstance.slice(1)]) {
  const read = recentsRead({ ...recentSource, ledger_instance: instance });
  testWindow.queueResults("read_setup", read, read);
  await assert.rejects(bridge.readSetup(), { name: "BridgeTransportError" }, `recents of ledger ${instance}`);
  const before = testWindow.requests.length;
  await assert.rejects(async () => bridge.admitLocation("source", remembered({ ledger_instance: instance })), TypeError);
  assert.equal(testWindow.requests.length, before, "an id without its ledger is not sent");
}

const planAgainCandidates = Array.from(
  { length: 53 },
  (_, index) => `C:\\mount-${index}`,
);
const frozenPlanSetup = {
  setup_state: "frozen",
  task_kind: "sync-plan",
  source: setupLocation,
  target: { display: "D:\\Selected" },
  root: null,
  options: setupOptions,
  plan_again: {
    source_state: "ambiguous",
    source_candidates: planAgainCandidates,
    target_state: "resolved",
    target_candidates: [],
  },
  can_edit: true,
};
const validTaskSetupRead = {
  task_id: taskId,
  snapshot: frozenPlanSetup,
  recents: null,
};
testWindow.queueResults("read_setup", validTaskSetupRead);
assert.deepEqual(
  await bridge.readSetup(taskId),
  validTaskSetupRead,
  "Plan-again readiness admits all 53 resolver candidates",
);

for (const mismatched of [
  { ...validTaskSetupRead, task_id: null, snapshot: defaultSetup, recents: {
    sources: [], targets: [], pairs: [],
  } },
  { ...validTaskSetupRead, task_id: otherTaskId },
]) {
  testWindow.queueResults("read_setup", mismatched, mismatched);
  await assert.rejects(
    bridge.readSetup(taskId),
    { name: "BridgeTransportError" },
    "task Setup reads reject default or other-task responses",
  );
}

const taskResponseForDefaultRead = { ...validTaskSetupRead };
testWindow.queueResults(
  "read_setup",
  taskResponseForDefaultRead,
  taskResponseForDefaultRead,
);
await assert.rejects(
  bridge.readSetup(),
  { name: "BridgeTransportError" },
  "default Setup reads reject task-bound responses",
);

const oversizedLocationChoice = {
  ...typedAmbiguous,
  candidates: planAgainCandidates.slice(0, 28),
};
testWindow.queueResults("admit_location", oversizedLocationChoice);
const beforeOversizedAdmission = testWindow.requests.length;
await assert.rejects(
  bridge.admitLocation("source", {
    kind: "literal_path",
    path: "C:\\Typed",
    selected_mount: null,
  }),
  { name: "BridgeTransportError" },
  "location admission remains limited to 27 mount candidates",
);
assert.equal(testWindow.requests.length, beforeOversizedAdmission + 1,
  "invalid admission result cannot resubmit the mutation");

const invalidRecents = {
  task_id: null,
  snapshot: defaultSetup,
  recents: { sources: { length: 0 }, targets: [], pairs: [] },
};
testWindow.queueResults("read_setup", invalidRecents, invalidRecents);
await assert.rejects(
  bridge.readSetup(),
  { name: "BridgeTransportError" },
  "non-array recents fail as transport data instead of throwing TypeError",
);

const inconsistentSetups = [
  { ...defaultSetup, task_kind: "sync-plan" },
  { ...frozenPlanSetup, task_kind: null },
  { ...frozenPlanSetup, source: null },
  {
    setup_state: "frozen",
    task_kind: "inventory",
    source: null,
    target: null,
    root: setupLocation,
    options: setupOptions,
    plan_again: null,
    can_edit: true,
  },
  { ...defaultSetup, can_edit: true },
  { ...frozenPlanSetup, can_edit: undefined },
  // A started task's folders cross as text only: no ledger id (M2-B9a).
  { ...frozenPlanSetup, target: { display: "D:\\Selected", location_id: "2" } },
];
for (const snapshot of inconsistentSetups) {
  const invalid = { task_id: taskId, snapshot, recents: null };
  testWindow.queueResults("read_setup", invalid, invalid);
  await assert.rejects(
    bridge.readSetup(taskId),
    { name: "BridgeTransportError" },
    "inconsistent Setup state and task kind must be rejected",
  );
}

const fullList = JSON.parse(await readFile(process.argv[4], "utf8"));
testWindow.queueResults("list_tasks", fullList);
assert.deepEqual(await bridge.listTasks(), fullList);
const releasedVerify = fullList.tasks[0];
const standalone = { ...releasedVerify, task_kind: "inventory", plan_request_id: null, folder_labels: ["one"] };
const validInventory = { tasks: [{
  ...standalone, task_id: `task-${"f".repeat(32)}`, execution_session_id: null,
  session_id: "e".repeat(32), request_id: "d".repeat(32),
}] };
testWindow.queueResults("list_tasks", validInventory);
assert.deepEqual(await bridge.listTasks(), validInventory);
const overCapacity = { tasks: [...fullList.tasks, ...validInventory.tasks] };
assert.equal(new Set(overCapacity.tasks.map((task) => task.task_id)).size, overCapacity.tasks.length);
testWindow.queueResults("list_tasks", overCapacity, overCapacity);
await assert.rejects(bridge.listTasks(), { name: "BridgeTransportError" });
const blankTask = { ...releasedVerify, folder_labels: [], session_id: null, session_state: null, session_released: false,
  task_kind: null, request_id: null, plan_request_id: null, session_kind: null, execution_session_id: null };
assert.equal(blankTask.mismatch_cleared, null);
testWindow.queueResults("list_tasks", { tasks: [blankTask] });
assert.deepEqual(await bridge.listTasks(), { tasks: [blankTask] });
for (const invalidTask of [
  { ...releasedVerify, execution_session_id: undefined },
  { ...releasedVerify, execution_session_id: null },
  { ...releasedVerify, execution_session_id: "invalid" },
  { ...releasedVerify, execution_session_id: releasedVerify.session_id },
  { ...releasedVerify, session_kind: "sync-execution" },
  { ...releasedVerify, session_kind: "sync-plan" },
  { ...releasedVerify, scan_unread: undefined },
  { ...releasedVerify, scan_unread: null },
  { ...blankTask, scan_unread: true },
  { ...releasedVerify, check_unanswered: undefined },
  { ...releasedVerify, check_unanswered: null },
  { ...blankTask, check_unanswered: true },
  { ...releasedVerify, mismatch_cleared: undefined },
  { ...releasedVerify, mismatch_cleared: 0 },
  { ...blankTask, mismatch_cleared: false },
  standalone,
]) {
  const invalid = { tasks: [invalidTask] };
  testWindow.queueResults("list_tasks", invalid, invalid);
  await assert.rejects(bridge.listTasks(), { name: "BridgeTransportError" });
}

const inconsistentTaskList = {
  tasks: [{
    folder_labels: [],
    restore_state: null,
    prior_session_id: null,
    task_id: taskId,
    session_id: null,
    session_state: null,
    session_released: false,
    task_kind: "sync-plan",
    request_id: null,
    plan_request_id: null,
    session_kind: null,
    execution_session_id: null,
    predecessor: null,
    scan_unread: false,
    check_unanswered: false,
    mismatch_cleared: null,
  }],
};
testWindow.queueResults("list_tasks", inconsistentTaskList, inconsistentTaskList);
await assert.rejects(
  bridge.listTasks(),
  { name: "BridgeTransportError" },
  "task kind and request identity must be coupled",
);

testWindow.failCommand("create_task", 1);
testWindow.queueResults("create_task", { task_id: taskId });
const beforeCreateRequests = testWindow.requests.length;
const beforeCreateObservations = testWindow.observations.length;
assert.deepEqual(await bridge.createTask(), { task_id: taskId });
const createAttempts = testWindow.requests.slice(beforeCreateRequests).filter(
  (request) => request.command === "create_task",
);
assert.equal(createAttempts.length, 1, "lost admission cannot replay task creation");
assert.match(createAttempts[0].payload.command_id, /^[0-9a-f]{32}$/);
assert.deepEqual(
  testWindow.observations.slice(beforeCreateObservations),
  [`observe:${createAttempts[0].request_id}:create_task`],
  "task creation recovers its original request through observation",
);

const preflightAdmission = {
  disposition: "preflight-refused", revision: 0, state: "reviewing", session: null,
  refusal: { origin: "preflight", codes: ["source_drift"] },
};
testWindow.queueResults("start_execution", preflightAdmission);
assert.deepEqual(await bridge.startExecution(taskId, "a".repeat(32), 0, false), preflightAdmission);
for (const invalid of [
  { ...preflightAdmission, state: "committed" },
  { ...preflightAdmission, refusal: { origin: "commitment", codes: [] } },
  { ...preflightAdmission, refusal: { origin: "ledger-replaced", codes: [] } },
  { ...preflightAdmission, refusal: { origin: "preflight", codes: ["unknown"] } },
]) {
  testWindow.queueResults("start_execution", invalid);
  const before = testWindow.requests.length;
  await assert.rejects(bridge.startExecution(taskId, "a".repeat(32), 0, false),
    { name: "StartPlanUncertainError" });
  assert.equal(testWindow.requests.length, before + 1, "invalid admission cannot resubmit Execute");
}

{
  testWindow.queueResults("start_comparison", sameTaskStart, freshTaskStart);
  assert.throws(() => bridge.startComparison(taskId, null, "C:\\A", "D:\\B", 1), TypeError);
  assert.deepEqual(await bridge.startComparison(taskId, null, "C:\\A", "D:\\B", true), sameTaskStart);
  assert.equal(testWindow.requests.at(-1).payload.record, true);
  const previous = "8".repeat(32);
  assert.deepEqual(await bridge.startComparison(taskId, previous, "D:\\B", "C:\\A", false), freshTaskStart);
  const before = testWindow.requests.length;
  testWindow.queueResults("start_comparison", sameTaskStart);
  await assert.rejects(bridge.startComparison(taskId, previous, "C:\\A", "D:\\B", true), bridge.StartPlanUncertainError);
  assert.equal(testWindow.requests.length, before + 1, "invalid replacement receipt never repeats the start");
  const item = "node-" + "8".repeat(32);
  const review = {token:"7".repeat(32), a:"C:\\A", b:"D:\\B", a_to_b:2, b_to_a:1, disagreements:1, empty_reason:null};
  testWindow.queueResults("review_adoption", review);
  const preview = bridge.reviewAdoption(taskId, previous, item);
  assert.deepEqual(await preview.promise, review);
  assert.equal(testWindow.requests.at(-1).payload.node_id, item);
  const key = testWindow.requests.at(-1).payload.review_id;
  assert.match(key, /^[0-9a-f]{32}$/);
  testWindow.queueResults("dismiss_adoption", {dismissed:true});
  await preview.dismiss();
  assert.equal(testWindow.requests.at(-1).command, "dismiss_adoption");
  assert.deepEqual(testWindow.requests.at(-1).payload, {task_id:taskId, request_id:previous, review_id:key});
  testWindow.queueResults("review_adoption", {...review, token:null});
  const lost = bridge.reviewAdoption(taskId, previous, null);
  await assert.rejects(lost.promise, bridge.BridgeTransportError);
  const lostKey = testWindow.requests.at(-1).payload.review_id;
  assert.notEqual(lostKey, key);
  testWindow.queueResults("dismiss_adoption", {dismissed:true});
  await lost.dismiss();
  assert.equal(testWindow.requests.at(-1).payload.review_id, lostKey);
  assert.equal(testWindow.requests.at(-1).command, "dismiss_adoption");
  assert.throws(() => bridge.reviewAdoption(taskId, previous, ""), TypeError);
  const maintenance = {refused:"maintenance"};
  const empty = {...review, a_to_b:0, b_to_a:0, disagreements:0};
  for (const value of [maintenance, ...["stale", "missing", "present", "no-match", "unusable", "mixed"]
    .map(empty_reason => ({...empty, empty_reason}))]) {
    testWindow.queueResults("review_adoption", value);
    assert.deepEqual(await bridge.reviewAdoption(taskId, previous, null).promise, value);
  }
  for (const value of [empty, {...review, empty_reason:"missing"}, {...empty, empty_reason:"other"},
    {...review, ...maintenance}]) {
    testWindow.queueResults("review_adoption", value);
    await assert.rejects(bridge.reviewAdoption(taskId, previous, null).promise, bridge.BridgeTransportError);
  }
  const receipt = {adopted:1, skipped:1, recording:"partial", refused:null};
  const commit = () => bridge.commitAdoption(taskId, previous, review.token, "a-to-b", 2);
  testWindow.queueResults("commit_adoption", receipt, {...receipt, adopted:2});
  assert.deepEqual(await commit(), receipt);
  const sent = testWindow.requests.length;
  await assert.rejects(commit(), bridge.BridgeTransportError);
  assert.equal(testWindow.requests.length, sent + 1, "an uncertain adoption cannot be retried");
  const failed = {adopted:0, skipped:0, recording:"recorded", refused:"write-failed"};
  for (const value of [maintenance, failed, {...failed, refused:"ledger-changed"}]) {
    testWindow.queueResults("commit_adoption", value);
    assert.deepEqual(await commit(), value);
  }
  for (const value of [{...failed, adopted:1}, {...failed, ...maintenance}, {...failed, refused:"other"}]) {
    testWindow.queueResults("commit_adoption", value);
    await assert.rejects(commit(), bridge.BridgeTransportError);
  }
  const detail = {view_revision:1, node_id:item, status:"only-a", differences:0,
    a:{path:"photo", kind:"file", size:"9007199254740994", modified:"100", attributes:1, evidence:"missing"},
    b:null, checksums:null};
  testWindow.queueResults("get_comparison_detail", detail);
  assert.deepEqual(await bridge.getComparisonDetail(taskId, 1, item), detail);
  for (const bad of [{...detail, view_revision:0}, {...detail, node_id:"node-" + "9".repeat(32)},
    {...detail, status:"copy"}, {...detail, a:{...detail.a, size:1}},
    {...detail, checksums:"agree"}, {...detail, a:{...detail.a, evidence:"verified"}}]) {
    testWindow.queueResults("get_comparison_detail", bad, bad);
    await assert.rejects(bridge.getComparisonDetail(taskId, 1, item), bridge.BridgeTransportError);
  }
}

{
  const previous = "8".repeat(32);
  testWindow.queueResults("start_storage", sameTaskStart, freshTaskStart, sameTaskStart);
  assert.throws(() => bridge.startStorage(taskId, null, ""), TypeError);
  assert.deepEqual(await bridge.startStorage(taskId, null, "C:\\"), sameTaskStart);
  assert.deepEqual(await bridge.startStorage(taskId, previous, "C:\\Photos"), freshTaskStart);
  const before = testWindow.requests.length;
  await assert.rejects(bridge.startStorage(taskId, previous, "C:\\Photos"), bridge.StartPlanUncertainError);
  assert.equal(testWindow.requests.length, before + 1);
  const neutral = {node_id:null, parent_id:null, name:null, depth:0, offset:"0", size:"9007199254740994", logical:"7", unread:false};
  const view = {view_revision:1, sort_column:"size", sort_direction:"ascending", total:1, crumbs:[], chart_root:null, chart:[neutral], siblings:[], trash_node_id:null,
    size:"9007199254740994", logical:"7", scanned:null, link_error:null, files:1, folders:0, used:null, capacity:null,
    volume:false, changed:false, listing_error:null, limited:false, unread:false};
  const drive = {...view, volume:true, scanned:"9007199254740993", used:view.size, capacity:"18446744073709551615"};
  testWindow.queueResults("open_storage_view", view);
  assert.deepEqual(await bridge.openStorageView(taskId), view);
  const update = () => bridge.updateStorageView(taskId, 1, {sortColumn:"size", sortDirection:"descending"}, null);
  const parent = {...neutral, node_id:"node-" + "1".repeat(32), name:".synctrash", size:"9007199254740993", unread:true};
  const tail = {...neutral, offset:parent.size, size:"1"};
  const child = {...parent, node_id:"node-" + "2".repeat(32), name:"old", depth:1, parent_id:parent.node_id};
  const nested = {...view, chart:[parent, tail, child], folders:2, total:2, unread:true, trash_node_id:parent.node_id};
  const chartRoot = {size:view.size, logical:view.logical, unread:true, volume:true,
    used:drive.used, capacity:drive.capacity, scanned:drive.scanned};
  const focused = {...nested, chart_root:chartRoot, size:child.size, trash_node_id:null,
    crumbs:[parent, child].map(({name, node_id}) => ({name, node_id}))};
  const local = {...focused, chart_root:{...chartRoot, volume:false, used:null, capacity:null, scanned:null},
    chart:[{...child, depth:0, parent_id:null}, tail]};
  const link = {node_id:"node-" + "3".repeat(32), name:"Peer", size:"1", unread:true};
  const zoom = {...view, crumbs:focused.crumbs, siblings:[link]};
  const failures = ["unavailable", "unsupported-name", "incomplete", "timeout", "busy"].map(listing_error =>
    ({...view, listing_error, total:0}));
  for (const valid of [nested, focused, local, zoom, {...focused, crumbs:focused.crumbs.slice(0, 1)}, drive, {...drive, scanned:null}, {...drive, used:"0"},
    {...drive, scanned:null, link_error:"id-limit"}, {...drive, scanned:null, link_error:"missing-id"},
    {...drive, used:null, capacity:null}, ...failures, {...view, size:"0", chart:[]}, {...view, size:null, logical:null, chart:[]}]) {
    testWindow.queueResults("update_storage_view", valid);
    assert.deepEqual(await update(), valid);
  }
  const oversized = Array.from({length:257}, (_, i) => ({...parent, name:String(i), node_id:"node-" + i.toString(16).padStart(32, "0"),
    offset:String(i), size:"1"}));
  for (const bad of [
    {...local, chart_root:chartRoot}, {...local, siblings:[link]}, {...zoom, crumbs:[]},
    {...zoom, siblings:[link, link]}, {...zoom, siblings:[{...link, node_id:parent.node_id}]},
    {...zoom, siblings:[{...link, unread:1}]},
    {...zoom, siblings:[{...link, name:"../peer"}]}, {...zoom, siblings:[{...link, size:"0"}]},
    {...drive, capacity:"18446744073709551616"}, {...drive, capacity:"1"}, {...drive, volume:false},
    {...drive, scanned:null, link_error:"unknown"}, {...drive, link_error:"id-limit"}, {...view, link_error:"missing-id"},
    {...drive, used:null}, {...drive, capacity:null}, {...drive, capacity:123},
    {...drive, scanned:"9007199254740995"}, {...drive, scanned:1}, {...view, scanned:"0"},
    {...drive, crumbs:[{name:"sub", node_id:child.node_id}]}, {...view, logical:"-1"},
    {...view, listing_error:"other"}, {...view, listing_error:false}, {...failures[0], changed:true},
    {...view, limited:true}, {...view, chart:[]}, {...view, size:null}, {...view, trash_node_id:"../root"},
    {...nested, crumbs:[{name:"sub", node_id:child.node_id}]}, {...nested, chart:[parent]},
    {...focused, chart_root:null}, {...focused, chart_root:{...chartRoot, capacity:"1"}},
    {...focused, crumbs:[]}, {...focused, crumbs:focused.crumbs.slice(1)},
    {...focused, crumbs:[{name:"sub", node_id:"node-" + "3".repeat(32)}, ...focused.crumbs]},
    {...focused, size:view.size}, {...focused, logical:"6"}, {...focused, unread:false},
    {...focused, chart:[parent, tail, {...child, name:"different"}]},
    {...nested, chart:[parent, {...tail, offset:"9007199254740992"}]},
    {...nested, chart:[parent, {...tail, size:"2"}]}, {...view, chart:[{...neutral, name:"folder"}]},
    {...view, size:"257", chart:oversized},
    ...[{name:"../other"}, {depth:2}, {parent_id:null}, {node_id:parent.node_id}, {offset:0}, {size:"0"},
      {size:"-1"}, {logical:"9223372036854775808"}, {unread:1}, {extra:0}].map(patch => ({...nested, chart:[parent, tail, {...child, ...patch}]})),
  ]) {
    testWindow.queueResults("update_storage_view", bad);
    await assert.rejects(update(), bridge.BridgeTransportError);
  }
  const row = {node_id:"node-" + "3".repeat(32), display:"photo", kind:"file", size:view.size, logical:"7", modified:null,
    files:0, folders:0, owned:false, cloud:true, unread:false, depth:0, visible_index:0, position_in_set:1,
    set_size:1, is_container:false, expanded:null, first_child_visible_index:null, parent_visible_index:null};
  const page = {view_revision:1, offset:0, total:1, rows:[row], anchor_node_id:null, anchor_visible_index:null};
  testWindow.queueResults("get_storage_window", page);
  const windowRead = () => bridge.getStorageWindow(taskId, 1, 0, 256);
  assert.deepEqual(await windowRead(), page);
  assert.throws(() => bridge.getStorageWindow(taskId, 1, 0, 257), TypeError);
  for (const bad of [{...page, view_revision:2}, {...page, rows:[{...row, size:1}]}, {...page, rows:[{...row, logical:"-1"}]},
    {...page, rows:[{...row, kind:"remainder"}]}, {...page, rows:[{...row, is_container:true}]}]) {
    testWindow.queueResults("get_storage_window", bad, bad);
    await assert.rejects(windowRead(), bridge.BridgeTransportError);
  }
}

const volume = { shell_id: "a".repeat(32), letter: "C", label: "Work", filesystem: "NTFS", state: "ready",
  medium: "SSD", connection: "NVMe", free: "9007199254740994", total: "18446744073709551615" };
testWindow.queueResults("read_volumes", [volume, { shell_id: "a".repeat(32), letter: "N", state: "late" }]);
assert.deepEqual(await bridge.readVolumes(true), [volume, { shell_id: "a".repeat(32), letter: "N", state: "late" }]);
for (const invalid of [[volume, volume], [{ ...volume, letter: "CC" }], [{ ...volume, filesystem: undefined }],
  [{ ...volume, free: 4 }], [{ ...volume, label: "a".repeat(261) }], [{ ...volume, total: "5" }],
  [{ ...volume, total: "18446744073709551616" }], [{ ...volume, state: "reading" }]]) {
  testWindow.queueResults("read_volumes", invalid);
  await assert.rejects(bridge.readVolumes(false), bridge.BridgeTransportError);
}
testWindow.queueResults("pick_folder", "C:\\Photos");
assert.equal(await bridge.pickFolder("browse"), "C:\\Photos");
const beforeDrop = testWindow.requests.length;
assert.equal(await bridge.pickFolder("browse", []), null);
assert.equal(await bridge.pickFolder("source", [{}, {}]), null);
assert.equal(testWindow.requests.length, beforeDrop);
await assert.rejects(bridge.pickFolder("browse"), bridge.BridgeTransportError);

const recentPairProbe = { ledger_instance: "a".repeat(32), pairs: [{
  mapping_id: "1", source_id: "2", target_id: "3",
  source_state: "resolved", target_state: "offline",
}] };
testWindow.failCommand("probe_recent_pairs", 1);
const probeFailureCount = testWindow.requests.length;
await assert.rejects(bridge.probeRecentPairs(), bridge.BridgeTransportError);
assert.equal(testWindow.requests.length, probeFailureCount + 1, "transport failure does not retry the probe");
testWindow.queueResults("probe_recent_pairs", recentPairProbe);
assert.deepEqual(await bridge.probeRecentPairs(), recentPairProbe);
for (const invalid of [
  { pairs: recentPairProbe.pairs },
  { ...recentPairProbe, ledger_instance: null },
  { ...recentPairProbe, pairs: [...recentPairProbe.pairs, ...recentPairProbe.pairs] },
  { ...recentPairProbe, pairs: Array.from({ length: 6 }, (_, index) => ({
    ...recentPairProbe.pairs[0], mapping_id: String(index + 1),
    source_id: String(20 + index * 2), target_id: String(21 + index * 2),
  })) },
  { ...recentPairProbe, pairs: [{ ...recentPairProbe.pairs[0], source_state: "online" }] },
  { ...recentPairProbe, pairs: [{ ...recentPairProbe.pairs[0], source_id: "02" }] },
  { ...recentPairProbe, pairs: [{ ...recentPairProbe.pairs[0], target_id: "2" }] },
  { ...recentPairProbe, pairs: [{ ...recentPairProbe.pairs[0], choice_id: "not-authority" }] },
]) {
  testWindow.queueResults("probe_recent_pairs", invalid);
  const count = testWindow.requests.length;
  await assert.rejects(bridge.probeRecentPairs(), bridge.BridgeTransportError);
  assert.equal(testWindow.requests.length, count + 1, "probe does not retry");
}
