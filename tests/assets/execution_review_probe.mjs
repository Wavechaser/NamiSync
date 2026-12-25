import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { liveSnapshot, taskFieldGroup, taskFieldGroups, taskFixture, taskWith } from "./task_fixture.mjs";

function moduleUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

process.env.TZ = "UTC";
const formatUrl = moduleUrl(await readFile(join(dirname(process.argv[2]), "format.js"), "utf8"));
const renderUrl = moduleUrl(await readFile(join(dirname(process.argv[2]), "render.js"), "utf8"));
const planUrl = moduleUrl("export const decoratePlanRow = () => {}; export const updatePlanRowExecution = () => {};");
const dataTableUrl = moduleUrl("export const createTableHeader = () => ({}); export const createTree = () => ({}); export const selectPaintedRow = null;");
const iconsUrl = moduleUrl("export const createIcon = () => ({});");
const readTokenUrl = moduleUrl(await readFile(join(dirname(process.argv[2]), "read_token.js"), "utf8"));
const taskRecordUrl = moduleUrl((await readFile(join(dirname(process.argv[2]), "task_record.js"), "utf8"))
  .replace("./read_token.js", readTokenUrl));
const causesUrl = moduleUrl(await readFile(join(dirname(process.argv[2]), "causes.js"), "utf8"));
const { cause } = await import(causesUrl);
const taskStatusSource = (await readFile(process.argv[3], "utf8"))
  .replace("./format.js", formatUrl)
  .replace("./task_record.js", taskRecordUrl)
  .replace("./causes.js", causesUrl);
const taskStatusUrl = moduleUrl(taskStatusSource);
const filterUrl = moduleUrl((await readFile(join(dirname(process.argv[2]), "filter_menu.js"), "utf8"))
  .replace("./icons.js", iconsUrl).replace("./render.js", renderUrl));
const rowMenuUrl = moduleUrl((await readFile(join(dirname(process.argv[2]), "row_menu.js"), "utf8"))
  .replace("./render.js", renderUrl));
const reviewDetailsUrl = moduleUrl((await readFile(join(dirname(process.argv[2]), "review_details.js"), "utf8"))
  .replace("./render.js", renderUrl));
const reviewToolbarUrl = moduleUrl((await readFile(join(dirname(process.argv[2]), "review_toolbar.js"), "utf8"))
  .replace("./filter_menu.js", filterUrl).replace("./icons.js", iconsUrl).replace("./render.js", renderUrl));
const reviewStatusUrl = moduleUrl((await readFile(join(dirname(process.argv[2]), "review_status.js"), "utf8"))
  .replaceAll("./task_status.js", taskStatusUrl)
  .replace("./task_record.js", taskRecordUrl)
  .replace("./icons.js", iconsUrl).replace("./render.js", renderUrl).replace("./causes.js", causesUrl));
const reviewSurfaceUrl = moduleUrl((await readFile(join(dirname(process.argv[2]), "review_surface.js"), "utf8"))
  .replace("./review_status.js", reviewStatusUrl)
  .replace("./review_toolbar.js", reviewToolbarUrl)
  .replace("./review_details.js", reviewDetailsUrl)
  .replace("./row_menu.js", rowMenuUrl)
  .replace("./render.js", renderUrl));
const source =(await readFile(process.argv[2], "utf8"))
  .replace("./row_highlight.js", moduleUrl(await readFile(join(dirname(process.argv[2]), "row_highlight.js"), "utf8")))
  .replace("./data_table.js", dataTableUrl)
  .replace("./review_surface.js", reviewSurfaceUrl)
  .replace("./plan.js", planUrl)
  .replace("./icons.js", iconsUrl)
  .replace("./format.js", formatUrl)
  .replace("./render.js", renderUrl)
  .replace("./task_status.js", taskStatusUrl)
  .replace("./task_record.js", taskRecordUrl)
  .replace("./causes.js", causesUrl);
const { projectExecutionRow, projectExecutionSummary } = await import(moduleUrl(source));
const {
  bulkControlAvailability,
  projectActiveOperationProgress,
  startUnanswered,
  stoppableCount,
  taskCanStop,
  taskControls,
  taskRecoveryActions,
  taskStatusDigest,
  terminalStatusLine,
} = await import(taskStatusUrl);
const { createTaskRecord, executionSessionState, lifecycleControlState } = await import(taskRecordUrl);

// The fixture factory places every field where the app's record keeps it:
// each grouped part holds exactly the fields the factory lists for it.
const built = createTaskRecord({ task_id: "t", session_kind: "inventory" }, "Task 1");
const parts = { snapshot: built.snapshot, review: built.review, "review.cadence": built.review.cadence,
  attempts: built.attempts, "attempts.start": built.attempts.start,
  "attempts.drain": built.attempts.drain, causes: built.causes };
for (const [group, part] of Object.entries(parts)) {
  const fields = Object.keys(part).filter((field) => !Object.hasOwn(parts, `${group}.${field}`));
  assert.deepEqual(fields.toSorted(), taskFieldGroups()[group].toSorted(), group);
}
assert.deepEqual(Object.keys(built).toSorted(),
  ["attempts", "causes", "id", "label", "review", "snapshot"], "the record is its identity and four parts");
for (const field of ["id", "label"]) assert.equal(taskFieldGroup(field), null, field);

// The fixture's live snapshots pass the bridge's own snapshot admission.
{
  const bridgeSource = (await readFile(join(dirname(process.argv[2]), "bridge.js"), "utf8"))
    .replace("./causes.js", causesUrl) + "\nexport { validateTaskSnapshot };\n";
  const hadWindow = "window" in globalThis;
  globalThis.window ??= { addEventListener() {} };
  const { validateTaskSnapshot } = await import(moduleUrl(bridgeSource));
  if (!hadWindow) delete globalThis.window;
  for (const state of ["pending", "running", "pausing", "paused", "held", "canceling", "interrupted"]) {
    const value = liveSnapshot("8".repeat(32), state);
    assert.equal(validateTaskSnapshot(value, { taskId: value.task_id, sessionId: value.session_id,
      snapshotRevision: null }, []), true, `liveSnapshot ${state} is wire-valid`);
  }
}
const digestSession = "8".repeat(32);
const lostTask = taskFixture({sessionId:digestSession, drainUnavailable:true, recoveryRetry:() => {}});
for (const [patch, retryVisible, expected] of [
  [{}, true, /Select Retry updates/],
  [{recoveryRunning:true}, true, /Retrying task updates/],
  [{sessionState:"active", close:{state:"sending"}}, false, /^Canceling and closing…$/],
  // Nothing is canceled for a session that already ended.
  ...["completed", "failed", "canceled", "refused"].map((sessionState) =>
    [{sessionState, close:{state:"sending"}}, false, /^Closing…$/]),
  [{close:{state:"sending", recovery:{canCheck:true}}}, false, /Use Close to check outcome/],
  [{close:{state:"sending", recovery:{canCheck:true, checking:true}}}, false, /Checking Close outcome/],
  [{close:{state:"uncertain", recovery:{state:"fixed-unknown", message:cause("outcome_invalid_result")}}}, false, /failed validation/],
  [{sessionState:"active", close:{state:"waiting"}}, true, /^Canceling and closing…$/],
  [{sessionState:"completed", close:{state:"waiting"}}, true, /^Closing…$/],
  [{close:{state:"retry"}}, true, /Retry close/],
  [{releaseRecovery:{canCheck:true, message:cause("outcome_pending")}}, true, /Use Check outcome/],
  [{releaseRecovery:{canCheck:true, checking:true, message:cause("outcome_pending")}}, true, /Checking outcome/],
  [{releaseRecovery:{canCheck:false, message:cause("outcome_unconfirmed")}}, true, /cannot be confirmed/],
]) {
  const task = taskWith(lostTask, patch);
  const recovery = taskRecoveryActions(task);
  assert.equal(recovery.retryVisible, retryVisible);
  assert.match(recovery.message, expected);
  assert.equal(taskStatusDigest(task).detail, recovery.message, "lost-observation pages take the rail's recovery decision");
}
const activeSnapshot = {
  wire_version: 8, external_wait: false,
  session_id: digestSession,
  session_state: "active",
  lifecycle_state: "running",
  session_progress: "continuation",
  progress_inconsistent: false,
  phase: "execute",
  presentation: {
    value: 50, determinate: true, indeterminate: false,
    items_done: 1, items_total: 4,
    throughput_bytes_per_second: 100, eta_seconds: 5,
  },
  terminal_result: null,
};
const activeDigest = taskStatusDigest(taskFixture({
  sessionId: digestSession, sessionKind: "sync-execution", sessionState: "active", executionExists: true,
  snapshot: activeSnapshot,
}));
assert.equal(activeDigest.progress.value, 50);
assert.equal(activeDigest.progress.done, 1);
assert.equal(activeDigest.progress.total, 4);
assert.equal(activeDigest.progress.throughputBytesPerSecond, 100);
assert.equal(activeDigest.progress.etaSeconds, 5);
assert.deepEqual(projectActiveOperationProgress({
  phase: "execute",
  activeItem: { item_id: "2".repeat(32), item_type: "operation" },
  itemPercent: 50,
}, "2".repeat(32)), {
  lifecycleKey: "executing", progressPercent: 50,
});
assert.deepEqual(projectActiveOperationProgress({
  phase: "verify",
  activeItem: { item_id: "2".repeat(32), item_type: "integrity" },
  itemPercent: 40,
}, "2".repeat(32)), {
  verification: true, verificationProgressPercent: 40,
});
assert.equal(projectActiveOperationProgress({
  phase: "verify", activeItem: null, itemPercent: null,
}, "2".repeat(32)), null);

const unknownSnapshot = {
  ...activeSnapshot,
  presentation: {
    ...activeSnapshot.presentation,
    value: 0, determinate: false, indeterminate: true,
    throughput_bytes_per_second: 100, eta_seconds: null,
  },
};
const unknownDigest = taskStatusDigest(taskFixture({
  sessionId: digestSession, sessionKind: "sync-execution", sessionState: "active", executionExists: true,
  snapshot: unknownSnapshot,
}));
assert.equal(unknownDigest.progress.determinate, false);
assert.equal(unknownDigest.progress.throughputBytesPerSecond, 100);
assert.equal(unknownDigest.progress.etaSeconds, null);

const pausedDigest = taskStatusDigest(taskFixture({
  sessionId: digestSession, sessionKind: "sync-execution", sessionState: "active", executionExists: true,
  snapshot: { ...unknownSnapshot, lifecycle_state: "paused", presentation: {
    ...unknownSnapshot.presentation, indeterminate: false,
  } },
}));
assert.equal(pausedDigest.title, "Execution paused");
assert.equal(pausedDigest.progress.indeterminate, false);

// Actions come from the live v5 capabilities and wording from its lifecycle;
// the dispatcher stays the authority.
const capability = (patch) => ({ ...unknownSnapshot, lifecycle_state: "running", session_progress: "continuation",
  can_pause: false, can_resume: false, can_stop: true, ...patch });
const liveControl = (patch, extra = {}) => taskControls(taskFixture({ sessionId: digestSession, snapshot: capability(patch),
  ...extra }));
assert.deepEqual({ ...liveControl({ can_pause: true }) },
  { state: "running", canPause: true, canResume: false, canStop: true });
assert.deepEqual({ ...liveControl({ lifecycle_state: "paused", can_resume: true }) },
  { state: "paused", canPause: false, canResume: true, canStop: true });
assert.equal(liveControl({ lifecycle_state: "paused", session_progress: "none", can_resume: true }).state, "held",
  "a pause before the first run is held, not paused");
assert.equal(liveControl({ lifecycle_state: "pending" }).state, "pending", "a released run is pending");
assert.equal(liveControl({ lifecycle_state: "interrupted", can_resume: true }).state, "paused",
  "an interrupted run keeps the paused wording");
assert.equal(liveControl({ lifecycle_state: "pausing" }).state, "pausing");
// Wording reads the lifecycle alone: capabilities never change it.
for (const lifecycle of ["pending", "running", "pausing", "paused", "canceling"]) {
  for (const can_resume of [false, true]) {
    assert.equal(liveControl({ lifecycle_state: lifecycle, can_resume, can_stop: can_resume }).state, lifecycle,
      `${lifecycle} words from the wire lifecycle`);
  }
}
assert.equal(liveControl({ lifecycle_state: "running", can_pause: true, session_progress: "continuation" }).state,
  "running", "a released start swallowed by a Gap reads running once recovery reports it");
assert.deepEqual({ ...liveControl({ can_pause: true }, { sessionId: "9".repeat(32) }) },
  { state: "running", canPause: false, canResume: false, canStop: false },
  "another session's snapshot grants no control");
assert.deepEqual({ ...liveControl({ session_state: "canceled", lifecycle_state: "canceled",
  session_progress: null, can_pause: true }) },
  { state: "canceled", canPause: false, canResume: false, canStop: false },
  "a terminal snapshot grants no control and words its own lifecycle, not the last live one");
const stoppedHeld = taskStatusDigest(taskFixture({ sessionId: digestSession, sessionKind: "sync-execution",
  sessionState: "canceled", executionExists: true,
  snapshot: capability({ session_state: "canceled", lifecycle_state: "canceled", session_progress: null,
    can_stop: false, ended_at: "2026-01-01T00:00:01Z" }) }));
assert.notEqual(stoppedHeld.title, "Paused, not started",
  "a held task stopped within one drain batch does not keep its held wording");
assert.equal(lifecycleControlState(capability({ lifecycle_state: "canceling", can_stop: false })), "canceling");
const railTask = (patch) => taskFixture({ sessionId: digestSession, snapshot: capability(patch) });
assert.deepEqual({ ...bulkControlAvailability([]) }, { pause: false, resume: false });
assert.deepEqual({ ...bulkControlAvailability([railTask({ can_pause: true })]) }, { pause: true, resume: false });
assert.deepEqual({ ...bulkControlAvailability([railTask({ lifecycle_state: "pending", session_progress: "none" })]) },
  { pause: true, resume: false }, "a queued session can be held");
assert.deepEqual({ ...bulkControlAvailability([railTask({ lifecycle_state: "pending" })]) },
  { pause: true, resume: false }, "a released run waiting to start can be held again");
assert.deepEqual({ ...bulkControlAvailability([railTask({})]) }, { pause: false, resume: false },
  "a running kind that cannot pause enables nothing");
assert.deepEqual({ ...bulkControlAvailability([railTask({ lifecycle_state: "pausing" })]) },
  { pause: false, resume: false }, "an already pausing session enables nothing");
assert.deepEqual({ ...bulkControlAvailability([railTask({ lifecycle_state: "paused", can_resume: true })]) },
  { pause: false, resume: true });
assert.deepEqual({ ...bulkControlAvailability([railTask({ lifecycle_state: "canceling", can_stop: false })]) },
  { pause: false, resume: false });
// Stop all counts each kind of session the same way, and none a Close or Cancel already ends.
const stoppable = taskWith(railTask({}), { sessionState: "active" });
assert.equal(taskCanStop(stoppable), true);
for (const [patch, expected] of [
  [{ sessionKind: "integrity" }, true], [{ sessionKind: "sync-execution" }, true],
  [{ stop: { pending: true } }, false], [{ stop: { pending: false, accepted: true } }, false],
  [{ stop: { pending: false } }, true], [{ sessionState: "completed" }, false],
  [{ drainUnavailable: true, recoveryRetry: () => {} }, false],
  [{ close: { state: "waiting" } }, false], [{ close: { state: "uncertain" } }, false], [{ close: { state: "failed" } }, true],
]) assert.equal(taskCanStop(taskWith(stoppable, patch)), expected, JSON.stringify(patch));
assert.equal(taskCanStop(taskWith(railTask({ lifecycle_state: "canceling", can_stop: false }), { sessionState: "active" })), false);
assert.equal(taskCanStop(taskFixture({ sessionId: digestSession, sessionState: "active", snapshot: null })), true, "not seen yet");
assert.equal(stoppableCount([stoppable, taskFixture({}), stoppable]), 2);
// A start sent and not answered yet, of any kind; not one still asking the user.
for (const [fields, expected] of [
  [{ executionAttempt: { state: "submitting" } }, true], [{ executionAttempt: { state: "confirming" } }, false],
  [{ inventoryAction: { pending: true, kind: "refresh" } }, true],
  [{ inventoryAction: { pending: true, submissionStarted: true } }, true], [{ inventoryAction: { pending: true } }, false],
  [{ form: { attempt: { running: true, dispatched: true } } }, true],
  [{ form: { attempt: { running: true, dispatched: true, confirming: true } } }, false],
  [{ form: { attempt: { running: true, dispatched: false } } }, false],
]) {
  assert.equal(startUnanswered(taskFixture({ sessionState: "completed", ...fields })), expected, JSON.stringify(fields));
  assert.equal(startUnanswered(taskFixture({ sessionState: "active", ...fields })), false, "its session is known and counted");
}
const heldDigest = taskStatusDigest(taskFixture({ sessionId: digestSession, sessionKind: "sync-execution", sessionState: "active",
  executionExists: true,
  snapshot: capability({ lifecycle_state: "paused", session_progress: "none", can_resume: true }) }));
assert.equal(heldDigest.title, "Paused, not started");
assert.equal(heldDigest.state, "paused");
assert.equal(heldDigest.detail, "Paused before it started.");
assert.equal(heldDigest.progress.indeterminate, false, "a held task shows no running progress");
const heldScan = taskStatusDigest(taskFixture({ sessionId: digestSession, taskKind: "inventory", sessionKind: "inventory",
  sessionState: "active",
  snapshot: capability({ lifecycle_state: "paused", session_progress: "none", can_resume: true }) }), false,
  { bulkResumeAvailable: true });
assert.equal(heldScan.title, "Paused, not started");
assert.equal(heldScan.detail, "Paused before it started. Use Resume all to start it.");
// A bulk request reaches a task whose updates stopped, so the bulk buttons and Stop
// all's count keep it, while its own controls are withheld.
const active = (patch) => taskWith(railTask(patch), { sessionState: "active", drainUnavailable: true, recoveryRetry: () => {} });
for (const [patch, both, stops] of [
  [{ can_pause: true }, true, 1], [{ lifecycle_state: "pending" }, true, 1], [{ lifecycle_state: "pausing" }, true, 1],
  [{ lifecycle_state: "paused", can_resume: true }, true, 1], [{}, false, 1],
  [{ lifecycle_state: "canceling", can_stop: false }, false, 0],
]) {
  const task = active(patch);
  assert.deepEqual([{ ...bulkControlAvailability([task]) }, stoppableCount([task]), taskCanStop(task)],
    [{ pause: both, resume: both }, stops, false], JSON.stringify(patch));
  assert.equal(taskControls(task).canStop, false);
}
const unseen = taskWith(active({ can_pause: true }), { snapshot: null });
assert.deepEqual([{ ...bulkControlAvailability([unseen]) }, stoppableCount([unseen]), taskCanStop(unseen)],
  [{ pause: true, resume: true }, 1, false]);
for (const patch of [{ sessionState: "completed" }, { stop: { pending: true } }, { stop: { pending: false, accepted: true } },
  { close: { state: "waiting" } }]) {
  const task = taskWith(active({ can_pause: true }), patch);
  assert.deepEqual([{ ...bulkControlAvailability([task]) }, stoppableCount([task])], [{ pause: false, resume: false }, 0], JSON.stringify(patch));
}
// Lost observation preserves last progress while withdrawing session controls.
for (const state of ["running", "paused", "pending"]) {
  const current = railTask({lifecycle_state:state, session_progress:"continuation",
    can_pause:state === "running", can_resume:state === "paused"});
  const lost = taskWith(current, {drainUnavailable:true, recoveryRetry:() => {}});
  assert.deepEqual({...taskControls(lost)}, {state, canPause:false, canResume:false, canStop:false});
  const healthy = railTask({can_pause:true});
  assert.deepEqual({...bulkControlAvailability([lost, healthy])}, {pause:true, resume:false}, "its session was not active");
  const digest = taskStatusDigest(lost);
  assert.equal(digest.title, "Updates unavailable");
  assert.equal(digest.progress.value, lost.snapshot.snapshot.presentation.value);
  assert.equal(digest.progress.indeterminate, false);
}
for (const kind of ["sync-plan", "inventory", "sync-execution", "baseline", "verify", "rebaseline"]) {
  for (const state of ["pausing", "paused", "interrupted", "canceling", "completed", "failed", "canceled", "refused"]) {
    const terminal = ["completed", "failed", "canceled", "refused"].includes(state);
    const task = taskFixture({sessionId:digestSession, sessionState:"active", sessionKind:kind,
      taskKind:kind === "inventory" ? "inventory" : "sync-plan", executionExists:kind === "sync-execution",
      snapshot:{...activeSnapshot, lifecycle_state:state, session_progress:terminal ? null : "continuation",
        can_pause:false, can_resume:["paused", "interrupted"].includes(state), can_stop:!terminal && state !== "canceling"}});
    const digest = taskStatusDigest(task);
    assert.doesNotMatch(digest.title, /in progress|Scanning|Planning$/, `${kind} ${state}`);
    assert.doesNotMatch(digest.detail, /in progress|Resume when ready/, `${kind} ${state}`);
    if (terminal) assert.equal(digest.progress.indeterminate, false, `${kind} before record`);
    assert.ok(["waiting", "paused", "verifying", "executing", "planning"].includes(digest.state));
  }
}
for (const kind of ["sync-plan", "inventory"]) {
  for (const state of ["completed", "failed", "canceled", "refused"]) {
    const task = taskFixture({sessionId:digestSession, sessionKind:kind, taskKind:kind, sessionState:state, reviewLoading:true,
      form:{attempt:{kind, running:true, dispatched:true}},
      snapshot:{...activeSnapshot, lifecycle_state:state, session_state:state, session_progress:null}});
    const digest = taskStatusDigest(task);
    if (state === "canceled") assert.match(digest.title, /^(Planning|Inventory scan) canceled$/, `${kind} ${state}`);
    assert.doesNotMatch(digest.title, /Planning$|Scanning/, `${kind} ${state}: delayed view is not running work`);
    assert.doesNotMatch(digest.detail, /in progress/, `${kind} ${state}`);
    assert.equal(digest.progress.indeterminate, false);
  }
}
const releasedDigest = taskStatusDigest(taskFixture({ sessionId: digestSession, sessionKind: "sync-execution",
  sessionState: "active", executionExists: true,
  snapshot: capability({ lifecycle_state: "pending" }) }));
assert.equal(releasedDigest.title, "Waiting to start", "a resumed task drops the paused label before it runs");
const recoveredStart = taskStatusDigest(taskFixture({ sessionId: digestSession, sessionKind: "sync-execution",
  sessionState: "active", executionExists: true,
  snapshot: capability({ lifecycle_state: "running", can_pause: true }) }));
assert.equal(recoveredStart.title, "Execution in progress",
  "a start swallowed by a Gap is not read as Waiting to start after recovery");
const result = (patch = {}) => ({
  headline: "success", filesystem: "completed", integrity: "verified",
  recording: "ok", audit: "ok", disposition: "ran", canceled: false,
  phases: [], bytes_done: "0", bytes_total: "0", error: null,
  recording_degraded_items: 0, recording_issues: [], omitted_detail_count: 0,
  presentation_omitted_detail_count: 0, review_refusal: null, ...patch,
});
const summary = (terminal, patch = {}) => ({
  execution_revision: 7, session_id: "1".repeat(32), result: terminal,
  failed_operation_count: terminal === null ? null : 0,
  disk_capacity_failure_count: terminal === null ? null : 0,
  has_successful_copied_files: terminal === null ? null : false,
  gap: null, trash_location: terminal === null ? null : "D:\\.synctrash", ...patch,
});

const completedAt = "2026-09-22T02:01:05+00:00";
const startedAt = "2026-09-22T02:00:00+00:00";
assert.equal(terminalStatusLine(summary(result(), {
  started_at: startedAt, ended_at: completedAt,
})), "Execution OK · Completed 2026-09-22 02:01 · 1m 5s elapsed");
assert.equal(terminalStatusLine(summary(result({ recording: "degraded" }), {
  started_at: null, ended_at: completedAt,
})), "Recording degraded · Completed 2026-09-22 02:01",
"unrun/null-start completion omits elapsed");
assert.equal(terminalStatusLine(summary(result({ headline: "failed", filesystem: "failed" }), {
  started_at: completedAt, ended_at: startedAt,
})), "Execution failed · Failed 2026-09-22 02:00",
"negative elapsed is unavailable");
assert.equal(terminalStatusLine(summary(result({ headline: "failed" }), {
  started_at: null, ended_at: null,
})), "Execution failed", "missing timestamps do not fabricate completion");
assert.equal(terminalStatusLine(summary(null, {
  started_at: startedAt, ended_at: completedAt,
}), "failed"), "Execution failed · Failed 2026-09-22 02:01 · 1m 5s elapsed",
"terminal state and matching record time remain truthful without an execution result");
// The time is worded by how the run ended; only a completed one reads Completed.
for (const [facts, state, line] of [
  [{ headline: "canceled", filesystem: "canceled", canceled: true }, "canceled", "Execution canceled · Canceled"],
  [{ headline: "canceled", filesystem: "completed", canceled: true }, "canceled", "Execution canceled · Canceled"],
  [{ headline: "canceled", filesystem: "canceled", canceled: true, disposition: "unrun" }, "canceled", "Execution canceled · Canceled"],
  [{ headline: "partial", filesystem: "failed" }, "failed", "Execution needs review · Failed"],
  [{ headline: "mismatch", integrity: "mismatch" }, "completed", "Execution needs review · Completed"],
  [{ headline: "refused", filesystem: "refused", disposition: "unrun" }, "refused", "Execution did not start · Ended"],
]) {
  assert.equal(terminalStatusLine(summary(result(facts), { started_at: startedAt, ended_at: completedAt }), state),
    `${line} 2026-09-22 02:01 · 1m 5s elapsed`);
}
for (const [state, line] of [["canceled", "Execution canceled · Canceled"], ["refused", "Execution did not start · Ended"]]) {
  assert.equal(terminalStatusLine(summary(null, { started_at: startedAt, ended_at: completedAt }), state),
    `${line} 2026-09-22 02:01 · 1m 5s elapsed`, "without a result the state words it");
}
assert.equal(terminalStatusLine(summary(null), null), null,
"a live result-free session does not acquire a terminal outcome");
assert.equal(terminalStatusLine(summary(result(), {
  started_at: "invalid", ended_at: "invalid",
})), "Execution OK", "invalid dates do not fabricate completion or elapsed time");
process.env.TZ = "Asia/Shanghai";
assert.equal(terminalStatusLine(summary(result(), {
  started_at: "2026-12-31T23:59:30+00:00", ended_at: "2027-01-01T00:00:35+00:00",
})), "Execution OK · Completed 2027-01-01 08:00 · 1m 5s elapsed");
process.env.TZ = "UTC";

assert.deepEqual(projectExecutionSummary(summary(null)), {
  title: "Execution in progress", status: "executing",
});
assert.deepEqual(projectExecutionSummary(summary(result())), {
  title: "Execution completed", status: "completed",
}, "a successful zero-byte run is completed, not unrun");
for (const [headline, expected, state] of [
  ["success", "Execution completed", "completed"],
  ["all-noop", "Execution completed", "completed"],
  ["failed", "Execution failed", "error"],
  ["partial", "Execution needs review", "error"],
  ["refused", "Execution did not start", "error"],
  ["mismatch", "Verification mismatch", "error"],
  ["canceled", "Execution canceled", "canceled"],
  ["verification-incomplete", "Verification incomplete", "degraded"],
  ["degraded", "Execution completed with issues", "degraded"],
]) {
  const terminal = result({headline});
  const digest = taskStatusDigest(taskFixture({sessionKind:"sync-execution", sessionId:digestSession,
    sessionState:"completed", executionExists:true,
    review:{window:{execution:summary(terminal, {session_id:digestSession})}}}));
  assert.equal(digest.title, expected);
  assert.equal(projectExecutionSummary(summary(terminal)).title, expected);
  assert.equal(digest.state, state, "wording does not change the rail's semantic state");
}
assert.equal(projectExecutionSummary(summary(result({ headline: "partial", filesystem: "failed" }))).status, "error");
assert.equal(projectExecutionSummary(summary(result({ headline: "canceled", filesystem: "canceled", canceled: true }))).title, "Execution canceled");
assert.equal(projectExecutionSummary(summary(result({
  headline: "refused", filesystem: "refused", integrity: "not-run", disposition: "unrun",
}))).title, "Execution did not start");
// Canceled while it waited: the user's own act, not a failure to start.
assert.deepEqual(projectExecutionSummary(summary(result({
  headline: "canceled", filesystem: "canceled", canceled: true, integrity: "not-run", disposition: "unrun",
}))), { title: "Execution canceled", status: "canceled" });
// Nor does it read refused from its retained result once a later session is current.
for (const [facts, state] of [[{ headline: "canceled", canceled: true }, "canceled"], [{ headline: "refused" }, "refused"]]) {
  assert.equal(executionSessionState(taskFixture({ sessionKind: "verify", planRequestId: "2".repeat(32), executionSessionId: "1".repeat(32),
    originalExecutionFact: { planRequestId: "2".repeat(32), execution: summary(result({ ...facts, disposition: "unrun" })) } })), state);
}
for (const integrity of ["not-run", "verified", "baselined"]) {
  assert.deepEqual(projectExecutionSummary(summary(result({
    headline: "failed", filesystem: "failed", integrity,
  }), { failed_operation_count: 1, disk_capacity_failure_count: 1 })), {
    title: "Needs target space", status: "attention",
  });
}
assert.equal(projectExecutionSummary(summary(result({
  headline: "failed", filesystem: "failed", integrity: "not-run",
}), { failed_operation_count: 2, disk_capacity_failure_count: 1 })).title,
"Execution failed", "capacity cannot mask an independent operation failure");
for (const patch of [
  { integrity: "mismatch" },
  { integrity: "unknown" },
  { integrity: "verified", recording: "degraded" },
  { integrity: "baselined", audit: "degraded" },
]) {
  assert.equal(projectExecutionSummary(summary(result({
    headline: "failed", filesystem: "failed", ...patch,
  }), { failed_operation_count: 1, disk_capacity_failure_count: 1 })).title,
  "Execution failed", "capacity guidance requires every independent axis to be safe");
}
assert.equal(projectExecutionSummary(summary(result({
  headline: "failed", filesystem: "failed", integrity: "verified",
}), { failed_operation_count: 1, disk_capacity_failure_count: 0 })).title,
"Execution failed", "capacity guidance requires a positive known capacity count");
assert.equal(projectExecutionSummary(summary(result({
  headline: "mismatch", integrity: "mismatch",
}))).title, "Verification mismatch");
assert.equal(projectExecutionSummary(summary(result({
  headline: "degraded", recording: "degraded", audit: "degraded",
  recording_degraded_items: 1,
}))).status, "attention");

const operation = (patch = {}) => ({
  result: "succeeded", reason: null, recording: "ok", recording_reason: null,
  detail_omitted_count: 0, ...patch,
});
const verification = (patch = {}) => ({
  result: "verified", reason: null, recording: "ok", record_disposition: "noop",
  detail_omitted_count: 0, ...patch,
});
const evidence = (state, content = null) => ({ state, content });
const row = projectExecutionRow({
  operation: operation({ detail_omitted_count: 2 }),
  automatic_verification: verification({ detail_omitted_count: 3 }),
  evidence: evidence("recorded-copy", {
    algorithm: "xxh3_128", digest: "abcdef0123456789abcdef0123456789", size: "0",
    provenance: "copy", observed_at: "2026-09-20T00:00:00+00:00",
  }),
});
assert.equal(row.lifecycle, "completed");
assert.equal(row.checksum, "abcdef01");
assert.ok(row.notes.includes("Operation: Completed"));
assert.ok(row.notes.includes("Automatic verification: Verified"));
assert.ok(row.notes.includes("2 operation details omitted"));
assert.ok(row.notes.includes("3 verification details omitted"));
assert.ok(row.notes.includes("Stored evidence: Recorded copy"));

const operationPresentations = [
  ["skipped", "noop", "noop", "completed", "No change"],
  ["skipped", "user-deselected", "noop", "skipped", "Skipped"],
  ["skipped", "user-deselected", "copy", "skipped", "Skipped"],
  ["succeeded", null, "copy", "completed", "Completed"],
  ["failed", "noop", "noop", "failed", "Failed"],
  ["failed", "disk-capacity", "copy", "capacity", "Failed"],
  ["canceled", null, "copy", "canceled", "Canceled"],
  ["deferred", null, "mkdir", "incomplete", "Deferred"],
  ["blocked", null, "copy", "failed", "Blocked"],
].map(([result, reason, kind, lifecycle, intent]) => {
  const projected = projectExecutionRow({
    operation: operation({ result, reason, kind }),
    automatic_verification: verification({ result: "mismatched" }),
    evidence: evidence("unrecorded"),
  });
  assert.equal(projected.lifecycle, lifecycle, `${result}/${reason}/${kind} lifecycle`);
  assert.equal(projected.intent, intent, `${result}/${reason}/${kind} label`);
  assert.ok(projected.notes.includes(result === "skipped" && reason === "noop" ? "Operation: No change"
    : `Operation: ${result === "succeeded" ? "Completed" : result[0].toUpperCase() + result.slice(1)}${reason === null ? "" : ` (${reason === "user-deselected" ? "User deselected" : reason === "disk-capacity" ? "Disk capacity" : "Noop"})`}`));
  assert.ok(projected.notes.includes("Automatic verification: Mismatch"));
  assert.ok(projected.notes.includes("Stored evidence: Unrecorded"));
  return projected;
});

for (const state of ["unrecorded", "superseded", "not-applicable"]) {
  const projected = projectExecutionRow({
    operation: operation(), automatic_verification: null, evidence: evidence(state),
  });
  assert.equal(projected.checksum, null);
  assert.ok(projected.notes.includes(`Stored evidence: ${state === "not-applicable" ? "Not applicable" : state[0].toUpperCase() + state.slice(1)}`));
}
assert.deepEqual(projectExecutionRow({
  operation: null, automatic_verification: null, evidence: null,
}), { lifecycle: null, intent: null, checksum: null, notes: [] }, "missing axes remain unknown");
const capacityRow = projectExecutionRow({
  operation: operation({ result: "failed", reason: "disk-capacity" }),
  automatic_verification: null,
  evidence: evidence("unrecorded"),
});
assert.equal(capacityRow.lifecycle, "capacity");
assert.equal(capacityRow.intent, "Failed");
assert.ok(capacityRow.notes.includes("Operation: Failed (Disk capacity)"));
assert.ok(capacityRow.notes.includes("Stored evidence: Unrecorded"));

const railCapacityResult = result({
  headline: "failed", filesystem: "failed", integrity: "verified",
});
const railCapacityExecution = summary(railCapacityResult, {
  failed_operation_count: 1, disk_capacity_failure_count: 1,
});
const capacityTask = taskStatusDigest(taskFixture({
  sessionKind: "sync-execution", sessionId: railCapacityExecution.session_id,
  sessionState: "failed", executionExists: true,
  review: { window: { execution: railCapacityExecution } },
}));
assert.deepEqual(
  { title: capacityTask.title, state: capacityTask.state, detail: capacityTask.detail },
  {
    title: "Execution failed", state: "error",
    detail: "Execution failed.",
  },
);
const terminalSnapshot = (terminalResult, sessionId = railCapacityExecution.session_id) => ({
  wire_version: 8, external_wait: false, session_id: sessionId, session_state: "failed",
  lifecycle_state: "failed", session_progress: null, terminal_result: terminalResult,
  progress_inconsistent: false, phase: null, started_at: null, ended_at: null,
  presentation: { value: 0, determinate: false, indeterminate: false,
    items_done: null, items_total: null, throughput_bytes_per_second: null,
    eta_seconds: null },
});
for (const staleResult of [
  result({ headline: "failed", filesystem: "failed", integrity: "mismatch" }),
  result({ headline: "failed", filesystem: "failed", integrity: "verified", recording: "degraded" }),
]) {
  const staleTask = taskStatusDigest(taskFixture({
    sessionKind: "sync-execution",
    sessionId: railCapacityExecution.session_id, sessionState: "failed",
    executionExists: true,
    snapshot: terminalSnapshot(staleResult),
    review: { window: { execution: railCapacityExecution } },
  }));
  assert.equal(staleTask.title, "Execution failed", "stale capacity counts cannot recolor a newer failure");
  assert.equal(staleTask.state, "error");
}
const mismatchedCapacityTask = taskStatusDigest(taskFixture({
  sessionKind: "sync-execution",
  sessionId: "9".repeat(32), sessionState: "failed",
  executionExists: true,
  snapshot: terminalSnapshot({ ...railCapacityResult }, "9".repeat(32)),
  review: { window: { execution: railCapacityExecution } },
}));
assert.equal(mismatchedCapacityTask.title, "Execution failed", "a prior session's capacity counts have no rail authority");
const matchingCapacityTask = taskStatusDigest(taskFixture({
  sessionKind: "sync-execution",
  sessionId: railCapacityExecution.session_id, sessionState: "active",
  executionExists: true, snapshot: terminalSnapshot({ ...railCapacityResult }),
  review: { window: { execution: railCapacityExecution } },
}));
assert.equal(matchingCapacityTask.title, "Execution failed",
  "rail guidance is independent of the loaded window");
const activeAgainstTerminalWindow = taskStatusDigest(taskFixture({
  sessionKind: "sync-execution",
  sessionId: railCapacityExecution.session_id, sessionState: "active",
  executionExists: true,
  snapshot: { ...activeSnapshot, session_id: railCapacityExecution.session_id },
  review: { window: { execution: railCapacityExecution } },
}));
assert.equal(activeAgainstTerminalWindow.title, "Execution in progress",
  "an active snapshot does not inherit a retained terminal result");
const inconsistentTask = taskStatusDigest(taskFixture({
  sessionKind: "sync-execution",
  sessionId: railCapacityExecution.session_id, sessionState: "active",
  executionExists: true,
  snapshot: { ...terminalSnapshot(railCapacityResult), progress_inconsistent: true },
  review: { window: { execution: railCapacityExecution } },
}));
assert.equal(inconsistentTask.title, "Execution failed");
assert.ok(inconsistentTask.detail.includes("Some progress updates were inconsistent."));

const mixedResult = result({
  headline: "mismatch", filesystem: "failed", integrity: "mismatch",
  recording: "degraded", recording_degraded_items: 1,
});
const mixedWindow = {
  execution: summary(mixedResult, {
    failed_operation_count: 1, disk_capacity_failure_count: 1,
    has_successful_copied_files: true,
  }),
  rows: [
    {
      operation: operation(),
      automatic_verification: verification({ result: "mismatched", reason: "hash-mismatch" }),
      evidence: evidence("superseded"),
    },
    {
      operation: operation({
        result: "failed", reason: "disk-capacity", recording: "degraded",
        recording_reason: "record-write-failed",
      }),
      automatic_verification: null,
      evidence: evidence("unrecorded"),
    },
  ],
};
assert.deepEqual(projectExecutionSummary(mixedWindow.execution), {
  title: "Verification mismatch", status: "error",
}, "a mixed window keeps its known aggregate integrity failure red");
const mixedRail = taskStatusDigest(taskFixture({
  sessionKind: "sync-execution", sessionId: railCapacityExecution.session_id,
  sessionState: "failed", executionExists: true,
  review: { window: mixedWindow },
}));
assert.deepEqual({ title: mixedRail.title, state: mixedRail.state }, {
  title: "Verification mismatch", state: "error",
}, "the rail uses the same active mixed terminal result");
const [mismatchedRow, mixedCapacityRow] = mixedWindow.rows.map(projectExecutionRow);
assert.equal(mismatchedRow.lifecycle, "completed");
assert.ok(mismatchedRow.notes.includes("Automatic verification: Mismatch (Hash mismatch)"));
assert.ok(mismatchedRow.notes.includes("Stored evidence: Superseded"));
assert.equal(mixedCapacityRow.lifecycle, "capacity");
assert.equal(mixedCapacityRow.intent, "Failed");
assert.ok(mixedCapacityRow.notes.includes("Operation: Failed (Disk capacity)"));
assert.ok(mixedCapacityRow.notes.includes("Recording: Degraded (Record write failed)"));
assert.ok(mixedCapacityRow.notes.includes("Stored evidence: Unrecorded"));

const terminalTask = taskStatusDigest(taskFixture({
  sessionKind: "sync-execution", sessionId: railCapacityExecution.session_id,
  sessionState: "completed", executionExists: true,
  sessionId: digestSession,
  snapshot: { ...terminalSnapshot(result({ headline: "degraded", recording: "degraded",
    recording_degraded_items: 1 }), digestSession), session_state: "completed", lifecycle_state: "completed" },
  review: null, form: null,
}));
assert.equal(terminalTask.title, "Execution completed with issues", "known terminal degradation cannot stay green");
assert.equal(terminalTask.state, "degraded");
const copiedTerminal = taskStatusDigest(taskFixture({
  taskKind: "sync-plan", sessionKind: "verify", executionExists: true,
  sessionId: digestSession, sessionState: "completed",
  snapshot: { ...terminalSnapshot(result({ headline: "partial", error: "One copied file changed" }), digestSession),
    session_state: "completed", lifecycle_state: "completed" },
}));
assert.deepEqual({ title: copiedTerminal.title, state: copiedTerminal.state, detail: copiedTerminal.detail }, {
  title: "Verification needs review", state: "error", detail: "One copied file changed",
}, "ordinary copied verification keeps its current visible terminal owner");

// Exercise the production row renderer rather than only its projected values.
let rowElementsCreated = 0;
let rowTextWrites = 0;
class RowElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName; this.ownerDocument = ownerDocument;
    this.children = []; this.dataset = {}; this.attributes = {}; this.className = "";
    this.style = { setProperty(name, value) { this[name] = value; } };
  }
  get classList() {
    return {
      add: (...names) => { this.className = [...new Set([...this.className.split(" ").filter(Boolean), ...names])].join(" "); },
      contains: name => this.className.split(" ").includes(name),
      toggle: (name, enabled) => { if (enabled) this.classList.add(name); },
    };
  }
  get textContent() { return this.text ?? ""; }
  set textContent(value) { this.text = value; this.children = []; rowTextWrites += 1; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(name, value) { this.attributes[name] = value; }
}
const rowDocument = { createElement: (tag) => { rowElementsCreated += 1; return new RowElement(tag, rowDocument); } };
globalThis.HTMLElement = RowElement;
globalThis.Element = RowElement;
const rowAssets = dirname(process.argv[2]);
const fileRowUrl = moduleUrl((await readFile(join(rowAssets, "file_row.js"), "utf8"))
  .replace("./render.js", renderUrl));
const integrityUrl = moduleUrl((await readFile(join(rowAssets, "integrity.js"), "utf8"))
  .replace("./file_row.js", fileRowUrl).replace("./icons.js", iconsUrl).replace("./render.js", renderUrl));
const realPlanUrl = moduleUrl((await readFile(join(rowAssets, "plan.js"), "utf8"))
  .replace("./file_row.js", fileRowUrl).replace("./integrity.js", integrityUrl).replace("./render.js", renderUrl)
  .replace("./review_details.js", reviewDetailsUrl));
const { decoratePlanRow, updatePlanRowExecution } = await import(realPlanUrl);
// The data table's row frame, as createTree builds it: a treeitem holding its
// disclosure and label, which decoratePlanRow fills with Plan's cells.
function planRowFrame() {
  const row = rowDocument.createElement("div");
  row.classList.add("nami-tree-row");
  row.setAttribute("role", "treeitem");
  const disclosure = rowDocument.createElement("span");
  disclosure.classList.add("nami-tree-row__disclosure");
  const label = rowDocument.createElement("span");
  label.classList.add("nami-tree-row__label");
  row.append(disclosure, label);
  return row;
}
const baseRenderedRow = {
  checked: true, mixed: false, selectionDisabled: true, depth: 0,
  folder: false, expanded: false, selectionLabel: "Select copy", nameText: "copy.bin",
  sizeText: "100 B", intentText: "Completed", intentKey: "", checksumText: "",
  modifiedText: "", modifiedKnown: false, notesText: "", lifecycleKey: "completed",
};
const descendants = (element) => [element, ...element.children.flatMap(descendants)];
for (const projected of operationPresentations) {
  const rendered = planRowFrame();
  decoratePlanRow(rendered, {
    ...baseRenderedRow, lifecycleKey: projected.lifecycle, intentText: projected.intent,
    notesText: projected.notes.join(" · "),
  });
  const intent = rendered.children.find((child) => child.dataset.fileColumn === "primary");
  assert.equal(intent.dataset.lifecycle, projected.lifecycle);
  assert.equal(intent.children[0].textContent, projected.intent);
}
for (const [itemType, phase] of [["operation", "execute"], ["operation", "verify"], ["integrity", "verify"]]) {
  for (const itemPercent of [40, null]) {
    const rendered = planRowFrame();
    const overlay = projectActiveOperationProgress({
      phase, activeItem: { item_id: "2".repeat(32), item_type: itemType }, itemPercent,
    }, "2".repeat(32));
    decoratePlanRow(rendered, { ...baseRenderedRow, ...overlay });
    const intent = rendered.children.find((child) => child.dataset.fileColumn === "primary");
    const verifying = phase === "verify";
    assert.equal(intent.dataset.lifecycle, verifying ? "completed" : "executing");
    const verification = intent.children.find((child) => child.className === "nami-plan-row__verification");
    if (verifying) {
      assert.equal(intent.children[0].textContent, "Completed");
      assert.ok(verification, "verification has its own nested presentation");
      if (itemPercent === null) assert.equal(verification.textContent, "Verifying");
    } else {
      assert.equal(verification, undefined);
    }
    const bars = descendants(intent).filter((child) => child.attributes.role === "progressbar");
    assert.equal(bars.length, itemPercent === null ? 0 : 1);
    if (itemPercent !== null) assert.equal(bars[0].ariaValueNow, "40");
  }
}
const updating = planRowFrame();
const changingView = {...baseRenderedRow};
decoratePlanRow(updating, changingView);
const originalCells = [...updating.children];
const intentCell = updating.children.find(child => child.dataset.fileColumn === "primary");
const checksumCell = updating.children.find(child => child.className.includes("nami-plan-row__checksum"));
const notesCell = updating.children.find(child => child.className.includes("nami-file-row__notes"));
let previousTrack;
for (const patch of [
  {lifecycleKey:"executing", intentText:"Copying", progressPercent:40},
  {progressPercent:80},
  {progressPercent:20},
  {lifecycleKey:"completed", intentText:"Completed", progressPercent:undefined,
    checksumText:"abcdef01", notesText:"Recording delayed"},
  {verification:true, verificationProgressPercent:30},
  {verificationProgressPercent:60},
  {verification:undefined, verificationProgressPercent:undefined, notesText:""},
  {lifecycleKey:undefined, intentKey:"copy", intentText:"Copy"},
]) {
  Object.assign(changingView, patch);
  updatePlanRowExecution(updating, changingView);
  const track = descendants(intentCell).find(child => child.attributes.role === "progressbar");
  if (track) {
    const percent = changingView.progressPercent ?? changingView.verificationProgressPercent;
    const step = parseInt(track.style["--nami-progress-step"], 10);
    if (previousTrack) assert.ok(previousTrack === track, "rising and falling updates keep the track");
    if (percent === 80 || percent === 60) assert.ok(step >= 50 && step <= 400);
    else assert.equal(step, 0, "new and falling values snap");
    assert.equal(track.ariaValueNow, String(percent));
    assert.equal(track.style["--nami-progress-value"], `${percent}%`);
  }
  previousTrack = track;
  for (const [index, cell] of originalCells.entries()) assert.equal(updating.children[index] === cell, true,
    "dynamic facts keep every existing cell and its static controls");
  assert.equal(checksumCell.textContent, changingView.checksumText);
  assert.equal(notesCell.textContent, changingView.notesText);
  assert.equal(intentCell.dataset.lifecycle, changingView.lifecycleKey);
  assert.equal(intentCell.dataset.intent, changingView.lifecycleKey === undefined ? changingView.intentKey : undefined);
  const created = rowElementsCreated;
  const writes = rowTextWrites;
  updatePlanRowExecution(updating, {...changingView});
  assert.equal(rowElementsCreated, created, "unchanged dynamic facts allocate no elements");
  assert.equal(rowTextWrites, writes, "unchanged dynamic facts do not rewrite text nodes");
}
process.stdout.write("ok");
